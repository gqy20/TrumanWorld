from datetime import datetime, UTC

import pytest
from sqlalchemy import select

from app.agent.memory_cache import MemoryCache
from app.agent.registry import AgentRegistry
from app.agent.runtime import AgentRuntime
from app.infra.settings import get_settings
from app.scenario.bundle_registry import resolve_agents_root_for_scenario
from app.sim.agent_snapshot_builder import build_agent_memory_cache
from app.sim.day_boundary import run_evening_reflection, run_morning_planning
from app.sim.growth import revisions, latest_growth
from app.sim.world import WorldState
from app.store.models import AgentGrowth, Memory, SimulationRun
from app.store.repositories import RunRepository
from scripts.inspect_agent import inspect_agent
from tests.factories import make_run, make_agent, make_event


def proposal(kind, state, event="first", text="PERSONAL"):
    return dict(kind=kind, topic=kind, state=state, content=text, source_event_id=event)


class Resident:
    def __init__(self):
        self.plans = []
        self.proposals = [
            proposal("belief", "believed"),
            dict(proposal("commitment", "open"), due="2026-03-03"),
            proposal("experience", "candidate"),
            proposal("issue", "open"),
        ]

    async def reflect_day(self, invocation, runtime_ctx):
        if invocation.agent_id == "alice":
            self.prompt = invocation.prompt
            self.counts = invocation.event_counts
        return {"reflection": "today", "growth": self.proposals}

    async def plan_day(self, invocation, runtime_ctx):
        self.plans.append(invocation.prompt)
        return None


@pytest.mark.asyncio
async def test_learning_across_days(db_session, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "agent_learning_enabled", True)
    db_session.add_all([make_run("one"), make_run("two")])
    alice = make_agent("one-alice", run_id="one", profile={"agent_config_id": "alice"})
    bob = make_agent("one-bob", run_id="one", profile={"agent_config_id": "bob"})
    db_session.add_all([alice, bob, make_agent("two-alice", run_id="two")])
    db_session.add(
        make_event(
            "first",
            run_id="one",
            event_type="speech",
            tick_no=90,
            actor_agent_id=alice.id,
            payload={"message": "PROMISE_TOMORROW"},
        )
    )
    await db_session.commit()
    model = Resident()
    runtime = AgentRuntime(
        AgentRegistry(resolve_agents_root_for_scenario("narrative_world")), backend=model
    )
    args = dict(run_id="one", engine=db_session.bind, agent_runtime=runtime)

    async def evening(day, tick):
        await run_evening_reflection(
            **args,
            tick_no=tick,
            world=WorldState(current_time=datetime(2026, 3, day, 22, tzinfo=UTC)),
        )

    await evening(2, 100)
    assert "PROMISE_TOMORROW" in model.prompt and "event_id=first" in model.prompt
    await evening(2, 100)
    assert len((await db_session.scalars(select(AgentGrowth))).all()) == 4
    assert not await latest_growth(db_session, "two", [alice.id, "two-alice"])
    assert not await latest_growth(db_session, "one", [bob.id])
    await run_morning_planning(
        **args, tick_no=196, world=WorldState(current_time=datetime(2026, 3, 3, 6, tzinfo=UTC))
    )
    assert sum("PERSONAL" in p for p in model.plans) == 1
    assert any("2026-03-03" in p and "motivation" in p for p in model.plans)
    db_session.add(
        make_event(
            "second", run_id="one", event_type="speech", tick_no=350, actor_agent_id=alice.id
        )
    )
    await db_session.commit()
    model.proposals = [
        proposal("belief", "disputed", "second", "CORRECTED"),
        proposal("commitment", "fulfilled", "second"),
    ]
    await evening(3, 388)
    cache = MemoryCache(
        (await build_agent_memory_cache(session=db_session, run_id="one", agents=[alice]))[alice.id]
    )
    assert len(cache.growth) == 3
    assert cache.recall(query="CORRECTED")[0]["state"] == "disputed"
    assert "fulfilled" not in str(cache.growth)
    report = await inspect_agent(db_session, "one", alice.id, 388)
    assert "PERSONAL" not in str(report) and "CORRECTED" not in str(report)
    assert len(report["growth_timeline"]) == 6
    updated = next(r for r in report["growth_timeline"] if r["state"] == "disputed")
    assert updated["prior_state"] == "believed" and updated["content_changed"]
    assert len((await inspect_agent(db_session, "one", alice.id, 100))["growth_timeline"]) == 4
    monkeypatch.setattr(settings, "agent_learning_enabled", False)
    db_session.add(
        make_event("third", run_id="one", event_type="work", tick_no=600, actor_agent_id=alice.id)
    )
    await db_session.commit()
    model.proposals = [proposal("issue", "resolved", "third")]
    await evening(4, 676)
    assert "CORRECTED" in model.prompt
    assert len((await db_session.scalars(select(AgentGrowth))).all()) == 6
    await RunRepository(db_session).delete_with_related(await db_session.get(SimulationRun, "one"))
    assert not (await db_session.scalars(select(AgentGrowth))).all()


def test_private_growth_rejects_unknown_evidence_invalid_transitions_and_duplicate_topics():
    event = dict(
        event_id="first",
        actor_agent_id="other",
        target_agent_id="self",
        event_type="speech",
        tick_no=3,
    )
    for p in [
        proposal("belief", "believed", "foreign"),
        proposal("commitment", "open"),
        proposal("issue", "resolved"),
        proposal("experience", "enabled"),
        dict(proposal("belief", "believed"), confidence=2),
        dict(proposal("issue", "open"), due="2026-02-31"),
        dict(proposal("issue", "open"), agent_id="other"),
    ]:
        assert not revisions("one", "self", 4, [event], [], [p])
    valid = proposal("issue", "open")
    assert len(revisions("one", "self", 4, [event], [], [valid, valid])) == 1


@pytest.mark.asyncio
async def test_growth_rolls_back_with_reflection(db_session, monkeypatch):
    db_session.add_all(
        [
            make_run("rollback"),
            make_agent("r-alice", run_id="rollback", profile={"agent_config_id": "alice"}),
            make_event(
                "first",
                run_id="rollback",
                actor_agent_id="r-alice",
                event_type="speech",
                payload={"message": "private"},
            ),
        ]
    )
    await db_session.commit()

    async def fail(session, **kwargs):
        assert await session.scalar(select(AgentGrowth.id))
        assert await session.scalar(select(Memory.id))
        raise RuntimeError("rollback")

    monkeypatch.setattr("app.sim.day_boundary._promote_memories_after_reflection", fail)
    monkeypatch.setattr(get_settings(), "agent_learning_enabled", True)
    with pytest.raises(RuntimeError, match="rollback"):
        await run_evening_reflection(
            run_id="rollback",
            tick_no=10,
            world=WorldState(current_time=datetime(2026, 3, 2, 22, tzinfo=UTC)),
            engine=db_session.bind,
            agent_runtime=AgentRuntime(
                AgentRegistry(resolve_agents_root_for_scenario("narrative_world")),
                backend=Resident(),
            ),
        )
    assert not await db_session.scalar(select(AgentGrowth.id))
    assert not await db_session.scalar(select(Memory.id))


def test_growth_migration_roundtrip():
    from importlib.util import module_from_spec, spec_from_file_location
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import create_engine, inspect
    from sqlalchemy.pool import NullPool

    path = Path(__file__).parents[2] / "alembic/versions/20261226_000002_agent_growth.py"
    spec = spec_from_file_location("migration", path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    with create_engine("sqlite://", poolclass=NullPool).begin() as conn:
        module.op = Operations(MigrationContext.configure(conn))
        module.upgrade()
        assert {c["name"] for c in inspect(conn).get_columns("agent_growth")} == set(
            AgentGrowth.__table__.columns.keys()
        )
        module.downgrade()
        assert not inspect(conn).has_table("agent_growth")


@pytest.mark.asyncio
@pytest.mark.parametrize("isolated", [False, True])
@pytest.mark.usefixtures("archive_inserted_test_runs")
async def test_reactor_receives_only_own_growth_and_records_source_ids(
    db_session, monkeypatch, isolated
):
    from app.sim.service import SimulationService
    from app.cognition.types import AgentDecisionResult
    from sqlalchemy.ext.asyncio import AsyncSession

    monkeypatch.setattr(get_settings(), "director_auto_intervention_enabled", False)
    monkeypatch.setattr(get_settings(), "director_backend", "heuristic")
    run = make_run("regression", scenario_type="narrative_world", current_tick=340)
    db_session.add(run)
    await db_session.commit()
    await SimulationService(db_session).seed_demo_run(run.id)
    owner = "regression-truman"
    db_session.add(
        make_event("first", run_id=run.id, tick_no=20, actor_agent_id=owner, event_type="work")
    )
    await db_session.flush()
    db_session.add(
        AgentGrowth(
            id="evidence",
            agent_id=owner,
            run_id=run.id,
            tick_no=30,
            kind="issue",
            topic="follow-up",
            source_event_id="first",
            details={"content": "ONLY_OWNER", "state": "open"},
        )
    )
    await db_session.commit()
    prompts = {}

    class Backend(Resident):
        async def decide_action(self, invocation, runtime_ctx):
            prompts[invocation.agent_id] = invocation.prompt
            runtime_ctx.on_llm_call(
                agent_id=invocation.agent_id,
                task_type="reactor",
                usage={},
                total_cost_usd=None,
                duration_ms=1,
            )
            return AgentDecisionResult(action_type="rest")

    runtime = AgentRuntime(
        AgentRegistry(resolve_agents_root_for_scenario("narrative_world")), backend=Backend()
    )
    async with AsyncSession(db_session.bind, expire_on_commit=False) as session:
        if isolated:
            await SimulationService.create_for_scheduler(runtime).run_tick_isolated(
                run.id, db_session.bind
            )
        else:
            await SimulationService(session, runtime).run_tick(run.id)
    assert len(prompts) > 1
    assert [actor for actor, text in prompts.items() if "ONLY_OWNER" in text] == ["truman"]
    report = await inspect_agent(db_session, run.id, owner, 340)
    assert report["calls"][0]["decision"]["growth_ids"] == ["evidence"]
    assert "ONLY_OWNER" not in str(report)


@pytest.mark.asyncio
async def test_reflection_rejects_evidence_removed_by_context_budget():
    backend = Resident()
    backend.proposals = [proposal("belief", "believed", "old"), proposal("issue", "open", "speech")]
    runtime = AgentRuntime(
        AgentRegistry(resolve_agents_root_for_scenario("narrative_world")), backend=backend
    )
    events = [dict(event_id="old", event_type="work", tick_no=1)]
    events.extend(
        dict(event_id=str(t), event_type="rest", tick_no=t, actor_name="a" * 70)
        for t in range(2, 320)
    )
    events.append(dict(event_id="speech", tick_no=320, event_type="speech", message="kept"))
    result = await runtime.run_reflector("alice", "Alice", {"learning": True}, events)
    assert backend.counts == {"work": 1, "rest": 318, "speech": 1}
    assert "event_id=old" not in backend.prompt and "event_id=speech" in backend.prompt
    assert [p["source_event_id"] for p in result["growth"]] == ["speech"]
