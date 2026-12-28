import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import playtest


class PlayerTests(unittest.TestCase):
    def test_input_bounds(self):
        row = dict(action="click", x=0, y=719, text="点一下", type="attempt")
        self.assertEqual(playtest.command(row), "click 0 719")
        self.assertEqual(
            playtest.command(row | dict(action="type", value="你好")), "type 5L2g5aW9"
        )
        for invalid in (
            dict(x=1280),
            dict(y=-1),
            dict(x=True),
            dict(action="run"),
            dict(type="answer"),
            dict(action="type", value="a\nb"),
            dict(action="scroll", delta=0),
        ):
            with self.subTest(case=invalid), self.assertRaises(ValueError):
                playtest.command(row | invalid)
        self.assertEqual(
            playtest.command(row | dict(action="key", key="enter")), "key 13"
        )

    def test_player_finishes_with_visible_evidence_only(self):
        with tempfile.TemporaryDirectory() as tmp, patch("playtest.time.sleep") as wait:
            folder = Path(tmp)
            (folder / "screenshots").mkdir()

            def capture(_):
                if (folder / "capture").exists():
                    (folder / "latest.jpg").write_bytes(b"frame")
                    (folder / "capture").unlink()

            wait.side_effect = capture
            playtest.dump(
                folder / "request.json",
                dict(
                    action="success", type="discovery", text="进入小镇", value="private"
                ),
            )
            result = playtest.interact(
                folder, Mock(poll=lambda: None), playtest.time.monotonic()
            )
            self.assertEqual(result, "success")
            action = json.loads((folder / "actions.jsonl").read_text())
            self.assertNotIn("value", action)
            self.assertEqual((folder / action["screenshot"]).read_bytes(), b"frame")
            self.assertEqual(
                json.loads((folder / "observations.jsonl").read_text(encoding="utf8"))[
                    "step"
                ],
                1,
            )

    def test_shutdown_hides_transient_input_after_recorder_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "evidence"

            def interrupted(output, proc, start):
                (output / "input").write_text("test")
                (output / "request.json").touch()
                raise RuntimeError("interrupted")

            with (
                patch("playtest.hud_video.encoder", return_value="ffmpeg"),
                patch("playtest.subprocess.Popen") as launch,
                patch("playtest.interact", side_effect=interrupted),
            ):
                launch.return_value.__enter__.return_value.wait.return_value = 0
                with self.assertRaisesRegex(RuntimeError, "interrupted"):
                    playtest.record(
                        "recorder", "game", root / "user", folder, "social", "goal"
                    )
            self.assertFalse((folder / "input").exists())
            self.assertFalse((folder / "request.json").exists())
            self.assertTrue((folder / "stop").exists())
            self.assertEqual(
                json.loads((folder / "manifest.json").read_text())["status"],
                "interrupted",
            )
