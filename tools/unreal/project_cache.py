"""Inspect local development data and reclaim only known, disposable files."""

import argparse
import json
import os
import re
import stat
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EDITOR = "unreal/TrumanWorldUE/Saved/Automation"
RUNS = {
    "packaged": "build/automation/TrumanWorldUE/Saved/Automation/runs",
    "editor": f"{EDITOR}/runs",
}
AREAS = (
    "build/temp",
    "build/automation",
    "build/downloads",
    "build/zen",
    EDITOR,
    "logs",
    "tmp/root-caches",
    ".pytest_cache",
    ".ruff_cache",
    "backend/.pytest_cache",
    "backend/.ruff_cache",
)
FRAME = re.compile(r"(Frame|Motion)(\d{4,})\.png")


def checked(path):
    """Reject links, Windows junctions and other reparse points at every level."""
    current = ROOT
    for part in path.relative_to(ROOT).parts:
        if part == "..":
            raise ValueError(f"Unsafe path: {path}")
        current /= part
        info = current.lstat()
        if (
            stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0)
            & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise ValueError(f"Linked path: {current}")
    return info


def files(folder):
    if not folder.exists():
        return
    checked(folder)
    for path in folder.iterdir():
        if path.is_symlink() or path.is_junction():
            continue
        info = path.lstat()
        if stat.S_ISDIR(info.st_mode):
            yield from files(path)
        elif stat.S_ISREG(info.st_mode):
            yield path, info


def disposable(area, relative):
    if area == "logs":
        return len(relative.parts) == 1 and relative.match("dev_*.log")
    if area == "build/temp":
        return len(relative.parts) == 1 and relative.suffix in {".log", ".tmp"}
    if area == "tmp/root-caches":
        return relative.parts[0] in {".pytest_cache", ".ruff_cache"}
    return area.endswith((".pytest_cache", ".ruff_cache"))


def fingerprint(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def remove_unchanged(plan):
    for path, original in plan:
        if fingerprint(checked(path)) != fingerprint(original):
            raise ValueError(f"File changed: {path}")
    for path, original in plan:
        if fingerprint(checked(path)) != fingerprint(original):
            raise ValueError(f"File changed: {path}")
        path.unlink()


def inspect_cache(days, apply=False, logs_only=False):
    if days < 1:
        raise ValueError("Retention must be at least one day")
    cutoff = time.time() - days * 86400
    plan = []
    total_size = 0
    print("       MiB     files   eligible MiB   area")
    for area in ("logs",) if logs_only else AREAS:
        folder = ROOT / area
        size = count = eligible = frames = 0
        for path, info in files(folder):
            size += info.st_size
            count += 1
            if FRAME.fullmatch(path.name):
                frames += info.st_size
            if info.st_mtime < cutoff and disposable(area, path.relative_to(folder)):
                plan.append((path, info))
                eligible += info.st_size
        total_size += size
        detail = f" (protected frames: {frames / 2**20:.2f} MiB)" if frames else ""
        print(
            f"{size / 2**20:10.2f} {count:9} {eligible / 2**20:14.2f}   {area}{detail}"
        )
    total = sum(info.st_size for _, info in plan)
    print(
        f"{total_size / 2**30:.2f} GiB scanned, {len(plan)} eligible files older than {days} days, {total / 2**20:.2f} MiB"
    )
    if apply:
        remove_unchanged(plan)
        print("Removed eligible files.")
    return plan


def sequence(folder, series):
    checked(folder)
    frames = []
    for path in folder.iterdir():
        match = FRAME.fullmatch(path.name)
        if match and match[1] == series:
            info = checked(path)
            if not stat.S_ISREG(info.st_mode):
                raise ValueError(f"Not a frame: {path}")
            frames.append((path, info))
    frames.sort(key=lambda item: int(item[0].stem[len(series) :]))
    if not frames or any(
        path.name != f"{series}{i:04d}.png" for i, (path, _) in enumerate(frames)
    ):
        raise ValueError("Expected contiguous frames starting at 0000")
    return frames


def encode_video(folder, series, fps, video, count, *, verify_source=None):
    if video.exists():
        raise FileExistsError(video)
    with tempfile.TemporaryDirectory(dir=video.parent) as tmp:
        staged = Path(tmp) / "video.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-framerate",
                str(fps),
                "-start_number",
                "0",
                "-i",
                f"{series}%04d.png",
                "-frames:v",
                str(count),
                "-c:v",
                "libx264",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                staged,
            ],
            cwd=folder,
            check=True,
        )
        probe = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-count_frames",
                "-show_entries",
                "stream=nb_read_frames,duration",
                "-of",
                "json",
                staged,
            ],
            capture_output=True,
            check=True,
            text=True,
        )
        streams = json.loads(probe.stdout).get("streams", [])
        if probe.stderr or len(streams) != 1:
            raise ValueError(f"Video decode failed: {probe.stderr}")
        stream = streams[0]
        if (
            int(stream.get("nb_read_frames", 0)) != count
            or not abs(float(stream.get("duration", 0)) * fps - count) < 0.5
        ):
            raise ValueError("Decoded frame count or duration mismatch")
        if verify_source and not verify_source():
            raise ValueError("Recording changed during export")
        # Atomic publication without overwriting a concurrent export.
        os.link(staged, video)


def encode(source, run, series, fps, remove_frames):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}", run):
        raise ValueError("Expected a run ID, not a path")
    folder = ROOT / RUNS[source] / run
    frames = sequence(folder, series)
    out = ROOT / "dist/recordings"
    for directory in (out.parent, out):
        directory.mkdir(exist_ok=True)
        checked(directory)
    video = out / f"{source}-{run}-{series}.mp4"
    encode_video(
        folder,
        series,
        fps,
        video,
        len(frames),
        verify_source=lambda: len(sequence(folder, series)) == len(frames),
    )
    print(f"Verified {len(frames)} frames: {video}")
    if remove_frames:
        remove_unchanged(frames)
        print(f"Removed {len(frames)} source frames")
    return video


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    status = commands.add_parser("status")
    prune = commands.add_parser("prune", allow_abbrev=False)
    for command in (status, prune):
        command.add_argument("--days", type=int, default=14)
    prune.add_argument(
        "--apply", action="store_true", help="Delete eligible files after scanning"
    )
    prune.add_argument("--logs-only", action="store_true")
    movie = commands.add_parser("encode", allow_abbrev=False)
    movie.add_argument("run")
    movie.add_argument("--source", choices=RUNS, default="packaged")
    movie.add_argument("--series", choices=("Frame", "Motion"), required=True)
    movie.add_argument("--fps", type=int, required=True)
    movie.add_argument(
        "--remove-frames",
        action="store_true",
        help="Reclaim source only after verification",
    )
    args = parser.parse_args()
    try:
        if args.command == "encode":
            if not 1 <= args.fps <= 240:
                parser.error("--fps must be 1..240")
            encode(args.source, args.run, args.series, args.fps, args.remove_frames)
        elif args.command == "status":
            inspect_cache(args.days)
        else:
            plan = inspect_cache(args.days, args.apply, args.logs_only)
            if not args.apply:
                for path, _ in plan:
                    print(path.relative_to(ROOT))
                print("Preview only. Use --apply to remove eligible files.")
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Cache operation failed: {error}\n")


if __name__ == "__main__":
    main()
