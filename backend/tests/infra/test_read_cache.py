import asyncio

from app.infra.read_cache import TtlReadCache


async def test_cache_hit_within_ttl_and_reload_after_expiry(monkeypatch):
    now = 10.0
    monkeypatch.setattr("app.infra.read_cache.monotonic", lambda: now)
    cache = TtlReadCache(ttl_seconds=0.2)
    calls = 0

    async def loader():
        nonlocal calls
        calls += 1
        return calls

    assert await cache.get_or_load("k", loader) == 1
    assert await cache.get_or_load("k", loader) == 1
    assert calls == 1
    now += 0.25
    assert await cache.get_or_load("k", loader) == 2
    assert calls == 2


async def test_concurrent_callers_share_one_load():
    cache = TtlReadCache()
    calls = 0
    started = asyncio.Event()

    async def loader():
        nonlocal calls
        calls += 1
        started.set()
        await asyncio.sleep(0.05)
        return "value"

    results = await asyncio.gather(*(cache.get_or_load("k", loader) for _ in range(5)))
    assert results == ["value"] * 5
    assert calls == 1
    assert started.is_set()


async def test_invalidate_drops_value_and_inflight_result():
    cache = TtlReadCache()
    calls = 0
    release = asyncio.Event()

    async def slow_loader():
        nonlocal calls
        calls += 1
        await release.wait()
        return calls

    task = asyncio.create_task(cache.get_or_load("k", slow_loader))
    await asyncio.sleep(0)
    cache.invalidate("k")
    release.set()
    assert await task == 1
    # 失效期间完成的结果不应写回缓存
    assert await cache.get_or_load("k", slow_loader) == 2
    assert calls == 2


async def test_invalidate_prefix_and_loader_error():
    cache = TtlReadCache()
    await cache.get_or_load("world:r1:snapshot", lambda: asyncio.sleep(0, result="s"))
    await cache.get_or_load("world:r1:pulse", lambda: asyncio.sleep(0, result="p"))
    await cache.get_or_load("world:r2:pulse", lambda: asyncio.sleep(0, result="other"))
    cache.invalidate_prefix("world:r1:")
    assert "world:r1:snapshot" not in cache._values
    assert "world:r2:pulse" in cache._values

    async def boom():
        raise ValueError("nope")

    try:
        await cache.get_or_load("bad", boom)
    except ValueError:
        pass
    else:
        raise AssertionError("loader error must propagate")
    assert "bad" not in cache._flights


async def test_new_read_after_invalidation_never_joins_stale_flight():
    cache = TtlReadCache()
    started = asyncio.Event()
    release = asyncio.Event()

    async def previous():
        started.set()
        await release.wait()
        return "before"

    key = "world:r1:snapshot"
    first = asyncio.create_task(cache.get_or_load(key, previous))
    await started.wait()
    cache.invalidate_prefix("world:r1:")
    release.set()
    assert await cache.get_or_load(key, lambda: asyncio.sleep(0, result="after")) == "after"
    assert await first == "before"
    assert await cache.get_or_load(key, previous) == "after"
