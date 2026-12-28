"""Single-flight director mailbox for an explicitly enabled local run."""

import http.client
import json
import re
import sqlite3
import time
from contextlib import closing

from intervention_history import refresh_history


FLAGS = {"shutdown": "closed_by_director", "power_outage": "power_outage"}
VALID_STATES = {
    "pause": ("running",),
    "resume": ("paused", "created"),
    "step": ("paused", "created"),
    "speed": ("paused", "running", "created"),
}


class Workbench:
    def __init__(self, bridge, password=None, ledger=None):
        self.bridge = bridge
        self.password = password
        self.ledger = ledger or bridge.folder / "director.sqlite"
        with closing(sqlite3.connect(self.ledger)) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS orders (run TEXT, id TEXT, "
                "status TEXT, code TEXT, PRIMARY KEY (run, id))"
            )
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
        key = data.get("request_id") if isinstance(data, dict) else None
        if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{32}", key):
            source.unlink()
            bridge.event("director.invalid", simulation_run_id=bridge.run)
            return
        fields = dict(simulation_run_id=bridge.run, request_id=key)
        # Commit the claim before POST. A crash in flight leaves an unknown result, never a retry.
        with closing(sqlite3.connect(self.ledger)) as db:
            with db:
                claimed = db.execute(
                    "INSERT OR IGNORE INTO orders VALUES (?, ?, 'unknown', 'unconfirmed')",
                    (bridge.run, key),
                ).rowcount
            if claimed:
                status, code = self.dispatch(data, fields)
                with db:
                    db.execute(
                        "UPDATE orders SET status=?,code=? WHERE run=? AND id=?",
                        (status, code, bridge.run, key),
                    )
                bridge.event("director.receipt", **fields, status=status, code=code)
            else:
                status, code = db.execute(
                    "SELECT status,code FROM orders WHERE run=? AND id=?",
                    (bridge.run, key),
                ).fetchone()
                bridge.event("director.duplicate", **fields, status=status, code=code)
        temp = bridge.folder / "director_result.tmp"
        temp.write_text(
            json.dumps(dict(request_id=key, status=status, code=code)), encoding="utf-8"
        )
        temp.replace(bridge.folder / "director_result.json")
        source.unlink()

    def dispatch(self, data, fields):
        bridge = self.bridge
        action = data.get("event_type")
        if not isinstance(action, str) or action not in (
            *FLAGS,
            *VALID_STATES,
            "cancel",
        ):
            return "rejected", "invalid"
        fields.update(event_type=action, submitted_tick=bridge.last["tick"])
        if bridge.failures:
            return "rejected", "offline"
        path = action
        body = None
        if action in FLAGS:
            location, duration = data.get("location_id"), data.get("duration_ticks")
            if (
                not isinstance(location, str)
                or location not in bridge.places(bridge.last)
                or type(duration) not in (int, float)
                or duration not in (1, 2, 4)
            ):
                return "rejected", "invalid"
            fields.update(location_id=location, duration_ticks=int(duration))
            path = "director/events"
            body = {
                "event_type": action,
                "location_id": location,
                "payload": {
                    "message": "地点临时关闭"
                    if action == "shutdown"
                    else "地点临时停电",
                    "duration_ticks": int(duration),
                },
            }
        elif action == "cancel":
            target = data.get("intervention_id")
            if not isinstance(target, str) or not re.fullmatch("[0-9a-f]{32}", target):
                return "rejected", "invalid"
            fields["intervention_id"] = target
            path = f"director/interventions/{target}/cancel"
        elif bridge.last["status"] not in VALID_STATES[action]:
            return "rejected", "invalid"
        elif action == "speed":
            speed = data.get("speed")
            if type(speed) not in (float, int) or speed not in (0.25, 0.5, 1, 2, 4, 8):
                return "rejected", "invalid"
            fields["speed"] = speed
            path, body = "simulation-speed", {"multiplier": speed}
        elif action == "step":
            path = "tick"
        elif action == "resume" and bridge.last["status"] == "created":
            path = "start"
        status, code = self.post(path, body, fields)
        # Only this explicit pre-enqueue rejection is safe to retry under the same claim.
        for delay in (0.25, 0.5, 1.0):
            if code != "tick_busy":
                break
            bridge.event("director.tick_busy", **fields, retry_after_s=delay)
            time.sleep(delay)
            fields.pop("http_status")
            status, code = self.post(path, body, fields)
        if action in FLAGS and status == "accepted":
            self.pending[fields["request_id"]] = fields
        return status, code

    def post(self, path, body, fields):
        bridge = self.bridge
        action = fields["event_type"]
        headers = {
            "Content-Type": "application/json",
            "X-Request-ID": fields["request_id"],
        }
        if self.password:
            if not self.password.isascii() or not self.password.isprintable():
                return "rejected", "denied"
            headers["X-Demo-Admin-Password"] = self.password
        conn = bridge.connection(bridge.host, timeout=10 if action == "step" else 3)
        try:
            conn.request(
                "POST",
                bridge.path.removesuffix("/world") + "/" + path,
                body=json.dumps(body) if body else None,
                headers=headers,
            )
            response = conn.getresponse()
            fields["http_status"] = response.status
            if action in FLAGS and response.status == 409:
                result = json.loads(response.read(4096))
                if isinstance(result, dict) and result.get("code") == "RUN_TICK_IN_PROGRESS":
                    return "rejected", "tick_busy"
            if 400 <= response.status < 500:
                return "rejected", "denied"
            if response.status == 200:
                result = json.loads(response.read(4096))
                if isinstance(result, dict):
                    return self.confirm(action, result, fields)
        except (OSError, http.client.HTTPException, ValueError, RecursionError) as exc:
            fields["error_type"] = type(exc).__name__
        finally:
            conn.close()
        return "unknown", "unconfirmed"

    def confirm(self, action, result, fields):
        if action in FLAGS or action == "cancel":
            status = "cancelled" if action == "cancel" else "queued"
            if (
                result.get("run_id") == self.bridge.run
                and result.get("status") == status
            ):
                return "accepted", status
        elif action == "step":
            tick = result.get("tick_no")
            if (
                result.get("run_id") == self.bridge.run
                and type(tick) is int
                and tick == fields["submitted_tick"] + 1
            ):
                return "accepted", "stepped"
        elif result.get("id") == self.bridge.run:
            if action == "speed":
                speed = result.get("simulation_speed")
                if type(speed) in (int, float) and speed == fields["speed"]:
                    return "accepted", "speed"
            else:
                status = "running" if action == "resume" else "paused"
                if result.get("status") == status:
                    return "accepted", status
        return "unknown", "unconfirmed"

    def observe(self, world, frame_id):
        outage = None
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
                    if fields["event_type"] == "power_outage":
                        outage = fields["location_id"]
                    del self.pending[key]
                    break
        refresh_history(self.bridge, world)
        return outage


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
