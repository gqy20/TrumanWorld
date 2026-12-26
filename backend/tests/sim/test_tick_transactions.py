from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest

from app.sim.runner import TickResult
from app.sim.action_resolver import ActionResult
from app.sim.persistence import PersistenceManager
from app.sim.world import WorldState
from app.store.models import SimulationRun


@pytest.mark.asyncio
async def test_persist_does_not_write_events_when_location_persistence_fails(
    db_session, monkeypatch
):
    run = SimulationRun(
        id="run-coordinator-location-fails",
        name="coordinator-location-fails",
        status="running",
        current_tick=0,
        tick_minutes=5,
    )
    db_session.add(run)
    await db_session.commit()
    run_id = run.id

    persist_tick_events = AsyncMock()
    manager = PersistenceManager(db_session)
    manager.add_tick_events = persist_tick_events
    monkeypatch.setattr(
        db_session, "flush", AsyncMock(side_effect=RuntimeError("location persistence failed"))
    )
    result = TickResult(
        tick_no=1,
        world_time=datetime(2026, 3, 2, 6, 5, tzinfo=UTC).isoformat(),
        tick_delta=1,
        accepted=[ActionResult(True, "rest", "accepted", {})],
        rejected=[],
    )
    world = WorldState(current_time=datetime(2026, 3, 2, 6, 0, tzinfo=UTC), current_tick=0)

    with pytest.raises(RuntimeError, match="location persistence failed"):
        await manager.persist_tick_results(run_id, result, world, result.tick_no)

    await db_session.rollback()
    monkeypatch.undo()
    refreshed_run = await db_session.get(SimulationRun, run_id)

    assert refreshed_run is not None
    assert refreshed_run.current_tick == 0
    persist_tick_events.assert_not_awaited()


@pytest.mark.asyncio
async def test_persist_reuses_existing_transaction_without_committing_pending_changes(db_session):
    run = SimulationRun(
        id="run-coordinator-existing-transaction",
        name="original",
        status="running",
        current_tick=0,
        tick_minutes=5,
    )
    db_session.add(run)
    await db_session.commit()
    run_id = run.id

    run.name = "pending-change"

    async def fail_tick_events(*_args, **_kwargs) -> None:
        raise RuntimeError("event persistence failed")

    manager = PersistenceManager(db_session)
    manager.add_tick_events = fail_tick_events
    result = TickResult(
        tick_no=1,
        world_time=datetime(2026, 3, 2, 6, 5, tzinfo=UTC).isoformat(),
        tick_delta=1,
        accepted=[ActionResult(True, "rest", "accepted", {})],
        rejected=[],
    )
    world = WorldState(current_time=datetime(2026, 3, 2, 6, 0, tzinfo=UTC), current_tick=0)

    with pytest.raises(RuntimeError, match="event persistence failed"):
        await manager.persist_tick_results(run_id, result, world, result.tick_no)

    await db_session.rollback()
    refreshed_run = await db_session.get(SimulationRun, run_id)

    assert refreshed_run is not None
    assert refreshed_run.name == "original"
    assert refreshed_run.current_tick == 0
