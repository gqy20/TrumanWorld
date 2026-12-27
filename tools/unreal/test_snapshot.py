import json
import unittest

from snapshot import FIXTURE, MAP, VISUALS, add_layout, centimeters, project, town_layout


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self.source = json.loads(FIXTURE.read_text(encoding="utf-8"))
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

    def test_public_identity_is_independent_of_rig_and_destination(self):
        agent = self.source["agents"][0]
        agent.update(
            name="另一个居民", occupation="咖啡师", current_location_id=None,
            movement=dict(state="in_transit", to_location_id="fixture-office", progress=.25),
            private_memory="never-render", trust_score=42,
        )
        scene = self.plan()
        rows = {i["id"]: i for i in scene["items"]}
        resident = rows[agent["id"]]
        self.assertEqual((resident["name"], resident["occupation"]), ("另一个居民", "咖啡师"))
        self.assertEqual(resident["current_location_id"], "")
        self.assertEqual(rows["fixture-office"]["name"], "港务办公室")
        self.assertEqual(resident["activity_label"], "前往港务办公室")
        self.assertEqual(resident["activity_progress"], .25)
        self.assertNotIn("never-render", str(scene))
        self.assertNotIn("trust_score", str(scene))
        del agent["name"], agent["occupation"]
        agent["current_location_id"] = "another-run-office"
        legacy = next(i for i in self.plan()["items"] if i["id"] == agent["id"])
        self.assertFalse(legacy["name"] or legacy["occupation"] or legacy["current_location_id"])

    def test_public_speech_is_scoped_sorted_deduplicated_and_bounded(self):
        speaker, listener = [row["id"] for row in self.source["agents"][:2]]
        speech = dict(
            id="one", event_type="speech", tick_no=1, actor_agent_id=speaker,
            target_agent_id=listener, payload={"message": "  早上\n好 ", "memory": "private"},
        )
        self.source.update(tick=2, recent_events=[
            speech, speech, speech | dict(id="future", tick_no=3),
            speech | dict(id="unknown", actor_agent_id="foreign"),
            speech | dict(id="second", tick_no=2, target_agent_id="foreign",
                          payload={"message": "早上 好", "conversation_id": "pair"}),
            speech | dict(id="hidden", visibility="private"),
            speech | dict(id="secret", event_type="reflection"),
        ])
        self.assertEqual(self.plan()["public_speech"], [
            dict(actor_id=speaker, target_id="", message="早上 好", tick=2,
                 event_id="second", conversation_id="pair"),
            dict(actor_id=speaker, target_id=listener, message="早上 好", tick=1,
                 event_id="one", conversation_id=""),
        ])
        self.source["recent_events"] = [speech | dict(id=str(i)) for i in range(40)]
        self.assertEqual(len(self.plan()["public_speech"]), 32)

    def test_overhead_uses_current_public_signals_only(self):
        a, b, c = self.source["agents"][:3]
        a.update(activity=dict(status="performing", activity_type="prepare_meal",
                               progress=.5, visual_state="surprised"))
        b.update(activity=dict(status="waiting_for_resource", current_action="order_coffee"))
        c.update(status={"mental_state": {"emotions": "secret"}},
                 activity=dict(status="completed", visual_state="celebrate", progress=1))
        self.source.update(tick=3, recent_events=[
            dict(tick_no=3, actor_agent_id=c["id"], event_type="move_rejected", visibility="private"),
            dict(tick_no=2, actor_agent_id=c["id"], event_type="move_rejected"),
        ])
        rows = {i["id"]: i for i in self.plan()["items"]}
        self.assertEqual(rows[a["id"]]["activity_label"], "备餐中")
        self.assertEqual(rows[a["id"]]["activity_progress"], .5)
        self.assertEqual(rows[a["id"]]["public_mood"], "惊讶")
        self.assertEqual(rows[b["id"]]["activity_label"], "等待点单")
        self.assertEqual(rows[c["id"]]["activity_progress"], -1)
        self.assertFalse(rows[c["id"]]["reaction"] or rows[c["id"]]["public_mood"])
        self.assertNotIn("secret", str(rows))
        a["activity"]["progress"] = float("nan")
        self.source["recent_events"].append(
            dict(tick_no=3, actor_agent_id=c["id"], event_type="move_rejected")
        )
        rows = {i["id"]: i for i in self.plan()["items"]}
        self.assertEqual(rows[a["id"]]["activity_progress"], -1)
        self.assertEqual(rows[c["id"]]["reaction"], "行动受阻")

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
        models["demo.A01"] = "pier"
        self.source["world_clock"] = {"hour": 18, "minute": 15}
        dusk = project(self.source, self.map, models, self.characters)
        self.assertEqual(dusk["demo_assets"], {"A01": "pier"})
        self.assertEqual(dusk["hour"], 18.25)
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

    def test_town_layout_is_visual_only(self):
        models = {k: "/Game/Generated/Automation/LOD/Classic_" + k for k in VISUALS.values()}
        models.update({"park.old-oak": "oak", "garden.lantern": "garden"})
        scene = project(self.source, self.map, models, self.characters)
        self.assertEqual(len(scene["backlots"]), 5)
        self.assertEqual(scene["backlots"][0]["position"], [1680, -1320, 0])
        self.assertEqual(scene["stall"], [-1105, 856, 0])
        self.assertEqual(scene["tree_belt"][0]["position"], [-1110, 1690, 0])
        models.update({f"demo.C{i:02}": f"/Game/Generated/Automation/LOD/Classic_{i}" for i in range(1, 9)})
        expanded = project(self.source, self.map, models, self.characters)
        self.assertEqual(len({lot["mesh"] for lot in expanded["backlots"]}), 8)
        self.assertEqual(expanded["backlots"][-1]["yaw"], 0)
        self.assertEqual(expanded["items"], scene["items"])
        office = next(row for row in scene["items"] if row["asset"] == "office.midrise")
        self.assertEqual(office["display_offset"], [100, -175, 0])
        self.assertEqual(scene["roads"], self.plan()["roads"])
        self.assertEqual(
            [(row["id"], row["position"]) for row in scene["items"]],
            [(row["id"], row["position"]) for row in self.plan()["items"]],
        )
        layout = town_layout()
        for change in (
            {"map_id": "wrong-map"},
            {"backlots": [dict(layout["backlots"][0], height_cm=-1)]},
            {"stall": [False, 0, 0]},
        ):
            with self.assertRaises(ValueError):
                add_layout(scene, models, layout | change)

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
