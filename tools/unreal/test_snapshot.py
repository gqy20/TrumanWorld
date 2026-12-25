import json
import unittest

from snapshot import FIXTURE, MAP, VISUALS, centimeters, project


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self.source = json.loads(FIXTURE.read_text())
        self.map = json.loads(MAP.read_text(encoding="utf-8"))
        self.characters = {
            a["config_id"]: {
                "mesh": "mesh",
                "clips": {"idle": "idle", "walk": "walk", "talk": "talk"},
            }
            for a in self.source["agents"]
        }

    def plan(self):
        return project(self.source, self.map, {v: v for v in VISUALS.values()}, self.characters)

    def test_axes_and_overlap(self):
        self.assertEqual(centimeters([1, 2, 3]), [-300, 100, 200])
        plan = self.plan()
        self.assertEqual(len(plan["roads"]), 15)
        self.assertEqual(len(plan["items"]), 13)
        residents = [r for r in plan["items"] if r["kind"] == "agent"]
        self.assertEqual(len({(r["position"], r["offset"]) for r in residents}), 6)
        self.assertEqual(len({r["position"] for r in residents}), 3)

    def test_motion_overrides_activity_and_pause(self):
        a = self.source["agents"][0]
        a["activity"] = {"visual_state": "talk"}
        for state, expected in [(None, "talk"), ("in_transit", "walk"), ("paused", "idle")]:
            a["movement"] = {"state": state}
            row = next(i for i in self.plan()["items"] if i["id"] == a["id"])
            self.assertEqual(row["clip"], expected)
            self.assertEqual(row["paused"], state == "paused")

    def test_refuse_map_drift(self):
        self.source["map_content_hash"] = "old"
        with self.assertRaises(ValueError):
            self.plan()

    def test_invalid_coordinate(self):
        self.source["agents"][0]["position_meters"] = [1, 2, float("nan")]
        with self.assertRaises(ValueError):
            self.plan()
