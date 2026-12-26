import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

import soak_check


class SoakTest(unittest.TestCase):
    def test_frame_time_uses_differences_between_engine_samples(self):
        self.trace(
            (0, 0, "running"),
            (30, 1, "running"),
            (60, 1, None),
            extra=[
                dict(
                    event="detail",
                    code="TW_TOWN_HEALTH",
                    frames=f,
                    seconds=t,
                    rss_mib=321,
                    texture_mib=780,
                )
                for f, t in [(200, 10), (1200, 20), (1700, 30)]
            ],
        )
        stats = soak_check.check(self.folder)["window_mean_frame_ms"]
        self.assertEqual(stats, dict(count=2, median=15, p95=20))

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.end = dict(
            event="process.end",
            ok=True,
            exit_code=0,
            errors=0,
            warnings=1,
            route_blocks=0,
            routes_ok=True,
            unresolved_routes=[],
        )

    def trace(self, *updates, extra=()):
        rows = [dict(event="run.start", duration_s=60), *extra]
        for second, tick, status in updates:
            time = datetime(2026, 12, 31, 23, 59, 30) + timedelta(seconds=second)
            rows.append(
                dict(
                    event="detail",
                    code="TW_LIVE_APPLIED" if status else "TW_LIVE_DONE",
                    engine_time=time.strftime("%Y.%m.%d-%H.%M.%S:%f"),
                    tick=tick,
                    status=status,
                )
            )
        rows.extend([self.end, dict(event="run.end", ok=True)])
        (self.folder / "events.jsonl").write_text("\n".join(map(json.dumps, rows)))

    def test_pause_over_midnight_and_optional_memory(self):
        self.trace(
            (0, 0, "running"),
            (5, 0, "paused"),
            (120, 0, "running"),
            (130, 1, "running"),
            (131, 1, None),
            extra=[
                dict(event="process.health", elapsed_s=t, private_mb=p, working_mb=w)
                for t, p, w in [(10, 900, 160), (20, 920, 120), (30, 880, 130)]
            ],
        )
        report = soak_check.check(self.folder)
        self.assertTrue(report["ok"])
        self.assertEqual(report["paused_s"], 115)
        self.assertEqual(report["max_gap_s"], 15)
        self.assertEqual(report["memory"]["private_mb"]["delta"], -20)
        self.assertEqual(report["memory"]["working_mb"]["peak"], 160)

    def test_duplicate_updates_and_trailing_stall(self):
        for tick in [0, 1]:
            self.trace(
                (0, 0, "running"),
                (30, tick, "running"),
                (65, 1, "running"),
                (98, 1, None),
            )
            self.assertEqual(soak_check.check(self.folder)["failures"], ["stalled"])

    def test_errors_route_blocks_and_tick_regression(self):
        self.end.update(errors=1, route_blocks=1)
        self.trace(
            (0, 0, "running"),
            (10, 5, "running"),
            (20, 3, "running"),
            (21, 3, None),
            extra=[dict(event="live.ack_timeout")],
        )
        self.assertEqual(
            soak_check.check(self.folder)["failures"],
            ["live.ack_timeout", "process", "routes", "short_run", "tick_regression"],
        )

    def test_optional_private_and_sustained_working_set(self):
        self.trace(
            (0, 0, "running"),
            (30, 1, "running"),
            (60, 1, None),
            extra=[
                dict(event="process.health", elapsed_s=t, working_mb=t)
                for t in range(18)
            ],
        )
        memory = soak_check.check(self.folder)["memory"]
        self.assertNotIn("private_mb", memory)
        self.assertEqual(memory["working_mb"]["median_delta_last6_vs_samples7_12"], 6)

    def test_incomplete_and_invalid_memory(self):
        self.trace((0, 0, "running"))
        with self.assertRaisesRegex(ValueError, "incomplete"):
            soak_check.check(self.folder)
        self.trace(
            (0, 0, "running"),
            (30, 1, "running"),
            (60, 1, None),
            extra=[
                dict(
                    event="process.health", elapsed_s=10, private_mb=-1, working_mb=100
                )
            ],
        )
        with self.assertRaisesRegex(ValueError, "private_mb"):
            soak_check.check(self.folder)

    def test_outages_require_explicit_injection_and_verified_resume(self):
        updates = [(0, 0, "running"), (30, 1, "running"), (60, 1, None)]
        outages = [dict(event="live.disconnected", http_status=503)] * 2
        self.trace(*updates, extra=outages)
        self.assertEqual(
            soak_check.check(self.folder)["failures"], ["live.disconnected"]
        )
        self.assertEqual(
            soak_check.check(self.folder, verify_reconnect=True)["failures"],
            ["recovery"],
        )
        self.trace(*updates, extra=outages * 2)
        result = soak_check.check(self.folder, verify_reconnect=True)
        self.assertEqual(result["failures"], ["unexpected_outages"])
