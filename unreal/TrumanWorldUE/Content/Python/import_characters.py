"""将 Blender 人物与动作按角色隔离导入。"""

import json
from pathlib import Path
import unreal as ue

OUT = Path(ue.Paths.project_saved_dir()).resolve() / "Automation"
LIB = ue.EditorAssetLibrary
manager = ue.InterchangeManager.get_interchange_manager_scripted()


def apply_palette(mesh, source):
    # Interchange can leave texture-free glTF base colors unconnected.
    with (source / "character.glb").open("rb") as stream:
        header = stream.read(20)
        if header[:4] != b"glTF" or header[16:] != b"JSON":
            raise ValueError(source)
        data = json.loads(stream.read(int.from_bytes(header[12:16], "little")))
    colors = {m["name"]: m["pbrMetallicRoughness"]["baseColorFactor"] for m in data["materials"]}
    edit = ue.MaterialEditingLibrary
    root = "/Game/Generated/Automation/Characters"
    tools = ue.AssetToolsHelpers.get_asset_tools()
    path = root + "/M_TownCloth"
    if LIB.does_asset_exist(path):
        parent = ue.load_asset(path)
    else:
        parent = tools.create_asset("M_TownCloth", root, ue.Material, ue.MaterialFactoryNew())
        parent.set_editor_property("used_with_skeletal_mesh", True)
        node = edit.create_material_expression(
            parent, ue.MaterialExpressionVectorParameter, -240, 0
        )
        node.set_editor_property("parameter_name", "Tint")
        if not edit.connect_material_property(node, "", ue.MaterialProperty.MP_BASE_COLOR):
            raise RuntimeError(path)
        if not LIB.save_loaded_asset(parent, False):
            raise RuntimeError(path)
    folder = mesh.get_path_name().rsplit("/", 1)[0]
    if not folder.startswith(root + "/town_"):
        raise ValueError(folder)
    slots = list(mesh.get_editor_property("materials"))
    for slot in slots:
        key = str(slot.material_slot_name)
        color = colors[key]
        name = "MI_" + key
        path = folder + "/" + name
        if LIB.does_asset_exist(path):
            mat = ue.load_asset(path)
        else:
            mat = tools.create_asset(
                name, folder, ue.MaterialInstanceConstant, ue.MaterialInstanceConstantFactoryNew()
            )
        edit.set_material_instance_parent(mat, parent)
        if not edit.set_material_instance_vector_parameter_value(
            mat, "Tint", ue.LinearColor(*color)
        ):
            raise RuntimeError(path)
        edit.update_material_instance(mat)
        if not LIB.save_loaded_asset(mat, False):
            raise RuntimeError(path)
        slot.set_editor_property("material_interface", mat)
    mesh.set_editor_property("materials", slots)
    for saved in mesh.get_editor_property("materials"):
        if not isinstance(saved.material_interface, ue.MaterialInstanceConstant):
            raise RuntimeError(str(saved.material_slot_name))
    if not LIB.save_loaded_asset(mesh, False):
        raise RuntimeError(folder)


def import_one(name, source=None):
    source = source or OUT / "characters/narrative_world" / name
    meta = json.loads((source / "manifest.json").read_text())
    folder = "/Game/Generated/Automation/Characters/" + name
    ue.log(f"TW_CHARACTER_BEGIN id={name} stats={meta['stats']}")
    params = ue.ImportAssetParameters()
    pipeline = ue.InterchangeGenericAssetsPipeline()
    pipeline.mesh_pipeline.combine_skeletal_meshes_behavior = (
        ue.InterchangeCombineSkeletalMeshesBehavior.BY_SKELETON
    )
    params.override_pipelines = [ue.SoftObjectPath(pipeline.get_path_name())]
    params.is_automated = True
    params.replace_existing = True
    if not manager.import_asset(
        folder, manager.create_source_data(str(source / "character.glb")), params
    ):
        raise RuntimeError(name)
    objects = [ue.load_asset(p) for p in LIB.list_assets(folder)]
    for obj in objects:
        if isinstance(obj, ue.Material):
            obj.set_editor_property("used_with_skeletal_mesh", True)
    meshes = [o for o in objects if isinstance(o, ue.SkeletalMesh)]
    animations = [o for o in objects if isinstance(o, ue.AnimSequence)]
    ue.log(
        f"TW_CHARACTER_ASSETS id={name} meshes={[o.get_name() for o in meshes]} animations={[o.get_name() for o in animations]}"
    )
    if len(meshes) != 1 or len(animations) != len(meta["animations"]):
        raise RuntimeError(f"{name}: expected one mesh and 18 animations")
    skeleton = meshes[0].get_editor_property("skeleton")
    if name.startswith("town_"):
        apply_palette(meshes[0], source)
    clips = {}
    for anim in animations:
        key = anim.get_name().removeprefix("character")
        length = anim.get_play_length()
        if (
            key not in meta["animations"]
            or length <= 0
            or anim.get_editor_property("skeleton") != skeleton
        ):
            raise RuntimeError(f"{name}: incompatible animation {key} length={length}")
        clips[key] = anim.get_path_name()
        ue.log(f"TW_CLIP id={name} action={key} duration={length:.3f}")
    if not LIB.save_directory(folder, only_if_is_dirty=False):
        raise RuntimeError(folder)
    return {"mesh": meshes[0].get_path_name(), "clips": clips}


def build_lods(result):
    mesh = ue.load_asset(result["mesh"])
    editor = ue.get_editor_subsystem(ue.SkeletalMeshEditorSubsystem)
    names = [str(n) for n in mesh.get_all_morph_target_names()]
    ue.log(f"TW_MORPHS {names}")
    if not {"Blink", "Smile", "Speak", "Surprise", "Frown", "Doubt"}.issubset(names):
        raise RuntimeError(f"Missing face morphs on {result['mesh']}")
    for slot in mesh.get_editor_property("materials"):
        material = slot.material_interface.get_base_material()
        material.set_editor_property("used_with_morph_targets", True)
        if not LIB.save_loaded_asset(material, False):
            raise RuntimeError(material.get_path_name())
    if not editor.regenerate_lod(mesh, 4):
        raise RuntimeError("LOD generation failed")
    for level, (ratio, screen) in enumerate(((0.45, 0.42), (0.18, 0.21), (0.10, 0.09)), 1):
        editor.set_lod_properties(
            mesh,
            level,
            {
                "BonesToPrioritize": '((BoneName="head"))',
                "WeightOfPrioritization": "1.5",
                "ScreenSize": f"(Default={screen})",
                "ReductionSettings": f"(BaseLOD=0,NumOfTrianglesPercentage={ratio},NumOfVertPercentage={ratio},bRemapMorphTargets=True)",
            },
        )
    if not editor.regenerate_lod(mesh, 4):
        raise RuntimeError("LOD rebuild failed")
    vertices = [editor.get_num_verts(mesh, i) for i in range(editor.get_lod_count(mesh))]
    ue.log(f"TW_LODS {vertices}")
    if len(vertices) != 4 or not vertices[0] > vertices[1] > vertices[2] > vertices[3] > 0:
        raise RuntimeError(vertices)
    if not LIB.save_loaded_asset(mesh, False):
        raise RuntimeError(result["mesh"])
    result.update(vertices=vertices, morphs=names)


args = ue.SystemLibrary.get_command_line().split()
if "-TWTownResidents" in args:
    root = OUT / "StudioCast"
    expected = json.loads((root / "imported.json").read_text())["alice"]["clips"]
    residents = {}
    for index in range(1, 25):
        key = f"resident-{index:02d}"
        sample = root / key / "optimized"
        manifest = sample / "manifest.json"
        if not manifest.exists():
            continue
        if json.loads(manifest.read_text())["resident"] != key:
            raise ValueError(key)
        saved = sample / "imported.json"
        result = json.loads(saved.read_text()) if saved.exists() else None
        if (not result or saved.stat().st_mtime < manifest.stat().st_mtime
            or not all(LIB.does_asset_exist(asset) for asset in [result["mesh"], *result["clips"].values()])):
            result = import_one("studio_" + key.replace("-", "_"), sample)
            build_lods(result)
            saved.write_text(json.dumps(result, indent=2))
        if result["clips"].keys() != expected.keys():
            raise ValueError(key)
        residents[key] = result
    if not residents:
        raise ValueError("No baked residents")
    (root / "ordinary.json").write_text(json.dumps(residents, indent=2))
    ue.log(f"TW_ORDINARY_IMPORTED count={len(residents)}")
elif "-TWStudioCast" in args:
    cast = {"alice": json.loads((OUT / "Alice-C/optimized/imported.json").read_text())}
    for name in ("bob", "neighbor", "friend", "spouse", "truman"):
        sample = OUT / "StudioCast" / name / "optimized"
        if json.loads((sample / "manifest.json").read_text())["resident"] != name:
            raise ValueError(name)
        result = import_one("studio_" + name, sample)
        if result["clips"].keys() != cast["alice"]["clips"].keys():
            raise ValueError(name)
        build_lods(result)
        cast[name] = result
        (sample / "imported.json").write_text(json.dumps(result, indent=2))
    (OUT / "StudioCast/imported.json").write_text(json.dumps(cast, indent=2))
elif "-TWAliceSample" in args:
    sample = OUT / "Alice-C/optimized"
    result = import_one("alice_c_v4", sample)
    build_lods(result)
    (sample / "imported.json").write_text(json.dumps(result, indent=2))
else:
    characters = {
        name: import_one("town_" + name, OUT / "characters/narrative_world" / name)
        for name in ["alice", "bob", "friend", "neighbor", "spouse", "truman"]
    }
    (OUT / "characters.json").write_text(json.dumps(characters, indent=2))
ue.log("TW_CHARACTERS_IMPORTED")
