from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from time import monotonic
from typing import Any


class TtlReadCache:
    """Short-lived read cache with single-flight loading; writers invalidate explicitly."""

    def __init__(self, ttl_seconds: float = 15.0, max_entries: int = 256) -> None:
        self._ttl = ttl_seconds
        self._max_entries = max_entries
        self._values: dict[str, tuple[float, Any]] = {}
        self._flights: dict[str, tuple[int, asyncio.Task[Any]]] = {}
        self._generations: dict[str, int] = {}

    async def get_or_load(
        self, key: str, loader: Callable[[], Awaitable[Any]]
    ) -> Any:
        hit = self._values.get(key)
        if hit is not None and hit[0] > monotonic():
            return hit[1]
        flight = self._flights.get(key)
        if flight is not None:
            return await asyncio.shield(flight[1])
        generation = self._generations.get(key, 0)
        task = asyncio.create_task(loader())
        self._flights[key] = (generation, task)
        try:
            value = await asyncio.shield(task)
        except BaseException:
            self._flights.pop(key, None)
            raise
        self._flights.pop(key, None)
        # 加载期间若被写者失效，丢弃本次结果，避免把旧数据写回缓存
        if self._generations.get(key, 0) == generation:
            self._values[key] = (monotonic() + self._ttl, value)
            if len(self._values) > self._max_entries:
                oldest = min(self._values, key=lambda item: self._values[item][0])
                del self._values[oldest]
        return value

    def invalidate(self, *keys: str) -> None:
        for key in keys:
            self._values.pop(key, None)
            self._generations[key] = self._generations.get(key, 0) + 1

    def invalidate_prefix(self, prefix: str) -> None:
        keys = {key for key in self._values if key.startswith(prefix)}
        keys.update(key for key in self._flights if key.startswith(prefix))
        self.invalidate(*keys)


WORLD_READ_CACHE = TtlReadCache()


def world_snapshot_key(run_id: str) -> str:
    return f"world:{run_id}:snapshot"


def world_pulse_key(run_id: str) -> str:
    return f"world:{run_id}:pulse"


def invalidate_world_reads(run_id: str) -> None:
    WORLD_READ_CACHE.invalidate_prefix(f"world:{run_id}:")
