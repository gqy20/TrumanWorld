"""Read-only HTTP bridge. UE acknowledges a scene by consuming live.json."""

import http.client
import json
import time
import uuid
from urllib.parse import urlsplit

import snapshot


class Live:
    def __init__(self, base, run, folder, assets, event, duration):
        url = urlsplit(base)
        if (
            url.scheme not in ("http", "https")
            or not url.hostname
            or url.username is not None
            or url.query
            or url.fragment
        ):
            raise ValueError("需要不含凭据或查询参数的 HTTP(S) API 地址")
        self.connection = (
            http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
        )
        self.host = url.netloc
        self.run = str(uuid.UUID(run))
        self.path = f"{url.path.rstrip('/')}/runs/{self.run}/world"
        self.folder = folder
        self.assets = assets
        self.event = event
        self.duration = duration
        self.last = None
        self.ready = None
        self.next_poll = 0
        self.failures = self.reconnects = 0
        self.last_success = None
        self.sent = None

    def project(self, data):
        if not isinstance(data, dict) or data["run"]["id"] != self.run:
            raise ValueError("Run 不匹配")
        status, speed = data["run_status"], data["simulation_speed"]
        if (
            status not in ("created", "running", "paused", "stopped", "completed", "failed")
            or type(speed) not in (float, int)
            or not 0.25 <= speed <= 8
        ):
            raise ValueError("无效的运行状态或倍速")
        scene = snapshot.project(data, *self.assets, allow_empty=True)
        for row in scene["items"]:
            if row["kind"] == "agent":
                clips = self.assets[2][row["asset"]]["clips"]
                row["walk_clip"] = clips["walk"]
                if row["action"] == "walk":
                    row["clip"] = clips["idle"]
        if len(scene["items"]) > 512 or len(scene["roads"]) > 2048 or scene["tick"] > 2147483647:
            raise ValueError("超出 UE 场景限制")
        scene.update(status=status, speed=speed)
        if self.last:
            if scene["tick"] < self.last["tick"]:
                return None
            if scene["roads"] != self.last["roads"] or self.places(scene) != self.places(self.last):
                raise ValueError("运行中路网或地点变化")
        return scene

    @staticmethod
    def places(scene):
        return {i["id"]: i for i in scene["items"] if i["kind"] == "place"}

    def poll(self):
        now = time.monotonic()
        target = self.folder / "live.json"
        stale = self.folder / "stale"
        if target.exists():
            if self.sent is not None and now - self.sent > (120 if self.ready is None else 15):
                raise RuntimeError("UE 未确认场景")
            return
        if self.last and self.ready is None:
            self.ready = now
        if self.ready is not None and self.duration and now - self.ready >= self.duration:
            if self.failures:
                raise RuntimeError("Live 验收结束时仍断线")
            (self.folder / "stop").touch()
            return
        if now < self.next_poll:
            return
        self.next_poll = now + 1
        request_id = uuid.uuid4().hex
        fields = dict(simulation_run_id=self.run, request_id=request_id)
        conn = self.connection(self.host, timeout=3)
        try:
            conn.request("GET", self.path, headers={"X-Request-ID": request_id})
            response = conn.getresponse()
            if response.status >= 500 or response.status == 429:
                raise OSError(f"HTTP {response.status}")
            if response.status != 200:
                raise ValueError(f"HTTP {response.status}")
            body = response.read(8 * 1024 * 1024 + 1)
            if len(body) > 8 * 1024 * 1024:
                raise ValueError("快照超过 8 MiB")
            scene = self.project(json.loads(body))
            if scene is None:
                self.event("live.outdated", **fields, last_received_tick=self.last["tick"])
                raise OSError("过期帧")
        except (OSError, http.client.HTTPException) as exc:
            if self.last is None:
                raise
            self.failures += 1
            stale.touch()
            self.event(
                "live.disconnected",
                **fields,
                consecutive_failures=self.failures,
                snapshot_age_ms=round((time.monotonic() - self.last_success) * 1000),
                reason=str(exc),
            )
            self.next_poll = time.monotonic() + min(8, 2 ** min(3, self.failures - 1))
            return
        finally:
            conn.close()
        self.last_success = time.monotonic()
        duplicate = scene == self.last and not self.failures
        if self.failures:
            self.reconnects += 1
        self.event(
            "live.received",
            **fields,
            last_received_tick=scene["tick"],
            status=scene["status"],
            speed=scene["speed"],
            duplicate=duplicate,
            reconnect_count=self.reconnects,
            http_latency_ms=round((self.last_success - now) * 1000),
        )
        if duplicate:
            return
        temp = self.folder / "live.tmp"
        temp.write_text(
            json.dumps(dict(scene, request_id=request_id), allow_nan=False), encoding="utf-8"
        )
        temp.replace(target)
        stale.unlink(missing_ok=True)
        self.sent = time.monotonic()
        self.last = scene
        self.failures = 0
