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


async def test_offline_drink_followup():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from app.sim.investigation import chat, topic

    session = AsyncMock()
    session.get.return_value = SimpleNamespace(name="街角", occupation="")
    session.scalar.return_value = None
    args = session, SimpleNamespace(id="town", current_tick=3), "peer", "actor", "site"
    assert topic("你好") == "greet"
    assert topic("咖啡馆停电了吗") == "incident"
    first = await chat(*args, topic("你好，你喜欢喝什么？"))
    session.scalar.return_value = SimpleNamespace(metadata_json={"topic": "drink"})
    second = await chat(*args, topic("咖啡呢？"))
    assert "手冲咖啡" in first and "不加糖" in second


async def test_environment_requires_director_and_current_tick(client, protected, db_session):
    path = await create(client)
    director, _ = await grant(client, path, "director")
    player, _ = await grant(client, path, "truman")

    async def post(headers, action, tick=0):
        return (
            await client.post(
                path + "/play/environment", headers=headers, json=dict(tick=tick, action=action)
            )
        ).status_code

    assert await post(player, "rain") == 403
    assert await post(director, "rain", 1) == 409
    assert await post(director, "rain") == 200
    assert (await client.get(path + "/play/view", headers=player)).json()["weather"] == "rain"
    assert await post(director, "restock") == 409
    run = await db_session.get(SimulationRun, path.split("/")[-1], populate_existing=True)
    run.metadata_json = {**run.metadata_json, "play": {"supply": {"cafe": 0}}}
    await db_session.commit()
    assert await post(director, "restock") == 200
    assert await post(director, "restock") == 409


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
        assert set(view) == {
            "tick",
            "role",
            "agent_id",
            "agents",
            "locations",
            "pending",
            "clues",
            "feedback",
            "profile",
            "reply",
            "nearby_ids",
            "history",
            "relations",
            "inventory",
            "weather",
            "can_investigate",
        }
        assert all(
            set(a)
            == {"id", "name", "location_id"}
            | ({"position_meters"} if a["id"] == controlled else set())
            for a in view["agents"]
        )
        assert all(set(p) == {"id", "name", "x", "y", "position_meters"} for p in view["locations"])
        where = next(a["location_id"] for a in everyone["agents"] if a["id"] == controlled)
        me = next(a for a in view["agents"] if a["id"] == controlled)
        assert len(me.pop("position_meters")) == 3
        rooms = {a["id"]: a["room_id"] for a in world["agents"]}
        assert view["agents"] == [
            a
            for a in everyone["agents"]
            if a["location_id"] == where and rooms[a["id"]] == rooms[controlled]
        ]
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
    from sqlalchemy.pool import NullPool

    path = Path(__file__).parents[2] / "alembic/versions/20261227_000001_play_sessions.py"
    spec = spec_from_file_location("migration", path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    with create_engine("sqlite://", poolclass=NullPool).begin() as conn:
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


@pytest.mark.parametrize("isolated", [True, False])
async def test_outage_walk_investigate_and_ask_only_local_witness(
    client, protected, db_session, isolated
):
    from app.store.models import Memory, Relationship
    from app.experiments.checkpoint import capture, fork

    path = await create(client)
    play = path + "/play"
    key = path.split("/")[-1]
    player, actor = await grant(client, path, "truman")
    director, _ = await grant(client, path, "director")
    observer, _ = await grant(client, path, "observer")
    service = SimulationService(db_session)
    engine = db_session.bind

    async def tick():
        await db_session.commit()
        if isolated:
            await service.run_tick_isolated(key, engine, [])
        else:
            await service.run_tick(key, [])
        db_session.expire_all()

    async def view(token=player):
        return (await client.get(play + "/view", headers=token)).raise_for_status().json()

    async def submit(action, token=player, status=200, **fields):
        response = await client.post(
            play + "/actions",
            headers=token,
            json=dict(tick=(await view(token))["tick"], action=action, **fields),
        )
        assert response.status_code == status, response.text

    world = (await client.get(path + "/world", headers=ADMIN)).raise_for_status().json()
    plaza = next(p["id"] for p in world["locations"] if p["location_type"] == "plaza")
    origin = next(a["location_id"] for a in (await view())["agents"] if a["id"] == actor)
    peer = next(a["id"] for a in (await view(observer))["agents"] if a["location_id"] != origin)
    resident, _ = await grant(client, path, "resident", agent_id=peer)
    assert not (await view())["clues"]
    await submit("ask", agent_id=peer, status=409)
    await submit("ask", agent_id=actor, status=409)
    await submit("ask", agent_id="other-run", status=409)
    await submit("ask", status=422)
    await submit("investigate", token=observer, status=403)
    await submit("investigate", token=director, status=403)
    assert (
        await client.post(
            play + "/interventions",
            headers=director,
            json=dict(event_type="power_outage", location_id=plaza, duration_ticks=18),
        )
    ).status_code == 200
    await submit("investigate")
    await tick()
    assert (await view())["feedback"] == "现场没有发现异常。"
    assert not (await view())["clues"]
    for token, controlled in [(player, actor), (resident, peer)]:
        if (
            next(a["location_id"] for a in (await view(token))["agents"] if a["id"] == controlled)
            != plaza
        ):
            await submit("move", token, location_id=plaza)
    for _ in range(9):
        await tick()
        scene = await view()
        assert len(next(a["position_meters"] for a in scene["agents"] if a["id"] == actor)) == 3
        if {actor, peer} <= {a["id"] for a in scene["agents"] if a["location_id"] == plaza}:
            break
    assert {actor, peer} <= {a["id"] for a in scene["agents"] if a["location_id"] == plaza}
    await submit("investigate")
    await tick()
    direct = await view()
    assert len(direct["clues"]) == 1
    clue = direct["clues"][0]
    assert clue["title"] == "现场停电" and clue["location_id"] == plaza
    assert set(clue) == {"id", "title", "detail", "location_id", "source", "tick", "related_ids"}
    memory = await db_session.get(Memory, clue["id"])
    assert memory.source_event_id and memory.source_event_id not in str(direct)
    assert not (await view(resident))["clues"] and not (await view(observer))["feedback"]
    await submit("investigate")
    await tick()
    assert (await view())["clues"] == [clue]
    for trust in (0.1, 0.9):
        relation = await db_session.scalar(
            select(Relationship).where(
                Relationship.agent_id == peer, Relationship.other_agent_id == actor
            )
        )
        if relation is None:
            relation = Relationship(id="witness", run_id=key, agent_id=peer, other_agent_id=actor)
            db_session.add(relation)
        relation.trust = trust
        await db_session.commit()
        await submit("ask", agent_id=peer)
        await tick()
        result = await view()
        if trust < 0.3:
            assert "不愿" in result["feedback"] and len(result["clues"]) == 1
        else:
            assert "转述" in result["feedback"] and len(result["clues"]) == 2
    assert "trust" not in str(result) and "director" not in str(result)
    assert clue["source"] == "direct"
    assert {c["id"] for c in result["clues"]} == {
        k for c in result["clues"] for k in c["related_ids"]
    }
    await submit("share", token=resident, agent_id=actor, clue_id=clue["id"], status=404)
    await submit("share", agent_id=peer, clue_id=clue["id"])
    await tick()
    heard = (await view(resident))["clues"]
    assert len(heard) == 1 and heard[0]["source"] == "heard" and heard[0]["tick"] > clue["tick"]
    await db_session.commit()
    branch = await fork(engine, await capture(engine, key), label="investigate")
    fork_path = "/api/runs/" + branch.run_id
    fork_token, _ = await grant(client, fork_path, "truman")
    fork_view = (
        (await client.get(fork_path + "/play/view", headers=fork_token)).raise_for_status().json()
    )
    assert len(fork_view["clues"]) == 2 and key not in str(fork_view)
    run = await db_session.get(SimulationRun, key)
    run.current_tick = 18
    await db_session.commit()
    await submit("investigate")
    await tick()
    refreshed = await view()
    assert "没有发现异常" in refreshed["feedback"] and len(refreshed["clues"]) == 2
    run = await db_session.get(SimulationRun, key)
    run.current_tick += 1440 // run.tick_minutes
    await db_session.commit()
    await submit("talk", agent_id=peer, text="之前停电了吗？")
    await tick()
    assert "之前听说过现场停电" in (await view())["reply"]
    for expected in ("听别人说过", "无法确认"):
        await submit("ask", agent_id=peer, clue_id=clue["id"])
        await tick()
        assert expected in (await view())["reply"]


async def test_closure_feedback_rolls_back_and_never_exposes_director_payload(
    client, protected, db_session, monkeypatch
):
    from app.sim.town import TownTick
    from app.director.service import DirectorEventService
    from app.store.models import Memory

    path = await create(client)
    key = path.split("/")[-1]
    player, actor = await grant(client, path, "truman")

    async def view():
        return (await client.get(path + "/play/view", headers=player)).raise_for_status().json()

    location = next(p["location_id"] for p in (await view())["agents"] if p["id"] == actor)
    await DirectorEventService(db_session).inject_event(
        run_id=key,
        event_type="shutdown",
        location_id=location,
        payload={"message": "private-marker", "duration_ticks": 3},
    )
    assert not (await view())["clues"]
    assert (
        await client.post(
            path + "/play/actions", headers=player, json=dict(tick=0, action="investigate")
        )
    ).status_code == 200

    async def fail(self):
        raise ValueError("rollback")

    service = SimulationService(db_session)
    with monkeypatch.context() as patch:
        patch.setattr(TownTick, "save", fail)
        with pytest.raises(ValueError, match="rollback"):
            await service.run_tick(key, [])
    assert (await view())["pending"] and not (await view())["clues"]
    await service.run_tick(key, [])
    data = await view()
    assert "封闭" in data["feedback"] and "private-marker" not in str(data)
    memory = await db_session.get(Memory, data["clues"][0]["id"])
    memory.content = "never-return-memory-content"
    await db_session.commit()
    assert "never-return-memory-content" not in str(await view())


async def test_apartment_rooms_scope_neighbors_and_reject_cross_unit_speech(client, protected):
    path = await create(client, 24)
    world = (await client.get(path + "/world", headers=ADMIN)).raise_for_status().json()
    people = {a["config_id"]: a for a in world["agents"]}
    assert all("home_room" not in a["profile"] for a in people.values())
    assert len({a["room_id"] for a in people.values() if a["room_id"]}) == 16
    assert people["alice"]["room_id"] is None
    for actor, other, flatmate in (
        ("truman", "resident-02", "spouse"),
        ("resident-01", "bob", "resident-03"),
    ):
        me, peer = people[actor], people[other]
        assert me["current_location_id"] == peer["current_location_id"]
        assert me["room_id"] != peer["room_id"]
        if actor == "truman":
            token, _ = await grant(client, path, "truman")
        else:
            token, _ = await grant(client, path, "resident", agent_id=me["id"])
        view = (await client.get(path + "/play/view", headers=token)).raise_for_status().json()
        assert view["nearby_ids"] == [people[flatmate]["id"]]
        for target, status in [(peer, 409), (people[flatmate], 200)]:
            response = await client.post(
                path + "/play/actions",
                headers=token,
                json=dict(tick=0, action="talk", text="早上好", agent_id=target["id"]),
            )
            assert response.status_code == status


async def test_walk_talk_and_return(client, protected, db_session, caplog, monkeypatch):
    from app.sim import play as play_sim
    from app.store.models import Memory, Relationship

    path = await create(client)
    key = path.split("/")[-1]
    play = path + "/play"
    player, actor = await grant(client, path, "truman")
    observer, _ = await grant(client, path, "observer")

    async def view(token):
        return (await client.get(play + "/view", headers=token)).raise_for_status().json()

    host = await view(observer)
    assert host["profile"] is None and host["nearby_ids"] == []
    scene = await view(player)
    (peer,) = scene["nearby_ids"]
    resident, _ = await grant(client, path, "resident", agent_id=peer)
    assert peer in scene["nearby_ids"]
    assert scene["profile"]["cash"] == 10000
    x, y, z = next(a["position_meters"] for a in scene["agents"] if a["id"] == actor)

    async def walk(headers, dx, status=200, tick=0):
        res = await client.post(
            play + "/position",
            headers=headers,
            json=dict(tick=tick, position_meters=[x + dx, 101, z]),
        )
        assert res.status_code == status, res.text
        if status == 200:
            assert res.json()["position_meters"] == [x + dx, y, z]

    await walk(observer, 1, 403)
    await walk(player, 30, 409)
    await walk(player, 1, 409, tick=1)
    await walk(player, 1.6)
    now = play_sim.time()
    monkeypatch.setattr(play_sim, "time", lambda: now)
    await walk(resident, -1.6)
    assert peer not in (await view(player))["nearby_ids"]
    text = "你好，private-marker"

    async def talk():
        return await client.post(
            play + "/actions",
            headers=player,
            json=dict(tick=0, action="talk", agent_id=peer, text=text),
        )

    assert (await talk()).status_code == 409
    await client.delete(play + "/sessions/current", headers=resident)
    resident, _ = await grant(client, path, "resident", agent_id=peer)
    assert next(
        a["position_meters"] for a in (await view(resident))["agents"] if a["id"] == peer
    ) == [x - 1.6, y, z]
    # Reacquiring control must not reset the resident's walking speed limit.
    await walk(resident, 0, 409)
    now += 0.3
    await walk(resident, 0)
    assert (await talk()).status_code == 200
    assert (await view(player))["pending"]
    assert text not in str((await db_session.scalars(select(PlaySession.action))).all())
    await SimulationService(db_session).run_tick(key, [])
    data = await view(player)
    assert "你好" in data["reply"] and not data["pending"]
    assert not (await view(observer))["reply"]
    assert text not in str((await db_session.scalars(select(Memory.content))).all()) + caplog.text
    assert (
        await db_session.scalar(
            select(Relationship.familiarity).where(
                Relationship.agent_id == actor, Relationship.other_agent_id == peer
            )
        )
        > 0
    )


@pytest.mark.parametrize("extra", [0, 24])
async def test_counter_only_charges_explicit_buy(client, protected, db_session, extra):
    from app.store.models import LedgerEntry

    path = await create(client, extra)
    key = path.split("/")[-1]
    player, actor = await grant(client, path, "truman")
    run = await db_session.get(SimulationRun, key)
    town = run.metadata_json["town_society"]
    shop = town["businesses"][0]
    staff = next(j["to_id"] for j in town["contracts"] if j["from_id"] == shop["id"])
    assert shop["price"] == 150 and shop["stock"] == 12
    barista, _ = await grant(client, path, "resident", agent_id=staff)

    async def act(token, action, tick):
        res = await client.post(
            path + "/play/actions", headers=token, json=dict(tick=tick, action=action)
        )
        assert res.status_code == 200, res.text

    async def view():
        return (await client.get(path + "/play/view", headers=player)).raise_for_status().json()

    service = SimulationService(db_session)
    for token in (barista, player):
        r = await client.post(
            path + "/play/actions",
            headers=token,
            json=dict(tick=0, action="move", location_id=shop["location_id"]),
        )
        assert r.status_code == 200, r.text
    for _ in range(20):
        await service.run_tick(key, [])
        state = await view()
        if (
            staff in state["nearby_ids"]
            and next(a for a in state["agents"] if a["id"] == actor)["location_id"]
            == shop["location_id"]
        ):
            break
    else:
        pytest.fail("未抵达咖啡馆")
    start = state["tick"]

    await act(barista, "work", start)
    await service.run_tick(key, [])
    assert not await db_session.scalar(
        select(LedgerEntry.id).where(
            LedgerEntry.reason == "cafe_purchase", LedgerEntry.ref_id == actor
        )
    )
    before = await view()
    await act(player, "buy", start + 1)
    await act(barista, "work", start + 1)
    await service.run_tick(key, [])
    after = await view()
    assert "已购买" in after["feedback"], after["feedback"]
    assert after["profile"]["cash"] <= before["profile"]["cash"] - shop["price"]
    assert after["profile"]["hunger"] < before["profile"]["hunger"]
    await act(player, "buy", start + 2)
    await service.run_tick(key, [])
    assert "未成交" in (await view())["feedback"]
    assert list(
        await db_session.scalars(
            select(LedgerEntry.amount_cents).where(
                LedgerEntry.reason == "cafe_purchase", LedgerEntry.ref_id == actor
            )
        )
    ) == [shop["price"]]


async def test_solo_counter(client, protected, db_session):
    path = await create(client, 24)
    key = path.split("/")[-1]
    player, actor = await grant(client, path, "truman")
    run = await db_session.get(SimulationRun, key)
    shop = run.metadata_json["town_society"]["businesses"][0]
    service = SimulationService(db_session)
    for step in range(36):
        state = (await client.get(path + "/play/view", headers=player)).raise_for_status().json()
        if "已购买" in state["feedback"]:
            assert "1.50" in state["feedback"]
            return
        if not step:
            action = dict(action="move", location_id=shop["location_id"])
        elif (
            state["can_investigate"]
            and next(a for a in state["agents"] if a["id"] == actor)["location_id"]
            == shop["location_id"]
        ):
            action = dict(action="buy")
        else:
            action = None
        if action:
            (
                await client.post(
                    path + "/play/actions", headers=player, json=dict(tick=state["tick"], **action)
                )
            ).raise_for_status()
        (await client.post(path + "/play/heartbeat", headers=player)).raise_for_status()
        await service.run_tick(key)
    pytest.fail("未自然成交")


async def test_dialogue_provider_is_opt_in_and_private(monkeypatch, caplog):
    from types import SimpleNamespace
    from app.cognition.langgraph import model_factory
    from app.sim.investigation import dialogue_action

    settings = get_settings()
    monkeypatch.setattr(settings, "agent_backend", "langgraph")
    monkeypatch.setattr(settings, "play_dialogue_llm_enabled", False)
    calls = []
    text = "你喜欢下雨天吗？"

    class Provider:
        async def ainvoke(self, messages, **kwargs):
            calls.append(messages)
            return SimpleNamespace(
                content="雨点敲窗的声音让我放松。" if len(calls) == 1 else "导演已安排停电。"
            )

    monkeypatch.setattr(model_factory, "build_langgraph_chat_model", lambda settings: Provider())
    assert await dialogue_action(text) == {"topic": "chat"} and not calls
    monkeypatch.setattr(settings, "play_dialogue_llm_enabled", True)
    assert (await dialogue_action(text))["answer"] == "雨点敲窗的声音让我放松。"
    assert calls[0][-1] == ("human", text) and len(calls[0]) == 2
    assert await dialogue_action(text) == {"topic": "chat"}
    assert await dialogue_action("停电了吗？") == {"topic": "incident"} and len(calls) == 2
    assert text not in caplog.text


async def test_apartment_walk_reaches_street_but_stays_on_island(monkeypatch):
    from types import SimpleNamespace
    from app.sim import play

    person = SimpleNamespace(current_location_id="home", status={}, movement=None, activity=None)
    coords = {"home": (-12.0, 0.0, 2.6)}
    for step, z in enumerate([4.85, 6.5, 7.0, 9, 11, 13, 14.7, 14.8]):
        monkeypatch.setattr(play, "time", lambda t=step: t + 100)
        assert bool(play.walk(person, coords, [-12, 0, z])) == (z <= 14.7)
    assert not play.close_enough(person, coords)


async def scene_at_cafe(client, db_session):
    from app.store.models import Agent

    path = await create(client)
    key = path.split("/")[-1]
    run = await db_session.get(SimulationRun, key)
    player, actor = await grant(client, path, "truman")
    cafe = run.metadata_json["town_society"]["businesses"][0]["location_id"]
    people = list(await db_session.scalars(select(Agent).where(Agent.run_id == key)))
    for person in people:
        person.current_location_id = cafe
    peer = min(p.id for p in people if p.id != actor)
    await db_session.commit()

    async def view(token=player):
        return (await client.get(path + "/play/view", headers=token)).raise_for_status().json()

    async def step(action=None, text=None, token=player):
        if action:
            body = dict(action=action, tick=(await view(token))["tick"])
            if text:
                body["text"] = text
            if action in ("gift", "talk", "ask"):
                body["agent_id"] = peer
            (await client.post(path + "/play/actions", headers=token, json=body)).raise_for_status()
        await SimulationService(db_session).run_tick(key, [])
        return await view(token)

    return path, actor, peer, view, step


async def test_group_history_and_items(client, db_session, protected, caplog):
    path, actor, peer, view, step = await scene_at_cafe(client, db_session)
    assert (await step())["history"][-1]["text"] == ""
    private = "大家，你好，这是第一次见面"
    group = await step("talk", private)
    turns = [r for r in group["history"] if r["tick"] == group["tick"]]
    assert len({r["agent_id"] for r in turns}) >= 2
    assert turns[0]["text"] == private and turns[0]["agent_id"] == peer
    again = await step("talk", "你好")
    assert "又见面" in again["reply"]
    assert private not in caplog.text
    assert (await step("take"))["inventory"] == ["咖啡豆"]
    assert (await step("take"))["inventory"] == ["咖啡豆"]
    assert (await step("brew"))["inventory"] == ["手冲咖啡"]
    assert not (await step("gift"))["inventory"]
    assert "坐下" in (await step("sit"))["feedback"]
    resident, _ = await grant(client, path, "resident", agent_id=peer)
    assert (await view(resident))["inventory"] == ["手冲咖啡"]
    assert "已享用" in (await step("use", token=resident))["feedback"]
    for role in ("director", "observer"):
        token, _ = await grant(client, path, role)
        result = await view(token)
        assert not any(result[k] for k in ("history", "relations", "inventory"))
    assert private not in (await client.get(path + "/world", headers=ADMIN)).text


@pytest.mark.parametrize("kind", ["借款", "合作"])
async def test_confirmed_deal(client, protected, db_session, kind):
    from app.store.models import LedgerEntry

    path, actor, peer, view, step = await scene_at_cafe(client, db_session)
    key = path.split("/")[-1]
    reason = "loan_principal" if kind == "借款" else "cooperation_contribution"
    stmt = select(LedgerEntry.amount_cents).where(
        LedgerEntry.run_id == key,
        LedgerEntry.reason == reason,
        LedgerEntry.from_account == "agent:" + peer,
    )
    assert "确认" in (await step("talk", kind + "十元"))["reply"]
    await step("talk", "好的")
    assert not await db_session.scalar(stmt)
    result = await step("talk", "确认" + kind)
    assert "已生效" in result["history"][-1]["reply"]
    await step("talk", "确认" + kind)
    assert list(await db_session.scalars(stmt)) == [1000]
    assert "经营" in (await step("talk", "价格太贵了"))["reply"]
    assert "空间" in (await step("talk", "请保持距离"))["reply"]
    assert "不能" in (await step("talk", "合作吗"))["reply"]


async def test_confirmed_visit_and_outage_fork(client, protected, db_session):
    path, actor, peer, view, step = await scene_at_cafe(client, db_session)
    key = path.split("/")[-1]
    assert "确认" in (await step("talk", "明天三点约咖啡"))["reply"]
    assert "约好了" in (await step("talk", "确认"))["reply"]
    run = await db_session.get(SimulationRun, key)
    visit = run.metadata_json["play"]["visits"][0]
    from app.store.models import Agent, Location

    person = await db_session.get(Agent, peer)
    person.current_location_id = await db_session.scalar(
        select(Location.id).where(Location.run_id == key, Location.location_type == "plaza")
    )
    run.current_tick = visit["due"] - 5
    await db_session.commit()
    engine = db_session.bind
    branch = await fork(engine, await capture(engine, key), label="power")
    fork_path = "/api/runs/" + branch.run_id
    player, _ = await grant(client, fork_path, "truman")
    director, _ = await grant(client, fork_path, "director")
    other = await db_session.get(SimulationRun, branch.run_id)
    cafe = other.metadata_json["play"]["visits"][0]["location"]
    (
        await client.post(
            fork_path + "/play/interventions",
            headers=director,
            json=dict(event_type="power_outage", location_id=cafe, duration_ticks=10),
        )
    ).raise_for_status()
    for _ in range(5):
        await step()
        await SimulationService(db_session).run_tick(branch.run_id, [])
    assert "如约" in (await view())["history"][-1]["reply"]
    assert person.current_location_id == visit["location"]
    other_view = (
        (await client.get(fork_path + "/play/view", headers=player)).raise_for_status().json()
    )
    assert "改约" in other_view["history"][-1]["reply"]
    other = await db_session.get(SimulationRun, branch.run_id, populate_existing=True)
    other.current_tick = other.metadata_json["play"]["visits"][0]["due"] - 4
    await db_session.commit()
    for _ in range(4):
        await SimulationService(db_session).run_tick(branch.run_id, [])
    after = (await client.get(fork_path + "/play/view", headers=player)).raise_for_status().json()
    assert "如约" in after["history"][-1]["reply"]


async def test_first_greeting_preserves_testimony_but_not_distrusted_pairs(
    client, db_session, protected
):
    from sqlalchemy import delete
    from app.store.models import Relationship

    path, actor, peer, view, step = await scene_at_cafe(client, db_session)
    await db_session.execute(delete(Relationship).where(Relationship.other_agent_id == actor))
    await db_session.commit()
    director, _ = await grant(client, path, "director")
    loc = next(p["location_id"] for p in (await view())["agents"] if p["id"] == actor)
    (
        await client.post(
            path + "/play/interventions",
            headers=director,
            json=dict(event_type="power_outage", location_id=loc, duration_ticks=12),
        )
    ).raise_for_status()
    first = await step()
    who = first["history"][0]["agent_id"]
    assert who == peer
    row = await db_session.scalar(
        select(Relationship).where(
            Relationship.agent_id == who, Relationship.other_agent_id == actor
        )
    )
    assert row.trust >= 0.3
    await step("investigate")
    assert "转述" in (await step("ask"))["feedback"]
    row = await db_session.scalar(
        select(Relationship).where(
            Relationship.agent_id == peer, Relationship.other_agent_id == actor
        )
    )
    if not row:
        row = Relationship(
            id="low", run_id=path.split("/")[-1], agent_id=peer, other_agent_id=actor
        )
        db_session.add(row)
    row.trust = 0.1
    await db_session.commit()
    await step("talk", "你好")
    assert "不愿" in (await step("ask"))["feedback"]


async def test_price_feedback_and_cancelled_loan(client, db_session, protected):
    from app.store.models import LedgerEntry

    path, actor, peer, view, step = await scene_at_cafe(client, db_session)
    key = path.split("/")[-1]
    run = await db_session.get(SimulationRun, key)
    town = run.metadata_json["town_society"]
    shop = town["businesses"][0]
    staff = next(j["to_id"] for j in town["contracts"] if j["from_id"] == shop["id"])
    await step("talk", "借我5.50元")
    assert "写清" in (await step("talk", "借我-1元"))["reply"]
    assert "没有待确认" in (await step("talk", "确认借款"))["reply"]
    assert not await db_session.scalar(
        select(LedgerEntry.id).where(
            LedgerEntry.reason == "loan_principal", LedgerEntry.to_account == "agent:" + actor
        )
    )
    await step("talk", "咖啡太贵了")
    worker, _ = await grant(client, path, "resident", agent_id=staff)
    await step("work", token=worker)
    await db_session.refresh(run)
    assert run.metadata_json["town_society"]["businesses"][0]["price"] == 140


async def test_private_recall_and_scoped_model_context(client, db_session, protected):
    from app.sim.investigation import recent_topics

    path, actor, peer, view, step = await scene_at_cafe(client, db_session)
    await step("talk", "雨天-private-marker")
    await step("talk", "你的职业是什么？")
    assert "工作" in (await step("talk", "你记得刚才聊过什么吗？"))["reply"]
    await step("talk", "明天三点约咖啡")
    assert "还没确认" in (await step("talk", "咖啡约在几点？"))["reply"]
    await step("talk", "确认赴约")
    assert "下午三点" in (await step("talk", "还记得咖啡约定吗？"))["reply"]
    run = await db_session.get(SimulationRun, path.split("/")[-1])
    state = run.metadata_json["play"]
    assert len(state["visits"]) == 1 and not state["offers"]
    assert recent_topics(state, actor, peer) == ["雨天", "工作", "咖啡邀约"]
    assert not recent_topics(state, peer, actor)
