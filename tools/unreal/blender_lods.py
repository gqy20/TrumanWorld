"""Run inside Blender. Build each level directly from the validated source."""

import hashlib
import json
import math
import struct
import sys
from pathlib import Path

import bmesh
import bpy


def chunks(path):
    data = path.read_bytes()
    size = struct.unpack_from("<I", data, 12)[0]
    return json.loads(data[20 : 20 + size]), data[28 + size :]


def restore_material(source, path):
    # Reuse the original compressed PBR maps without a Blender image re-encode.
    original, pixels = chunks(source)
    doc, binary = chunks(path)
    if len(original["materials"]) != 1 or len(doc["meshes"][0]["primitives"]) != 1:
        raise ValueError("expected one material and one primitive")
    for key in ("images", "materials", "textures", "samplers", "extensionsUsed"):
        if key in original:
            doc[key] = original[key]
    doc["meshes"][0]["primitives"][0]["material"] = 0
    for image in doc["images"]:
        view = original["bufferViews"][image["bufferView"]]
        offset = view.get("byteOffset", 0)
        size = view["byteLength"]
        image["bufferView"] = len(doc["bufferViews"])
        doc["bufferViews"].append(
            dict(buffer=0, byteOffset=len(binary), byteLength=size)
        )
        binary += pixels[offset : offset + size] + bytes(-size % 4)
    doc["buffers"][0]["byteLength"] = len(binary)
    header = json.dumps(doc, separators=(",", ":")).encode()
    header += b" " * (-len(header) % 4)
    path.write_bytes(
        struct.pack(
            "<4sIII4s", b"glTF", 2, 28 + len(header) + len(binary), len(header), b"JSON"
        )
        + header
        + struct.pack("<I4s", len(binary), b"BIN\0")
        + binary
    )


def cup_uv(mesh):
    # This atlas has a continuous cream/green/cream strip around x=1200..1320.
    # Map by height after collapse so the stripe stays straight across large faces.
    uv = mesh.uv_layers.active.data
    for face in mesh.polygons:
        center = face.center
        handle = center.y > 0.234
        interior = center.x * face.normal.x + (center.y + 0.13) * face.normal.y < 0
        for index in face.loop_indices:
            x, y, z = mesh.vertices[mesh.loops[index].vertex_index].co
            if handle or interior or abs(face.normal.z) > 0.85:
                u, v = 1540 + 175 * z, 355 + 115 * (x + y)
            else:
                u = 1201 + (0.87 - z / 0.73752) * 628
                v = 350 + 34 * math.atan2(y + 0.13, x)
            uv[index].uv = (u / 2048, 1 - v / 2048)


def build(folder, budget):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    source = folder / "candidate.glb"
    bpy.ops.import_scene.gltf(filepath=str(source), merge_vertices=True)
    (obj,) = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    reference = obj.copy()
    reference.data = obj.data.copy()
    bpy.context.collection.objects.link(reference)
    reference.select_set(False)
    # Tripo splits positions at shading seams. Weld coincident vertices, keeping loop UVs.
    mesh = bmesh.new()
    mesh.from_mesh(obj.data)
    bmesh.ops.remove_doubles(
        mesh, verts=list(mesh.verts), dist=max(obj.dimensions) * 1e-6
    )
    mesh.to_mesh(obj.data)
    mesh.free()
    obj.data.update()
    base = len(obj.data.loop_triangles)
    decimate = obj.modifiers.new("Budget", "DECIMATE")
    decimate.use_collapse_triangulate = True
    transfer = obj.modifiers.new("Reference surface", "DATA_TRANSFER")
    transfer.object = reference
    transfer.use_loop_data = True
    transfer.data_types_loops = {"CUSTOM_NORMAL"}
    transfer.loop_mapping = "POLYINTERP_NEAREST"
    striped = hashlib.sha256(source.read_bytes()).hexdigest() == (
        "e80072e031904a440254a6af9a7a0eac6d5ed535dc365b29d768f12b9b2844cc"
    )
    targets = [budget >> i for i in range(3)] if isinstance(budget, int) else budget
    for level, target in enumerate(targets):
        # Collapse stops on whole edges, so leave room for an odd final face count.
        decimate.ratio = min(1.0, max(1, target - 4) / base)
        deps = bpy.context.evaluated_depsgraph_get()
        actual = len(obj.evaluated_get(deps).data.loop_triangles)
        if actual > target:
            decimate.ratio = max(1, 2 * target - actual - 8) / base
            actual = len(obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data.loop_triangles)
            if actual > target:
                raise ValueError(f"{folder.name} LOD{level}: {actual} exceeds {target}")
        path = folder / f"LOD{level}" / "candidate.glb"
        path.parent.mkdir()
        if striped:
            deps = bpy.context.evaluated_depsgraph_get()
            result = bpy.data.meshes.new_from_object(obj.evaluated_get(deps))
            cup_uv(result)
            cup = bpy.data.objects.new("Cup", result)
            bpy.context.collection.objects.link(cup)
            cup.matrix_world = obj.matrix_world
            obj.select_set(False)
            cup.select_set(True)
        bpy.ops.export_scene.gltf(
            filepath=str(path),
            use_selection=True,
            export_apply=True,
            export_materials="NONE",
            export_format="GLB",
            export_cameras=False,
            export_animations=False,
            export_yup=True,
        )
        restore_material(source, path)
        if striped:
            bpy.data.objects.remove(cup, do_unlink=True)
            obj.select_set(True)


run = Path(sys.argv[-1])
for name, budget in json.loads((run / "budgets.json").read_text()).items():
    build(run / name, budget)
print("TW_LODS_EXPORTED")
