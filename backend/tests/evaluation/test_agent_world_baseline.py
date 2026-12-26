"""Stage A characterization. Synthetic markers only, never save model inputs."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.registry import AgentRegistry
from app.agent.runtime import AgentRuntime
from app.cognition.claude.agent_backend import ClaudeSdkAgentBackend
from app.cognition.langgraph.agent_backend import LangGraphAgentBackend
from app.cognition.types import AgentDecisionResult
from app.infra.settings import get_settings
from app.scenario.bundle_registry import resolve_agents_root_for_scenario
from app.scenario.factory import create_scenario
from app.scenario.types import scenario_agent_key
from app.sim.context import ContextBuilder
from app.sim.world_loader import load_tick_data
from app.sim.perception import build_encounter_candidates
from app.sim.service import SimulationService
from app.sim.tick_orchestrator import TickOrchestrator
from app.store.models import Agent, Event, LlmCall, Memory
from tests.factories import make_event, make_run

PRIVATE = "CAFE_PRIVATE_0910"
RELAY = "ALICE_RETOLD_1030"
PROMISE = "MEET_TOMORROW_1600"
REST = '{"action_type":"rest"}'


@pytest.fixture
def offline_settings(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "false")
    settings = get_settings()
    monkeypatch.setattr(settings, "director_auto_intervention_enabled", False)
    monkeypatch.setattr(settings, "director_backend", "heuristic")
    monkeypatch.setattr(settings, "claude_sdk_isolated_home_enabled", False)
    monkeypatch.setattr(settings, "langgraph_reactor_structured_enabled", False)
    return settings


@pytest.fixture
async def cafe(db_session, offline_settings):
    # 5-minute ticks from 06:00. Alice and Meryl spoke on day 1, Truman arrives on day 2.
    run = make_run(
        "cafe",
        scenario_type="narrative_world",
        current_tick=340,
        metadata_json={"world_start_time": "2026-03-02T06:00:00+00:00"},
    )
    run.world_seed = 42
    db_session.add(run)
    await db_session.commit()
    await SimulationService(db_session).seed_demo_run(run.id)
    truman = await db_session.get(Agent, "cafe-truman")
    alice = await db_session.get(Agent, "cafe-alice")
    db_session.add_all(
        [
            make_event(
                "private",
                run_id=run.id,
                event_type="speech",
                tick_no=38,
                actor_agent_id=alice.id,
                target_agent_id="cafe-spouse",
                location_id=alice.home_location_id,
                visibility="private",
                payload={"message": PRIVATE},
            ),
            Memory(
                id="promise",
                run_id=run.id,
                agent_id=truman.id,
                tick_no=60,
                memory_type="episode",
                memory_category="long_term",
                content=PROMISE,
                related_agent_id=alice.id,
                created_at=datetime(2026, 3, 2, 11, tzinfo=UTC),
            ),
        ]
    )
    await db_session.commit()
    return run, truman, alice


def offline_backend(offline_settings, monkeypatch, provider, requests, lookups):
    monkeypatch.setattr(offline_settings, "agent_backend", provider)

    def capture(prompt):
        text = str(prompt)
        requests.append({tag for tag in (PRIVATE, RELAY, PROMISE) if tag in text})

    if provider == "langgraph":

        class OfflineModel:
            async def ainvoke(self, prompt):
                if "tool_result" in str(prompt):
                    lookups.append(PROMISE in str(prompt) and PRIVATE not in str(prompt))
                else:
                    capture(prompt)
                    if len(requests) == 4 and offline_settings.decision_tools_enabled:
                        return '{"action_type":"tool","payload":{"name":"recall","arguments":{"query":"MEET"}}}'
                return REST

        backend = LangGraphAgentBackend(settings=offline_settings, decision_model=OfflineModel())
    else:
        import claude_agent_sdk
        from mcp.types import CallToolRequest, CallToolRequestParams

        async def query(*, prompt, options):
            capture(prompt)
            server = options.mcp_servers["trumanworld-memory"]["instance"]
            response = await server.request_handlers[CallToolRequest](
                CallToolRequest(
                    params=CallToolRequestParams(name="recall", arguments={"query": "MEET"})
                )
            )
            lookups.append(any(PROMISE in part.text for part in response.root.content))
            yield claude_agent_sdk.ResultMessage(
                subtype="success",
                duration_ms=1,
                duration_api_ms=1,
                is_error=False,
                num_turns=1,
                session_id="offline",
                result=REST,
            )

        monkeypatch.setattr("app.cognition.claude.decision_provider.shutil.which", lambda _: "mock")
        monkeypatch.setattr(claude_agent_sdk, "query", query)
        backend = ClaudeSdkAgentBackend(offline_settings)

    return backend


@pytest.mark.parametrize("mode", ["inline", "isolated"])
@pytest.mark.parametrize("provider", ["langgraph", "claude_sdk"])
@pytest.mark.usefixtures("archive_inserted_test_runs")
async def test_reactor_baseline(db_session, cafe, offline_settings, monkeypatch, mode, provider):
    run, truman, alice = cafe
    requests, lookups, decisions, intents = [], [], [], []
    backend = offline_backend(offline_settings, monkeypatch, provider, requests, lookups)
    decide = backend.decide_action

    async def observe(invocation, runtime_ctx):
        if invocation.agent_id != "truman":
            return AgentDecisionResult(action_type="rest")
        cached = bool(runtime_ctx.memory_cache.recall(query=PROMISE))
        assert cached
        result = await decide(invocation, runtime_ctx)
        decisions.append((runtime_ctx.run_id, runtime_ctx.tick_no, result.action_type))
        return result

    monkeypatch.setattr(backend, "decide_action", observe)
    execute = TickOrchestrator.execute_tick

    def trace(self, **kwargs):
        (intent,) = [i for i in kwargs["intents"] if i.agent_id == truman.id]
        intents.append((kwargs["run_id"], kwargs["current_tick"], intent.action_type))
        return execute(self, **kwargs)

    monkeypatch.setattr(TickOrchestrator, "execute_tick", trace)
    engine = db_session.bind
    for offset in range(4):
        if offset == 1:
            truman.current_location_id = alice.home_location_id
        if offset == 3:
            # Evict only from the six-record prompt, not from the 24-record cache.
            db_session.add_all(
                Memory(
                    id=f"recent-{i}",
                    run_id=run.id,
                    agent_id=truman.id,
                    tick_no=310 + i,
                    memory_type="episode",
                    memory_category="short_term",
                    content=f"ROUTINE_{i}",
                    created_at=datetime(2026, 3, 3, 8, i, tzinfo=UTC),
                )
                for i in range(6)
            )
        if offset == 2:
            db_session.add(
                make_event(
                    "relay",
                    run_id=run.id,
                    event_type="speech",
                    tick_no=342,
                    actor_agent_id=alice.id,
                    target_agent_id=truman.id,
                    location_id=alice.home_location_id,
                    payload={"message": RELAY},
                )
            )
        await db_session.commit()
        runtime = AgentRuntime(
            AgentRegistry(resolve_agents_root_for_scenario(run.scenario_type)), backend=backend
        )
        async with AsyncSession(engine, expire_on_commit=False) as session:
            if mode == "inline":
                result = await SimulationService(session, runtime).run_tick(run.id)
            else:
                result = await SimulationService.create_for_scheduler(runtime).run_tick_isolated(
                    run.id, engine
                )
            calls = (
                await session.scalars(
                    select(LlmCall).where(
                        LlmCall.run_id == run.id,
                        LlmCall.agent_id == truman.id,
                        LlmCall.tick_no == 340 + offset,
                    )
                )
            ).all()
            (call,) = [row for row in calls if row.node_name != "tool_request"]
            event = (
                await session.scalars(
                    select(Event).where(
                        Event.run_id == run.id,
                        Event.actor_agent_id == truman.id,
                        Event.tick_no == result.tick_no,
                        Event.event_type == "rest",
                    )
                )
            ).one()
            from scripts.inspect_agent import inspect_agent

            report = await inspect_agent(session, run.id, truman.id, 340 + offset)
            assert {row["id"] for row in report["calls"]} == {c.id for c in calls}
            if offset == 3:
                assert "promise" not in call.decision_report["memory_ids"]
                assert "promise" in call.decision_report["calls"][0]["matched_ids"]
            assert {"id": event.id, "type": "rest"} in report["actor_events_next_tick"]
            assert PRIVATE not in str(report) and RELAY not in str(report)
            assert call.decision_report["proposed"] == call.decision_report["intent"] == "rest"
            assert call.decision_report["outcome"] == "accepted"
            assert call.decision_report["action"] == "rest"
            assert PROMISE not in str(call.decision_report)
            assert call.status == "success"
            assert call.backend == provider
            assert call.task_type == "reactor"
            assert (
                decisions[offset]
                == intents[offset]
                == (call.run_id, call.tick_no, event.event_type)
            )
            assert event.tick_no == call.tick_no + 1
    assert requests == [
        {PROMISE},  # Still at home.
        {PROMISE},  # Arrival does not confer access to yesterday's private speech.
        {RELAY, PROMISE},  # Only the retelling is observable.
        {RELAY},  # Promise still in the cache but outside the prompt window.
    ]
    assert lookups == ([True] * 4 if provider == "claude_sdk" else [True])


@pytest.mark.usefixtures("archive_inserted_test_runs")
async def test_seeded_encounters_and_activities_are_run_independent(db_session, offline_settings):
    schedules = []
    durations = []
    for prefix in ("baseline-a", "baseline-b"):
        run = make_run(prefix, scenario_type="narrative_world", tick_minutes=5)
        run.world_seed = 42
        db_session.add(run)
        await db_session.commit()
        await SimulationService(db_session).seed_demo_run(prefix)
        manual = await ContextBuilder(db_session).load_world(prefix, run, run.tick_minutes)
        scheduled = await load_tick_data(
            session=db_session,
            run_id=prefix,
            scenario=create_scenario(run.scenario_type, db_session),
        )
        for world in (manual, scheduled.world):
            assert world.world_seed == 42
            alice, truman = f"{prefix}-alice", f"{prefix}-truman"
            world.agents = {key: world.agents[key] for key in (alice, truman)}
            world.agents[truman].location_id = world.agents[alice].location_id
            ticks = []
            for tick in range(12):
                world.current_tick = tick
                for pair in build_encounter_candidates(world, world.social_spatial_config):
                    assert {pair.agent_id, pair.target_agent_id} == {alice, truman}
                    ticks.append(tick)
            schedules.append(ticks)
            activity = world.start_agent_activity(alice, "drink_coffee")
            assert activity.agent_id == alice
            durations.append([step.duration_seconds for step in activity.steps])
    assert durations[0] and all(d == durations[0] for d in durations), durations
    assert schedules[0] and all(s == schedules[0] for s in schedules), schedules


def test_scenario_agent_key_preserves_hyphens_and_prioritizes_declared_identity():
    assert (
        scenario_agent_key({"agent_config_id": "coffee-owner"}, "run-a-123", "run-a")
        == "coffee-owner"
    )
    assert scenario_agent_key({}, "run-a-coffee-owner", "run-a") == "coffee-owner"
    assert (
        scenario_agent_key(None, "other-run-a-coffee-owner", "run-a") == "other-run-a-coffee-owner"
    )
