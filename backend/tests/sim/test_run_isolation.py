import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.scenario.bundle_world.scenario import BundleWorldScenario
from app.sim.action_resolver import ActionIntent
from app.sim.service import SimulationService
from app.store.models import Agent, Event, SimulationRun
from app.store.repositories import RunRepository

from .helpers import build_rest_runtime, create_clock_run


async def advance(engine, run_id, tmp_path):
    runtime = build_rest_runtime(tmp_path)
    intents = [ActionIntent(agent_id=f"{run_id}-agent", action_type="rest")]
    if run_id == "scheduled":
        service = SimulationService.create_for_scheduler(runtime)
        return await service.run_tick_isolated(run_id, engine, intents)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        return await SimulationService(session, agent_runtime=runtime).run_tick(run_id, intents)


async def state(engine, run_id):
    async with AsyncSession(engine) as session:
        run = await session.get(SimulationRun, run_id)
        agent = await session.get(Agent, f"{run_id}-agent")
        events = await session.scalars(
            select(Event).where(Event.run_id == run_id).order_by(Event.tick_no)
        )
        # Exclude generated IDs and wall-clock times, compare world time and payloads.
        history = []
        for event in events:
            assert event.actor_agent_id == agent.id
            payload = dict(event.payload)
            assert payload.pop("agent_id") == agent.id
            assert payload.pop("location_id") == agent.current_location_id
            history.append((event.tick_no, event.world_time, event.event_type, payload))
        assert agent.current_location_id == f"{run_id}-home"
        return (
            run.current_tick,
            agent.current_goal,
            agent.activity,
            agent.movement,
            agent.status,
            history,
        )


@pytest.mark.parametrize("failed", ["manual", "scheduled"])
async def test_tick_failure_retry_and_resume_match_other_path(
    db_session, tmp_path, monkeypatch, failed
):
    engine = db_session.bind
    other = "manual" if failed == "scheduled" else "scheduled"
    for run_id in (failed, other):
        run = await create_clock_run(
            db_session,
            run_id=run_id,
            include_agent=True,
            world_start_time="2026-03-02T11:00:00+00:00",
        )
        run.world_seed = 123
        agent = await db_session.get(Agent, f"{run_id}-agent")
        agent.current_plan = {"morning": "work"}
        await db_session.commit()

    before = await state(engine, failed)

    async def fail_after_events(self, run_id, events):
        assert events
        raise RuntimeError("scenario failed")

    with monkeypatch.context() as scoped:
        scoped.setattr(BundleWorldScenario, "update_state_from_events", fail_after_events)
        with pytest.raises(RuntimeError, match="scenario failed"):
            await advance(engine, failed, tmp_path)
    assert await state(engine, failed) == before
    assert await state(engine, other) == before

    for run_id in (failed, other):
        assert (await advance(engine, run_id, tmp_path)).tick_no == 1
    async with AsyncSession(engine, expire_on_commit=False) as session:
        repo = RunRepository(session)
        run = await repo.get(failed)
        await repo.update_status(run, "paused")
        await repo.update_status(run, "running")
    for run_id in (failed, other):
        assert (await advance(engine, run_id, tmp_path)).tick_no == 2
    result = await state(engine, failed)
    assert result[1] == "work"
    assert [entry[0] for entry in result[-1]] == [1, 2]
    assert result == await state(engine, other)
