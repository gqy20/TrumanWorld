import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from live import Live
from live_demo import verify_reconnect
import snapshot


class LiveFixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.target = self.folder / "live.json"
        self.data = json.loads(snapshot.FIXTURE.read_text(encoding="utf-8"))
        run = "be04d5c8-42cf-4811-9e55-e2a72f8cbd28"
        self.data.update(
            run={"id": run}, run_status="running", simulation_speed=1, tick=4
        )
        characters = {
            a["config_id"]: {"mesh": "mesh", "clips": {"idle": "idle", "walk": "walk"}}
            for a in self.data["agents"]
        }
        assets = [
            json.loads(snapshot.MAP.read_text(encoding="utf-8")),
            dict.fromkeys(snapshot.VISUALS.values(), "mesh"),
            characters,
        ]
        self.bridge = Live("http://localhost/api", run, self.folder, assets, Mock(), 0)
        self.bridge.connection = Mock()
        self.response = self.bridge.connection.return_value.getresponse.return_value
        self.response.status = 200
        self.response.getheader.return_value = None

    def poll(self):
        self.bridge.next_poll = 0
        self.response.read.return_value = json.dumps(self.data).encode()
        self.bridge.poll()
        if self.target.exists():
            row = json.loads(self.target.read_text())
            self.target.unlink()
            return row


class LiveTest(LiveFixture):
    def test_stale_conversation_does_not_aim_through_an_apartment_wall(self):
        a, b, c = self.data["agents"][:3]
        home = next(loc["id"] for loc in self.data["locations"] if loc["location_type"] == "home")
        for agent, room in ((a, "101"), (b, "101"), (c, "201")):
            agent.update(current_location_id=home, room_id=f"{home}/{room}", movement=None, activity=None)
        self.data["conversations"] = [
            dict(active_speaker_id=a["id"], participant_ids=[a["id"], c["id"], b["id"]])
        ]
        cast = {r["id"]: r for r in self.poll()["items"]}
        self.assertEqual(cast[a["id"]]["face_peer"], b["id"])
        self.assertNotIn("face_peer", cast[c["id"]])
        self.assertEqual(cast[c["id"]]["room_id"], "201")

    def test_society_changes_publish_even_while_paused_and_clear_on_legacy_frame(self):
        person = dict(id=self.data["agents"][0]["id"], cash=450, thoughts="secret")
        self.data.update(run_status="paused", town_society=dict(residents=[person]))
        frame = self.poll()
        self.assertNotIn("secret", str(frame))
        self.assertEqual(frame["town_society"]["residents"][0]["cash"], 450)
        self.assertIsNone(self.poll())
        person["cash"] = 0
        self.assertEqual(self.poll()["town_society"]["residents"][0]["cash"], 0)
        del self.data["town_society"]
        self.assertNotIn("town_society", self.poll())

    def test_public_society_events_link_without_replaying_as_conversations(self):
        actor = self.data["agents"][0]["id"]
        event = dict(id="a", event_type="town_issue", actor_agent_id=actor, tick_no=4,
                     payload=dict(issue_id="same", business_id="shop", action="ballot",
                                  stance="oppose", message="secret", thoughts="secret"))
        self.data["recent_events"] = [
            event, event, dict(event, id="hidden", visibility="private"),
            dict(event, id="b", actor_agent_id=None,
                 payload=dict(issue_id="same", action="resolve", status="passed")),
            dict(event, id="bad", payload=dict(issue_id="bad\nsecret")),
            dict(event, id="foreign", actor_agent_id="unknown"),
            dict(event, id="unknown", event_type="secret"),
            dict(event, id="wrong", event_type="town_contract"),
            dict(event, id="contract", event_type="town_contract",
                 payload=dict(contract_id="same", action="proposed", amount=905)),
            dict(event, id="organization", event_type="town_organization",
                 payload=dict(organization_id="same", action="joined")),
            dict(event, id="decline", event_type="town_organization",
                 payload=dict(organization_id="same", action="declined")),
            dict(event, id="business", event_type="town_business",
                 payload=dict(business_id="same", action="secret", amount=True)),
        ]
        frame = self.poll()
        self.assertEqual(len(frame["timeline"]), 6)
        for row in frame["timeline"]:
            self.assertEqual(row["link"], row["event_type"] + "_id:same")
            self.assertTrue(row["text"])
        labels = {row["id"]: row["text"] for row in frame["timeline"]}
        self.assertEqual(labels["a"], "投票 · 反对")
        self.assertEqual(labels["b"], "公布结果 · 通过")
        self.assertEqual(labels["contract"], "提出约定 · ¥9.05")
        self.assertEqual(labels["organization"], "加入组织")
        self.assertEqual(labels["decline"], "婉拒加入")
        self.assertEqual(labels["business"], "经营动态")
        self.assertFalse(frame["public_speech"])
        self.assertFalse(frame["story"])
        self.assertNotIn("secret", str(frame))

    def test_society_history_enriches_timeline_without_changing_current_account(self):
        current = dict(id="group", name="互助会", balance=34, members=[])
        self.data.update(town_society=dict(organizations=[current]), recent_events=[])
        self.poll()
        self.data["tick"] += 4
        event = dict(id="old", event_type="town_organization", actor_agent_id=None, tick_no=5,
                     payload=dict(organization_id="group", action="granted", amount=652))
        with patch.object(self.bridge, "read_window", return_value=([event, event], False)):
            frame = self.poll()
        self.assertEqual(frame["town_society"]["organizations"], [current])
        self.assertEqual([r["text"] for r in frame["timeline"]], ["发放互助金 · ¥6.52"])
        self.assertFalse(frame["story"])

    def test_outing_trace_does_not_merge_separate_dialogues(self):
        a, b = self.data["agents"][:2]
        self.data["recent_events"] = [
            dict(id=str(i), event_type="speech", tick_no=i, actor_agent_id=a["id"],
                 target_agent_id=b["id"], payload=dict(message="见面", conversation_id=str(i),
                 outing_id="invite-1" if i != 3 else None))
            for i in (4, 3, 2)
        ]
        frame = self.poll()
        self.assertEqual([r["link"] for r in frame["timeline"]],
                         ["outing_id:invite-1", "conversation_id:3", "outing_id:invite-1"])
        self.assertEqual([r["conversation_id"] for r in frame["public_speech"]], ["4", "3", "2"])
        self.assertEqual([r["id"] for r in frame["story"]], ["2", "4"])

    def test_recover_public_history_without_replaying_old_dialogue(self):
        actor = self.data["agents"][0]["id"]
        self.data.update(recent_events=[], world_time="2026-01-02T00:05:00")
        self.data["run"]["tick_minutes"] = 5
        self.poll()
        self.data["tick"] = 7
        row = dict(id="late", event_type="speech", tick_no=5, actor_agent_id=actor,
                   payload={"conversation_id": "abc", "message": "明天见"})
        history = Mock(status=200)
        history.getheader.return_value = None
        history.read.return_value = json.dumps({
            "events": [row, row, dict(row, id="private", visibility="private")],
            "truncated": False,
        }).encode()
        self.bridge.connection.return_value.getresponse.side_effect = [self.response, history]
        frame = self.poll()
        self.assertEqual([r["id"] for r in frame["timeline"]], ["late"])
        self.assertEqual(frame["timeline"][0]["link"], "conversation_id:abc")
        self.assertEqual(frame["timeline"][0]["stamp"], "2026-01-01 23:55")
        self.assertEqual(frame["public_speech"], [])
        self.assertFalse(frame["story"])
        self.assertIn("/events/public?since_tick=4&through_tick=7",
                      self.bridge.connection.return_value.request.call_args.args[1])

    def test_history_failure_keeps_live_and_retries_inclusive_boundary(self):
        self.poll()
        self.data["tick"] = 9
        with patch.object(self.bridge, "read_window", side_effect=[
            TimeoutError(), ([{"tick_no": 6}], True), ([], False),
        ]) as read:
            self.assertEqual(self.poll()["tick"], 9)
            self.assertIsNone(self.poll())
            self.assertIsNone(self.poll())
            self.assertEqual([call.args[:2] for call in read.call_args_list], [(4, 9), (4, 9), (6, 9)])
        self.assertEqual(self.bridge.history_tick, 9)

    def test_legacy_server_disables_optional_window(self):
        self.poll()
        self.data["tick"] = 7
        self.bridge.connection.return_value.getresponse.side_effect = [self.response, Mock(status=404)]
        self.assertEqual(self.poll()["tick"], 7)
        self.assertFalse(self.bridge.history_available)

    def test_only_local_world_reads_have_a_tick_to_respond(self):
        self.poll()
        self.bridge.connection.assert_called_once_with("localhost", timeout=3)
        sock = self.bridge.connection.return_value.sock
        sock.settimeout.assert_called_once_with(7)
        sock.reset_mock()
        self.bridge.local_world = False
        self.poll()
        sock.settimeout.assert_not_called()

    def test_history_can_be_read_without_enabling_commands(self):
        self.bridge.read_history = Mock()
        self.poll()
        self.bridge.read_history.assert_called_once_with(self.bridge, self.data)
        self.assertIsNone(self.bridge.workbench)
        self.assertFalse((self.folder / "director.enabled").exists())

    def test_timeline_follows_only_public_events_across_midnight_and_reconnect(self):
        a, b = [agent["id"] for agent in self.data["agents"][:2]]
        self.data["run"]["tick_minutes"] = 5
        speech = dict(
            id="one", event_type="speech", actor_agent_id=a, target_agent_id=b, tick_no=3,
            payload={"message": "你好", "thoughts": "secret"},
        )
        self.data.update(
            world_time="2026-01-01T00:00:00",
            recent_events=[
                dict(speech, id="two", tick_no=4, actor_agent_id=b, target_agent_id=a),
                speech, speech,
                dict(speech, id="hidden", visibility="private", payload={"message": "secret"}),
                dict(speech, id="later", tick_no=5),
            ],
        )
        frame = self.poll()
        rows = frame["timeline"]
        self.assertEqual([e["id"] for e in rows], ["two", "one"])
        self.assertEqual([e["stamp"] for e in rows], ["2026-01-01 00:00", "2025-12-31 23:55"])
        self.assertEqual((rows[0]["actor_id"], rows[0]["target_id"]), (b, a))
        self.assertNotIn("secret", str(frame))
        self.response.status = 503
        self.assertIsNone(self.poll())
        self.response.status = 200
        self.data.update(tick=5, world_time="2026-01-01T00:05:00", recent_events=[speech])
        self.assertEqual(self.poll()["timeline"], rows)

    def test_timeline_is_bounded_and_does_not_guess_missing_clock(self):
        self.data.update(
            tick=130,
            recent_events=[
                dict(id=str(i), event_type="rest", actor_agent_id=self.data["agents"][0]["id"],
                     tick_no=i)
                for i in range(131)
            ],
        )
        rows = self.poll()["timeline"]
        self.assertEqual([r["tick"] for r in rows], list(range(130, 2, -1)))
        self.assertEqual(rows[0]["stamp"], "")

    def test_request_links_http_publication_and_engine_timeout(self):
        connection = self.bridge.connection.return_value
        self.response.getheader.side_effect = lambda name: connection.request.call_args.kwargs["headers"][name]
        self.data["private_memory"] = "not-for-rendering"
        self.response.read.return_value = json.dumps(self.data).encode()
        self.bridge.poll()
        frame = json.loads(self.target.read_text())
        self.assertNotIn("not-for-rendering", self.target.read_text())
        self.bridge.sent -= 121
        with self.assertRaises(RuntimeError):
            self.bridge.poll()
        events = self.bridge.event.call_args_list
        self.assertEqual([e.args[0] for e in events], [
            "live.received", "live.published", "live.ack_timeout",
        ])
        self.assertTrue(events[0].kwargs["request_id_match"])
        self.assertEqual(
            events[1].kwargs["residents"],
            {
                item["id"]: {k: item[k] for k in ("intent", "location_id", "interaction_id")}
                for item in frame["items"] if item["kind"] == "agent"
            },
        )
        self.assertNotIn("not-for-rendering", str(events))
        for event in events:
            self.assertEqual(event.kwargs["request_id"], frame["request_id"])
            self.assertEqual(event.kwargs["simulation_run_id"], self.bridge.run)

    def test_initial_failure_and_invalid_payload_keep_request_context(self):
        for status, code, stage, error in (
            (503, "live.fetch_failed", "request", OSError),
            (404, "live.rejected", "request", ValueError),
            (200, "live.rejected", "decode", ValueError),
        ):
            self.bridge.next_poll = 0
            self.response.status = status
            self.response.read.return_value = b"private malformed body"
            with self.assertRaises(error):
                self.bridge.poll()
            entry = self.bridge.event.call_args
            self.assertEqual(entry.args[0], code)
            self.assertEqual(entry.kwargs["stage"], stage)
            self.assertEqual(entry.kwargs["http_status"], status)
            self.assertEqual(entry.kwargs["simulation_run_id"], self.bridge.run)
            self.assertNotIn("private", str(entry))
            self.assertFalse(self.target.exists())

    def test_cafe_effects_change_without_mutating_place_geometry(self):
        cafe = next(p for p in self.data["locations"] if p["location_type"] == "cafe")
        self.assertFalse(self.poll()["cafe_blackout"])
        cafe.update(power_outage=True, closed_by_director=True)
        frame = self.poll()
        self.assertTrue(frame["cafe_blackout"] and frame["cafe_closed"])
        place = next(i for i in frame["items"] if i["id"] == cafe["id"])
        self.assertTrue(place["power_outage"] and place["closed_by_director"])
        cafe.update(power_outage=False)
        self.assertFalse(self.poll()["cafe_blackout"])

    def test_outages_follow_runtime_ids_and_recover_independently(self):
        locations = {p["id"]: p for p in self.data["locations"]}
        by_asset = {
            row["asset"]: row["id"]
            for row in self.poll()["items"]
            if row["kind"] == "place"
        }
        house, flat, office, cafe = (
            by_asset[key]
            for key in ("home.row", "home.central", "office.midrise", "cafe.corner")
        )
        self.assertNotEqual(house, flat)
        for key in (house, office, cafe):
            locations[key]["power_outage"] = True
        frame = self.poll()
        self.assertEqual(frame["blackout_location_ids"], sorted([house, office, cafe]))
        self.assertTrue(frame["cafe_blackout"])
        locations[house]["power_outage"] = locations[cafe]["power_outage"] = False
        locations[flat]["power_outage"] = True
        frame = self.poll()
        self.assertEqual(frame["blackout_location_ids"], sorted([flat, office]))
        self.assertFalse(frame["cafe_blackout"])
        locations[flat]["power_outage"] = locations[office]["power_outage"] = False
        self.assertEqual(self.poll()["blackout_location_ids"], [])

    def test_live_walk_uses_idle_after_arrival(self):
        agent = self.data["agents"][0]
        agent["movement"] = {"state": "in_transit"}
        row = next(i for i in self.poll()["items"] if i["id"] == agent["id"])
        self.assertEqual((row["walk_clip"], row["clip"]), ("walk", "idle"))

    def test_story_keeps_one_real_exchange_and_expires_on_silence(self):
        a, b = [agent["id"] for agent in self.data["agents"][:2]]
        place = self.data["locations"][0]["id"]

        def speech(turn, speaker, listener, conversation="one"):
            return dict(
                id=f"{conversation}-{turn}",
                tick_no=turn,
                event_type="speech",
                actor_agent_id=speaker,
                target_agent_id=listener,
                actor_name="A\nB",
                location_id=place,
                payload={"conversation_id": conversation, "message": f"原话 {turn}"},
            )

        self.data["recent_events"] = [
            speech(4, b, a),
            speech(3, a, b),
            speech(4, a, b, "other"),
        ]
        self.data["recent_events"][0]["payload"]["relationship_impact"] = {
            "applied": True, "affinity_delta": 0.05,
        }
        for character in self.bridge.assets[2].values():
            character["clips"]["talk"] = "speech"
        self.data["conversations"] = [dict(active_speaker_id=a, participant_ids=[a, b])]
        frame = self.poll()
        rows = frame["story"]
        cast = {r["id"]: r for r in frame["items"]}
        self.assertEqual(cast[b]["action"], "talk")
        self.assertEqual(cast[b]["face_peer"], a)
        self.assertEqual(cast[b]["interaction_id"], "one")
        self.assertEqual(cast[b]["intent"], "talk")
        self.assertEqual(cast[a]["interaction"], "listen")
        self.assertEqual(cast[a]["activity_label"], "倾听中")
        self.assertEqual(cast[a]["reaction"], "好感提升")
        self.assertEqual(cast[b]["activity_label"], "交谈中")
        self.assertEqual(cast[b]["activity_progress"], -1)
        self.assertNotEqual(cast[a]["action"], "talk")
        self.assertEqual([r["id"] for r in rows], ["one-3", "one-4"])
        self.assertEqual((rows[-1]["actor_name"], rows[-1]["text"]), ("A B", "原话 4"))
        self.assertIsNone(self.poll())
        self.data.update(tick=5)
        self.assertEqual(self.poll()["story"], [])

    def test_story_pairs_departure_with_arrival_but_not_a_different_trip(self):
        actor = self.data["agents"][0]["id"]
        place = self.data["locations"][0]["id"]
        departure = dict(
            id="leave",
            tick_no=3,
            event_type="move",
            actor_agent_id=actor,
            payload={
                "movement_id": "trip",
                "to_location_id": place,
                "to_location_name": "广场",
            },
        )
        arrival = dict(
            id="arrive",
            tick_no=4,
            event_type="move_arrived",
            location_id=place,
            actor_agent_id=None,
            payload={"movement_id": "other"},
        )
        self.data["recent_events"] = [departure, arrival]
        self.assertEqual(self.poll()["story"], [])
        arrival["payload"]["movement_id"] = "trip"
        rows = self.poll()["story"]
        self.assertEqual([r["id"] for r in rows], ["leave", "arrive"])
        self.assertEqual(
            (rows[0]["location_id"], rows[0]["location_name"]), (place, "广场")
        )

    def test_jog_and_completed_activity(self):
        a, b = self.data["agents"][:2]
        for character in self.bridge.assets[2].values():
            character["clips"].update(jog="fast", phone="handset")
        a["movement"] = {
            "state": "in_transit",
            "speed_mps": 2.5,
            "id": "trip",
            "to_location_id": "fixture-office",
        }
        b["activity"] = {"status": "completed", "visual_state": "phone"}
        rows = {i["id"]: i for i in self.poll()["items"]}
        self.assertTrue(rows[a["id"]]["jogging"])
        self.assertEqual(rows[a["id"]]["walk_clip"], "fast")
        self.assertEqual(rows[a["id"]]["location_id"], "fixture-office")
        self.assertEqual(rows[a["id"]]["current_location_id"], a["current_location_id"])
        self.assertEqual(rows[a["id"]]["intent"], "move")
        self.assertEqual(rows[a["id"]]["interaction_id"], "trip")
        self.assertEqual(rows[b["id"]]["interaction"], "")
        self.assertEqual(rows[b["id"]]["clip"], "idle")

    def test_resource_queue_and_seated_prop_overlay(self):
        for character in self.bridge.assets[2].values():
            character["clips"].update(sit="seat", queue="wait", drink="cup")
        self.bridge.assets.append({"cup": "mesh"})
        seated, first, second = self.data["agents"][:3]
        seated["activity"] = {
            "current_action": "drink_coffee",
            "activity_type": "drink_coffee",
            "status": "performing",
            "id": "coffee",
            "claimed_resource_ids": ["slot:cafe:old-chair:sit"],
        }
        self.data["object_states"] = [
            dict(
                resource_id="slot:cafe:center-chair:sit",
                occupant_agent_ids=[seated["id"]],
                queue_agent_ids=[],
            ),
            dict(
                resource_id="slot:cafe:coffee-counter:service",
                occupant_agent_ids=[],
                queue_agent_ids=[first["id"], second["id"]],
            ),
        ]
        original = copy.deepcopy(self.data)
        scene = self.bridge.project(self.data)
        self.assertEqual(original, self.data)
        rows = {i["id"]: i for i in scene["items"]}
        row = rows[seated["id"]]
        self.assertEqual(row["resource_id"], "slot:cafe:center-chair:sit")
        self.assertEqual(row["interaction_id"], "coffee")
        self.assertEqual(rows[first["id"]]["resource_id"], "")
        self.assertEqual((row["clip"], row["upper_clip"]), ("seat", "cup"))
        for agent in (first, second):
            self.assertEqual(rows[agent["id"]]["clip"], "wait")
        self.assertNotEqual(
            rows[first["id"]]["position"], rows[second["id"]]["position"]
        )
        seated["movement"] = {"state": "in_transit"}
        row = next(i for i in self.poll()["items"] if i["id"] == seated["id"])
        self.assertNotIn("upper_clip", row)
        self.assertEqual(row["action"], "walk")

    def test_simultaneous_groups_face_the_public_speaker_not_the_next_turn(self):
        for character in self.bridge.assets[2].values():
            character["clips"]["talk"] = "speech"
        a, b, c, d, e = [agent["id"] for agent in self.data["agents"][:5]]
        self.data["conversations"] = [
            dict(id="one", active_speaker_id=b, participant_ids=[a, b, c]),
            dict(id="two", active_speaker_id=e, participant_ids=[d, e]),
        ]
        self.data["recent_events"] = [
            dict(id=key, tick_no=4, event_type="speech", actor_agent_id=actor,
                 target_agent_id=target, payload={"conversation_id": group, "message": "Hi"},
                 visibility=visibility)
            for key, group, actor, target, visibility in [
                ("1", "one", a, c, "public"),
                ("2", "two", d, e, "public"),
                ("3", "two", e, d, "private"),
            ]
        ]
        rows = {i["id"]: i for i in self.poll()["items"]}
        self.assertEqual([rows[i]["face_peer"] for i in (a, b, c, d, e)], [c, a, a, e, d])
        self.assertEqual([rows[i]["interaction"] for i in (a, d)], ["talk", "talk"])

    def test_conversation_tracks_active_speaker_and_ignores_walkers(self):
        for character in self.bridge.assets[2].values():
            character["clips"].update(talk="speech", phone="handset", queue="wait")
        a, b, c, d, e = self.data["agents"][:5]
        a["movement"] = {"state": "paused"}
        b["activity"] = {"visual_state": "talk"}
        c["movement"] = {"state": "in_transit"}
        d["activity"] = {"current_action": "answer_phone"}
        e["activity"] = {"status": "waiting_for_resource"}
        self.data["conversations"] = [
            dict(
                active_speaker_id=a["id"], participant_ids=[i["id"] for i in (a, b, c)]
            )
        ]
        rows = {i["id"]: i for i in self.poll()["items"]}
        self.assertEqual(rows[a["id"]]["face_peer"], b["id"])
        self.assertEqual(rows[b["id"]]["face_peer"], a["id"])
        self.assertEqual(rows[a["id"]]["clip"], "speech")
        self.assertEqual(rows[b["id"]]["clip"], "idle")
        self.assertNotIn("face_peer", rows[c["id"]])
        self.assertEqual(rows[d["id"]]["clip"], "handset")
        self.assertEqual(rows[e["id"]]["clip"], "wait")

    def test_same_tick_controls_and_membership(self):
        self.assertEqual(self.poll()["tick"], 4)
        self.assertIsNone(self.poll())
        self.data.update(run_status="paused", simulation_speed=2)
        row = self.poll()
        self.assertEqual((row["status"], row["speed"]), ("paused", 2))
        agents = self.data.pop("agents")
        self.data.update(agents=[], tick=8)
        self.assertFalse(any(i["kind"] == "agent" for i in self.poll()["items"]))
        self.data.update(agents=agents, tick=9)
        self.assertEqual(sum(i["kind"] == "agent" for i in self.poll()["items"]), 6)

    def test_startup_retries_transport_only(self):
        self.response.read.return_value = json.dumps(self.data).encode()
        conn = self.bridge.connection.return_value
        conn.getresponse.side_effect = [TimeoutError(), self.response]
        with patch("live.time.sleep") as wait:
            self.bridge.connect()
            wait.assert_called_once_with(1)
        self.assertEqual(json.loads(self.target.read_text())["live_version"], 1)

    def test_bad_map_never_retries(self):
        self.data["map_content_hash"] = "invalid"
        self.response.read.return_value = json.dumps(self.data).encode()
        with patch("live.time.sleep") as wait, self.assertRaises(ValueError):
            self.bridge.connect()
        wait.assert_not_called()
        self.assertFalse(self.target.exists())

    def test_reconnect_needs_matching_engine_and_bridge_acknowledgments(self):
        path = self.folder / "events.jsonl"
        events = [
            dict(event="live.disconnected", http_status=503),
            dict(event="detail", code="TW_LIVE_CONNECTION", stale=1),
            dict(event="detail", code="TW_LIVE_CONNECTION", stale=0),
            dict(event="detail", code="TW_LIVE_APPLIED", request_id="new"),
            dict(event="live.acknowledged", recovered=True, request_id="old"),
        ]
        path.write_text("\n".join(map(json.dumps, events)))
        with self.assertRaises(RuntimeError):
            verify_reconnect(path)
        events[-1]["request_id"] = "new"
        path.write_text("\n".join(map(json.dumps, events)))
        verify_reconnect(path)

    def test_outage_and_old_frame_never_roll_back(self):
        self.poll()
        self.response.status = 503
        self.assertIsNone(self.poll())
        self.assertTrue((self.folder / "stale").exists())
        self.response.status = 200
        self.data["tick"] = 3
        self.assertIsNone(self.poll())
        self.assertEqual(self.bridge.last["tick"], 4)
        self.data["tick"] = 4
        self.assertEqual(self.poll()["tick"], 4)
        self.assertFalse((self.folder / "stale").exists())
        self.assertEqual(self.bridge.reconnects, 1)
        self.assertIsNone(self.poll())
        acks = [e.kwargs for e in self.bridge.event.call_args_list if e.args[0] == "live.acknowledged"]
        self.assertEqual([e["recovered"] for e in acks], [False, True])

    def test_wrong_run_or_map_never_published(self):
        self.poll()
        for key, value in (
            ("map_content_hash", "bad"),
            ("run", {"id": "other"}),
            ("simulation_speed", 0),
        ):
            previous = self.data[key]
            self.data[key] = value
            with self.assertRaises(ValueError):
                self.poll()
            self.assertEqual(self.bridge.event.call_args.kwargs["stage"], "project")
            self.assertFalse(self.target.exists())
            self.data[key] = previous

    def test_pending_frame_not_overwritten_and_stop_requires_connection(self):
        self.response.read.return_value = json.dumps(self.data).encode()
        self.bridge.poll()
        before = self.target.read_bytes()
        self.bridge.next_poll = 0
        self.bridge.poll()
        self.assertEqual(self.target.read_bytes(), before)
        self.bridge.connection.assert_called_once()
        self.target.unlink()
        self.response.status = 503
        self.poll()
        self.bridge.duration = 1
        self.bridge.ready = 0
        with self.assertRaisesRegex(RuntimeError, "断线"):
            self.bridge.poll()
        self.assertFalse((self.folder / "stop").exists())
