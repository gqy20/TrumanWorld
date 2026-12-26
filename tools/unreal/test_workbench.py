import json
import sqlite3
from contextlib import closing
from unittest.mock import Mock, patch

from test_live import LiveFixture
from workbench import Workbench, verify_workbench


class WorkbenchTest(LiveFixture):
    def setUp(self):
        super().setUp()
        self.poll()
        self.place = next(
            p for p in self.data["locations"] if p["location_type"] == "cafe"
        )
        self.request = dict(
            request_id="1" * 32,
            event_type="shutdown",
            location_id=self.place["id"],
            duration_ticks=2,
        )
        self.source = self.folder / "director.json"
        self.workbench = Workbench(self.bridge)
        self.conn = self.bridge.connection.return_value
        self.conn.reset_mock()
        self.response.read.return_value = json.dumps(
            {"run_id": self.bridge.run, "status": "queued"}
        )

    def send(self):
        self.source.write_text(json.dumps(self.request))
        self.workbench.consume()
        self.assertFalse(self.source.exists())
        return json.loads((self.folder / "director_result.json").read_text())["status"]

    def test_single_submission_is_bound_to_run_then_observed_in_acknowledged_frame(
        self,
    ):
        rows = []
        self.bridge.event = lambda event, **kw: rows.append(dict(event=event, **kw))
        self.assertEqual(self.send(), "accepted")
        self.assertEqual(self.send(), "accepted")
        self.conn.request.assert_called_once()
        args = self.conn.request.call_args
        self.assertEqual(
            args.args, ("POST", f"/api/runs/{self.bridge.run}/director/events")
        )
        self.assertEqual(
            args.kwargs["headers"]["X-Request-ID"], self.request["request_id"]
        )
        self.assertEqual(
            json.loads(args.kwargs["body"])["payload"]["duration_ticks"], 2
        )
        self.bridge.workbench = self.workbench
        self.place["closed_by_director"] = True
        self.poll()
        trace = Mock()
        trace.read_text.side_effect = lambda **kw: "\n".join(map(json.dumps, rows))
        with self.assertRaises(RuntimeError):
            verify_workbench(trace)
        self.poll()
        verify_workbench(trace)

    def test_invalid_or_disconnected_commands_do_not_write(self):
        valid = self.request.copy()
        for i, change in enumerate(
            (
                {"duration_ticks": True},
                {"duration_ticks": 5},
                {"event_type": "broadcast"},
                {"location_id": "other-run"},
                {},
            )
        ):
            self.request = dict(valid, **change, request_id=str(i) * 32)
            self.bridge.failures = int(not change)
            self.assertEqual(self.send(), "rejected")
        self.conn.request.assert_not_called()

    def test_indeterminate_request_is_never_retried(self):
        self.request.update(event_type="power_outage", duration_ticks=4)
        self.conn.getresponse.side_effect = TimeoutError()
        self.assertEqual(self.send(), "unknown")
        self.assertEqual(self.send(), "unknown")
        self.conn.request.assert_called_once()

    @patch("workbench.time.sleep")
    def test_busy_tick_retries_only_confirmed_rejection(self, sleep):
        busy = Mock(status=409)
        busy.read.return_value = b'{"code":"RUN_TICK_IN_PROGRESS"}'
        self.conn.getresponse.side_effect = [busy, self.response]
        self.assertEqual(self.send(), "accepted")
        self.assertEqual(self.send(), "accepted")
        sleep.assert_called_once_with(0.25)
        self.assertEqual(self.conn.request.call_count, 2)
        self.assertEqual(*self.conn.request.call_args_list)

    @patch("workbench.time.sleep")
    def test_other_conflict_never_retried(self, sleep):
        self.response.status = 409
        self.response.read.return_value = b'{"code":"OTHER"}'
        self.assertEqual(self.send(), "rejected")
        sleep.assert_not_called()
        self.conn.request.assert_called_once()

    def test_restart_reuses_receipts_and_does_not_repeat_inflight_requests(self):
        self.assertEqual(self.send(), "accepted")
        self.workbench = Workbench(self.bridge)
        self.assertEqual(self.send(), "accepted")
        self.request["request_id"] = "c" * 32
        with closing(sqlite3.connect(self.workbench.ledger)) as db, db:
            db.execute(
                "INSERT INTO orders VALUES (?, ?, 'unknown', 'unconfirmed')",
                (self.bridge.run, self.request["request_id"]),
            )
        self.assertEqual(self.send(), "unknown")
        self.conn.request.assert_called_once()

    def test_time_controls_verify_authoritative_responses(self):
        run = self.bridge.run
        for i, (action, state, path, response) in enumerate(
            [
                ("pause", "running", "pause", {"id": run, "status": "paused"}),
                ("step", "paused", "tick", {"run_id": run, "tick_no": 5}),
                (
                    "speed",
                    "paused",
                    "simulation-speed",
                    {"id": run, "simulation_speed": 2},
                ),
                ("resume", "paused", "resume", {"id": run, "status": "running"}),
                ("resume", "created", "start", {"id": run, "status": "running"}),
            ]
        ):
            self.request = dict(request_id=str(i) * 32, event_type=action)
            self.bridge.last["status"] = state
            if action == "speed":
                self.request["speed"] = 2
            self.response.read.return_value = json.dumps(response)
            self.assertEqual(self.send(), "accepted")
            call = self.conn.request.call_args
            self.assertEqual(call.args, ("POST", f"/api/runs/{run}/{path}"))
            if action == "speed":
                self.assertEqual(json.loads(call.kwargs["body"]), {"multiplier": 2})
            else:
                self.assertIsNone(call.kwargs["body"])

    def test_reject_running_step_unsafe_speed_and_invalid_cancellation(self):
        for i, request in enumerate(
            [
                dict(event_type="step"),
                dict(event_type="speed", speed=True),
                dict(event_type="speed", speed=9),
                dict(event_type="cancel", intervention_id="../other"),
            ]
        ):
            self.request = dict(request_id=str(i) * 32, **request)
            self.assertEqual(self.send(), "rejected")
        self.conn.request.assert_not_called()

    def test_cancel_is_authenticated_and_scoped_to_current_run(self):
        target = "a" * 32
        self.workbench = Workbench(self.bridge, "test-password")
        self.request = dict(
            request_id="d" * 32, event_type="cancel", intervention_id=target
        )
        self.response.read.return_value = json.dumps(
            {"run_id": self.bridge.run, "status": "cancelled"}
        )
        self.assertEqual(self.send(), "accepted")
        call = self.conn.request.call_args
        self.assertEqual(
            call.args,
            (
                "POST",
                f"/api/runs/{self.bridge.run}/director/interventions/{target}/cancel",
            ),
        )
        self.assertEqual(
            call.kwargs["headers"]["X-Demo-Admin-Password"], "test-password"
        )
        self.assertNotIn("test-password", str(self.bridge.event.call_args_list))

    def test_wrong_tick_is_not_confirmation(self):
        self.request = dict(request_id="a" * 32, event_type="step")
        self.bridge.last["status"] = "paused"
        self.response.read.return_value = json.dumps(
            {"run_id": self.bridge.run, "tick_no": 4}
        )
        self.assertEqual(self.send(), "unknown")

    def test_rejection_and_mismatched_run_are_not_accepted(self):
        self.response.status = 401
        self.assertEqual(self.send(), "rejected")
        self.request["request_id"] = "b" * 32
        self.response.status = 200
        self.response.read.return_value = '{"run_id":"foreign","status":"queued"}'
        self.assertEqual(self.send(), "unknown")
