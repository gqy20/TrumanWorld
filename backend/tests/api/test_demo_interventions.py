"""Director demo smoke tests through the HTTP plane and authoritative simulation."""

import pytest
import pytest_asyncio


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
