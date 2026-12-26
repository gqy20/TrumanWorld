import pytest
from sqlalchemy import func, select

from app.experiments.checkpoint import Checkpoint, capture, fork
from app.sim.action_resolver import ActionIntent
from app.sim.errors import TickInProgressError
from app.sim.service import SimulationService
from app.sim.tick_lock import acquire_run_tick_lock
from app.store.models import Agent, Event, Memory, SimulationRun
from app.store.repositories import RunRepository
from tests.factories import make_run


@pytest.fixture
async def source(db_session, archive_inserted_test_runs):
    run = make_run("origin", scenario_type="narrative_world")
    run.world_seed = 42
    db_session.add(run)
    await db_session.commit()
    service = SimulationService(db_session)
    await service.seed_demo_run(run.id)
    await service.run_tick(run.id, [ActionIntent(agent_id="origin-alice", action_type="rest")])
    return run.id


@pytest.mark.asyncio
async def test_branches_survive_parent_deletion(db_session, source):
    engine = db_session.bind
    checkpoint = await capture(engine, source)
    a = await fork(engine, checkpoint, label="control")
    b = await fork(engine, checkpoint, label="treatment")
    assert set(a.ids.values()).isdisjoint(b.ids.values())
    await RunRepository(db_session).delete_with_related(await db_session.get(SimulationRun, source))
    await db_session.commit()
    alice = await db_session.get(Agent, a.ids["origin-alice"])
    assert alice.current_location_id.startswith(a.run_id)
    memory = await db_session.scalar(select(Memory).where(Memory.agent_id == alice.id))
    assert (await db_session.get(Event, memory.source_event_id)).run_id == a.run_id
    await SimulationService(db_session).run_tick(
        a.run_id, [ActionIntent(agent_id=alice.id, action_type="rest")]
    )
    assert (await db_session.get(SimulationRun, b.run_id)).current_tick == 1
    assert (await db_session.get(SimulationRun, a.run_id)).current_tick == 2


@pytest.mark.asyncio
async def test_capture_busy_and_atomic_restore(db_session, source, monkeypatch):
    engine = db_session.bind
    async with acquire_run_tick_lock(engine, source):
        with pytest.raises(TickInProgressError):
            await capture(engine, source)
    cp = await capture(engine, source)
    with pytest.raises(ValueError, match="digest"):
        await fork(engine, Checkpoint(cp.data + b"x", cp.digest), label="bad")
    monkeypatch.setattr(
        "app.experiments.checkpoint.snapshot_summary", lambda run: {"status": "invalid"}
    )
    with pytest.raises(ValueError, match="Corrupt"):
        await fork(engine, cp, label="rollback")
    assert await db_session.scalar(select(func.count()).select_from(SimulationRun)) == 1


@pytest.mark.asyncio
async def test_checkpoint_keeps_director_state_and_nested_identity(db_session, source):
    import json

    from app.director.service import DirectorEventService
    from app.store.models import DirectorMemory

    await DirectorEventService(db_session).inject_event(
        run_id=source,
        event_type="shutdown",
        location_id="origin-plaza",
        payload={"duration_ticks": 3},
    )
    engine = db_session.bind
    cp = await capture(engine, source)
    b = await fork(engine, cp, label="same rules")
    run = await db_session.get(SimulationRun, b.run_id)
    assert (
        run.metadata_json["world_effects"]["location_shutdowns"][0]["location_id"]
        == b.ids["origin-plaza"]
    )
    plan = await db_session.scalar(select(DirectorMemory).where(DirectorMemory.run_id == b.run_id))
    assert all(i.startswith(b.run_id) for i in json.loads(plan.target_agent_ids))
    assert run.metadata_json["branch"]["checkpoint"] == cp.digest
    assert run.status == "paused" and "duration_ticks" not in repr(cp)


@pytest.mark.asyncio
async def test_paired_replay_and_director_delta(db_session, source, monkeypatch):
    from app.experiments.replay import compare, run_trial
    from app.infra.settings import get_settings

    monkeypatch.setattr(get_settings(), "director_auto_intervention_enabled", False)
    engine = db_session.bind
    cp = await capture(engine, source)
    baseline = await run_trial(engine, cp, version="original", steps=2, subject="origin-truman")

    async def never(*args, **kwargs):
        pytest.fail("replay called a decision backend")

    monkeypatch.setattr("app.agent.runtime.AgentRuntime.react", never)
    again = await run_trial(
        engine, cp, version="replay", steps=2, replay=baseline, subject="origin-truman"
    )
    assert compare(baseline, again)["changes"] == []
    location = baseline.frames[0]["intents"][0]["agent_id"]
    agent = await db_session.get(Agent, location)
    intervention = {
        0: dict(
            event_type="shutdown",
            location_id=agent.current_location_id,
            payload={"duration_ticks": 2},
        )
    }
    changed = await run_trial(
        engine,
        cp,
        version="closure",
        steps=2,
        replay=baseline,
        commands=intervention,
        subject="origin-truman",
    )
    assert "rules" in compare(baseline, changed)["changes"][0]["fields"]
    with pytest.raises(ValueError):
        await run_trial(engine, cp, version="bad", steps=1, replay=baseline)
