import json
import unittest

from replay import ENCOUNTER, encounter, timeline
from snapshot import FIXTURE, MAP, VISUALS


class ReplayTest(unittest.TestCase):
    def setUp(self):
        self.base = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.world = json.loads(MAP.read_text(encoding="utf-8"))
        self.models = {visual: visual for visual in VISUALS.values()}
        self.characters = {
            agent["config_id"]: {"mesh": "mesh", "clips": {"idle": "i", "walk": "w", "talk": "t"}}
            for agent in self.base["agents"]
        }
        self.scene, self.warnings = self.build()

    def build(self, frames=None):
        return timeline(
            frames if frames is not None else encounter(self.base),
            self.world,
            self.models,
            self.characters,
        )

    def test_encounter_shape(self):
        frames = encounter(self.base)
        self.assertEqual([f["seconds"] for f in frames], [step[0] for step in ENCOUNTER])
        self.assertEqual(len(frames[0]["snapshot"]["agents"]), 6)

    def test_timeline_tracks(self):
        self.assertEqual(len(self.scene["frames"]), 5)
        self.assertEqual(len(self.scene["frames"][0]["agents"]), 6)
        self.assertFalse(self.warnings)

    def test_movement_derives_yaw(self):
        first = self.scene["frames"][0]["agents"]
        # UE 平面：向东位移 yaw=90，向西 yaw=-90。
        self.assertEqual(first["fixture-alice"]["yaw"], 90.0)
        self.assertEqual(first["fixture-bob"]["yaw"], -90.0)

    def test_pause_keeps_talk_clip(self):
        meeting = self.scene["frames"][1]["agents"]["fixture-alice"]
        self.assertEqual(meeting["action"], "talk")
        self.assertEqual(meeting["clip"], "t")
        self.assertTrue(meeting["paused"])

    def test_others_hold_position(self):
        for frame in self.scene["frames"]:
            self.assertEqual(frame["agents"]["fixture-friend"]["action"], "idle")

    def test_paused_agent_must_not_move(self):
        frames = encounter(self.base)
        frames[2]["snapshot"]["agents"][0]["position_meters"] = [0, 0, 5.5]
        with self.assertRaisesRegex(ValueError, "暂停期间"):
            self.build(frames)

    def test_tick_must_increase(self):
        frames = encounter(self.base)
        frames[1]["snapshot"]["tick"] = 0
        with self.assertRaisesRegex(ValueError, "tick 必须严格递增"):
            self.build(frames)

    def test_agent_set_change_rejected(self):
        frames = encounter(self.base)
        frames[2]["snapshot"]["agents"] = frames[2]["snapshot"]["agents"][:5]
        with self.assertRaisesRegex(ValueError, "集合"):
            self.build(frames)

    def test_seconds_must_increase(self):
        frames = encounter(self.base)
        frames[1]["seconds"] = 0
        with self.assertRaisesRegex(ValueError, "严格递增"):
            self.build(frames)

    def test_speed_warning(self):
        frames = encounter(self.base)
        for agent in frames[3]["snapshot"]["agents"]:
            if agent["config_id"] == "alice":
                agent["position_meters"] = [40, 0, 5.2]
        _, warnings = self.build(frames)
        self.assertTrue(any(w["id"] == "fixture-alice" for w in warnings))
