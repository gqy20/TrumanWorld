"""Windows UE5.9 自动化入口。资产命令复用 backend 的 uv 环境。"""

import argparse
import csv
import json
import math
import statistics
from datetime import datetime, timezone
import re
import time
import traceback
import os
from pathlib import Path
import subprocess
import sys

from catalog import inventory
from live import Live
import replay
import snapshot

ROOT = Path(__file__).resolve().parents[2] / "unreal/TrumanWorldUE"
PROJECT = ROOT / "TrumanWorldUE.uproject"


def workspace_build():
    """Recognize the checkout and its dist/UE-Demo/Windows/Client copy only."""
    base = Path(__file__).resolve().parents[2]
    if base.parts[-4:] == ("dist", "UE-Demo", "Windows", "Client"):
        base = base.parents[3]
    if (base / "unreal/TrumanWorldUE/TrumanWorldUE.uproject").is_file():
        return base / "build"
    return None


def process_env():
    build = workspace_build()
    if build is None:
        return None
    temp = build / "temp"
    temp.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp))
    # Windows normalizes os.environ keys to uppercase, but the copied dict is case-sensitive.
    if "UE-ZenDataPath" not in os.environ:
        env["UE-ZenDataPath"] = str(build / "zen")
    return env


OUT = ROOT / "Saved/Automation"
MAP = "/Game/Generated/Automation/Sandbox"
WORLD = OUT / "world.json"
STEPS = (
    "doctor",
    "build",
    "import",
    "characters",
    "generate",
    "inspect",
    "test",
    "capture",
    "snapshot",
    "replay",
)


def engine_root():
    if os.getenv("UE_ROOT"):
        return Path(os.environ["UE_ROOT"]).resolve()
    for drive in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        for folder in ("Program Files/Epic Games", "Epic Games", "EPIC"):
            root = Path(f"{drive}:/{folder}/UE_5.9")
            if (root / "Engine/Build/Build.version").is_file():
                return root
    raise RuntimeError("未找到 UE5.9，请设置 UE_ROOT 指向含 Engine 的目录")


def event(kind, **fields):
    if RUN is None:
        return
    entry = dict(
        time=datetime.now(timezone.utc).isoformat(),
        schema_version=1,
        automation_run_id=RUN.name,
        run=RUN.name,
        step=CURRENT,
        event=kind,
        **fields,
    )
    with (RUN / "events.jsonl").open("a", encoding="utf-8") as file:
        print(json.dumps(entry, ensure_ascii=False), file=file)


RUN = None
CURRENT = ""
ERROR = re.compile(
    r"(?:^|: )(?:fatal )?error:|\berror (?:[A-Z]+\d+|:)|fatal error|Traceback |Assertion failed:|Unhandled Exception:|Result=\{Fail",
    re.I,
)


def diagnostic(line):
    match = re.search(r"\b(TW_[A-Z_]+)\b", line)
    if not match:
        return {}
    fields = {"code": match[1]}
    stamp = re.match(r"\[([\d.:-]+)\]", line)
    if stamp:
        fields["engine_time"] = stamp[1]
    body = line[match.end() :]
    for key, x, y, z in re.findall(
        r"\b(start|goal|bounds_min|bounds_max|position)=X=(-?\d+(?:\.\d+)?) "
        r"Y=(-?\d+(?:\.\d+)?) Z=(-?\d+(?:\.\d+)?)", body
    ):
        fields[key] = [float(x), float(y), float(z)]
    for key, value in re.findall(r"(\w+)=(\S+)", body):
        if (
            key in (
                "dropped", "over_50ms", "tick", "index", "playing", "stale", "agents", "frames", "segments",
                "entering", "partial", "waiting", "obstacles", "slots", "lens", "open",
                "live_version", "previous_tick", "angle", "rooms",
                "residents", "resident_assets", "near", "mid", "far", "lots", "tiles",
                "beds", "roads", "visible", "changed", "total", "standby", "seats",
                "barriers", "reachable", "duration", "audio", "muted", "rain", "instances",
            )
            and value.isdecimal()
        ):
            fields[key] = int(value)
        elif key in ("speed", "delta_cm", "seconds", "duration_s", "build_ms", "width_cm",
                     "rss_mib", "texture_mib", "ms", "wall_s", "game_fps", "capture_fps", "worst_ms") and re.fullmatch(
            r"\d+(?:\.\d+)?", value
        ):
            fields[key] = float(value)
        elif key == "agent" or (key == "id" and match[1].startswith((
            "TW_AGENT_", "TW_ANIMATION_", "TW_POSITION_", "TW_PATH", "TW_MOTION",
            "TW_ARRIVED", "TW_ROOM_", "TW_STATE_TREE", "TW_YIELD", "TW_AVOID", "TW_LIVE_FAILED",
            "TW_CAMERA_ANGLE", "TW_DIRECTOR_SHOT",
        ))):
            fields["agent_id"] = value
        elif key == "event":
            fields["interaction_id" if match[1] == "TW_STATE_TREE" else "event_id"] = value
        elif key in (
            "id", "request_id", "status", "from", "to", "reason", "clip", "view", "slot", "layout",
            "phase", "intent", "interaction", "location_id", "resource_id", "prop", "leg", "focus", "origin",
            "event_type", "order",
        ):
            fields[key] = value
    return fields


def process_memory(pid):
    try:
        import psutil
    except ImportError:
        # The standalone client ships only the standard library.
        return {}
    try:
        info = psutil.Process(pid).memory_info()
    except psutil.Error:
        return {}
    fields = {"working_mb": round(info.rss / 2**20, 2)}
    if hasattr(info, "private"):
        fields["private_mb"] = round(info.private / 2**20, 2)
    return fields


def execute(
    step, args, markers=(), timeout=900, *, context=None, expected_ticks=None, live=None, cwd=None
):
    # UE 5.9 loads Concert's clock-dependent challenge through both optional editor tools.
    if Path(args[0]).name == "UnrealEditor-Cmd.exe" and (
        "-NullRHI" in args or "-RenderOffscreen" in args
    ):
        args = [*args, "-DisablePlugins=AllToolsets,ConsoleVariables"]
    log = (RUN or OUT) / f"{step}.log"
    started = time.monotonic()
    common = dict(component=step, **(context or {}))
    event(
        "process.start",
        **common,
        executable=Path(args[0]).name,
        log=str(log),
        timeout_s=timeout,
    )
    missing = list(markers)
    ticks = []
    errors = warnings = number = 0
    first_errors = []
    warning_sources = {}
    first_warnings = {}
    frame = {}
    room = None
    crash = {}
    blocked = {}
    block_count = 0
    process = None
    pending = b""
    tail = ""
    timed_out = False
    completed = False
    heartbeat = started

    def consume_line(raw):
        nonlocal number, errors, warnings, tail, block_count, room
        number += 1
        line = raw.decode("utf-8", "replace").rstrip()
        tail = (tail + "\n" + line)[-1200:]
        missing[:] = [m for m in missing if m not in line]
        if crash and "[Callstack]" in line and len(crash["stack"]) < 6:
            crash["stack"].append(line.split("[Callstack]", 1)[1].strip()[:300])
        if ERROR.search(line):
            errors += 1
            if not crash and re.search(r"Assertion failed:|Fatal error:|Unhandled Exception:", line, re.I):
                crash.update(frame, line=number, message=line[:600], stack=[])
            if errors <= 4:
                first_errors.append(f"{number}: {line}"[:600])
                event("process.error", **common, **frame, line=number, message=line[:600])
        elif re.search(r"\bwarning\b(?!\(s\))", line, re.I):
            warnings += 1
            category = re.search(r"(Log\w+): Warning:", line)
            source = category[1] if category else "other"
            if source not in first_warnings:
                first_warnings[source] = dict(frame, line=number, message=line[:600])
            warning_sources[source] = warning_sources.get(source, 0) + 1
        # Keep frame samples in the raw log. Per-frame JSON writes bias the benchmark.
        if "TW_" in line and "Command Line" not in line and "TW_FRAME_TIME " not in line:
            detail = diagnostic(line)
            marker = detail.get("code")
            if marker == "TW_LIVE_BEGIN":
                frame.clear()
                frame.update(tick=detail.get("tick"), request_id=detail.get("request_id"))
            if marker == "TW_LIVE_APPLIED":
                ticks[:] = [detail["tick"]]
            if marker == "TW_FRAME_APPLIED" and expected_ticks is not None:
                ticks.append(detail.get("tick"))
            detail = frame | detail
            if marker == "TW_INTERACTIONS":
                room = detail.get("view")
            if room and marker in ("TW_RESERVE", "TW_OCCUPIED", "TW_USE", "TW_RETURN", "TW_RELEASE"):
                detail.setdefault("view", room)
            agent = detail.get("agent_id")
            if agent and marker in ("TW_ROOM_BLOCKED", "TW_PATH_BLOCKED"):
                block_count += 1
                blocked[agent] = dict(detail, line=number)
            elif agent and marker in ("TW_PATH", "TW_ROOM_ROUTE", "TW_AGENT_REMOVED"):
                # Older builds also emitted a zero-segment TW_PATH immediately after failure.
                if not detail.get("partial") and (frame or detail.get("segments")):
                    blocked.pop(agent, None)
            event("detail", **(common | detail), line=number, message=line[:1000])

    try:
        with log.open("wb") as stream, log.open("rb") as reader:
            process = subprocess.Popen(
                args, cwd=cwd or ROOT, stdout=stream, stderr=subprocess.STDOUT, env=process_env()
            )
            while True:
                try:
                    remaining = (
                        timeout - (time.monotonic() - started)
                        if timeout is not None
                        else 0.25
                    )
                    process.wait(timeout=max(0, min(0.25, remaining)))
                except subprocess.TimeoutExpired:
                    if timeout is not None and time.monotonic() - started >= timeout:
                        timed_out = True
                        process.kill()
                        process.wait()
                        event("process.timeout", **common, timeout_s=timeout)
                done = process.returncode is not None
                while chunk := reader.read(65536):
                    lines = (pending + chunk).split(b"\n")
                    pending = lines.pop()
                    for raw in lines:
                        consume_line(raw)
                if not done and live and not timed_out:
                    live.poll()
                if not done and time.monotonic() - heartbeat >= 10:
                    heartbeat = time.monotonic()
                    event(
                        "process.health",
                        **common,
                        **process_memory(process.pid),
                        elapsed_s=round(heartbeat - started, 3),
                        lines=number,
                        log_bytes=reader.tell(),
                        warnings=warnings,
                        errors=errors,
                        route_blocks=block_count,
                        blocked_agents=list(blocked),
                        last_applied_tick=ticks[-1] if ticks else None,
                    )
                if done:
                    if pending:
                        consume_line(pending)
                    break
        completed = True
    except Exception as exc:
        event("process.exception", **common, **frame, error_type=type(exc).__name__)
        raise
    finally:
        if process and process.poll() is None:
            process.kill()
            process.wait()
        code = process.returncode if process else None
        summary = dict(
            route_blocks=block_count,
            routes_ok=not blocked,
            unresolved_routes=list(blocked.values()),
        )
        if crash:
            event("process.crash", **common, **crash)
        event(
            "process.end",
            **common,
            **summary,
            ok=(
                completed and code == 0 and not timed_out and not errors and not missing
                and (expected_ticks is None or ticks == expected_ticks)
            ),
            exit_code=code,
            elapsed_s=round(time.monotonic() - started, 3),
            warnings=warnings,
            warning_sources=warning_sources,
            first_warnings=first_warnings,
            errors=errors,
            first_errors=first_errors,
            missing=missing,
            applied_ticks=ticks,
            log=str(log),
        )
    if timed_out:
        raise subprocess.TimeoutExpired(args, timeout)
    if expected_ticks is not None and ticks != expected_ticks:
        raise RuntimeError(f"{step}: 帧序列不一致 {ticks}, {first_errors}, 日志={log}")
    if code or missing or errors:
        raise RuntimeError(
            f"{step}: exit={code}, 缺少标记={missing}, 日志={log}\n{crash or first_errors or tail}"
        )
    return {"log": str(log), "warnings": warnings, **summary}


def check_png(path):
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or not data.endswith(
        b"IEND\xaeB`\x82"
    ):
        raise RuntimeError(f"截图缺失或损坏: {path}")


def verify_replay(folder, frames):
    data = (folder / "replay-final.json").read_bytes()
    actual = json.loads(data)
    expected = frames[-1]["agents"]
    if actual.pop("frames", None) != len(frames) or actual.keys() != expected.keys():
        raise RuntimeError("回放帧数或居民集合不一致")
    for key, state in expected.items():
        row = actual[key]
        if (
            row["clip"] != state["clip"].rsplit(".", 1)[-1]
            or not math.dist(row["position_cm"], state["position"]) <= 0.01
        ):
            raise RuntimeError(f"回放终态不符合计划: {key}")
    for i in range(3):
        check_png(folder / f"Replay{i:03}.png")
    return data


def tour_metrics(path):
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if [int(row["frame"]) for row in rows] != list(range(360)):
        raise ValueError("incomplete camera route")
    report = {}
    for key in ("ms", "gpu_ms", "draws", "primitives", "texture_mib"):
        values = sorted(float(row[key]) for row in rows)
        if any(not math.isfinite(v) or v < 0 for v in values):
            raise ValueError(f"invalid {key}")
        report[key] = (
            dict(median=statistics.median(values), p95=values[341]) if values[180] else None
        )
    if not report["ms"] or not report["draws"]:
        raise ValueError("missing RHI frame statistics")
    return report


def blender_path():
    repo = ROOT.parents[1]
    blender = Path(os.getenv("BLENDER", repo / ".tools/blender/blender.exe"))
    if not blender.is_file() and not os.getenv("BLENDER"):
        blender = next(
            (Path.home() / ".local/bin").glob("blender-5.2*/blender.exe"), blender
        )
    if not blender.is_file():
        raise FileNotFoundError(
            f"请将 BLENDER 设置为 Blender 5.2 的可执行文件路径: {blender}"
        )
    return blender.resolve()


def step(name, engine, fixture=snapshot.FIXTURE, opts=None):
    if name == "tripo":
        import props

        cache = OUT / "tripo"
        if opts.task_id:
            return props.record(cache, opts.prop, opts.task_id, opts.credits, opts.glb)
        return props.plan(cache, RUN, opts.budget, opts.references)
    binaries = engine / "Binaries"
    editor = binaries / "Win64/UnrealEditor-Cmd.exe"
    ubt = [
        binaries / "ThirdParty/DotNet/10.0/win-x64/dotnet.exe",
        binaries / "DotNET/UnrealBuildTool/UnrealBuildTool.dll",
    ]
    if name == "doctor":
        version = json.loads(
            (engine / "Build/Build.version").read_text(encoding="utf-8-sig")
        )
        if (version["MajorVersion"], version["MinorVersion"]) != (5, 9):
            raise RuntimeError("工程要求 UE5.9")
        for path in (PROJECT, editor, *ubt):
            if not path.is_file():
                raise FileNotFoundError(path)
        vswhere = (
            Path(os.environ["ProgramFiles(x86)"])
            / "Microsoft Visual Studio/Installer/vswhere.exe"
        )
        vs = subprocess.check_output(
            [
                vswhere,
                "-latest",
                "-products",
                "*",
                "-requires",
                "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                "-property",
                "installationPath",
                "-utf8",
            ],
            encoding="utf-8",
        ).strip()
        tools = (
            list((Path(vs) / "VC/Tools/MSVC").glob("*/bin/Hostx64/x64/cl.exe"))
            if vs
            else []
        )
        if not tools:
            raise RuntimeError("缺少 VS x64 C++ 工具链")
        return {
            "engine": str(engine),
            "vs": vs,
            "msvc": [p.parents[3].name for p in tools],
            **execute(
                name,
                [*ubt, "-Mode=ValidatePlatforms", "-Platforms=Win64"],
                ["Win64 VALID"],
            ),
        }
    if name == "build":
        execute(
            name,
            [
                *ubt,
                "TrumanWorldUEEditor",
                "Win64",
                "Development",
                f"-Project={PROJECT}",
                "-NoHotReloadFromIDE",
                "-WaitMutex",
                "-MaxParallelActions=3",
            ],
        )
    args = [
        editor,
        PROJECT,
        "-unattended",
        "-nop4",
        "-nosplash",
        "-nosound",
        "-stdout",
        "-FullStdOutLogOutput",
        "-UTF8Output",
    ]
    if name == "build":
        script = ROOT / "Content/Python/resident_tree.py"
        return execute(
            "resident-tree",
            [*args, "-run=pythonscript", f"-script={script}", "-NullRHI"],
            ["TW_RESIDENT_TREE_READY"],
        )
    if name == "characters":
        repo = ROOT.parents[1]
        blender = blender_path()
        execute(
            "blender",
            [
                "uv",
                "run",
                "--project",
                repo / "backend",
                "--no-sync",
                "python",
                repo / "scripts/assets/build_3d_character.py",
                "--scenario",
                "narrative_world",
                "--all-enabled",
                "--blender",
                blender.resolve(),
                "--output-root",
                OUT / "characters",
            ],
            ["TW_BLENDER_OK id=alice", "TW_BLENDER_OK id=bob"],
        )
        script = ROOT / "Content/Python/import_characters.py"
        return execute(
            name,
            [*args, "-run=pythonscript", f"-script={script}", "-NullRHI"],
            ["TW_CHARACTERS_IMPORTED"],
        )
    if name in ("assets", "import"):
        from demo_import import import_demo

        script = ROOT / "Content/Python/import_world.py"
        args.extend(["-run=pythonscript", f"-script={script}"])
        base = {}
        if not getattr(opts, "demo_only", False):
            rows = inventory(ROOT.parents[1])
            path = OUT / "assets.json"
            path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
            if name == "assets":
                return {
                    "catalog": str(path),
                    "count": len(rows),
                    "pointers": sum(r["state"] == "lfs_pointer" for r in rows),
                }
            if not any(r["source"] == "web" for r in rows):
                raise ValueError("无可导入的 Web GLB")
            # UE 5.9 requires a renderer to compile the procedural sea and ground materials.
            base = execute(name, [*args, "-AllowCommandletRendering", "-RenderOffscreen"],
                           ["TW_SEA_READY", "TW_MODELS_IMPORTED"])

        def invoke(index, keys):
            execute(
                f"demo-{index}",
                [*args, "-NullRHI", f"-TWDemoBatch={RUN.name}:{index}"],
                ["TW_DEMO_IMPORTED", *(f"TW_LOD_OK {k} " for k in keys)],
                context={"batch": index, "assets": keys},
            )

        return {
            **base,
            **import_demo(OUT, RUN, invoke, getattr(opts, "names", None)),
            "models": str(OUT / "models.json"),
        }
    if name in ("generate", "inspect"):
        script = ROOT / "Content/Python/sandbox.py"
        args.extend(["-run=pythonscript", f"-script={script}", "-NullRHI"])
        if name == "generate":
            args.append("-TWGenerate")
        result = execute(name, args, ["TW_SANDBOX_VERIFIED"])
        return {
            **result,
            "world": str(WORLD),
            "actors": len(json.loads(WORLD.read_text())["actors"]),
        }
    if name == "tour":
        script = ROOT / "Content/Python/prepare_tour.py"
        execute(
            "materials",
            [*args, "-run=pythonscript", f"-script={script}", "-NullRHI"],
            ["TW_MATERIALS_READY"],
        )
        report = {}
        for variant in ("baseline", "ism", "lean"):
            extra = ["-TWLean"] if variant != "baseline" else []
            if variant == "lean":
                extra += ["-TWMips", "-ExecCmds=r.Streaming.MipBias 1"]
            markers = ["TW_TOUR_DONE samples=360 saved=1"]
            if extra:
                markers.append("TW_ISM instances=")
            execute(
                variant,
                [
                    *args,
                    "/Game/Generated/Automation/Previews/CafeLOD",
                    "-game",
                    "-windowed",
                    "-ForceRes",
                    "-ResX=1920",
                    "-ResY=1080",
                    "-RenderOffscreen",
                    "-NoVSync",
                    "-TWTour",
                    f"-TWEvidence={RUN.name}",
                    *extra,
                ],
                markers,
            )
            report[variant] = tour_metrics(RUN / f"{variant}.csv")
            if "missing usage flag InstancedStaticMeshes" in (RUN / f"{variant}.log").read_text(
                encoding="utf-8", errors="replace"
            ):
                raise RuntimeError("ISM material fallback")
            for i in range(5):
                check_png(RUN / f"{variant}-{i}.png")
        (RUN / "tour.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report
    if name in ("compare", "cafe", "lod"):
        from pbr import batch
        from props import PROPS

        rows = batch(opts.folder, RUN, "ABCD" if name == "compare" else PROPS)
        event("batch.plan", assets=rows)
        if name == "lod":
            from pbr import LOD_BUDGETS, verify_lods

            (RUN / "budgets.json").write_text(json.dumps(LOD_BUDGETS), encoding="utf-8")
            execute(
                "blender-lods",
                [
                    blender_path(),
                    "--background",
                    "--factory-startup",
                    "--disable-autoexec",
                    "--python-exit-code",
                    "1",
                    "--python",
                    Path(__file__).with_name("blender_lods.py").resolve(),
                    "--",
                    RUN,
                ],
                ["TW_LODS_EXPORTED"],
            )
            verify_lods(RUN, rows)
        script = ROOT / "Content/Python/import_world.py"
        execute(
            "batch-import",
            [
                *args,
                "-run=pythonscript",
                f"-script={script}",
                f"-TWBatch={RUN.name}",
                "-NullRHI",
            ],
            ["TW_BATCH_IMPORTED"],
        )
        images = []
        views = ("Front", "Reverse") if name == "compare" else ("Cafe", "Counter")
        if name == "lod":
            views = ("LodGrid", "Cafe", "CafeLOD", "Counter", "CounterLOD")
        for view in views:
            execute(
                view,
                [
                    *args,
                    "/Game/Generated/Automation/Previews/" + view,
                    "-game",
                    "-windowed",
                    "-ResX=1920",
                    "-ResY=1080",
                    "-ForceRes",
                    "-TWCapture",
                    "-RenderOffscreen",
                    f"-TWEvidence={RUN.name}",
                ],
                ["TW_SANDBOX_READY", "TW_CAPTURE_PROCESSED"],
            )
            image = (RUN / "Sandbox.png").rename(RUN / (view + ".png"))
            check_png(image)
            from PIL import Image

            with Image.open(image) as shot:
                if shot.size != (1920, 1080) or not any(
                    b - a > 8 for a, b in shot.convert("RGB").getextrema()
                ):
                    raise ValueError("invalid batch render")
            images.append(str(image))
        return {"images": images}
    if name == "pbr":
        from pbr import prepare, verify_preview

        plan = prepare(opts.glb, RUN)
        event("pbr.plan", **plan)
        script = ROOT / "Content/Python/import_world.py"
        execute(
            "pbr-import",
            [
                *args,
                "-run=pythonscript",
                f"-script={script}",
                f"-TWPBR={RUN.name}",
                "-NullRHI",
            ],
            ["TW_PBR_IMPORTED"],
        )
        level = "/Game/Generated/Automation/Previews/P_" + plan["sha256"][:24]
        result = execute(
            "pbr-preview",
            [
                *args,
                level,
                "-game",
                "-windowed",
                "-ResX=960",
                "-ResY=540",
                "-ForceRes",
                "-TWCapture",
                "-RenderOffscreen",
                f"-TWEvidence={RUN.name}",
            ],
            ["TW_SANDBOX_READY", "TW_CAPTURE_PROCESSED"],
        )
        check_png(RUN / "Sandbox.png")
        (RUN / "Sandbox.png").rename(RUN / "PBR.png")
        verify_preview(RUN, plan)
        return {
            **result,
            "image": str(RUN / "PBR.png"),
            "report": str(RUN / "imported.json"),
        }
    cafe_models = None
    if name in ("live", "snapshot") and getattr(opts, "lod_run", None):
        if not re.fullmatch(r"\d{8}T\d{6}-\d{6}Z", opts.lod_run):
            raise ValueError("invalid LOD run")
        manifest = json.loads(
            (OUT / "runs" / opts.lod_run / "ue-lods.json").read_text(encoding="utf-8")
        )
        cafe_models = {
            k: manifest[k]["mesh"] for k in ("coffee_machine", "cup", "tv", "plant", "chair")
        }
    if name in ("live","snapshot"):
        characters = json.loads((OUT / "characters.json").read_text(encoding="utf-8"))
        if getattr(opts, "studio_cast", False):
            studio = json.loads((OUT / "StudioCast/imported.json").read_text(encoding="utf-8"))
            if studio.keys() != characters.keys() or any(
                studio[k]["clips"].keys() != characters[k]["clips"].keys() for k in characters
            ):
                raise ValueError("Studio 居民或动作清单不匹配")
            snapshot.add_resident_cast(studio, OUT)
            characters = studio
        elif getattr(opts, "alice_sample", False):
            sample = json.loads((OUT / "Alice-C/optimized/imported.json").read_text(encoding="utf-8"))
            if set(sample["clips"]) != set(characters["alice"]["clips"]):
                raise ValueError("Alice C 动作清单不匹配")
            characters["alice"] = sample
    showcase = getattr(opts,"showcase",False)
    benchmark = getattr(opts, "benchmark", False)
    recording = (showcase or getattr(opts, "playtest", False)) and not benchmark
    if recording or benchmark:
        import hud_video
        args.extend(hud_video.render_args(showcase, benchmark=benchmark))
        if benchmark and os.getenv("INSIGHTS") == "1":
            args.extend(["-trace=cpu,frame,file,bookmark,gpu", f"-tracefile={RUN / 'town.utrace'}"])
    else:
        args.extend(["-ResX=960", "-ResY=540", "-ForceRes"])
    if name == "live":
        args.append("-DisablePython")
        assets = [
            json.loads(path.read_text(encoding="utf-8"))
            for path in (snapshot.MAP, OUT / "models.json")
        ]
        factory = getattr(opts, "bridge", Live)
        bridge = factory(opts.api, opts.run_id, RUN, [*assets, characters, cafe_models], event, opts.duration)
        if getattr(opts, "role", None):
            args.extend(["-TWDirector", f"-TWPlayRole={opts.role}", "-ModelContextProtocolPort=18036"])
            if opts.duration:
                if getattr(opts, "guide_check", False):
                    args.append("-TWGuideCheck")
                    if getattr(opts, "model_check", False):
                        args.append("-TWModelDialogue")
                else:
                    args.append("-TWRetryCheck" if getattr(opts, "retry_check", False) else "-TWActionCheck")
        bridge.connect()
        args.extend(
            [
                "/Engine/Maps/Entry",
                "-game",
                "-windowed",
                "-TWLive",
                f"-TWEvidence={RUN.name}",
            ]
        )
        markers = ["TW_LIVE_APPLIED"]
        if recording:
            markers.append("TW_HUD_RECORD_DONE")
        if opts.film:
            args.append("-TWFilm")
            if getattr(opts, "portrait", False):
                args.append("-TWPortrait")
        if cafe_models:
            markers.append("TW_CAFE_CLEARANCE entrance=clear exit=clear counter=blocked")
        if opts.duration:
            args.append("-RenderOffscreen")
            markers.append("TW_LIVE_DONE")
        result = execute(
            name,
            args,
            markers,
            timeout=420 if showcase else opts.duration + 150 if opts.duration else None,
            context=dict(
                simulation_run_id=bridge.run,
                map_id=bridge.last["map_id"],
                map_content_hash=bridge.last["map_content_hash"],
            ),
            live=bridge,
        )
        if opts.duration:
            check_png(RUN / "Live.png")
            result["image"] = str(RUN / "Live.png")
        if opts.film:
            frames = sorted(RUN.glob("Motion*.png"))
            if not frames:
                raise RuntimeError("未采集到动作帧")
            check_png(frames[0])
            check_png(frames[-1])
            result["motion_frames"] = len(frames)
        return result
    if name == "replay":
        scene, warnings = replay.timeline(
            replay.encounter(json.loads(fixture.read_text(encoding="utf-8"))),
            json.loads(snapshot.MAP.read_text(encoding="utf-8")),
            json.loads((OUT / "models.json").read_text(encoding="utf-8")),
            json.loads((OUT / "characters.json").read_text(encoding="utf-8")),
        )
        scene["source"] = "synthetic_encounter"
        (RUN / "replay-scene.json").write_text(
            json.dumps(scene, indent=2), encoding="utf-8"
        )
        frames = scene["frames"]
        event(
            "replay.plan",
            source=scene["source"],
            simulation_run_id=scene["run"],
            simulation_run=scene["run"],
            frames=len(frames),
            duration_s=frames[-1]["seconds"],
            agents=len(frames[0]["agents"]),
            warnings=warnings,
        )
        args.extend(
            [
                "/Engine/Maps/Entry",
                "-game",
                "-windowed",
                "-ResX=960",
                "-ResY=540",
                "-ForceRes",
                "-RenderOffscreen",
                "-TWReplay",
                f"-TWEvidence={RUN.name}",
            ]
        )
        markers = [
            "TW_REPLAY_READY",
            f"TW_FRAME_APPLIED tick={frames[-1]['tick']}",
            "TW_REPLAY_DONE",
        ]
        finals = []
        for attempt in (1, 2):
            result = execute(
                f"replay{attempt}",
                args,
                markers,
                context={
                    "simulation_run_id": scene["run"],
                    "map_id": scene["map_id"],
                    "map_content_hash": scene["map_content_hash"],
                    "source": scene["source"],
                },
                expected_ticks=[f["tick"] for f in frames],
            )
            folder = RUN / f"replay{attempt}"
            folder.mkdir()
            for filename in (
                "replay-final.json",
                "Replay000.png",
                "Replay001.png",
                "Replay002.png",
            ):
                (RUN / filename).rename(folder / filename)
            finals.append(verify_replay(folder, frames))
        if finals[0] != finals[1]:
            raise RuntimeError("两次回放的最终状态不一致")
        images = sorted(RUN.glob("replay*/Replay*.png"))
        return {
            **result,
            "scene": str(RUN / "replay-scene.json"),
            "identical": True,
            "images": [str(p) for p in images],
        }
    if not (ROOT / "Content/Generated/Automation/Sandbox.umap").exists():
        raise RuntimeError("请先执行 generate")
    level = MAP
    image = RUN / "Sandbox.png"
    markers = ["TW_SANDBOX_READY"]
    context = {}
    if name == "snapshot":
        level = "/Engine/Maps/Entry"
        image = image.with_name("Snapshot.png")
        args.append("-TWSnapshot")
        if getattr(opts, "town_view", None):
            args.append(f"-TWTownView={opts.town_view}")
        scene = snapshot.project(
            *(
                json.loads(path.read_text(encoding="utf-8"))
                for path in (
                    fixture,
                    snapshot.MAP,
                    OUT / "models.json",
                )
            ),
            characters,
            cafe_models=cafe_models,
        )
        context = dict(
            simulation_run_id=scene["run"],
            map_id=scene["map_id"],
            map_content_hash=scene["map_content_hash"],
        )
        agents = sum(item["kind"] == "agent" for item in scene["items"])
        if cafe_models:
            markers.append("TW_CAFE_CLEARANCE entrance=clear exit=clear counter=blocked")
        places = len(scene["items"]) - agents
        event(
            "snapshot.plan",
            source=fixture.name,
            simulation_run_id=scene["run"],
            simulation_run=scene["run"],
            tick=scene["tick"],
            agents=agents,
            places=places,
        )
        (RUN / "scene.json").write_text(json.dumps(scene, indent=2), encoding="utf-8")
        markers.append(
            f"TW_SNAPSHOT_READY tick={scene['tick']} agents={agents} places={places} roads={len(scene['roads'])}"
        )
    args.extend([level, "-game", "-windowed"])
    if name == "test":
        args.extend(
            [
                "-NullRHI",
                "-ExecCmds=Automation RunTests TrumanWorld.",
                "-TestExit=Automation Test Queue Empty",
            ]
        )
        markers.append("Result={Success} Name={Sandbox}")
        markers.append("Result={Success} Name={StationClaims}")
        markers.append("Result={Success} Name={LiveEnvelope}")
        markers.append("Result={Success} Name={Streets}")
        markers.append("Result={Success} Name={Waypoint}")
        markers.append("Result={Success} Name={RoomLayout}")
        markers.append("Result={Success} Name={ResidentLabels}")
        markers.append("Result={Success} Name={ResidentBubbleMotion}")
        markers.append("Result={Success} Name={StoryCamera}")
        markers.append("Result={Success} Name={TownAtmosphere}")
    if name == "snapshot" and getattr(opts, "menu", False):
        args.extend(["-TWDirector", "-TWMenu", "-ModelContextProtocolPort=18036", "-TWHour=16", f"-TWEvidence={RUN.name}"])
        markers.append("TW_DESK_READY")
        if recording:
            markers.append("TW_HUD_RECORD_DONE")
        if opts.check:
            args.extend(["-TWMenuCheck", "-RenderOffscreen"])
            markers.append("TW_MENU_OK")
        return execute(name, args, markers, timeout=300 if opts.check or showcase else None, context=context)
    if name == "snapshot" and getattr(opts, "director_check", False):
        args.extend(["-TWDirector", "-TWDeskCheck", "-RenderOffscreen", f"-TWEvidence={RUN.name}"])
        markers.extend(["TW_DESK_READY", "TW_DESK_CHECK_OK"])
        result = execute(name, args, markers, context=context)
        images = [RUN / f"{view}.png" for view in (
            "Overview", "Follow", "Cafe", "Workbench", "Labels", "StoryTrace"
        )]
        if scene.get("town_society") is not None:
            images.extend(RUN / f"{view}.png" for view in (
                "Business", "Issues", "Contracts", "Organizations", "Projects"
            ))
        for path in images:
            check_png(path)
        return {**result, "images": [str(path) for path in images]}
    if name in ("capture", "snapshot"):
        args.extend(["-TWCapture", "-RenderOffscreen"])
        args.append(f"-TWEvidence={RUN.name}")
    result = execute(
        name, args, markers, timeout=None if name == "run" else 900, context=context
    )
    if name in ("capture", "snapshot"):
        check_png(image)
        result["image"] = str(image)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=(
            *STEPS,
            "assets",
            "run",
            "logs",
            "live",
            "pbr",
            "tripo",
            "check",
            "compare",
            "cafe",
            "lod",
            "tour",
        ),
    )
    global RUN, CURRENT
    parser.add_argument("--demo-only", action="store_true", help="import: 复用基础模型，仅增量导入 Demo")
    parser.add_argument("--names", nargs="+", help="import --demo-only: 指定已减面的 Demo ID")
    parser.add_argument("--run-id", help="live: 仿真 UUID；logs: 历史运行目录名")
    parser.add_argument("--lod-run", help="snapshot/live: 使用 lod 运行目录中的咖啡馆道具")
    parser.add_argument("--alice-sample", action="store_true", help="snapshot/live: 使用单独导入的 Alice C 样板")
    parser.add_argument("--studio-cast", action="store_true", help="snapshot/live: 使用 Studio 核心角色和已导入的普通居民")
    parser.add_argument("--director-check", action="store_true", help="snapshot: 离屏验证导演面板、鼠标与镜头")
    parser.add_argument("--town-view", type=str.capitalize, choices=("Island", "Garden", "Coast", "Lane", "Pier",
                                               "Home", "Flat", "Cafe", "Office", "Clinic", "Mall"),
                        help="snapshot: 全岛、住宅、海岸或后街")
    parser.add_argument("--film", action="store_true", help="live: 离屏记录动作序列，每秒最多 15 张 PNG")
    parser.add_argument("--portrait", action="store_true", help="live: 近景跟拍 Alice 样板")
    parser.add_argument(
        "--fixture",
        type=Path,
        default=snapshot.FIXTURE,
        help="snapshot: 本地 WorldSnapshot JSON",
    )
    parser.add_argument(
        "--api", default="http://127.0.0.1:18080/api", help="live: 后端 API 根地址"
    )
    parser.add_argument(
        "--duration", type=int, default=0, help="live: 离屏验收秒数，默认交互运行"
    )
    parser.add_argument(
        "--glb", type=Path, help="pbr: 本地内嵌贴图 GLB，默认使用校准样本"
    )
    parser.add_argument(
        "--folder", type=Path, help="compare/cafe/lod: 已命名的本地 GLB 目录"
    )
    parser.add_argument(
        "--references", type=Path, help="tripo: 五张本地 PNG 参考图目录，仅 dry-run"
    )
    parser.add_argument("--budget", type=int, default=200, help="tripo: 首批总积分上限")
    parser.add_argument("--task-id", help="tripo: 登记已有任务 UUID，不提交任务")
    parser.add_argument("--prop", help="tripo: 任务对应的道具 ID")
    parser.add_argument("--credits", type=int, help="tripo: 登记已扣积分")
    opts = parser.parse_args()
    if opts.demo_only and opts.command != "import":
        parser.error("--demo-only 仅用于 import")
    if opts.names and not opts.demo_only:
        parser.error("--names 需要 import --demo-only")
    if opts.command in ("compare", "cafe", "lod") and not opts.folder:
        parser.error("需要 --folder")
    if opts.command == "tripo":
        if not opts.task_id and (opts.glb or opts.prop or opts.credits is not None):
            parser.error("登记候选需要 --task-id")
        if opts.task_id and (opts.references or opts.budget != 200):
            parser.error("登记已有任务与计划参数不可混用")
    if opts.director_check and (opts.command != "snapshot" or opts.town_view or opts.lod_run):
        parser.error("--director-check 仅用于全镇 snapshot，不能指定固定机位或单独道具")
    if opts.town_view and (opts.command != "snapshot" or opts.lod_run):
        parser.error("--town-view 仅用于全镇 snapshot，不能与 --lod-run 同时使用")
    if opts.studio_cast and (opts.command not in ("snapshot", "live") or opts.alice_sample):
        parser.error("--studio-cast 仅用于 snapshot/live，不能与 --alice-sample 同时使用")
    if opts.portrait and not (opts.film and opts.alice_sample):
        parser.error("--portrait 需要 --film 和 --alice-sample")
    if opts.film and (opts.command != "live" or not 1 <= opts.duration <= 60):
        parser.error("--film 需要 live 和 1 至 60 秒的 --duration")
    if opts.command == "live" and (not opts.run_id or opts.duration < 0):
        parser.error("live 需要 --run-id UUID，--duration 不能为负")
    command = opts.command
    runs = OUT / "runs"
    if command == "logs":
        if opts.run_id and not re.fullmatch(r"[0-9TZ-]+", opts.run_id):
            raise ValueError("运行 ID 格式错误")
        path = (
            runs / opts.run_id
            if opts.run_id
            else max(runs.glob("*/events.jsonl"), default=None)
        )
        if not path:
            raise RuntimeError("尚无运行记录")
        if opts.run_id:
            path = path / "events.jsonl"
        print(path.read_text(encoding="utf-8"), end="")
        return
    RUN = runs / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S-%fZ")
    RUN.mkdir(parents=True)
    print(json.dumps({"run": RUN.name, "trace": str(RUN / "events.jsonl")}), flush=True)
    event("run.start", command=command)
    for name in STEPS if command == "check" else (command,):
        CURRENT = name
        started = time.monotonic()
        event("step.start")
        try:
            engine = Path() if name in ("assets", "tripo") else engine_root() / "Engine"
            data = step(name, engine, opts.fixture, opts)
        except Exception as exc:
            event(
                "step.failed",
                error_type=type(exc).__name__,
                error=str(exc),
                traceback=traceback.format_exc(),
                elapsed_s=round(time.monotonic() - started, 3),
            )
            event("run.end", ok=False)
            raise
        event("step.end", elapsed_s=round(time.monotonic() - started, 3), **data)
        print(
            json.dumps({"step": name, **data, "ok": True}, ensure_ascii=False),
            flush=True,
        )
    event("run.end", ok=True)


if __name__ == "__main__":
    try:
        main()
    except (
        OSError,
        RuntimeError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        subprocess.SubprocessError,
    ) as exc:
        print(
            json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False),
            file=sys.stderr,
        )
        sys.exit(1)
