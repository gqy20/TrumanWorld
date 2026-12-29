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

    def test_room_scoped_to_current_residence(self):
        home = next(p["id"] for p in self.source["locations"] if p["location_type"] == "home")
        agent = self.source["agents"][0]
        agent.update(current_location_id=home, movement=None)
        def unit():
            return next(r["room_id"] for r in self.plan()["items"] if r["id"] == agent["id"])

        self.assertEqual(unit(), "")
        agent["room_id"] = f"{home}/101"
        self.assertEqual(unit(), "101")
        for bad in ("other/101", 101, home + "/../101", home + "/" + "1" * 25):
            agent["room_id"] = bad
            with self.assertRaisesRegex(ValueError, "无效住宅单元"):
                self.plan()
        public = next(p["id"] for p in self.source["locations"] if p["location_type"] != "home")
        agent.update(current_location_id=public, room_id=f"{public}/101")
        with self.assertRaisesRegex(ValueError, "无效住宅单元"):
            self.plan()
        agent.update(current_location_id=home, room_id=f"{home}/101", movement={"state": "in_transit"})
        with self.assertRaisesRegex(ValueError, "无效住宅单元"):
            self.plan()

    def test_ordinary_resident_reuses_a_mesh_without_reusing_identity(self):
        original=self.source["agents"][0]
        extra=dict(original,id="run-resident-01",config_id="resident-01",name="David")
        self.source["agents"].append(extra)
        rows={row["id"]:row for row in self.plan()["items"]}
        self.assertEqual(rows[extra["id"]]["mesh"],rows[original["id"]]["mesh"])
        self.assertEqual(rows[extra["id"]]["name"],"David")
        self.characters["resident-01"] = dict(self.characters[original["config_id"]], mesh="david")
        rows = {row["id"]: row for row in self.plan()["items"]}
        self.assertEqual(rows[extra["id"]]["mesh"], "david")
        self.assertEqual(rows[original["id"]]["mesh"], "mesh")
        extra["visual_asset_id"]="narrative_world/missing"
        with self.assertRaises(ValueError):
            self.plan()

    def test_construction_and_indoor_claims_do_not_compete(self):
        from snapshot import outdoor_actions

        worker = dict(
            id="a",
            kind="agent",
            action="idle",
            paused=False,
            current_location_id="cafe",
            clips={"use_object": "build", "sit": "chair"},
        )
        project = dict(
            id="terrace", location_id="cafe", status="building", worker_id="a", users=[]
        )
        scene = dict(items=[worker], town_society=dict(projects=[project]))
        outdoor_actions(scene)
        self.assertEqual((worker["intent"], worker["clip"]), ("build", "build"))
        self.assertFalse(worker["seated"])
        project.update(status="active", users=["a"])
        worker.update(resource_id="slot:cafe:chair")
        outdoor_actions(scene)
        self.assertFalse(worker["seated"])
        worker.update(resource_id="")
        outdoor_actions(scene)
        self.assertTrue(worker["seated"])
        self.assertEqual(worker["resource_id"], "project:terrace:0")

    def test_second_site_moves_worker_and_seats_with_the_asset(self):
        from snapshot import outdoor_actions
        row=dict(id="a",kind="agent",paused=False,current_location_id="cafe",
                 clips={"carry":"crate","sit":"chair"},action="idle")
        project=dict(id="terrace",location_id="cafe",site=1,status="building",worker_id="a",users=[])
        scene=dict(items=[row],town_society=dict(projects=[project]))
        outdoor_actions(scene)
        self.assertEqual(row["position"],[690,175,3])
        self.assertEqual(row["clip"],"crate")
        row["resource_id"]=""
        project.update(status="active",users=["a"])
        outdoor_actions(scene)
        self.assertEqual(row["position"],[825,92,-29])

    def test_project_drops_untrusted_asset_paths_and_foreign_residents(self):
        a = self.source["agents"][0]["id"]
        site = self.source["locations"][0]["id"]
        p = dict(
            id="square",
            location_id=site,
            proposer_id=a,
            status="active",
            x=-275,
            mesh="secret",
            users=[a, a, "unknown"],
            worker_id="unknown",
        )
        self.source["town_society"] = dict(
            projects=[
                p,
                dict(p, id="yard", visibility="private"),
                dict(p, id="terrace", location_id="elsewhere"),
                dict(p, id="not_a_site"),
            ]
        )
        rows = self.plan()["town_society"]["projects"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["users"], [a])
        self.assertEqual(rows[0]["x"], -275)
        self.assertNotIn("secret", str(rows))
        self.assertNotIn("unknown", str(rows))

    def test_employment_only_references_visible_businesses(self):
        agent = self.source["agents"][0]["id"]
        self.source["town_society"] = dict(
            businesses=[dict(id="office"), dict(id="hidden", visibility="private")],
            contracts=[
                dict(id=str(i), kind="employment", from_id=key, to_id=agent, amount=6)
                for i, key in enumerate(("office", "hidden", agent))
            ],
        )
        jobs = self.plan()["town_society"]["contracts"]
        self.assertEqual([job.get("from_id") for job in jobs], ["office", None, None])
        self.assertTrue(all(job["to_id"] == agent for job in jobs))

    def test_society_only_projects_director_fields_and_local_people(self):
        a, b = (r["id"] for r in self.source["agents"][:2])
        place = self.source["locations"][0]["id"]
        self.assertNotIn("town_society", self.plan())
        self.source["town_society"] = dict(
            private_memory="secret",
            residents=[
                dict(id=a, cash=101, income=0, spent=11, arrears=7, trust="secret"),
                dict(id=b, visibility="private", cash=12),
                dict(id="outsider", cash=13),
            ],
            businesses=[dict(id="shop", name="咖啡馆", location_id=place, price=10,
                             stock=3, balance=-56, sales=101, costs=90, wages=67,
                             arrears=0, closing_hour=21, private_accounts="secret")],
            issues=[dict(id="i1", title="晚间营业", proposer_id=a, status="open", deadline=8,
                         support=1, oppose=0, abstain=1, result="",
                         positions=[dict(id=a, stance="support", reason="工作", notes="secret"),
                                    dict(id=b, visibility="private", reason="secret")])],
            contracts=[dict(id="c1", kind="loan", from_id=a, to_id=b, amount=123,
                            status="active", due=20, compensation=0, messages="secret")],
            organizations=[dict(id="o1", name="互助会", goal="合作", balance=92, members=[
                dict(id=b, role="会计", private_decision="secret"),
                dict(id=a, run_id="other", role="secret"),
            ])],
        )
        scene = self.plan()["town_society"]
        self.assertNotIn("secret", str(scene))
        self.assertEqual(scene["residents"], [dict(id=a, cash=101, income=0, spent=11, arrears=7)])
        self.assertEqual(scene["businesses"][0]["balance"], -56)
        self.assertEqual(scene["businesses"][0]["location_id"], place)
        self.assertEqual(scene["issues"][0]["positions"],
                         [dict(id=a, stance="support", reason="工作")])
        self.assertEqual(scene["contracts"][0]["amount"], 123)
        self.assertEqual(scene["organizations"][0]["members"], [dict(id=b, role="会计")])

    def test_malformed_society_does_not_coerce_values_or_expose_unknown_fields(self):
        self.source["town_society"] = dict(
            residents="invalid",
            businesses=[None, dict(id="k", sales=True, price=12.5, wages=2**53, closing_hour=95, stock=-1,
                                  location_id="other-run", costs=6), dict(id="k", costs=800)],
        )
        self.assertEqual(self.plan()["town_society"]["businesses"], [dict(id="k", costs=6)])
        self.source["town_society"] = dict(run_id="another", issues=[])
        self.assertNotIn("town_society", self.plan())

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
