import unittest

from unittest.mock import Mock, patch

import httpx
import test_live
from play import (
    PlayerBridge,
    choice,
    command,
    lease_request,
    player_frame,
    visible_world,
)


class PlayLiveTest(test_live.LiveFixture):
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
        bridge.last = dict(story=["past"], timeline=["past"])
        bridge.change_role(2)
        self.assertEqual(bridge.role, 2)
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

    def test_showcase_requires_actual_displacement(self):
        from play import verify_showcase

        rows = [dict(event="play.view", clues=1)]
        for role in ["truman", "observer", "director"]:
            rows.extend(
                [
                    dict(event="play.switch", role=role),
                    dict(event="play.action", http_status=200),
                ]
            )
        rows.extend(
            dict(event="detail", code=code, position=[0, 0, 0])
            for code in ["TW_PLAYER_WALK", "TW_PLAYER_STOP"]
        )
        with self.assertRaises(RuntimeError):
            verify_showcase(rows)
        rows[-1]["position"][1] = 200
        verify_showcase(rows)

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

    def test_world_selection(self):
        saves = [{"id": "saved"}]
        self.assertEqual(choice("-1 30 2", saves), (None, 30, 2))
        self.assertEqual(choice("0 6 1", saves), ("saved", 6, 1))
        for value in ("-2 6 1", "1 6 1", "-1 18 2", "-1 30 4"):
            with self.assertRaises(ValueError):
                choice(value, saves)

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
