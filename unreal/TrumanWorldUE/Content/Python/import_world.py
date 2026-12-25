"""将本仓库的顶点色 GLB 通过 Interchange 导入专用生成目录。"""

import json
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
    node = edit.create_material_expression(mat, ue.MaterialExpressionVertexColor, -350, 0)
    if not edit.connect_material_property(node, "", ue.MaterialProperty.MP_BASE_COLOR):
        raise RuntimeError("无法连接顶点色")
    if not LIB.save_loaded_asset(mat):
        raise RuntimeError(path)
    return mat


def import_model(row, mat):
    folder = ROOT + "/" + Path(row["path"]).stem.replace("-", "_")
    source = str(Path(ue.Paths.project_dir()).resolve().parents[1] / row["path"])
    ue.log(f"TW_IMPORT_BEGIN id={row['id']} triangles={row['triangles']} folder={folder}")
    manager = ue.InterchangeManager.get_interchange_manager_scripted()
    pipeline = ue.InterchangeGenericAssetsPipeline()
    pipeline.mesh_pipeline.combine_static_meshes_behavior = (
        ue.InterchangeCombineStaticMeshesBehavior.ALL
    )
    pipeline.mesh_pipeline.fallback_collision_type = ue.InterchangeMeshCollision.BOX
    pipeline.mesh_pipeline.force_collision_primitive_generation = True
    pipeline.material_pipeline.import_materials = False
    params = ue.ImportAssetParameters()
    params.is_automated = True
    params.replace_existing = True
    params.override_pipelines = [ue.SoftObjectPath(pipeline.get_path_name())]
    if not manager.import_asset(folder, manager.create_source_data(source), params):
        raise RuntimeError(source)
    meshes = [
        obj for p in LIB.list_assets(folder) if isinstance(obj := ue.load_asset(p), ue.StaticMesh)
    ]
    if len(meshes) != 1:
        raise RuntimeError(f"{folder}: {meshes}")
    mesh = meshes[0]
    for index in range(mesh.get_num_sections(0)):
        mesh.set_material(index, mat)
    if not LIB.save_loaded_asset(mesh, only_if_is_dirty=False):
        raise RuntimeError(folder)
    ue.log(f"TW_IMPORT_OK id={row['id']} mesh={mesh.get_path_name()}")
    return mesh.get_path_name()


material = palette()
rows = json.loads((OUT / "assets.json").read_text(encoding="utf-8"))
models = {row["id"]: import_model(row, material) for row in rows if row["source"] == "web"}
(OUT / "models.json").write_text(json.dumps(models, indent=2), encoding="utf-8")
ue.log("TW_MODELS_IMPORTED")
