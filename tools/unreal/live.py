"""HTTP world reader with optional isolated demo controls. UE consumes live.json."""

import http.client
import json
import time
import uuid
from datetime import datetime, timedelta
from urllib.parse import urlsplit

import snapshot


# Aliases select existing rig clips. They never cause a simulation action or resource claim.
ACTIVITY_CLIPS = {
    "order_coffee": "use_object",
    "prepare_meal": "use_object",
    "work": "use_object",
    "type": "use_object",
    "write": "use_object",
    "pay": "use_object",
    "cook": "use_object",
    "drink_coffee": "drink",
    "call": "phone",
    "phone_call": "phone",
    "answer_phone": "phone",
    "greet": "wave",
    "goodbye": "wave",
    "chat": "talk",
    "observe": "think",
    "reflect": "think",
    "wait": "queue",
    "rest": "sit",
    "run": "jog",
    "read_book": "read",
    "shopping": "carry",
    "deliver": "carry",
}


def live_actions(scene, data, characters, events):
    agents = snapshot.index(data["agents"])
    rows = {r["id"]: r for r in scene["items"] if r["kind"] == "agent"}
    occupied = {
        key: state["resource_id"]
        for state in data.get("object_states", [])
        if state["resource_id"].startswith("slot:")
        for key in state["occupant_agent_ids"]
    }
    routine = {
        e["actor_agent_id"]: e
        for e in data.get("recent_events", [])
        if e["tick_no"] == data["tick"] and e["event_type"] in ("work", "rest")
    }
    for key, row in rows.items():
        clips = characters[row["asset"]]["clips"]
        row["walk_clip"] = clips["walk"]
        row["wait_clip"] = clips.get("queue", clips["idle"])
        activity = agents[key].get("activity") or {}
        movement = agents[key].get("movement") or {}
        row.update(
            intent="idle",
            location_id=agents[key].get("current_location_id")
            or movement.get("to_location_id")
            or "",
            interaction="",
            interaction_id="",
            resource_id=occupied.get(key, ""),
        )
        if row["action"] == "walk":
            row.update(
                intent="move",
                location_id=movement.get("to_location_id") or row["location_id"],
                interaction_id=movement.get("id") or "",
            )
            if movement.get("speed_mps", 0) >= 2 and "jog" in clips:
                row.update(walk_clip=clips["jog"], jogging=True)
            row["clip"] = clips["idle"]
            continue
        if row["paused"]:
            # Pausing on the pavement does not place a speaker in the destination room.
            row["location_id"] = agents[key].get("current_location_id") or ""
            continue
        if activity.get("status") in ("performing", "waiting_for_resource"):
            waiting = activity["status"] == "waiting_for_resource"
            row.update(
                intent=activity.get("activity_type") or "idle",
                interaction="wait" if waiting else activity.get("current_action") or "",
                interaction_id=activity.get("id") or "",
            )
            if not row["resource_id"] and not waiting:
                row["resource_id"] = next(
                    (
                        r
                        for r in activity.get("claimed_resource_ids", [])
                        if r.startswith("slot:")
                    ),
                    "",
                )
        elif key in routine:
            event = routine[key]
            row.update(
                intent=event["event_type"],
                interaction=event["event_type"],
                interaction_id=event["id"],
            )
        if activity.get("status") not in (None, "performing", "waiting_for_resource"):
            if "logical_position" not in row:
                row.update(action="idle", clip=clips["idle"])
            continue
        label = (
            activity.get("visual_state")
            or activity.get("current_action")
            or activity.get("activity_type")
        )
        action = ACTIVITY_CLIPS.get(label, label) if isinstance(label, str) else None
        if row.get("seated"):
            if action in ("drink", "phone", "read", "talk") and action in clips:
                row.update(upper_clip=clips[action], action=action)
        elif "logical_position" not in row:
            if activity.get("status") == "waiting_for_resource":
                action = "queue"
            if action in clips:
                row.update(action=action, clip=clips[action])

    # Each group has its own speaker. The summary may already point to the next turn.
    turns = {
        event["conversation_id"]: event
        for _, event in events
        if event["tick"] == data["tick"] and event["event_type"] == "speech"
        and event["conversation_id"]
    }
    conversations = []
    for group in data.get("conversations", []):
        if group.get("visibility", "public") != "public":
            continue
        turn = turns.get(group.get("id"))
        if turn and turn["actor_id"] in group["participant_ids"]:
            group = dict(group, active_speaker_id=turn["actor_id"], target=turn["target_id"])
        conversations.append(group)
    if scene.get("story"):
        event = scene["story"][-1]
        if event["event_type"] == "speech" and event["tick"] == data["tick"]:
            speaker, peer = event["actor_id"], event["target_id"]
            if speaker != peer and peer in rows:
                conversations.append(
                    {
                        "id": event["conversation_id"],
                        "active_speaker_id": speaker,
                        "participant_ids": [speaker, peer],
                    }
                )
    for conversation in conversations:
        speaker = conversation.get("active_speaker_id")
        present = [
            key
            for key in conversation["participant_ids"]
            if key in rows and rows[key]["action"] != "walk"
            and agents[key].get("room_id") == agents.get(speaker, {}).get("room_id")
        ]
        if speaker not in present or len(present) < 2:
            continue
        for key in present:
            row = rows[key]
            peer = speaker if key != speaker else conversation.get("target")
            if peer not in present or peer == key:
                peer = next(p for p in present if p != key)
            row["face_peer"] = peer
            role = "talk" if key == speaker else "listen"
            row.update(
                intent=role,
                interaction=role,
                activity_label="交谈中" if key == speaker else "倾听中",
                activity_progress=-1,
                interaction_id=conversation.get("id") or "",
            )
            clips = characters[row["asset"]]["clips"]
            if key == speaker and "talk" in clips:
                row["action"] = "talk"
                row["upper_clip" if row.get("seated") else "clip"] = clips["talk"]
            elif row["action"] == "talk":
                row["action"] = "idle"
                if row.get("seated"):
                    row.pop("upper_clip", None)
                else:
                    row["clip"] = clips["idle"]


SOCIETY_EVENTS = {
    "town_business": ("经营动态", {
        "meal_service": "配餐结算",
        "outdoor_sale": "外摆成交", "lost": "未能成交",
        "reserve": "订单预付", "refund": "订单退款", "sale": "售出咖啡",
        "wage": "发放工资", "arrears": "工资待付", "operating_cost": "经营支出",
        "restock": "采购原料", "price_change": "调整售价", "office_service": "办公服务收入",
    }),
    "town_issue": ("公共议题更新", {
        "propose": "提出营业时间议题", "vote": "开始表决", "amend": "修订议案并表决",
        "position": "表达立场", "ballot": "投票", "resolve": "公布结果",
    }),
    "town_contract": ("契约状态更新", {
        "proposed": "提出约定", "active": "接受约定", "rejected": "拒绝约定",
        "fulfilled": "如期履约", "breached": "契约违约", "compensated": "已履约并补偿",
        "renewed": "雇佣续约",
    }),
    "town_project": ("空间改造", {
        "complaint": "居民投诉", "moved": "迁移设施", "retained": "复议保留",
        "proposed": "提出改造", "revised": "缩减占地", "approved": "批准改造",
        "building": "采购施工", "active": "设施启用", "stored": "收起外摆",
        "removed": "拆除设施", "rejected": "撤销计划",
    }),
    "town_organization": ("组织动态", {
        "founded": "成立组织", "joined": "加入组织", "delegated": "移交负责人职责",
        "declined": "婉拒加入", "left": "退出组织",
        "contributed": "缴入共同资金", "granted": "发放互助金",
    }),
}


def society_summary(kind, payload):
    fallback, labels = SOCIETY_EVENTS[kind]
    action = snapshot.public_label(payload.get("action"))
    text = labels.get(action, fallback)
    if kind == "town_issue":
        if action == "resolve":
            result = {"passed": "通过", "rejected": "未通过"}.get(snapshot.public_label(payload.get("status")))
        else:
            result = {"support": "支持", "oppose": "反对", "abstain": "弃权"}.get(
                snapshot.public_label(payload.get("stance"))
            )
        return f"{text} · {result}" if result else text
    amount = payload.get("amount")
    if type(amount) is int and 0 <= amount < 2**53:
        text += f" · ¥{amount // 100}.{amount % 100:02d}"
    return text


def public_events(data):
    """Project only the public world window, never the unfiltered timeline endpoint."""
    agents = {a["id"]: a.get("name") for a in data["agents"]}
    places = {p["id"]: p.get("name") for p in data["locations"]}
    tick = data["tick"]
    seen = set()
    events = [
        e for e in snapshot.public_window(data)
        if isinstance(e.get("id"), str) and 0 < len(e["id"]) <= 320
        and type(e.get("tick_no")) is int and 0 <= e["tick_no"] <= tick
        and isinstance(e.get("event_type"), str)
        and isinstance(e.get("payload") or {}, dict)
    ]
    # Arrival is a world event without an actor. Only a matching departure identifies it.
    travelers = {}
    for event in events:
        if event["event_type"] == "move":
            trip = (event.get("payload") or {}).get("movement_id")
            if isinstance(trip, str) and trip:
                travelers.setdefault(trip, set()).add(event.get("actor_agent_id"))

    label = snapshot.public_label

    for event in reversed(events):
        kind = event["event_type"]
        actor = event.get("actor_agent_id")
        if event["id"] in seen:
            continue
        payload = event.get("payload") or {}
        summary = ""
        if kind in ("conversation_started", "conversation_joined", "speech"):
            field = "conversation_id"
        elif kind in ("move", "move_arrived"):
            field = "movement_id"
        elif kind in ("activity_started", "activity_completed"):
            field = "activity_id"
        elif kind in ("work", "rest", "move_rejected", "talk_rejected"):
            field = ""
        elif kind in SOCIETY_EVENTS:
            summary = society_summary(kind, payload)
            kind = kind.removeprefix("town_")
            field = f"{kind}_id"
        else:
            continue
        link = payload.get(field)
        if not field or not isinstance(link, str) or not 0 < len(link) <= 320:
            link = ""
        if summary and (not link or not link.isprintable()):
            continue
        if (
            kind == "move_arrived"
            and actor is None
            and len(travelers.get(link, ())) == 1
        ):
            actor = next(iter(travelers[link]))
        if summary and actor is None:
            actor = ""
        elif not isinstance(actor, str) or actor not in agents:
            continue
        seen.add(event["id"])
        conversation = field == "conversation_id"
        key = (field, link, "" if conversation else actor)
        outing = payload.get("outing_id")
        if (kind == "speech" and isinstance(outing, str) and 0 < len(outing) <= 320
                and outing.isprintable()):
            key = ("outing_id", outing, "")
        target = event.get("target_agent_id")
        place = event.get("location_id")
        name = event.get("location_name")
        if field == "movement_id" and payload.get("to_location_id") in places:
            place, name = payload["to_location_id"], payload.get("to_location_name")
        yield key, dict(
            id=event["id"],
            tick=event["tick_no"],
            event_type=kind,
            actor_id=actor,
            actor_name=label(event.get("actor_name") or agents.get(actor)) if actor else "",
            target_id=target if target in agents else "",
            target_name=label(event.get("target_name")) if target in agents else "",
            location_id=place if place in places else "",
            location_name=label(name or places[place]) if place in places else "",
            text=label(payload.get("message"), 160) if kind == "speech" else summary,
            conversation_id=link if conversation else "",
            **({"outing_id": outing} if key[0] == "outing_id" else {}),
        )


def timeline(data, events, previous):
    rows = {row["id"]: row for row in previous}
    minutes = data["run"].get("tick_minutes")
    for (field, link, _), row in events:
        trace = f"{field}:{link}" if link else ""
        if row["id"] in rows:
            if field == "outing_id" and rows[row["id"]].get("link") != trace:
                rows[row["id"]] = dict(rows[row["id"]], link=trace)
            continue
        stamp = ""
        if type(minutes) is int and minutes > 0 and isinstance(data.get("world_time"), str):
            try:
                now = datetime.fromisoformat(data["world_time"])
                time_at = now - timedelta(minutes=(data["tick"] - row["tick"]) * minutes)
                stamp = time_at.strftime("%Y-%m-%d %H:%M")
            except (ValueError, OverflowError):
                pass  # A missing or invalid clock still leaves the authoritative tick.
        rows[row["id"]] = dict(row, stamp=stamp, link=trace)
    return sorted(rows.values(), key=lambda row: row["tick"], reverse=True)[:128]


def story(data, previous=(), events=None):
    """Select one public, ongoing sequence. Never infer a reply from proximity alone."""
    agents = {a["id"] for a in data["agents"]}
    tick = data["tick"]
    groups = {}
    seen = set()
    for key, row in public_events(data) if events is None else events:
        seen.add(row["id"])
        # Ledgers and votes belong in the timeline without changing the camera subject.
        if key[1] and key[0] in ("movement_id", "conversation_id", "activity_id", "outing_id"):
            groups.setdefault(key, []).append(row)

    # A fresh message may arrive after earlier turns have left the bounded public event window.
    for row in previous:
        key = ("conversation_id", row.get("conversation_id"), "")
        if (
            key in groups and row["id"] not in seen and row["actor_id"] in agents
            and (not row["target_id"] or row["target_id"] in agents)
            and 0 < tick - row["tick"] <= 4
        ):
            groups[key].append(row)
    choices = []
    prior = {row["id"] for row in previous}
    continuing = previous[-1]["actor_id"] if previous else None
    subject = data.get("subject_agent_id")
    for key, rows in groups.items():
        # A turn's structural events can share the same timestamp as its dialogue.
        rows.sort(
            key=lambda r: (
                r["tick"],
                r["event_type"] in ("speech", "move_arrived", "activity_completed"),
            )
        )
        if rows[-1]["tick"] == tick:
            if key[0] == "outing_id":
                return rows[-4:]
            if len(rows) >= 2:
                choices.append(rows[-4:])
    return max(
        choices,
        default=[],
        key=lambda rows: (
            any(row["id"] in prior for row in rows),
            continuing is not None and rows[-1]["actor_id"] == continuing,
            any(subject in (row["actor_id"], row["target_id"]) for row in rows),
            rows[-1]["event_type"] == "speech",
            rows[-1]["tick"] - rows[0]["tick"],
            len(rows),
        ),
    )


class InitialFetchError(OSError):
    """A retryable HTTP failure before the first valid frame."""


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
            http.client.HTTPSConnection
            if url.scheme == "https"
            else http.client.HTTPConnection
        )
        self.world_headers = {}
        self.host = url.netloc
        self.local_world = url.hostname in {"127.0.0.1", "localhost", "::1"}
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
        self.pending_request_id = None
        self.recovering = False
        self.workbench = None
        self.read_history = None
        self.history_tick = None
        self.history_available = True

    def connect(self):
        """Retry only transport failures, before handing the first scene to UE."""
        for delay in (1, 2, 4, None):
            try:
                self.next_poll = 0
                self.poll()
                return
            except InitialFetchError:
                if delay is None:
                    raise
                self.event("live.retry", simulation_run_id=self.run, delay_s=delay)
                time.sleep(delay)

    def read_window(self, start, end, request_id):
        """Only the public projection is safe to replay. Keep history off the action path."""
        conn = self.connection(self.host, timeout=2)
        try:
            path = self.path.removesuffix("/world") + f"/events/public?since_tick={start}&through_tick={end}&limit=2000"
            conn.request("GET", path, headers={"X-Request-ID": request_id, **self.world_headers})
            response = conn.getresponse()
            if response.status == 404:
                self.history_available = False
                raise OSError("public window unavailable")
            if response.status != 200 or response.getheader("X-Request-ID") not in (None, request_id):
                raise OSError("invalid public window response")
            payload = response.read(8 * 1024 * 1024 + 1)
            if len(payload) > 8 * 1024 * 1024:
                raise ValueError("public window too large")
            window = json.loads(payload)
            rows = window["events"]
            if not isinstance(rows, list) or len(rows) > 2000 or type(window["truncated"]) is not bool:
                raise ValueError("invalid public window")
            if any(not isinstance(e, dict) or type(e.get("tick_no")) is not int
                   or not start <= e["tick_no"] <= end for e in rows):
                raise ValueError("invalid event tick")
            return snapshot.public_window({"recent_events": rows}), window["truncated"]
        finally:
            conn.close()

    def backfill(self, data, scene, request_id):
        end = scene["tick"]
        if self.last is None:
            self.history_tick = end
            return
        start = self.history_tick if self.history_tick is not None else self.last["tick"]
        if not self.history_available or (start == end and not self.failures):
            return
        fields = dict(simulation_run_id=self.run, request_id=request_id, since_tick=start, through_tick=end)
        try:
            rows, partial = self.read_window(start, end, request_id)
            if partial:
                self.event("live.history_truncated", **fields)
                # Retry the boundary tick inclusively. Only complete ticks advance the cursor.
                if not rows or rows[-1]["tick_no"] <= start:
                    return
            merged = dict(data, recent_events=snapshot.public_window(data) + list(reversed(rows)))
            before = {entry["id"] for entry in scene["timeline"]}
            events = list(public_events(merged))
            scene["timeline"] = timeline(merged, events, scene["timeline"])
            self.history_tick = rows[-1]["tick_no"] if partial else end
            self.event("live.history_read", **fields, events=len(rows),
                       added=sum(row["id"] not in before for row in scene["timeline"]))
        except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, AttributeError) as exc:
            self.event("live.history_failed", **fields, error_type=type(exc).__name__,
                       fallback=not self.history_available)

    def project(self, data):
        if not isinstance(data, dict) or data["run"]["id"] != self.run:
            raise ValueError("Run 不匹配")
        status, speed = data["run_status"], data["simulation_speed"]
        if (
            status
            not in ("created", "running", "paused", "stopped", "completed", "failed")
            or type(speed) not in (float, int)
            or not 0.25 <= speed <= 8
        ):
            raise ValueError("无效的运行状态或倍速")
        # Apply the visibility boundary before the resident card, animation and timeline diverge.
        data = dict(data, recent_events=snapshot.public_window(data))
        scene = snapshot.project(data, *self.assets, allow_empty=True)
        events = list(public_events(data))
        scene["story"] = story(data, self.last["story"] if self.last else (), events)
        scene["timeline"] = timeline(data, events, self.last["timeline"] if self.last else ())
        live_actions(scene, data, self.assets[2], events)
        if "demo_assets" in scene:
            snapshot.outdoor_actions(scene)
        cafe = next((p for p in data["locations"] if p["location_type"] == "cafe"), {})
        # Both residences have type "home". Only run-local IDs distinguish their circuits.
        scene["blackout_location_ids"] = sorted(
            p["id"] for p in data["locations"] if p.get("power_outage") is True
        )
        scene["cafe_blackout"] = cafe.get("power_outage") is True
        scene["cafe_closed"] = cafe.get("closed_by_director") is True
        if (
            len(scene["items"]) > 512
            or len(scene["roads"]) > 2048
            or scene["tick"] > 2147483647
        ):
            raise ValueError("超出 UE 场景限制")
        scene.update(status=status, speed=speed, live_version=1)
        if self.last:
            if scene["tick"] < self.last["tick"]:
                return None
            if scene["roads"] != self.last["roads"] or self.places(
                scene
            ) != self.places(self.last):
                raise ValueError("运行中路网或地点变化")
        return scene

    @staticmethod
    def places(scene):
        dynamic = {"name", "closed_by_director", "power_outage"}
        return {
            i["id"]: {k: v for k, v in i.items() if k not in dynamic}
            for i in scene["items"]
            if i["kind"] == "place"
        }

    def poll(self):
        now = time.monotonic()
        target = self.folder / "live.json"
        stale = self.folder / "stale"
        if target.exists():
            if self.sent is not None and now - self.sent > (
                120 if self.ready is None else 15
            ):
                self.event(
                    "live.ack_timeout",
                    simulation_run_id=self.run,
                    request_id=self.pending_request_id,
                    tick=self.last["tick"],
                    elapsed_ms=round((now - self.sent) * 1000),
                )
                raise RuntimeError("UE 未确认场景")
            return
        if self.pending_request_id:
            self.event(
                "live.acknowledged",
                simulation_run_id=self.run,
                request_id=self.pending_request_id,
                tick=self.last["tick"],
                elapsed_ms=round((now - self.sent) * 1000),
                recovered=self.recovering,
            )
            self.pending_request_id = None
            self.recovering = False
            if self.ready is None:
                self.ready = now
        if (
            self.ready is not None
            and self.duration
            and now - self.ready >= self.duration
        ):
            if self.failures:
                raise RuntimeError("Live 验收结束时仍断线")
            (self.folder / "stop").touch()
            return
        if now < self.next_poll:
            return
        self.next_poll = now + 1
        if self.workbench and self.ready is not None:
            self.workbench.consume()
        request_id = uuid.uuid4().hex
        fields = dict(simulation_run_id=self.run, request_id=request_id)
        conn = self.connection(self.host, timeout=3)
        stage = "request"
        try:
            conn.request("GET", self.path, headers={"X-Request-ID": request_id, **self.world_headers})
            # Local SQLite simulation can hold a world read for part of its 7 s tick.
            if self.local_world and conn.sock is not None:
                conn.sock.settimeout(7)
            response = conn.getresponse()
            fields["http_status"] = response.status
            echoed = response.getheader("X-Request-ID")
            if echoed is not None:
                fields["request_id_match"] = echoed == request_id
            if response.status >= 500 or response.status == 429:
                raise OSError(f"HTTP {response.status}")
            if response.status != 200:
                raise ValueError(f"HTTP {response.status}")
            stage = "decode"
            body = response.read(8 * 1024 * 1024 + 1)
            if len(body) > 8 * 1024 * 1024:
                raise ValueError("快照超过 8 MiB")
            data = json.loads(body)
            stage = "project"
            scene = self.project(data)
            if scene is None:
                self.event(
                    "live.outdated", **fields, last_received_tick=self.last["tick"]
                )
                raise OSError("过期帧")
        except (ValueError, TypeError, KeyError, AttributeError, IndexError) as exc:
            self.event("live.rejected", **fields, stage=stage, error_type=type(exc).__name__)
            raise
        except (OSError, http.client.HTTPException) as exc:
            if self.last is None:
                self.event("live.fetch_failed", **fields, stage=stage, error_type=type(exc).__name__)
                raise InitialFetchError(str(exc)) from exc
            self.failures += 1
            stale.touch()
            self.event(
                "live.disconnected",
                **fields,
                stage=stage,
                elapsed_ms=round((time.monotonic() - now) * 1000),
                consecutive_failures=self.failures,
                snapshot_age_ms=round((time.monotonic() - self.last_success) * 1000),
                reason=str(exc),
            )
            self.next_poll = time.monotonic() + min(8, 2 ** min(3, self.failures - 1))
            return
        finally:
            conn.close()
        self.backfill(data, scene, request_id)
        self.last_success = time.monotonic()
        if self.workbench:
            outage = self.workbench.observe(data, request_id)
            if outage and "player" in scene:
                scene["player"]["observed_outage"] = outage
        elif self.read_history:
            self.read_history(self, data)
        duplicate = scene == self.last and not self.failures
        recovering = bool(self.failures)
        self.event(
            "live.received",
            **fields,
            last_received_tick=scene["tick"],
            status=scene["status"],
            speed=scene["speed"],
            duplicate=duplicate,
            reconnect_count=self.reconnects + int(recovering),
            http_latency_ms=round((self.last_success - now) * 1000),
        )
        if duplicate:
            return
        temp = self.folder / "live.tmp"
        try:
            temp.write_text(
                json.dumps(dict(scene, request_id=request_id), allow_nan=False),
                encoding="utf-8",
            )
            temp.replace(target)
            stale.unlink(missing_ok=True)
        except (ValueError, OSError) as exc:
            self.event("live.publish_failed", **fields, error_type=type(exc).__name__)
            raise
        self.sent = time.monotonic()
        self.pending_request_id = request_id
        self.recovering = recovering
        self.reconnects += int(recovering)
        self.last = scene
        self.failures = 0
        self.event(
            "live.published",
            **fields,
            tick=scene["tick"],
            residents={
                item["id"]: {
                    key: item[key] for key in ("intent", "interaction_id", "location_id")
                }
                for item in scene["items"]
                if item["kind"] == "agent"
            },
        )
