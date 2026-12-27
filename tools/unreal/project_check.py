"""Audit a town_replay directory and export a frame for package_demo launch --scene."""

import argparse
from collections import Counter
import json
from pathlib import Path

from package_demo import ARCHIVE, Live, read, snapshot


def check_frame(world, scene, previous):
    projects = world["town_society"]["projects"]
    if scene["town_society"]["projects"] != projects:
        raise ValueError("Project fields changed in projection")
    actors = {row["id"]: row for row in scene["items"] if row["kind"] == "agent"}
    occupied = set()
    for p in projects:
        key, status = p["id"], p["status"]
        if (
            p["paid"] not in (0, p["cost"])
            or previous.get(key, {}).get("paid", 0) > p["paid"]
        ):
            raise ValueError(f"Invalid outlay for {key}")
        if status in ("active", "building") and p["clearance"] < 150:
            raise ValueError(f"Insufficient passage at {key}")
        if p["users"] and status != "active" or len(p["users"]) > p["seats"]:
            raise ValueError(f"Invalid capacity at {key}")
        people = [p["worker_id"]] if status == "building" else p["users"]
        for i, who in enumerate(people):
            if (
                who in occupied
                or actors.get(who, {}).get("resource_id") != f"project:{key}:{i}"
            ):
                raise ValueError(f"Missing or duplicate assignment at {key}")
            occupied.add(who)
    return len(occupied)


def audit(folder, tick=None, focus=None, output=None):
    files = sorted(folder.glob("[0-9]*.json"), key=lambda f: int(f.stem))
    if not files:
        raise ValueError("Expected town_replay frames")
    assets = [read(snapshot.MAP), *read(ARCHIVE / "Windows/bridge.json")]
    run = read(files[0])["run"]["id"]
    bridge = Live("http://127.0.0.1/api", run, folder, assets, print, 0)
    previous = {}
    changes = Counter()
    assignments = 0
    export = None
    for path in files:
        w = read(path)
        scene = bridge.project(w)
        if not scene or int(path.stem) != w["tick"]:
            raise ValueError(f"Out of sequence at {path}")
        bridge.last = scene
        assignments += check_frame(w, scene, previous)
        for p in w["town_society"]["projects"]:
            key = p["id"]
            if p["status"] != previous.get(key, {}).get("status"):
                changes[f"{key}.{p['status']}"] += 1
            previous[key] = p
        if w["tick"] == tick:
            export = snapshot.project(w, *assets)
            export["timeline"] = scene["timeline"]
            if focus:
                items = export["town_society"]["projects"]
                if not any(p["id"] == focus for p in items):
                    raise ValueError("Project absent at selected tick")
                items.sort(key=lambda p: p["id"] != focus)
    if output:
        if not export:
            raise ValueError("No frame at selected tick")
        with output.open("x", encoding="utf-8") as stream:
            json.dump(export, stream, ensure_ascii=False)
    return dict(
        run=run,
        frames=len(files),
        assignments=assignments,
        transitions=changes,
        visits={k: v["visits"] for k, v in previous.items()},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--tick", type=int)
    parser.add_argument("--focus", choices=("terrace", "square", "yard"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if bool(args.output) != (args.tick is not None) or (args.focus and not args.output):
        parser.error("Export requires --tick and --output")
    print(json.dumps(audit(**vars(args)), indent=2))
