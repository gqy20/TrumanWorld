"""Run isolated offscreen or explicit Shipping sessions. A separate player sends one JSON action per screenshot."""

import argparse
import base64
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

import hud_video
import stage_client

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "build/automation/playtests"
PROFILES = ("newcomer", "social", "director")
KEYS = {
    "enter": 13,
    "esc": 27,
    "tab": 9,
    "space": 32,
    "backspace": 8,
    **{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"},
}
TYPES = ("explore", "discovery", "attempt", "confusion", "blocked")


def dump(path, row):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(row, ensure_ascii=False), encoding="utf8")
    tmp.replace(path)


def append(path, row):
    with path.open("a", encoding="utf8") as stream:
        print(json.dumps(row, ensure_ascii=False), file=stream)


def command(row, size=(1280, 720)):
    action = row["action"]
    text = row["text"]
    if (
        not isinstance(text, str)
        or not 1 <= len(text.strip()) <= 160
        or row["type"] not in TYPES
    ):
        raise ValueError("Expected an observation of 1–160 characters and a known type")
    if action in ("click", "move", "scroll"):
        x, y = row["x"], row["y"]
        if (
            type(x) is not int
            or type(y) is not int
            or not (0 <= x < size[0] and 0 <= y < size[1])
        ):
            raise ValueError("Outside game")
        if action == "scroll":
            delta = row["delta"]
            if type(delta) is not int or not 1 <= abs(delta) <= 5:
                raise ValueError("Invalid scroll amount")
            return f"scroll {x} {y} {delta}"
        return f"{action} {x} {y}"
    if action == "type":
        body = row["value"]
        if (
            not isinstance(body, str)
            or not body.isprintable()
            or not 1 <= len(body) <= 120
        ):
            raise ValueError("Invalid message")
        return "type " + base64.b64encode(body.encode()).decode()
    if action == "key":
        return f"key {KEYS[row['key']]}"
    if action in ("observe", "wait", "success", "blocked"):
        return ""
    raise ValueError("Unknown action")


def step(folder):
    row = json.load(sys.stdin)
    if not (folder / "manifest.json").is_file() or (folder / "stop").exists():
        raise ValueError("No active player")
    info = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
    command(row, info["size"])
    request = folder / "request.json"
    answer = folder / "answer.json"
    if request.exists():
        raise RuntimeError("Previous action still pending")
    answer.unlink(missing_ok=True)
    dump(request, row)
    deadline = time.monotonic() + 180
    while not answer.exists():
        if (folder / "stop").exists():
            raise RuntimeError("Session ended before screenshot")
        if time.monotonic() >= deadline:
            raise TimeoutError("No response; check player status before resending")
        time.sleep(0.1)
    print(answer.read_text(encoding="utf8"))


def ready(folder):
    try:
        return bool((folder / "window").read_text().strip())
    except OSError:
        return False


def interact(folder, proc, start, size=(1280, 720), offscreen=False):
    request = folder / "request.json"
    count = stalled = 0
    while time.monotonic() - start < 600 and count < 50:
        if proc.poll() is not None:
            raise RuntimeError("Game exited before player finished")
        if not request.exists():
            time.sleep(0.15)
            continue
        row = json.loads(request.read_text(encoding="utf8"))
        payload = command(row, size)
        action = row["action"]
        if payload and not ready(folder):
            request.unlink()
            dump(folder / "answer.json", {"retry": "Loading, observe before acting"})
            continue
        if offscreen:
            deadline = time.monotonic() + 135
            while not ready(folder):
                if time.monotonic() > deadline or proc.poll() is not None:
                    raise RuntimeError("Offscreen viewport did not start")
                time.sleep(0.2)
        count += 1
        meta = dict(step=count, time=round(time.monotonic() - start, 2))
        if offscreen:
            marker = folder / "window"
            meta["segment"] = marker.read_text().strip()
            meta["elapsed"] = round(max(0, time.time() - marker.stat().st_mtime), 3)
        shot = f"screenshots/{count:03}.png"
        append(
            folder / "observations.jsonl",
            dict(**meta, type=row["type"], text=row["text"]),
        )
        if payload:
            tmp = folder / "input.tmp"
            tmp.write_text(payload, encoding="ascii")
            tmp.replace(folder / "input")
            deadline = time.monotonic() + 15
            while (folder / "input").exists():
                if proc.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("Input not acknowledged")
                time.sleep(0.04)
        time.sleep(3 if action == "wait" else 1.3)
        if action == "observe":
            deadline = time.monotonic() + 35
            while (
                not ready(folder)
                and time.monotonic() < deadline
                and proc.poll() is None
            ):
                time.sleep(0.25)
        # The recorder acknowledges only after closing this step's PNG.
        capture = folder / "capture"
        capture.touch()
        deadline = time.monotonic() + (130 if offscreen else 15)
        while capture.exists():
            if proc.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError("Screenshot not acknowledged")
            time.sleep(0.05)
        (folder / "latest.png").replace(folder / shot)
        extra = {
            k: row[k] for k in ("x", "y", "delta") if k in row and type(row[k]) is int
        }
        append(
            folder / "actions.jsonl",
            dict(**meta, action=action, screenshot=shot, **extra),
        )
        stalled = 0 if row["type"] == "discovery" else stalled + 1
        request.unlink()
        dump(
            folder / "answer.json",
            dict(screenshot=str(folder / shot), ready=ready(folder), step=count),
        )
        if action in ("blocked", "success"):
            return action
        if stalled >= 15:
            return "blocked"
    return "timeout"


def host(folder):
    import asyncio
    import play
    import live_demo
    import ue

    # Keep the existing lease and save handling, only change how the UE stage runs.
    stage = play.stage

    def render_stage(name, **opts):
        try:
            return stage(name, playtest=True, **opts)
        finally:
            (folder / "window").unlink(missing_ok=True)
            if ue.RUN:
                append(folder / "segments.jsonl", dict(run=ue.RUN.name))

    play.stage = render_stage
    os.environ["TW_PLAYTEST_DIR"] = str(folder)
    os.environ["TW_FFMPEG"] = str(hud_video.encoder())
    os.environ.pop("TW_PREVIEW", None)
    asyncio.run(
        live_demo.run(Path(os.environ["TRUMANWORLD_UE_USER_DIR"]), 0, play=play.game)
    )


def finalize(folder):
    import ue

    keys = [
        json.loads(line)["run"]
        for line in (folder / "segments.jsonl").read_text().splitlines()
    ]
    with (folder / "events.jsonl").open("wb") as log:
        for key in keys:
            with (ue.OUT / "runs" / key / "events.jsonl").open("rb") as source:
                shutil.copyfileobj(source, log)
    offsets = hud_video.combine(keys, folder / "gameplay.mp4")
    # Startup and teardown are not game frames. Align captions to each rendered segment.
    for name in ("actions", "observations"):
        path = folder / f"{name}.jsonl"
        rows = []
        for line in path.read_text(encoding="utf8").splitlines():
            row = json.loads(line)
            row["wall_time"] = row["time"]
            row["time"] = round(offsets[row["segment"]] + row["elapsed"], 3)
            rows.append(json.dumps(row, ensure_ascii=False))
        path.write_text("\n".join(rows) + "\n", encoding="utf8")


def record(exe, game, user, folder, profile, goal):
    folder.mkdir(parents=True)
    (folder / "screenshots").mkdir()
    for name in ("actions", "observations", "events"):
        (folder / f"{name}.jsonl").touch()
    saved = user / "Saved"
    saved.mkdir(parents=True)
    width, height, quality, fps = hud_video.settings()
    offscreen = exe is None
    if offscreen:
        launch = [
            sys.executable,
            "-X",
            "utf8",
            Path(__file__).resolve(),
            "host",
            "--run",
            folder.name,
        ]
    else:
        display = f"{(1280, 1600, 1920, 2560).index(width)}{('low', 'medium', 'high', 'epic').index(quality)}{int(fps == 60)}"
        (saved / "display.txt").write_text(display, encoding="ascii")
        launch = [
            exe,
            game,
            folder,
            hud_video.encoder(),
            str(width),
            str(height),
            str(fps),
        ]
    info = dict(
        run=folder.name,
        mode="offscreen" if offscreen else "shipping",
        size=[width, height],
        quality=quality,
        fps=fps,
        version=(
            "development-"
            + subprocess.check_output(
                ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True
            ).strip()
        )
        if offscreen
        else stage_client.PREVIEW,
        profile=profile,
        goal=goal,
        status="recording",
        outcome="timeout",
        duration=0,
    )
    manifest = folder / "manifest.json"
    start = time.monotonic()
    dump(manifest, info)
    print(folder, goal, flush=True)
    try:
        with subprocess.Popen(
            launch,
            env=dict(os.environ, TRUMANWORLD_UE_USER_DIR=str(user)),
        ) as proc:
            try:
                info["outcome"] = interact(
                    folder, proc, start, (width, height), offscreen
                )
            finally:
                (folder / "stop").touch()
                try:
                    code = proc.wait(timeout=155 if offscreen else 65)
                except subprocess.TimeoutExpired:
                    if proc.poll() is None:
                        subprocess.run(
                            [
                                Path(os.environ["SystemRoot"])
                                / "System32/taskkill.exe",
                                "/PID",
                                str(proc.pid),
                                "/T",
                                "/F",
                            ],
                            check=True,
                            timeout=10,
                        )
                    raise
                if code:
                    raise RuntimeError("Window recorder or preview failed")
        if offscreen:
            finalize(folder)
        info["status"] = "completed"
    finally:
        if info["status"] != "completed":
            info["status"] = "interrupted"
            for name in ("request.json", "input", "input.tmp"):
                (folder / name).unlink(missing_ok=True)
        info["duration"] = round(time.monotonic() - start, 2)
        dump(manifest, info)
        if not offscreen:
            with (folder / "events.jsonl").open("wb") as log:
                for src in sorted((saved / "Automation/runs").glob("*/events.jsonl")):
                    with src.open("rb") as stream:
                        shutil.copyfileobj(stream, log)


def process(folder):
    from playtest_media import render
    from playtest_report import report

    render(folder)
    report(folder)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode", choices=["one", "suite", "step", "report", "summary", "host"]
    )
    parser.add_argument("--run", default=os.getenv("RUN", ""))
    parser.add_argument(
        "--profile", choices=PROFILES, default=os.getenv("PROFILE", "newcomer")
    )
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,57}", args.run):
        parser.error("Provide a simple run name")
    if args.profile not in PROFILES or (args.mode == "suite" and len(args.run) > 47):
        parser.error("Invalid profile or suite name")
    base = OUT / args.run
    if args.mode == "host":
        host(base)
        return
    if args.mode == "step":
        step(base)
        return
    if args.mode == "report":
        process(base)
        return
    from playtest_report import GOALS, summary

    if args.mode == "summary":
        summary(
            sorted(p.parent for p in OUT.glob("*/manifest.json")),
            base.with_suffix(".md"),
        )
        return
    if sys.platform != "win32":
        parser.error("Shipping capture requires Windows")
    archive = (
        ROOT
        / f"dist/UE-Preview/TrumanWorld-{stage_client.PREVIEW}-Windows-x64-Portable.zip"
    )
    profiles = PROFILES if args.mode == "suite" else [args.profile]
    folders = [
        OUT / f"{args.run}-{p}" if args.mode == "suite" else base for p in profiles
    ]
    if any(f.exists() for f in folders):
        parser.error("Use a new run name to preserve prior evidence")
    visible = os.getenv("VISIBLE", "0")
    if visible not in ("0", "1"):
        parser.error("VISIBLE must be 0 or 1")
    width, *_ = hud_video.settings()
    if visible == "1":
        if width > 2560:
            parser.error("The Shipping launcher supports at most 2560x1440")
        stage_client.verify_preview(archive)
    with tempfile.TemporaryDirectory(
        dir=ROOT / "build/temp", prefix="playtest-"
    ) as temp:
        root = Path(temp)
        exe = None
        if visible == "1":
            with zipfile.ZipFile(archive) as z:
                z.extractall(root)
            exe = root / "Window.exe"
            compiler = (
                Path(os.environ["SystemRoot"])
                / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
            )
            subprocess.run(
                [
                    compiler,
                    "/nologo",
                    "/r:System.Drawing.dll",
                    f"/out:{exe}",
                    Path(__file__).with_name("PlaytestWindow.cs"),
                ],
                check=True,
            )
        for folder, profile in zip(folders, profiles, strict=True):
            record(
                exe,
                root / "TrumanWorld",
                root / profile,
                folder,
                profile,
                GOALS[profile],
            )
    for folder in folders:
        process(folder)
    summary(folders, base.with_suffix(".md"))


if __name__ == "__main__":
    main()
