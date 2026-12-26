"""Prepare Tripo buildings and street props for UE with uv, delegating mesh work to Blender."""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TOOLS = ROOT / "tools/unreal"
sys.path.insert(0, str(TOOLS))
from pbr import batch, prepare  # noqa: E402
from ue import blender_path  # noqa: E402

NAMES = ("cafe", "home", "clinic", "office", "apartment", "mall", "clock")
BUDGETS = {
    "oak": (12000, 4800, 1600),
    "shrub": (8000, 3000, 900),
    "lamp": (6000, 2400, 800),
    "bench": (9000, 3600, 1200),
    "mailbox": (6000, 2400, 800),
    "bike": (22000, 11000, 5000),
    "car": (24000, 10000, 3500),
    "pine": (14000, 5200, 1600),
    "blossom": (14000, 5200, 1600),
    "reef": (9000, 3200, 950),
    "dunegrass": (7000, 2700, 850),
}


def build(source, output, names):
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as staging:
        run = Path(staging)
        rows = batch(source, run, names)
        budgets = {name: BUDGETS.get(name, (32000, 12000, 4000)) for name in names}
        (run / "budgets.json").write_text(json.dumps(budgets))
        subprocess.run(
            [
                blender_path(),
                "--background",
                "--factory-startup",
                "--disable-autoexec",
                "--python-exit-code",
                "1",
                "--python",
                TOOLS / "blender_lods.py",
                "--",
                run,
            ],
            check=True,
        )
        for name, row in rows.items():
            previous = row["triangles"]
            for level, target in enumerate(budgets[name]):
                folder = run / name / f"LOD{level}"
                plan = prepare(folder / "candidate.glb", folder)
                if not 0 < plan["triangles"] <= target or plan["triangles"] >= previous:
                    raise ValueError(f"{name} LOD{level} triangle budget")
                if any(plan[k] != row[k] for k in ("bound", "materials", "textures")):
                    raise ValueError(f"{name} LOD{level} PBR mismatch")
                previous = plan["triangles"]
                print(f"TW_STREET_LOD id={name} level={level} triangles={previous}")
        for name in names:
            for path in (run / name).rglob("*.*"):
                target = output / path.relative_to(run)
                target.parent.mkdir(parents=True, exist_ok=True)
                path.replace(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--props", action="store_true")
    parser.add_argument("--names", choices=(*NAMES, *BUDGETS), nargs="+")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    group = "StreetProps" if args.props else "Buildings"
    names = tuple(BUDGETS) if args.props else NAMES
    if args.names and not set(args.names) <= set(names):
        parser.error("Use --props only for street props")
    output = args.output or ROOT / "unreal/TrumanWorldUE/Saved/Automation" / group
    build(args.source, output.resolve(), args.names or names)
