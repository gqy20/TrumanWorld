"""Bundle the Win64 launcher with the build interpreter's runtime, never its venv."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import client
import package_demo as demo

PREVIEW = "0.1.0-alpha.3"


def game_files(root):
    root = root.resolve()
    manifest = root / "Manifest_NonUFSFiles_Win64.txt"
    names = {
        line.split("\t")[0]
        for line in manifest.read_text(encoding="utf-8-sig").splitlines()
    }
    names.update(
        (
            "NOTICES.txt",
            "TrumanWorldUE.exe",
            demo.game_executable(root).relative_to(root).as_posix(),
            "StartDemo.cmd",
            "Director.cmd",
            "scene.json",
            "bridge.json",
        )
    )
    for name in (
        "global.ucas",
        "global.utoc",
        "TrumanWorldUE-Windows.pak",
        "TrumanWorldUE-Windows.ucas",
        "TrumanWorldUE-Windows.utoc",
    ):
        names.add(f"TrumanWorldUE/Content/Paks/{name}")
    for name in names:
        path = root / name
        if (
            path.resolve() != path
            or not path.is_relative_to(root)
            or path.relative_to(root).as_posix() != name
            or "Saved" in path.relative_to(root).parts
            or path.suffix.lower() in (".pdb", ".log", ".sqlite")
            or path.name.startswith(".")
        ):
            raise ValueError(f"Unexpected UE file: {name}")
        if not path.is_file():
            raise FileNotFoundError(path)
    return names


def stage_host(bundle, stage):
    repo = Path(__file__).resolve().parents[2]
    paths = (
        subprocess.check_output(
            ["git", "ls-files", "-z", "--", "backend/app", "scenarios/narrative_world"],
            cwd=repo,
        )
        .decode("utf8")
        .split("\0")
    )
    for name in paths:
        source = repo / name
        if source.suffix not in {".py", ".md", ".json", ".yml", ".svg"}:
            continue
        if source.resolve() != source:
            raise ValueError(f"Unexpected host resource: {name}")
        dest = bundle / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        stage(source, dest)
    temp = repo / "build/temp"
    temp.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=temp) as directory:
        env = Path(directory) / "env"
        build_env = dict(
            os.environ, UV_PROJECT_ENVIRONMENT=str(env), UV_LINK_MODE="copy"
        )
        build_env.pop("VIRTUAL_ENV", None)
        subprocess.run(
            [
                "uv",
                "sync",
                "--project",
                "backend",
                "--frozen",
                "--no-default-groups",
                # DecisionTools imports mcp.types via this locked dependency group.
                "--group",
                "claude-sdk",
                "--no-install-package",
                "claude-agent-sdk",
                "--no-install-project",
                "--python",
                sys.executable,
            ],
            cwd=repo,
            env=build_env,
            check=True,
        )
        shutil.copytree(
            env / "Lib/site-packages",
            bundle / "dependencies",
            dirs_exist_ok=True,
            copy_function=stage,
            ignore=shutil.ignore_patterns(
                "__pycache__",
                "*.pyc",
                "*.pth",
                "_virtualenv.py",
                "direct_url.json",
                "uv_cache.json",
            ),
        )


def stage_client(root):
    base = Path(sys.base_prefix)
    names = game_files(root)

    def stage(source, destination):
        path = Path(shutil.copy2(source, destination))
        names.add(path.relative_to(root).as_posix())

    bundle = root / "Client"
    runtime = bundle / "Python"
    runtime.mkdir(parents=True, exist_ok=True)
    files = [
        "python.exe",
        "pythonw.exe",
        "LICENSE.txt",
        "python3.dll",
        f"python{sys.version_info.major}{sys.version_info.minor}.dll",
    ]
    for file in files:
        stage(base / file, runtime)
    for dll in base.glob("vcruntime140*.dll"):
        stage(dll, runtime)
    for name in ("Lib", "DLLs", "tcl"):
        shutil.copytree(
            base / name,
            runtime / name,
            dirs_exist_ok=True,
            copy_function=stage,
            ignore=shutil.ignore_patterns(
                "site-packages",
                "__pycache__",
                "test",
                "tests",
                "ensurepip",
                "idlelib",
                "*.pyc",
                "_test*",
            ),
        )
    scripts = bundle / "tools/unreal"
    scripts.mkdir(parents=True, exist_ok=True)
    for name in (
        "client",
        "preview",
        "world_saves",
        "play",
        "hud_video",
        "live_demo",
        "packaged_play",
        "package_demo",
        "recording",
        "project_cache",
        "device_check",
        "director_benchmark",
        "ue",
        "catalog",
        "replay",
        "live",
        "workbench",
        "intervention_history",
        "snapshot",
    ):
        stage(Path(__file__).with_name(f"{name}.py"), scripts)
    stage_host(bundle, stage)
    names.add("Play.cmd")
    (root / "Play.cmd").write_text(
        '@echo off\n"%~dp0Client\\Python\\python.exe" -EsSB -X utf8 '
        '"%~dp0Client\\tools\\unreal\\packaged_play.py" %*\n'
        'set "result=%errorlevel%"\nif not "%result%"=="0" if "%~1"=="" pause\nexit /b %result%\n',
        encoding="ascii",
    )
    for name, cmd, args in (
        ("Launch", 'start "" "%~dp0Client\\Python\\pythonw.exe"', ""),
        ("Install", '"%~dp0Client\\Python\\python.exe"', " --install || pause"),
        (
            "Check",
            '"%~dp0Client\\Python\\python.exe"',
            " --check && echo OK || echo FAILED",
        ),
    ):
        names.add(f"{name}.cmd")
        (root / f"{name}.cmd").write_text(
            f'@echo off\n{cmd} -EsSB "%~dp0Client\\tools\\unreal\\client.py"{args}\n'
            + ("pause\n" if name == "Check" else ""),
            encoding="ascii",
        )
    names.add("DeviceCheck.cmd")
    (root / "DeviceCheck.cmd").write_text(
        '@echo off\n"%~dp0Client\\Python\\python.exe" -EsSB '
        '"%~dp0Client\\tools\\unreal\\device_check.py" %*\n'
        'set "result=%errorlevel%"\nif "%~1"=="" pause\nexit /b %result%\n',
        encoding="ascii",
    )
    subprocess.run(
        [
            runtime / "python.exe",
            "-EsSB",
            "-X",
            "utf8",
            scripts / "packaged_play.py",
            "--check",
            "host",
        ],
        cwd=root,
        check=True,
    )
    files = {name: client.checksum(root / name) for name in sorted(names)}
    (root / client.RELEASE).write_text(
        json.dumps({"version": client.version(files), "files": files}, indent=2),
        encoding="utf-8",
    )
    subprocess.run(
        [runtime / "python.exe", "-EsSB", scripts / "client.py", "--check"],
        cwd=root,
        check=True,
    )


def verify_preview(archive):
    digest = archive.with_suffix(".zip.sha256").read_text(encoding="ascii").strip()
    if digest != f"{client.checksum(archive)}  {archive.name}":
        raise ValueError("Archive SHA256 mismatch")
    with zipfile.ZipFile(archive) as z:
        root = "TrumanWorld/Runtime/"
        release = json.loads(z.read(root + client.RELEASE))
        files = release["files"]
        expected = {root + name for name in (*files, client.RELEASE)}
        expected.update(
            (
                "TrumanWorld/README.txt",
                "TrumanWorld/LICENSE.txt",
                "TrumanWorld/TrumanWorld.exe",
            )
        )
        if (
            len(z.namelist()) != len(expected)
            or set(z.namelist()) != expected
            or client.version(files) != release["version"]
            or "Client/tools/unreal/preview.py" not in files
            or "TrumanWorldUE/Binaries/Win64/TrumanWorldUE-Win64-Shipping.exe"
            not in files
        ):
            raise ValueError("Unexpected preview layout or build")
        if not z.read("TrumanWorld/TrumanWorld.exe").startswith(b"MZ"):
            raise ValueError("Missing native launcher")
        for name, digest in files.items():
            with z.open(root + name) as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    raise ValueError(f"Archive mismatch: {name}")
    print(f"Verified {archive.name} ({len(files)} runtime files)")


def portable(root):
    """Ship only files staged for this build, even in a reused UAT directory."""
    stage_client(root)
    info = json.loads((root / client.RELEASE).read_text(encoding="utf-8"))
    shipping = demo.is_shipping(root)
    prefix = "TrumanWorld/Runtime" if shipping else "TrumanWorld"
    archive = root.parent / f"TrumanWorld-Win64-{info['version']}.zip"
    if shipping:
        archive = root.parent / f"TrumanWorld-{PREVIEW}-Windows-x64-Portable.zip"
    with tempfile.TemporaryDirectory(dir=root.parent) as temp:
        path = Path(temp) / archive.name
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as out:
            if shipping:
                launcher = Path(temp) / "TrumanWorld.exe"
                compiler = (
                    Path(os.environ["SystemRoot"])
                    / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
                )
                subprocess.run(
                    [
                        compiler,
                        "/nologo",
                        "/target:winexe",
                        "/platform:x64",
                        f"/out:{launcher}",
                        Path(__file__).with_name("Preview.cs"),
                    ],
                    check=True,
                )
                out.write(launcher, "TrumanWorld/TrumanWorld.exe")
                out.write(
                    Path(__file__).resolve().parents[2] / "LICENSE",
                    "TrumanWorld/LICENSE.txt",
                )
                out.writestr(
                    "TrumanWorld/README.txt",
                    f"Truman World {PREVIEW}  |  Windows x64\r\n"
                    "完整解压后双击 TrumanWorld.exe。开始体验会新建一个 12 人小镇。\r\n"
                    "离线运行，无需密钥。请保留 Runtime 文件夹。\r\n"
                    "我的世界 → 管理与备份，可导出整个存档库。\r\n"
                    "存档与诊断目录  %LOCALAPPDATA%\\TrumanWorldUE\\Saved\r\n"
                    "可在设置中选择 1440p。集成显卡建议先用中画质。\r\n"
                    "在 Runtime 下运行 DeviceCheck.cmd 可检查显卡和帧率。\r\n"
                    "Windows 需支持 D3D12 并具备 VC++ x64 运行库。\r\n",
                )
            for name in (*info["files"], client.RELEASE):
                out.write(root / name, f"{prefix}/{name}")
        with zipfile.ZipFile(path) as check:
            for name, expected in info["files"].items():
                with check.open(f"{prefix}/{name}") as entry:
                    if hashlib.file_digest(entry, "sha256").hexdigest() != expected:
                        raise ValueError(f"Archive mismatch: {name}")
        digest = client.checksum(path)
        path.replace(archive)
    archive.with_suffix(".zip.sha256").write_text(
        f"{digest}  {archive.name}\n", encoding="ascii"
    )
    print(f"{archive}  {archive.stat().st_size} bytes  SHA256 {digest}")
    return archive


if __name__ == "__main__":
    verify_preview(
        demo.archive_dir("Shipping") / f"TrumanWorld-{PREVIEW}-Windows-x64-Portable.zip"
    )
