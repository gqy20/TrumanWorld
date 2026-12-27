import unittest

from unittest.mock import Mock
import test_live
from play import PlayerBridge, choice, command, visible_world


class PlayLiveTest(test_live.LiveFixture):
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
