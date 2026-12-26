"""仅由独立的 UE Python Commandlet 运行；Generated/Automation 专供重建。"""

import json
from pathlib import Path

import unreal as ue

ROOT = "/Game/Generated/Automation"
MAP = ROOT + "/Sandbox"
actors = ue.get_editor_subsystem(ue.EditorActorSubsystem)
maps = ue.EditorLoadingAndSavingUtils
# 厘米；镜头沿 +X 方向看，+Y 对应画面右侧。
SHAPES = {
    "ground": ("Cube", (0, 0, -15), (26, 38, 0.3), (0.27, 0.48, 0.31)),
    "road": ("Cube", (-380, 0, 2), (4, 34, 0.04), (0.25, 0.28, 0.32)),
}


# 以底面中心定位；三维源模型的展示单位不同，按目标高度等比缩放。
PLACEMENTS = {
    "home": ("home.row", 260, -690, 680),
    "cafe": ("cafe.corner", 260, 690, 610),
    "oak": ("park.old-oak", 100, 0, 420),
}
MODELS = json.loads((Path(ue.Paths.project_saved_dir()) / "Automation/models.json").read_text())


def place(name, asset_id, x, y, height):
    mesh = ue.load_asset(MODELS[asset_id])
    yaw = 180 if "/LOD/Classic_" in MODELS[asset_id] else 90
    actor = spawn(name, ue.StaticMeshActor, (0, 0, 0), yaw=yaw)
    actor.static_mesh_component.set_static_mesh(mesh)
    _, extent = actor.get_actor_bounds(False)
    scale = height / (2 * extent.z)
    actor.set_actor_scale3d(ue.Vector(scale, scale, scale))
    center, extent = actor.get_actor_bounds(False)
    actor.set_actor_location(
        ue.Vector(x - center.x, y - center.y, extent.z - center.z), False, False
    )


def material(name, color):
    path = f"{ROOT}/MI_{name}"
    library = ue.EditorAssetLibrary
    if library.does_asset_exist(path):
        instance = ue.load_asset(path)
    else:
        instance = ue.AssetToolsHelpers.get_asset_tools().create_asset(
            f"MI_{name}", ROOT, ue.MaterialInstanceConstant, ue.MaterialInstanceConstantFactoryNew()
        )
    edit = ue.MaterialEditingLibrary
    edit.set_material_instance_parent(
        instance, ue.load_asset("/Engine/BasicShapes/BasicShapeMaterial")
    )
    if not edit.set_material_instance_vector_parameter_value(
        instance, "Color", ue.LinearColor(*color, 1)
    ):
        raise RuntimeError(path)
    edit.update_material_instance(instance)
    if not library.save_loaded_asset(instance, only_if_is_dirty=False):
        raise RuntimeError(path)
    return instance


def spawn(name, asset, position, pitch=0, yaw=0):
    ue.log(f"TW_SPAWN id={name} position={position} yaw={yaw}")
    actor = actors.spawn_actor_from_class(
        asset, ue.Vector(*position), ue.Rotator(pitch=pitch, yaw=yaw)
    )
    actor.set_actor_label(name)
    actor.set_editor_property("tags", [ue.Name(name)])
    return actor


CHARACTERS = json.loads(
    (Path(ue.Paths.project_saved_dir()) / "Automation/characters.json").read_text()
)
RESIDENTS = {"alice": ((-380, -190, 4), "talk", 20), "bob": ((-380, 190, 4), "idle", 155)}


def resident(name, position, action, yaw):
    info = CHARACTERS[name]
    actor = spawn(name, ue.SkeletalMeshActor, position, yaw=yaw)
    component = actor.get_component_by_class(ue.SkeletalMeshComponent)
    component.set_skeletal_mesh_asset(ue.load_asset(info["mesh"]))
    component.override_animation_data(ue.load_asset(info["clips"][action]), True, True, 0, 1)
    ue.log(f"TW_ANIMATION id={name} action={action} mesh={info['mesh']}")


def generate():
    world = maps.new_blank_map(False)
    for name, (mesh, position, scale, color) in SHAPES.items():
        actor = spawn(name, ue.StaticMeshActor, position)
        actor.static_mesh_component.set_static_mesh(ue.load_asset(f"/Engine/BasicShapes/{mesh}"))
        actor.set_actor_scale3d(ue.Vector(*scale))
        actor.static_mesh_component.set_material(0, material(name, color))
    for name, spec in PLACEMENTS.items():
        place(name, *spec)
    for name, spec in RESIDENTS.items():
        resident(name, *spec)
    sun = spawn("sun", ue.DirectionalLight, (0, 0, 1200), -55, 25)
    light = sun.get_component_by_class(ue.DirectionalLightComponent)
    light.set_mobility(ue.ComponentMobility.MOVABLE)
    light.set_intensity(4.0)
    spawn("sandbox_camera", ue.CameraActor, (-1860, 0, 1450), -32)
    if not maps.save_map(world, MAP):
        raise RuntimeError(MAP)


def inspect():
    if not maps.load_map(MAP):
        raise RuntimeError(MAP)
    rows = []
    for actor in actors.get_all_level_actors():
        tags = actor.get_editor_property("tags")
        if not tags:
            continue
        name = str(tags[0])
        pos = actor.get_actor_location()
        row = {
            "id": name,
            "class": actor.get_class().get_name(),
            "position_cm": [pos.x, pos.y, pos.z],
        }
        if name in RESIDENTS:
            component = actor.get_component_by_class(ue.SkeletalMeshComponent)
            mesh = component.get_skeletal_mesh_asset()
            clip = component.get_editor_property("animation_data").get_editor_property(
                "anim_to_play"
            )
            row.update(mesh=mesh.get_path_name(), animation=clip.get_path_name())
            position, action, _ = RESIDENTS[name]
            if (
                row["mesh"] != CHARACTERS[name]["mesh"]
                or row["animation"] != CHARACTERS[name]["clips"][action]
                or tuple(row["position_cm"]) != position
            ):
                raise RuntimeError(str(row))
        if name in SHAPES:
            component = actor.static_mesh_component
            row["mesh"] = component.get_editor_property("static_mesh").get_name()
            row["material"] = component.get_material(0).get_name()
            if (
                row["mesh"] != SHAPES[name][0]
                or row["material"] != f"MI_{name}"
                or tuple(row["position_cm"]) != SHAPES[name][1]
            ):
                raise RuntimeError(str(row))
        if name in PLACEMENTS:
            asset_id, x, y, height = PLACEMENTS[name]
            component = actor.static_mesh_component
            mesh = component.get_editor_property("static_mesh")
            center, extent = actor.get_actor_bounds(False)
            row.update(
                asset_id=asset_id, mesh=mesh.get_path_name(), height_cm=round(2 * extent.z, 2)
            )
            if (
                row["mesh"] != MODELS[asset_id]
                or abs(center.z - extent.z) > 0.1
                or abs(center.x - x) > 0.1
                or abs(center.y - y) > 0.1
                or abs(row["height_cm"] - height) > 0.1
                or component.get_material(0) != mesh.get_material(0)
                or not (
                    mesh.get_num_lods() == 3
                    and component.get_material(0).get_path_name().startswith(ROOT + "/LOD/Original/")
                    if "/LOD/Classic_" in MODELS[asset_id]
                    else component.get_material(0).get_name() == "M_VertexColor"
                )
            ):
                raise RuntimeError(str(row))
        ue.log("TW_INSPECT " + json.dumps(row))
        rows.append(row)
    rows.sort(key=lambda row: row["id"])
    if [r["id"] for r in rows] != sorted(
        [*SHAPES, *PLACEMENTS, *RESIDENTS, "sun", "sandbox_camera"]
    ):
        raise RuntimeError(str(rows))
    path = Path(ue.Paths.project_saved_dir()) / "Automation" / "world.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"map": MAP, "actors": rows}, indent=2), encoding="utf-8")
    ue.log("TW_SANDBOX_VERIFIED")


if ue.SystemLibrary.parse_param(ue.SystemLibrary.get_command_line(), "TWGenerate"):
    generate()
inspect()
