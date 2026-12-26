"""Bundle the Win64 launcher with the build interpreter's runtime, never its venv."""

import shutil
import subprocess
import sys
from pathlib import Path

import snapshot


def stage_client(root):
    base = Path(sys.base_prefix)
    client = root / "Client"
    runtime = client / "Python"
    runtime.mkdir(parents=True, exist_ok=True)
    files = [
        "python.exe",
        "pythonw.exe",
        "LICENSE.txt",
        "python3.dll",
        f"python{sys.version_info.major}{sys.version_info.minor}.dll",
    ]
    for file in files:
        shutil.copy2(base / file, runtime)
    for dll in base.glob("vcruntime140*.dll"):
        shutil.copy2(dll, runtime)
    for name in ("Lib", "DLLs", "tcl"):
        shutil.copytree(
            base / name,
            runtime / name,
            dirs_exist_ok=True,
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
    scripts = client / "tools/unreal"
    scripts.mkdir(parents=True, exist_ok=True)
    for name in (
        "client",
        "package_demo",
        "ue",
        "catalog",
        "replay",
        "live",
        "workbench",
        "intervention_history",
        "snapshot",
    ):
        shutil.copy2(Path(__file__).with_name(f"{name}.py"), scripts)
    maps = client / "scenarios/narrative_world/map"
    maps.mkdir(parents=True, exist_ok=True)
    for path in (snapshot.MAP, snapshot.MAP.with_name("ue-layout.json")):
        shutil.copy2(path, maps)
    for name, cmd, args in (
        ("Launch", 'start "" "%~dp0Client\\Python\\pythonw.exe"', ""),
        ("Install", '"%~dp0Client\\Python\\python.exe"', " --install || pause"),
    ):
        (root / f"{name}.cmd").write_text(
            f'@echo off\n{cmd} -EsSB "%~dp0Client\\tools\\unreal\\client.py"{args}\n',
            encoding="ascii",
        )
    subprocess.run(
        [runtime / "python.exe", "-EsSB", scripts / "client.py", "--check"],
        cwd=root,
        check=True,
    )
