"""UE 全镇日间固定镜头 1080p 基线。--check 可离线检查同机位的 16:9 截图。"""

import argparse
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageStat

import snapshot
import ue


def check_water(path):
    ue.check_png(path)
    with Image.open(path) as image:
        w, h = image.size
        if w * 9 != h * 16:
            raise ValueError(f"expected 16:9 screenshot: {path}")
        # shortcut: Island, Coast and Pier share this daytime sea patch. Recalibrate after reframing.
        patch = image.crop((w * 91 // 100, h * 76 // 100, w * 98 // 100, h * 93 // 100))
        red, green, blue = ImageStat.Stat(patch.convert("RGB")).mean
    if min(green, blue) - red < 25:
        raise ValueError(f"unexpected sea material: {path} RGB={red:.1f},{green:.1f},{blue:.1f}")


def populate(scene, residents):
    """Place extra benchmark actors along both sides of the existing road network."""
    actors = [item for item in scene["items"] if item["kind"] == "agent"]
    if not actors or not len(actors) <= residents <= 120:
        raise ValueError("unsupported population")
    spots = [(a["position"][0], a["position"][1] + a["offset"]) for a in actors]
    for road in scene["roads"]:
        x, y, _ = road["start"]
        dx, dy = road["end"][0] - x, road["end"][1] - y
        length = math.hypot(dx, dy)
        steps = int(length // 108)
        for i in range(1, steps):
            for side in (-1, 1):
                if len(spots) == residents:
                    return
                p = (x + dx * i / steps - side * 58 * dy / length,
                     y + dy * i / steps + side * 58 * dx / length)
                if any(math.dist(p, q) < 96 for q in spots):
                    continue
                actor = actors[len(spots) % len(actors)]
                scene["items"].append(dict(
                    actor, id=f"benchmark-{len(spots)}", position=[*p, 3], offset=0,
                    yaw=math.degrees(math.atan2(dy, dx)) + side * 90,
                ))
                spots.append(p)
    if len(spots) != residents:
        raise ValueError("insufficient road space")


def benchmark(view, residents):
    inputs = (
        snapshot.FIXTURE,
        snapshot.MAP,
        ue.OUT / "models.json",
        ue.OUT / "StudioCast/imported.json",
    )
    scene = snapshot.project(*(json.loads(p.read_text(encoding="utf-8")) for p in inputs))
    populate(scene, residents)
    if "reef" not in scene.get("street_props", {}):
        raise ValueError("missing coastal assets, rebuild street LODs and import")
    run = ue.OUT / "runs" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S-%fZ")
    run.mkdir(parents=True)
    ue.RUN, ue.CURRENT = run, "town"
    (run / "scene.json").write_text(json.dumps(scene, indent=2), encoding="utf-8")
    print(run, flush=True)
    ue.execute(
        "town",
        [
            ue.engine_root() / "Engine/Binaries/Win64/UnrealEditor-Cmd.exe",
            ue.PROJECT, "/Engine/Maps/Entry", "-game", "-unattended", "-nop4",
            "-nosplash", "-nosound", "-stdout", "-FullStdOutLogOutput", "-UTF8Output",
            "-windowed", "-ForceRes", "-ResX=1920", "-ResY=1080", "-RenderOffscreen",
            "-NoVSync", "-NoAsyncShaderCompile", "-TWSnapshot", "-TWTour",
            f"-TWTownView={view}", f"-TWEvidence={run.name}",
        ],
        ["TW_STREET_PROPS_READY", "TW_SNAPSHOT_READY", "TW_TOUR_DONE samples=360 saved=1",
         f"TW_TOWN_LOAD residents={residents} ", "TW_RESIDENT_BUDGET", "TW_PCG_STREETS"],
        context={"view": view, "residents": residents},
    )
    check_water(run / "baseline.png")
    metrics = ue.tour_metrics(run / "baseline.csv")
    log = (run / "town.log").read_text(encoding="utf-8", errors="replace")
    load = re.search(r"TW_TOWN_LOAD residents=\d+ resident_assets=(\d+) build_ms=([\d.]+)", log)
    tiers = re.findall(r"TW_RESIDENT_BUDGET near=(\d+) mid=(\d+) far=(\d+)", log)
    if not load or not tiers or sum(map(int, tiers[-1])) != residents:
        raise ValueError("incomplete resident telemetry")
    report = dict(view=view, frames=360, residents=residents, resident_assets=int(load[1]),
                  build_ms=float(load[2]), lod_tiers=list(map(int, tiers[-1])), **metrics)
    (run / "town.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    ue.event("town.benchmark", **report)
    print(json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--view", choices=("Island", "Coast", "Pier"), default="Island")
    mode.add_argument("--check", type=Path, nargs="+")
    parser.add_argument("--residents", type=int, choices=(6, 48, 120), default=6)
    args = parser.parse_args()
    if args.check:
        for path in args.check:
            check_water(path)
        print(f"TW_WATER_OK frames={len(args.check)}")
    else:
        benchmark(args.view, args.residents)
