"""Windows UE5.9 自动化入口。只依赖 Python 标准库。"""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from catalog import inventory

ROOT = Path(__file__).resolve().parents[2] / "unreal/TrumanWorldUE"
PROJECT = ROOT / "TrumanWorldUE.uproject"
OUT = ROOT / "Saved/Automation"
MAP = "/Game/Generated/Automation/Sandbox"
PNG = ROOT / "Saved/Screenshots/WindowsEditor/Sandbox.png"
WORLD = OUT / "world.json"
STEPS = ("doctor", "build", "import", "generate", "inspect", "test", "capture")


def engine_root():
    if os.getenv("UE_ROOT"):
        return Path(os.environ["UE_ROOT"]).resolve()
    for drive in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        for folder in ("Program Files/Epic Games", "Epic Games", "EPIC"):
            root = Path(f"{drive}:/{folder}/UE_5.9")
            if (root / "Engine/Build/Build.version").is_file():
                return root
    raise RuntimeError("未找到 UE5.9，请设置 UE_ROOT 指向含 Engine 的目录")


def execute(step, args, markers=(), timeout=900):
    log = OUT / f"{step}.log"
    with log.open("wb") as stream:
        result = subprocess.run(
            args, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT, timeout=timeout
        )
    text = log.read_text(encoding="utf-8", errors="replace")
    missing = [m for m in markers if m not in text]
    if result.returncode or missing:
        errors = "\n".join(
            line
            for line in text.splitlines()
            if "error" in line.lower() and ("Error:" in line or "error " in line)
        )
        raise RuntimeError(
            f"{step}: exit={result.returncode}, 缺少标记={missing}, 日志={log}\n{errors[:2000] or text[-1200:]}"
        )
    return {"log": str(log)}


def step(name, engine):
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
    if not (ROOT / "Content/Generated/Automation/Sandbox.umap").exists():
        raise RuntimeError("请先执行 generate")
    args.extend([MAP, "-game", "-windowed", "-ResX=960", "-ResY=540", "-ForceRes"])
    markers = ["TW_SANDBOX_READY"]
    if name == "test":
        args.extend(
            [
                "-NullRHI",
                "-ExecCmds=Automation RunTests TrumanWorld.Sandbox",
                "-TestExit=Automation Test Queue Empty",
            ]
        )
        markers.append("Result={Success} Name={Sandbox}")
    if name == "capture":
        args.extend(["-TWCapture", "-RenderOffscreen"])
        previous = PNG.stat().st_mtime_ns if PNG.exists() else None
    result = execute(name, args, markers, timeout=None if name == "run" else 900)
    if name == "capture":
        if PNG.stat().st_mtime_ns == previous or PNG.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
            raise RuntimeError("未生成新的 PNG")
        result["image"] = str(PNG)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=(*STEPS, "assets", "run", "logs", "check"))
    command = parser.parse_args().command
    OUT.mkdir(parents=True, exist_ok=True)
    if command == "logs":
        log = max(OUT.glob("*.log"), key=lambda f: f.stat().st_mtime_ns, default=None)
        if not log:
            raise RuntimeError("尚无日志")
        print(log.read_text(encoding="utf-8", errors="replace")[-5000:])
        return
    engine = Path() if command == "assets" else engine_root() / "Engine"
    for name in STEPS if command == "check" else (command,):
        print(
            json.dumps({"step": name, **step(name, engine), "ok": True}, ensure_ascii=False),
            flush=True,
        )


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
