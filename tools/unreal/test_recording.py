import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from recording import ArchivePlayback, encode, live_chapters, output_check
from package_demo import parse_args


class RecordingTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_read_only_and_output_is_new(self):
        with self.assertRaises(SystemExit):
            parse_args(
                [
                    "launch",
                    "--archive-frames",
                    "test",
                    "--record",
                    "new.mp4",
                    "--allow-control",
                    "--director",
                ]
            )
        with self.assertRaises(SystemExit):
            parse_args(["launch", "--record", "new.mp4"])
        path = self.root / "new.mp4"
        path.touch()
        with self.assertRaises(ValueError):
            output_check(path)
        with self.assertRaises(ValueError):
            encode(self.root, path)

    def test_live_markers_use_ue_application_time(self):
        (self.root / "packaged.log").write_text(
            "unrelated\n[1970.01.01-00.00.02:500][  4]Log: TW_LIVE_APPLIED tick=12 request_id=abc\n"
        )
        self.assertEqual(
            list(live_chapters(self.root)),
            [dict(tick=12, wall_ns=2500000000, changes=[])],
        )

    def test_waits_for_consumption_and_replays_skipped_night(self):
        run = str(uuid4())
        for tick in [18, 24]:
            (self.root / f"{tick:04}.json").write_text(
                json.dumps({"run": {"id": run}, "tick": tick})
            )
        movie = ArchivePlayback(self.root, self.root, [], lambda *a, **k: None)
        movie.bridge.project = lambda data: data
        target = self.root / "live.json"
        with patch("recording.time.monotonic", side_effect=[1, 2, 3, 5, 6, 12]):
            movie.poll()
            movie.poll()
            self.assertEqual(json.loads(target.read_text())["tick"], 18)
            target.unlink()
            movie.poll()
            movie.poll()
            self.assertFalse(target.exists())
            movie.poll()
            self.assertEqual(json.loads(target.read_text())["tick"], 24)
            target.unlink()
            movie.poll()
            movie.poll()
        self.assertTrue((self.root / "stop").exists())
        self.assertEqual([row["tick"] for row in movie.chapters], [18, 24])
