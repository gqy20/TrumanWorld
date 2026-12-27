"""Launch the local UE editor game with an isolated persistent town and role leases."""

import argparse
import asyncio
import json
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from types import SimpleNamespace
import tempfile
import time

import httpx
import live_demo
import ue
from live import Live

ROLES = {1: "observer", 2: "truman", 3: "director"}


def choice(text, saves):
    slot, size, role = map(int, text.split())
    if not -1 <= slot < len(saves) or size not in (6, 12, 30) or role not in ROLES:
        raise ValueError("Invalid world selection")
    return (None if slot == -1 else saves[slot]["id"]), size, role


def command(role, text, places):
    tick, key, *targets = text.split()
    if len(targets) > 1 or not tick.isdecimal():
        raise ValueError("Invalid action")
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


class PlayerBridge(Live):
    def __init__(self, *args, client, role, admin, start=None):
        super().__init__(*args)
        self.start = start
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
        if scene and self.queued_at is not None and scene["tick"] > self.queued_at:
            self.receipt(f"上次请求于第 {self.queued_at} 步提交    ·    可继续操作")
            self.queued_at = None
        return scene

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
                endpoint, payload = command(
                    self.role, action.read_text(encoding="utf8"), self.place_ids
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
                    http_status=response.status_code,
                )
            except (ValueError, httpx.HTTPError):
                message = "提交失败，请核对行动和连接"
            action.unlink()
            self.receipt(message)
        super().poll()
        if self.start and self.ready is not None:
            self.start()
            self.start = None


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
    except Exception:
        ue.event("run.end", ok=False)
        raise
    ue.event("run.end", ok=True)
    return ue.RUN


def menu(saves, check=False):
    slots = [
        f"{s['name']}   ·   {s['agent_count']} 人   ·   第 {s['current_tick']} 步"
        for s in saves
    ]
    folder = stage("snapshot", menu=True, check=check, slots=slots)
    if check:
        for name in ("Title", "Population", "Roles", "Continue"):
            ue.check_png(folder / f"{name}.png")
        return
    path = folder / "choice.txt"
    if path.exists():
        return choice(path.read_text(encoding="utf8"), saves)


def game(api, password, check=False):
    admin = {"X-Demo-Admin-Password": password}
    with httpx.Client(
        base_url=api + "/runs/", headers=admin, trust_env=False, timeout=60
    ) as host:
        while True:
            runs = host.get(api + "/runs").raise_for_status().json()
            saves = [r for r in runs if r["status"] in ("running", "paused", "created")]
            saves.sort(key=lambda r: r["created_at"] or "", reverse=True)
            selected = (None, 30, 2) if check else menu(saves)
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
            grant = (
                host.post(f"{run}/play/sessions", json={"role": ROLES[role]})
                .raise_for_status()
                .json()
            )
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
                        start=lambda: host.post(f"{run}/resume").raise_for_status(),
                    )
                    folder = stage(
                        "live",
                        api=api,
                        run_id=run,
                        role=role,
                        bridge=bridge,
                        duration=38 if check else 0,
                    )
                    if check:
                        records = [
                            json.loads(line)
                            for line in (folder / "events.jsonl")
                            .read_text(encoding="utf8")
                            .splitlines()
                        ]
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
                        client.delete("sessions/current").raise_for_status()
            if check or not (folder / "return.txt").is_file():
                return


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", choices=("menu", "live"))
    args = parser.parse_args()
    if args.check == "menu":
        menu([dict(name="海湾 01", agent_count=30, current_tick=14)], True)
    elif args.check:
        temp = live_demo.ROOT / "build/temp"
        temp.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=temp) as folder:
            asyncio.run(live_demo.run(Path(folder), 0, play=partial(game, check=True)))
    else:
        folder = ue.ROOT / "Saved/LocalWorlds"
        folder.mkdir(parents=True, exist_ok=True)
        asyncio.run(live_demo.run(folder, 0, play=game))
