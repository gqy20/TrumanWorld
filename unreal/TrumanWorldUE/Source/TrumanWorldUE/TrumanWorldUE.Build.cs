using UnrealBuildTool;

public class TrumanWorldUE : ModuleRules
{
    public TrumanWorldUE(ReadOnlyTargetRules target) : base(target)
    {
        PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
        PublicDependencyModuleNames.AddRange(new[] { "Core", "CoreUObject", "Engine", "Json", "SmartObjectsModule" });
        PrivateDependencyModuleNames.AddRange(new[] { "RHI", "GameplayTags", "WorldConditions", "InputCore" });
        PublicDependencyModuleNames.Add("StateTreeModule");
        if (Target.bBuildEditor)
            PrivateDependencyModuleNames.AddRange(new[] { "StateTreeEditorModule", "PropertyBindingUtils" });
    }
}
