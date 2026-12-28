import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import packaged_play as game


class PackagedPlayTests(unittest.TestCase):
    def test_preloaded_menu_uses_visible_world_id_before_process_teardown(self):
        import play
        import preview

        folder = game.ue.RUN = self.root
        (folder / "slots.txt").touch()
        self.assertIn("主菜单", preview.loading_title(folder))
        (folder / "ready.txt").write_text("snapshot 2 2 30")
        self.assertIsNone(preview.loading_title(folder))
        (folder / "choice.txt").write_text("0 12 1")
        self.assertTrue(preview.loading_title(folder))
        process = Mock(returncode=None)
        with patch.object(play, "game") as enter:
            game.wait_menu(folder, process, [{"id": "bay"}], "api", "password")
            enter.assert_called_once_with("api", "password", initial=("bay", 12, 1))
            process.wait.assert_not_called()

    def test_menu_closed_without_selection_does_not_start_game(self):
        import play

        folder = game.ue.RUN = self.root
        (folder / "ready.txt").write_text("snapshot 2 2 30")
        with patch.object(play, "game") as enter:
            game.wait_menu(folder, Mock(returncode=0, poll=lambda: 0), [], "", "")
            enter.assert_not_called()

    def test_graphics_are_bounded(self):
        args = game.graphics("1600x900", "high", 60)
        self.assertIn("-ResX=1600", args)
        self.assertIn("-ResY=900", args)
        self.assertIn("sg.ShadowQuality 2", args[-1])
        self.assertIn("t.MaxFPS 60", args[-1])
        for value in [
            ("4x3", "low", 30),
            ("1280x720", "high,quit", 30),
            ("1920x1080", "epic", 0),
        ]:
            with self.assertRaises(ValueError):
                game.graphics(*value)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.display = game.graphics("1280x720", "medium", 30)
        for obj, key, value in [
            (game, "ROOT", self.root),
            (game.ue, "OUT", self.root / "Saved/Automation"),
            (game.ue, "CURRENT", ""),
            (game.ue, "RUN", None),
            (game.ue, "engine_root", Mock(side_effect=AssertionError("Editor lookup"))),
        ]:
            self.enterContext(patch.object(obj, key, value))
        self.execute = self.enterContext(patch.object(game.ue, "execute"))

    def test_shipping_menu_requires_receipt_without_stdout(self):
        exe = (
            self.root / "TrumanWorldUE/Binaries/Win64/TrumanWorldUE-Win64-Shipping.exe"
        )
        exe.parent.mkdir(parents=True)
        exe.touch()
        (self.root / "scene.json").write_text("{}")
        display = game.graphics("1600x900", "high", 30, shipping=True)
        self.assertIn("-TWQuality=2", display)
        self.assertIn("-TWMaxFPS=30", display)
        self.assertFalse(any(a.startswith("-ExecCmds") for a in display))
        for receipt in ("", "live 2 2 30", "snapshot 2 2 30"):

            def finish(*args, **kwargs):
                if receipt:
                    (game.ue.RUN / "ready.txt").write_text(receipt)

            self.execute.side_effect = finish
            if receipt.startswith("snapshot"):
                game.stage("snapshot", user=self.root, display=display, slots=[])
            else:
                with self.assertRaises(RuntimeError):
                    game.stage("snapshot", user=self.root, display=display, slots=[])
            self.assertEqual(self.execute.call_args.args[2], [])

    def test_packaged_menu_preserves_save_labels(self):
        (self.root / "scene.json").write_text("{}")
        path = game.stage(
            "snapshot", user=self.root, display=self.display, slots=["海湾 1"]
        )
        self.assertEqual((path / "slots.txt").read_text(encoding="utf8"), "海湾 1")
        _, cmd, markers = self.execute.call_args.args
        self.assertEqual(cmd[0].name, "TrumanWorldUE.exe")
        self.assertIn("-TWMenu", cmd)
        self.assertIn("TW_DESK_READY", markers)
        self.assertNotIn("-TWFrameTimes", cmd)
        self.assertIsNone(self.execute.call_args.kwargs["timeout"])

    def test_resident_selection_uses_private_bridge(self):
        factory = Mock()
        with patch.object(game.demo, "read", side_effect=[({}, {}), {}]):
            game.stage(
                "live",
                user=self.root,
                display=self.display,
                role=4,
                duration=0,
                run_id="id",
                api="local-api",
                bridge=factory,
            )
        factory.return_value.connect.assert_called_once()
        _, cmd, _ = self.execute.call_args.args
        self.assertIn("-TWPlayRole=4", cmd)
        self.assertNotIn("local-api", cmd)
        self.assertIs(self.execute.call_args.kwargs["live"], factory.return_value)

    def test_only_showcase_gets_extended_deadline(self):
        (self.root / "scene.json").write_text("{}")
        for showcase, deadline in [(False, 300), (True, 420)]:
            game.stage(
                "snapshot",
                user=self.root,
                display=self.display,
                slots=[],
                check=True,
                showcase=showcase,
            )
            self.assertEqual(self.execute.call_args.kwargs["timeout"], deadline)

    def test_long_sample_preserves_tail_and_health(self):
        log = self.root / "packaged.log"
        log.write_text("TW_FRAME_TIME ms=50.000\n" * 1200 + "TW_FRAME_TIME ms=125.0\n")
        (self.root / "events.jsonl").write_text(
            '{"event":"process.health","working_mb":410}\n'
            '{"event":"process.health","working_mb":390}\n'
        )
        stats = game.performance(self.root)
        self.assertEqual([m["intervals"] for m in stats["minutes"]], [1200, 1])
        self.assertEqual(stats["working_mb_peak_sample"], 410)
        self.assertEqual(stats["working_mb_last"], 390)
        self.assertEqual(stats["frames_over_100ms"], 1)
        log.write_text("")
        with self.assertRaises(RuntimeError):
            game.performance(self.root)

    def test_soak_extends_only_live_and_never_records(self):
        for seconds in (38, 1800):
            with (
                patch.object(game.demo, "read", side_effect=[({}, {}), {}]),
                patch.object(game, "performance", return_value={"fps": 57}),
                patch.object(game.ue, "check_png"),
            ):
                folder = game.stage(
                    "live",
                    user=self.root,
                    display=self.display,
                    role=2,
                    duration=seconds,
                    run_id="id",
                    api="local",
                    bridge=Mock(),
                )
            _, cmd, markers = self.execute.call_args.args
            self.assertEqual(
                self.execute.call_args.kwargs["timeout"], max(300, seconds + 180)
            )
            self.assertIn("-TWFrameTimes", cmd)
            self.assertIn("-RenderOffscreen", cmd)
            self.assertIn("TW_LIVE_DONE", markers)
            self.assertNotIn("-TWRecordHUD", cmd)
            self.assertNotIn("-TWFilm", cmd)
            self.assertEqual(
                game.demo.read(folder / "performance.json")["requested_seconds"],
                seconds,
            )


class SilentGameTest(unittest.TestCase):
    def test_no_stdout_still_polls_and_acknowledges_live(self):
        import sys
        import time
        import uuid

        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(game.ue, "RUN", Path(folder)),
        ):
            root = Path(folder)
            (root / "live.json").touch()
            bridge = game.demo.Live(
                "http://127.0.0.1:1/api", uuid.uuid4().hex, root, [], game.ue.event, 0
            )
            bridge.sent = time.monotonic()
            bridge.last = {"tick": 1}
            bridge.pending_request_id = "first"
            bridge.next_poll = float("inf")
            child = """from pathlib import Path
from threading import Event
Path("live.json").unlink()
while "live.acknowledged" not in Path("events.jsonl").read_text(encoding="utf8"):
    Event().wait(.05)
"""
            result = game.ue.execute(
                "packaged",
                [sys.executable, "-c", child],
                [],
                timeout=10,
                cwd=root,
                live=bridge,
            )
            self.assertTrue(result["routes_ok"])
            self.assertIsNotNone(bridge.ready)
            self.assertEqual((root / "packaged.log").stat().st_size, 0)
