"""Isolated scale and silhouette checks for the narrative town and its residents."""

import json
import re
from pathlib import Path

import unreal as ue
from studio_preview import BASE, box, prop, spawn

folder = Path(ue.Paths.project_saved_dir()).resolve() / "Automation"
models = json.loads((folder / "models.json").read_text())
cast = json.loads((folder / "characters.json").read_text())
studio = "-TWStudioCast" in ue.SystemLibrary.get_command_line().split()
if studio:
    cast = json.loads((folder / "StudioCast/imported.json").read_text())
elif "-TWAliceSample" in ue.SystemLibrary.get_command_line().split():
    cast["alice"] = json.loads((folder / "Alice-C/optimized/imported.json").read_text())

maps = ue.EditorLoadingAndSavingUtils
views = (
    ("StudioResidents", "StudioPortraitA", "StudioPortraitB", "StudioStreet", "HarborStreet")
    if studio
    else ("HarborStreet", "Residents")
)
sample = re.search(r"-TWCafeSample=([0-9TZ-]+)\b", ue.SystemLibrary.get_command_line())
if sample:
    if not studio:
        raise ValueError("Cafe comparison requires -TWStudioCast")
    imported = json.loads((folder / "runs" / sample[1] / "imported.json").read_text())
    if not imported["mesh"].startswith("/Game/Generated/Automation/PBR/P_"):
        raise ValueError("Expected an imported PBR mesh")
    models["cafe.corner"] = imported["mesh"]
    views = ("StudioCafe",)
for view in views:
    world = maps.new_blank_map(False)
    box(0, 0, -6, 3000, 3200, 12, "Sand")
    box(550, 0, 500, 12, 3200, 1200, "Sky")
    if view in ("StudioStreet", "StudioCafe"):
        box(-313, 0, 1, 180, 3200, 2, "Asphalt")
        for y in range(-1400, 1401, 100):
            box(-313, y, 2, 5, 48, 1, "Brass")
        for y in range(-1000, 1001, 80):
            box(-149, y, 3, 148, 79, 6, "Paper")
        for y, key in [(-455, "home.row"), (0, "cafe.corner"), (524, "mall.harbor")]:
            yaw = 180 if sample and key == "cafe.corner" else 90
            prop(ue.load_asset(models[key]), 175, y, 0, 320, yaw)
        for y in (-221, 222):
            prop(ue.load_asset(models["garden.lantern"]), -95, y, 6, 186, 90)
            prop(ue.load_asset(models["park.old-oak"]), 240, y, 0, 366, 60)
        for name, y, yaw, action in [("alice", -66, 47, "talk"), ("truman", 67, 135, "idle")]:
            actor = spawn(ue.SkeletalMeshActor, -159, y, 6, yaw)
            component = actor.get_component_by_class(ue.SkeletalMeshComponent)
            component.set_skeletal_mesh_asset(ue.load_asset(cast[name]["mesh"]))
            clip = ue.load_asset(cast[name]["clips"][action])
            component.override_animation_data(clip, True, True, clip.get_play_length() * 0.55, 0)
        cam = spawn(ue.CameraActor, -954, -182, 345, 11, -13)
        fov = 54
    elif view != "HarborStreet":
        box(195, 0, 330, 14, 2400, 680, "Pine")
        names = ("bob", "neighbor", "alice", "friend", "spouse", "truman")
        close = view.startswith("StudioPortrait")
        if close:
            names = names[:3] if view.endswith("A") else names[3:]
        for i, name in enumerate(names):
            y = (i - (len(names) - 1) / 2) * (106 if studio else 137)
            size = 96 if studio else 125
            box(0, y, 3, size, size, 6, "Paper", True)
            actor = spawn(ue.SkeletalMeshActor, 0, y, 6, 90 + ((i - 1) * 11 if close else 0))
            component = actor.get_component_by_class(ue.SkeletalMeshComponent)
            component.set_skeletal_mesh_asset(ue.load_asset(cast[name]["mesh"]))
            action = ("talk", "phone", "drink")[i] if close else "idle"
            clip = ue.load_asset(cast[name]["clips"][action])
            if not clip:
                raise RuntimeError((name, action))
            component.override_animation_data(
                clip, True, True, clip.get_play_length() * 0.55 if close else 0, 0 if close else 1
            )
        cam = spawn(ue.CameraActor, -1100, 0, 168, 0, -3)
        fov = 16 if close else 33 if studio else 43
        if close:
            cam.set_actor_location_and_rotation(
                ue.Vector(-1100, 0, 138), ue.Rotator(pitch=0), False, False
            )
    else:
        box(-192, 0, 1, 156, 3200, 2, "Slate")
        for y in range(-1400, 1401, 100):
            box(-192, y, 2, 3, 48, 1, "Paper")
        for i, (key, height) in enumerate(
            (
                ("home.row", 178),
                ("home.central", 266),
                ("cafe.corner", 155),
                ("civic.clock", 241),
                ("mall.harbor", 175),
                ("clinic.corner", 206),
                ("office.midrise", 279),
            )
        ):
            y = (i - 3) * 303
            box(60, y, 4, 342, 296, 8, "Paper")
            prop(ue.load_asset(models[key]), 60, y, 8, height, 90)
        cam = spawn(ue.CameraActor, -2310, 0, 814, 0, -16)
        fov = 49
    for yaw, pitch, power in ((32, -46, 4.0), (-55, -15, 1.5), (170, -35, 1.4), (0, 35, 0.8)):
        light = spawn(ue.DirectionalLight, 0, 0, 500, yaw, pitch).get_component_by_class(
            ue.DirectionalLightComponent
        )
        light.set_mobility(ue.ComponentMobility.MOVABLE)
        light.set_intensity(power)
        light.set_cast_shadows(yaw == 32)
    cam.get_component_by_class(ue.CameraComponent).set_field_of_view(fov)
    cam.set_editor_property("tags", [ue.Name("sandbox_camera")])
    if not maps.save_map(world, BASE + view):
        raise RuntimeError(view)
ue.log("TW_TOWN_REVIEW_READY")
