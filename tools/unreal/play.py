"""Launch the local UE editor game with an isolated persistent town and role leases."""

import argparse
import asyncio
import json
import math
import os
import sys
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from types import SimpleNamespace
import tempfile
import time
from uuid import uuid4

import httpx
import hud_video
import live_demo
import ue
from live import Live
from workbench import Workbench

ROLES = {1: "observer", 2: "truman", 3: "director", 4: "resident"}


def choice(text, saves):
    slot, size, role = map(int, text.split())
    if not -1 <= slot < len(saves) or size not in (6, 12, 30) or role not in ROLES:
        raise ValueError("Invalid world selection")
    return (None if slot == -1 else saves[slot]["id"]), size, role


def command(role, text, places, peer=None, notes=()):
    if role == 3:
        parts = text.split()
        controls = {"260": "clear", "261": "cloudy", "262": "rain", "263": "restock"}
        if len(parts) == 2 and parts[0].isdecimal() and parts[1] in controls:
            return "environment", dict(tick=int(parts[0]), action=controls[parts[1]])
    if role in (2, 4):
        fields = text.strip().split(maxsplit=3)
        if len(fields) == 4 and fields[0].isdecimal() and fields[2] == peer and peer:
            stamp, key, who, body = fields
            if key == "82" and len(body) <= 120 and body.isprintable():
                return "actions", dict(
                    tick=int(stamp), action="talk", agent_id=who, text=body
                )
            if key == "67" and body in notes:
                return "actions", dict(
                    tick=int(stamp), action="ask", agent_id=who, clue_id=body
                )
            if key == "77" and body in notes:
                return "actions", dict(
                    tick=int(stamp), action="share", agent_id=who, clue_id=body
                )
        if (
            len(fields) == 3
            and fields[0].isdecimal()
            and fields[1] == "94"
            and peer
            and fields[2] == peer
        ):
            return "actions", dict(tick=int(fields[0]), action="gift", agent_id=peer)
        local = {"76": "buy", "90": "take", "91": "use", "92": "sit", "93": "brew"}
        if len(fields) == 2 and fields[0].isdecimal() and fields[1] in local:
            return "actions", dict(tick=int(fields[0]), action=local[fields[1]])
    tick, key, *targets = text.split()
    if len(targets) > 1 or not tick.isdecimal():
        raise ValueError("Invalid action")
    if role in (2, 4) and key == "66" and not targets:
        return "actions", dict(tick=int(tick), action="investigate")
    if role in (2, 4) and key == "67" and peer and targets == [peer]:
        return "actions", dict(tick=int(tick), action="ask", agent_id=peer)
    if role in (2, 4) and key in ("64", "65"):
        return "actions", dict(tick=int(tick), action="rest" if key == "64" else "work")
    if len(targets) != 1 or targets[0] not in places:
        raise ValueError("Unknown place")
    if role in (2, 4) and key == "63":
        return "actions", dict(tick=int(tick), action="move", location_id=targets[0])
    if role == 3 and key in ("63", "64"):
        return "interventions", dict(
            event_type="shutdown" if key == "63" else "power_outage",
            location_id=targets[0],
            duration_ticks=3,
        )
    raise ValueError("Unsupported action")


def visible_world(data, view, role):
    if view["role"] != ROLES[role] or view["tick"] != data["tick"]:
        raise OSError("Role view changed during refresh")
    visible = {row["id"] for row in view["agents"]}
    people = [row for row in data["agents"] if row["id"] in visible]
    if role in (2, 4):
        if not any(row["id"] == view["agent_id"] for row in people):
            raise ValueError("Missing player")
        data = dict(data, recent_events=[], town_society=None)
    return dict(data, agents=people)


ROOMS = {
    "apartment": "Home",
    "bachelor-apt": "Flat",
    "cafe": "Cafe",
    "office": "Office",
    "mall": "Mall",
    "hospital": "Clinic",
}


def player_frame(data, view, role):
    people = data.get("agents", [])
    roster = [
        dict(id=a["id"], name=a.get("name") or a["config_id"])
        for a in people
        if a.get("id") and a.get("config_id") and a["config_id"] != "truman"
    ]
    hero = next((a for a in people if a.get("config_id") == "truman"), {})
    site = hero.get("current_location_id") or ""
    active = role in (2, 4)
    peers = []
    profile = {}
    notes = []
    own = {}
    if active:
        own = next(a for a in view["agents"] if a["id"] == view["agent_id"])
        site = own.get("location_id") or ""
        near = view.get("nearby_ids")
        peers = [
            dict(id=a["id"], name=a.get("name") or "居民")
            for a in view["agents"]
            if site
            and a["id"] != own["id"]
            and a.get("location_id") == site
            and (near is None or a["id"] in near)
        ]
        profile = view.get("profile") or {}
        notes = view.get("clues", [])
    peer = peers[0] if peers else {}
    note = notes[0] if notes else {}
    wallet = profile.get("cash")
    shop = next(
        (
            p["id"]
            for p in data.get("locations", [])
            if p.get("location_type") == "cafe"
        ),
        "",
    )
    agent = next((a for a in people if a.get("id") == own.get("id")), {})
    moving = bool(agent.get("movement"))

    def note_label(n):
        source = "亲历" if n.get("source") == "direct" else "转述"
        links = len(n.get("related_ids") or [])
        suffix = f" · 关联 {links} 条" if links else ""
        return f"第{n.get('tick', '?')}步 · {source}{suffix}  {n.get('detail', '')}"

    return dict(
        role=role,
        site=site,
        id=own.get("id", ""),
        roster=roster,
        weather=view.get("weather", "clear"),
        history=(view.get("history") or [])[-40:] if active else [],
        relations=view.get("relations") or [] if active else [],
        inventory=view.get("inventory") or [] if active else [],
        peers=peers,
        peer=peer.get("id", ""),
        peer_name=peer.get("name", ""),
        feedback=(view.get("feedback") or "") if active else "",
        count=len(notes),
        title=note.get("title", ""),
        detail=note.get("detail", ""),
        notes=[
            dict(
                id=n.get("id", ""),
                name=note_label(n),
            )
            for n in notes
        ],
        pending=bool(view.get("pending")),
        reply=(view.get("reply") or "") if active else "",
        name=profile.get("name") or own.get("name") or "",
        job=profile.get("job") or "",
        balance=f"¥ {wallet / 100:.2f}" if type(wallet) is int else "—",
        plan=(profile.get("schedule") or "")
        .replace("commute", "通勤")
        .replace("work", "工作")
        .replace("socialize", "社交"),
        shop=shop,
        room=next(
            (
                room
                for key, room in ROOMS.items()
                if site == key or site.endswith("-" + key)
            ),
            "",
        ),
        energy=profile.get("energy", -1),
        hunger=profile.get("hunger", -1),
        social=profile.get("social", -1),
        paused=data.get("run_status") == "paused",
        onsite=bool(view.get("can_investigate")),
        transit=moving,
        entered=False,
    )


def walk_request(line, player):
    actor, stamp, x, y = line.split()
    xyz = [float(y) / 100, 0.0, -float(x) / 100]
    if (
        not actor
        or actor != player["id"]
        or not stamp.isdecimal()
        or not all(math.isfinite(v) for v in xyz)
    ):
        raise ValueError("Invalid movement")
    return dict(tick=int(stamp), position_meters=xyz)


def lease_request(request, path, **kwargs):
    # A tick can hold the non-blocking world lock while a player changes perspective.
    for delay in (0.1, 0.2, 0.4, 0.8, 1, 1, 1, 1, 0):
        response = request(path, **kwargs)
        if (
            not delay
            or response.status_code != 409
            or "RUN_TICK_IN_PROGRESS" not in response.text
        ):
            return response.raise_for_status()
        time.sleep(delay)


class PlayerBridge(Live):
    def __init__(
        self,
        *args,
        client,
        role,
        admin,
        start=None,
        grant=None,
        clock=None,
        guide=False,
        remember=None,
        model_check=False,
    ):
        super().__init__(*args)
        self.remember = remember
        self.model_check = model_check
        if guide:
            (self.folder / "guide.txt").touch()
        self.clock = clock
        self.inside = ""
        self.start = start
        self.grant = grant
        self.client, self.role = client, role
        self.world_headers = admin
        self.pending_orders = {}
        self.talk = None
        self.sync_director()
        self.renew = time.monotonic() + 18
        self.place_ids = set()
        self.queued_at = None

    def sync_director(self):
        self.talk = None
        self.workbench = None
        self.history_tick = None
        for name in (
            "director.enabled",
            "director.json",
            "director_result.json",
            "director_history.json",
        ):
            (self.folder / name).unlink(missing_ok=True)
        if self.role == 3:
            self.workbench = Workbench(
                self, self.world_headers.get("X-Demo-Admin-Password")
            )
            self.workbench.pending = self.pending_orders

    def matched_reply(self, frame):
        if not self.talk:
            return None
        key, tick, peer, words = self.talk
        for row in frame["history"]:
            if not (row["tick"] > tick and row["agent_id"] == peer
                    and row["text"] == words and row["reply"]):
                continue
            if self.model_check:
                from app.cognition import town_ai

                brain = town_ai.get()
                if brain is None or brain.last_dialogue != (words, row["reply"]):
                    raise RuntimeError("Player reply did not match model output")
                self.event("play.model_reply", request_id=key, tick=row["tick"])
            self.talk = None
            return key
        return None

    def receipt(self, message):
        tmp = self.folder / "receipt.tmp"
        tmp.write_text(message, encoding="utf8")
        tmp.replace(self.folder / "receipt.txt")

    def backfill(self, data, scene, request_id):
        if self.role == 3:
            super().backfill(data, scene, request_id)

    def project(self, data):
        view = self.client.get("view").raise_for_status().json()
        self.place_ids = {p["id"] for p in view["locations"]}
        scene = super().project(visible_world(data, view, self.role))
        if scene:
            scene["player"] = player_frame(data, view, self.role)
            frame = scene["player"]
            if self.inside != frame["site"] or frame["transit"] or not frame["onsite"]:
                self.inside = ""
            frame["entered"] = bool(self.inside)
            if self.role in (2, 4):
                own = next(a for a in view["agents"] if a["id"] == frame["id"])
                for item in scene["items"]:
                    if item["kind"] != "agent":
                        continue
                    if item["id"] == frame["id"]:
                        frame["transit"] = item["action"] == "walk" and bool(
                            item.get("intent") == "move"
                        )
                        if own.get("position_meters"):
                            item["position"] = ue.snapshot.centimeters(
                                own["position_meters"]
                            )
                        item.update(location_id=self.inside, offset=0)
                    elif item["id"] == frame["peer"] and item["action"] != "walk":
                        item.update(location_id=self.inside, offset=-140)

            if not self.last or self.last["player"] != scene["player"]:
                self.event(
                    "play.view",
                    role=ROLES[self.role],
                    tick=scene["tick"],
                    clues=scene["player"]["count"],
                    visible=len(view["agents"]),
                    onsite=frame["onsite"],
                    entered=frame["entered"],
                    replied=bool(frame["reply"]),
                    reply_to=self.matched_reply(frame),
                    purchased=frame["feedback"].startswith("已购买咖啡"),
                    linked=any(n.get("related_ids") for n in view.get("clues", [])),
                    profile=bool(frame["name"]),
                    turns=len(frame["history"]),
                    items=len(frame["inventory"]),
                    agreed=frame["reply"].startswith("约好了"),
                    sky=frame["weather"],
                    brewed="手冲咖啡" in frame["inventory"],
                    seated=frame["feedback"].startswith("坐下"),
                    consumed=frame["feedback"].startswith("已享用"),
                    relationships=len(frame["relations"]),
                    paused=frame["paused"],
                )
        if scene and self.queued_at is not None and scene["tick"] > self.queued_at:
            if not scene["player"]["pending"] and not (self.folder / "receipt.txt").exists():
                self.receipt("世界已推进，可继续操作")
            self.queued_at = None
        return scene

    def change_role(self, role, who=None):
        if not self.grant or role not in ROLES or (role == self.role and role != 4):
            raise ValueError("Invalid local role selection")
        # Only the local solo host issues a replacement lease. UE never receives either token.
        if role == 4 and (
            not who or who not in {p["id"] for p in self.last["player"]["roster"]}
        ):
            raise ValueError("Unknown resident")
        grant = self.grant(role, who) if role == 4 else self.grant(role)
        bearer = {"Authorization": "Bearer " + grant["token"]}
        try:
            lease_request(self.client.delete, "sessions/current")
        except httpx.HTTPError:
            lease_request(self.client.delete, "sessions/current", headers=bearer)
            raise
        self.client.headers.update(bearer)
        self.role = role
        self.sync_director()
        self.inside = ""
        self.queued_at = None
        self.renew = time.monotonic() + 18
        self.next_poll = 0
        self.last.update(story=[], timeline=[])
        self.event("play.switch", role=ROLES[role])
        if self.remember:
            self.remember(role, who)

    def controls(self):
        player = self.last["player"]
        for name in ("pause", "door", "position"):
            path = self.folder / (name + ".txt")
            if not path.is_file():
                continue
            read = path.with_suffix(".read")
            claimed = False
            try:
                try:
                    path.replace(read)
                except (FileNotFoundError, PermissionError):
                    # UE may be replacing the file or still hold its handle on Windows.
                    continue
                claimed = True
                line = read.read_text(encoding="utf8").strip()
                if name == "pause":
                    if line not in ("pause", "resume") or not self.clock:
                        raise ValueError("Unknown clock command")
                    self.clock(line)
                    self.event("play.clock", state=line)
                elif name == "door":
                    if self.role not in (2, 4):
                        raise ValueError("No avatar")
                    if line == "exit":
                        self.inside = ""
                    elif (
                        line
                        and line == player["site"]
                        and player["room"]
                        and player["onsite"]
                        and not player["transit"]
                    ):
                        self.inside = line
                    else:
                        raise ValueError("Not at entrance")
                    self.event("play.door", entered=bool(self.inside))
                else:
                    if self.role not in (2, 4) or self.inside or player["paused"]:
                        continue
                    payload = walk_request(line, player)
                    response = self.submit_position(player["id"], payload)
                    self.event(
                        "play.walk",
                        http_status=response.status_code,
                        tick=payload["tick"],
                    )
                    if response.is_error:
                        self.receipt("位置已变化，请等待同步")
                self.next_poll = 0
            except (ValueError, httpx.HTTPError, OSError) as exc:
                self.event(
                    "play.control_failed", control=name, error_type=type(exc).__name__
                )
                self.receipt("操作未生效，请检查当前状态")
            finally:
                if claimed:
                    read.unlink(missing_ok=True)

    @staticmethod
    def action_feedback(response, payload):
        if response.is_success:
            return "已排队，等待世界推进"
        # The HUD releases the local input latch on 未接受 / 失败.
        if "NOT_ON_SITE" in response.text:
            return (
                "未接受 · 对方已走远或正在移动，靠近后再试"
                if payload.get("agent_id")
                else "未接受 · 请先抵达现场"
            )
        if "ACTION_CONFLICT" in response.text:
            return "未接受 · 时间已推进或本步已有行动，请核对记录后再试"
        if response.status_code in (401, 403):
            return "未接受 · 当前身份不可用，请重新选择角色"
        if response.status_code == 422:
            return (
                "未接受 · 请检查交谈内容和目标"
                if payload.get("action") == "talk"
                else "未接受 · 请重新选择行动"
            )
        return "请求未接受，请刷新后重试"

    def submit_position(self, actor, payload):
        # Only a tick lock is transient. Never transfer a step to another avatar.
        try:
            return lease_request(self.client.post, "position", json=payload)
        except httpx.HTTPStatusError as exc:
            response = exc.response
        if response.status_code == 409 and "POSITION_CONFLICT" in response.text:
            view = self.client.get("view").raise_for_status().json()
            if view["agent_id"] == actor and view["tick"] == payload["tick"] + 1:
                payload["tick"] = view["tick"]
                return self.client.post("position", json=payload)
        return response

    def submit_action(self, endpoint, payload):
        response = self.client.post(endpoint, json=payload)
        # Only setting weather is idempotent across a tick boundary.
        if (
            endpoint == "environment"
            and payload["action"] in ("clear", "cloudy", "rain")
            and response.status_code == 409
            and "ACTION_CONFLICT" in response.text
        ):
            tick = self.client.get("view").raise_for_status().json()["tick"]
            if tick == payload["tick"] + 1:
                self.event("play.weather_retry", tick=tick, action=payload["action"])
                return self.client.post(endpoint, json=dict(payload, tick=tick))
        return response

    def poll(self):
        if time.monotonic() >= self.renew:
            response = self.client.post("heartbeat")
            if response.status_code != 409:
                response.raise_for_status()
                self.renew = time.monotonic() + 18
            else:
                self.renew = time.monotonic() + 1
        if self.ready is not None and self.last and "player" in self.last:
            self.controls()
        action = self.folder / "action.txt"
        if self.ready is not None and action.is_file():
            try:
                text = action.read_text(encoding="utf8")
                fields = text.split()
                if len(fields) == 3 and fields[1] == "74":
                    self.change_role(4, fields[2])
                    action.unlink()
                    return
                if len(fields) == 2 and fields[1] in ("71", "72", "73"):
                    self.change_role(int(fields[1]) - 70)
                    action.unlink()
                    return
                player = self.last["player"]
                allowed = {a["id"] for a in player["peers"]}
                peer = fields[2] if len(fields) > 2 and fields[2] in allowed else None
                if (
                    len(fields) >= 3
                    and fields[1] in ("67", "77", "82", "94")
                    and not peer
                ):
                    raise ValueError("peer_left")
                endpoint, payload = command(
                    self.role,
                    text,
                    self.place_ids,
                    peer,
                    {n["id"] for n in player["notes"]},
                )
                key = uuid4().hex
                if endpoint == "interventions":
                    response = self.client.post(endpoint, json=payload, headers={"X-Request-ID": key})
                else:
                    response = self.submit_action(endpoint, payload)
                if (
                    response.status_code == 409
                    and "RUN_TICK_IN_PROGRESS" in response.text
                ):
                    # The server never queued this action. Keep its original tick for revalidation.
                    self.next_poll = 0
                    super().poll()
                    return
                if response.is_success:
                    self.queued_at = payload.get("tick", self.last["tick"])
                    self.next_poll = 0
                message = self.action_feedback(response, payload)
                if payload.get("action") == "talk":
                    self.talk = (key, payload["tick"], peer, payload["text"]) if response.is_success else None
                if endpoint == "interventions":
                    order = dict(request_id=key, simulation_run_id=self.run,
                                 submitted_tick=self.last["tick"], **payload)
                    status, code = "rejected", "denied"
                    if response.is_success:
                        result = response.json()
                        if not isinstance(result, dict):
                            raise ValueError("invalid_receipt")
                        status, code = self.workbench.confirm(payload["event_type"], result, order)
                        if status == "accepted":
                            self.pending_orders[key] = order
                            title = next((p.get("name") for p in self.last["items"]
                                          if p["id"] == payload["location_id"]), None)
                            kind = "停电" if payload["event_type"] == "power_outage" else "停业"
                            message = f"已排队 · {title or '所选地点'} · {kind} 3 步"
                        else:
                            message = "回执获取失败 · 请核对干预记录"
                    self.event("director.receipt", **order, status=status, code=code)
                if endpoint == "environment":
                    self.queued_at = None
                    message = (
                        "已更新环境"
                        if response.is_success
                        else "今日已补给或尚未取样"
                        if "RESTOCK_UNAVAILABLE" in response.text
                        else "请刷新后重试"
                    )
                self.event(
                    "play.environment" if endpoint == "environment" else "play.action",
                    role=ROLES[self.role],
                    endpoint=endpoint,
                    request_id=key,
                    location_id=payload.get("location_id"),
                    submitted_tick=payload.get("tick", self.last.get("tick")),
                    action=payload.get("action") or payload.get("event_type"),
                    http_status=response.status_code,
                )
            except (ValueError, httpx.HTTPError) as exc:
                self.event(
                    "play.rejected",
                    error_type=type(exc).__name__,
                    http_status=getattr(
                        getattr(exc, "response", None), "status_code", None
                    ),
                )
                if isinstance(exc, httpx.HTTPError):
                    message = "回执获取失败 · 请先核对记录，避免重复提交"
                elif exc.args == ("peer_left",):
                    message = "未接受 · 对方已离开，请靠近后重新选择"
                else:
                    message = "提交失败，请检查目标或输入内容"
            action.unlink()
            self.receipt(message)
        super().poll()
        if self.start and self.ready is not None:
            self.start()
            self.start = None


def showcase_metrics(records):
    waits = {}
    last_time = None
    longest = 0.0
    wall_times = []
    for row in records:
        code = row.get("code")
        if code not in ("TW_YIELD", "TW_AGENT_REMOVED", "TW_HUD_RECORD_DONE", "TW_TOUR_STEP"):
            continue
        if row.get("engine_time"):
            last_time = datetime.strptime(row["engine_time"], "%Y.%m.%d-%H.%M.%S:%f")
        actor = row.get("agent_id")
        if not actor:
            continue
        if code == "TW_AGENT_REMOVED":
            waits.pop(actor, None)
        elif row.get("waiting") == 1:
            waits[actor] = last_time
        elif row.get("waiting") == 0:
            waits.pop(actor, None)
            longest = max(longest, row.get("seconds", 0))
            if "wall_s" in row:
                wall_times.append(row["wall_s"])
    open_times = [(last_time - start).total_seconds() for start in waits.values() if start and last_time]
    capture = next((r for r in reversed(records) if r.get("code") == "TW_HUD_RECORD_DONE"), {})
    return dict(
        still_waiting=len(waits), longest_sim_wait_s=longest,
        longest_open_wait_s=max(open_times, default=None),
        longest_finished_wait_s=max(wall_times, default=None),
        waits_over_2s=sum(t > 2 for t in wall_times) if wall_times else None,
        **{k: capture.get(k) for k in ("game_fps", "capture_fps", "over_50ms", "worst_ms", "dropped")},
    )


def verify_guide(records, model_check=False):
    switches = [r["role"] for r in records if r["event"] == "play.switch"]
    if switches != ["director", "truman", "resident", "director"]:
        raise RuntimeError(f"Guide identity sequence incomplete: {switches}")
    steps = [r for r in records if (r.get("code") or "").startswith("TW_GUIDE_")]
    if ([r["code"] for r in steps] != ["TW_GUIDE_OUTAGE", "TW_GUIDE_RESTORED", "TW_GUIDE_OK"]
            or steps[0]["tick"] >= steps[1]["tick"]):
        raise RuntimeError("Missing outage, recovery or workbench confirmation")
    receipts = {r["request_id"]: r["location_id"] for r in records
                if r["event"] == "director.receipt" and r.get("event_type") == "power_outage"
                and r.get("status") == "accepted"}
    frames = {r["frame_id"] for r in records if r["event"] == "director.observed"
              and r.get("event_type") == "power_outage" and r.get("location_id")
              and receipts.get(r["request_id"]) == r["location_id"]}
    if not any(r["event"] == "live.acknowledged" and r.get("request_id") in frames for r in records):
        raise RuntimeError("Missing client acknowledgement for the selected place")
    talks = set()
    for row in records[records.index(steps[1]) + 1:]:
        if row["event"] == "play.switch" and row["role"] == "resident":
            break
        if row.get("role") != "truman":
            continue
        if row["event"] == "play.action" and row.get("action") == "talk" and row.get("http_status") == 200:
            talks.add(row["request_id"])
        elif row["event"] == "play.view" and row.get("reply_to") in talks:
            if model_check and not any(r["event"] == "play.model_reply"
                                       and r.get("request_id") == row["reply_to"] for r in records):
                raise RuntimeError("Missing model reply proof")
            return
    raise RuntimeError("Missing post-recovery reply")


def verify_retry(records):
    talks = [r for r in records if r["event"] == "play.action" and r.get("action") == "talk"]
    if [r["http_status"] for r in talks] != [200, 409, 200]:
        raise RuntimeError("Expected an accepted conversation, stale rejection and manual retry")
    ids = [r["request_id"] for r in talks]
    replies = [r["reply_to"] for r in records if r["event"] == "play.view" and r.get("reply_to")]
    markers = [r.get("code") for r in records if r.get("code") in ("TW_RETRY_DRAFT", "TW_RETRY_OK")]
    if (len(set(ids)) != 3 or replies != [ids[0], ids[2]]
            or markers != ["TW_RETRY_DRAFT", "TW_RETRY_OK"]
            or talks[1]["submitted_tick"] >= talks[2]["submitted_tick"]):
        raise RuntimeError("Missing peer-private draft or fresh retry reply")


def verify_showcase(records):
    talks = set()
    for row in records:
        if row["event"] == "play.action" and row.get("action") == "talk":
            talks.add(row.get("request_id"))
        elif row["event"] == "play.view" and row.get("reply_to"):
            talks.discard(row["reply_to"])
    if talks:
        raise RuntimeError("Missing matched conversation reply")
    switches = [r["role"] for r in records if r["event"] == "play.switch"]
    actions = [r["http_status"] for r in records if r["event"] == "play.action"]
    found = any(r["event"] == "play.view" and r.get("clues", 0) > 0 for r in records)
    views = [r for r in records if r["event"] == "play.view"]
    kinds = [r.get("action") for r in records if r["event"] == "play.action"]
    resident = [r for r in views if r.get("role") == "resident"]
    walks = [r["http_status"] for r in records if r["event"] == "play.walk"]
    complete = (
        kinds[:12]
        == [
            "power_outage",
            "investigate",
            "ask",
            "talk",
            "share",
            "talk",
            "talk",
            "move",
            "take",
            "brew",
            "sit",
            "use",
        ]
        and kinds[12:]
        and all(k == "buy" for k in kinds[12:])
        and any(r.get("agreed") for r in views)
        and any(r.get("sky") == "rain" for r in views)
        and any(r.get("turns", 0) >= 3 and r.get("relationships", 0) > 0 for r in views)
        and all(
            any(r.get(k) for r in resident) for k in ("brewed", "seated", "consumed")
        )
        and any(
            r["event"] == "director.receipt"
            and r.get("status") == "accepted"
            and r.get("event_type") == "speed"
            for r in records
        )
        and all(
            not (r.get("turns") or r.get("items") or r.get("relationships"))
            for r in views
            if r.get("role") in ("director", "observer")
        )
        and any(r.get("linked") and r.get("replied") for r in views)
        and any(r.get("clues") and r.get("profile") for r in resident)
        and any(r.get("entered") and r.get("purchased") for r in resident)
        and bool(walks)
        and all(status == 200 for status in walks)
        and any(r.get("role") == "truman" and r.get("onsite") is False for r in views)
        and not any(
            r["event"] in ("play.control_failed", "play.rejected") for r in records
        )
        and [r["state"] for r in records if r["event"] == "play.clock"]
        == ["pause", "resume"]
        and [r["entered"] for r in records if r["event"] == "play.door"]
        == [True, False]
    )
    positions = [
        r["position"]
        for r in records
        if r.get("code") in ("TW_PLAYER_WALK", "TW_PLAYER_STOP") and "position" in r
    ]
    walked = len(positions) > 1 and any(
        abs(x - y) > 50 for x, y in zip(positions[0], positions[1])
    )
    if (
        switches != ["truman", "resident", "observer", "director"]
        or not complete
        or any(code != 200 for code in actions)
        or not found
        or not walked
    ):
        raise RuntimeError(
            f"Incomplete showcase {switches=} {actions=} {kinds=} {complete=} {found=} {walked=}"
        )


def stage(name, **opts):
    ue.RUN = ue.OUT / "runs" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S-%fZ")
    ue.RUN.mkdir(parents=True)
    ue.CURRENT = name
    print(ue.RUN, flush=True)
    ue.event("run.start", command=name)
    if name == "snapshot":
        (ue.RUN / "slots.txt").write_text("\n".join(opts["slots"]), encoding="utf8")
    try:
        ue.step(
            name,
            ue.engine_root() / "Engine",
            opts=SimpleNamespace(studio_cast=True, film=False, **opts),
        )
        if opts.get("benchmark") and os.getenv("INSIGHTS") == "1":
            trace = ue.RUN / "town.utrace"
            if not trace.is_file() or not trace.stat().st_size:
                raise RuntimeError(f"Missing Unreal Insights trace: {trace}")
        if opts.get("showcase") and not opts.get("benchmark"):
            movie = ue.RUN / "HUD.mp4"
            if not movie.is_file() or not movie.stat().st_size:
                raise RuntimeError(f"Missing HUD recording: {movie}")
    except Exception:
        ue.event("run.end", ok=False)
        raise
    ue.event("run.end", ok=True)
    return ue.RUN


def load_resume(path, saves):
    try:
        row = json.loads(path.read_text(encoding="utf8"))
        run, role, who = row["run"], row["role"], row["resident"]
        if (
            type(role) is int
            and role in ROLES
            and any(s["id"] == run for s in saves)
            and (role != 4 or isinstance(who, str) and who)
        ):
            return run, 6, role, who
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return None


def slot_labels(saves):
    return [
        f"{s['name']}   ·   {s['agent_count']} 人   ·   第 {s['current_tick']} 步"
        for s in saves
    ]


def menu(saves, check=False, showcase=False):
    folder = stage("snapshot", menu=True, check=check, slots=slot_labels(saves), showcase=showcase)
    if check:
        for name in ("Title", "Population", "Roles", "Continue"):
            ue.check_png(folder / f"{name}.png")
        return
    return menu_choice(folder, saves, showcase)


def menu_choice(folder, saves, showcase=False):
    path = folder / "choice.txt"
    if showcase and not path.exists():
        raise RuntimeError("Showcase did not enter the town")
    if path.exists():
        action = path.read_text(encoding="utf8").strip()
        if action in ("guide", "resume", "manage", "story") or action.startswith(
            "display "
        ):
            return action
        return choice(action, saves)


def game(api, password, check=False, showcase=False, initial=None, check_seconds=38, benchmark=False, retry_check=False, save_dir=None, model_check=False):
    admin = {"X-Demo-Admin-Password": password}
    with httpx.Client(
        base_url=api + "/runs/", headers=admin, trust_env=False, timeout=60
    ) as host:
        while True:
            runs = host.get(api + "/runs").raise_for_status().json()
            saves = [r for r in runs if r["status"] in ("running", "paused", "created")]
            saves.sort(key=lambda r: r["created_at"] or "", reverse=True)
            if isinstance(initial, tuple) and initial[0] and not any(
                row["id"] == initial[0] for row in saves
            ):
                raise RuntimeError("Selected world is no longer available")
            selected = initial or (
                (None, 30, 2) if check else menu(saves, showcase=showcase)
            )
            initial = None
            if showcase and not benchmark:
                menu_id = ue.RUN.name
            if not selected:
                return
            guide = selected == "guide"
            who = None
            preview = os.environ.get("TW_PREVIEW")
            resume = Path(save_dir or os.getenv("TW_PLAYTEST_DIR") or ue.OUT.parent) / "last-world.json"
            if guide:
                run, size, role = None, 30 if save_dir else 12, 1
            elif selected == "resume":
                if not saves:
                    continue
                run, size, role, who = load_resume(resume, saves) or (
                    saves[0]["id"],
                    6,
                    1,
                    None,
                )
            elif isinstance(selected, str):
                if preview:
                    (Path(preview) / "request").write_text(selected, encoding="ascii")
                    return
                continue
            else:
                run, size, role = selected

            def remember(identity, resident=None):
                if check or showcase or os.getenv("TW_PLAYTEST_DIR"):
                    return
                tmp = resume.with_suffix(".tmp")
                tmp.write_text(
                    json.dumps(dict(run=run, role=identity, resident=resident)),
                    encoding="utf8",
                )
                tmp.replace(resume)

            if run is None:
                body = dict(
                    name=datetime.now().strftime("海湾 %m/%d %H:%M"),
                    scenario_type="narrative_world",
                    auto_start=False,
                    ordinary_residents=size - 6,
                )
                run = (
                    host.post(api + "/runs", json=body).raise_for_status().json()["id"]
                )

            def authorize(identity, who=None):
                return lease_request(
                    host.post,
                    f"{run}/play/sessions",
                    json={
                        "role": ROLES[identity],
                        **({"agent_id": who} if who else {}),
                    },
                ).json()

            identity = 1 if role == 4 and not who else role
            try:
                grant = authorize(identity, who)
            except httpx.HTTPStatusError as exc:
                if not who or exc.response.status_code not in (404, 409, 422):
                    raise
                identity, who = 1, None
                grant = authorize(identity)
            remember(identity, who)
            with httpx.Client(
                base_url=f"{api}/runs/{run}/play/",
                trust_env=False,
                timeout=60 if save_dir else 15,
                headers={"Authorization": "Bearer " + grant["token"]},
            ) as client:
                try:
                    bridge = partial(
                        PlayerBridge,
                        client=client,
                        role=identity,
                        guide=guide,
                        model_check=model_check,
                        remember=remember,
                        admin=admin,
                        clock=lambda op: lease_request(host.post, f"{run}/{op}"),
                        grant=authorize,
                        start=lambda: host.post(f"{run}/resume").raise_for_status(),
                    )
                    folder = stage(
                        "live",
                        api=api,
                        run_id=run,
                        role=1 if who else role,
                        bridge=bridge,
                        duration=check_seconds if check else 0,
                        showcase=showcase,
                        benchmark=benchmark,
                        retry_check=retry_check,
                        guide_check=check and guide,
                        model_check=model_check,
                    )
                    if check or showcase:
                        records = [
                            json.loads(line)
                            for line in (folder / "events.jsonl")
                            .read_text(encoding="utf8")
                            .splitlines()
                        ]
                        if check and guide:
                            verify_guide(records, model_check)
                            print("Guide verified: outage -> recovery -> reply -> workbench", flush=True)
                        if retry_check:
                            verify_retry(records)
                            print("Retry verified: 200 -> 409 -> 200", flush=True)
                        if showcase:
                            metrics = showcase_metrics(records)
                            if benchmark:
                                from recording import engine_metrics

                                engine = engine_metrics(folder, "live.log")
                                if not engine:
                                    raise RuntimeError("Missing UE frame times")
                                metrics.update(game_fps=engine["fps"], engine=engine)
                            ue.event("play.metrics", **metrics)
                            print(json.dumps(metrics), flush=True)
                            verify_showcase(records)
                        accepted = any(
                            r["event"] == "play.action" and r.get("http_status") == 200
                            for r in records
                        )
                        advanced = any(
                            r.get("code") == "TW_LIVE_APPLIED" and r.get("tick", 0) > 0
                            for r in records
                        )
                        if not accepted or not advanced:
                            raise RuntimeError(
                                "Missing action acknowledgement or simulation progress"
                            )
                finally:
                    try:
                        lease_request(host.post, f"{run}/pause")
                    finally:
                        lease_request(client.delete, "sessions/current")
            if showcase and not benchmark:
                hud_video.join(menu_id, folder.name)
            if check or showcase or not (folder / "return.txt").is_file():
                return


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", choices=("menu", "live", "showcase", "benchmark", "retry", "guide"))
    parser.add_argument("--ai-mode", choices=("offline", "hybrid", "full"), default="offline")
    parser.add_argument("--trial")
    parser.add_argument("--population", choices=(6, 12, 30), type=int)
    parser.add_argument("--role", choices=ROLES.values())
    args = parser.parse_args()
    trial = None
    if args.trial or args.ai_mode != "offline":
        if not args.trial or args.check not in (None, "guide"):
            parser.error("AI sessions require --trial and support play or --check guide")
        sys.path.insert(0, str(live_demo.ROOT / "backend"))
        from scripts.town_trial import trial_dir

        trial = trial_dir(live_demo.ROOT, args.trial)
        print(f"Town experiment: {args.ai_mode} {trial}", flush=True)
    if args.check and (args.population or args.role):
        parser.error("Cannot override test scenario")
    if args.check == "showcase":
        os.environ["TW_FFMPEG"] = str(hud_video.encoder())
    if args.check == "menu":
        menu([dict(name="海湾 01", agent_count=30, current_tick=14)], True)
    elif args.check:
        temp = live_demo.ROOT / "build/temp"
        temp.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=temp) as folder:
            asyncio.run(
                live_demo.run(
                    Path(folder),
                    0,
                    ai_mode=args.ai_mode, trial=trial,
                    play=partial(
                        game,
                        check=args.check in ("live", "retry", "guide"),
                        retry_check=args.check == "retry",
                        save_dir=Path(folder) if trial else None,
                        model_check=args.ai_mode != "offline",
                        check_seconds=135 if args.ai_mode != "offline" else {"guide": 80, "retry": 55}.get(args.check, 38),
                        showcase=args.check in ("showcase", "benchmark"),
                        benchmark=args.check == "benchmark",
                        initial={"benchmark": (None, 30, 3), "guide": "guide"}.get(args.check),
                    ),
                )
            )
    else:
        folder = trial / args.ai_mode if trial else ue.ROOT / "Saved/LocalWorlds"
        folder.mkdir(parents=True, exist_ok=True)
        initial = None
        if args.role or args.population:
            role = next((k for k, v in ROLES.items() if v == args.role), 1)
            initial = (None, args.population or 30, role)
        asyncio.run(live_demo.run(folder, 0, play=partial(game, initial=initial, save_dir=folder if trial else None),
                                  ai_mode=args.ai_mode, trial=trial))
