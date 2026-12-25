using UnrealBuildTool;

public class TrumanWorldUEEditorTarget : TargetRules
{
    public TrumanWorldUEEditorTarget(TargetInfo target) : base(target)
    {
        Type = TargetType.Editor;
        DefaultBuildSettings = BuildSettingsVersion.V8;
        IncludeOrderVersion = EngineIncludeOrderVersion.Unreal5_9;
        ExtraModuleNames.Add("TrumanWorldUE");
    }
}
