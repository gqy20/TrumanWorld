"""Bake the original resident clips onto the Studio UE5 Alice C sample in Blender 5.2."""

import json
import math
import sys
from pathlib import Path

import bpy
import bmesh
from mathutils import Euler, Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_character as source  # noqa: E402


def ramp(v, lo, hi):
    t = min(1, max(0, (v - lo) / (hi - lo)))
    return t * t * (3 - 2 * t)


def optimize(body):
    # Preserve small facial features and fingers during collapse.
    bpy.context.view_layer.objects.active = body
    # GLB splits positions at UV seams. Collapse connected geometry, keep UVs per loop.
    bm = bmesh.new()
    bm.from_mesh(body.data)
    bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=0.00001)
    bm.to_mesh(body.data)
    bm.free()
    body.data.update()
    detail = body.vertex_groups.new(name="Detail")
    uv = body.data.uv_layers.active.data
    first_uv = {}
    locked = set()
    for loop in body.data.loops:
        point = tuple(uv[loop.index].uv)
        if first_uv.setdefault(loop.vertex_index, point) != point:
            locked.add(loop.vertex_index)
    detail.add(list(range(len(body.data.vertices))), 1, "REPLACE")
    detail.add(
        [
            v.index
            for v in body.data.vertices
            if (v.co.z > 1.285 and v.co.y < -0.11) or abs(v.co.x) > 0.32 or v.index in locked
        ],
        0,
        "REPLACE",
    )
    mod = body.modifiers.new("LOD0", "DECIMATE")
    mod.ratio = 44000 / len(body.data.loop_triangles)
    mod.vertex_group = detail.name
    mod.vertex_group_factor = 1.0
    mod.use_collapse_triangulate = True
    bpy.ops.object.modifier_move_to_index(modifier=mod.name, index=0)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    body.vertex_groups.remove(body.vertex_groups["Detail"])
    assert 42000 <= len(body.data.loop_triangles) <= 46000 and body.data.uv_layers.active, len(
        body.data.loop_triangles
    )
    # Blend the apron seam across both thighs without changing total joint weight.
    left, right = (body.vertex_groups["thigh_" + s] for s in "lr")
    for v in body.data.vertices:
        x, y, z = v.co
        if 0.62 < z < 0.91 and abs(x) < 0.085 and y < -0.155:
            total = sum(g.weight for g in v.groups if g.group in (left.index, right.index))
            if total:
                w = ramp(x, -0.085, 0.085)
                left.add([v.index], total * w, "REPLACE")
                right.add([v.index], total * (1 - w), "REPLACE")
    bpy.ops.object.vertex_group_limit_total(group_select_mode="ALL", limit=4)
    bpy.ops.object.vertex_group_normalize_all(lock_active=False)
    assert all(abs(sum(g.weight for g in v.groups) - 1) < 0.001 for v in body.data.vertices)
    body.shape_key_add(name="Basis")
    blink, smile, speak = [
        body.shape_key_add(name=k, from_mix=False) for k in ("Blink", "Smile", "Speak")
    ]
    # Landmark coordinates are specific to the 170 cm Alice C export.
    for v in body.data.vertices:
        x, y, z = v.co
        if y > -0.115 or not 1.29 < z < 1.49:
            continue
        eye = (
            ramp(abs(abs(x) - 0.061), 0.052, 0.034) * ramp(z, 1.452, 1.435) * ramp(z, 1.364, 1.384)
        )
        blink.data[v.index].co.z -= eye * (z - 1.409) * 0.94
        mouth = ramp(abs(x), 0.072, 0.042) * ramp(abs(z - 1.337), 0.044, 0.012)
        smile.data[v.index].co.z += mouth * ramp(abs(x), 0.006, 0.045) * 0.011
        speak.data[v.index].co.z -= mouth * ramp(z, 1.345, 1.328) * 0.008
    for key in (blink, smile, speak):
        key.value = 0.0
        assert max((p.co - v.co).length for p, v in zip(key.data, body.data.vertices)) > 0.005
    body.active_shape_key_index = 0


def motion_poses():
    poses = source.animation_poses()
    for name, length, swing in (("walk", 24, 0.36), ("jog", 18, 0.54)):
        frames = []
        for i in range(9):
            phase = i * math.pi / 4
            pose = {
                "spine": (0.035, 0, 0.055 * math.cos(phase)),
                "head": (-0.02, 0, -0.035 * math.cos(phase)),
            }
            for side, sign in (("L", 1), ("R", -1)):
                knee = max(0, math.sin(phase) * sign)
                bend = 0.055 + (0.52 if name == "walk" else 0.94) * knee
                pose["thigh." + side] = (swing * sign * math.cos(phase) - bend * 0.48, 0, 0)
                pose["shin." + side] = (bend, 0, 0)
                pose["upper_arm." + side] = (-0.7 * swing * sign * math.cos(phase), 0, 0)
                pose["forearm." + side] = (-0.24 if name == "walk" else -0.85, 0, 0)
            frames.append((1 + round(i * length / 8), pose))
        poses[name] = frames
    poses["sit"] = [
        (1, {}),
        (
            10,
            {
                "spine": (0.28, 0, 0),
                "thigh.L": (-0.65, 0, 0),
                "thigh.R": (-0.65, 0, 0),
                "shin.L": (0.68, 0, 0),
                "shin.R": (0.68, 0, 0),
            },
        ),
        (
            24,
            {
                "spine": (0.06, 0, 0),
                "thigh.L": (-1.49, 0, 0),
                "thigh.R": (-1.49, 0, 0),
                "shin.L": (1.47, 0, 0),
                "shin.R": (1.47, 0, 0),
                "forearm.L": (-0.68, 0, 0),
                "forearm.R": (-0.68, 0, 0),
            },
        ),
    ]
    return poses


source.require_blender_version()
folder = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
bpy.ops.wm.read_factory_settings(use_empty=True)
source.reset_scene()
reference = source.build_armature("reference")
axes = {b.name: b.matrix_local.to_quaternion() for b in reference.data.bones}
bpy.data.objects.remove(reference, do_unlink=True)
bpy.ops.import_scene.gltf(filepath=str(folder / "Alice-UE5.glb"))
(rig,) = [o for o in bpy.context.scene.objects if o.type == "ARMATURE"]
(mesh,) = [o for o in rig.children if o.type == "MESH"]
for o in list(bpy.context.scene.objects):
    if o.type == "MESH" and o != mesh:
        if o.name != "Icosphere" or len(o.data.vertices) != 42:
            raise ValueError(o.name)
        bpy.data.objects.remove(o, do_unlink=True)
# Studio +X forward to the project's -Y forward. Apply once to rest mesh and bones.
rig.rotation_mode = "XYZ"
rig.rotation_euler.z -= math.pi / 2
rig.scale *= 1.7 / mesh.dimensions.z
bpy.context.view_layer.update()
rig.location.z -= min((mesh.matrix_world @ Vector(p)).z for p in mesh.bound_box)
bpy.ops.object.select_all(action="DESELECT")
for o in (rig, mesh):
    o.select_set(True)
bpy.context.view_layer.objects.active = rig
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
bpy.context.view_layer.update()
assert abs(mesh.dimensions.z - 1.7) < 0.01 and len(rig.data.bones) == 66
assert (
    mesh.dimensions.x > mesh.dimensions.y
    and rig.data.bones["ball_l"].head_local.y < rig.data.bones["foot_l"].head_local.y
)
folder = folder / "optimized"
folder.mkdir(exist_ok=True)
optimize(mesh)
mapping = {"pelvis": "pelvis", "spine": "spine_01", "head": "head"}
for old, new in [
    ("upper_arm", "upperarm"),
    ("forearm", "lowerarm"),
    ("hand", "hand"),
    ("thigh", "thigh"),
    ("shin", "calf"),
]:
    for side in "LR":
        mapping[old + "." + side] = new + "_" + side.lower()
rig.animation_data_create()
for name, poses in motion_poses().items():
    action = bpy.data.actions.new(name)
    action.use_fake_user = True
    rig.animation_data.action = action
    for frame, rotations in poses:
        for old, new in mapping.items():
            bone = rig.pose.bones[new]
            rest = bone.bone.matrix_local.to_quaternion()
            delta = (
                axes[old]
                @ Euler(rotations.get(old, (0, 0, 0))).to_quaternion()
                @ axes[old].inverted()
            )
            # Body turns are around stage Z. The donor rig's local Z points sideways.
            pitch, roll, yaw = rotations.get(old, (0, 0, 0))
            side = 1 if new.endswith("_l") else -1
            if new in ("pelvis", "spine_01", "head"):
                delta = Euler((pitch, roll, yaw)).to_quaternion()
            elif new.startswith("upperarm"):
                spread = 0.31 * side
                if name in ("celebrate", "surprised", "wave"):
                    spread -= yaw * (1.95 if name == "celebrate" else 1)
                elif name in ("carry", "read", "use_object", "phone", "think", "drink"):
                    spread += 0.16 * side * min(1, abs(pitch) * 2)
                delta = Quaternion((1, 0, 0), pitch) @ Quaternion((0, 1, 0), spread)
            elif new.startswith("lowerarm"):
                bend = pitch * (1.45 if name in ("phone", "think", "drink") else 1)
                delta = Euler((bend, -yaw if name == "wave" else 0, 0)).to_quaternion()
            elif new.startswith("hand"):
                delta = Quaternion((1, 0, 0), pitch * 0.35)
            bone.rotation_mode = "QUATERNION"
            bone.rotation_quaternion = rest.inverted() @ delta @ rest
            bone.keyframe_insert("rotation_quaternion", frame=frame)
    rig.animation_data.action = None
for bone in rig.pose.bones:
    bone.matrix_basis.identity()
bpy.context.scene.frame_set(1)
bpy.context.scene.frame_end = 48
bpy.ops.file.pack_all()
bpy.ops.wm.save_as_mainfile(filepath=str(folder / "Alice-animated.blend"))
source.export_glb(folder / "character.glb", morphs=True)
with (folder / "character.glb").open("rb") as stream:
    assert stream.read(4) == b"glTF"
    stream.seek(12)
    size = int.from_bytes(stream.read(4), "little")
    assert stream.read(4) == b"JSON"
    exported = json.loads(stream.read(size))
    assert len(exported["animations"]) == 18 and len(exported["skins"][0]["joints"]) == 66
    assert exported["meshes"][0]["weights"] == [0, 0, 0]
(folder / "manifest.json").write_text(
    json.dumps(
        {
            "animations": source.ANIMATIONS,
            "stats": {
                "bones": len(rig.data.bones),
                "height": mesh.dimensions.z,
                "triangles": len(mesh.data.loop_triangles),
            },
        }
    )
)
print("TW_ALICE_BAKED", len(bpy.data.actions), mesh.dimensions[:])
