"""Continuous UE viewport capture. Replay consumes archived public frames only."""

import json
import re
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from live import Live


def output_check(path: Path):
    if (
        path.suffix.lower() != ".mp4"
        or path.exists()
        or path.with_suffix(".timeline.json").exists()
    ):
        raise ValueError("Choose an unused .mp4 output path")
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg not found")
    path.parent.mkdir(parents=True, exist_ok=True)


class ArchivePlayback:
    """Do not advance the archive until UE has consumed the current frame."""

    def __init__(self, folder, frames, assets, event):
        self.files = sorted(
            (p for p in frames.glob("*.json") if p.stem.isdecimal()),
            key=lambda f: int(f.stem),
        )
        if not self.files:
            raise ValueError("Expected numbered town_replay frames")
        self.folder = folder
        self.run = json.loads(self.files[0].read_text(encoding="utf8"))["run"]["id"]
        self.bridge = Live("http://127.0.0.1/api", self.run, folder, assets, event, 0)
        self.index = 0
        self.deadline = None
        self.chapters = []
        self.seen = {}
        self.event = event

    def poll(self):
        target = self.folder / "live.json"
        if target.exists() or (self.folder / "stop").exists():
            return
        now = time.monotonic()
        if self.index:
            if self.deadline is None:
                last = self.bridge.last
                transitions = []
                for p in last.get("town_society", {}).get("projects", []):
                    state = (p["status"], p.get("site", 0), p.get("complaints", 0))
                    if self.seen.get(p["id"]) != state:
                        transitions.append([p["id"], *state])
                        self.seen[p["id"]] = state
                self.chapters.append(
                    dict(tick=last["tick"], changes=transitions, wall_ns=time.time_ns())
                )
                self.deadline = now + (
                    4.5 if transitions or self.index == len(self.files) else 1.6
                )
            if now < self.deadline:
                return
        if self.index == len(self.files):
            (self.folder / "stop").touch()
            return
        path = self.files[self.index]
        data = json.loads(path.read_text(encoding="utf8"))
        if data["tick"] != int(path.stem) or data["run"]["id"] != self.run:
            raise ValueError(f"Inconsistent replay frame: {path.name}")
        # Offline snapshots use created/paused clocks. Animate between recorded states only.
        scene = self.bridge.project(
            dict(data, run_status="running", simulation_speed=2)
        )
        if not scene:
            raise ValueError(f"Stale replay frame: {path.name}")
        request = uuid4().hex
        temp = self.folder / "live.tmp"
        temp.write_text(
            json.dumps(dict(scene, request_id=request), allow_nan=False),
            encoding="utf8",
        )
        temp.replace(target)
        self.bridge.last = scene
        self.index += 1
        self.deadline = None
        self.event(
            "replay.published",
            request_id=request,
            tick=data["tick"],
            simulation_run_id=self.run,
        )


def live_chapters(folder):
    """Use UE's UTC apply time, not the earlier HTTP request time."""
    for line in (
        (folder / "packaged.log")
        .read_text(encoding="utf8", errors="replace")
        .splitlines()
    ):
        match = re.match(r"\[([0-9.:\-]+)\].*TW_LIVE_APPLIED tick=(\d+)", line)
        if match:
            stamp = datetime.strptime(match[1], "%Y.%m.%d-%H.%M.%S:%f").replace(
                tzinfo=timezone.utc
            )
            yield dict(
                tick=int(match[2]), wall_ns=int(stamp.timestamp() * 1e9), changes=[]
            )


def encode(folder, path, chapters=()):
    frames = sorted(folder.glob("Motion*.png"), key=lambda p: int(p.stem[6:]))
    if len(frames) < 2 or any(int(p.stem[6:]) != i for i, p in enumerate(frames)):
        raise ValueError("Missing viewport frame; capture kept for diagnosis")
    times = [p.stat().st_mtime_ns for p in frames]
    if not chapters and (folder / "packaged.log").exists():
        chapters = live_chapters(folder)
    # PNG writes can slow down a loaded GPU. Preserve their observed duration.
    manifest = folder / "capture.ffconcat"
    with manifest.open("w", encoding="ascii") as out:
        out.write("ffconcat version 1.0\n")
        for a, b, f in zip(times, times[1:], frames, strict=False):
            out.write(f"file {f.name}\nduration {max((b - a) / 1e9, 0.001):.6f}\n")
        out.write(f"file {frames[-1].name}\n")
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-nostdin",
            "-n",
            "-f",
            "concat",
            "-i",
            str(manifest),
            "-vf",
            "fps=24,format=yuv420p",
            "-c:v",
            "libx264",
            "-threads",
            "4",
            "-preset",
            "veryfast",
            "-crf",
            "19",
            "-movflags",
            "+faststart",
            str(path),
        ],
        check=True,
    )
    index = dict(
        frames=len(frames),
        seconds=round((times[-1] - times[0]) / 1e9, 3),
        max_gap=round(
            max(b - a for a, b in zip(times, times[1:], strict=False)) / 1e9, 3
        ),
        timeline=[
            dict(
                tick=c["tick"],
                seconds=max(0, round((c["wall_ns"] - times[0]) / 1e9, 2)),
                changes=c["changes"],
            )
            for c in chapters
        ],
    )
    path.with_suffix(".timeline.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=2), encoding="utf8"
    )
    return index
