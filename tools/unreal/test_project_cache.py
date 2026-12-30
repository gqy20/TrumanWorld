import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import project_cache as cache


class CacheTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(cache, "ROOT", self.root))
        self.now = 1_750_000_000
        clock = self.enterContext(patch.object(cache, "time"))
        clock.time.return_value = self.now
        self.run_dir = self.root / cache.RUNS["packaged"] / "run-1"
        self.run_dir.mkdir(parents=True)

    def old(self, name):
        file = self.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"cache")
        then = self.now - 30 * 86400
        os.utime(file, (then, then))
        return file

    def test_preview_retention_and_protected_assets(self):
        log = self.old("logs/dev_backend.log")
        temp = self.old("build/temp/test.tmp")
        pycache = self.old("backend/.pytest_cache/v/cache/nodeids")
        keep = [
            self.old(name)
            for name in (
                "build/downloads/model.glb",
                "build/zen/cache/data",
                "build/temp/acceptance/scene.json",
                "logs/audit.log",
                self.run_dir / "Frame0000.png",
                self.run_dir / "events.jsonl",
                "dist/demo.mp4",
                "build/temp/demo.sqlite",
            )
        ]
        recent = self.root / "build/temp/recent.log"
        recent.touch()
        with patch("builtins.print"):
            self.assertEqual(
                {p for p, _ in cache.inspect_cache(14)}, {log, temp, pycache}
            )
            self.assertTrue(log.exists() and temp.exists() and pycache.exists())
            cache.inspect_cache(7, apply=True, logs_only=True)
            self.assertFalse(log.exists())
            self.assertTrue(temp.exists())
            cache.inspect_cache(14, apply=True)
        self.assertFalse(temp.exists() or pycache.exists())
        self.assertTrue(all(path.exists() for path in [*keep, recent]))
        with self.assertRaises(ValueError):
            cache.inspect_cache(0, apply=True)

    def test_changed_file_stops_before_first_removal(self):
        first = self.old("logs/dev_old.log")
        second = self.old("logs/dev_active.log")
        plan = [(p, p.stat()) for p in (first, second)]
        second.write_bytes(b"new log data")
        with self.assertRaises(ValueError):
            cache.remove_unchanged(plan)
        self.assertTrue(first.exists() and second.exists())

    def test_rejects_linked_cache(self):
        target = self.old("other/dev_private.log")
        try:
            (self.root / "logs").symlink_to(target.parent, target_is_directory=True)
        except OSError as exc:
            self.skipTest(str(exc))
        with self.assertRaises(ValueError), patch("builtins.print"):
            cache.inspect_cache(14, apply=True)
        self.assertTrue(target.exists())

    def test_traversal_gaps_and_existing_video(self):
        with self.assertRaises(ValueError):
            cache.encode("packaged", "../run-1", "Frame", 30, True)
        frame = self.old(self.run_dir / "Frame0001.png")
        with self.assertRaises(ValueError):
            cache.encode("packaged", "run-1", "Frame", 30, True)
        self.old(self.run_dir / "Frame0000.png")
        self.old("dist/recordings/packaged-run-1-Frame.mp4")
        with self.assertRaises(FileExistsError):
            cache.encode("packaged", "run-1", "Frame", 30, True)
        self.assertTrue(frame.exists())

    def test_failed_verification_keeps_source(self):
        frame = self.old(self.run_dir / "Frame0000.png")
        result = subprocess.CompletedProcess(
            [], 0, '{"streams":[{"nb_read_frames":0}]}', ""
        )
        with (
            patch.object(subprocess, "run", return_value=result),
            self.assertRaises(ValueError),
        ):
            cache.encode("packaged", "run-1", "Frame", 30, True)
        self.assertTrue(frame.exists())
        self.assertFalse(list((self.root / "dist/recordings").iterdir()))

    @unittest.skipUnless(
        shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required"
    )
    def test_real_encode_only_reclaims_selected_series(self):
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc=size=64x64:rate=3",
                "-frames:v",
                "3",
                "-start_number",
                "0",
                "Frame%04d.png",
            ],
            cwd=self.run_dir,
            check=True,
        )
        motion = self.old(self.run_dir / "Motion0000.png")
        editor = self.root / cache.RUNS["editor"] / "run-1"
        shutil.copytree(self.run_dir, editor)
        with patch("builtins.print"):
            kept = cache.encode("editor", "run-1", "Frame", 3, False)
            video = cache.encode("packaged", "run-1", "Frame", 3, True)
        self.assertTrue(kept.is_file() and video.is_file() and motion.exists())
        self.assertEqual(len(list(editor.glob("Frame*.png"))), 3)
        self.assertFalse(list(self.run_dir.glob("Frame*.png")))
