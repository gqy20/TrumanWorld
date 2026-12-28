import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import playtest


class PlayerTests(unittest.TestCase):
    @patch.dict("os.environ", clear=True)
    def test_render_profiles(self):
        video = playtest.hud_video
        self.assertEqual(video.settings(), (1920, 1080, "high", 30))
        self.assertEqual(video.settings(True), (2560, 1440, "epic", 30))
        for showcase in (True, False):
            args = video.render_args(showcase)
            self.assertIn("-RenderOffscreen", args)
            self.assertIn("-TWShowcase" if showcase else "-TWPlaytest", args)
            self.assertIn("r.ScreenPercentage 100", " ".join(args))
        with patch.dict("os.environ", RESOLUTION="3840x2160", FPS="60"):
            self.assertIn("-TWRecord60", video.render_args(True))
            args = video.render_args(True, benchmark=True)
            self.assertIn("-TWFrameTimes", args)
            self.assertIn("-TWShowcase", args)
            self.assertIn("-RenderOffscreen", args)
            self.assertNotIn("-TWRecordHUD", args)
            self.assertNotIn("-TWRecord60", args)
        for key in ("QUALITY", "FPS", "RESOLUTION"):
            with (
                patch.dict("os.environ", {key: "30,quit"}),
                self.assertRaises(ValueError),
            ):
                video.render_args(False)

    def test_captions_skip_loading_between_processes(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for key in ("menu", "town"):
                path = folder / "runs" / key
                path.mkdir(parents=True)
                (path / "events.jsonl").touch()
                playtest.append(folder / "segments.jsonl", dict(run=key))
            for name in ("actions", "observations"):
                playtest.append(
                    folder / f"{name}.jsonl", dict(segment="town", time=60, elapsed=2)
                )
            with (
                patch("ue.OUT", folder),
                patch("hud_video.combine", return_value={"menu": 0, "town": 7.5}),
            ):
                playtest.finalize(folder)
            for name in ("actions", "observations"):
                row = json.loads((folder / f"{name}.jsonl").read_text())
                self.assertEqual((row["time"], row["wall_time"]), (9.5, 60))

    def test_input_bounds(self):
        row = dict(action="click", x=0, y=719, text="点一下", type="attempt")
        self.assertEqual(playtest.command(row), "click 0 719")
        self.assertEqual(
            playtest.command(row | dict(action="type", value="你好")), "type 5L2g5aW9"
        )
        self.assertEqual(
            playtest.command(row | dict(x=1919, y=1079), (1920, 1080)),
            "click 1919 1079",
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
                    (folder / "latest.png").write_bytes(b"frame")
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

            def interrupted(output, proc, start, *args):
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
