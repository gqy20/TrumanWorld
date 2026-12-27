"""Bundle the Win64 launcher with the build interpreter's runtime, never its venv."""

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import client
import snapshot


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
            "TrumanWorldUE/Binaries/Win64/TrumanWorldUE.exe",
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
    maps = bundle / "scenarios/narrative_world/map"
    maps.mkdir(parents=True, exist_ok=True)
    for path in (snapshot.MAP, snapshot.MAP.with_name("ue-layout.json")):
        stage(path, maps)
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


def portable(root):
    """Ship only files staged for this build, even in a reused UAT directory."""
    stage_client(root)
    info = json.loads((root / client.RELEASE).read_text(encoding="utf-8"))
    archive = root.parent / f"TrumanWorld-Win64-{info['version']}.zip"
    with tempfile.TemporaryDirectory(dir=root.parent) as temp:
        path = Path(temp) / archive.name
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as out:
            for name in (*info["files"], client.RELEASE):
                out.write(root / name, f"TrumanWorld/{name}")
        with zipfile.ZipFile(path) as check:
            for name, expected in info["files"].items():
                with check.open(f"TrumanWorld/{name}") as entry:
                    if hashlib.file_digest(entry, "sha256").hexdigest() != expected:
                        raise ValueError(f"Archive mismatch: {name}")
        digest = client.checksum(path)
        path.replace(archive)
    archive.with_suffix(".zip.sha256").write_text(
        f"{digest}  {archive.name}\n", encoding="ascii"
    )
    print(f"{archive}  {archive.stat().st_size} bytes  SHA256 {digest}")
    return archive
