"""Launch the local UE editor game with an isolated persistent town and role leases."""

import argparse
import asyncio
import json
import os
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from types import SimpleNamespace
import tempfile
import time

import httpx
import hud_video
import live_demo
import ue
from live import Live

ROLES = {1: "observer", 2: "truman", 3: "director"}


def choice(text, saves):
    slot, size, role = map(int, text.split())
    if not -1 <= slot < len(saves) or size not in (6, 12, 30) or role not in ROLES:
        raise ValueError("Invalid world selection")
    return (None if slot == -1 else saves[slot]["id"]), size, role


def command(role, text, places, peer=None):
    tick, key, *targets = text.split()
    if len(targets) > 1 or not tick.isdecimal():
        raise ValueError("Invalid action")
    if role == 2 and key == "66" and not targets:
        return "actions", dict(tick=int(tick), action="investigate")
    if role == 2 and key == "67" and peer and targets == [peer]:
        return "actions", dict(tick=int(tick), action="ask", agent_id=peer)
    if role == 2 and key in ("64", "65"):
        return "actions", dict(tick=int(tick), action="rest" if key == "64" else "work")
    if len(targets) != 1 or targets[0] not in places:
        raise ValueError("Unknown place")
    if role == 2 and key == "63":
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
    if role == 2:
        if not any(row["id"] == view["agent_id"] for row in people):
            raise ValueError("Missing player")
        data = dict(data, recent_events=[], town_society=None)
    return dict(data, agents=people)


def player_frame(data, view, role):
    hero = next((a for a in data["agents"] if a.get("config_id") == "truman"), {})
    site = hero.get("current_location_id") or ""
    peer = {}
    notes = []
    if role == 2:
        own = next(a for a in view["agents"] if a["id"] == view["agent_id"])
        site = own.get("location_id") or ""
        peer = next(
            (
                a
                for a in view["agents"]
                if site and a["id"] != own["id"] and a.get("location_id") == site
            ),
            {},
        )
        notes = view.get("clues", [])
    note = notes[0] if notes else {}
    return dict(
        role=role,
        site=site,
        id=view.get("agent_id") or "",
        peer=peer.get("id", ""),
        peer_name=peer.get("name", ""),
        feedback=(view.get("feedback") or "").split("。")[0] if role == 2 else "",
        count=len(notes),
        title=note.get("title", ""),
        detail=note.get("detail", ""),
        pending=bool(view.get("pending")),
    )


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
    def __init__(self, *args, client, role, admin, start=None, grant=None):
        super().__init__(*args)
        self.start = start
        self.grant = grant
        self.client, self.role = client, role
        self.world_headers = admin
        self.renew = time.monotonic() + 18
        self.place_ids = set()
        self.queued_at = None

    def receipt(self, message):
        tmp = self.folder / "receipt.tmp"
        tmp.write_text(message, encoding="utf8")
        tmp.replace(self.folder / "receipt.txt")

    def backfill(self, data, scene, request_id):
        # Historical events are outside the role projection.
        return

    def project(self, data):
        view = self.client.get("view").raise_for_status().json()
        self.place_ids = {p["id"] for p in view["locations"]}
        scene = super().project(visible_world(data, view, self.role))
        if scene:
            scene["player"] = player_frame(data, view, self.role)
            # The local player and witness meet outside. Interior slots would override free walking.
            for item in scene["items"]:
                if item["kind"] != "agent" or item["action"] == "walk":
                    continue
                if item["asset"] == "truman" or item["id"] == scene["player"]["peer"]:
                    item.update(
                        location_id="", offset=0 if item["asset"] == "truman" else -140
                    )
            if not self.last or self.last["player"] != scene["player"]:
                self.event(
                    "play.view",
                    role=ROLES[self.role],
                    tick=scene["tick"],
                    clues=scene["player"]["count"],
                    visible=len(view["agents"]),
                )
        if scene and self.queued_at is not None and scene["tick"] > self.queued_at:
            self.receipt(f"上次请求于第 {self.queued_at} 步提交    ·    可继续操作")
            self.queued_at = None
        return scene

    def change_role(self, role):
        if not self.grant or role not in ROLES or role == self.role:
            raise ValueError("Invalid local role selection")
        # Only the local solo host issues a replacement lease. UE never receives either token.
        bearer = {"Authorization": "Bearer " + self.grant(role)["token"]}
        try:
            lease_request(self.client.delete, "sessions/current")
        except httpx.HTTPError:
            lease_request(self.client.delete, "sessions/current", headers=bearer)
            raise
        self.client.headers.update(bearer)
        self.role = role
        self.queued_at = None
        self.renew = time.monotonic() + 18
        self.next_poll = 0
        self.last.update(story=[], timeline=[])
        self.event("play.switch", role=ROLES[role])

    def poll(self):
        if time.monotonic() >= self.renew:
            response = self.client.post("heartbeat")
            if response.status_code != 409:
                response.raise_for_status()
                self.renew = time.monotonic() + 18
            else:
                self.renew = time.monotonic() + 1
        action = self.folder / "action.txt"
        if self.ready is not None and action.is_file():
            try:
                text = action.read_text(encoding="utf8")
                fields = text.split()
                if len(fields) == 2 and fields[1] in ("71", "72", "73"):
                    self.change_role(int(fields[1]) - 70)
                    action.unlink()
                    return
                endpoint, payload = command(
                    self.role, text, self.place_ids, self.last["player"]["peer"]
                )
                response = self.client.post(endpoint, json=payload)
                if response.is_success:
                    self.queued_at = self.last["tick"]
                message = (
                    "已排队，等待世界推进"
                    if response.is_success
                    else "请求未接受，请刷新后重试"
                )
                self.event(
                    "play.action",
                    role=ROLES[self.role],
                    endpoint=endpoint,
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
                message = "提交失败，请核对行动和连接"
            action.unlink()
            self.receipt(message)
        super().poll()
        if self.start and self.ready is not None:
            self.start()
            self.start = None


def verify_showcase(records):
    switches = [r["role"] for r in records if r["event"] == "play.switch"]
    actions = [r["http_status"] for r in records if r["event"] == "play.action"]
    found = any(r["event"] == "play.view" and r.get("clues", 0) > 0 for r in records)
    positions = [
        r["position"]
        for r in records
        if r.get("code") in ("TW_PLAYER_WALK", "TW_PLAYER_STOP") and "position" in r
    ]
    walked = len(positions) > 1 and any(
        abs(x - y) > 50 for x, y in zip(positions[0], positions[1])
    )
    if (
        switches != ["truman", "observer", "director"]
        or actions != [200, 200, 200]
        or not found
        or not walked
    ):
        raise RuntimeError(
            f"Incomplete showcase {switches=} {actions=} {found=} {walked=}"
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
        if opts.get("showcase"):
            movie = ue.RUN / "HUD.mp4"
            if not movie.is_file() or not movie.stat().st_size:
                raise RuntimeError(f"Missing HUD recording: {movie}")
    except Exception:
        ue.event("run.end", ok=False)
        raise
    ue.event("run.end", ok=True)
    return ue.RUN


def menu(saves, check=False, showcase=False):
    slots = [
        f"{s['name']}   ·   {s['agent_count']} 人   ·   第 {s['current_tick']} 步"
        for s in saves
    ]
    folder = stage("snapshot", menu=True, check=check, slots=slots, showcase=showcase)
    if check:
        for name in ("Title", "Population", "Roles", "Continue"):
            ue.check_png(folder / f"{name}.png")
        return
    path = folder / "choice.txt"
    if showcase and not path.exists():
        raise RuntimeError("Showcase did not enter the town")
    if path.exists():
        return choice(path.read_text(encoding="utf8"), saves)


def game(api, password, check=False, showcase=False, initial=None):
    admin = {"X-Demo-Admin-Password": password}
    with httpx.Client(
        base_url=api + "/runs/", headers=admin, trust_env=False, timeout=60
    ) as host:
        while True:
            runs = host.get(api + "/runs").raise_for_status().json()
            saves = [r for r in runs if r["status"] in ("running", "paused", "created")]
            saves.sort(key=lambda r: r["created_at"] or "", reverse=True)
            selected = initial or (
                (None, 30, 2) if check else menu(saves, showcase=showcase)
            )
            initial = None
            if showcase:
                menu_id = ue.RUN.name
            if not selected:
                return
            run, size, role = selected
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

            def authorize(identity):
                return lease_request(
                    host.post, f"{run}/play/sessions", json={"role": ROLES[identity]}
                ).json()

            grant = authorize(role)
            with httpx.Client(
                base_url=f"{api}/runs/{run}/play/",
                trust_env=False,
                timeout=15,
                headers={"Authorization": "Bearer " + grant["token"]},
            ) as client:
                try:
                    bridge = partial(
                        PlayerBridge,
                        client=client,
                        role=role,
                        admin=admin,
                        grant=authorize,
                        start=lambda: host.post(f"{run}/resume").raise_for_status(),
                    )
                    folder = stage(
                        "live",
                        api=api,
                        run_id=run,
                        role=role,
                        bridge=bridge,
                        duration=38 if check else 0,
                        showcase=showcase,
                    )
                    if check or showcase:
                        records = [
                            json.loads(line)
                            for line in (folder / "events.jsonl")
                            .read_text(encoding="utf8")
                            .splitlines()
                        ]
                        if showcase:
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
                        host.post(f"{run}/pause").raise_for_status()
                    finally:
                        lease_request(client.delete, "sessions/current")
            if showcase:
                hud_video.join(menu_id, folder.name)
            if check or showcase or not (folder / "return.txt").is_file():
                return


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", choices=("menu", "live", "showcase"))
    parser.add_argument("--population", choices=(6, 12, 30), type=int)
    parser.add_argument("--role", choices=ROLES.values())
    args = parser.parse_args()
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
                    play=partial(
                        game,
                        check=args.check == "live",
                        showcase=args.check == "showcase",
                    ),
                )
            )
    else:
        folder = ue.ROOT / "Saved/LocalWorlds"
        folder.mkdir(parents=True, exist_ok=True)
        initial = None
        if args.role or args.population:
            role = next((k for k, v in ROLES.items() if v == args.role), 1)
            initial = (None, args.population or 30, role)
        asyncio.run(live_demo.run(folder, 0, play=partial(game, initial=initial)))
