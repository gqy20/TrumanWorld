"""将 Blender 人物与动作按角色隔离导入。"""

import json
from pathlib import Path
import unreal as ue

OUT = Path(ue.Paths.project_saved_dir()).resolve() / "Automation"
LIB = ue.EditorAssetLibrary
manager = ue.InterchangeManager.get_interchange_manager_scripted()


def import_one(name):
    source = OUT / "characters/narrative_world" / name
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


characters = {
    name: import_one(name) for name in ["alice", "bob", "friend", "neighbor", "spouse", "truman"]
}
(OUT / "characters.json").write_text(json.dumps(characters, indent=2))
ue.log("TW_CHARACTERS_IMPORTED")
