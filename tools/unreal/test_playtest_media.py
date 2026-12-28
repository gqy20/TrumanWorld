import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import playtest_media as media


class PlaytestMediaTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.notes = self.folder / "observations.jsonl"

    def write_notes(self, *entries):
        self.notes.write_text(
            "\n".join(
                json.dumps(dict(step=i, time=t, type=k, text=note, input="private"))
                for i, (t, k, note) in enumerate(entries, 1)
            ),
            encoding="utf-8",
        )

    def test_sort_clamp_and_prioritize_blockers_without_exposing_input(self):
        self.write_notes(
            (4, "explore", "打开菜单"),
            (2.125, "attempt", "尝试\n点击"),
            (4, "blocked", "未响应"),
            (59, "discovery", "找到按钮"),
            (62, "confusion", "录像已停止"),
        )
        srt, timeline = media._timeline(self.folder, 60)
        self.assertIn("00:00:02,125 --> 00:00:04,000\n【尝试】尝试 点击", srt)
        self.assertIn("【探索】打开菜单  【受阻】未响应", srt)
        self.assertIn("00:00:59,000 --> 00:01:00,000", srt)
        self.assertNotIn("录像已停止", srt)
        self.assertNotIn("private", json.dumps(timeline))
        self.assertEqual([c["step"] for c in timeline["clips"]], [3, 4])
        self.assertEqual(timeline["clips"][1]["end"], 60)

    def test_interrupted_session_and_invalid_observations(self):
        self.write_notes()
        srt, timeline = media._timeline(self.folder, 1.5)
        self.assertIn("00:00:01,500", srt)
        self.assertEqual(timeline["clips"][0]["type"], "overview")
        for value in (-1, float("nan"), float("inf")):
            self.write_notes((value, "attempt", "点击"))
            with self.assertRaises(ValueError):
                media._timeline(self.folder, 10)

    def test_decode_failure_keeps_previous_output_and_original(self):
        self.write_notes((0, "discovery", "界面"))
        movie = self.folder / "commentary.mp4"
        source = self.folder / "gameplay.mp4"
        movie.write_bytes(b"old")
        source.write_bytes(b"original")
        (self.folder / "ffprobe").touch()
        with (
            patch.object(media, "encoder", return_value=self.folder / "ffmpeg"),
            patch.object(media, "_inspect", return_value=({}, 2)),
            patch.object(
                subprocess,
                "run",
                side_effect=[None, None, subprocess.CalledProcessError(1, "decode")],
            ),
            self.assertRaises(subprocess.CalledProcessError),
        ):
            media.render(self.folder)
        self.assertEqual(movie.read_bytes(), b"old")
        self.assertEqual(source.read_bytes(), b"original")
        self.assertFalse((self.folder / "timeline.json").exists())
