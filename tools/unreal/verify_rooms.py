"""Exercise six concurrent rooms in the packaged demo without a simulation server."""

import argparse
import json
import re
from uuid import uuid4

import package_demo as demo
import ue


STATIONS = (
    ("cafe.corner", "drink", "drink"),
    ("office.midrise", "use_object", "print"),
    ("mall.harbor", "use_object", "pay"),
    ("home.row", "use_object", "prepare_meal"),
    ("home.central", "sit", "sit"),
    ("clinic.corner", "sit", "sit"),
)


class RoomRun:
    def __init__(self, scene, folder, *, handoff=False):
        self.handoff = handoff
        self.scene = scene
        self.folder = folder
        self.actors = [r for r in scene["items"] if r["kind"] == "agent"]
        self.places = {r["asset"]: r for r in scene["items"] if r["kind"] == "place"}
        stations = STATIONS
        if handoff:
            stations = (
                ("cafe.corner", "use_object", "work"),
                ("cafe.corner", "use_object", "order_coffee"),
                ("cafe.corner", "queue", "wait"),
                *STATIONS[3:],
            )
        for actor, (place, action, interaction) in zip(
            self.actors, stations, strict=True
        ):
            site = self.places[place]
            x, y, _ = site["position"]
            dx, dy, _ = site.get("display_offset", [0, 0, 0])
            clips = actor["clips"]
            actor.update(
                wait_clip=clips["queue"],
                walk_clip=clips["walk"],
                offset=0,
                position=[x + dx - 232, y + dy, 3],
                location_id=site["id"],
                intent=interaction,
                action=action,
                clip=clips[action],
                interaction=interaction,
                interaction_id=place,
                resource_id="slot:cafe:window-chair:sit" if action == "drink" else "",
            )
        self.scene.update(live_version=1, status="running", speed=3)
        if handoff:
            # Snap to distinct counter positions before starting the timed exchange.
            self.scene.update(status="paused", speed=1)
            self.actors[0].update(interaction_id="shift", activity_label="工作中")
            self.actors[1].update(
                interaction_id="cancelled",
                resource_id="slot:cafe:coffee-counter:service",
                activity_label="点咖啡",
            )
            self.actors[2].update(
                interaction_id="wait",
                resource_id="slot:cafe:coffee-counter:queue-1",
                activity_label="等待点单",
            )
        self.publish(1)

    def publish(self, tick):
        self.scene.update(tick=tick, request_id=uuid4().hex)
        temp = self.folder / "live.tmp"
        temp.write_text(json.dumps(self.scene, allow_nan=False), encoding="utf-8")
        temp.replace(self.folder / "live.json")

    def poll(self):
        if (self.folder / "live.json").exists() or (self.folder / "stop").exists():
            return
        log = (self.folder / "rooms.log").read_text(encoding="utf-8", errors="replace")
        if self.handoff:
            self.poll_handoff(log)
            return
        first = self.actors[0]
        if self.scene["tick"] == 1:
            if log.count("TW_OCCUPIED ") < 6 or "prop=cup" not in log:
                return
            # Same chair, different event. The cup must be returned before it is reused.
            first["interaction_id"] = "replacement"
            self.publish(2)
        elif self.scene["tick"] == 2:
            if "reason=interrupted" not in log:
                return
            first.update(
                location_id=self.places["office.midrise"]["id"],
                interaction_id="work",
                resource_id="",
                action="use_object",
                clip=first["clips"]["use_object"],
                intent="work",
                interaction="work",
            )
            self.publish(3)
        elif f"TW_OCCUPIED slot=desk agent={first['id']} view=Office" in log:
            (self.folder / "stop").touch()

    def poll_handoff(self, log):
        tick = self.scene["tick"]
        if f"TW_LIVE_APPLIED tick={tick} " not in log:
            return
        if tick == 1:
            self.scene["status"] = "running"
        elif tick == 2:
            if "phase=slide" not in log:
                return
            self.actors[1]["interaction_id"] = "replacement"
        elif tick == 3:
            if "phase=placed" not in log:
                return
            # Rebind the server while retaining the completed order. This must not replay it.
            self.actors[0]["interaction_id"] = "next-shift"
        else:
            (self.folder / "stop").touch()
            return
        self.publish(tick + 1)

    def verify_handoff(self, log):
        server, customer, waiting = (a["id"] for a in self.actors[:3])
        for slot, actor in (
            ("service", server),
            ("queue", customer),
            ("queue2", waiting),
        ):
            if log.count(f"TW_OCCUPIED slot={slot} agent={actor} view=Cafe") != 1:
                raise RuntimeError(f"Unexpected counter claim {slot} in {self.folder}")
        turns = re.findall(
            r"TW_HANDOFF view=Cafe order=(\S+) from=(\S+) to=(\S+) phase=(\S+)", log
        )
        expected = [
            (order, server, customer, phase)
            for order, phases in (
                ("cancelled", ("reach", "slide")),
                ("replacement", ("reach", "slide", "receive", "placed")),
            )
            for phase in phases
        ]
        reset = f"TW_RETURN slot=service agent={server} view=Cafe reason=interrupted"
        if (
            turns != expected
            or log.count("TW_HANDOFF ") != len(expected)
            or reset
            not in log.partition("order=cancelled")[2].partition("order=replacement")[0]
        ):
            raise RuntimeError(
                f"Unexpected handoff or missing reset {turns}, see {self.folder}"
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--handoff", action="store_true", help="Verify cafe queue and cup handoff"
    )
    options = parser.parse_args()
    package = demo.ARCHIVE / "Windows"
    user = demo.user_dir()
    folder = user / "Saved/Automation/runs" / uuid4().hex
    folder.mkdir(parents=True)
    ue.RUN, ue.CURRENT = folder, "rooms"
    print(folder, flush=True)
    bridge = RoomRun(demo.read(package / "scene.json"), folder, handoff=options.handoff)
    args = [
        package / "TrumanWorldUE/Binaries/Win64/TrumanWorldUE.exe",
        demo.ENTRY,
        "-TWLive",
        "-TWDirector",
        f"-TWEvidence={folder.name}",
        f"-UserDir={user}",
        "-RenderOffscreen",
        "-unattended",
        "-nosound",
        "-stdout",
        "-FullStdOutLogOutput",
        "-windowed",
        "-ResX=800" if options.handoff else "-ResX=1280",
        "-ResY=450" if options.handoff else "-ResY=720",
        "-ForceRes",
    ]
    if options.handoff:
        args.extend(["-TWTownView=Cafe", "-TWFilm"])
    result = ue.execute(
        "rooms",
        args,
        ["TW_LIVE_DONE tick=4", "TW_ROOM_VISIBLE view=Cafe"]
        if options.handoff
        else [
            "TW_LIVE_DONE tick=3",
            "prop=sheet",
            "prop=item",
            "prop=cup",
            "TW_RETURN slot=window",
            "origin=Cafe",
            "rooms=6",
        ],
        timeout=120,
        live=bridge,
    )
    ue.check_png(folder / "Live.png")
    if options.handoff:
        bridge.verify_handoff(
            (folder / "rooms.log").read_text(encoding="utf-8", errors="replace")
        )
        frames = sorted(folder.glob("Motion*.png"))
        if result["route_blocks"] or not frames:
            raise RuntimeError(f"Blocked route or missing motion frames, see {folder}")
        ue.check_png(frames[0])
        ue.check_png(frames[-1])
        print(
            json.dumps(
                dict(result, motion_frames=len(frames), image=str(folder / "Live.png"))
            )
        )
        return
    rows = [
        json.loads(line)
        for line in (folder / "events.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    occupied = {
        r["view"] for r in rows if r.get("code") == "TW_OCCUPIED" and r["tick"] == 1
    }
    layouts = {r["view"]: r for r in rows if r.get("code") == "TW_INTERIOR_LAYOUT"}
    hidden = {
        r["view"]
        for r in rows
        if r.get("code") == "TW_ROOM_DETAIL"
        and r["visible"] == 0
        and r["changed"] == r["total"] > 0
    }
    if (
        layouts.keys() != occupied
        or hidden != occupied
        or any(r["standby"] != 5 or r["reachable"] < 6 for r in layouts.values())
    ):
        raise RuntimeError(
            f"Missing reachable slots or off-camera detail removal, see {folder}"
        )
    if result["route_blocks"] or occupied != {
        "Cafe",
        "Office",
        "Home",
        "Clinic",
        "Mall",
        "Flat",
    }:
        raise RuntimeError(f"Unexpected room state {occupied}, see {folder}")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
