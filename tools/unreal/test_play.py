import unittest

from unittest.mock import Mock, patch

import httpx
import test_live
from play import (
    PlayerBridge,
    choice,
    command,
    lease_request,
    load_resume,
    player_frame,
    visible_world,
    walk_request,
)


class PlayLiveTest(test_live.LiveFixture):
    def test_position_replaced_during_claim_is_retried(self):
        from pathlib import Path

        bridge = Mock(folder=self.folder, role=2, inside="", last={"player": {"id": "me", "paused": False}})
        bridge.submit_position.return_value = httpx.Response(200)
        position = self.folder / "position.txt"
        position.write_text("me 4 0 0")
        previous = self.folder / "position.read"
        previous.write_text("previous")
        with patch.object(Path, "replace", side_effect=FileNotFoundError):
            PlayerBridge.controls(bridge)
        self.assertEqual(previous.read_text(), "previous")
        bridge.event.assert_not_called()
        position.write_text("me 5 -123 240")
        PlayerBridge.controls(bridge)
        self.assertEqual(bridge.submit_position.call_args.args[1]["tick"], 5)
        position.write_text("invalid")
        PlayerBridge.controls(bridge)
        bridge.event.assert_called_with("play.control_failed", control="position", error_type="ValueError")

    def test_social_rejection_resets_wait_without_echo(self):
        for status, code, hint in (
            (409, "NOT_ON_SITE", "走远"),
            (409, "ACTION_CONFLICT", "时间"),
            (401, "INVALID_PLAY_SESSION", "身份"),
            (422, "invalid", "内容"),
        ):
            message = PlayerBridge.action_feedback(
                httpx.Response(status, json={"code": code, "detail": "private-marker"}),
                {"action": "talk", "agent_id": "resident", "text": "private-marker"},
            )
            self.assertIn("未接受", message)
            self.assertIn(hint, message)
            self.assertNotIn("private-marker", message)

    def test_quick_outage_tracks_same_place_after_role_switch(self):
        client = Mock()
        bridge = PlayerBridge("http://localhost/api", self.bridge.run, self.folder,
                              self.bridge.assets, Mock(), 0, client=client, role=3, admin={})
        bridge.ready = 1
        bridge.place_ids = {"cafe"}
        bridge.last = {"player": {"peers": [], "notes": []}, "tick": 5,
                       "items": [{"id": "cafe", "name": "咖啡馆"}]}
        client.post.return_value = httpx.Response(200, json={"run_id": bridge.run, "status": "queued"})
        (self.folder / "action.txt").write_text("5 64 cafe", encoding="utf8")
        with patch.object(bridge, "controls"), patch("play.Live.poll"):
            bridge.poll()
        key = client.post.call_args.kwargs["headers"]["X-Request-ID"]
        self.assertIn("咖啡馆", (self.folder / "receipt.txt").read_text(encoding="utf8"))
        bridge.role = 2
        bridge.sync_director()
        self.assertIsNone(bridge.workbench)
        bridge.role = 3
        bridge.sync_director()
        self.assertEqual(bridge.workbench.pending[key]["location_id"], "cafe")
        world = dict(tick=6, locations=[dict(id="other", location_type="home", power_outage=True)])
        with patch("workbench.refresh_history"):
            self.assertIsNone(bridge.workbench.observe(world, "other-site"))
            world["locations"].append(dict(id="cafe", location_type="cafe", power_outage=True))
            self.assertEqual(bridge.workbench.observe(world, "verified"), "cafe")
            self.assertIsNone(bridge.workbench.observe(world, "already-observed"))
            bridge.workbench.pending[key] = dict(submitted_tick=5, duration_ticks=3,
                                                 location_id="cafe", event_type="power_outage")
            world["tick"] = 9
            self.assertIsNone(bridge.workbench.observe(world, "expired"))

    def test_reply_needs_new_tick_peer_and_words(self):
        bridge = Mock(model_check=False, talk=("key", 5, "a", "hello"))
        row = dict(tick=6, agent_id="a", text="hello", reply="yes")
        for mismatch in (dict(tick=5), dict(agent_id="b"), dict(text="")):
            self.assertIsNone(PlayerBridge.matched_reply(bridge, {"history": [row | mismatch]}))
        self.assertEqual(PlayerBridge.matched_reply(bridge, {"history": [row]}), "key")
        self.assertIsNone(bridge.talk)

    def test_departed_peer_never_retargets_or_sends(self):
        client = Mock()
        bridge = PlayerBridge(
            "http://localhost/api",
            self.bridge.run,
            self.folder,
            self.bridge.assets,
            Mock(),
            0,
            client=client,
            role=2,
            admin={},
        )
        bridge.ready = 1
        bridge.last = {"player": {"peers": [{"id": "other"}], "notes": []}}
        action = self.folder / "action.txt"
        action.write_text("5 82 departed private-marker", encoding="utf8")
        with patch.object(bridge, "controls"), patch("play.Live.poll"):
            bridge.poll()
        client.post.assert_not_called()
        self.assertFalse(action.exists())
        receipt = (self.folder / "receipt.txt").read_text(encoding="utf8")
        self.assertIn("已离开", receipt)
        self.assertNotIn("private-marker", receipt)

    def test_resume_validates_world_and_resident(self):
        path = self.folder / "last-world.json"
        saves = [{"id": "town"}]
        for text in (
            "corrupt",
            "{}",
            '{"run":"other","role":1,"resident":null}',
            '{"run":"town","role":4,"resident":null}',
        ):
            path.write_text(text)
            self.assertIsNone(load_resume(path, saves))
        path.write_text('{"run":"town","role":4,"resident":"emma"}')
        self.assertEqual(load_resume(path, saves), ("town", 6, 4, "emma"))

    def test_switch_releases_old_session_and_forgets_story(self):
        client = Mock()
        client.headers = {"Authorization": "Bearer previous"}
        bridge = PlayerBridge(
            "http://localhost/api",
            self.bridge.run,
            self.folder,
            self.bridge.assets,
            Mock(),
            0,
            client=client,
            role=3,
            admin={},
            grant=lambda role: {"token": "fresh"},
        )
        self.assertTrue((self.folder / "director.enabled").is_file())
        (self.folder / "director.json").write_text("{}")
        bridge.last = dict(story=["past"], timeline=["past"])
        bridge.change_role(2)
        self.assertEqual(bridge.role, 2)
        self.assertIsNone(bridge.workbench)
        for name in ("director.enabled", "director.json"):
            self.assertFalse((self.folder / name).exists())
        self.assertEqual(client.headers, {"Authorization": "Bearer fresh"})
        self.assertEqual(bridge.last, dict(story=[], timeline=[]))
        client.delete.assert_called_once_with("sessions/current")
        with self.assertRaises(ValueError):
            bridge.change_role(7)

    def test_two_frames_and_one_start(self):
        client = Mock()
        start = Mock()
        live = PlayerBridge(
            "http://localhost/api",
            self.bridge.run,
            self.folder,
            self.bridge.assets,
            Mock(),
            0,
            client=client,
            role=1,
            admin={},
            start=start,
        )
        live.connection = self.bridge.connection
        self.bridge = live
        for tick in (4, 5):
            self.data["tick"] = tick
            client.get.return_value.raise_for_status.return_value.json.return_value = (
                dict(
                    role="observer",
                    tick=tick,
                    agents=self.data["agents"],
                    locations=self.data["locations"],
                )
            )
            self.poll()
            self.assertEqual(live.last["tick"], tick)
        start.assert_called_once()


class PlayTest(unittest.TestCase):
    @patch("play.ue")
    def test_showcase_requires_recording(self, engine):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from play import stage

        with TemporaryDirectory() as tmp:
            engine.OUT = Path(tmp)
            with self.assertRaisesRegex(RuntimeError, "Missing HUD recording"):
                stage("live", showcase=True)
            with patch.dict("os.environ", INSIGHTS="0"):
                stage("live", showcase=True, benchmark=True)
            self.assertTrue(engine.step.call_args.kwargs["opts"].benchmark)
            with patch.dict("os.environ", INSIGHTS="1"):
                with self.assertRaisesRegex(RuntimeError, "Missing Unreal Insights trace"):
                    stage("live", showcase=True, benchmark=True)

    def test_follow_up_needs_own_note_and_nearby_peer(self):
        line = "7 67 emma outage"
        self.assertEqual(
            command(4, line, set(), "emma", {"outage"})[1],
            dict(tick=7, action="ask", agent_id="emma", clue_id="outage"),
        )
        for peer, notes in [("alice", {"outage"}), ("emma", set())]:
            with self.assertRaises(ValueError):
                command(4, line, set(), peer, notes)

    def test_guide_checks_the_original_place_and_fresh_reply(self):
        from play import verify_guide

        rows = [
            dict(event="play.switch", role="director"),
            dict(event="director.receipt", request_id="a", event_type="power_outage",
                 status="accepted", location_id="home"),
            dict(event="director.observed", request_id="a", event_type="power_outage",
                 location_id="home", frame_id="f"),
            dict(event="live.acknowledged", request_id="f"),
            dict(event="detail", code="TW_GUIDE_OUTAGE", tick=1),
            dict(event="detail", code="TW_GUIDE_RESTORED", tick=4),
            dict(event="play.switch", role="truman"),
            dict(event="play.action", role="truman", action="talk", http_status=200, request_id="b"),
            dict(event="play.view", role="truman", reply_to="b"),
            dict(event="play.switch", role="resident"),
            dict(event="play.switch", role="director"),
            dict(event="detail", code="TW_GUIDE_OK", tick=6),
        ]
        verify_guide(rows)
        with self.assertRaisesRegex(RuntimeError, "model reply proof"):
            verify_guide(rows + [dict(event="play.model_reply", request_id="a")], True)
        verify_guide(rows[:8] + [dict(event="play.model_reply", request_id="b")] + rows[8:], True)
        with self.assertRaisesRegex(RuntimeError, "post-recovery"):
            verify_guide(rows[:5] + rows[7:9] + rows[5:7] + rows[9:])
        for i, change in [(2, dict(location_id="cafe")), (5, dict(tick=1)), (8, dict(reply_to="old"))]:
            with self.assertRaises(RuntimeError):
                verify_guide(rows[:i] + [rows[i] | change] + rows[i + 1:])

    def test_retry_requires_a_new_reply_after_conflict(self):
        from play import verify_retry

        rows = [
            dict(event="play.action", action="talk", request_id="a", http_status=200, submitted_tick=0),
            dict(event="play.view", reply_to="a"),
            dict(event="play.action", action="talk", request_id="b", http_status=409, submitted_tick=0),
            dict(event="detail", code="TW_RETRY_DRAFT"),
            dict(event="play.action", action="talk", request_id="c", http_status=200, submitted_tick=1),
            dict(event="play.view", reply_to="c"),
            dict(event="detail", code="TW_RETRY_OK"),
        ]
        verify_retry(rows)
        for key in ("a", "b", None):
            rows[5]["reply_to"] = key
            with self.assertRaises(RuntimeError):
                verify_retry(rows)

    def test_showcase_metrics_distinguish_open_waits(self):
        from play import showcase_metrics

        result = showcase_metrics([
            dict(code="TW_YIELD", agent_id="a", waiting=1),
            dict(code="TW_YIELD", agent_id="b", waiting=1, engine_time="2026.12.28-09.00.00:100"),
            dict(code="TW_YIELD", agent_id="c", waiting=1),
            dict(code="TW_AGENT_REMOVED", agent_id="c"),
            dict(code="TW_YIELD", agent_id="a", waiting=0, seconds=4.2, wall_s=1.73),
            dict(code="TW_HUD_RECORD_DONE", game_fps=53, capture_fps=25,
                 engine_time="2026.12.28-09.00.12:100"),
        ])
        self.assertEqual(result["still_waiting"], 1)
        self.assertEqual(result["longest_open_wait_s"], 12)
        self.assertEqual(result["longest_finished_wait_s"], 1.73)
        self.assertEqual(result["longest_sim_wait_s"], 4.2)
        self.assertEqual(result["waits_over_2s"], 0)
        self.assertIsNone(showcase_metrics([])["longest_finished_wait_s"])
        self.assertEqual(result["capture_fps"], 25)

    def test_showcase_requires_actual_displacement(self):
        from play import verify_showcase

        rows = [
            dict(
                event="play.view",
                clues=2,
                linked=True,
                replied=True,
                turns=3,
                relationships=1,
            ),
            dict(
                event="play.view",
                role="resident",
                clues=1,
                profile=True,
                entered=True,
                purchased=True,
                sky="rain",
                agreed=True,
                brewed=True,
                seated=True,
                consumed=True,
            ),
            dict(event="play.view", role="truman", onsite=False),
            dict(event="play.walk", http_status=200),
            dict(event="director.receipt", status="accepted", event_type="speed"),
            dict(event="play.clock", state="pause"),
            dict(event="play.clock", state="resume"),
            dict(event="play.door", entered=True),
            dict(event="play.door", entered=False),
        ]
        rows.extend(
            dict(event="play.switch", role=r)
            for r in ("truman", "resident", "observer", "director")
        )
        rows.extend(
            dict(event="play.action", action=a, http_status=200)
            for a in (
                "power_outage",
                "investigate",
                "ask",
                "talk",
                "share",
                "talk",
                "talk",
                "move",
                "take",
                "brew",
                "sit",
                "use",
                "buy",
            )
        )
        for i, row in enumerate(list(rows)):
            if row.get("action") == "talk":
                row["request_id"] = str(i)
                rows.append(dict(event="play.view", reply_to=str(i)))
        rows.extend(
            dict(event="detail", code=code, position=[0, 0, 0])
            for code in ["TW_PLAYER_WALK", "TW_PLAYER_STOP"]
        )
        with self.assertRaises(RuntimeError):
            verify_showcase(rows)
        rows[-1]["position"][1] = 200
        with self.assertRaisesRegex(RuntimeError, "matched conversation"):
            verify_showcase(rows[:-3] + rows[-2:])
        verify_showcase(rows)
        rows.append(dict(event="play.walk", http_status=409))
        with self.assertRaises(RuntimeError):
            verify_showcase(rows)
        rows.pop()
        rows[1]["purchased"] = False
        with self.assertRaises(RuntimeError):
            verify_showcase(rows)

    @patch("play.time.sleep")
    def test_walk_rechecks_owner_across_tick_lock(self, sleep):
        request = httpx.Request("POST", "http://localhost/position")
        busy = httpx.Response(409, text="RUN_TICK_IN_PROGRESS", request=request)
        stale = httpx.Response(409, text="POSITION_CONFLICT", request=request)
        for owner, tick, expected in (
            ("a", 8, 200),
            ("b", 8, 409),
            ("a", 7, 409),
            ("a", 9, 409),
        ):
            bridge = Mock()
            bridge.client.post.side_effect = [
                busy,
                stale,
                httpx.Response(200, request=request),
            ]
            bridge.client.get.return_value = httpx.Response(
                200, request=request, json=dict(agent_id=owner, tick=tick)
            )
            payload = dict(tick=7, position_meters=[1, 0, 1])
            response = PlayerBridge.submit_position(bridge, "a", payload)
            self.assertEqual(response.status_code, expected)
            self.assertEqual(payload["tick"], 8 if expected == 200 else 7)

    @patch("play.time.sleep")
    def test_only_retries_tick_lock(self, sleep):
        req = httpx.Request("POST", "http://127.0.0.1/session")
        busy = httpx.Response(409, text="RUN_TICK_IN_PROGRESS", request=req)
        ok = httpx.Response(200, request=req)
        create = Mock(side_effect=[busy, ok])
        self.assertIs(lease_request(create, "sessions"), ok)
        sleep.assert_called_once()
        denied = Mock(
            return_value=httpx.Response(409, text="AGENT_CONTROLLED", request=req)
        )
        with self.assertRaises(httpx.HTTPStatusError):
            lease_request(denied, "sessions")
        denied.assert_called_once()

    def test_local_props_and_gift_are_role_scoped(self):
        for key, action in enumerate(("take", "use", "sit", "brew"), 90):
            self.assertEqual(
                command(4, f"3 {key}", set())[1], dict(tick=3, action=action)
            )
        self.assertEqual(command(2, "3 94 emma", set(), "emma")[1]["action"], "gift")
        for role, line in [(3, "3 90"), (1, "3 91"), (2, "3 94 alice"), (4, "3 92 x")]:
            with self.assertRaises(ValueError):
                command(role, line, set(), "emma")

    def test_only_weather_retries_at_next_tick(self):
        conflict = httpx.Response(409, text="ACTION_CONFLICT")
        bridge = Mock()
        bridge.client.post.side_effect = [
            conflict,
            httpx.Response(200),
            conflict,
            conflict,
        ]
        view = bridge.client.get.return_value.raise_for_status.return_value
        view.json.return_value = {"tick": 10}
        submit = PlayerBridge.submit_action
        rain = dict(tick=9, action="rain")
        self.assertEqual(submit(bridge, "environment", rain).status_code, 200)
        bridge.client.post.assert_called_with(
            "environment", json=dict(tick=10, action="rain")
        )
        self.assertIs(
            submit(bridge, "environment", dict(tick=9, action="restock")), conflict
        )
        view.json.return_value = {"tick": 11}
        self.assertIs(submit(bridge, "environment", rain), conflict)
        self.assertEqual(bridge.client.post.call_count, 4)

    def test_environment_requires_director(self):
        self.assertEqual(
            command(3, "9 262", set()), ("environment", dict(tick=9, action="rain"))
        )
        for role in (1, 2, 4):
            with self.assertRaises(ValueError):
                command(role, "9 262", set())

    def test_world_selection(self):
        saves = [{"id": "saved"}]
        self.assertEqual(choice("-1 30 2", saves), (None, 30, 2))
        self.assertEqual(choice("0 6 1", saves), ("saved", 6, 1))
        for value in ("-2 6 1", "1 6 1", "-1 18 2", "-1 30 5"):
            with self.assertRaises(ValueError):
                choice(value, saves)

    def test_resident_actions_and_coordinates(self):
        self.assertEqual(choice("-1 12 4", []), (None, 12, 4))
        self.assertEqual(
            command(4, "3 82 a 大家 还好吗", set(), "a")[1]["text"], "大家 还好吗"
        )
        self.assertEqual(
            command(2, "3 77 a note", set(), "a", {"note"})[1]["clue_id"], "note"
        )
        self.assertEqual(command(4, "3 76", set())[1]["action"], "buy")
        for role, line in [
            (1, "3 76"),
            (3, "3 82 a Hi"),
            (4, "3 77 a other"),
            (4, "3 82 b Hi"),
        ]:
            with self.assertRaises(ValueError):
                command(role, line, set(), "a", {"note"})
        self.assertEqual(
            walk_request("me 5 -123 240", {"id": "me"})["position_meters"],
            [2.4, 0, 1.23],
        )
        for line in ["old 5 -123 240", "me 2 NaN 2"]:
            with self.assertRaises(ValueError):
                walk_request(line, {"id": "me"})

    def test_permissions(self):
        places = {"cafe"}
        self.assertEqual(
            command(2, "4 63 cafe", places),
            ("actions", dict(tick=4, action="move", location_id="cafe")),
        )
        self.assertEqual(
            command(3, "4 64 cafe", places)[1]["event_type"], "power_outage"
        )
        self.assertEqual(command(2, "4 65", places)[1]["action"], "work")
        for role, text in (
            (1, "4 63 cafe"),
            (3, "4 65 cafe"),
            (2, "4 63 private"),
            (3, "4 64"),
        ):
            with self.assertRaises(ValueError):
                command(role, text, places)

    def test_inquiry_commands_only_use_local_peer(self):
        self.assertEqual(
            command(2, "5 66", set()), ("actions", dict(tick=5, action="investigate"))
        )
        self.assertEqual(
            command(2, "6 67 b", set(), "b")[1],
            dict(tick=6, action="ask", agent_id="b"),
        )
        for role, text in [
            (1, "5 66"),
            (3, "5 66"),
            (2, "5 67 private"),
            (2, "5 66 a"),
        ]:
            with self.assertRaises(ValueError):
                command(role, text, set(), "b")

    def test_notebook_is_scoped_and_shows_newest_first(self):
        people = [
            dict(id="a", location_id="home"),
            dict(id="b", location_id="office"),
            dict(id="c", name="Emma", location_id="home"),
        ]
        data = dict(agents=[dict(config_id="truman", current_location_id="home")])
        view = dict(
            agent_id="a",
            agents=people,
            clues=[dict(title="new"), dict(title="old")],
            feedback="found",
        )
        frame = player_frame(data, view, 2)
        self.assertEqual(
            (frame["peer"], frame["title"], frame["count"]), ("c", "new", 2)
        )
        for role in (1, 3):
            frame = player_frame(data, dict(view, agent_id=None), role)
            self.assertEqual(
                (frame["peer"], frame["count"], frame["feedback"]), ("", 0, "")
            )

    def test_hero_scope_and_race(self):
        world = dict(
            tick=3,
            agents=[dict(id="a"), dict(id="b")],
            recent_events=[{}],
            town_society={"secret": 1},
        )
        view = dict(tick=3, role="truman", agent_id="a", agents=[dict(id="a")])
        scoped = visible_world(world, view, 2)
        self.assertEqual(scoped["agents"], [dict(id="a")])
        self.assertFalse(scoped["recent_events"])
        self.assertFalse(scoped["town_society"])
        with self.assertRaises(OSError):
            visible_world(world, dict(view, tick=4), 2)
        with self.assertRaises(ValueError):
            visible_world(world, dict(view, agents=[]), 2)
