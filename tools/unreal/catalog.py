"""读取仓库模型清单，不加载二进制网格。"""

import json
import struct
from pathlib import Path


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
    names = [Path(r["path"]).stem.lower().replace("-", "_") for r in rows if r["source"] == "web"]
    if len(set(names)) != len(names):
        raise ValueError("Web 模型的 UE 目标目录重名")
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("资产 ID 重复")
    return rows
