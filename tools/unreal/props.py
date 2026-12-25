"""Read-only Tripo planning and local reconciliation. No submission or upload endpoint."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
from uuid import UUID

import yaml
from PIL import Image
from pbr import MAX_BYTES, validate

STYLE = Path(__file__).resolve().parents[2] / "art/prompts/style.yml"
PROPS = {
    "coffee_machine": "compact countertop coffee machine",
    "cup": "ceramic cup with a handle",
    "chair": "wooden cafe chair",
    "plant": "leafy plant in a clay pot",
    "tv": "small television on a stand",
}
LIMIT = 200
ESTIMATE = 30


def cli(*args):
    executable = shutil.which("tripo")
    if not executable:
        raise FileNotFoundError("tripo CLI not found")
    command = [executable]
    if os.name == "nt":
        # Avoid cmd.exe interpreting shell characters in prompts and reference paths.
        entry = Path(executable).parent / "node_modules/tripo-cli/dist/cli.js"
        if not entry.is_file():
            raise FileNotFoundError(entry)
        command = ["node", str(entry)]
    response = subprocess.run(
        [*command, "--profile", "cn", "--json", "--no-open", *args],
        capture_output=True,
        encoding="utf-8",
        timeout=45,
    )
    if response.returncode:
        raise RuntimeError(f"tripo {args[0]} failed ({response.returncode})")
    return json.loads(response.stdout)


def record(cache, prop, task_id, credits, glb):
    task_id = str(UUID(task_id))
    if prop not in PROPS or type(credits) is not int or credits < 0:
        raise ValueError("record requires --prop and nonnegative --credits")
    cache.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(cache / "tasks.db")
    try:
        with db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, prop TEXT, credits INTEGER, digest TEXT)"
            )
            db.execute("INSERT OR IGNORE INTO tasks VALUES(?,?,?,NULL)", (task_id, prop, credits))
            name, cost, previous = db.execute(
                "SELECT prop,credits,digest FROM tasks WHERE id=?", (task_id,)
            ).fetchone()
            if (name, cost) != (prop, credits):
                raise ValueError("conflicting task ID")
        # Preserve incurred cost even if a candidate is corrupt. Same task can be resumed.
        if glb:
            if glb.stat().st_size > MAX_BYTES:
                raise ValueError("GLB exceeds 64 MiB")
            data = glb.read_bytes()
            validate(data)
            digest = hashlib.sha256(data).hexdigest()
            if previous and digest != previous:
                raise ValueError("task already has a different candidate")
            dest = cache / f"{digest}.glb"
            with db:
                cursor = db.execute(
                    "UPDATE tasks SET digest=? WHERE id=? AND (digest IS NULL OR digest=?)",
                    (digest, task_id, digest),
                )
                if not cursor.rowcount:
                    raise ValueError("candidate conflict")
                tmp = cache / f"{task_id}.tmp"
                tmp.write_bytes(data)
                tmp.replace(dest)
            previous = digest
        return dict(
            task_id=task_id,
            prop=prop,
            credits=credits,
            candidate=str(cache / f"{previous}.glb") if previous else None,
        )
    finally:
        db.close()


def reference_files(refs, key):
    folder = refs / key
    if folder.is_dir():
        paths = [
            folder / f"{side}.png"
            for side in ("front", "left", "back", "right")
            if (folder / f"{side}.png").exists()
        ]
        if len(paths) < 2 or paths[0].stem != "front":
            raise ValueError(f"{key}: require front and at least one more view")
    else:
        paths = [refs / f"{key}.png"]
    sizes = set()
    for path in paths:
        if not path.resolve(strict=True).is_relative_to(refs.resolve()) or not path.is_file():
            raise ValueError(key)
        with Image.open(path, formats=["PNG"]) as image:
            sizes.add(image.size)
            image.verify()
    if len(sizes) != 1:
        raise ValueError(f"{key}: inconsistent view dimensions")
    return [str(path.resolve()) for path in paths]


def plan(cache, run, budget, refs=None):
    if not 0 <= budget <= LIMIT:
        raise ValueError("budget must be between 0 and 200 credits")
    spent = 0
    candidates = {}
    if (cache / "tasks.db").is_file():
        db = sqlite3.connect(cache / "tasks.db")
        try:
            for task, prop, cost, digest in db.execute("SELECT * FROM tasks ORDER BY rowid"):
                spent += cost
                if digest:
                    path = cache / f"{digest}.glb"
                    if (
                        not path.is_file()
                        or hashlib.sha256(path.read_bytes()).hexdigest() != digest
                    ):
                        raise ValueError(f"restore candidate for {task}")
                    candidates[prop] = dict(task_id=task, candidate=str(path))
                else:
                    candidates.setdefault(prop, dict(task_id=task, pending=True))
        finally:
            db.close()
    estimate = (len(PROPS) - len(candidates)) * ESTIMATE
    if spent + estimate > budget:
        raise ValueError(f"budget exceeded: {spent} + {estimate} > {budget}")
    available = cli("balance")["balance"]
    if type(available) not in (int, float) or not available >= estimate:
        raise ValueError(f"insufficient credits for {estimate}")
    style = yaml.safe_load(STYLE.read_text(encoding="utf-8"))["prop_3d"]
    rows = {}
    for key, subject in PROPS.items():
        if key in candidates:
            rows[key] = candidates[key]
            continue
        prompt = style.format(subject=subject)
        inputs = reference_files(refs, key) if refs else [prompt]
        result = cli(
            "make",
            *inputs,
            "-p",
            "face_limit=25000",
            "--dry-run",
            "--model",
            "tripo-v3.1",
            "-p",
            "texture=true",
            "-p",
            "pbr=true",
        )
        if (
            result.get("dry_run") is not True
            or result.get("valid") is not True
            or result.get("errors")
            or result.get("candidates") != 1
        ):
            raise ValueError(f"invalid dry run for {key}")
        if len(inputs) > 1:
            views = result["steps"][0]["payload"]["inputs"]
            if [list(view) for view in views] != [[Path(path).stem] for path in inputs]:
                raise ValueError(f"{key}: unexpected Tripo view mapping")
        rows[key] = dict(estimate=ESTIMATE, prompt=prompt, plan=result)
        (run / f"{key}.json").write_text(json.dumps(rows[key], indent=2), encoding="utf-8")
    summary = dict(
        dry_run=True,
        balance=available,
        budget=budget,
        recorded=spent,
        estimated_new=estimate,
        remaining=budget - spent - estimate,
    )
    dest = run / "plan.json"
    dest.write_text(json.dumps(dict(**summary, props=rows), indent=2), encoding="utf-8")
    return dict(**summary, plan=str(dest))
