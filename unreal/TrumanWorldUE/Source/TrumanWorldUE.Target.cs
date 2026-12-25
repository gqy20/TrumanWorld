using UnrealBuildTool;

public class TrumanWorldUETarget : TargetRules
{
    public TrumanWorldUETarget(TargetInfo target) : base(target)
    {
        Type = TargetType.Game;
        DefaultBuildSettings = BuildSettingsVersion.V8;
        IncludeOrderVersion = EngineIncludeOrderVersion.Unreal5_9;
        ExtraModuleNames.Add("TrumanWorldUE");
    }
}
