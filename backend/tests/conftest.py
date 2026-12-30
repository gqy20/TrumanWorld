from collections.abc import AsyncIterator
from ipaddress import ip_address
import random
import socket

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.infra.db import Base, get_db_session
from app.infra.settings import get_settings
from app.main import create_app
from app.sim.scheduler import get_scheduler


@pytest.fixture(autouse=True)
def isolated_unit_test(request, monkeypatch):
    if request.node.get_closest_marker("integration"):
        yield
        return

    def check_host(host):
        if host is None or host in ("localhost", b"localhost"):
            return
        try:
            if ip_address(host.decode() if isinstance(host, bytes) else host).is_loopback:
                return
        except ValueError:
            pass
        pytest.fail("External network disabled in unit tests. Use MockTransport or a fake SDK.")

    resolve = socket.getaddrinfo

    def local_addresses(host, *args, **kwargs):
        check_host(host)
        return resolve(host, *args, **kwargs)

    def local_only(connect):
        def checked(sock, address):
            if sock.family in (socket.AF_INET, socket.AF_INET6):
                check_host(address[0])
            return connect(sock, address)

        return checked

    monkeypatch.setattr(socket, "getaddrinfo", local_addresses)
    monkeypatch.setattr(socket.socket, "connect", local_only(socket.socket.connect))
    monkeypatch.setattr(socket.socket, "connect_ex", local_only(socket.socket.connect_ex))
    monkeypatch.setenv("TRUMANWORLD_WORLD_SEED", "0")
    monkeypatch.setenv("TRUMANWORLD_LLM_API_KEY", "test-key")
    previous = random.getstate()
    random.seed(42)
    try:
        yield
    finally:
        random.setstate(previous)


@pytest_asyncio.fixture
async def db_session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
    )

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async with session_factory() as session:
        yield session

    await engine.dispose()


@pytest_asyncio.fixture
async def client(db_session: AsyncSession) -> AsyncIterator[AsyncClient]:
    app = create_app()

    async def override_get_db_session() -> AsyncIterator[AsyncSession]:
        yield db_session

    app.dependency_overrides[get_db_session] = override_get_db_session

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as http_client:
        yield http_client

    app.dependency_overrides.clear()


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(autouse=True)
def default_agent_backend(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("TRUMANWORLD_AGENT_BACKEND", "heuristic")
    monkeypatch.setenv("TRUMANWORLD_DYNAMIC_RULE_PROPOSALS_ENABLED", "false")
    monkeypatch.setenv("TRUMANWORLD_DYNAMIC_RULE_AUTO_REVIEW_ENABLED", "false")
    monkeypatch.setenv("TRUMANWORLD_DYNAMIC_RULE_LLM_REVIEW_ENABLED", "false")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest_asyncio.fixture(autouse=True)
async def cleanup_scheduler():
    yield
    await get_scheduler().stop_all()


@pytest.fixture(autouse=True)
def clear_world_read_cache():
    from app.infra.read_cache import WORLD_READ_CACHE

    WORLD_READ_CACHE.invalidate_prefix("world:")
    yield
    WORLD_READ_CACHE.invalidate_prefix("world:")


@pytest.fixture
def archive_inserted_test_runs():
    """Give directly inserted ORM fixtures the same snapshot as the create-run route."""
    from sqlalchemy import event
    from app.store.models import SimulationRun
    from app.scenario.bundle_registry import get_scenario_bundle, resolve_default_scenario_id
    from app.scenario.run_snapshot import freeze_configuration

    def archive(mapper, connection, run):
        if "run_snapshot" in (run.metadata_json or {}):
            return
        run.scenario_type = run.scenario_type or resolve_default_scenario_id()
        run.tick_minutes = run.tick_minutes if run.tick_minutes is not None else 5
        bundle = get_scenario_bundle(run.scenario_type)
        if bundle:
            freeze_configuration(run, bundle.root)

    event.listen(SimulationRun, "before_insert", archive)
    try:
        yield
    finally:
        event.remove(SimulationRun, "before_insert", archive)
