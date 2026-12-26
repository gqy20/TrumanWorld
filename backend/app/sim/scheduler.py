"""Simple scheduler for automatic tick advancement."""

import asyncio
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass, field
from typing import Any

from app.cognition.errors import UpstreamApiUnavailableError
from app.sim.errors import TickInProgressError
from app.infra.logging import (
    bind_log_context,
    create_background_task,
    debug,
    error,
    info,
    reset_log_context,
    warning,
)
from app.infra.settings import get_settings


@dataclass
class ScheduledRun:
    run_id: str
    interval_seconds: float
    callback: Callable[[str], Coroutine[Any, Any, None]]
    task: asyncio.Task[None] | None = None
    callback_task: asyncio.Task[None] | None = None
    consecutive_errors: int = 0
    stop_requested: bool = False
    on_max_errors: Callable[[str], Awaitable[None]] | None = field(default=None, repr=False)


class SimulationScheduler:
    """Manages automatic tick advancement for runs."""

    def __init__(self) -> None:
        self._scheduled: dict[str, ScheduledRun] = {}
        self._lock = asyncio.Lock()

    async def start_run(
        self,
        run_id: str,
        interval_seconds: float,
        callback: Callable[[str], Coroutine[Any, Any, None]],
        on_max_errors: Callable[[str], Awaitable[None]] | None = None,
    ) -> None:
        """Start automatic tick advancement for a run."""
        async with self._lock:
            if run_id in self._scheduled:
                existing = self._scheduled[run_id]
                info(
                    f"Run {run_id} already scheduled (interval={existing.interval_seconds}s), restarting"
                )
                await self._stop_run_locked(run_id)

            info(
                f"Starting scheduler for run {run_id} with interval={interval_seconds}s, active_runs={len(self._scheduled)}"
            )
            scheduled = ScheduledRun(
                run_id=run_id,
                interval_seconds=interval_seconds,
                callback=callback,
                on_max_errors=on_max_errors,
            )
            scheduled.task = create_background_task(
                self._tick_loop(run_id, interval_seconds, callback, on_max_errors),
                name=f"tick-loop-{run_id}",
            )
            self._scheduled[run_id] = scheduled

    async def stop_run(self, run_id: str) -> None:
        """Stop automatic tick advancement for a run."""
        async with self._lock:
            await self._stop_run_locked(run_id)

    async def stop_all(self) -> None:
        """Stop all scheduled runs."""
        async with self._lock:
            run_ids = list(self._scheduled)
            for run_id in run_ids:
                await self._stop_run_locked(run_id)

    async def _stop_run_locked(self, run_id: str) -> None:
        """Internal method to stop a run (must hold lock)."""
        scheduled = self._scheduled.pop(run_id, None)
        if scheduled is not None:
            scheduled.stop_requested = True
        if scheduled and scheduled.task:
            info(f"Stopping scheduler for run {run_id}, remaining_runs={len(self._scheduled)}")
            # Let short SQLite writes finish before cancellation can interrupt the only writer.
            callback = scheduled.callback_task
            if (
                callback
                and not callback.done()
                and (get_settings().database_url or "").startswith("sqlite")
            ):
                await asyncio.wait({callback}, timeout=0.5)
            # The loop awaits the callback directly, so cancellation propagates to it.
            scheduled.task.cancel()
            # Await the task to properly handle cancellation
            # Use timeout to avoid blocking forever if LLM call is stuck
            try:
                await asyncio.wait_for(asyncio.shield(scheduled.task), timeout=2.0)
            except TimeoutError:
                warning(f"Task for run {run_id} did not cancel within 2s, continuing")
            except asyncio.CancelledError:
                pass
            except RuntimeError as e:
                if "cancel scope" not in str(e).lower():
                    error(f"Unexpected error stopping run {run_id}: {e}")

    def is_running(self, run_id: str) -> bool:
        """Check if a run is being automatically scheduled."""
        return run_id in self._scheduled

    def running_count(self) -> int:
        """Return the number of currently scheduled runs."""
        return len(self._scheduled)

    async def _tick_loop(
        self,
        run_id: str,
        interval_seconds: float,
        callback: Callable[[str], Coroutine[Any, Any, None]],
        on_max_errors: Callable[[str], Awaitable[None]] | None = None,
    ) -> None:
        """Main loop for automatic tick advancement."""
        context_token = bind_log_context(component="scheduler", run_id=run_id)
        max_errors = get_settings().scheduler_max_consecutive_errors
        consecutive_errors = 0
        tick_count = 0
        try:
            while True:
                try:
                    await asyncio.sleep(interval_seconds)
                    scheduled = self._scheduled.get(run_id)
                    if (
                        scheduled is None
                        or scheduled.stop_requested
                        or scheduled.task is not asyncio.current_task()
                    ):
                        info(f"Tick loop stopping before next tick for run {run_id}")
                        break
                    tick_count += 1
                    debug(f"Auto-advancing tick #{tick_count} for run {run_id}")

                    # Run callback in a separate task to isolate errors and cancellation.
                    task = create_background_task(callback(run_id), name=f"tick-callback-{run_id}")
                    scheduled.callback_task = task
                    try:
                        await task
                        consecutive_errors = 0
                        debug(f"Tick #{tick_count} completed successfully for run {run_id}")
                    except asyncio.CancelledError:
                        task.cancel()
                        try:
                            await task
                        except asyncio.CancelledError:
                            pass
                        info(f"Tick callback cancelled for run {run_id} (tick #{tick_count})")
                        raise
                    except TickInProgressError:
                        debug(f"Skipping overlapping scheduled tick for run {run_id}")
                    except RuntimeError as exc:
                        if scheduled.stop_requested:
                            break
                        if "cancel scope" in str(exc).lower():
                            debug(f"Tick callback cancel scope error for run {run_id}: {exc}")
                        elif isinstance(exc, UpstreamApiUnavailableError):
                            error(f"Upstream API unavailable for run {run_id}: {exc}")
                            await self._pause_run_immediately(run_id, on_max_errors)
                            break
                        else:
                            error(f"RuntimeError in tick callback for run {run_id}: {exc}")
                            consecutive_errors += 1
                    except Exception as exc:
                        if scheduled.stop_requested:
                            break
                        if isinstance(exc, UpstreamApiUnavailableError):
                            error(f"Upstream API unavailable for run {run_id}: {exc}")
                            await self._pause_run_immediately(run_id, on_max_errors)
                            break
                        error(f"Error in tick callback for run {run_id}: {exc}")
                        consecutive_errors += 1
                    finally:
                        if scheduled.callback_task is task:
                            scheduled.callback_task = None

                    if max_errors > 0 and consecutive_errors >= max_errors:
                        warning(
                            f"Run {run_id} has failed {consecutive_errors} consecutive ticks "
                            f"(max={max_errors}), auto-pausing"
                        )
                        self._scheduled.pop(run_id, None)
                        if on_max_errors is not None:
                            try:
                                await on_max_errors(run_id)
                            except Exception as callback_error:
                                error(
                                    f"on_max_errors callback failed for run {run_id}: "
                                    f"{callback_error}"
                                )
                        break

                except asyncio.CancelledError:
                    info(f"Tick loop cancelled for run {run_id} after {tick_count} ticks")
                    break
                except Exception:
                    error(
                        "Unexpected error in tick loop",
                        exc_info=True,
                        extra={"event": "scheduler_loop_error"},
                    )
                    # Continue running despite errors
        finally:
            reset_log_context(context_token)

    async def _pause_run_immediately(
        self,
        run_id: str,
        on_max_errors: Callable[[str], Awaitable[None]] | None,
    ) -> None:
        warning(f"Auto-pausing run {run_id} immediately due to upstream API unavailability")
        self._scheduled.pop(run_id, None)
        if on_max_errors is not None:
            try:
                await on_max_errors(run_id)
            except Exception as cb_err:
                error(f"on_max_errors callback failed for run {run_id}: {cb_err}")


# Global scheduler instance
_scheduler: SimulationScheduler | None = None


def get_scheduler() -> SimulationScheduler:
    """Get or create the global scheduler instance."""
    global _scheduler
    if _scheduler is None:
        _scheduler = SimulationScheduler()
    return _scheduler
