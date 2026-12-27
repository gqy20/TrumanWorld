using UnrealBuildTool;

public class TrumanWorldUE : ModuleRules
{
    public TrumanWorldUE(ReadOnlyTargetRules target) : base(target)
    {
        PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
        PublicDependencyModuleNames.AddRange(new[] { "Core", "CoreUObject", "Engine", "Json", "SmartObjectsModule" });
        PrivateDependencyModuleNames.AddRange(new[] { "MovieSceneCapture", "RHI", "RenderCore", "GameplayTags", "WorldConditions", "InputCore", "UMG", "Slate", "SlateCore" });
        PublicDependencyModuleNames.Add("StateTreeModule");
        if (Target.bBuildEditor)
            PrivateDependencyModuleNames.AddRange(new[] { "StateTreeEditorModule", "PropertyBindingUtils" });
    }
}
