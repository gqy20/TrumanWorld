import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from recording import (
    ArchivePlayback,
    capture_metrics,
    encode,
    encode_archive,
    engine_metrics,
    live_chapters,
    output_check,
)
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

    def test_archive_uses_output_frames_not_file_timestamps(self):
        run = str(uuid4())
        for tick in [18, 24]:
            (self.root / f"{tick:04}.json").write_text(
                json.dumps({"run": {"id": run}, "tick": tick})
            )
        with patch("recording.Live.project", side_effect=lambda data: data):
            movie = ArchivePlayback(self.root, self.root, [], lambda *a, **k: None)
        self.assertEqual(json.loads((self.root / "live.json").read_text())["tick"], 18)
        self.assertEqual(
            json.loads((self.root / "archive-48.json").read_text())["tick"], 24
        )
        self.assertEqual(movie.frame_count, 183)
        self.assertEqual([row["seconds"] for row in movie.chapters], [0, 1.6])
        with self.assertRaises(ValueError):
            encode_archive(self.root, self.root / "bad.mp4", movie)

    def test_frame_phases_include_repeated_purchase_attempts(self):
        (self.root / "live.log").write_text(
            "TW_TOUR_STEP stage=12 tick=7 input=95\nTW_FRAME_TIME ms=20.0\n"
            "TW_TOUR_STEP stage=23 tick=15 input=76\n"
            "TW_FRAME_TIME ms=60.0\nTW_TOUR_STEP stage=23 tick=16 input=76\n"
            "TW_FRAME_TIME ms=40.0\nTW_TOUR_STEP stage=27 tick=17 input=71\n"
            "TW_GC ms=15.0\nTW_FRAME_TIME ms=110.0\n"
        )
        result = engine_metrics(self.root, "live.log")
        self.assertEqual(result["intervals"], 4)
        self.assertEqual(result["phases"]["street"]["max_ms"], 20)
        self.assertEqual(result["phases"]["cafe"]["intervals"], 2)
        self.assertEqual(result["phases"]["cafe"]["over_50ms"], 1)
        self.assertEqual(result["phases"]["island"]["max_ms"], 110)
        self.assertEqual(result["gc"], {"count": 1, "max_ms": 15})

    def test_capture_rate_counts_intervals_not_encoded_frames(self):
        metrics = capture_metrics([0, 200_000_000, 500_000_000])
        self.assertEqual(metrics["fps"], 4)
        self.assertEqual(metrics["median_ms"], 250)
        self.assertEqual(metrics["p95_ms"], 300)

    def test_engine_rate_uses_real_frame_times(self):
        (self.root / "packaged.log").write_text(
            "TW_FRAME_TIME ms=30.555\nother\nTW_FRAME_TIME ms=49.445\n"
        )
        self.assertEqual(engine_metrics(self.root)["fps"], 25)

    def test_archive_rejects_mixed_runs(self):
        for tick in (1, 2):
            (self.root / f"{tick}.json").write_text(
                json.dumps({"tick": tick, "run": {"id": str(uuid4())}})
            )
        with patch("recording.Live.project", side_effect=lambda data: data):
            with self.assertRaisesRegex(ValueError, "Inconsistent"):
                ArchivePlayback(self.root, self.root, [], lambda *a, **k: None)
