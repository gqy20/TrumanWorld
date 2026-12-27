"""Bake resident clips onto the Studio UE5 cast in Blender 5.2."""

import json
import math
import sys
from pathlib import Path

import bpy
import bmesh
from mathutils import Euler, Matrix, Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_character as source  # noqa: E402

# Measured on the normalized 1.70 m Studio exports: eye height, half spacing,
# mouth height and depth, wrist X at ear, target stature.
LANDMARKS = {
    "resident-01": (1.499, 0.052, 1.410, -0.137, -0.168, 1.78),
    "resident-02": (1.471, 0.052, 1.383, -0.154, -0.163, 1.64),
    "resident-03": (1.478, 0.051, 1.37, -0.145, -0.175, 1.75),
    "resident-04": (1.443, 0.049, 1.35, -0.211, -0.178, 1.68),
    "resident-05": (1.548, 0.05, 1.439, -0.164, -0.183, 1.81),
    "resident-06": (1.416, 0.048, 1.335, -0.16, -0.173, 1.69),
    "resident-07": (1.472, 0.052, 1.382, -0.128, -0.167, 1.77),
    "resident-08": (1.42, 0.048, 1.336, -0.14, -0.16, 1.57),
    "resident-09": (1.478, 0.049, 1.39, -0.159, -0.17, 1.79),
    "resident-10": (1.477, 0.053, 1.38, -0.155, -0.174, 1.7),
    "resident-11": (1.532, 0.052, 1.437, -0.133, -0.171, 1.86),
    "resident-12": (1.49, 0.052, 1.4, -0.141, -0.17, 1.62),
    "resident-13": (1.498, 0.051, 1.386, -0.139, -0.175, 1.73),
    "resident-14": (1.45, 0.052, 1.349, -0.135, -0.167, 1.66),
    "resident-15": (1.47, 0.051, 1.38, -0.137, -0.168, 1.81),
    "resident-16": (1.48, 0.05, 1.389, -0.162, -0.171, 1.72),
    "resident-17": (1.49, 0.052, 1.397, -0.144, -0.164, 1.755),
    "resident-18": (1.496, 0.054, 1.399, -0.16, -0.165, 1.675),
    "resident-19": (1.5, 0.049, 1.395, -0.151, -0.177, 1.83),
    "resident-20": (1.478, 0.053, 1.381, -0.165, -0.176, 1.63),
    "resident-21": (1.461, 0.048, 1.365, -0.149, -0.174, 1.8),
    "resident-22": (1.49, 0.05, 1.383, -0.149, -0.17, 1.645),
    "resident-23": (1.472, 0.046, 1.372, -0.126, -0.16, 1.76),
    "resident-24": (1.46, 0.05, 1.36, -0.151, -0.17, 1.6),
    "alice": (1.409, 0.061, 1.337, -0.215, -0.191, 1.70),
    "bob": (1.468, 0.051, 1.371, -0.143, -0.169, 1.76),
    "friend": (1.479, 0.054, 1.400, -0.133, -0.182, 1.84),
    "neighbor": (1.411, 0.060, 1.325, -0.230, -0.194, 1.66),
    "spouse": (1.457, 0.060, 1.369, -0.188, -0.182, 1.72),
    "truman": (1.504, 0.048, 1.425, -0.131, -0.165, 1.80),
}


def ramp(v, lo, hi):
    t = min(1, max(0, (v - lo) / (hi - lo)))
    return t * t * (3 - 2 * t)


# Palm frame in the Alice C rest pose. Local -Z follows the middle finger.
PALM = Quaternion((0, 1, 0), 0.56)
GRIPS = {
    "drink": Quaternion((1, 0, 0), -math.pi / 2) @ Quaternion((0, 1, 0), -math.pi / 2),
    "phone": Quaternion((1, 0, 0), math.pi),
}


def accessories(body, rig):
    # Skin to child bones so the wrist controls both props through blends and turns.
    wrist = rig.data.bones["hand_r"].head_local.copy()
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    for name in GRIPS:
        bone = rig.data.edit_bones.new("prop_" + name)
        bone.parent = rig.data.edit_bones["hand_r"]
        bone.head = wrist
        bone.tail = wrist + Vector((0, 0, 0.03))
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.context.view_layer.objects.active = body
    bm = bmesh.new()
    bm.from_mesh(body.data)
    weights = bm.verts.layers.deform.verify()
    for name, parts in {
        "drink": [
            ("Mint", (0.04, 0.44, 0.36), (0.101, 0.047, 0), (0.042, 0.042, 0.058)),
            ("Cream", (0.94, 0.78, 0.47), (0.101, 0.047, 0.056), (0.045, 0.045, 0.005)),
            ("Coffee", (0.09, 0.028, 0.012), (0.101, 0.047, 0.061), (0.039, 0.039, 0.001)),
        ],
        "phone": [
            ("Case", (0.018, 0.046, 0.084), (0.021, 0, 0.102), (0.009, 0.044, 0.084)),
            ("Lens", (0.12, 0.31, 0.39), (0.010, 0, 0.163), (0.003, 0.017, 0.011)),
        ],
    }.items():
        group = body.vertex_groups.new(name="prop_" + name)
        for label, color, center, scale in parts:
            mat = bpy.data.materials.new(label)
            mat.use_nodes = True
            mat.node_tree.nodes.get("Principled BSDF").inputs["Base Color"].default_value = (
                *color,
                1,
            )
            body.data.materials.append(mat)
            if name == "drink":
                verts = bmesh.ops.create_cone(
                    bm,
                    cap_ends=True,
                    cap_tris=True,
                    calc_uvs=True,
                    segments=32,
                    radius1=0.83 if label == "Mint" else 1,
                    radius2=1,
                    depth=2,
                )["verts"]
            else:
                verts = bmesh.ops.create_cube(bm, size=2, calc_uvs=True)["verts"]
            for v in verts:
                v.co = wrist + PALM @ (
                    GRIPS[name].inverted() @ (Vector(center) + v.co * Vector(scale))
                )
                v[weights][group.index] = 1
                for face in v.link_faces:
                    face.material_index = len(body.data.materials) - 1
    bm.to_mesh(body.data)
    bm.free()
    body.data.update()


def grasp(rig, name, frame):
    for prop in GRIPS:
        bone = rig.pose.bones["prop_" + prop]
        bone.scale = (1 if prop == name else 0.0001,) * 3
        bone.keyframe_insert("scale", frame=frame)
    for finger in ("index", "middle", "ring", "pinky", "thumb"):
        for i in range(1, 4):
            bone = rig.pose.bones[f"{finger}_0{i}_r"]
            curl = 0.08
            if name in GRIPS:
                curl = ((0.36, 0.84, 0.65) if name == "drink" else (-0.08, 0.10, 0.14))[i - 1]
                if finger == "thumb":
                    curl = -0.22
            rest = bone.bone.matrix_local.to_quaternion()
            bone.rotation_quaternion = rest.inverted() @ Quaternion((0, 1, 0), -curl) @ rest
            bone.keyframe_insert("rotation_quaternion", frame=frame)
    if name not in GRIPS:
        return
    upper, lower, hand = [rig.pose.bones[b + "_r"] for b in ("upperarm", "lowerarm", "hand")]
    sip = {1: 0, 15: 0.6, 29: 1, 39: 0.6, 48: 0}.get(frame, 0)
    wrist = (
        Vector((-0.23 + 0.116 * sip, -0.272 - 0.026 * sip, 1.01 + 0.30 * sip))
        if name == "drink"
        else Vector((-0.191, -0.095, 1.245))
    )
    # Solve elbow on a fixed outward pole in armature space.
    start = upper.bone.head_local
    if resident != "alice":
        if name == "drink":
            wrist.y += mouth_y + 0.215
            wrist.z += mouth_z - 1.337
        else:
            wrist = Vector((ear_x, mouth_y + 0.118, eye_z - 0.167))
        wrist *= height / 1.7
    offset = wrist - start
    a = (lower.bone.head_local - start).length
    b = (hand.bone.head_local - lower.bone.head_local).length
    d = offset.length
    if resident != "alice" and d >= a + b:
        wrist = start + offset.normalized() * (a + b - 0.003)
        offset = wrist - start
        d = offset.length
    assert abs(a - b) < d < a + b
    axis = offset.normalized()
    pole = Vector((-0.65, -0.42, -1))
    along = (a * a - b * b + d * d) / (2 * d)
    elbow = (
        start
        + axis * along
        + (pole - axis * pole.dot(axis)).normalized() * math.sqrt(a * a - along * along)
    )
    parent = Quaternion()
    for bone, delta in (
        (upper, (lower.bone.head_local - start).rotation_difference(elbow - start)),
        (lower, (hand.bone.head_local - lower.bone.head_local).rotation_difference(wrist - elbow)),
        (hand, Quaternion((1, 0, 0), -0.53 * sip) @ GRIPS[name] @ PALM.inverted()),
    ):
        rest = bone.bone.matrix_local.to_quaternion()
        bone.rotation_quaternion = rest.inverted() @ parent.inverted() @ delta @ rest
        bone.keyframe_insert("rotation_quaternion", frame=frame)
        parent = delta
    bpy.context.view_layer.update()
    assert (hand.head - wrist).length < 0.003, (name, frame, hand.head, wrist)


def optimize(body, rig):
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
    # The cuff seams on Leo and Nina collapse at the crowd budget.
    ordinary = resident.startswith("resident-") and resident not in {
        "resident-01", "resident-03", "resident-04"
    }
    target = 18000 if ordinary else 44000
    mod.ratio = target / len(body.data.loop_triangles)
    mod.vertex_group = detail.name
    mod.vertex_group_factor = 1.0
    mod.use_collapse_triangulate = True
    bpy.ops.object.modifier_move_to_index(modifier=mod.name, index=0)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    body.vertex_groups.remove(body.vertex_groups["Detail"])
    # Protected UV seams and hands can prevent further reduction on a detailed outfit.
    triangles = len(body.data.loop_triangles)
    assert target - 2000 <= triangles <= 46000 and body.data.uv_layers.active, triangles
    # Blend the apron seam across both thighs without changing total joint weight.
    left, right = (body.vertex_groups["thigh_" + s] for s in "lr")
    for v in body.data.vertices:
        x, y, z = v.co
        if resident == "alice" and 0.62 < z < 0.91 and abs(x) < 0.085 and y < -0.155:
            total = sum(g.weight for g in v.groups if g.group in (left.index, right.index))
            if total:
                w = ramp(x, -0.085, 0.085)
                left.add([v.index], total * w, "REPLACE")
                right.add([v.index], total * (1 - w), "REPLACE")
    bpy.ops.object.vertex_group_limit_total(group_select_mode="ALL", limit=4)
    bpy.ops.object.vertex_group_normalize_all(lock_active=False)
    assert all(abs(sum(g.weight for g in v.groups) - 1) < 0.001 for v in body.data.vertices)
    accessories(body, rig)
    body.shape_key_add(name="Basis")
    blink, smile, speak = [
        body.shape_key_add(name=k, from_mix=False) for k in ("Blink", "Smile", "Speak")
    ]
    raise_brow, frown, doubt = [
        body.shape_key_add(name=k, from_mix=False) for k in ("Surprise", "Frown", "Doubt")
    ]
    # Map each face onto the original eye and mouth falloff bands.
    for v in body.data.vertices:
        x, y, z = v.co
        if (
            y > (-0.115 if resident == "alice" else mouth_y + 0.088)
            or not mouth_z - 0.047 < z < eye_z + 0.081
        ):
            continue
        x *= 0.061 / eye_x
        z = 1.337 + (z - mouth_z) * 0.072 / (eye_z - mouth_z)
        eye = (
            ramp(abs(abs(x) - 0.061), 0.052, 0.034) * ramp(z, 1.452, 1.435) * ramp(z, 1.364, 1.384)
        )
        blink.data[v.index].co.z -= eye * (z - 1.409) * 0.94
        mouth = ramp(abs(x), 0.072, 0.042) * ramp(abs(z - 1.337), 0.044, 0.012)
        smile.data[v.index].co.z += mouth * ramp(abs(x), 0.006, 0.045) * 0.011
        speak.data[v.index].co.z -= mouth * ramp(z, 1.345, 1.328) * 0.008
        brow = ramp(z, 1.432, 1.457) * ramp(z, 1.49, 1.472) * ramp(abs(x), 0.118, 0.085)
        raise_brow.data[v.index].co.z += (
            0.014 * brow + 0.12 * eye * (z - 1.409) - 0.009 * mouth * ramp(z, 1.345, 1.328)
        )
        frown.data[v.index].co.z -= 0.013 * brow * ramp(
            abs(x), 0.094, 0.028
        ) + 0.008 * mouth * ramp(abs(x), 0.01, 0.04)
        doubt.data[v.index].co.z += (0.013 if x > 0 else -0.005) * brow * ramp(abs(x), 0, 0.035)
    for key in (blink, smile, speak, raise_brow, frown, doubt):
        key.value = 0.0
        assert max((p.co - v.co).length for p, v in zip(key.data, body.data.vertices)) > 0.005
    body.active_shape_key_index = 0


def motion_poses():
    poses = source.animation_poses()
    for frame, pose in poses["talk"]:
        pose["head"] = (0.075, -0.045, -0.14) if 1 < frame < 36 else (-0.015, 0, -0.04)
    poses["drink"] = [
        (f, {"head": (tilt, 0, 0)})
        for f, tilt in [(1, 0.08), (15, 0.05), (29, -0.04), (39, 0.05), (48, 0.08)]
    ]
    poses["phone"] = [
        (1, {"head": (0, -0.04, 0)}),
        (20, {"head": (0.07, -0.06, 0.05)}),
        (40, {"head": (0, -0.04, 0)}),
    ]
    poses["idle"] = [
        (1, {}),
        (13, {"spine": (-0.018, 0, 0.013), "head": (0.025, 0.024, 0.09)}),
        (25, {"spine": (-0.035, 0, 0.018), "head": (0.04, 0.018, 0.09)}),
        (37, {"spine": (-0.016, 0, 0), "head": (0.012, 0, -0.025)}),
        (48, {}),
    ]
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
                angle = swing * sign * math.cos(phase)
                if name == "walk" and knee < 0.001:
                    angle = sign * swing * (abs(i - 4) / 2 - 1)
                pose["thigh." + side] = (angle - bend * 0.48, 0, 0)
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
resident = folder.name if folder.name in LANDMARKS or folder.name.startswith("resident-") else "alice"
eye_z, eye_x, mouth_z, mouth_y, ear_x, height = LANDMARKS[resident]
bpy.ops.wm.read_factory_settings(use_empty=True)
source.reset_scene()
reference = source.build_armature("reference")
axes = {b.name: b.matrix_local.to_quaternion() for b in reference.data.bones}
bpy.data.objects.remove(reference, do_unlink=True)
bpy.ops.import_scene.gltf(
    filepath=str(folder / ("Alice-UE5.glb" if resident == "alice" else "rig.glb"))
)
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
joint_count = len(rig.data.bones)
assert abs(mesh.dimensions.z - 1.7) < 0.01 and 64 <= joint_count <= 66
assert (
    mesh.dimensions.x > mesh.dimensions.y
    and rig.data.bones["ball_l"].head_local.y < rig.data.bones["foot_l"].head_local.y
)
folder = folder / "optimized"
folder.mkdir(exist_ok=True)
optimize(mesh, rig)
if height != 1.7:
    scale = Matrix.Scale(height / 1.7, 4)
    mesh.data.transform(scale, shape_keys=True)
    rig.data.transform(scale)
    bpy.context.view_layer.update()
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
        pelvis = rig.pose.bones["pelvis"]
        drop = 0
        for side in "lr":
            foot = rig.pose.bones["foot_" + side]
            pitch = 0
            if name == "walk":
                thigh = rotations["thigh." + side.upper()][0]
                knee = rotations["shin." + side.upper()][0]
                pitch = -(thigh + knee)
                if knee < 0.06:
                    drop = max(drop, 0.72 * (1 - math.cos(thigh + 0.027)))
            rest = foot.bone.matrix_local.to_quaternion()
            foot.rotation_quaternion = rest.inverted() @ Quaternion((1, 0, 0), pitch) @ rest
            foot.keyframe_insert("rotation_quaternion", frame=frame)
        pelvis.location = pelvis.bone.matrix_local.to_quaternion().inverted() @ Vector(
            (0, 0, -drop)
        )
        pelvis.keyframe_insert("location", frame=frame)
        grasp(rig, name, frame)
    rig.animation_data.action = None
for bone in rig.pose.bones:
    bone.matrix_basis.identity()
bpy.context.scene.frame_set(1)
bpy.context.scene.frame_end = 48
bpy.ops.file.pack_all()
bpy.ops.wm.save_as_mainfile(filepath=str(folder / (resident.capitalize() + "-animated.blend")))
source.export_glb(folder / "character.glb", morphs=True)
with (folder / "character.glb").open("rb") as stream:
    assert stream.read(4) == b"glTF"
    stream.seek(12)
    size = int.from_bytes(stream.read(4), "little")
    assert stream.read(4) == b"JSON"
    exported = json.loads(stream.read(size))
    assert (
        len(exported["animations"]) == 18 and len(exported["skins"][0]["joints"]) == joint_count + 2
    )
    assert exported["meshes"][0]["weights"] == [0] * 6
(folder / "manifest.json").write_text(
    json.dumps(
        {
            "resident": resident,
            "animations": source.ANIMATIONS,
            "stats": {
                "bones": len(rig.data.bones),
                "height": mesh.dimensions.z,
                "triangles": len(mesh.data.loop_triangles),
            },
        }
    )
)
print("TW_STUDIO_BAKED", resident, len(bpy.data.actions), mesh.dimensions[:])
