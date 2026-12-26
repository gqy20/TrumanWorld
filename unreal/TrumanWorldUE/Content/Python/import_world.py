"""将本仓库的顶点色 GLB 通过 Interchange 导入专用生成目录。"""

import hashlib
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
    if "/Automation/LOD/" in folder:
        pipeline.mesh_pipeline.build_nanite = False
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


def import_pbr(run, batch=False, baseline=False):
    plan = json.loads((run / "pbr.json").read_text(encoding="utf-8"))
    key = plan["sha256"]
    if not re.fullmatch("[0-9a-f]{64}", key):
        raise ValueError("invalid content hash")
    group = "LOD/Original" if baseline else "PBR"
    folder = f"/Game/Generated/Automation/{group}/P_" + key[:24]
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


def attach_lods(run, originals, levels=None, *, result=None, batch=None):
    # Commandlets don't initialize the interactive mesh editor. These operations act on mesh arguments.
    subsystem = ue.get_default_object(ue.StaticMeshEditorSubsystem)
    if levels is None:
        levels = json.loads((run / "lods.json").read_text(encoding="utf-8"))
    meshes, report = {}, {}
    for name, original in originals.items():
        folder = (
            "/Game/Generated/Automation/LOD/Classic_" + levels[name][0]["sha256"][:24]
        )
        for i in range(3):
            source = run / name / f"LOD{i}" / "candidate.glb"
            part = import_mesh(str(source), folder + f"/Level{i}", False)
            part.set_material(0, original.get_material(0))
            if i == 0:
                mesh = part
            elif subsystem.set_lod_from_static_mesh(mesh, i, part, 0, True) != i:
                raise RuntimeError(f"failed to attach {name} LOD{i}")
        if mesh.get_num_lods() != 3 or not subsystem.set_lod_screen_sizes(
            mesh, [1.0, 0.22, 0.08]
        ):
            raise RuntimeError(f"invalid LOD chain: {name}")
        counts = [mesh.get_num_triangles(i) for i in range(3)]
        if counts != [level["triangles"] for level in levels[name]] or any(
            mesh.get_num_tex_coords(i) < 1 or mesh.get_num_sections(i) != 1
            for i in range(3)
        ):
            raise RuntimeError(f"invalid LOD geometry: {name} {counts}")
        if len(mesh.get_editor_property("static_materials")) != 1 or mesh.get_material(
            0
        ) != original.get_material(0):
            raise RuntimeError(f"invalid LOD material: {name}")
        if not LIB.save_loaded_asset(mesh, only_if_is_dirty=False):
            raise RuntimeError(folder)
        meshes[name] = mesh
        report[name] = dict(
            mesh=mesh.get_path_name(),
            original=original.get_num_triangles(0),
            triangles=counts,
            screen_sizes=list(subsystem.get_lod_screen_sizes(mesh)),
        )
        ue.log(f"TW_LOD_OK {name} {counts}")
    if batch:
        for name, record in report.items():
            record["hashes"] = batch[name]["hashes"]
            if batch[name].get("instanced"):
                mat = meshes[name].get_material(0)
                if not isinstance(mat, ue.Material):
                    raise RuntimeError(f"{name} requires a local base material for instancing")
                mat.set_editor_property("used_with_instanced_static_meshes", True)
                if not LIB.save_loaded_asset(mat, only_if_is_dirty=False):
                    raise RuntimeError(mat.get_path_name())
                record["instanced"] = True
                ue.log(f"TW_INSTANCED_MATERIAL id={name}")
    (result or run / "ue-lods.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return meshes


def import_group(run, keys, models):
    if all((run / name / "LOD2/pbr.json").is_file() for name in keys):
        levels = {
            name: [
                json.loads((run / name / f"LOD{i}/pbr.json").read_text())
                for i in range(3)
            ]
            for name in keys
        }
        originals = {name: import_pbr(run / name, True, True) for name in keys}
        meshes = attach_lods(run, originals, levels)
        models.update({keys[name]: mesh.get_path_name() for name, mesh in meshes.items()})
        ue.log(f"TW_{run.name.upper()}_READY")


def import_demo_batch(run, index):
    folder = OUT / "Demo"
    batch = json.loads((run / f"demo-{index}.json").read_text(encoding="utf-8"))
    if not 1 <= len(batch) <= 4 or any(not re.fullmatch(r"[A-G][0-9]{2}", name) for name in batch):
        raise ValueError("invalid Demo batch")
    levels = {}
    for name, expected in batch.items():
        plans = []
        for sub in ("", "LOD0", "LOD1", "LOD2"):
            path = folder / name / sub
            plan = json.loads((path / "pbr.json").read_text(encoding="utf-8"))
            digest = hashlib.sha256((path / "candidate.glb").read_bytes()).hexdigest()
            if plan["sha256"] != digest or expected["hashes"][len(plans)] != digest:
                raise ValueError(f"Demo input changed: {name}/{sub}")
            plans.append(plan)
        levels[name] = plans[1:]
    originals = {name: import_pbr(folder / name, True, True) for name in batch}
    attach_lods(folder, originals, levels, result=run / f"demo-{index}-result.json", batch=batch)
    ue.log(f"TW_DEMO_IMPORTED index={index} count={len(batch)}")


demo_match = re.search(r"-TWDemoBatch=([0-9TZ-]+):(\d+)\b", ue.SystemLibrary.get_command_line())
match = re.search(r"-TWPBR=([0-9TZ-]+)\b", ue.SystemLibrary.get_command_line())
batch_match = re.search(r"-TWBatch=([0-9TZ-]+)\b", ue.SystemLibrary.get_command_line())
if demo_match:
    import_demo_batch(OUT / "runs" / demo_match[1], demo_match[2])
elif "-TWDemoBatch=" in ue.SystemLibrary.get_command_line():
    raise ValueError("invalid Demo batch argument")
elif batch_match:
    from studio_preview import render_maps

    run = OUT / "runs" / batch_match[1]
    names = json.loads((run / "batch.json").read_text(encoding="utf-8"))
    lod_run = (run / "lods.json").exists()
    originals = {name: import_pbr(run / name, True, lod_run) for name in names}
    if lod_run and any(
        mesh.get_num_triangles(0) != names[name]["triangles"]
        for name, mesh in originals.items()
    ):
        raise RuntimeError("baseline triangle mismatch")
    render_maps(originals)
    if lod_run:
        render_maps(attach_lods(run, originals), originals)
    ue.log("TW_BATCH_IMPORTED")
elif match:
    import_pbr(OUT / "runs" / match[1])
else:
    from studio_preview import town_palette

    material = palette()
    town_palette()
    material.set_editor_property("used_with_instanced_static_meshes", True)
    if not LIB.save_loaded_asset(material, only_if_is_dirty=False):
        raise RuntimeError(material.get_path_name())
    rows = json.loads((OUT / "assets.json").read_text(encoding="utf-8"))
    models = {
        row["id"]: import_model(row, material) for row in rows if row["source"] == "web"
    }
    buildings = OUT / "Buildings"
    keys = {
        "cafe": "cafe.corner",
        "home": "home.row",
        "clinic": "clinic.corner",
        "office": "office.midrise",
        "apartment": "home.central",
        "mall": "mall.harbor",
        "clock": "civic.clock",
    }
    import_group(buildings, keys, models)
    props = ("oak", "shrub", "lamp", "bench", "mailbox", "bike", "car")
    nature = ("pine", "blossom", "reef", "dunegrass")
    if all((OUT / "StreetProps" / k / "LOD2/pbr.json").is_file() for k in nature):
        props += nature
    import_group(OUT / "StreetProps", {k: "street." + k for k in props}, models)
    # ue.py runs Demo batches separately so the editor releases building and street textures.
    pending = OUT / "models.tmp"
    pending.write_text(json.dumps(models, indent=2), encoding="utf-8")
    pending.replace(OUT / "models.json")
    ue.log("TW_MODELS_IMPORTED")
