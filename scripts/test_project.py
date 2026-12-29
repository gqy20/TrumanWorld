"""Make surface regressions, independent of UE, Docker and a configured database."""

import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

import test_cluster


class MakeTests(unittest.TestCase):
    def run_make(self, *args):
        return subprocess.run(
            ["make", "--no-print-directory", *args],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            encoding="utf8",
            errors="replace",
        )

    def test_default_and_documented_workflows(self):
        menu = self.run_make()
        self.assertEqual(menu.returncode, 0, menu.stderr)
        commands = [line.split()[0] for line in menu.stdout.splitlines() if line.startswith("  ")]
        self.assertEqual(len(commands), len(set(commands)))
        for target in [
            "doctor",
            "docs-check",
            "backend-test",
            "ue-build",
            "ue-showcase",
            "ue-benchmark",
            "ue-test-retry",
            "ue-test-guide",
            "town-trial",
            "town-report",
            "ue-ai-play",
            "ue-ai-check",
            "ue-device-check",
            "release-device",
            "ue-playtest",
            "ue-playtest-suite",
            "ue-playtest-step",
            "ue-playtest-report",
            "ue-playtest-summary",
            "acceptance-local",
        ]:
            self.assertIn(target, menu.stdout)
        plan = self.run_make("-n", "acceptance")
        self.assertEqual(plan.returncode, 0, plan.stderr)
        self.assertEqual(plan.stdout.count("ue.py build"), 1)
        self.assertEqual(plan.stdout.count("scripts/check_docs.py\n"), 1)
        for cmd in (
            "ue.py test",
            "play.py --check showcase",
            "database_tasks.py check",
            "frontend build",
        ):
            self.assertIn(cmd, plan.stdout)

    def test_town_trials_default_to_offline(self):
        plan = self.run_make("-n", "town-trial", "ue-ai-play", "ue-ai-check")
        self.assertEqual(plan.returncode, 0, plan.stderr)
        self.assertIn('--mode "offline"', plan.stdout)
        self.assertIn('--steps "24" --seed "42" --budget-usd "5"', plan.stdout)
        next_day = self.run_make("-n", "town-trial", "AI_STEPS=312", "AI_SEED=73", "AI_BUDGET_USD=3")
        self.assertEqual(next_day.returncode, 0, next_day.stderr)
        self.assertIn('--steps "312" --seed "73" --budget-usd "3"', next_day.stdout)
        self.assertEqual(plan.stdout.count('--ai-mode "offline"'), 2)
        self.assertIn('--study "" --focus "on"', plan.stdout)
        pooled = self.run_make(
            "-n", "town-trial", "AI_STUDY=paired", "AI_BUDGET_USD=10", "AI_FOCUS=blind"
        )
        self.assertEqual(pooled.returncode, 0, pooled.stderr)
        self.assertIn('--budget-usd "10" --study "paired" --focus "blind"', pooled.stdout)
        report = self.run_make("-n", "town-report", "AI_STUDY=paired")
        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertIn('scripts.town_study --study "paired"', report.stdout)
        self.assertNotIn("town_trial", report.stdout)

    def test_guarded_clean(self):
        # Dry runs still expand Make's required argument checks.
        self.assertNotEqual(
            self.run_make("-n", "db-clean", "APPLY=").returncode, 0
        )
        self.assertNotIn("--apply", self.run_make("-n", "logs-prune", "APPLY=").stdout)

    @patch("test_cluster.shutil.which", side_effect=lambda cmd, **kw: cmd)
    @patch("test_cluster.subprocess.run")
    def test_temporary_cluster_stops_after_failure(self, run, which):
        run.side_effect = [
            None,
            None,
            None,
            subprocess.CalledProcessError(1, "make"),
            None,
        ]
        with self.assertRaises(subprocess.CalledProcessError):
            test_cluster.main()
        acceptance = run.call_args_list[3]
        self.assertTrue(
            acceptance.kwargs["env"]["TRUMANWORLD_TEST_DATABASE_URL"].endswith("_test")
        )
        self.assertEqual(run.call_args.args[0][-1], "stop")
