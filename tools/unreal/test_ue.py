import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ue


class AutomationTest(unittest.TestCase):
    def test_wait_clock(self):
        fields = ue.diagnostic("TW_YIELD id=alice waiting=0 seconds=4.2 wall_s=1.73")
        self.assertEqual((fields["seconds"], fields["wall_s"]), (4.2, 1.73))

    def test_recording_separates_engine_and_capture_rates(self):
        fields = ue.diagnostic(
            "TW_HUD_RECORD_DONE frames=300 dropped=5 seconds=10.000 game_fps=54.21 "
            "capture_fps=30.00 over_50ms=3 worst_ms=113.21"
        )
        self.assertEqual((fields["game_fps"], fields["capture_fps"]), (54.21, 30.0))
        self.assertEqual((fields["dropped"], fields["over_50ms"], fields["worst_ms"]), (5, 3, 113.21))

    def test_process_memory(self):
        import os

        self.assertGreater(ue.process_memory(os.getpid())["working_mb"], 0)
        with patch.dict(sys.modules, psutil=None):
            self.assertEqual(ue.process_memory(os.getpid()), {})

    def test_director_command_preserves_correlation_and_duration(self):
        fields = ue.diagnostic("TW_ORDER_SENT request_id=abc event_type=shutdown duration=2 tick=9")
        self.assertEqual(fields["request_id"], "abc")
        self.assertEqual(fields["event_type"], "shutdown")
        self.assertEqual(fields["duration"], 2)

    def test_director_check_requires_unlocked_snapshot(self):
        for args in (["live"], ["snapshot", "--town-view", "Cafe"], ["snapshot", "--lod-run", "demo"]):
            with patch.object(sys, "argv", ["ue.py", *args, "--director-check"]), patch("sys.stderr"):
                with self.assertRaises(SystemExit) as error:
                    ue.main()
                self.assertEqual(error.exception.code, 2)
                self.assertIn("--director-check", sys.stderr.write.call_args.args[0])

    def test_studio_cast_rejects_mixed_modes(self):
        for args in (["snapshot", "--alice-sample"], ["build"]):
            with patch.object(sys, "argv", ["ue.py", *args, "--studio-cast"]), patch("sys.stderr"):
                with self.assertRaises(SystemExit) as error:
                    ue.main()
                self.assertEqual(error.exception.code, 2)
                self.assertIn("--studio-cast", sys.stderr.write.call_args.args[0])

    def test_town_views_require_an_exterior_snapshot(self):
        for args in (["live"], ["snapshot", "--lod-run", "demo"]):
            with patch.object(sys, "argv", ["ue.py", *args, "--town-view", "Coast"]), patch("sys.stderr"):
                with self.assertRaises(SystemExit) as error:
                    ue.main()
                self.assertEqual(error.exception.code, 2)

    def test_portrait_requires_film_and_alice(self):
        with patch.object(sys, "argv", ["ue.py", "live", "--portrait"]), patch("sys.stderr"):
            with self.assertRaises(SystemExit) as error:
                ue.main()
            self.assertEqual(error.exception.code, 2)

    def test_town_budget_fields_are_numeric(self):
        health = ue.diagnostic("TW_TOWN_HEALTH seconds=10.5 rss_mib=421.5 texture_mib=375.0 resident_assets=12")
        self.assertEqual(health["rss_mib"], 421.5)
        self.assertEqual(health["resident_assets"], 12)
        self.assertEqual(ue.diagnostic("TW_PCG_STREETS beds=23 layout=00ab")["layout"], "00ab")

    def test_motion_log_links_path_to_agent(self):
        detail = ue.diagnostic("LogTrumanSnapshot: TW_PATH id=alice segments=3")
        self.assertEqual(detail["agent_id"], "alice")
        self.assertEqual(detail["segments"], 3)

    def test_live_trace_links_routes_actions_and_claims_to_request(self):
        self.enterContext(patch.object(ue, "RUN", ue.OUT))
        lines = [
            "TW_LIVE_BEGIN tick=9 request_id=req1",
            "LogTools: Warning: first message",
            "LogTools: Warning: repeated",
            "TW_INTERACTIONS view=Cafe slots=10",
            "TW_RESERVE slot=window agent=alice",
            "TW_ROOM_BLOCKED id=alice view=Cafe leg=to_station goal=X=-1.000 Y=2.000 Z=3.000 reason=goal_obstructed",
            "TW_ROOM_ROUTE id=alice partial=1 segments=3",
            "TW_PATH_BLOCKED id=bob reason=no_route",
            "TW_LIVE_APPLIED tick=9 request_id=req1",
            "TW_LIVE_BEGIN tick=10 request_id=req2",
            "TW_PATH id=bob segments=2",
            "TW_LIVE_STORY tick=9 event=talk1 focus=bob",
            "TW_STATE_TREE id=bob phase=Perform intent=drink event=act1 resource_id=slot:cafe",
            "TW_USE slot=chair agent=bob prop=cup",
        ]
        result = ue.execute("live", [sys.executable, "-c", f"print({chr(10).join(lines)!r})"])
        trace = (ue.OUT / "events.jsonl").read_text(encoding="utf-8").splitlines()
        events = [json.loads(line) for line in trace]
        self.assertEqual(events[-1]["warning_sources"], {"LogTools": 2})
        warning = events[-1]["first_warnings"]["LogTools"]
        self.assertEqual(warning["line"], 2)
        self.assertEqual(warning["message"], lines[1])
        self.assertEqual(warning["request_id"], "req1")
        self.assertEqual(result["route_blocks"], 2)
        self.assertFalse(events[-1]["routes_ok"])
        route, = result["unresolved_routes"]
        self.assertEqual(route["agent_id"], "alice")
        self.assertEqual(route["leg"], "to_station")
        self.assertEqual(route["goal"], [-1, 2, 3])
        self.assertEqual(route["request_id"], "req1")
        self.assertEqual(events[-4]["event_id"], "talk1")
        self.assertEqual(events[-4]["tick"], 9)
        self.assertEqual(events[-3]["interaction_id"], "act1")
        self.assertEqual(events[-3]["resource_id"], "slot:cafe")
        self.assertEqual(events[-2]["agent_id"], "bob")
        self.assertEqual(events[-2]["tick"], 10)
        self.assertEqual(events[-2]["request_id"], "req2")
        self.assertEqual(events[-2]["prop"], "cup")
        self.assertEqual(events[-2]["view"], "Cafe")

    def test_assertion_keeps_stack_even_after_error_limit(self):
        self.enterContext(patch.object(ue, "RUN", ue.OUT))
        script = """
for _ in range(5):
    print("Error: other")
print("LogWindows: Error: Assertion failed: Index == 1")
print("LogWindows: Error: [Callstack] Game.exe!GetReadingIndex()")
"""
        with self.assertRaisesRegex(RuntimeError, "GetReadingIndex"):
            ue.execute("packaged", [sys.executable, "-c", script])
        trace = (ue.OUT / "events.jsonl").read_text(encoding="utf-8").splitlines()
        crash = json.loads(trace[-2])
        self.assertEqual(crash["event"], "process.crash")
        self.assertEqual(crash["line"], 6)
        self.assertEqual(crash["stack"], ["Game.exe!GetReadingIndex()"])

    def test_camera_route_requires_every_frame(self):
        path = ue.OUT / "frames.csv"
        header = "frame,ms,gpu_ms,draws,primitives,texture_mib\n"
        rows = [f"{i},{i + 1},0,100,200,300\n" for i in range(360)]
        path.write_text(header + "".join(rows))
        metrics = ue.tour_metrics(path)
        self.assertEqual(metrics["ms"], {"median": 180.5, "p95": 342})
        self.assertIsNone(metrics["gpu_ms"])
        path.write_text(header + "".join(rows[:-1]))
        with self.assertRaisesRegex(ValueError, "incomplete"):
            ue.tour_metrics(path)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.enterContext(patch.object(ue, "OUT", Path(folder.name)))

    def test_measured_population_overrides_requested_context(self):
        self.enterContext(patch.object(ue, "RUN", ue.OUT))
        ue.execute("town", [sys.executable, "-c", "print('TW_TOWN_LOAD residents=6')"],
                   context={"view": "Island", "residents": 48})
        events = (ue.OUT / "events.jsonl").read_text(encoding="utf-8").splitlines()
        detail = next(row for row in map(json.loads, events) if row["event"] == "detail")
        self.assertEqual((detail["view"], detail["residents"]), ("Island", 6))

    def test_commandlet_summary_is_not_a_warning(self):
        result = ue.execute("summary", [sys.executable, "-c",
            "print('LogInit: Display: Success - 0 error(s), 0 warning(s)')"])
        self.assertEqual(result["warnings"], 0)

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

    def test_only_headless_editor_omits_optional_concert_clients(self):
        editor = "UnrealEditor-Cmd.exe"
        flag = "-DisablePlugins=AllToolsets,ConsoleVariables"
        with patch.object(ue.subprocess, "Popen") as popen:
            popen.return_value.returncode = 0
            for exe, mode, expected in (
                (editor, "-NullRHI", True),
                (editor, "-RenderOffscreen", True),
                (editor, "-game", False),
                ("TrumanWorldUE.exe", "-RenderOffscreen", False),
            ):
                ue.execute("live", [exe, mode])
                self.assertEqual(flag in popen.call_args.args[0], expected)

    def test_error_without_failure_code_records_source_line(self):
        self.enterContext(patch.object(ue, "RUN", ue.OUT))
        script = "print('TW_START'); print('LogPython: Error: bad mesh')"
        with self.assertRaisesRegex(RuntimeError, "bad mesh"):
            ue.execute("import", [sys.executable, "-c", script])
        events = [json.loads(line) for line in (ue.OUT / "events.jsonl").read_text().splitlines()]
        self.assertEqual(
            [e["event"] for e in events],
            ["process.start", "detail", "process.error", "process.end"],
        )
        self.assertEqual(events[-1]["first_errors"], ["2: LogPython: Error: bad mesh"])
        self.assertEqual(events[-1]["exit_code"], 0)
        self.assertFalse(events[-1]["ok"])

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

    def test_child_can_observe_live_trace_before_exit(self):
        self.enterContext(patch.object(ue, "RUN", ue.OUT))
        script = """
import pathlib, sys, time
print('[2026.12.25-13.12.37:889][0]LogReplay: TW_AGENT_POSITION tick=4 id=alice playing=1',flush=True)
for i in range(50):
    if 'TW_AGENT_POSITION' in pathlib.Path(sys.argv[1]).read_text():
        break
    time.sleep(.1)
else:
    sys.exit(2)
print('TW_FRAME_APPLIED tick=4 seconds=1.50 index=0',end='')
"""
        path = ue.OUT / "events.jsonl"
        ue.execute(
            "live",
            [sys.executable, "-c", script, str(path)],
            context={"simulation_run_id": "sim"},
            expected_ticks=[4],
        )
        events = [json.loads(line) for line in path.read_text().splitlines()]
        row = events[1]
        self.assertEqual(
            (row["engine_time"], row["simulation_run_id"], row["automation_run_id"]),
            ("2026.12.25-13.12.37:889", "sim", ue.OUT.name),
        )
        self.assertEqual((row["agent_id"], row["tick"], row["playing"]), ("alice", 4, 1))
        self.assertEqual(events[-1]["applied_ticks"], [4])

    def test_duplicate_frame_fails_even_with_final_marker(self):
        with self.assertRaisesRegex(RuntimeError, "帧序列"):
            ue.execute(
                "duplicate",
                [sys.executable, "-c", "for i in (1,1,2): print(f'TW_FRAME_APPLIED tick={i}')"],
                expected_ticks=[1, 2],
            )

    def test_replay_rejects_stale_images_and_incorrect_terminal_state(self):
        frames = [{"agents": {"alice": {"position": [1, 2, 3], "clip": "idle.idle"}}}]
        folder = ue.OUT / "replay1"
        folder.mkdir()
        final = folder / "replay-final.json"
        row = {"frames": 1, "alice": {"position_cm": [1, 2, 3], "clip": "idle"}}
        final.write_text(json.dumps(row))
        for i in range(3):
            (ue.OUT / f"Replay{i:03}.png").write_bytes(b"\x89PNG\r\n\x1a\nIEND\xaeB`\x82")
        with self.assertRaises(FileNotFoundError):
            ue.verify_replay(folder, frames)
        row["alice"]["position_cm"][0] = 9
        final.write_text(json.dumps(row))
        with self.assertRaisesRegex(RuntimeError, "alice"):
            ue.verify_replay(folder, frames)

    def test_timeout_records_failure_and_closes_process(self):
        self.enterContext(patch.object(ue, "RUN", ue.OUT))
        with self.assertRaises(subprocess.TimeoutExpired):
            # The Windows venv launcher leaves a child holding slow.log when killed.
            python = getattr(sys, "_base_executable", None) or sys.executable
            ue.execute("slow", [python, "-c", "import time; time.sleep(5)"], timeout=0.1)
        events = [json.loads(line) for line in (ue.OUT / "events.jsonl").read_text().splitlines()]
        self.assertEqual([e["event"] for e in events[-2:]], ["process.timeout", "process.end"])
        self.assertNotEqual(events[-1]["exit_code"], 0)
