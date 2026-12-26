import unreal

if not unreal.ResidentTreeSchema.build_resident_tree():
    raise RuntimeError("Resident StateTree compilation failed")
unreal.log("TW_RESIDENT_TREE_READY")
