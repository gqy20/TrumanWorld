"""Create isolated review maps. Dimensions in cm, Z up."""

from pathlib import Path

import unreal as ue

V = ue.Vector
R = ue.Rotator
BASE = "/Game/Generated/Automation/Previews/"
COLORS = {
    "DeepBlue": (0.012, 0.145, 0.27),
    "FoamBlue": (0.20, 0.64, 0.58),
    "Dune": (0.80, 0.52, 0.23),
    "Petal": (0.88, 0.10, 0.105),
    "Marigold": (0.96, 0.52, 0.045),
    "Paver": (0.53, 0.365, 0.238),
    "Mortar": (0.285, 0.222, 0.174),
    "Tar": (0.065, 0.095, 0.117),
    "Lawn": (0.175, 0.355, 0.068),
    "Clover": (0.26, 0.45, 0.057),
    "Lagoon": (0.045, 0.36, 0.42),
    "TidePool": (0.045, 0.36, 0.42),
    "Meadow": (0.29, 0.52, 0.16),
    "Asphalt": (0.12, 0.17, 0.205),
    "Sand": (0.72, 0.59, 0.43),
    "Paper": (0.87, 0.83, 0.73),
    "Slate": (0.12, 0.18, 0.20),
    "Oak": (0.39, 0.16, 0.065),
    "Pine": (0.025, 0.18, 0.14),
    "Brass": (0.72, 0.41, 0.13),
    "Sky": (0.31, 0.65, 0.85),
    "Clay": (0.62, 0.21, 0.095),
    "Bean": (0.08, 0.04, 0.025),
}


def paint(name):
    path = BASE + "M_" + name
    if ue.EditorAssetLibrary.does_asset_exist(path):
        return ue.load_asset(path)
    mat = ue.AssetToolsHelpers.get_asset_tools().create_asset(
        "M_" + name, BASE.rstrip("/"), ue.Material, ue.MaterialFactoryNew()
    )
    edit = ue.MaterialEditingLibrary
    color = edit.create_material_expression(
        mat, ue.MaterialExpressionConstant3Vector, -250, 0
    )
    color.set_editor_property("constant", ue.LinearColor(*COLORS[name], 1))
    if not edit.connect_material_property(color, "", ue.MaterialProperty.MP_BASE_COLOR):
        raise RuntimeError(name)
    if not ue.EditorAssetLibrary.save_loaded_asset(mat):
        raise RuntimeError(path)
    return mat


def ground_material(name, span_cm):
    source = Path(ue.Paths.project_dir()).resolve().parents[1] / "art" / "ground" / f"{name}.png"
    folder = BASE + "Ground"
    manager = ue.InterchangeManager.get_interchange_manager_scripted()
    params = ue.ImportAssetParameters()
    params.is_automated = True
    params.replace_existing = True
    if not source.is_file() or not manager.import_asset(
        folder, manager.create_source_data(str(source)), params
    ):
        raise RuntimeError(str(source))
    lib = ue.EditorAssetLibrary
    texture = ue.load_asset(f"{folder}/{name}")
    if not isinstance(texture, ue.Texture2D) or not lib.save_loaded_asset(texture):
        raise RuntimeError(name)
    path = BASE + "M_Ground" + name
    edit = ue.MaterialEditingLibrary
    if lib.does_asset_exist(path):
        mat = ue.load_asset(path)
        edit.delete_all_material_expressions(mat)
    else:
        mat = ue.AssetToolsHelpers.get_asset_tools().create_asset(
            "M_Ground" + name, BASE.rstrip("/"), ue.Material, ue.MaterialFactoryNew()
        )
    mat.set_editor_property("used_with_instanced_static_meshes", True)
    # World XY keeps grain continuous across rotated pavers and differently scaled road segments.
    world = edit.create_material_expression(mat, ue.MaterialExpressionWorldPosition, -980, 0)
    xy = edit.create_material_expression(mat, ue.MaterialExpressionComponentMask, -750, 0)
    xy.set_editor_property("r", True)
    xy.set_editor_property("g", True)
    scale = edit.create_material_expression(mat, ue.MaterialExpressionMultiply, -540, 0)
    scale.set_editor_property("const_b", 1.0 / span_cm)
    sample = edit.create_material_expression(mat, ue.MaterialExpressionTextureSample, -310, 0)
    sample.set_editor_property("texture", texture)
    rough = edit.create_material_expression(mat, ue.MaterialExpressionConstant, -310, 310)
    rough.set_editor_property("r", 0.86)
    if not (
        edit.connect_material_expressions(world, "", xy, "")
        and edit.connect_material_expressions(xy, "", scale, "A")
        and edit.connect_material_expressions(scale, "", sample, "UVs")
        and edit.connect_material_property(sample, "RGB", ue.MaterialProperty.MP_BASE_COLOR)
        and edit.connect_material_property(rough, "", ue.MaterialProperty.MP_ROUGHNESS)
    ):
        raise RuntimeError(path)
    if not lib.save_loaded_asset(mat, only_if_is_dirty=False):
        raise RuntimeError(path)
    ue.log(f"TW_GROUND_READY name={name} span_cm={span_cm}")


def sea_material():
    mat = paint("DeepBlue")
    edit = ue.MaterialEditingLibrary
    edit.delete_all_material_expressions(mat)
    mat.set_editor_property("tangent_space_normal", False)
    mat.set_editor_property("used_with_instanced_static_meshes", True)
    world = edit.create_material_expression(mat, ue.MaterialExpressionWorldPosition, -840, 0)
    time = edit.create_material_expression(mat, ue.MaterialExpressionTime, -840, 220)

    def wave(prop, y, code):
        node = edit.create_material_expression(mat, ue.MaterialExpressionCustom, -480, y)
        node.set_editor_property("code", code)
        node.set_editor_property("output_type", ue.CustomMaterialOutputType.CMOT_FLOAT3)
        inputs = [ue.CustomInput(), ue.CustomInput()]
        for pin, name in zip(inputs, ("PosCm", "Seconds")):
            pin.set_editor_property("input_name", name)
        node.set_editor_property("inputs", inputs)
        if not (
            edit.connect_material_expressions(world, "", node, "PosCm")
            and edit.connect_material_expressions(time, "", node, "Seconds")
            and edit.connect_material_property(node, "", prop)
        ):
            raise RuntimeError(str(prop))

    # Match the four sand shelves in BuildWorld. A travelling crest breaks up near shore.
    wave(ue.MaterialProperty.MP_BASE_COLOR, 0, """
float2 p = PosCm.xy * 0.01 - float2(3, 0);
float2 edge = abs(p) - float2(16.5, 23);
float d = length(max(edge, 0));
float bend = sin(dot(p, float2(.42, .67)) - Seconds * .42) + sin(p.y * .82 + Seconds * .31);
float a = sin(dot(p, float2(1.2, 0.6)) + bend - Seconds * 1.6);
float b = sin(dot(p, float2(-0.8, 2.1)) + 1.7*sin(p.x*.68) + Seconds * 1.1);
float ripple = sin(dot(p, float2(5.8, 2.8)) + a + Seconds * 2.5);
float w = d + 0.20 * a + 0.12 * b + 0.04 * ripple + .24 * bend;
float crest = sin(w * 3.3 + Seconds * 2.2);
float foam = smoothstep(0.90, 1.0, crest) * smoothstep(-0.55, 0.65, a + b + .28 * bend);
float3 water = lerp(float3(0.025,0.34,0.35), float3(0.009,0.12,0.23), smoothstep(2,11,w));
water *= 1.0 + lerp(.075,.025,smoothstep(4,13,d)) * (a + b) + .025 * ripple;
return lerp(water, float3(0.74,0.91,0.90), foam * (1 - smoothstep(3,8,d)));
""")
    wave(ue.MaterialProperty.MP_NORMAL, 230, """
float2 p = PosCm.xy * 0.01 - float2(3, 0);
float d = length(max(abs(p) - float2(16.5,23), 0.));
float swell = sin(dot(p,float2(.28,-.19)) + Seconds*.23);
float offshore = smoothstep(3.,14., d);
// Break up parallel highlights without adding fine detail at the horizon.
p += offshore * float2(swell, sin(p.x*.34 + swell - Seconds*.28)) * 1.8;
float bend = sin(dot(p, float2(.42, .67)) - Seconds * .42) + sin(p.y * .82 + Seconds * .31);
float a = cos(dot(p, float2(1.2, 0.6)) + bend - Seconds * 1.6);
float b = cos(dot(p, float2(-0.8, 2.1)) + 1.7*sin(p.x*.68) + Seconds * 1.1);
float c = cos(dot(p, float2(5.8, 2.8)) + b + Seconds * 2.5);
float e = cos(dot(p, float2(-3.6, 9.7)) + a - Seconds * 3.1);
float2 slope = float2(.052*a - .028*b, .026*a + .066*b);
slope *= lerp(1., .27 + .12*swell, offshore);
slope += (1. - offshore) * float2(.031*c - .009*e, .015*c + .024*e);
return normalize(float3(slope, 1.0));
""")
    wave(ue.MaterialProperty.MP_WORLD_POSITION_OFFSET, 460, """
return float3(0, 0, 2.4 * sin(Seconds * 1.15));
""")
    rough = edit.create_material_expression(mat, ue.MaterialExpressionConstant, -480, 700)
    rough.set_editor_property("r", 0.235)
    if not edit.connect_material_property(rough, "", ue.MaterialProperty.MP_ROUGHNESS):
        raise RuntimeError("Sea roughness")
    specular = edit.create_material_expression(mat, ue.MaterialExpressionConstant, -480, 820)
    specular.set_editor_property("r", 0.30)
    if not edit.connect_material_property(specular, "", ue.MaterialProperty.MP_SPECULAR):
        raise RuntimeError("Sea specular")
    edit.recompile_material(mat)
    if not ue.EditorAssetLibrary.save_loaded_asset(mat, only_if_is_dirty=False):
        raise RuntimeError(mat.get_path_name())
    ue.log("TW_SEA_READY")


def town_palette():
    sea_material()
    for name in ("Lawn", "Clover", "Asphalt", "Sand", "Paver"):
        ground_material(name, 500 if name in ("Lawn", "Clover") else 400)
    for name in COLORS:
        mat = paint(name)
        mat.set_editor_property("used_with_instanced_static_meshes", True)
        if not ue.EditorAssetLibrary.save_loaded_asset(mat, only_if_is_dirty=False):
            raise RuntimeError(mat.get_path_name())


if "-TWTownPalette" in ue.SystemLibrary.get_command_line().split():
    town_palette()
    ue.log("TW_PALETTE_READY")


def spawn(cls, x, y, z, yaw=0, pitch=0):
    return ue.get_editor_subsystem(ue.EditorActorSubsystem).spawn_actor_from_class(
        cls, V(x, y, z), R(yaw=yaw, pitch=pitch)
    )


def box(x, y, z, dx, dy, dz, color, round_top=False):
    obj = spawn(ue.StaticMeshActor, x, y, z)
    obj.static_mesh_component.set_static_mesh(
        ue.load_asset("/Engine/BasicShapes/" + ("Cylinder" if round_top else "Cube"))
    )
    obj.static_mesh_component.set_material(0, paint(color))
    obj.set_actor_scale3d(V(dx / 100, dy / 100, dz / 100))


def prop(mesh, x, y, z, height, yaw=0):
    obj = spawn(ue.StaticMeshActor, 0, 0, 0, yaw)
    obj.static_mesh_component.set_static_mesh(mesh)
    center, extent = obj.get_actor_bounds(False)
    if not 0.1 <= extent.z <= 5000:
        raise ValueError(str(extent))
    scale = height / (2 * extent.z)
    obj.set_actor_scale3d(V(scale, scale, scale))
    obj.set_actor_location(V(x, y, z + height / 2) - center * scale, False, False)
    return obj.static_mesh_component


def gallery(models, reverse):
    box(0, 0, -5, 2000, 2200, 10, "Sand")
    box(210, 0, 300, 10, 2200, 650, "Slate")
    for i, name in enumerate("ABCD"):
        y = (i - 1.5) * 142
        box(0, y, 6, 128, 128, 12, "Paper", True)
        box(0, y, 3, 130, 130, 2, "Brass", True)
        prop(models[name], 0, y, 12, 128, (150 if reverse else -25))
    return (-1000, 0, 320, 0, -14, 34)


def lod_grid(models, originals):
    box(180, 0, 0, 10, 1700, 1100, "Slate")
    for row, label in enumerate(("Original", "LOD 0", "LOD 1", "LOD 2")):
        z = (1.5 - row) * 110
        text = spawn(ue.TextRenderActor, 0, -352, z + 10, 180).get_component_by_class(
            ue.TextRenderComponent
        )
        text.set_text(label)
        text.set_world_size(21)
        text.set_horizontal_alignment(ue.HorizTextAligment.EHTA_CENTER)
        for col, (name, angle) in enumerate(
            zip(
                ("coffee_machine", "cup", "chair", "plant", "tv"),
                (-24, 35, 145, 25, 158),
            )
        ):
            mesh = (models if row else originals)[name]
            component = prop(mesh, 0, -235 + col * 141, z - 45, 90, angle)
            # UE uses zero for automatic selection, one for LOD0.
            component.set_forced_lod_model(max(1, row))
    return (-3200, 0, 0, 0, 0, 14.8)


def render_maps(models, originals=None):
    maps = ue.EditorLoadingAndSavingUtils
    views = ("Front", "Reverse") if "A" in models else ("Cafe", "Counter")
    if originals:
        views = ("LodGrid", "CafeLOD", "CounterLOD")
    for view in views:
        world = maps.new_blank_map(False)
        if view == "LodGrid":
            camera = lod_grid(models, originals)
        elif "A" in models:
            camera = gallery(models, view == "Reverse")
        else:
            camera = cafe(models, view.startswith("Counter"))
        x, y, z, yaw, pitch, fov = camera
        for angle, elevation, intensity in [
            (32, -46, 5),
            (-55, -15, 2.5),
            (170, -35, 2.0),
            (0, 35, 1.4),
        ]:
            light = spawn(
                ue.DirectionalLight, 0, 0, 500, angle, elevation
            ).get_component_by_class(ue.DirectionalLightComponent)
            light.set_mobility(ue.ComponentMobility.MOVABLE)
            light.set_intensity(intensity if "A" in models else intensity * 0.63)
            light.set_editor_property("light_source_angle", 4.0)
            light.set_cast_shadows(intensity == 5 and view != "LodGrid")
        cam = spawn(ue.CameraActor, x, y, z, yaw, pitch)
        cam.get_component_by_class(ue.CameraComponent).set_field_of_view(fov)
        cam.set_editor_property("tags", [ue.Name("sandbox_camera")])
        if not maps.save_map(world, BASE + view):
            raise RuntimeError(view)


def cafe(models, close):
    def place(name, x, y, z, h, yaw=0):
        prop(models[name], x, y, z, h, yaw)

    # Checker tile, wainscot, a glazed bay and an espresso bar.
    box(-70, 0, -4, 820, 710, 7, "Slate")
    for i in range(-8, 6):
        for j in range(-6, 6):
            box(
                i * 48,
                j * 48 + 24,
                -1,
                47.8,
                47.8,
                2,
                "Sand" if (i + j) % 2 else "Paper",
            )
    box(258, 0, 180, 12, 660, 360, "Sand")
    for y in (-299, 299):
        box(-20, y, 180, 560, 10, 360, "Sand")
        box(-20, y * 0.976, 56, 560, 6, 112, "Pine")
        box(-20, y * 0.967, 112, 560, 9, 6, "Oak")
    box(249, 0, 58, 8, 600, 116, "Pine")
    box(248, 0, 117, 10, 600, 5, "Oak")
    for y in (-181, 181):
        box(249, y, 195, 7, 138, 145, "Paper")
        box(244, y, 195, 4, 126, 133, "Sky")
        for dy in (-31, 31):
            box(241, y + dy, 195, 3, 3, 134, "Paper")
        box(241, y, 213, 3, 126, 4, "Paper")
        box(237, y, 125, 24, 146, 5, "Oak")
        place("plant", 230, y, 128, 38)
    box(245, 0, 202, 9, 180, 96, "Oak")
    box(239, 0, 202, 5, 172, 88, "Pine")
    for i, line in enumerate(
        (
            "H A R B O R   /   C A F E",
            "Espresso     3      Latte      5",
            "Cortado      4      Mocha     6",
            "Cold brew   5      Tea        3",
        )
    ):
        text = spawn(
            ue.TextRenderActor, 235, 0, 229 - i * 18, 180
        ).get_component_by_class(ue.TextRenderComponent)
        text.set_text(line)
        text.set_world_size(12 if i == 0 else 9)
        text.set_horizontal_alignment(ue.HorizTextAligment.EHTA_CENTER)
    box(235, 0, 220, 1, 142, 1, "Brass")
    box(210, 0, 51, 65, 365, 102, "Oak")
    box(210, 0, 105, 70, 370, 6, "Paper")
    place("tv", 210, 105, 108, 51, 193)
    for i in range(7):
        box(
            206,
            -36 + i * 13,
            123,
            12,
            10,
            30 - i % 3 * 3,
            ("Clay", "Brass", "Bean")[i % 3],
            True,
        )
    box(95, 0, 49, 74, 365, 98, "Pine")
    for i in range(-22, 23):
        box(57, i * 8, 51, 3, 3, 83, "Oak")
    for z in (9, 93):
        box(54, 0, z, 4, 362, 4, "Brass")
    box(95, 0, 101, 88, 379, 6, "Oak")
    box(95, 0, 106, 90, 380, 4, "Paper")
    place("coffee_machine", 88, -34, 108, 54, -12)
    place("plant", 100, -148, 108, 48)
    for i in range(3):
        place("cup", 73, 8 + i * 15, 108, 10, 25 + i * 35)
    for y in (-125, 125):
        box(101, y, 293, 2, 2, 104, "Bean", True)
        box(101, y, 236, 39, 39, 15, "Pine", True)
        box(101, y, 228, 40, 40, 2, "Brass", True)
        box(101, y, 246, 15, 15, 9, "Brass", True)
    for x, y in [(-75, -155), (-85, 134)]:
        box(x, y, 3, 44, 44, 6, "Bean", True)
        box(x, y, 38, 10, 10, 72, "Bean", True)
        box(x, y, 74, 91, 91, 7, "Oak", True)
        for side in (-1, 1):
            place("chair", x, y + side * 68, 0, 91, -side * 90)
            place("cup", x, y + side * 28, 77.5, 10, side * 60)
        place("plant", x, y, 77.5, 24)
    return (-109, -103, 157, 23, -9, 47) if close else (-455, -52, 187, 6, -9, 72)
