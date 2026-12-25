import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from live import Live
import snapshot


class LiveTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.target = self.folder / "live.json"
        self.data = json.loads(snapshot.FIXTURE.read_text(encoding="utf-8"))
        run = "be04d5c8-42cf-4811-9e55-e2a72f8cbd28"
        self.data.update(run={"id": run}, run_status="running", simulation_speed=1, tick=4)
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

    def poll(self):
        self.bridge.next_poll = 0
        self.response.read.return_value = json.dumps(self.data).encode()
        self.bridge.poll()
        if self.target.exists():
            row = json.loads(self.target.read_text())
            self.target.unlink()
            return row

    def test_live_walk_uses_idle_after_arrival(self):
        agent = self.data["agents"][0]
        agent["movement"] = {"state": "in_transit"}
        row = next(i for i in self.poll()["items"] if i["id"] == agent["id"])
        self.assertEqual((row["walk_clip"], row["clip"]), ("walk", "idle"))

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
