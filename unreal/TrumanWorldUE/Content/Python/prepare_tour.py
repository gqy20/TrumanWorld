"""Compile ISM permutations for the generated preview before starting -game."""
import unreal as ue

world = ue.EditorLoadingAndSavingUtils.load_map("/Game/Generated/Automation/Previews/CafeLOD")
if not world:
    raise RuntimeError("Run lod before tour")
for actor in ue.GameplayStatics.get_all_actors_of_class(world, ue.StaticMeshActor):
    material = actor.static_mesh_component.get_material(0).get_base_material()
    if material.get_editor_property("used_with_instanced_static_meshes"):
        continue
    if not material.get_path_name().startswith("/Game/Generated/Automation/"):
        raise RuntimeError(material.get_path_name())
    material.set_editor_property("used_with_instanced_static_meshes", True)
    if not ue.EditorAssetLibrary.save_loaded_asset(material, False):
        raise RuntimeError(material.get_path_name())
ue.log("TW_MATERIALS_READY")
