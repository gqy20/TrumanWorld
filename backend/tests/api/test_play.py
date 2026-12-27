import pytest
from sqlalchemy import select
from app.infra.settings import get_settings
from app.sim.action_resolver import ActionIntent
from app.sim.service import SimulationService
from app.sim.tick_lock import acquire_run_tick_lock
from app.sim.tick_orchestrator import TickOrchestrator
from app.store.models import PlaySession, Event, SimulationRun
from app.experiments.checkpoint import capture, fork

pytestmark = pytest.mark.asyncio
ADMIN = {"X-Demo-Admin-Password": "control-password"}


@pytest.fixture
def protected(monkeypatch):
    monkeypatch.setattr(get_settings(), "play_sessions_enabled", True)
    monkeypatch.setattr(get_settings(), "demo_admin_password", "control-password")


async def create(client, extra=0):
    response = await client.post(
        "/api/runs",
        headers=ADMIN,
        json=dict(
            name="Play", scenario_type="narrative_world", auto_start=False, ordinary_residents=extra
        ),
    )
    return "/api/runs/" + response.raise_for_status().json()["id"]


async def grant(client, path, role, **kwargs):
    response = await client.post(
        path + "/play/sessions", headers=ADMIN, json=dict(role=role, **kwargs)
    )
    data = response.raise_for_status().json()
    assert response.headers["cache-control"] == "no-store"
    return {"Authorization": "Bearer " + data["token"]}, data["agent_id"]


@pytest.mark.parametrize("extra", [0, 6, 24])
async def test_scoped_view_exclusive_takeover_and_director(client, protected, extra):
    path = await create(client, extra)
    play = path + "/play"
    assert (await client.post(play + "/sessions", json={"role": "director"})).status_code == 401
    observer, _ = await grant(client, path, "observer")
    player, actor = await grant(client, path, "truman")
    assert (
        await client.post(play + "/sessions", json=dict(role="truman"), headers=ADMIN)
    ).status_code == 409
    assert (
        await client.post(
            play + "/sessions", json=dict(role="resident", agent_id=actor), headers=ADMIN
        )
    ).status_code == 403
    world = (await client.get(path + "/world", headers=ADMIN)).raise_for_status().json()
    assert actor == world["subject_agent_id"]
    everyone = (await client.get(play + "/view", headers=observer)).raise_for_status().json()
    assert len(everyone["agents"]) == 6 + extra
    peer = next(a["id"] for a in everyone["agents"] if a["id"] != actor)
    resident, _ = await grant(client, path, "resident", agent_id=peer)
    director, _ = await grant(client, path, "director")
    cafe = next(p["id"] for p in world["locations"] if p["location_type"] == "cafe")
    intervention = dict(event_type="power_outage", location_id=cafe, duration_ticks=2)
    for headers in [player, resident, observer]:
        assert (
            await client.post(play + "/interventions", headers=headers, json=intervention)
        ).status_code == 403
        for endpoint in [
            "/world",
            "/director/memories",
            "/director/interventions",
            "/events/public?since_tick=0&through_tick=1",
        ]:
            assert (await client.get(path + endpoint, headers=headers)).status_code == 401
    assert (await client.get(path + "/world")).status_code == 401
    for headers in [observer, director]:
        assert (
            await client.post(play + "/actions", headers=headers, json=dict(tick=0, action="work"))
        ).status_code == 403
    assert (
        await client.post(play + "/interventions", headers=director, json=intervention)
    ).raise_for_status().json()["status"] == "queued"
    for headers, controlled in [(player, actor), (resident, peer)]:
        view = (await client.get(play + "/view", headers=headers)).raise_for_status().json()
        assert set(view) == {"tick", "role", "agent_id", "agents", "locations", "pending"}
        assert all(set(a) == {"id", "name", "location_id"} for a in view["agents"])
        assert all(set(p) == {"id", "name"} for p in view["locations"])
        where = next(a["location_id"] for a in everyone["agents"] if a["id"] == controlled)
        assert view["agents"] == [a for a in everyone["agents"] if a["location_id"] == where]
        assert (
            await client.post(
                play + "/actions", headers=headers, json=dict(tick=0, action="rest", agent_id=peer)
            )
        ).status_code == 422
        assert (
            await client.post(
                play + "/actions",
                headers=headers,
                json=dict(tick=0, action="move", location_id="foreign"),
            )
        ).status_code == 404
        assert (
            await client.post(
                play + "/actions",
                headers=headers,
                json=dict(tick=0, action="move", location_id=cafe),
            )
        ).status_code == 200


@pytest.mark.parametrize("isolated", [False, True])
async def test_command_once_lock_release_expiry_and_fork(
    client, db_session, protected, monkeypatch, isolated
):
    path = await create(client)
    key = path.split("/")[-1]
    play = path + "/play"
    player, actor = await grant(client, path, "truman")
    service = SimulationService(db_session)
    engine = db_session.bind
    decisions = []

    async def decide(self, *, agent_id, **kwargs):
        decisions.append(agent_id)
        return ActionIntent(agent_id, "rest")

    monkeypatch.setattr(TickOrchestrator, "decide_intent_for_agent", decide)

    async def tick(intents=None):
        await db_session.commit()
        if isolated:
            await service.run_tick_isolated(key, engine, intents)
        else:
            await service.run_tick(key, intents)
        db_session.expire_all()

    command = dict(action="rest", tick=0)
    async with acquire_run_tick_lock(engine, key):
        assert (
            await client.post(play + "/actions", json=command, headers=player)
        ).status_code == 409
    assert (await client.post(play + "/actions", json=command, headers=player)).status_code == 200
    assert (await client.post(play + "/actions", json=command, headers=player)).status_code == 409
    assert (await client.get(play + "/view", headers=player)).json()["pending"]
    await db_session.commit()
    branch = await fork(engine, await capture(engine, key), label="play")
    assert (
        await client.get("/api/runs/" + branch.run_id + "/play/view", headers=player)
    ).status_code == 401
    assert not await db_session.scalar(
        select(PlaySession).where(PlaySession.run_id == branch.run_id)
    )
    await tick()
    assert decisions and actor not in decisions
    events = list(
        await db_session.scalars(
            select(Event).where(Event.actor_agent_id == actor, Event.event_type == "rest")
        )
    )
    assert len(events) == 1
    assert not (await client.get(play + "/view", headers=player)).json()["pending"]
    assert (await client.post(play + "/actions", json=command, headers=player)).status_code == 409
    await tick([ActionIntent(actor, "rest")])
    assert not await db_session.scalar(
        select(Event).where(
            Event.tick_no == 2, Event.actor_agent_id == actor, Event.event_type == "rest"
        )
    )
    assert (await client.post(play + "/heartbeat", headers=player)).status_code == 200
    assert (await client.delete(play + "/sessions/current", headers=player)).status_code == 200
    assert (await client.get(play + "/view", headers=player)).status_code == 401
    await tick()
    assert actor in decisions
    decisions.clear()
    player, _ = await grant(client, path, "truman")
    lease = await db_session.scalar(select(PlaySession).where(PlaySession.run_id == key))
    current = (await client.get(play + "/view", headers=player)).json()["tick"]
    assert (
        await client.post(play + "/actions", headers=player, json=dict(tick=current, action="work"))
    ).status_code == 200
    lease.expires = 1
    await db_session.commit()
    assert (await client.post(play + "/heartbeat", headers=player)).status_code == 401
    await tick()
    assert actor in decisions
    assert not await db_session.scalar(
        select(Event).where(
            Event.actor_agent_id == actor, Event.tick_no > current, Event.event_type == "work"
        )
    )
    replacement, _ = await grant(client, path, "truman")
    assert not (await client.get(play + "/view", headers=replacement)).json()["pending"]


async def test_rollback_retries_player_input(client, protected, db_session, monkeypatch):
    from app.sim.town import TownTick

    path = await create(client)
    key = path.split("/")[-1]
    player, actor = await grant(client, path, "truman")
    assert (
        await client.post(path + "/play/actions", headers=player, json=dict(tick=0, action="rest"))
    ).status_code == 200

    async def fail(self):
        raise ValueError("rollback")

    service = SimulationService(db_session)
    with monkeypatch.context() as patch:
        patch.setattr(TownTick, "save", fail)
        with pytest.raises(ValueError, match="rollback"):
            await service.run_tick(key, [])
    assert (await db_session.get(SimulationRun, key)).current_tick == 0
    assert (await client.get(path + "/play/view", headers=player)).json()["pending"]
    await service.run_tick(key, [])
    assert (
        len(
            list(
                await db_session.scalars(
                    select(Event).where(Event.actor_agent_id == actor, Event.event_type == "rest")
                )
            )
        )
        == 1
    )


async def test_default_off_keeps_legacy_world(client):
    path = await create(client)
    assert (await client.get(path + "/world")).status_code == 200
    assert (
        await client.post(path + "/play/sessions", headers=ADMIN, json={"role": "observer"})
    ).status_code == 404


async def test_play_migration_roundtrip():
    from importlib.util import module_from_spec, spec_from_file_location
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import create_engine, inspect

    path = Path(__file__).parents[2] / "alembic/versions/20261227_000001_play_sessions.py"
    spec = spec_from_file_location("migration", path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    with create_engine("sqlite://").begin() as conn:
        conn.exec_driver_sql("CREATE TABLE simulation_runs (id varchar(36) primary key)")
        conn.exec_driver_sql("INSERT INTO simulation_runs VALUES ('old')")
        module.op = Operations(MigrationContext.configure(conn))
        module.upgrade()
        inspector = inspect(conn)
        assert {c["name"] for c in inspector.get_columns("play_sessions")} == set(
            PlaySession.__table__.columns.keys()
        )
        assert inspector.get_indexes("play_sessions")[0]["unique"]
        module.downgrade()
        assert not inspect(conn).has_table("play_sessions")
        assert conn.exec_driver_sql("SELECT id FROM simulation_runs").scalar() == "old"
