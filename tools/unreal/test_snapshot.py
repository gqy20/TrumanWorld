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
        self.assertEqual(len({r["asset"] for r in plan["items"] if r["kind"] == "place"}), 7)
        residents = [r for r in plan["items"] if r["kind"] == "agent"]
        self.assertEqual(len({(r["position"], r["offset"]) for r in residents}), 6)
        self.assertEqual(len({r["position"] for r in residents}), 3)

    def test_gardens_are_optional_scenery(self):
        self.assertNotIn("garden_mesh", self.plan())
        models = {v: v for v in (*VISUALS.values(), "park.old-oak", "garden.lantern")}
        scene = project(self.source, self.map, models, self.characters)
        self.assertEqual(scene["garden_mesh"], "garden.lantern")
        props = ("oak", "shrub", "lamp", "bench", "mailbox", "bike", "car")
        models.update({"street." + k: k for k in props})
        scene = project(self.source, self.map, models, self.characters)
        self.assertEqual(scene["street_props"], {k: k for k in props})
        nature = ("pine", "blossom", "reef", "dunegrass")
        models.update({"street." + k: k for k in nature})
        self.assertEqual(set(project(self.source, self.map, models, self.characters)["street_props"]),
                         set(props + nature))
        del models["street.reef"]
        self.assertNotIn("pine", project(self.source, self.map, models, self.characters)["street_props"])
        del models["street.car"]
        self.assertNotIn("street_props", project(self.source, self.map, models, self.characters))
        self.assertEqual(scene["roads"], self.plan()["roads"])

    def test_motion_overrides_activity_and_pause(self):
        a = self.source["agents"][0]
        a["activity"] = {"visual_state": "talk"}
        for state, expected in [(None, "talk"), ("in_transit", "walk"), ("paused", "talk")]:
            a["movement"] = {"state": state}
            row = next(i for i in self.plan()["items"] if i["id"] == a["id"])
            self.assertEqual(row["clip"], expected)
            self.assertEqual(row["paused"], state == "paused")

    def test_refuse_map_drift(self):
        self.source["map_content_hash"] = "old"
        with self.assertRaises(ValueError):
            self.plan()

    def test_cafe_claim_queue_release_and_motion(self):
        a, b, c = self.source["agents"][:3]
        for person in (a, b, c):
            self.characters[person["config_id"]]["clips"].update(sit="sit", queue="queue")
        seat = dict(resource_id="slot:cafe:center-chair:sit", occupant_agent_ids=[a["id"]])
        service = dict(
            resource_id="slot:cafe:coffee-counter:service",
            occupant_agent_ids=[],
            queue_agent_ids=[b["id"], c["id"]],
        )
        self.source["object_states"] = [seat, service]

        def plan():
            return project(
                self.source,
                self.map,
                {v: v for v in VISUALS.values()},
                self.characters,
                {},
            )

        scene = plan()
        slots = scene["cafe"]["slots"]
        self.assertEqual(len(slots), 5)
        self.assertEqual([s["owner"] for s in slots if s["owner"]], [a["id"]])
        people = {i["id"]: i for i in scene["items"] if i["kind"] == "agent"}
        self.assertEqual(people[a["id"]]["action"], "sit")
        self.assertEqual(people[b["id"]]["action"], "queue")
        self.assertNotEqual(people[b["id"]]["position"], people[c["id"]]["position"])
        seat["occupant_agent_ids"].append(c["id"])
        with self.assertRaises(ValueError):
            plan()
        seat["occupant_agent_ids"].clear()
        a["movement"] = {"state": "in_transit"}
        self.assertEqual(next(i for i in plan()["items"] if i["id"] == a["id"])["action"], "walk")

    def test_invalid_coordinate(self):
        self.source["agents"][0]["position_meters"] = [1, 2, float("nan")]
        with self.assertRaises(ValueError):
            self.plan()
