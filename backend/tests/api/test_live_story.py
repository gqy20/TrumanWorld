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
