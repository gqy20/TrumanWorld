"""Continuous UE viewport capture. Replay consumes archived public frames only."""

import json
import re
import shutil
import statistics
import subprocess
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


FPS = 30


class ArchivePlayback:
    """Stage validated snapshots at output frame numbers, independent of render latency."""

    def __init__(self, folder, frames, assets, event):
        files = sorted(
            (p for p in frames.glob("*.json") if p.stem.isdecimal()),
            key=lambda f: int(f.stem),
        )
        if not files:
            raise ValueError("Expected numbered town_replay frames")
        self.run = json.loads(files[0].read_text(encoding="utf8"))["run"]["id"]
        bridge = Live("http://127.0.0.1/api", self.run, folder, assets, event, 0)
        self.chapters = []
        self.frame_count = 0
        seen = {}
        for index, path in enumerate(files):
            data = json.loads(path.read_text(encoding="utf8"))
            if data["tick"] != int(path.stem) or data["run"]["id"] != self.run:
                raise ValueError(f"Inconsistent replay frame: {path.name}")
            scene = bridge.project(dict(data, run_status="running", simulation_speed=2))
            if not scene:
                raise ValueError(f"Stale replay frame: {path.name}")
            bridge.last = scene
            transitions = []
            for project in scene.get("town_society", {}).get("projects", []):
                state = (
                    project["status"],
                    project.get("site", 0),
                    project.get("complaints", 0),
                )
                if seen.get(project["id"]) != state:
                    transitions.append([project["id"], *state])
                    seen[project["id"]] = state
            frame = self.frame_count
            name = f"archive-{frame}.json" if index else "live.json"
            request = uuid4().hex
            (folder / name).write_text(
                json.dumps(dict(scene, request_id=request), allow_nan=False),
                encoding="utf8",
            )
            event(
                "replay.staged",
                request_id=request,
                tick=scene["tick"],
                simulation_run_id=self.run,
                frame=frame,
            )
            self.chapters.append(
                dict(tick=scene["tick"], seconds=frame / FPS, changes=transitions)
            )
            hold = 4.5 if transitions or index == len(files) - 1 else 1.6
            self.frame_count += round(FPS * hold)
        # A pre-archive binary must stop at its first poll instead of recording until timeout.
        (folder / "stop").touch()


def interval_metrics(intervals):
    gaps = sorted(intervals)
    if not gaps:
        return None
    elapsed = sum(gaps) / 1000
    if elapsed <= 0 or min(gaps) < 0:
        raise ValueError("Invalid frame intervals")
    return dict(
        intervals=len(gaps),
        seconds=round(elapsed, 3),
        fps=round(len(gaps) / elapsed, 3),
        median_ms=round(statistics.median(gaps), 3),
        p95_ms=round(gaps[(95 * len(gaps) - 1) // 100], 3),
        max_ms=round(gaps[-1], 3),
    )


def capture_metrics(times):
    """PNG completion intervals measure throughput, independent of game and playback FPS."""
    return interval_metrics((b - a) / 1e6 for a, b in zip(times, times[1:]))


def engine_metrics(folder, log_name="packaged.log"):
    log = folder / log_name
    if not log.exists():
        return None
    phases = {}
    collections_ms = []
    phase = "startup"
    with log.open(encoding="utf8", errors="replace") as lines:
        for line in lines:
            if gc := re.search(r"TW_GC ms=(\d+\.\d+)", line):
                collections_ms.append(float(gc[1]))
            if step := re.search(r"TW_TOUR_STEP stage=(\d+)", line):
                stage = int(step[1])
                phase = next((name for end, name in (
                    (1, "outage"), (11, "conversation"), (15, "street"),
                    (24, "cafe"), (26, "clock"), (28, "island"), (35, "director"),
                ) if stage <= end), "other")
            if match := re.search(r"TW_FRAME_TIME ms=(\d+\.\d+)", line):
                phases.setdefault(phase, []).append(float(match[1]))
    total = interval_metrics(t for values in phases.values() for t in values)
    if total and collections_ms:
        total["gc"] = dict(count=len(collections_ms), max_ms=max(collections_ms))
    if total and len(phases) > 1:
        total["phases"] = {
            name: dict(interval_metrics(values), over_50ms=sum(t > 50 for t in values))
            for name, values in phases.items()
        }
    return total


def encode_archive(folder, path, archive):
    from project_cache import encode_video

    frames = sorted(folder.glob("Motion*.png"), key=lambda p: int(p.stem[6:]))
    if (
        len(frames) != archive.frame_count
        or any(
            p.name != f"Motion{i:04d}.png" or not p.is_file()
            for i, p in enumerate(frames)
        )
        or any(folder.glob("archive-*.json"))
    ):
        raise ValueError("Incomplete archive playback; capture kept for diagnosis")
    capture = capture_metrics([p.stat().st_mtime_ns for p in frames])
    encode_video(folder, "Motion", FPS, path, archive.frame_count)
    index = dict(
        frames=archive.frame_count,
        seconds=archive.frame_count / FPS,
        fps=FPS,
        max_gap=1 / FPS,
        capture=capture,
        engine=engine_metrics(folder),
        timeline=archive.chapters,
    )
    path.with_suffix(".timeline.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=2), encoding="utf8"
    )
    return index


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


def encode(folder, path):
    frames = sorted(folder.glob("Motion*.png"), key=lambda p: int(p.stem[6:]))
    if len(frames) < 2 or any(int(p.stem[6:]) != i for i, p in enumerate(frames)):
        raise ValueError("Missing viewport frame; capture kept for diagnosis")
    times = [p.stat().st_mtime_ns for p in frames]
    capture = capture_metrics(times)
    chapters = live_chapters(folder) if (folder / "packaged.log").exists() else ()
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
        capture=capture,
        engine=engine_metrics(folder),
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
