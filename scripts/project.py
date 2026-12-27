"""Bootstrapping tasks that must also run before backend installation."""

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def help_text():
    for path in [Path("Makefile"), *sorted(Path("make").glob("*.mk"))]:
        print(f"\n[{path.stem}]")
        for line in path.read_text(encoding="utf8").splitlines():
            match = re.match(r"^([a-z][a-z0-9 -]*):[^=]", line + " ")
            if match and " export " not in line:
                for target in match[1].split():
                    print(f"  {target:32} {line.partition('##')[2].strip()}")


def check_map(godot, project, scene, name, output):
    with tempfile.TemporaryDirectory() as folder:
        generated = Path(folder) / "map.json"
        subprocess.run(
            [
                godot,
                "--headless",
                "--path",
                project,
                "--script",
                "res://scripts/editor/export_world_map.gd",
                "--",
                "--source",
                scene,
                "--output",
                generated,
                "--map-id",
                name,
            ],
            check=True,
        )
        if generated.read_bytes() != Path(output).read_bytes():
            sys.exit(f"Stale map: {output}")


if __name__ == "__main__":
    task = sys.argv[1]
    if task == "help":
        help_text()
    elif task == "doctor":
        for name in ("git", "uv", "node", "pnpm"):
            tool = shutil.which(name)
            if not tool:
                sys.exit(f"Missing {name}")
            version = subprocess.check_output([tool, "--version"], text=True).strip()
            print(version if version.startswith(name) else f"{name} {version}")
            if name == "node" and not version.startswith("v24."):
                sys.exit("frontend/package.json requires Node.js 24")
    elif task == "logos":
        output = Path("frontend/public/agents")
        output.mkdir(parents=True, exist_ok=True)
        for source in Path("agents").glob("*/logo.svg"):
            shutil.copyfile(source, output / f"{source.parent.name}.svg")
    elif task == "map":
        check_map(*sys.argv[2:])
    elif task == "mkdir":
        Path(sys.argv[2]).mkdir(parents=True, exist_ok=True)
    else:
        sys.exit("Unknown task")
