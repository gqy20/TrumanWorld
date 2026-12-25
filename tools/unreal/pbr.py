"""Validate self-contained glTF 2.0 static props before handing them to UE."""

import hashlib
import io
import json
import math
import struct
from uuid import UUID

from PIL import Image
from pbr_sample import sample

MAX_BYTES = 64 * 1024 * 1024
LOD_BUDGETS = {
    "coffee_machine": 12000,
    "cup": 1500,
    "chair": 5000,
    "plant": 4000,
    "tv": 8000,
}


def verify_lods(run, rows):
    report = {}
    for name, row in rows.items():
        previous = row["triangles"]
        levels = []
        for level in range(3):
            path = run / name / f"LOD{level}" / "candidate.glb"
            data = path.read_bytes()
            plan = validate(data)
            if (
                not 0 < plan["triangles"] < previous
                or plan["triangles"] > LOD_BUDGETS[name] >> level
            ):
                raise ValueError(f"{name} LOD{level} exceeded budget")
            if any(plan[k] != row[k] for k in ("bound", "materials", "textures")):
                raise ValueError(f"{name} LOD{level} material mismatch")
            previous = plan["triangles"]
            levels.append(
                {"triangles": previous, "sha256": hashlib.sha256(data).hexdigest()}
            )
        report[name] = levels
    (run / "lods.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


def at(rows, index):
    if type(index) is not int or not 0 <= index < len(rows):
        raise ValueError(f"invalid GLB index {index}")
    return rows[index]


def validate(data):
    try:
        return inspect_glb(data)
    except (
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
        struct.error,
        OverflowError,
        Image.DecompressionBombError,
    ) as exc:
        raise ValueError(f"invalid GLB structure: {exc}") from exc


def inspect_glb(data):
    if not 28 <= len(data) <= MAX_BYTES:
        raise ValueError("GLB size")
    magic, version, total, n, kind = struct.unpack_from("<4sIII4s", data)
    if (
        (magic, version, total, kind) != (b"glTF", 2, len(data), b"JSON")
        or n > len(data) - 28
        or n % 4
    ):
        raise ValueError("GLB header")
    doc = json.loads(data[20 : 20 + n])
    size, kind = struct.unpack_from("<I4s", data, 20 + n)
    binary = memoryview(data)[28 + n :]
    if (
        kind != b"BIN\0"
        or size != len(binary)
        or len(doc["buffers"]) != 1
        or "uri" in doc["buffers"][0]
        or not 0 <= size - doc["buffers"][0]["byteLength"] <= 3
        or doc["asset"]["version"] != "2.0"
        or doc.get("animations")
        or doc.get("skins")
        or doc.get("extensionsRequired")
    ):
        raise ValueError("expected static GLB with one internal BIN")
    for view in doc["bufferViews"]:
        start = view.get("byteOffset", 0)
        if (
            view["buffer"] != 0
            or start < 0
            or not 0 < view["byteLength"] <= size - start
        ):
            raise ValueError("invalid buffer view")
    images = doc["images"]
    if not 1 <= len(images) <= 16:
        raise ValueError("expected 1..16 embedded images")
    dimensions = []
    for image in images:
        if "uri" in image or image["mimeType"] not in ("image/png", "image/jpeg"):
            raise ValueError("only embedded PNG/JPEG")
        view = at(doc["bufferViews"], image["bufferView"])
        start = view.get("byteOffset", 0)
        with Image.open(
            io.BytesIO(binary[start : start + view["byteLength"]]),
            formats=["PNG", "JPEG"],
        ) as im:
            if max(im.size) > 2048 or Image.MIME[im.format] != image["mimeType"]:
                raise ValueError("texture exceeds 2048 or MIME mismatch")
            im.load()
            dimensions.append(im.size)
    for texture in doc["textures"]:
        at(images, texture["source"])

    def accessor(index, kind):
        a = at(doc["accessors"], index)
        view = at(doc["bufferViews"], a["bufferView"])
        width = {"VEC3": 3, "VEC2": 2, "SCALAR": 1}[kind] * {
            5121: 1,
            5123: 2,
            5125: 4,
            5126: 4,
        }[a["componentType"]]
        stride = view.get("byteStride", width)
        offset = a.get("byteOffset", 0)
        count = a["count"]
        if (
            a["type"] != kind
            or type(count) is not int
            or count < 1
            or "sparse" in a
            or offset < 0
            or stride < width
            or offset + (count - 1) * stride + width > view["byteLength"]
        ):
            raise ValueError("invalid geometry accessor")
        return a

    triangles = 0
    materials = set()
    bound = set()
    for mesh in doc["meshes"]:
        for prim in mesh["primitives"]:
            attrs = prim["attributes"]
            if (
                prim.get("mode", 4) != 4
                or "TEXCOORD_0" not in attrs
                or prim.get("targets")
            ):
                raise ValueError("expected triangles with UV0")
            pos = accessor(attrs["POSITION"], "VEC3")
            if (
                pos["componentType"] != 5126
                or accessor(attrs["TEXCOORD_0"], "VEC2")["count"] != pos["count"]
            ):
                raise ValueError("bad position or UV count")
            if any(
                not math.isfinite(v) or abs(v) > 100 for v in pos["min"] + pos["max"]
            ):
                raise ValueError("position bounds")
            count = pos["count"]
            if (
                "NORMAL" in attrs
                and accessor(attrs["NORMAL"], "VEC3")["count"] != count
            ):
                raise ValueError("bad normal count")
            if "indices" in prim:
                indices = accessor(prim["indices"], "SCALAR")
                count = indices["count"]
                if indices["componentType"] == 5126 or count > 300000:
                    raise ValueError("invalid indices")
                view = doc["bufferViews"][indices["bufferView"]]
                offset = view.get("byteOffset", 0) + indices.get("byteOffset", 0)
                fmt = {5121: "B", 5123: "H", 5125: "I"}[indices["componentType"]]
                if (
                    "byteStride" in view
                    or max(struct.unpack_from(f"<{count}{fmt}", binary, offset))
                    >= pos["count"]
                ):
                    raise ValueError("invalid vertex index")
            if count % 3:
                raise ValueError("incomplete triangles")
            triangles += count // 3
            if triangles > 100000:
                raise ValueError("triangle limit exceeded")
            material = at(doc["materials"], prim["material"])
            materials.add(prim["material"])
            pbr = material["pbrMetallicRoughness"]
            if not isinstance(pbr.get("baseColorTexture"), dict):
                raise ValueError("missing base color texture")
            for binding in (
                pbr["baseColorTexture"],
                pbr.get("metallicRoughnessTexture"),
                material.get("normalTexture"),
            ):
                if binding is not None:
                    if binding.get("texCoord", 0) != 0:
                        raise ValueError("expected UV0")
                    bound.add(at(doc["textures"], binding["index"])["source"])
    if not 1 <= triangles <= 100000 or not 1 <= len(materials) <= 8 or not bound:
        raise ValueError("expected 1..100000 triangles and 1..8 textured slots")
    return dict(
        triangles=triangles,
        materials=len(materials),
        textures=dimensions,
        bound=len(bound),
    )


def prepare(path, run):
    if path and path.stat().st_size > MAX_BYTES:
        raise ValueError("GLB exceeds 64 MiB")
    data = sample() if path is None else path.read_bytes()
    plan = dict(
        sha256=hashlib.sha256(data).hexdigest(),
        source="local" if path else "calibration",
        **validate(data),
    )
    (run / "candidate.glb").write_bytes(data)
    (run / "pbr.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    return plan


def batch(folder, run, names):
    ledger = folder / "studio.json"
    records = (
        json.loads(ledger.read_text(encoding="utf-8")) if ledger.exists() else None
    )
    rows = {}
    seen = set()
    for name in names:
        target = run / name
        target.mkdir()
        plan = prepare(folder / (name + ".glb"), target)
        if plan["sha256"] in seen:
            raise ValueError(f"duplicate GLB: {name}")
        seen.add(plan["sha256"])
        if records is not None:
            record = records[name]
            if record["sha256"] != plan["sha256"]:
                raise ValueError(f"studio asset mismatch: {name}")
            credits = record["credits"]
            if type(credits) is not int or credits < 0:
                raise ValueError(f"invalid credits: {name}")
            plan.update(task=str(UUID(record["task"])), credits=credits)
        rows[name] = plan
    (run / "batch.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    return rows


def verify_preview(run, plan):
    report = json.loads((run / "imported.json").read_text(encoding="utf-8"))
    if (
        len(report["textures"]) < plan["bound"]
        or report["uv"] < 1
        or report["sections"] < 1
    ):
        raise ValueError("incomplete PBR import")
    with Image.open(run / "PBR.png") as image:
        if image.size != (960, 540) or not any(
            high - low > 8 for low, high in image.convert("RGB").getextrema()
        ):
            raise ValueError("blank or wrong-sized PBR preview")
