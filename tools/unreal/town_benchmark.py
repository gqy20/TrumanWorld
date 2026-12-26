"""UE 全镇日间固定镜头 1080p 基线。--check 可离线检查同机位的 16:9 截图。"""

import argparse
import json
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


def benchmark(view):
    inputs = (
        snapshot.FIXTURE,
        snapshot.MAP,
        ue.OUT / "models.json",
        ue.OUT / "StudioCast/imported.json",
    )
    scene = snapshot.project(*(json.loads(p.read_text(encoding="utf-8")) for p in inputs))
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
        ["TW_STREET_PROPS_READY", "TW_SNAPSHOT_READY", "TW_TOUR_DONE samples=360 saved=1"],
        context={"view": view},
    )
    check_water(run / "baseline.png")
    metrics = ue.tour_metrics(run / "baseline.csv")
    report = dict(view=view, frames=360, **metrics)
    (run / "town.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    ue.event("town.benchmark", **report)
    print(json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--view", choices=("Island", "Coast", "Pier"), default="Island")
    mode.add_argument("--check", type=Path, nargs="+")
    args = parser.parse_args()
    if args.check:
        for path in args.check:
            check_water(path)
        print(f"TW_WATER_OK frames={len(args.check)}")
    else:
        benchmark(args.view)
