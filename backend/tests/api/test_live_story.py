"""Exercise the UE bridge on actual public events without injecting actions."""

from pathlib import Path

import pytest


@pytest.mark.asyncio
async def test_residents_generate_linked_public_turns(client, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[3] / "tools/unreal"))
    from live import story

    response = await client.post(
        "/api/runs",
        json={"name": "story", "scenario_type": "narrative_world", "auto_start": False},
    )
    base = "/api/runs/" + response.raise_for_status().json()["id"]
    previous = []
    replied = False
    departures = {}
    for _ in range(7):
        (await client.post(base + "/tick")).raise_for_status()
        data = (await client.get(base + "/world")).raise_for_status().json()
        events = {e["id"]: e for e in data["recent_events"]}
        previous = story(data, previous)
        for event in events.values():
            if event["event_type"] == "move":
                departures[event["payload"]["movement_id"]] = event["actor_agent_id"]
        arrivals = [e for e in events.values() if e["event_type"] == "move_arrived"]
        if replied and arrivals:
            trips = story(
                {
                    **data,
                    "recent_events": [
                        e for e in events.values() if e["event_type"] in ("move", "move_arrived")
                    ],
                }
            )
            assert [row["event_type"] for row in trips] == ["move", "move_arrived"]
            arrival = events[trips[-1]["id"]]
            assert trips[-1]["actor_id"] == departures[arrival["payload"]["movement_id"]]
            assert trips[-1]["location_id"].endswith("-plaza")
            return
        speech = [row for row in previous if row["event_type"] == "speech"]
        if len({row["actor_id"] for row in speech}) < 2:
            continue
        assert previous[-1]["tick"] == data["tick"]
        assert len({row["conversation_id"] for row in speech}) == 1
        assert len({row["tick"] for row in speech}) >= 2
        for row in speech:
            original = events[row["id"]]
            assert row["text"] == original["payload"]["message"]
            assert row["actor_name"] == original["actor_name"]
            assert row["location_name"] == original["location_name"]
            assert row["target_name"] == original["target_name"]
        replied = True
    pytest.fail("Expected a conversation followed by a trip to the plaza")


@pytest.mark.asyncio
async def test_autonomous_outing_reserves_coffee_seats_then_resumes_work(client, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[3] / "tools/unreal"))
    from live import live_actions, public_events

    response = await client.post(
        "/api/runs",
        json={"name": "outing", "scenario_type": "narrative_world", "auto_start": False},
    )
    base = "/api/runs/" + response.raise_for_status().json()["id"]
    visited = []
    remembered = False
    coffee = None
    for _ in range(21):
        (await client.post(base + "/tick")).raise_for_status()
        data = (await client.get(base + "/world")).raise_for_status().json()
        places = {p["id"]: p["location_type"] for p in data["locations"]}
        subject = data["subject_agent_id"]
        agents = {a["id"]: a for a in data["agents"]}
        current = agents[subject]["current_location_id"]
        if current and (not visited or visited[-1] != places[current]):
            visited.append(places[current])
        remembered |= any(
            "刚才说好在喷泉边碰头" in e["payload"].get("message", "") for e in data["recent_events"]
        )
        items = [
            dict(
                kind="agent",
                id=k,
                asset="rig",
                action="walk" if a.get("movement") else "idle",
                paused=False,
            )
            for k, a in agents.items()
        ]
        live_actions(
            {"items": items},
            data,
            {"rig": {"clips": {"idle": "idle", "walk": "walk", "drink": "drink"}}},
            public_events(data),
        )
        row = next(r for r in items if r["id"] == subject)
        if row["interaction"] == "drink":
            assert row["location_id"] == current and places[current] == "cafe"
            assert row["resource_id"].startswith("slot:cafe:")
            assert row["intent"] == "drink_coffee"
            coffee = row["interaction_id"]
            assert coffee == agents[subject]["activity"]["id"]
        if row["intent"] == "work" and current and places[current] == "office":
            break
    assert remembered
    assert coffee
    assert visited == ["home", "plaza", "cafe", "office"]
    assert row["intent"] == "work"


def test_outing_respects_memory_partner_closures_and_director_hints():
    from app.scenario.bundle_world.heuristics import build_bundle_world_decision

    world = {
        "current_goal": "work",
        "current_location_id": "p",
        "current_location_type": "plaza",
        "workplace_location_id": "office",
        "available_activities": [
            {"activity_type": "drink_coffee", "target_location_ids": ["cafe"]}
        ],
        "nearby_relationship": {"relationship_level": "family"},
        "recent_memories": [
            {"related_agent_id": "partner", "content": "好啊，咱们在喷泉旁边碰头吧。"}
        ],
    }

    def decide(peer):
        return build_bundle_world_decision(
            world=world,
            scenario_id="narrative_world",
            current_location_id="p",
            nearby_agent_id=peer,
            home_location_id="home",
        )

    assert "喷泉" in decide("partner").message
    assert "喷泉" not in decide("stranger").message
    world["conversation_state"] = {
        "last_message_summary": "水花飘过来了，咱们往后站一点。",
        "active_speaker_id": "partner",
    }
    world["conversation_state"]["last_message_summary"] = decide("partner").message
    activity = decide("partner")
    assert activity.action_type == "start_activity"
    assert activity.target_location_id == "cafe"
    world["unavailable_location_ids"] = ["cafe"]
    assert decide("partner").target_location_id == "office"
    world["message_hint"] = "一起等电力恢复吧。"
    assert decide("partner").message == world["message_hint"]
