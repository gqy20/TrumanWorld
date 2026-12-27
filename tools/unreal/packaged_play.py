"""Offline Win64 game host. Only the staged interpreter and the game are required."""

import argparse
import asyncio
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
import shutil
import sys
import tempfile

import package_demo as demo
import ue

ROOT = Path(__file__).resolve().parents[3]
RESOLUTIONS = ("1280x720", "1600x900", "1920x1080")
QUALITY = ("low", "medium", "high", "epic")


def graphics(resolution, quality, fps):
    if resolution not in RESOLUTIONS or fps not in (30, 60):
        raise ValueError("Unsupported resolution or FPS")
    width, height = resolution.split("x")
    level = QUALITY.index(quality)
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
        "-windowed",
        f"-ResX={width}",
        f"-ResY={height}",
        "-ForceRes",
        "-ExecCmds=" + ",".join([*settings, f"t.MaxFPS {fps}"]),
    ]


def stage(name, *, user, display, **opts):
    folder = ue.OUT / "runs" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S-%fZ")
    folder.mkdir(parents=True)
    ue.RUN, ue.CURRENT = folder, name
    print(folder, flush=True)
    ue.event("run.start", command=name)
    exe = ROOT / "TrumanWorldUE/Binaries/Win64/TrumanWorldUE.exe"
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
            args += ["-TWLive", f"-TWPlayRole={opts['role']}", "-TWFrameTimes"]
            markers = ["TW_LIVE_APPLIED"]
            if opts["duration"]:
                args.append("-TWActionCheck")
                markers.append("TW_LIVE_DONE")
        else:
            raise ValueError(name)
        automated = opts.get("check") or opts.get("duration") or opts.get("showcase")
        if automated:
            args += ["-RenderOffscreen", "-nosound", "-unattended"]
        if opts.get("showcase"):
            args += ["-TWShowcase", "-TWRecordHUD"]
            markers.append("TW_HUD_RECORD_DONE")
        ue.execute(
            name,
            args,
            markers,
            timeout=300 if automated else None,
            cwd=ROOT / "TrumanWorldUE",
            live=bridge,
        )
        if opts.get("duration"):
            ue.check_png(folder / "Live.png")
    except Exception:
        ue.event("run.end", ok=False)
        raise
    ue.event("run.end", ok=True)
    return folder


def check_host(api, password):
    import httpx
    import play

    with httpx.Client(
        base_url=api + "/",
        trust_env=False,
        timeout=60,
        headers={"X-Demo-Admin-Password": password},
    ) as host:
        saves = host.get("runs").raise_for_status().json()
        if saves:
            run = saves[0]["id"]
        else:
            run = (
                host.post(
                    "runs",
                    json=dict(
                        name="离线验证",
                        scenario_type="narrative_world",
                        auto_start=False,
                        ordinary_residents=0,
                    ),
                )
                .raise_for_status()
                .json()["id"]
            )
        for role in play.ROLES.values():
            base = f"runs/{run}/play/"
            token = (
                host.post(base + "sessions", json={"role": role})
                .raise_for_status()
                .json()["token"]
            )
            with httpx.Client(
                base_url=api + "/" + base,
                timeout=30,
                trust_env=False,
                headers={"Authorization": "Bearer " + token},
            ) as client:
                client.get("view").raise_for_status()
                client.delete("sessions/current").raise_for_status()
        print(f"Offline host OK. {len(saves)} previous saves, {len(play.ROLES)} roles.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resolution", choices=RESOLUTIONS, default="1280x720")
    parser.add_argument("--quality", choices=QUALITY, default="medium")
    parser.add_argument("--fps", type=int, choices=(30, 60), default=60)
    parser.add_argument("--check", choices=("host", "menu", "live", "showcase"))
    args = parser.parse_args()
    # -S skips site and .pth execution. Only import dependencies staged for this host.
    deps = ROOT / "Client/dependencies"
    sys.path[:0] = [str(deps), str(deps / "win32"), str(deps / "win32/lib")]
    import pywin32_bootstrap  # noqa: F401
    import live_demo
    import play

    user = demo.user_dir()
    ue.OUT = user / "Saved/Automation"
    display = graphics(
        args.resolution, args.quality, 30 if args.check == "showcase" else args.fps
    )
    # Private host process. The existing role/lease loop owns all menu and game decisions.
    play.stage = partial(stage, user=user, display=display)
    if args.check == "menu":
        play.menu([dict(name="海湾 01", agent_count=30, current_tick=14)], check=True)
        return
    if args.check == "showcase":
        import os

        os.environ["TW_FFMPEG"] = str(play.hud_video.encoder())
    callback = (
        check_host
        if args.check == "host"
        else partial(
            play.game, check=args.check == "live", showcase=args.check == "showcase"
        )
    )
    if args.check:
        temp = user / "Saved/Temp"
        temp.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=temp) as folder:
            asyncio.run(live_demo.run(Path(folder), 0, play=callback))
    else:
        import msvcrt

        folder = user / "Saved/LocalWorlds"
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / "host.lock").open("a+b") as lock:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            asyncio.run(live_demo.run(folder, 0, play=callback))


if __name__ == "__main__":
    main()
