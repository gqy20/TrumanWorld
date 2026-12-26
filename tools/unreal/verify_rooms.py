"""Exercise six concurrent rooms in the packaged demo without a simulation server."""

import json
import os
from pathlib import Path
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
    def __init__(self, scene, folder):
        self.scene = scene
        self.folder = folder
        self.actors = [r for r in scene["items"] if r["kind"] == "agent"]
        self.places = {r["asset"]: r for r in scene["items"] if r["kind"] == "place"}
        for actor, (place, action, interaction) in zip(
            self.actors, STATIONS, strict=True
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


def main():
    package = demo.ARCHIVE / "Windows"
    user = Path(os.environ["LOCALAPPDATA"]) / "TrumanWorldUE"
    folder = user / "Saved/Automation/runs" / uuid4().hex
    folder.mkdir(parents=True)
    ue.RUN, ue.CURRENT = folder, "rooms"
    print(folder, flush=True)
    bridge = RoomRun(demo.read(package / "scene.json"), folder)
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
        "-ResX=1280",
        "-ResY=720",
        "-ForceRes",
    ]
    result = ue.execute(
        "rooms",
        args,
        [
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
    rows = [
        json.loads(line)
        for line in (folder / "events.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    occupied = {
        r["view"] for r in rows if r.get("code") == "TW_OCCUPIED" and r["tick"] == 1
    }
    layouts = {r["view"]: r for r in rows if r.get("code") == "TW_INTERIOR_LAYOUT"}
    hidden = {
        r["view"] for r in rows if r.get("code") == "TW_ROOM_DETAIL"
        and r["visible"] == 0 and r["changed"] == r["total"] > 0
    }
    if layouts.keys() != occupied or hidden != occupied or any(
        r["standby"] != 5 or r["reachable"] < 6 for r in layouts.values()
    ):
        raise RuntimeError(f"Missing reachable slots or off-camera detail removal, see {folder}")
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
