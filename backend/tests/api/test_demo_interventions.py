"""Director demo smoke tests through the HTTP plane and authoritative simulation."""

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.director.service import DirectorEventService
from app.store.models import Agent, DirectorMemory, Event, SimulationRun


@pytest_asyncio.fixture
async def town(client):
    response = await client.post(
        "/api/runs",
        json={"name": "director-demo", "scenario_type": "narrative_world", "auto_start": False},
    )
    base = "/api/runs/" + response.json()["id"]
    world = (await client.get(base + "/world")).json()
    agents = {a["config_id"]: a["id"] for a in world["agents"]}
    locations = {loc["location_type"]: loc["id"] for loc in world["locations"]}
    return base, agents, locations


@pytest.mark.asyncio
async def test_plaza_activity_invites_selected_residents_who_arrive(client, town):
    base, agents, locations = town
    invited = [agents["alice"], agents["neighbor"]]
    plaza = locations["plaza"]
    response = await client.post(
        base + "/director/events",
        json={
            "event_type": "activity",
            "location_id": plaza,
            "payload": {"message": "广场有临时花市，来看看吧。", "target_agent_ids": invited},
        },
    )
    assert response.json()["status"] == "queued"
    for _ in range(5):
        assert (await client.post(base + "/tick")).status_code == 200
        world = (await client.get(base + "/world")).json()
        arrived = {a["id"] for a in world["agents"] if a["current_location_id"] == plaza}
        if set(invited) <= arrived:
            break
    assert set(invited) <= arrived
    directives = (await client.get(base + "/director/directives")).json()["directives"]
    assert {d["target_agent_id"] for d in directives if d["objective"] == "activity"} == set(
        invited
    )


@pytest.mark.asyncio
async def test_invalid_invitation_never_falls_back_to_everyone(client, town):
    base, agents, locations = town
    for ids in ([], [agents["truman"]], ["not-a-resident"], [agents["bob"]] * 2):
        response = await client.post(
            base + "/director/events",
            json={
                "event_type": "activity",
                "location_id": locations["plaza"],
                "payload": {"target_agent_ids": ids},
            },
        )
        assert response.status_code == 422
    assert (await client.get(base + "/director/memories")).json()["total"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("event_type", "actor", "action", "reason"),
    [
        ("shutdown", "truman", "move", "location_closed"),
        ("power_outage", "alice", "work", "power_outage_restriction"),
    ],
)
async def test_cafe_effect_blocks_then_releases_action(
    client, town, event_type, actor, action, reason
):
    base, agents, locations = town
    cafe = locations["cafe"]
    message = "咖啡馆异常停电" if event_type == "power_outage" else "咖啡馆临时停业"
    response = await client.post(
        base + "/director/events",
        json={
            "event_type": event_type,
            "location_id": cafe,
            "payload": {"message": message, "duration_ticks": 2},
        },
    )
    assert response.json()["status"] == "queued"
    if event_type == "power_outage":
        events = (await client.get(base + "/world")).json()["recent_events"]
        assert any(
            e["event_type"] == "director_power_outage" and e["payload"]["message"] == message
            for e in events
        )
    intent = {"agent_id": agents[actor], "action_type": action}
    if action == "move":
        intent["target_location_id"] = cafe
    for tick in (1, 2, 3):
        world = (await client.get(base + "/world")).json()
        field = "power_outage" if event_type == "power_outage" else "closed_by_director"
        assert [loc["id"] for loc in world["locations"] if loc[field]] == (
            [cafe] if tick <= 2 else []
        )
        result = (await client.post(base + "/actions", json=intent)).json()
        assert result["tick_no"] == tick
        if tick <= 2:
            assert any(
                row["action_type"] == action and row["reason"] == reason
                for row in result["rejected"]
            )
        else:
            assert any(row["action_type"] == action for row in result["accepted"])
    path = base + "/director/interventions"
    (effect,) = (await client.get(path)).raise_for_status().json()["items"]
    assert effect["status"] == "expired"
    assert {"actor_id": agents[actor], "tick": 1, "kind": reason} in effect["reactions"]
    assert (await client.post(f"{path}/{effect['id']}/cancel")).status_code == 409


@pytest.mark.asyncio
async def test_shutdown_receipt_failure_rolls_back_effect_and_plan(town, db_session, monkeypatch):
    base, _, locations = town
    run_id = base.split("/")[-1]
    service = DirectorEventService(db_session)

    async def fail(event):
        raise RuntimeError("receipt failed")

    monkeypatch.setattr(service.event_repo, "add", fail)
    with pytest.raises(RuntimeError, match="receipt failed"):
        await service.inject_event(
            run_id=run_id, event_type="shutdown", location_id=locations["cafe"], payload={}
        )
    await db_session.rollback()
    run = await db_session.get(SimulationRun, run_id)
    assert not run.metadata_json.get("world_effects", {}).get("location_shutdowns")
    assert not await db_session.scalar(select(DirectorMemory))
    assert not await db_session.scalar(select(Event).where(Event.event_type == "director_shutdown"))


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["shutdown", "power_outage"])
async def test_cancel_is_scoped_atomic_and_idempotent(client, town, db_session, monkeypatch, kind):
    from app.sim.tick_lock import acquire_run_tick_lock

    base, _, places = town
    path = base + "/director/interventions"
    run_id = base.split("/")[-1]
    body = {"event_type": kind, "location_id": places["cafe"], "payload": {"duration_ticks": 4}}
    (await client.post(base + "/director/events", json=body)).raise_for_status()
    history = (await client.get(path)).raise_for_status().json()
    assert history["run_id"] == run_id
    (item,) = history["items"]
    assert item["status"] == "active" and item["event_type"] == kind
    assert item["location_id"] == places["cafe"] and item["reactions"] == []
    cancel = f"{path}/{item['id']}/cancel"
    other = (await client.post("/api/runs", json={"name": "other", "auto_start": False})).json()[
        "id"
    ]
    assert (await client.post(cancel.replace(run_id, other))).status_code == 404
    async with acquire_run_tick_lock(db_session.bind, run_id):
        assert (await client.post(cancel)).status_code == 409

    async def fail():
        await db_session.flush()
        raise RuntimeError("cancel failed")

    with monkeypatch.context() as patch:
        patch.setattr(db_session, "commit", fail)
        with pytest.raises(RuntimeError, match="cancel failed"):
            await client.post(cancel)
    assert (await client.get(path)).json() == history
    for _ in range(2):
        assert (await client.post(cancel)).json() == {"run_id": run_id, "status": "cancelled"}
    assert (await client.get(path)).json()["items"][0]["status"] == "cancelled"
    world = (await client.get(base + "/world")).json()
    field = "closed_by_director" if kind == "shutdown" else "power_outage"
    assert not any(p[field] for p in world["locations"])
    (await client.post(base + "/director/events", json=body)).raise_for_status()
    assert (await client.post(cancel)).status_code == 200
    rows = (await client.get(path)).json()["items"]
    assert {r["status"] for r in rows} == {"active", "cancelled"}


@pytest.mark.asyncio
async def test_shutdown_reconnect_and_autonomous_exit(client, town, db_session):
    base, agents, locations = town
    cafe = locations["cafe"]
    resident = await db_session.get(Agent, agents["alice"])
    resident.current_location_id = cafe
    resident.home_location_id = locations["home"]
    await db_session.commit()
    body = {
        "event_type": "shutdown",
        "location_id": cafe,
        "payload": {"duration_ticks": 2, "message": "临时关店"},
    }

    async def closed():
        snapshot = (await client.get(base + "/world")).raise_for_status().json()
        return next(p["closed_by_director"] for p in snapshot["locations"] if p["id"] == cafe)

    for invalid in (0, -1, True, "bad", 1.5):
        response = await client.post(
            base + "/director/events", json={**body, "payload": {"duration_ticks": invalid}}
        )
        assert response.status_code == 422
    assert (
        await client.post(base + "/director/events", json={"event_type": "shutdown"})
    ).status_code == 422
    assert not await closed()
    for _ in range(2):
        receipt = (
            (await client.post(base + "/director/events", json=body)).raise_for_status().json()
        )
        assert receipt["status"] == "queued"
        assert await closed()
        (await client.post(base + "/tick")).raise_for_status()
        db_session.expire_all()
    assert not await closed()
    events = list(await db_session.scalars(select(Event)))
    assert sum(e.event_type == "director_shutdown" for e in events) == 1
    (effect,) = (await client.get(base + "/director/interventions")).json()["items"]
    assert {"actor_id": agents["alice"], "tick": 1, "kind": "departed"} in effect["reactions"]
    assert any(
        e.actor_agent_id == agents["alice"]
        and e.event_type == "move"
        and e.payload["to_location_id"] == locations["home"]
        for e in events
    )
    assert not any(
        e.event_type == "move" and e.payload.get("to_location_id") == cafe for e in events
    )
    (await client.post(base + "/director/events", json=body)).raise_for_status()
    assert await closed()


@pytest.mark.asyncio
async def test_busy_run_rejects_intervention_before_writing(client, town, db_session):
    from app.sim.tick_lock import acquire_run_tick_lock

    base, _, places = town
    async with acquire_run_tick_lock(db_session.bind, base.split("/")[-1]):
        response = await client.post(
            base + "/director/events",
            json={"event_type": "shutdown", "location_id": places["cafe"]},
        )
        assert response.status_code == 409
    assert not await db_session.scalar(select(DirectorMemory))
