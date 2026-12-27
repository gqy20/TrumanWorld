import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import packaged_play as game


class PackagedPlayTests(unittest.TestCase):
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
