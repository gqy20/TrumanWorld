import json
import tempfile
import unittest
from pathlib import Path

from verify_rooms import RoomRun, STATIONS


class RoomChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        clips = {key: key for key in ("walk", "queue", "use_object", "drink", "sit")}
        self.scene = {
            "items": [
                *[
                    dict(id=name, asset=name, position=[0, 0, 0], kind="place")
                    for name, _, _ in STATIONS
                ],
                *[dict(id=str(i), kind="agent", clips=clips) for i in range(6)],
            ]
        }

    def test_default_still_uses_all_rooms(self):
        run = RoomRun(self.scene, self.folder)
        self.assertEqual(len({a["location_id"] for a in run.actors}), 6)
        self.assertEqual(run.actors[0]["action"], "drink")

    def test_handoff_interruption_and_replay_detection(self):
        run = RoomRun(self.scene, self.folder, handoff=True)
        log = "".join(
            f"TW_OCCUPIED slot={slot} agent={i} view=Cafe\n"
            for i, slot in enumerate(("service", "queue", "queue2"))
        )
        reset = "TW_RETURN slot=service agent=0 view=Cafe reason=interrupted\n"
        for tick, order, phases in (
            (1, "cancelled", ()),
            (2, "cancelled", ("reach", "slide")),
            (3, "replacement", ("reach", "slide", "receive", "placed")),
            (4, "replacement", ()),
        ):
            target = self.folder / "live.json"
            frame = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(frame["tick"], tick)
            self.assertEqual(frame["status"], "paused" if tick == 1 else "running")
            self.assertEqual(run.actors[1]["interaction_id"], order)
            target.unlink()
            if tick == 3:
                log += reset
            log += f"TW_LIVE_APPLIED tick={tick} status=ok\n"
            for phase in phases:
                log += f"TW_HANDOFF view=Cafe order={order} from=0 to=1 phase={phase}\n"
            (self.folder / "rooms.log").write_text(log, encoding="utf-8")
            run.poll()
        self.assertTrue((self.folder / "stop").exists())
        run.verify_handoff(log)
        for bad in (
            log + log,
            log.replace(reset, ""),
            log.replace("queue2", "standby1"),
            log + "TW_HANDOFF view=Cafe order=replacement from=0 to=1 phase=reach\n",
        ):
            with self.assertRaises(RuntimeError):
                run.verify_handoff(bad)
