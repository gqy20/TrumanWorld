import asyncio

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.scenario.bundle_world.scenario import BundleWorldScenario
from app.sim.action_resolver import ActionIntent
from app.sim.errors import TickInProgressError
from app.sim.service import SimulationService
from app.store.models import Agent, Event, SimulationRun
from app.store.repositories import RunRepository

from .helpers import build_rest_runtime, create_clock_run


async def advance(engine, run_id, tmp_path, *, scheduled):
    runtime = build_rest_runtime(tmp_path)
    intents = [ActionIntent(agent_id=f"{run_id}-agent", action_type="rest")]
    if scheduled:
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
@pytest.mark.usefixtures("archive_inserted_test_runs")
async def test_tick_failure_retry_and_resume_match_other_path(
    db_session, tmp_path, monkeypatch, failed
):
    engine = db_session.bind
    other = "manual" if failed == "scheduled" else "scheduled"
    for run_id in (failed, other):
        await create_clock_run(
            db_session,
            run_id=run_id,
            include_agent=True,
            world_start_time="2026-03-02T11:00:00+00:00",
            world_seed=123,
        )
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
            await advance(engine, failed, tmp_path, scheduled=failed == "scheduled")
    assert await state(engine, failed) == before
    assert await state(engine, other) == before

    for run_id in (failed, other):
        assert (
            await advance(engine, run_id, tmp_path, scheduled=run_id == "scheduled")
        ).tick_no == 1
    async with AsyncSession(engine, expire_on_commit=False) as session:
        repo = RunRepository(session)
        run = await repo.get(failed)
        await repo.update_status(run, "paused")
        await repo.update_status(run, "running")
    for run_id in (failed, other):
        assert (
            await advance(engine, run_id, tmp_path, scheduled=run_id == "scheduled")
        ).tick_no == 2
    result = await state(engine, failed)
    assert result[1] == "work"
    assert [entry[0] for entry in result[-1]] == [1, 2]
    assert result == await state(engine, other)


@pytest.mark.parametrize("scheduled", [True, False])
@pytest.mark.usefixtures("archive_inserted_test_runs")
async def test_manual_and_scheduled_ticks_exclude_each_other_and_release_after_timeout(
    db_session, tmp_path, monkeypatch, scheduled
):
    engine = db_session.bind
    run_id = "midnight"
    await create_clock_run(
        db_session, run_id=run_id, include_agent=True, world_start_time="2026-03-02T23:50:00+00:00"
    )
    await advance(engine, run_id, tmp_path, scheduled=scheduled)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        repo = RunRepository(session)
        await repo.update_status(await repo.get(run_id), "paused")
    async with AsyncSession(engine, expire_on_commit=False) as session:
        repo = RunRepository(session)
        await repo.update_status(await repo.get(run_id), "running")

    before = await state(engine, run_id)

    async def block_after_writes(self, run_id, events):
        assert events and events[0].tick_no == 75
        with pytest.raises(TickInProgressError):
            await asyncio.create_task(advance(engine, run_id, tmp_path, scheduled=not scheduled))
        deadline.reschedule(0)
        await asyncio.sleep(0)

    with monkeypatch.context() as scoped:
        scoped.setattr(BundleWorldScenario, "update_state_from_events", block_after_writes)
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(None) as deadline:
                await advance(engine, run_id, tmp_path, scheduled=scheduled)

    assert await state(engine, run_id) == before
    assert (await advance(engine, run_id, tmp_path, scheduled=not scheduled)).tick_no == 75
    after = await state(engine, run_id)
    assert [(tick, time.isoformat()) for tick, time, *_ in after[-1]] == [
        (74, "2026-03-03T06:00:00"),
        (75, "2026-03-03T06:05:00"),
    ]


@pytest.mark.usefixtures("archive_inserted_test_runs")
async def test_manual_request_preloaded_before_scheduler_reloads_committed_tick(
    db_session, tmp_path
):
    run = await create_clock_run(
        db_session,
        run_id="preloaded",
        include_agent=True,
        world_start_time="2026-03-02T11:00:00+00:00",
    )
    engine = db_session.bind
    assert run.current_tick == 0
    await advance(engine, run.id, tmp_path, scheduled=True)
    # The HTTP route retains its ORM run while the other session commits.
    service = SimulationService(db_session, agent_runtime=build_rest_runtime(tmp_path))
    intents = [ActionIntent(agent_id=f"{run.id}-agent", action_type="rest")]
    result = await service.run_tick(run.id, intents)
    assert result.tick_no == 2
    assert [entry[0] for entry in (await state(engine, run.id))[-1]] == [1, 2]
