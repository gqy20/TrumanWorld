"""Offline Win64 game host. Only the staged interpreter and the game are required."""

import argparse
import asyncio
import json
import os
import re
import subprocess
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
import shutil
import sys
import tempfile
import time

import package_demo as demo
import ue

ROOT = Path(__file__).resolve().parents[3]
RESOLUTIONS = ("1280x720", "1600x900", "1920x1080", "2560x1440")
QUALITY = ("low", "medium", "high", "epic")


def graphics(resolution, quality, fps, *, shipping=False):
    if resolution not in RESOLUTIONS or fps not in (30, 60):
        raise ValueError("Unsupported resolution or FPS")
    width, height = resolution.split("x")
    level = QUALITY.index(quality)
    window = ["-windowed", f"-ResX={width}", f"-ResY={height}", "-ForceRes"]
    if shipping:
        return [*window, f"-TWQuality={level}", f"-TWMaxFPS={fps}"]
    settings = [
        f"sg.{key}Quality {level}"
        for key in (
            "ViewDistance",
            "Shadow",
            "PostProcess",
            "Texture",
            "Effects",
            "Foliage",
            "AntiAliasing",
            "GlobalIllumination",
            "Reflection",
            "Shading",
        )
    ]
    return [
        *window,
        "-ExecCmds=" + ",".join([*settings, f"t.MaxFPS {fps}"]),
    ]


def performance(folder):
    """Compare consecutive minutes of an automated run, including the partial tail."""
    from recording import interval_metrics

    frames, minutes = [], []
    start = 0
    duration = 0.0
    with (folder / "packaged.log").open(encoding="utf8", errors="replace") as log:
        for line in log:
            match = re.search(r"TW_FRAME_TIME ms=([0-9.]+)", line)
            if not match:
                continue
            ms = float(match[1])
            frames.append(ms)
            duration += ms
            if duration >= 60000:
                minutes.append(interval_metrics(frames[start:]))
                start = len(frames)
                duration = 0.0
    if start < len(frames):
        minutes.append(interval_metrics(frames[start:]))
    result = interval_metrics(frames)
    if not result:
        raise RuntimeError("Missing frame times from packaged game")
    result.update(minutes=minutes, frames_over_100ms=sum(ms > 100 for ms in frames))
    memory = []
    with (folder / "events.jsonl").open(encoding="utf8") as events:
        for line in events:
            if "process.health" in line:
                row = json.loads(line)
                if row["event"] == "process.health" and "working_mb" in row:
                    memory.append(row["working_mb"])
    if memory:
        result.update(
            working_mb_first=memory[0],
            working_mb_last=memory[-1],
            working_mb_peak_sample=max(memory),
        )
    return result


def stage(name, *, user, display, **opts):
    folder = ue.OUT / "runs" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S-%fZ")
    folder.mkdir(parents=True)
    ue.RUN, ue.CURRENT = folder, name
    signal = None
    if not opts.get("check") and os.environ.get("TW_PREVIEW"):
        signal = Path(os.environ["TW_PREVIEW"]) / "stage"
        tmp = signal.with_suffix(".tmp")
        tmp.write_text(str(folder), encoding="utf8")
        tmp.replace(signal)
    print(folder, flush=True)
    ue.event("run.start", command=name, display=display)
    exe = demo.game_executable(ROOT)
    shipping = demo.is_shipping(ROOT)
    args = [
        exe,
        demo.ENTRY,
        *display,
        "-stdout",
        "-FullStdOutLogOutput",
        "-UTF8Output",
        f"-UserDir={user}",
        f"-TWEvidence={folder.name}",
        "-TWDirector",
    ]
    bridge = None
    try:
        if name == "snapshot":
            shutil.copyfile(ROOT / "scene.json", folder / "scene.json")
            (folder / "slots.txt").write_text("\n".join(opts["slots"]), encoding="utf8")
            args += ["-TWSnapshot", "-TWMenu", "-TWHour=16"]
            markers = ["TW_DESK_READY"]
            if opts.get("check"):
                args.append("-TWMenuCheck")
                markers.append("TW_MENU_OK")
        elif name == "live":
            models, cast = demo.read(ROOT / "bridge.json")
            bridge = opts["bridge"](
                opts["api"],
                opts["run_id"],
                folder,
                [demo.read(demo.snapshot.MAP), models, cast, None],
                ue.event,
                opts["duration"],
            )
            bridge.connect()
            args += ["-TWLive", f"-TWPlayRole={opts['role']}"]
            markers = ["TW_LIVE_APPLIED"]
            if opts["duration"]:
                args.append("-TWActionCheck")
                markers.append("TW_LIVE_DONE")
        else:
            raise ValueError(name)
        automated = opts.get("check") or opts.get("duration") or opts.get("showcase")
        if automated:
            args += ["-RenderOffscreen", "-nosound", "-unattended", "-TWFrameTimes"]
        if opts.get("showcase"):
            args += ["-TWShowcase", "-TWRecordHUD"]
            markers.append("TW_HUD_RECORD_DONE")
        timeout = None
        if automated:
            timeout = (
                420 if opts.get("showcase") else max(300, opts.get("duration", 0) + 180)
            )
        if name == "snapshot" and opts.get("preload"):
            with (folder / "packaged.log").open("wb") as log:
                process = subprocess.Popen(
                    args, cwd=ROOT / "TrumanWorldUE", stdout=log, stderr=subprocess.STDOUT,
                    env=ue.process_env(),
                )
            return folder, process
        ue.execute(
            "packaged",
            args,
            [] if shipping else markers,
            timeout=timeout,
            cwd=ROOT / "TrumanWorldUE",
            live=bridge,
        )
        if signal and ((folder/"choice.txt").exists() or (folder/"return.txt").exists()):
            signal.unlink(missing_ok=True)
        if shipping:
            demo.check_ready(folder, name)
        if automated and name == "live":
            metrics = performance(folder)
            (folder / "performance.json").write_text(
                json.dumps(
                    dict(metrics, display=display, requested_seconds=opts["duration"]),
                    indent=2,
                ),
                encoding="utf8",
            )
            ue.event("play.performance", **metrics)
            print(json.dumps(metrics), flush=True)
        if opts.get("duration"):
            ue.check_png(folder / "Live.png")
    except Exception:
        ue.event("run.end", ok=False)
        raise
    ue.event("run.end", ok=True)
    return folder


def check_host(api, password, *, save, restore=False, start=None):
    import httpx

    if start:
        start(api, password)
    with httpx.Client(
        base_url=api + "/",
        trust_env=False,
        timeout=60,
        headers={"X-Demo-Admin-Password": password},
    ) as host:
        saves = host.get("runs").raise_for_status().json()
        if not saves and not start and not restore:
            host.post(
                "runs",
                json=dict(
                    name="离线验证",
                    scenario_type="narrative_world",
                    auto_start=False,
                    ordinary_residents=0,
                ),
            ).raise_for_status()
            saves = host.get("runs").raise_for_status().json()
        if len(saves) != 1:
            raise RuntimeError("Expected exactly one isolated save")
        world = saves[0]
        run = world["id"]
        state = {k: world[k] for k in ("id", "agent_count", "current_tick")}
        if restore:
            if demo.read(save) != state:
                raise RuntimeError("Restored world differs from the saved town")
        else:
            if start and (world["current_tick"] <= 0 or world["status"] != "paused"):
                raise RuntimeError("Game did not pause and save the world")
            save.write_text(json.dumps(state), encoding="utf8")
        people = host.get(f"runs/{run}/world").raise_for_status().json()["agents"]
        resident = next(
            a["id"] for a in people if a.get("config_id") not in (None, "truman")
        )
        for role in ("observer", "truman", "director", "resident"):
            grant = {"role": role}
            if role == "resident":
                grant["agent_id"] = resident
            base = f"runs/{run}/play/"
            token = (
                host.post(base + "sessions", json=grant)
                .raise_for_status()
                .json()["token"]
            )
            with httpx.Client(
                base_url=api + "/" + base,
                timeout=30,
                trust_env=False,
                headers={"Authorization": "Bearer " + token},
            ) as client:
                view = client.get("view").raise_for_status().json()
                if view["role"] != role or (
                    role == "resident" and view["agent_id"] != resident
                ):
                    raise RuntimeError("Unexpected offline player identity")
                client.delete("sessions/current").raise_for_status()
        print(f"Offline host OK. {restore=}, 4 roles, {state=}", flush=True)


def wait_menu(folder, process, saves, api, password):
    import play

    try:
        while not (folder / "choice.txt").exists() and process.poll() is None:
            time.sleep(0.08)
        if process.returncode:
            raise RuntimeError(f"Menu exited with code {process.returncode}")
        demo.check_ready(folder, "snapshot")
        selected = play.menu_choice(folder, saves)
    except Exception:
        ue.event("run.end", ok=False)
        raise
    ue.event("run.end", ok=True)
    if selected:
        play.game(api, password, initial=selected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resolution", choices=RESOLUTIONS, default="1280x720")
    parser.add_argument("--quality", choices=QUALITY, default="medium")
    parser.add_argument("--fps", type=int, choices=(30, 60), default=60)
    parser.add_argument("--check", choices=("host", "menu", "live", "showcase"))
    parser.add_argument(
        "--duration", type=int, help="Seconds for a 30-resident --check live run"
    )
    parser.add_argument("--restore", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.duration is not None and (args.check != "live" or args.duration <= 0):
        parser.error(
            "--duration requires --check live and a positive number of seconds"
        )
    if demo.is_shipping(ROOT) and args.check not in (None, "host"):
        parser.error("Use a Development package for automation and recording")
    os.environ.pop("UE_ROOT", None)
    # -S skips site and .pth execution. Only import dependencies staged for this host.
    deps = ROOT / "Client/dependencies"
    sys.path[:0] = [str(deps), str(deps / "win32"), str(deps / "win32/lib")]
    import pywin32_bootstrap  # noqa: F401
    import live_demo
    import play

    user = demo.user_dir()
    ue.OUT = user / "Saved/Automation"
    display = graphics(
        args.resolution,
        args.quality,
        30 if args.check == "showcase" else args.fps,
        shipping=demo.is_shipping(ROOT),
    )
    # Private host process. The existing role/lease loop owns all menu and game decisions.
    play.stage = partial(stage, user=user, display=display)
    if args.check == "menu":
        play.menu([dict(name="海湾 01", agent_count=30, current_tick=14)], check=True)
        return
    if args.check == "showcase":
        os.environ["TW_FFMPEG"] = str(play.hud_video.encoder())
    if args.check:
        if args.restore:
            if args.check != "host" or not args.restore.is_file():
                parser.error("Expected the temporary test save")
            folder = args.restore.resolve().parent
            if (
                not folder.name.startswith("TW-verify-")
                or not (folder / "live.sqlite").is_file()
            ):
                parser.error("Expected an isolated database")
            asyncio.run(
                live_demo.run(
                    folder, 0, play=partial(check_host, save=args.restore, restore=True)
                )
            )
            return
        temp = user / "Saved/Temp"
        temp.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="TW-verify-", dir=temp) as folder:
            save = Path(folder) / "state.json"
            start = (
                None
                if args.check == "host"
                else partial(
                    play.game,
                    check=args.check == "live",
                    showcase=args.check == "showcase",
                )
            )
            if args.duration is not None:
                start = partial(play.game, check=True, check_seconds=args.duration)
            asyncio.run(
                live_demo.run(
                    Path(folder), 0, play=partial(check_host, save=save, start=start)
                )
            )
            subprocess.run(
                [
                    sys.executable,
                    "-EsSB",
                    "-X",
                    "utf8",
                    __file__,
                    "--check",
                    "host",
                    "--restore",
                    save,
                ],
                check=True,
                timeout=150,
            )
    else:
        from world_saves import locked, protect

        folder = user / "Saved/LocalWorlds"
        with locked(folder):
            rows = protect(folder)
            if not (os.environ.get("TW_PREVIEW") and demo.is_shipping(ROOT)):
                asyncio.run(live_demo.run(folder, 0, play=play.game))
                return
            saves = [
                dict(id=key, name=name, current_tick=tick, agent_count=count)
                for key, name, tick, count in rows
            ]
            menu, process = play.stage("snapshot", preload=True, slots=play.slot_labels(saves))
            try:
                start = partial(wait_menu, menu, process, saves)
                asyncio.run(live_demo.run(folder, 0, play=start))
            finally:
                if process.poll() is None:
                    try:
                        process.wait(timeout=10 if (menu / "choice.txt").exists() else 0)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()


if __name__ == "__main__":
    main()
