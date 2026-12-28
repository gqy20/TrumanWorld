"""Build a Win64 demo or preview or run its packaged snapshot / HTTP Live bridge."""

import argparse
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from uuid import uuid4

import snapshot
import ue
from live import Live
from workbench import Workbench
from intervention_history import refresh_history

ARCHIVE = ue.ROOT.parents[1] / "dist/UE-Demo"
ENTRY = "/Engine/Maps/Entry"
SOCIETY_TABS = ("business", "issues", "contracts", "organizations", "projects")


def user_dir():
    override = os.environ.get("TRUMANWORLD_UE_USER_DIR")
    if override:
        return Path(override).resolve()
    build = ue.workspace_build()
    base = Path(ue.__file__).resolve().parents[2]
    if base.parts[-4:] == ("dist", "UE-Preview", "Windows", "Client"):
        repo = base.parents[3]
        if (repo / "unreal/TrumanWorldUE/TrumanWorldUE.uproject").is_file():
            build = repo / "build"
    return (build / "automation" if build else Path(os.environ["LOCALAPPDATA"])) / "TrumanWorldUE"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def archive_dir(config):
    return ARCHIVE.parent / "UE-Preview" if config == "Shipping" else ARCHIVE


def build(config="Development"):
    archive = archive_dir(config)
    models = read(ue.OUT / "models.json")
    cast = read(ue.OUT / "StudioCast/imported.json")
    snapshot.add_resident_cast(cast, ue.OUT)
    scene = snapshot.project(read(snapshot.FIXTURE), read(snapshot.MAP), models, cast)
    if "reef" not in scene.get("street_props", {}):
        raise ValueError("Run the street LOD import before packaging")
    uat = ue.engine_root() / "Engine/Build/BatchFiles/RunUAT.bat"
    subprocess.run(
        [
            uat,
            "BuildCookRun",
            f"-project={ue.PROJECT}",
            "-noP4",
            "-unattended",
            "-platform=Win64",
            f"-clientconfig={config}",
            "-build",
            "-cook",
            f"-map={ENTRY}",
            "-stage",
            "-pak",
            "-package",
            "-prereqs",
            "-archive",
            f"-archivedirectory={archive}",
            "-utf8output",
        ],
        check=True,
        env=ue.process_env(),
    )
    root = archive / "Windows"
    if not (root / "TrumanWorldUE.exe").is_file():
        raise FileNotFoundError(root / "TrumanWorldUE.exe")
    (root / "scene.json").write_text(
        json.dumps(scene, allow_nan=False), encoding="utf-8"
    )
    (root / "bridge.json").write_text(json.dumps([models, cast]), encoding="utf-8")
    shutil.copyfile(Path(__file__).with_name("StartDemo.cmd"), root / "StartDemo.cmd")
    (root / "Director.cmd").write_text(
        '@call "%~dp0StartDemo.cmd" director\n', encoding="ascii"
    )
    from stage_client import stage_client

    stage_client(root)
    print(root / "Play.cmd")
    print(root / "Launch.cmd")


def game_executable(root):
    binaries = root / "TrumanWorldUE/Binaries/Win64"
    shipping = binaries / "TrumanWorldUE-Win64-Shipping.exe"
    return shipping if shipping.is_file() else binaries / "TrumanWorldUE.exe"


def is_shipping(root):
    return game_executable(root).name.endswith("-Shipping.exe")


def check_ready(run, mode):
    ready = run / "ready.txt"
    values = ready.read_text(encoding="utf8").split() if ready.is_file() else []
    if len(values) != 4 or values[0] != mode or not all(v.lstrip("-").isdigit() for v in values[1:]):
        raise RuntimeError(f"Invalid Shipping {mode} startup receipt: {ready}")
    shadow, texture, fps = map(int, values[1:])
    ue.event("shipping.ready", mode=mode, shadow=shadow, texture=texture, fps_limit=fps)
    return shadow, texture, fps


def launch(opts):
    root = opts.package.resolve()
    # Start the game directly so timeouts and exit codes refer to it, not the prerequisite bootstrap.
    exe = game_executable(root)
    if not exe.is_file():
        raise FileNotFoundError(exe)
    if is_shipping(root) and (
        opts.run_id or opts.record or opts.verify_story or opts.capture or opts.duration
        or opts.story not in (None, 600)
    ):
        raise ValueError("Shipping supports local play, snapshots and the ten-minute story only. Use Play.cmd or Launch.cmd.")
    user = user_dir()
    run = user / "Saved/Automation/runs" / uuid4().hex
    run.mkdir(parents=True)
    ue.RUN, ue.CURRENT = run, "packaged"
    print(run, flush=True)
    release = root / "Release.json"
    ue.event(
        "run.start", view=opts.view, director=opts.director, duration_s=opts.duration,
        package_version=read(release)["version"] if release.is_file() else None,
    )
    # The bridge alone may need this header. Never pass it to the game process.
    password = os.environ.pop("TRUMANWORLD_DEMO_ADMIN_PASSWORD", None)
    try:
        result = run_game(opts, root, exe, user, run, password)
    except Exception as exc:
        ue.event("step.failed", error_type=type(exc).__name__, error=str(exc)[:1200])
        ue.event("run.end", ok=False)
        raise
    finally:
        if password is not None:
            os.environ["TRUMANWORLD_DEMO_ADMIN_PASSWORD"] = password
    ue.event("run.end", ok=True, **result)
    print(json.dumps(result, ensure_ascii=False), flush=True)


def local_api(url):
    match = re.fullmatch(r"http://127\.0\.0\.1:([0-9]{1,5})/api/?", url)
    return bool(match and 1 <= int(match[1]) <= 65535)


def run_game(opts, root, exe, user, run, password):
    args = [
        exe,
        ENTRY,
        "-windowed",
        "-ResX=1600" if opts.record else "-ResX=1920",
        "-ResY=900" if opts.record else "-ResY=1080",
        "-stdout",
        "-FullStdOutLogOutput",
        "-UTF8Output",
        f"-UserDir={user}",
        f"-TWEvidence={run.name}",
    ]
    if opts.hour is not None:
        args.append(f"-TWHour={opts.hour}")
    if opts.view:
        args.append(f"-TWTownView={opts.view}")
    if opts.director:
        args.append("-TWDirector")
        if opts.society:
            tab = SOCIETY_TABS.index(opts.society)
            args.append(f"-TWSociety={tab}")
    if opts.story:
        args.extend(["-TWDemo", f"-TWDemoSeconds={opts.story}", "-TWDemoExit"])
    bridge = None
    if opts.record:
        from recording import output_check
        output_check(opts.record)
        args.extend(["-TWFilm", "-TWFrameTimes"])
        if not opts.archive_frames:
            args.append("-ExecCmds=t.MaxFPS 30")
    if opts.archive_frames:
        from recording import FPS, ArchivePlayback

        if not shutil.which("ffprobe"):
            raise RuntimeError("ffprobe not found")
        models, cast = read(root / "bridge.json")
        bridge = ArchivePlayback(
            run, opts.archive_frames, [read(snapshot.MAP), models, cast, None], ue.event
        )
        args.extend(
            ["-TWLive", "-UseFixedTimeStep", f"-FPS={FPS}", f"-TWArchiveFrames={bridge.frame_count}"]
        )
        markers = ["TW_LIVE_APPLIED", "TW_LIVE_DONE"]
    elif opts.run_id:
        models, cast = read(root / "bridge.json")
        bridge = Live(
            opts.api,
            opts.run_id,
            run,
            [read(snapshot.MAP), models, cast, None],
            ue.event,
            opts.duration,
        )
        args.append("-TWLive")
        markers = ["TW_LIVE_APPLIED"]
        demo = os.environ.pop("TRUMANWORLD_DEMO_RUN", None)
        isolated = demo == f"{opts.api}/runs/{bridge.run}"
        verify = os.environ.pop("TRUMANWORLD_VERIFY_WORKBENCH", "")
        if opts.director and local_api(opts.api) and (isolated or opts.allow_control):
            bridge.workbench = Workbench(
                bridge, password if opts.allow_control else None, user / "Saved/Automation/director.sqlite"
            )
            if isolated and verify in ("1", "2"):
                args.append("-TWWorkbenchCheck")
                markers.append("TW_WORKBENCH_CHECK_OK")
                if verify == "2":
                    args.append("-TWControlCheck")
                    markers.append("TW_CONTROL_CHECK_OK")
        elif opts.director:
            bridge.read_history = refresh_history
        bridge.connect()
        if opts.duration:
            markers.append("TW_LIVE_DONE")
    else:
        scene = read(opts.scene or root / "scene.json")
        if (
            not isinstance(scene, dict)
            or not isinstance(scene.get("items"), list)
            or not 1 <= len(scene["items"]) <= 512
            or not isinstance(scene.get("roads"), list)
            or len(scene["roads"]) > 2048
        ):
            raise ValueError("expected a projected scene.json, not an API snapshot")
        (run / "scene.json").write_text(
            json.dumps(scene, allow_nan=False), encoding="utf-8"
        )
        args.append("-TWSnapshot")
        markers = ["TW_SNAPSHOT_READY"]
        if opts.capture:
            args.append("-TWCapture")
            markers.append("TW_CAPTURE_PROCESSED")
    if opts.story:
        markers.append("TW_DEMO_DONE source=script cues=23")
    if opts.verify_story:
        markers.extend(
            [
                "TW_DOOR_WALK room=Home entering=0",
                "TW_DOOR_WALK room=Cafe entering=1",
                "TW_DOOR_WALK room=Cafe entering=0",
                "TW_CUP state=reach",
                "TW_CUP state=lift",
                "TW_CUP state=placed",
                "TW_CUP state=returned",
            ]
        )
    smoke = opts.capture or opts.duration or opts.verify_story or opts.record
    if smoke:
        args.extend(["-RenderOffscreen", "-unattended", "-nosound"])
    seconds = bridge.frame_count * 2 if opts.archive_frames else opts.duration + (opts.story or 0)
    if opts.story and os.environ.get("TW_PREVIEW"):
        (Path(os.environ["TW_PREVIEW"]) / "stage").write_text(str(run), encoding="utf8")
    result = ue.execute(
        "packaged",
        args,
        [] if is_shipping(root) else markers,
        timeout=seconds + 180 if smoke else None,
        cwd=root / "TrumanWorldUE",
        live=None if opts.archive_frames else bridge,
        context={"simulation_run_id": bridge.run} if bridge else None,
    )
    if is_shipping(root):
        check_ready(run, "snapshot")
    if opts.archive_frames:
        from recording import encode_archive
        result["recording"] = encode_archive(run, opts.record, bridge)
    elif opts.record:
        from recording import encode
        result["recording"] = encode(run, opts.record)
    if opts.capture or opts.duration or opts.archive_frames:
        ue.check_png(run / ("Live.png" if bridge else "Snapshot.png"))
    return result


def parse_args(args=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("build", "release"):
        commands.add_parser(action).add_argument(
            "--config", choices=("Development", "Shipping"), default="Development"
        )
    game = commands.add_parser("launch")
    game.add_argument("--package", type=Path, default=ARCHIVE / "Windows")
    mode = game.add_mutually_exclusive_group()
    mode.add_argument("--scene", type=Path)
    mode.add_argument("--run-id")
    mode.add_argument("--archive-frames",type=Path,help="Replay town_replay frames through UE with no network")
    game.add_argument("--record",type=Path,help="Record UE viewport and director UI to a new MP4")
    game.add_argument("--api", default="http://127.0.0.1:18080/api")
    game.add_argument("--hour", type=float)
    game.add_argument(
        "--view",
        choices=(
            "Island",
            "Coast",
            "Pier",
            "Lane",
            "Garden",
            "Home",
            "Flat",
            "Cafe",
            "Office",
            "Clinic",
            "Mall",
        ),
    )
    game.add_argument("--director", action="store_true")
    game.add_argument("--society", choices=SOCIETY_TABS,
                      help="Open the director's town society tab")
    game.add_argument(
        "--allow-control", action="store_true",
        help="Enable director writes for this local run only (127.0.0.1)",
    )
    game.add_argument(
        "--story", type=int, nargs="?", const=600, help="Play scripted demo in seconds"
    )
    game.add_argument(
        "--verify-story", action="store_true", help="Run --story offscreen"
    )
    game.add_argument(
        "--capture", action="store_true", help="Offscreen snapshot and exit"
    )
    game.add_argument(
        "--duration", type=int, default=0, help="Offscreen Live seconds and exit"
    )
    opts = parser.parse_args(args)
    if opts.action != "launch":
        return opts
    if opts.archive_frames and (not opts.record or opts.duration or opts.capture or opts.story or opts.allow_control):
        parser.error("--archive-frames requires --record and is read-only")
    if opts.record and not (opts.archive_frames or (opts.run_id and opts.duration)):
        parser.error("--record requires --archive-frames or a timed Live run")
    if opts.society:
        opts.director = True
    if opts.allow_control and not (opts.run_id and opts.director and local_api(opts.api)):
        parser.error("--allow-control requires --run-id, --director and http://127.0.0.1:PORT/api")
    if opts.hour is not None and not 0 <= opts.hour < 24:
        parser.error("--hour requires 0 <= hour < 24")
    if opts.view and (opts.director or opts.story):
        parser.error("--view needs a fixed camera")
    if opts.story is not None and (
        not 1 <= opts.story <= 3600
        or opts.run_id
        or opts.director
        or opts.hour is not None
        or opts.capture
    ):
        parser.error("--story requires 1..3600 seconds and a standalone snapshot")
    if opts.verify_story and not opts.story:
        parser.error("--verify-story requires --story")
    if (
        opts.duration < 0
        or (opts.duration and not opts.run_id)
        or (opts.capture and opts.run_id)
    ):
        parser.error(
            "use --capture for a snapshot or --run-id ID --duration seconds for Live"
        )
    return opts


def main():
    opts = parse_args()
    if opts.action == "build":
        build(opts.config)
    elif opts.action == "release":
        from stage_client import portable

        portable(archive_dir(opts.config) / "Windows")
    else:
        launch(opts)


if __name__ == "__main__":
    main()
