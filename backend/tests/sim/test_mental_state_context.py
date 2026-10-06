from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import StaticPool

from app.agent.prompt_loader import PromptLoader
from app.sim.mental_state import derive_mental_state_summary, reconcile_emotions_with_mood
from app.sim.day_boundary import run_evening_reflection, run_morning_planning
from app.sim.runtime_context_utils import build_agent_world_context
from app.sim.world import AgentState, LocationState, WorldState
from app.store.models import Agent, Base, Location, SimulationRun

BASELINE = {"joy": 0.0, "sadness": 0.0, "fear": 0.0, "anger": 0.0, "arousal": 0.3}


def _status(emotions: dict[str, float], last_change: dict | None = None) -> dict:
    return {
        "mental_state": {
            "emotions": {**BASELINE, **emotions},
            "last_change": last_change,
        }
    }


def _world() -> WorldState:
    return WorldState(
        current_time=datetime(2026, 1, 5, 9, 30),
        tick_minutes=5,
        locations={
            "home": LocationState(id="home", name="Home", location_type="home"),
        },
        agents={
            "alice": AgentState(
                id="alice",
                name="Alice",
                location_id="home",
                occupation="resident",
                status={},
            ),
        },
    )


def test_derive_mental_state_summary_fields():
    status = _status(
        {"joy": 0.6, "fear": 0.2, "arousal": 0.55},
        last_change={"tick": 3, "reason": "talk"},
    )

    summary = derive_mental_state_summary(status)

    assert summary == {
        "mood_label": "happy",
        "dominant_emotion": "joy",
        "valence": round(0.6 - 0.2 / 3, 4),
        "arousal": 0.55,
        "last_change": {"tick": 3, "reason": "talk"},
    }


def test_derive_mental_state_summary_none_without_state():
    assert derive_mental_state_summary({}) is None
    assert derive_mental_state_summary(None) is None


@pytest.mark.parametrize(
    ("emotions", "expected"),
    [
        ({"joy": 0.5, "arousal": 0.2}, "satisfied"),
        ({"sadness": 0.5, "arousal": 0.2}, "lonely"),
        ({"fear": 0.5, "arousal": 0.6}, "anxious"),
        ({}, "neutral"),
        ({"arousal": 0.15}, "tired"),
    ],
)
def test_derive_mood_label_covers_quadrants(emotions: dict[str, float], expected: str):
    assert derive_mental_state_summary(_status(emotions))["mood_label"] == expected


def test_build_agent_world_context_includes_self_mental_state():
    context = build_agent_world_context(
        agent_id="alice",
        world=_world(),
        current_goal="rest",
        current_location_id="home",
        home_location_id="home",
        nearby_agent_id=None,
        current_status=_status({"fear": 0.5, "arousal": 0.6}),
    )

    assert context["self_mental_state"]["mood_label"] == "anxious"
    assert context["self_mental_state"]["dominant_emotion"] == "fear"
    assert context["self_mental_state"]["valence"] == pytest.approx(-0.1667)


def test_build_agent_world_context_omits_mental_state_for_legacy_status():
    context = build_agent_world_context(
        agent_id="alice",
        world=_world(),
        current_goal="rest",
        current_location_id="home",
        home_location_id="home",
        nearby_agent_id=None,
        current_status={"energy": 0.8},
    )

    assert "self_mental_state" not in context


def test_decision_prompt_hints_include_mental_state():
    hints = PromptLoader._render_decision_context_hints(
        {
            "world": {
                "self_mental_state": {
                    "mood_label": "anxious",
                    "dominant_emotion": "fear",
                    "valence": -0.1667,
                    "arousal": 0.6,
                    "last_change": {"tick": 7, "reason": "move_rejected"},
                }
            }
        }
    )

    text = "\n".join(hints)
    assert "当前心理状态" in text
    assert "anxious" in text
    assert "fear" in text
    assert "tick 7 的 move_rejected" in text


def test_decision_prompt_hints_without_mental_state():
    hints = PromptLoader._render_decision_context_hints({"world": {}})

    assert "当前心理状态" not in "\n".join(hints)


# --- 需求层摘要注入（Mental State Phase 1.2 N2）------------------------------

NEEDS_DEPRIVED = {
    "physiological": 0.2,
    "safety": 0.6,
    "belonging": 0.5,
    "esteem": 0.6,
    "self_actualization": 0.7,
}
NEEDS_HEALTHY = {
    "physiological": 0.8,
    "safety": 0.7,
    "belonging": 0.6,
    "esteem": 0.7,
    "self_actualization": 0.7,
}


def _status_with_needs(needs: dict[str, float], **emotions: float) -> dict:
    return {
        "mental_state": {
            "emotions": {**BASELINE, **emotions},
            "needs": needs,
            "last_change": None,
        }
    }


def test_derive_summary_includes_dominant_need_and_pressure():
    summary = derive_mental_state_summary(_status_with_needs(NEEDS_DEPRIVED))

    assert summary["dominant_need"] == "physiological"
    assert summary["dominant_need_satisfaction"] == 0.2
    assert summary["need_pressure"] is True


def test_derive_summary_needs_healthy_has_no_pressure():
    summary = derive_mental_state_summary(_status_with_needs(NEEDS_HEALTHY))

    assert summary["dominant_need"] == "belonging"
    assert summary["need_pressure"] is False


def test_derive_summary_omits_needs_fields_for_legacy_status():
    summary = derive_mental_state_summary(_status({"joy": 0.6}))

    assert summary["mood_label"] == "satisfied"
    assert "dominant_need" not in summary
    assert "need_pressure" not in summary


def test_build_agent_world_context_carries_dominant_need():
    context = build_agent_world_context(
        agent_id="alice",
        world=_world(),
        current_goal="rest",
        current_location_id="home",
        home_location_id="home",
        nearby_agent_id=None,
        current_status=_status_with_needs(NEEDS_DEPRIVED),
    )

    assert context["self_mental_state"]["dominant_need"] == "physiological"
    assert context["self_mental_state"]["need_pressure"] is True


def test_decision_prompt_hints_render_need_pressure_line():
    summary = derive_mental_state_summary(_status_with_needs(NEEDS_DEPRIVED))

    text = "\n".join(
        PromptLoader._render_decision_context_hints({"world": {"self_mental_state": summary}})
    )

    assert "当前心理状态" in text
    assert "最迫切需求" in text
    assert "physiological" in text
    assert "已匮乏" in text


def test_decision_prompt_hints_needs_line_absent_for_legacy_summary():
    summary = derive_mental_state_summary(_status({"joy": 0.6}))

    text = "\n".join(
        PromptLoader._render_decision_context_hints({"world": {"self_mental_state": summary}})
    )

    assert "最迫切需求" not in text


def test_reconcile_emotions_with_mood_anchors_at_least_mapping_strength():
    anchored = reconcile_emotions_with_mood(dict(BASELINE), "anxious")

    assert anchored == {"joy": 0.0, "sadness": 0.3, "fear": 0.5, "anger": 0.0, "arousal": 0.55}


def test_reconcile_emotions_with_mood_keeps_stronger_existing_emotion():
    anchored = reconcile_emotions_with_mood(
        {"joy": 0.0, "sadness": 0.2, "fear": 0.7, "anger": 0.0, "arousal": 0.6},
        "anxious",
    )

    assert anchored["fear"] == 0.7
    assert anchored["sadness"] == 0.3
    assert anchored["arousal"] == 0.6


def test_reconcile_emotions_with_mood_tired_lowers_arousal():
    anchored = reconcile_emotions_with_mood(dict(BASELINE) | {"arousal": 0.6}, "tired")

    assert anchored["arousal"] == 0.15


def _make_boundary_fixture(engine_id: str) -> tuple[SimulationRun, Location, Agent]:
    run = SimulationRun(
        id=f"run-{engine_id}",
        name=engine_id,
        status="running",
        current_tick=0,
        tick_minutes=5,
    )
    location = Location(
        id=f"loc-{engine_id}",
        run_id=run.id,
        name="Home",
        location_type="home",
        capacity=2,
    )
    agent = Agent(
        id=f"agent-{engine_id}",
        run_id=run.id,
        name="Alice",
        occupation="resident",
        home_location_id=location.id,
        current_location_id=location.id,
        personality={},
        profile={},
        status={},
        current_plan={},
    )
    return run, location, agent


class _FakeWorld:
    def __init__(self, current_time: datetime, tick_minutes: int, period: str) -> None:
        self.current_time = current_time
        self.tick_minutes = tick_minutes
        self._period = period

    def _time_period(self) -> str:
        return self._period

    def _weekday_name(self, weekday: int) -> str:
        return ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"][
            weekday
        ]


@pytest.mark.asyncio
async def test_morning_planning_world_context_includes_mental_state():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    run, location, agent = _make_boundary_fixture("mental-planner")
    agent.status = _status({"joy": 0.5, "arousal": 0.2})
    async with AsyncSession(engine, expire_on_commit=False) as session:
        session.add_all([run, location, agent])
        await session.commit()

    class PlannerRuntime:
        def __init__(self) -> None:
            self.world_contexts: list[dict] = []

        async def run_planner(
            self,
            agent_id: str,
            agent_name: str,
            world_context: dict,
            recent_memories: list[dict] | None = None,
            runtime_ctx=None,
        ) -> dict | None:
            self.world_contexts.append(dict(world_context))
            return {"morning": "commute", "daytime": "work", "evening": "rest", "intention": "ok"}

    runtime = PlannerRuntime()
    await run_morning_planning(
        run_id=run.id,
        tick_no=0,
        world=_FakeWorld(datetime(2026, 3, 2, 6, 0, tzinfo=UTC), 5, "morning"),
        engine=engine,
        agent_runtime=runtime,
    )

    assert runtime.world_contexts, "planner should have run"
    assert runtime.world_contexts[0]["self_mental_state"]["mood_label"] == "satisfied"

    await engine.dispose()


@pytest.mark.asyncio
async def test_morning_planning_world_context_includes_dominant_need():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    run, location, agent = _make_boundary_fixture("needs-planner")
    agent.status = _status_with_needs(NEEDS_DEPRIVED, joy=0.5, arousal=0.2)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        session.add_all([run, location, agent])
        await session.commit()

    class PlannerRuntime:
        def __init__(self) -> None:
            self.world_contexts: list[dict] = []

        async def run_planner(
            self,
            agent_id: str,
            agent_name: str,
            world_context: dict,
            recent_memories: list[dict] | None = None,
            runtime_ctx=None,
        ) -> dict | None:
            self.world_contexts.append(dict(world_context))
            return {"morning": "commute", "daytime": "work", "evening": "rest", "intention": "ok"}

    runtime = PlannerRuntime()
    await run_morning_planning(
        run_id=run.id,
        tick_no=0,
        world=_FakeWorld(datetime(2026, 3, 2, 6, 0, tzinfo=UTC), 5, "morning"),
        engine=engine,
        agent_runtime=runtime,
    )

    assert runtime.world_contexts, "planner should have run"
    summary = runtime.world_contexts[0]["self_mental_state"]
    assert summary["dominant_need"] == "physiological"
    assert summary["need_pressure"] is True

    await engine.dispose()


@pytest.mark.asyncio
async def test_evening_reflection_anchors_mental_state_and_shows_summary():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    run, location, agent = _make_boundary_fixture("mental-reflect")
    agent.status = _status({"fear": 0.1})
    async with AsyncSession(engine, expire_on_commit=False) as session:
        session.add_all([run, location, agent])
        await session.commit()
    agent_id = agent.id

    class ReflectingRuntime:
        def __init__(self) -> None:
            self.world_contexts: list[dict] = []

        async def run_reflector(
            self,
            agent_id: str,
            agent_name: str,
            world_context: dict,
            daily_events: list[dict] | None = None,
            runtime_ctx=None,
        ) -> dict | None:
            self.world_contexts.append(dict(world_context))
            return {
                "reflection": "the day felt tense",
                "mood": "anxious",
                "tomorrow_intention": "calm down tomorrow",
            }

    runtime = ReflectingRuntime()
    await run_evening_reflection(
        run_id=run.id,
        tick_no=20,
        world=_FakeWorld(datetime(2026, 3, 2, 21, 55, tzinfo=UTC), 5, "night"),
        engine=engine,
        agent_runtime=runtime,
    )

    assert runtime.world_contexts, "reflector should have run"
    assert runtime.world_contexts[0]["self_mental_state"]["dominant_emotion"] == "fear"

    async with AsyncSession(engine, expire_on_commit=False) as session:
        refreshed = await session.get(Agent, agent_id)

    assert refreshed is not None
    assert refreshed.status["mental_state"]["emotions"] == {
        "joy": 0.0,
        "sadness": 0.3,
        "fear": 0.5,
        "anger": 0.0,
        "arousal": 0.55,
    }
    assert refreshed.status["mental_state"]["last_change"] is None

    await engine.dispose()
