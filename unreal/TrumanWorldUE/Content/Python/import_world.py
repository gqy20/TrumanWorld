"""将本仓库的顶点色 GLB 通过 Interchange 导入专用生成目录。"""

import json
import re
from pathlib import Path

import unreal as ue

ROOT = "/Game/Generated/Automation/Models"
LIB = ue.EditorAssetLibrary
OUT = Path(ue.Paths.project_saved_dir()).resolve() / "Automation"


def palette():
    path = ROOT + "/M_VertexColor"
    if LIB.does_asset_exist(path):
        return ue.load_asset(path)
    mat = ue.AssetToolsHelpers.get_asset_tools().create_asset(
        "M_VertexColor", ROOT, ue.Material, ue.MaterialFactoryNew()
    )
    edit = ue.MaterialEditingLibrary
    node = edit.create_material_expression(
        mat, ue.MaterialExpressionVertexColor, -350, 0
    )
    if not edit.connect_material_property(node, "", ue.MaterialProperty.MP_BASE_COLOR):
        raise RuntimeError("无法连接顶点色")
    if not LIB.save_loaded_asset(mat):
        raise RuntimeError(path)
    return mat


def import_mesh(source, folder, textured):
    manager = ue.InterchangeManager.get_interchange_manager_scripted()
    pipeline = ue.InterchangeGenericAssetsPipeline()
    pipeline.mesh_pipeline.combine_static_meshes_behavior = (
        ue.InterchangeCombineStaticMeshesBehavior.ALL
    )
    pipeline.mesh_pipeline.fallback_collision_type = ue.InterchangeMeshCollision.BOX
    pipeline.mesh_pipeline.force_collision_primitive_generation = True
    pipeline.material_pipeline.import_materials = textured
    params = ue.ImportAssetParameters()
    params.is_automated = True
    params.replace_existing = True
    params.override_pipelines = [ue.SoftObjectPath(pipeline.get_path_name())]
    if not manager.import_asset(folder, manager.create_source_data(source), params):
        raise RuntimeError(source)
    meshes = [
        obj
        for p in LIB.list_assets(folder)
        if not p.endswith("/Preview.Preview")
        and isinstance(obj := ue.load_asset(p), ue.StaticMesh)
    ]
    if len(meshes) != 1:
        raise RuntimeError(f"{folder}: {meshes}")
    return meshes[0]


def import_model(row, mat):
    folder = ROOT + "/" + Path(row["path"]).stem.replace("-", "_")
    source = str(Path(ue.Paths.project_dir()).resolve().parents[1] / row["path"])
    ue.log(
        f"TW_IMPORT_BEGIN id={row['id']} triangles={row['triangles']} folder={folder}"
    )
    mesh = import_mesh(source, folder, False)
    for index in range(mesh.get_num_sections(0)):
        mesh.set_material(index, mat)
    if not LIB.save_loaded_asset(mesh, only_if_is_dirty=False):
        raise RuntimeError(folder)
    ue.log(f"TW_IMPORT_OK id={row['id']} mesh={mesh.get_path_name()}")
    return mesh.get_path_name()


def connected_textures(mat):
    edit = ue.MaterialEditingLibrary
    properties = ue.MaterialProperty
    stack = [
        edit.get_material_property_input_node(mat, prop)
        for prop in (
            properties.MP_BASE_COLOR,
            properties.MP_ROUGHNESS,
            properties.MP_METALLIC,
            properties.MP_NORMAL,
            properties.MP_MATERIAL_ATTRIBUTES,
        )
    ]
    seen = set()
    while stack:
        node = stack.pop()
        if not node or node in seen:
            continue
        seen.add(node)
        if isinstance(node, ue.MaterialExpressionTextureBase):
            texture = node.get_editor_property("texture")
            if texture:
                yield texture
        stack.extend(edit.get_inputs_for_material_expression(mat, node))


def import_pbr(run, batch=False):
    plan = json.loads((run / "pbr.json").read_text(encoding="utf-8"))
    key = plan["sha256"]
    if not re.fullmatch("[0-9a-f]{64}", key):
        raise ValueError("invalid content hash")
    folder = "/Game/Generated/Automation/PBR/P_" + key[:24]
    mesh = import_mesh(str(run / "candidate.glb"), folder, True)
    uv = mesh.get_num_tex_coords(0)
    slots = mesh.get_num_sections(0)
    ue.log(f"TW_PBR_MESH uv={uv} sections={slots}")
    if uv < 1 or slots < 1:
        raise RuntimeError("missing UV or sections")
    textures = {}
    for i in range(len(mesh.get_editor_property("static_materials"))):
        mat = mesh.get_material(i)
        if not mat or not mat.get_path_name().startswith(folder + "/"):
            raise RuntimeError(f"missing imported material {i}")
        used = (
            [
                v.get_editor_property("parameter_value")
                for v in mat.get_editor_property("texture_parameter_values")
            ]
            if isinstance(mat, ue.MaterialInstanceConstant)
            else list(connected_textures(mat))
        )
        ue.log(f"TW_PBR_MATERIAL slot={i} material={mat} used={used}")
        local = [t for t in used if t and t.get_path_name().startswith(folder + "/")]
        if not local:
            raise RuntimeError(f"material {i} lost textures")
        for t in local:
            size = [t.blueprint_get_size_x(), t.blueprint_get_size_y()]
            if min(size) < 1 or max(size) > 2048:
                raise RuntimeError(f"invalid texture {t} {size}")
            textures[t.get_path_name()] = size
    if (
        len(textures) < plan["bound"]
        or len(mesh.get_editor_property("static_materials")) != plan["materials"]
    ):
        raise RuntimeError("material or texture count mismatch")
    if not LIB.save_directory(folder, only_if_is_dirty=False, recursive=True):
        raise RuntimeError(folder)
    if batch:
        (run / "imported.json").write_text(
            json.dumps(
                dict(
                    mesh=mesh.get_path_name(), uv=uv, sections=slots, textures=textures
                ),
                indent=2,
            ),
            encoding="utf-8",
        )
        return mesh
    maps = ue.EditorLoadingAndSavingUtils
    actors = ue.get_editor_subsystem(ue.EditorActorSubsystem)
    world = maps.new_blank_map(False)
    actor = actors.spawn_actor_from_class(ue.StaticMeshActor, ue.Vector(0, 0, 0))
    actor.static_mesh_component.set_static_mesh(mesh)
    center, extent = actor.get_actor_bounds(False)
    span = max(extent.x, extent.y, extent.z)
    if not 0.1 <= span <= 5000:
        raise RuntimeError(f"unsupported size: {extent}")
    scale = 100 / span
    actor.set_actor_scale3d(ue.Vector(scale, scale, scale))
    actor.set_actor_location(center * (-scale), False, False)
    sun = actors.spawn_actor_from_class(
        ue.DirectionalLight, ue.Vector(0, 0, 500), ue.Rotator(pitch=-48, yaw=22)
    )
    light = sun.get_component_by_class(ue.DirectionalLightComponent)
    light.set_mobility(ue.ComponentMobility.MOVABLE)
    light.set_intensity(5)
    camera = actors.spawn_actor_from_class(
        ue.CameraActor, ue.Vector(-455, -320, 265), ue.Rotator(pitch=-25, yaw=35)
    )
    camera.set_editor_property("tags", [ue.Name("sandbox_camera")])
    if not maps.save_map(world, "/Game/Generated/Automation/Previews/P_" + key[:24]):
        raise RuntimeError("preview save failed")
    report = dict(
        mesh=mesh.get_path_name(),
        uv=uv,
        sections=slots,
        textures=textures,
        extent_cm=[extent.x, extent.y, extent.z],
    )
    (run / "imported.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    ue.log(f"TW_PBR_IMPORTED id={key} textures={len(textures)}")


match = re.search(r"-TWPBR=([0-9TZ-]+)\b", ue.SystemLibrary.get_command_line())
batch_match = re.search(r"-TWBatch=([0-9TZ-]+)\b", ue.SystemLibrary.get_command_line())
if batch_match:
    from studio_preview import render_maps

    run = OUT / "runs" / batch_match[1]
    names = json.loads((run / "batch.json").read_text(encoding="utf-8"))
    render_maps({name: import_pbr(run / name, True) for name in names})
    ue.log("TW_BATCH_IMPORTED")
elif match:
    import_pbr(OUT / "runs" / match[1])
else:
    material = palette()
    rows = json.loads((OUT / "assets.json").read_text(encoding="utf-8"))
    models = {
        row["id"]: import_model(row, material) for row in rows if row["source"] == "web"
    }
    (OUT / "models.json").write_text(json.dumps(models, indent=2), encoding="utf-8")
    ue.log("TW_MODELS_IMPORTED")
