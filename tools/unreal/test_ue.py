import json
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

    def test_error_without_failure_code_records_source_line(self):
        self.enterContext(patch.object(ue, "RUN", ue.OUT))
        script = "print('TW_START'); print('LogPython: Error: bad mesh')"
        with self.assertRaisesRegex(RuntimeError, "bad mesh"):
            ue.execute("import", [sys.executable, "-c", script])
        events = [json.loads(line) for line in (ue.OUT / "events.jsonl").read_text().splitlines()]
        self.assertEqual([e["event"] for e in events], ["process.start", "detail", "process.end"])
        self.assertEqual(events[-1]["first_errors"], ["2: LogPython: Error: bad mesh"])
        self.assertEqual(events[-1]["exit_code"], 0)

    def test_distinct_failed_runs_are_diagnosable(self):
        self.enterContext(patch.object(ue, "RUN", None))
        self.enterContext(patch.object(ue, "CURRENT", ""))
        self.enterContext(patch.object(sys, "argv", ["ue.py", "doctor"]))
        with patch.dict("os.environ", UE_ROOT=str(ue.OUT)):
            for _ in range(2):
                with self.assertRaises(FileNotFoundError):
                    ue.main()
        traces = list(ue.OUT.glob("runs/*/events.jsonl"))
        self.assertEqual(len(traces), 2)
        events = [json.loads(line) for line in traces[0].read_text(encoding="utf-8").splitlines()]
        self.assertEqual(events[-2]["error_type"], "FileNotFoundError")
        self.assertFalse(events[-1]["ok"])
