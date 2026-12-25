"""Windows UE5.9 自动化入口。只依赖 Python 标准库。"""

import argparse
import json
from datetime import datetime, timezone
import re
import time
import traceback
import os
from pathlib import Path
import subprocess
import sys

from catalog import inventory
import replay
import snapshot

ROOT = Path(__file__).resolve().parents[2] / "unreal/TrumanWorldUE"
PROJECT = ROOT / "TrumanWorldUE.uproject"
OUT = ROOT / "Saved/Automation"
MAP = "/Game/Generated/Automation/Sandbox"
PNG = ROOT / "Saved/Screenshots/WindowsEditor/Sandbox.png"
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
    r": (?:fatal )?error:|\berror (?:[A-Z]+\d+|:)|fatal error|Traceback |Assertion failed:|Result=\{Fail",
    re.I,
)


def execute(step, args, markers=(), timeout=900):
    log = (RUN or OUT) / f"{step}.log"
    started = time.monotonic()
    event(
        "process.start",
        component=step,
        executable=Path(args[0]).name,
        log=str(log),
        timeout_s=timeout,
    )
    result = None
    try:
        with log.open("wb") as stream:
            result = subprocess.run(
                args, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT, timeout=timeout
            )
    finally:
        text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
        errors = []
        warnings = 0
        for n, line in enumerate(text.splitlines(), 1):
            if ERROR.search(line):
                errors.append(f"{n}: {line}")
            elif "warning" in line.lower():
                warnings += 1
            if "TW_" in line and "Command Line" not in line:
                event("detail", component=step, line=n, message=line[:1000])
        missing = [m for m in markers if m not in text]
        event(
            "process.end",
            component=step,
            exit_code=result.returncode if result else None,
            elapsed_s=round(time.monotonic() - started, 3),
            warnings=warnings,
            errors=len(errors),
            first_errors=[line[:600] for line in errors[:4]],
            missing=missing,
            log=str(log),
        )
    if result.returncode or missing or errors:
        detail = "\n".join(errors)[:2000] or text[-1200:]
        raise RuntimeError(
            f"{step}: exit={result.returncode}, 缺少标记={missing}, 日志={log}\n{detail}"
        )
    return {"log": str(log), "warnings": warnings}


def step(name, engine, fixture=snapshot.FIXTURE):
    binaries = engine / "Binaries"
    editor = binaries / "Win64/UnrealEditor-Cmd.exe"
    ubt = [
        binaries / "ThirdParty/DotNet/10.0/win-x64/dotnet.exe",
        binaries / "DotNET/UnrealBuildTool/UnrealBuildTool.dll",
    ]
    if name == "doctor":
        version = json.loads((engine / "Build/Build.version").read_text(encoding="utf-8-sig"))
        if (version["MajorVersion"], version["MinorVersion"]) != (5, 9):
            raise RuntimeError("工程要求 UE5.9")
        for path in (PROJECT, editor, *ubt):
            if not path.is_file():
                raise FileNotFoundError(path)
        vswhere = (
            Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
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
        tools = list((Path(vs) / "VC/Tools/MSVC").glob("*/bin/Hostx64/x64/cl.exe")) if vs else []
        if not tools:
            raise RuntimeError("缺少 VS x64 C++ 工具链")
        return {
            "engine": str(engine),
            "vs": vs,
            "msvc": [p.parents[3].name for p in tools],
            **execute(name, [*ubt, "-Mode=ValidatePlatforms", "-Platforms=Win64"], ["Win64 VALID"]),
        }
    if name == "build":
        return execute(
            name,
            [
                *ubt,
                "TrumanWorldUEEditor",
                "Win64",
                "Development",
                f"-Project={PROJECT}",
                "-NoHotReloadFromIDE",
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
    if name == "characters":
        repo = ROOT.parents[1]
        blender = Path(os.getenv("BLENDER", repo / ".tools/blender/blender.exe"))
        if not blender.is_file() and not os.getenv("BLENDER"):
            blender = next((Path.home() / ".local/bin").glob("blender-5.2*/blender.exe"), blender)
        if not blender.is_file():
            raise FileNotFoundError(f"请将 BLENDER 设置为 Blender 5.2 的可执行文件路径: {blender}")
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
        script = ROOT / "Content/Python/import_world.py"
        args.extend(["-run=pythonscript", f"-script={script}", "-NullRHI"])
        return {**execute(name, args, ["TW_MODELS_IMPORTED"]), "models": str(OUT / "models.json")}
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
    if name == "replay":
        scene, warnings = replay.timeline(
            replay.encounter(json.loads(fixture.read_text(encoding="utf-8"))),
            json.loads(snapshot.MAP.read_text(encoding="utf-8")),
            json.loads((OUT / "models.json").read_text(encoding="utf-8")),
            json.loads((OUT / "characters.json").read_text(encoding="utf-8")),
        )
        scene["source"] = "synthetic_encounter"
        (OUT / "replay-scene.json").write_text(json.dumps(scene, indent=2), encoding="utf-8")
        frames = scene["frames"]
        event(
            "replay.plan",
            source=scene["source"],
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
            ]
        )
        markers = [
            "TW_REPLAY_READY",
            f"TW_FRAME_APPLIED tick={frames[-1]['tick']}",
            "TW_REPLAY_DONE",
        ]
        finals = []
        for attempt in (1, 2):
            result = execute(f"replay{attempt}", args, markers)
            final = OUT / "replay-final.json"
            if not final.is_file():
                raise RuntimeError("回放未写出最终状态")
            finals.append(final.read_bytes())
            (OUT / f"replay-final-{attempt}.json").write_bytes(finals[-1])
        if finals[0] != finals[1]:
            raise RuntimeError("两次回放的最终状态不一致")
        images = sorted((ROOT / "Saved/Screenshots/WindowsEditor").glob("Replay*.png"))
        if len(images) < 3 or any(p.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n" for p in images):
            raise RuntimeError("回放截图缺失")
        return {
            **result,
            "scene": str(OUT / "replay-scene.json"),
            "identical": True,
            "images": [str(p) for p in images],
        }
    if not (ROOT / "Content/Generated/Automation/Sandbox.umap").exists():
        raise RuntimeError("请先执行 generate")
    level = MAP
    image = PNG
    markers = ["TW_SANDBOX_READY"]
    if name == "snapshot":
        level = "/Engine/Maps/Entry"
        image = PNG.with_name("Snapshot.png")
        args.append("-TWSnapshot")
        scene = snapshot.project(
            *(
                json.loads(path.read_text(encoding="utf-8"))
                for path in (fixture, snapshot.MAP, OUT / "models.json", OUT / "characters.json")
            )
        )
        agents = sum(item["kind"] == "agent" for item in scene["items"])
        places = len(scene["items"]) - agents
        event(
            "snapshot.plan",
            source=fixture.name,
            simulation_run=scene["run"],
            tick=scene["tick"],
            agents=agents,
            places=places,
        )
        (OUT / "scene.json").write_text(json.dumps(scene, indent=2), encoding="utf-8")
        markers.append(
            f"TW_SNAPSHOT_READY tick={scene['tick']} agents={agents} places={places} roads={len(scene['roads'])}"
        )
    args.extend([level, "-game", "-windowed", "-ResX=960", "-ResY=540", "-ForceRes"])
    if name == "test":
        args.extend(
            [
                "-NullRHI",
                "-ExecCmds=Automation RunTests TrumanWorld.Sandbox",
                "-TestExit=Automation Test Queue Empty",
            ]
        )
        markers.append("Result={Success} Name={Sandbox}")
    if name in ("capture", "snapshot"):
        args.extend(["-TWCapture", "-RenderOffscreen"])
        previous = image.stat().st_mtime_ns if image.exists() else None
    result = execute(name, args, markers, timeout=None if name == "run" else 900)
    if name in ("capture", "snapshot"):
        if image.stat().st_mtime_ns == previous or image.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
            raise RuntimeError("未生成新的 PNG")
        result["image"] = str(image)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=(*STEPS, "assets", "run", "logs", "check"))
    global RUN, CURRENT
    parser.add_argument("--run-id", help="logs: 指定历史运行目录名")
    parser.add_argument(
        "--fixture", type=Path, default=snapshot.FIXTURE, help="snapshot: 本地 WorldSnapshot JSON"
    )
    opts = parser.parse_args()
    command = opts.command
    runs = OUT / "runs"
    if command == "logs":
        if opts.run_id and not re.fullmatch(r"[0-9TZ-]+", opts.run_id):
            raise ValueError("运行 ID 格式错误")
        path = runs / opts.run_id if opts.run_id else max(runs.glob("*/events.jsonl"), default=None)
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
            engine = Path() if name == "assets" else engine_root() / "Engine"
            data = step(name, engine, opts.fixture)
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
        print(json.dumps({"step": name, **data, "ok": True}, ensure_ascii=False), flush=True)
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
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
