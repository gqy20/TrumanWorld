"""读取仓库模型清单，不加载二进制网格。"""

import hashlib
import json
import re
import struct
from pathlib import Path
from uuid import UUID


def demo_plan(folder):
    """Reconcile local receipts, including paid attempts not yet downloaded."""
    catalog = json.loads((folder / "catalog.json").read_text(encoding="utf-8"))
    assets = catalog["assets"]
    for name, item in assets.items():
        lod = item["lod"]
        if not (
            re.fullmatch(r"[A-G][0-9]{2}", name)
            and len(lod) == 3
            and all(type(n) is int for n in lod)
            and 100000 > lod[0] > lod[1] > lod[2] > 0
        ):
            raise ValueError(f"invalid demo asset: {name}")
    limit, price, retries = (
        catalog[k] for k in ("credit_limit", "credits_per_item", "reserve_retries")
    )
    if not (
        all(type(n) is int and n >= 0 for n in (limit, price, retries))
        and price
        and (len(assets) + retries) * price <= limit <= 3960
    ):
        raise ValueError("invalid demo budget")
    ledger = folder / "studio.json"
    records = json.loads(ledger.read_text(encoding="utf-8")) if ledger.exists() else {}
    tasks = set()
    spent = 0
    for name, record in records.items():
        key, _, suffix = name.partition("-")
        if key not in assets or (name != key and not re.fullmatch(r"r[1-9][0-9]*", suffix)):
            raise ValueError(f"unknown demo receipt: {name}")
        task = UUID(record["task"])
        credits = record["credits"]
        if task in tasks or type(credits) is not int or credits < 0:
            raise ValueError(f"invalid demo receipt: {name}")
        tasks.add(task)
        spent += credits
    if spent > limit:
        raise ValueError(f"demo budget exceeded: {spent} > {limit}")
    ready = {}
    for name in assets:
        path = folder / f"{name}.glb"
        if not path.is_file():
            continue
        info = describe(path, "demo")
        if info["state"] == "lfs_pointer":
            continue
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != records.get(name, {}).get("sha256"):
            raise ValueError(f"missing or mismatched studio receipt: {name}")
        ready[name] = dict(info, sha256=digest)
    return catalog, dict(
        spent=spent,
        remaining=limit - spent,
        estimated_new=price * len(assets.keys() - records.keys()),
        ready=ready,
    )


def describe(path, source):
    with path.open("rb") as stream:
        header = stream.read(20)
        if header.startswith(b"version https://git-"):
            if source == "web":
                raise ValueError(f"缺少 GLB 实体: {path}")
            return {"state": "lfs_pointer"}
        if path.suffix == ".blend":
            return {"state": "local"}
        if len(header) != 20:
            raise ValueError(f"GLB 文件截断: {path}")
        magic, version, total, length, kind = struct.unpack("<4sIII4s", header)
        if (
            (magic, version, kind) != (b"glTF", 2, b"JSON")
            or total != path.stat().st_size
            or length > total - 20
        ):
            raise ValueError(f"GLB 头无效: {path}")
        data = json.loads(stream.read(length))
    primitives = [p for mesh in data["meshes"] for p in mesh["primitives"]]
    result = {
        "state": "local",
        "meshes": len(data["meshes"]),
        "skins": len(data.get("skins", [])),
        "animations": len(data.get("animations", [])),
    }
    if source == "web":
        extras = data["nodes"][0]["extras"]
        if (
            not primitives
            or result["skins"]
            or extras.get("forward") != "+Z"
            or any(p.get("mode", 4) != 4 or "COLOR_0" not in p["attributes"] for p in primitives)
        ):
            raise ValueError(f"需要 +Z 朝前的静态顶点色三角网格: {path}")
        if data.get("images") or any("uri" in b for b in data["buffers"]):
            raise ValueError(f"不支持纹理或外部缓冲区: {path}")
        result.update(id=extras["assetId"], unit=extras["unit"])
    result["triangles"] = sum(
        data["accessors"][p.get("indices", p["attributes"]["POSITION"])]["count"] // 3
        for p in primitives
        if p.get("mode", 4) == 4
    )
    return result


def inventory(repo: Path):
    rows = []
    for source, folder, pattern in [
        ("web", "frontend/public/world", "*.glb"),
        ("godot", "godot/world-client/assets", "*.glb"),
        ("blender", "art/blender", "*.blend"),
    ]:
        for path in sorted((repo / folder).rglob(pattern)):
            rel = path.relative_to(repo).as_posix()
            rows.append({"path": rel, "id": rel, "source": source, **describe(path, source)})
    demo = repo / "art/tripo/narrative_world/demo"
    if (demo / "catalog.json").is_file():
        _, plan = demo_plan(demo)
        for name, info in plan["ready"].items():
            rel = (demo / f"{name}.glb").relative_to(repo).as_posix()
            rows.append(dict(path=rel, id="demo." + name, source="demo", **info))
    names = [Path(r["path"]).stem.lower().replace("-", "_") for r in rows if r["source"] == "web"]
    if len(set(names)) != len(names):
        raise ValueError("Web 模型的 UE 目标目录重名")
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("资产 ID 重复")
    return rows
