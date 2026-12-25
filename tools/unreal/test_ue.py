import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ue


class AutomationTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.enterContext(patch.object(ue, "OUT", Path(folder.name)))

    def test_exit_zero_without_marker_is_not_success(self):
        with self.assertRaisesRegex(RuntimeError, "TW_SANDBOX_READY"):
            ue.execute("test", [sys.executable, "-c", "pass"], ["TW_SANDBOX_READY"])

    def test_nonzero_exit_despite_marker_reports_error(self):
        script = "print('ready'); print('Error: failed'); raise SystemExit(3)"
        with self.assertRaisesRegex(RuntimeError, "Error: failed"):
            ue.execute("test", [sys.executable, "-c", script], ["ready"])

    def test_bad_engine_override_never_falls_back(self):
        with patch.dict("os.environ", UE_ROOT=str(ue.OUT)):
            with self.assertRaises(FileNotFoundError):
                ue.step("doctor", ue.engine_root() / "Engine")
