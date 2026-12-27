import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from intervention_history import refresh_history


class InterventionHistoryTest(unittest.TestCase):
    def test_only_public_evidence_from_current_run_is_published(self):
        with tempfile.TemporaryDirectory() as folder:
            bridge = Mock(run="town", path="/api/runs/town/world", folder=Path(folder))
            bridge.world_headers = {"X-Demo-Admin-Password":"fixture"}
            reply = bridge.connection.return_value.getresponse.return_value
            reply.status = 200
            reaction = dict(kind="departed", actor_id="alice", tick=2, private="hidden")
            item = dict(
                id="a" * 32,
                location_id="cafe",
                event_type="shutdown",
                status="active",
                start_tick=1,
                end_tick=3,
                reactions=[reaction],
                message="hidden",
            )
            payload = dict(run_id="town", items=[item])

            def fetch():
                reply.read.return_value = json.dumps(payload).encode()
                refresh_history(bridge, {"tick": 2})

            fetch()
            self.assertEqual(bridge.connection.return_value.request.call_args.kwargs["headers"],
                             bridge.world_headers)
            path = bridge.folder / "director_history.json"
            contents = path.read_bytes()
            self.assertNotIn(b"fixture",contents)
            self.assertNotIn(b"hidden", contents)
            self.assertEqual(
                json.loads(contents)["items"][0]["reactions"][0]["actor_id"], "alice"
            )
            payload["run_id"] = "other"
            fetch()
            payload["run_id"] = "town"
            reaction["tick"] = 1
            fetch()
            reply.status = 404
            fetch()
            self.assertEqual(bridge.event.call_count, 3)
            self.assertEqual(path.read_bytes(), contents)
