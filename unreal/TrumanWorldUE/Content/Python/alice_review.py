"""Create a separate front-view comparison map from the two imported Alice samples."""

import json
from pathlib import Path

import unreal as ue

folder = Path(ue.Paths.project_saved_dir()).resolve() / "Automation/Alice-C"
original = json.loads((folder / "imported.json").read_text())
optimized = json.loads((folder / "optimized/imported.json").read_text())
maps = ue.EditorLoadingAndSavingUtils
world = maps.load_map("/Game/Generated/Automation/Previews/CafeLOD")
cam = ue.GameplayStatics.get_all_actors_of_class(world, ue.CameraActor)[0]
cam.set_actor_location_and_rotation(ue.Vector(-633, 0, 116), ue.Rotator(pitch=-3), False, False)
cam.get_component_by_class(ue.CameraComponent).set_field_of_view(55)
editor = ue.get_editor_subsystem(ue.EditorActorSubsystem)
for i, info in enumerate([original] + [optimized] * 4):
    actor = editor.spawn_actor_from_class(
        ue.SkeletalMeshActor, ue.Vector(-183, (i - 2) * 92, 0), ue.Rotator(yaw=90)
    )
    component = actor.get_component_by_class(ue.SkeletalMeshComponent)
    component.set_skeletal_mesh_asset(ue.load_asset(info["mesh"]))
    component.override_animation_data(ue.load_asset(info["clips"]["idle"]), True, True, 0, 1)
    # Forced LOD is one-based, zero restores automatic selection.
    component.set_forced_lod(max(1, i))
    if component.get_forced_lod() != max(1, i):
        raise RuntimeError(f"Unexpected forced LOD for actor {i}")
if not maps.save_map(world, "/Game/Generated/Automation/Previews/AliceLODReview"):
    raise RuntimeError("Could not save AliceLODReview")
ue.log("TW_ALICE_REVIEW_READY")
