"""Make surface regressions, independent of UE, Docker and a configured database."""

import json
import os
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
            "backend-live-sdk-test",
            "ue-build",
            "ue-showcase",
            "ue-benchmark",
            "ue-test-retry",
            "ue-test-guide",
            "town-trial",
            "town-benchmark",
            "town-benchmark-view",
            "town-report",
            "town-plan",
            "town-batch",
            "town-status",
            "town-budget",
            "town-stop",
            "town-resume",
            "town-audit",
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

    def test_offline_benchmark_checks_actual_recall_and_paired_outcomes(self):
        view = self.run_make("-n", "town-benchmark-view")
        self.assertEqual(view.returncode, 0, view.stderr)
        self.assertIn("scripts.town_benchmark --view", view.stdout)
        result = self.run_make("town-benchmark", "AI_MODE=full")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["mode"], "offline")
        self.assertEqual(report["invitation"], "autonomous")
        self.assertEqual(report["fork_tick"], 144)
        self.assertEqual(report["staffing"], dict(working=1, paid=1, observed=1))
        reunion = report["reunion"]
        for key, count, revisited, completed in (
            ("blind", 3, False, False),
            ("no_follow_up", 2, True, False),
            ("recall", 3, True, True),
        ):
            row = reunion[key]
            self.assertTrue(row["alternating"])
            self.assertEqual(
                (row["turns"], row["revisited"], row["completed"]),
                (count, revisited, completed),
            )
        self.assertGreater(reunion["recall"]["trust_delta"], reunion["no_follow_up"]["trust_delta"])
        self.assertEqual(reunion["recall"]["trust_delta"], reunion["blind"]["trust_delta"])
        for key, votes, status, closing, served in (
            ("quiet", (17, 0, 13), "passed", 21, 0),
            ("late_customer", (3, 14, 13), "rejected", 22, 1),
        ):
            row = report["late_hours"][key]
            self.assertEqual((row["support"], row["oppose"], row["abstain"]), votes)
            self.assertEqual(
                (row["status"], row["closing_hour"], row["served_at_21"]),
                (status, closing, served),
            )
        self.assertEqual(
            report["knowledge"],
            dict(
                firsthand=True,
                relay=True,
                no_echo=True,
                same_source_not_amplified=True,
                revocation_propagates=True,
            ),
        )
        memory = report["morning"]
        self.assertLess(memory["invitation_tick"], memory["confirmation_tick"])
        self.assertLess(memory["confirmation_tick"], report["fork_tick"])
        for key in ("heard_recalled", "plans", "shared_topics"):
            self.assertEqual(memory[key], 2)
        for arm, site, delay in (
            ("control", "plaza", 0),
            ("outage", "cafe", 10),
            ("recovery", "plaza", 5),
        ):
            row = report["branches"][arm]
            self.assertEqual((row["site"], row["delay_minutes"]), (site, delay))
            self.assertEqual(row["fulfilled_recalled"], 2)
            self.assertLessEqual(row["departure_tick"], row["arrival_tick"])
            self.assertLess(row["arrival_tick"], row["meeting_tick"])
            self.assertTrue(
                row["contacts"] >= row["opened"] >= row["answered"] >= row["third_turn"]
            )
            self.assertGreater(row["answered"], 0)
        for field in ("payload", "message", "agent_id", "source_event_id", "memory_id"):
            self.assertNotIn(field, result.stdout)

    def test_real_sdk_is_not_part_of_ci_or_ordinary_integration(self):
        checks = self.run_make("-n", "ci")
        self.assertEqual(checks.returncode, 0, checks.stderr)
        self.assertIn("--ignore=tests/integration/test_sdk_stability.py", checks.stdout)
        self.assertIn("--ignore=tests/integration/test_sdk_initialize.py", checks.stdout)
        self.assertNotIn("scripts.town_trial", checks.stdout)
        for flags in (("AI_PAID=0",), ("AI_PAID=1", "CI=true")):
            blocked = self.run_make("-n", "backend-live-sdk-test", *flags)
            self.assertNotEqual(blocked.returncode, 0)
            self.assertIn("Live SDK tests", blocked.stderr)

    def test_study_commands_require_explicit_paid_switch(self):
        actions = ("plan", "batch", "status", "budget", "stop", "resume")
        plan = self.run_make("-n", *("town-" + a for a in actions), "AI_STUDY=demo")
        self.assertEqual(plan.returncode, 0, plan.stderr)
        for action in actions:
            self.assertIn(f'scripts.town_batch {action} --study "demo"', plan.stdout)
        self.assertNotIn("--paid", plan.stdout)
        self.assertNotIn("powershell", plan.stdout.lower())
        with patch.dict(os.environ, {"AI_PAID": "1"}):
            inherited = self.run_make("-n", "town-batch", "AI_STUDY=demo")
            self.assertNotIn("--paid", inherited.stdout)
        for target in ("town-batch", "town-resume"):
            paid = self.run_make("-n", target, "AI_STUDY=demo", "AI_PAID=1")
            self.assertIn("--paid", paid.stdout)
        partial = self.run_make("-n", "town-report", "town-audit", "AI_PARTIAL=1")
        self.assertEqual(partial.stdout.count("--partial"), 2)

    def test_shipped_plans_are_valid_and_read_only(self):
        for name, worlds in (
            ("smoke", 3),
            ("crossday-v2", 48),
            ("crossday-stress", 4),
            ("crossday-replication", 36),
        ):
            plan = self.run_make("town-plan", "AI_STUDY=ci-read-only", f"AI_PLAN={name}")
            self.assertEqual(plan.returncode, 0, plan.stderr)
            row = json.loads(plan.stdout.splitlines()[-1])
            self.assertEqual(row["worlds"], worlds)
            self.assertEqual(row["plan"]["budget_usd"], 0 if name == "smoke" else 10)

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
