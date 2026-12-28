"""Benchmark new Win64 director processes. OS and shader caches are left intact."""

import argparse
import json
import math
import os
import re
import shutil
import statistics
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import package_demo
import ue


def events(folder):
    with (folder / "events.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)


def latency(samples):
    if not samples or any(
        type(x) not in (int, float) or not math.isfinite(x) or x < 0 for x in samples
    ):
        raise ValueError("missing or invalid latency")
    return dict(
        count=len(samples),
        median=statistics.median(samples),
        p95=sorted(samples)[math.ceil(len(samples) * 0.95) - 1],
    )


def live_metrics(folder):
    samples = []
    finished = False
    for row in events(folder):
        if row["event"] == "live.received":
            samples.append(row["http_latency_ms"])
        if row["event"] == "run.end":
            finished = row["ok"] is True
    if not finished:
        raise ValueError(f"Live did not finish successfully: {folder}")
    return dict(run=folder.name, http_ms=latency(samples))


def startup(folder):
    start = ready = residents = None
    skins = []
    for row in events(folder):
        if row["event"] == "process.start":
            start = datetime.fromisoformat(row["time"])
        if row.get("code") == "TW_SKIN_PATH":
            match = re.search(
                r"TW_SKIN_PATH mesh=(\S+) lods=(\d+) cached=(\d+) inline=(\d+) morphs=(\d+)\s*$",
                row["message"],
            )
            if not match:
                raise ValueError("invalid TW_SKIN_PATH")
            mesh = match[1]
            lods, cached, inline, morphs = map(int, match.groups()[1:])
            if not lods or cached != lods or inline:
                raise ValueError(f"unsafe skinning path for {mesh}: {row['message']}")
            skins.append(
                dict(mesh=mesh, lods=lods, cached=cached, inline=inline, morphs=morphs)
            )
        if row.get("code") == "TW_DESK_READY" and start is not None:
            # Use the engine timestamp, excluding the launcher's log polling delay.
            ready = datetime.strptime(row["engine_time"], "%Y.%m.%d-%H.%M.%S:%f")
            residents = row["residents"]
    if ready is None or ready.replace(tzinfo=timezone.utc) <= start:
        raise ValueError("missing director startup timestamps")
    if len(skins) != residents or not any(item["morphs"] for item in skins):
        raise ValueError(
            f"incomplete skinning coverage: {len(skins)} paths for {residents} residents"
        )
    elapsed = (ready.replace(tzinfo=timezone.utc) - start).total_seconds()
    return dict(desk_ready_ms=round(elapsed * 1000, 2), skins=skins)


def measure(root, user, folder, view, *, adapter=None, resolution="1920x1080"):
    width, height = resolution.split("x")
    folder.mkdir(parents=True)
    ue.RUN, ue.CURRENT = folder, "director_benchmark"
    ue.event("run.start", view=view)
    shutil.copyfile(root / "scene.json", folder / "scene.json")
    args = [
        root / "TrumanWorldUE/Binaries/Win64/TrumanWorldUE.exe",
        package_demo.ENTRY,
        "-windowed",
        "-ForceRes",
        f"-ResX={width}",
        f"-ResY={height}",
        "-RenderOffscreen",
        "-unattended",
        "-nosound",
        "-NoVSync",
        "-stdout",
        "-FullStdOutLogOutput",
        "-UTF8Output",
        f"-UserDir={user}",
        f"-TWEvidence={folder.name}",
        "-TWSnapshot",
        "-TWDirector",
        "-TWTour",
        f"-TWTownView={view}",
    ]
    if adapter is not None:
        args.append(f"-graphicsadapter={adapter}")
    markers = ["TW_DESK_READY", "TW_SNAPSHOT_READY", "TW_TOUR_DONE samples=360 saved=1"]
    if view != "Island":
        markers.append(f"TW_INTERIOR_READY view={view} ")
    result = ue.execute(
        "director", args, markers, timeout=180, cwd=root / "TrumanWorldUE"
    )
    ue.check_png(folder / "baseline.png")
    report = dict(**startup(folder), **ue.tour_metrics(folder / "baseline.csv"))
    ue.event("run.end", ok=True, **result, **report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--package", type=Path, default=package_demo.ARCHIVE / "Windows"
    )
    parser.add_argument(
        "--view",
        choices=("Island", "Office", "Cafe", "Home", "Flat", "Clinic", "Mall"),
        default="Island",
    )
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument(
        "--live", type=Path, help="Existing successful Live evidence directory"
    )
    opts = parser.parse_args()
    if not 1 <= opts.runs <= 100:
        parser.error("--runs must be 1..100")
    root = opts.package.resolve()
    user = package_demo.user_dir()
    batch = uuid4().hex
    out = user / "Saved/Automation/runs"
    out.mkdir(parents=True, exist_ok=True)
    summary = out / f"{batch}-director.json"
    report = dict(view=opts.view, warmup_frames=240, sampled_frames=360, runs=[])
    if opts.live:
        report["live"] = live_metrics(opts.live)
    print(summary, flush=True)
    os.environ.pop("TRUMANWORLD_DEMO_ADMIN_PASSWORD", None)
    for index in range(opts.runs):
        folder = out / f"{batch}-{index + 1}"
        try:
            metrics = measure(root, user, folder, opts.view)
            row = dict(run=folder.name, ok=True, **metrics)
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
            ue.event("run.end", ok=False, error_type=type(exc).__name__)
            row = dict(run=folder.name, ok=False, error=str(exc)[:700])
        report["runs"].append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
        summary.write_text(json.dumps(report, indent=2), encoding="utf-8")
    if not all(row["ok"] for row in report["runs"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
