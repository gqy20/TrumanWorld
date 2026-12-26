import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import director_benchmark as bench


class BenchmarkTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_explicit_zero_adapter_is_forwarded(self):
        (self.folder / "scene.json").write_text("{}")
        with (
            patch.object(bench.ue, "RUN", None),
            patch.object(bench.ue, "CURRENT", ""),
            patch.object(bench.ue, "execute", side_effect=RuntimeError) as execute,
            self.assertRaises(RuntimeError),
        ):
            bench.measure(
                self.folder, self.folder, self.folder / "test", "Island", adapter=0
            )
        self.assertIn("-graphicsadapter=0", execute.call_args.args[1])

    def test_failed_boot_does_not_hide_later_evidence_or_pass_the_batch(self):
        (self.folder / "scene.json").write_text("{}")
        failures = [subprocess.TimeoutExpired("test", 180), RuntimeError("crash")]
        with (
            patch.object(bench.package_demo, "user_dir", return_value=self.folder),
            patch.object(bench.ue, "RUN", None),
            patch.object(bench.ue, "CURRENT", ""),
            patch.object(bench.ue, "execute", side_effect=failures) as execute,
            patch.object(
                sys, "argv", ["bench", "--package", str(self.folder), "--runs", "2"]
            ),
            patch.dict(bench.os.environ, {}),
            patch("builtins.print"),
            self.assertRaises(SystemExit) as error,
        ):
            bench.main()
        self.assertEqual(error.exception.code, 1)
        self.assertEqual(execute.call_count, 2)
        runs = self.folder / "Saved/Automation/runs"
        report = json.loads(next(runs.glob("*-director.json")).read_text())
        self.assertEqual(len({row["run"] for row in report["runs"]}), 2)
        self.assertFalse(any(row["ok"] for row in report["runs"]))

    def trace(self, *rows):
        (self.folder / "events.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8"
        )

    def test_every_resident_requires_complete_cached_skinning(self):
        valid = "TW_SKIN_PATH mesh=Alice lods=3 cached=3 inline=0 morphs=6"
        plain = "TW_SKIN_PATH mesh=Bob lods=3 cached=3 inline=0 morphs=0"

        def boot(*paths):
            self.trace(
                dict(event="process.start", time="2026-01-01T00:00:00+00:00"),
                *(dict(event="detail", code="TW_SKIN_PATH", message=p) for p in paths),
                dict(
                    event="detail",
                    code="TW_DESK_READY",
                    residents=2,
                    engine_time="2026.01.01-00.00.07:123",
                ),
            )
            return bench.startup(self.folder)

        report = boot(valid, plain)
        self.assertEqual(report["desk_ready_ms"], 7123)
        self.assertEqual(len(report["skins"]), 2)
        for invalid in (
            (valid,),
            (valid, valid, plain),
            (plain, plain),
            (valid, "malformed"),
            (valid, plain.replace("=3", "=0")),
            (valid, plain.replace("cached=3", "cached=2")),
            (valid, plain.replace("inline=0", "inline=1")),
        ):
            with self.subTest(paths=invalid), self.assertRaises(ValueError):
                boot(*invalid)

    def test_http_latency_uses_only_successful_live_evidence(self):
        rows = [dict(event="live.received", http_latency_ms=i) for i in range(1, 21)]
        self.trace(*rows, dict(event="run.end", ok=False))
        with self.assertRaises(ValueError):
            bench.live_metrics(self.folder)
        self.trace(
            *rows,
            dict(event="live.acknowledged", elapsed_ms=9999),
            dict(event="run.end", ok=True),
        )
        self.assertEqual(
            bench.live_metrics(self.folder)["http_ms"],
            dict(count=20, median=10.5, p95=19),
        )
