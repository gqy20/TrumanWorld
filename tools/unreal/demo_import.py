"""Checkpoint small Demo commandlets only after UE has saved and verified their meshes."""

import hashlib
import json
import re
from itertools import batched
from pathlib import Path

from catalog import demo_plan


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def publish(path, value):
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(value, indent=2), encoding="utf-8")
    pending.replace(path)


def mesh_exists(content, mesh):
    if not re.fullmatch(
        r"/Game/Generated/Automation/(?:LOD|Models)/[\w/-]+\.[\w-]+", mesh
    ):
        return False
    package = mesh.removeprefix("/Game/").split(".")[0]
    return (content / (package + ".uasset")).is_file()


def fingerprint(folder, source, budgets):
    hashes, triangles = [], []
    for path in (folder, *(folder / f"LOD{i}" for i in range(3))):
        meta = read(path / "pbr.json")
        with (path / "candidate.glb").open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != meta["sha256"] or (not hashes and source["sha256"] != digest):
            raise ValueError(f"stale Demo LODs: {path}")
        count = meta["triangles"]
        if triangles and not 0 < count <= min(
            budgets[len(triangles) - 1], triangles[-1] - 1
        ):
            raise ValueError(f"invalid Demo triangle count: {path}")
        hashes.append(digest)
        triangles.append(count)
    return dict(hashes=hashes, original=triangles[0], triangles=triangles[1:])


def import_demo(out: Path, run: Path, invoke, names=None):
    project = out.parents[1]
    content = project / "Content"
    root = out / "Demo"
    models_path = out / "models.json"
    if not models_path.is_file():
        raise ValueError("请先运行 ue.py import 生成基础场景")
    models = read(models_path)
    if (
        not {"home.row", "cafe.corner", "office.midrise", "park.old-oak"}
        <= models.keys()
    ):
        raise ValueError("incomplete base models.json")
    for key, mesh in models.items():
        if not key.startswith("demo.") and not mesh_exists(content, mesh):
            raise ValueError(f"missing base mesh: {key}")
    cafe = out / "CafeProps.json"
    if cafe.is_file():
        for key, info in read(cafe).items():
            mesh = info["mesh"]
            if not mesh.startswith(
                "/Game/Generated/Automation/LOD/Classic_"
            ) or not mesh_exists(content, mesh):
                raise ValueError(f"invalid CafeProps mesh: {key}")
            models["demo." + key] = mesh
    catalog, plan = demo_plan(project.parents[1] / "art/tripo/narrative_world/demo")
    ready = {
        k: v for k, v in plan["ready"].items() if (root / k / "LOD2/pbr.json").is_file()
    }
    if names and (len(set(names)) != len(names) or not set(names) <= ready.keys()):
        raise ValueError(
            f"Select distinct Demo IDs with complete LODs: {', '.join(ready)}"
        )
    report_path = root / "ue-lods.json"
    report = read(report_path) if report_path.exists() else {}
    pending = {}

    def verified(item, expected):
        mesh = item.get("mesh", "")
        prefix = "/Game/Generated/Automation/LOD/Classic_" + expected["hashes"][1][:24]
        # Interchange may discard degenerate source faces. All three playable LODs must match exactly.
        source = expected["original"]
        imported = item.get("original")
        return (
            type(imported) is int
            and 0 <= source - imported <= max(2, source // 1000)
            and item.get("hashes") == expected["hashes"]
            and item.get("instanced") == expected.get("instanced")
            and item.get("triangles") == expected["triangles"]
            and mesh.startswith(prefix + "/Level0/")
            and mesh_exists(content, mesh)
        )

    for key in names or ready:
        expected = fingerprint(root / key, ready[key], catalog["assets"][key]["lod"])
        if key == "G03":
            expected["instanced"] = True
        if verified(report.get(key, {}), expected):
            models["demo." + key] = report[key]["mesh"]
        else:
            pending[key] = expected
    if read(models_path) != models:
        publish(models_path, models)
    for index, keys in enumerate(batched(pending, 4), 1):
        batch = {k: pending[k] for k in keys}
        publish(run / f"demo-{index}.json", batch)
        invoke(index, list(keys))
        result = read(run / f"demo-{index}-result.json")
        if result.keys() != batch.keys() or any(
            not verified(result[k], batch[k]) for k in keys
        ):
            raise ValueError(f"invalid Demo import result: {keys}")
        report.update(result)
        models.update({"demo." + k: result[k]["mesh"] for k in keys})
        publish(report_path, report)
        publish(models_path, models)
    return {"demo_imported": list(pending), "demo_ready": len(ready)}
