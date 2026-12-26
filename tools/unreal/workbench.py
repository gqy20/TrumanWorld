"""Single-flight director mailbox for the disposable local simulation."""

import http.client
import json
import re


FLAGS = {"shutdown": "closed_by_director", "power_outage": "power_outage"}


class Workbench:
    def __init__(self, bridge):
        self.bridge = bridge
        self.receipts = {}
        self.pending = {}
        (bridge.folder / "director.enabled").touch()

    def consume(self):
        bridge = self.bridge
        source = bridge.folder / "director.json"
        if not source.exists():
            return
        try:
            with source.open("rb") as stream:
                raw = stream.read(4097)
            data = json.loads(raw) if len(raw) <= 4096 else {}
        except (ValueError, RecursionError):
            data = {}
        # The endpoint is not idempotent. Take the request off disk before POST.
        source.unlink()
        key = data.get("request_id") if isinstance(data, dict) else None
        if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{32}", key):
            bridge.event("director.invalid", simulation_run_id=bridge.run)
            return
        fields = dict(simulation_run_id=bridge.run, request_id=key)
        if key in self.receipts:
            bridge.event("director.duplicate", **fields)
        else:
            action = data.get("event_type")
            location = data.get("location_id")
            duration = data.get("duration_ticks")
            if (
                not isinstance(action, str)
                or action not in FLAGS
                or not isinstance(location, str)
                or location not in bridge.places(bridge.last)
                or type(duration) not in (int, float)
                or duration not in (1, 2, 4)
            ):
                status, code = "rejected", "invalid"
            elif bridge.failures:
                status, code = "rejected", "offline"
            else:
                fields.update(
                    event_type=action,
                    location_id=location,
                    duration_ticks=int(duration),
                    submitted_tick=bridge.last["tick"],
                )
                status, code = self.post(fields)
                if status == "accepted":
                    self.pending[key] = fields
            self.receipts[key] = dict(request_id=key, status=status, code=code)
            bridge.event("director.receipt", **fields, status=status, code=code)
        temp = bridge.folder / "director_result.tmp"
        temp.write_text(json.dumps(self.receipts[key]), encoding="utf-8")
        temp.replace(bridge.folder / "director_result.json")

    def post(self, fields):
        bridge = self.bridge
        action = fields["event_type"]
        body = {
            "event_type": action,
            "location_id": fields["location_id"],
            "payload": {
                "message": "地点临时关闭" if action == "shutdown" else "地点临时停电",
                "duration_ticks": fields["duration_ticks"],
            },
        }
        conn = bridge.connection(bridge.host, timeout=3)
        try:
            conn.request(
                "POST",
                bridge.path.removesuffix("/world") + "/director/events",
                body=json.dumps(body),
                headers={
                    "Content-Type": "application/json",
                    "X-Request-ID": fields["request_id"],
                },
            )
            response = conn.getresponse()
            fields["http_status"] = response.status
            if 400 <= response.status < 500:
                return "rejected", "denied"
            if response.status == 200 and json.loads(response.read(4096)) == {
                "run_id": bridge.run,
                "status": "queued",
            }:
                return "accepted", "queued"
        except (OSError, http.client.HTTPException, ValueError, RecursionError) as exc:
            fields["error_type"] = type(exc).__name__
        finally:
            conn.close()
        return "unknown", "unconfirmed"

    def observe(self, world, frame_id):
        for key, fields in list(self.pending.items()):
            if world["tick"] > fields["submitted_tick"] + fields["duration_ticks"]:
                del self.pending[key]
                continue
            for place in world["locations"]:
                if (
                    place["id"] == fields["location_id"]
                    and place.get(FLAGS[fields["event_type"]]) is True
                ):
                    self.bridge.event(
                        "director.observed",
                        **fields,
                        frame_id=frame_id,
                        tick=world["tick"],
                        location_type=place["location_type"],
                    )
                    del self.pending[key]
                    break


def verify_workbench(trace):
    accepted = set()
    frames = set()
    for line in trace.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        key = row.get("request_id")
        if (
            row["event"] == "director.receipt"
            and row["status"] == "accepted"
            and row["event_type"] == "shutdown"
        ):
            accepted.add((key, row["location_id"]))
        if (
            row["event"] == "director.observed"
            and row["location_type"] == "cafe"
            and (key, row["location_id"]) in accepted
        ):
            frames.add(row["frame_id"])
        if row["event"] == "live.acknowledged" and key in frames:
            return
    raise RuntimeError(f"Missing accepted and acknowledged cafe closure in {trace}")
