import json
from unittest.mock import Mock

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

    def test_rejection_and_mismatched_run_are_not_accepted(self):
        self.response.status = 401
        self.assertEqual(self.send(), "rejected")
        self.request["request_id"] = "b" * 32
        self.response.status = 200
        self.response.read.return_value = '{"run_id":"foreign","status":"queued"}'
        self.assertEqual(self.send(), "unknown")
