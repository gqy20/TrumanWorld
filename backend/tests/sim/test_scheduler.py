from __future__ import annotations

import asyncio

import pytest

from app.cognition.errors import UpstreamApiUnavailableError
from app.sim.scheduler import SimulationScheduler


@pytest.mark.asyncio
async def test_stop_run_cancels_inflight_callback_and_prevents_next_tick() -> None:
    scheduler = SimulationScheduler()
    tick_started = asyncio.Event()
    callback_cancelled = asyncio.Event()
    ticks: list[str] = []

    async def callback(run_id: str) -> None:
        ticks.append(run_id)
        tick_started.set()
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            callback_cancelled.set()
            raise

    await scheduler.start_run("run-1", interval_seconds=0.01, callback=callback)
    await asyncio.wait_for(tick_started.wait(), timeout=1.0)

    await scheduler.stop_run("run-1")

    await asyncio.wait_for(callback_cancelled.wait(), timeout=1.0)
    await asyncio.sleep(0.05)

    assert ticks == ["run-1"]
    assert not scheduler.is_running("run-1")


@pytest.mark.asyncio
async def test_sqlite_stop_allows_short_tick_to_finish_without_another_tick(monkeypatch):
    from app.infra.settings import get_settings

    monkeypatch.setattr(get_settings(), "database_url", "sqlite+aiosqlite:///:memory:")
    scheduler = SimulationScheduler()
    started = asyncio.Event()
    finished = []

    async def callback(run_id: str) -> None:
        started.set()
        await asyncio.sleep(0.02)
        finished.append(run_id)

    await scheduler.start_run("local", interval_seconds=0.01, callback=callback)
    await asyncio.wait_for(started.wait(), timeout=1)
    await scheduler.stop_run("local")
    assert finished == ["local"]
    assert not scheduler.is_running("local")


@pytest.mark.asyncio
async def test_stop_run_before_first_tick_prevents_auto_advance() -> None:
    scheduler = SimulationScheduler()
    ticks: list[str] = []

    async def callback(run_id: str) -> None:
        ticks.append(run_id)

    await scheduler.start_run("run-2", interval_seconds=0.2, callback=callback)
    await scheduler.stop_run("run-2")
    await asyncio.sleep(0.25)

    assert ticks == []
    assert not scheduler.is_running("run-2")


@pytest.mark.asyncio
async def test_upstream_api_unavailable_pauses_run_immediately() -> None:
    scheduler = SimulationScheduler()
    paused_runs: list[str] = []
    paused = asyncio.Event()

    async def callback(run_id: str) -> None:
        raise UpstreamApiUnavailableError("rate_limit_error")

    async def on_max_errors(run_id: str) -> None:
        paused_runs.append(run_id)
        paused.set()

    await scheduler.start_run(
        "run-3",
        interval_seconds=0.01,
        callback=callback,
        on_max_errors=on_max_errors,
    )

    await asyncio.wait_for(paused.wait(), timeout=1)

    assert paused_runs == ["run-3"]
    assert not scheduler.is_running("run-3")


@pytest.mark.asyncio
async def test_stopping_run_ignores_late_upstream_error(monkeypatch):
    from app.infra.settings import get_settings

    monkeypatch.setattr(get_settings(), "database_url", "sqlite+aiosqlite:///:memory:")
    scheduler = SimulationScheduler()
    started = asyncio.Event()
    release = asyncio.Event()
    paused = []

    async def callback(run_id):
        started.set()
        await release.wait()
        raise UpstreamApiUnavailableError("late failure")

    async def pause(run_id):
        paused.append(run_id)

    await scheduler.start_run("first", 0.01, callback, pause)
    await asyncio.wait_for(started.wait(), 1)
    release.set()
    await scheduler.stop_run("first")
    assert paused == []
