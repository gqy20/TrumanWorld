#include "ResidentTree.h"
#include "ResidentMotion.h"
#include "StateTree.h"
#include "StateTreeExecutionContext.h"
#if WITH_EDITOR
#include "StateTreeCompiler.h"
#include "StateTreeCompilerLog.h"
#include "StateTreeEditorData.h"
#include "StateTreeState.h"
#include "UObject/SavePackage.h"
#endif

namespace
{
constexpr auto TreePackage = TEXT("/Game/Generated/Automation/ST_Resident");
}

bool UResidentTreeSchema::IsStructAllowed(const UScriptStruct *Type) const
{
    return Type == FResidentPhaseCondition::StaticStruct() || Type == FResidentPhaseTask::StaticStruct();
}

#if WITH_EDITOR
bool UResidentTreeSchema::BuildResidentTree()
{
    UPackage *Package = CreatePackage(TreePackage);
    Package->FullyLoad();
    UStateTree *Tree = NewObject<UStateTree>(Package, TEXT("ST_Resident"), RF_Public | RF_Standalone);
    auto *Data = NewObject<UStateTreeEditorData>(Tree);
    Tree->EditorData = Data;
    Data->Schema = NewObject<UResidentTreeSchema>(Data);
    auto &Root = Data->AddSubTree(TEXT("Resident"));
    for (auto Phase : {EResidentPhase::Wait, EResidentPhase::Rise, EResidentPhase::Approach,
                       EResidentPhase::Sit, EResidentPhase::Perform, EResidentPhase::Idle})
    {
        auto &Child = Root.AddChildState(FName(*StaticEnum<EResidentPhase>()->GetNameStringByValue(int64(Phase))));
        Child.AddEnterCondition<FResidentPhaseCondition>().GetInstanceData().Phase = Phase;
        Child.AddTask<FResidentPhaseTask>().GetInstanceData().Phase = Phase;
        Child.AddTransition(EStateTreeTransitionTrigger::OnStateCompleted, EStateTreeTransitionType::GotoState, &Root);
    }
    FStateTreeCompilerLog Log;
    FStateTreeCompiler Compiler(Log);
    const bool Compiled = Compiler.Compile(Tree);
    Log.DumpToLog(Tree, LogTemp);
    if (!Compiled || !Tree->IsReadyToRun())
    {
        UE_LOG(LogTemp, Error, TEXT("TW_TREE compilation=%d ready=%d"), Compiled, Tree->IsReadyToRun());
        return false;
    }
    const FString File = FPackageName::LongPackageNameToFilename(TreePackage, FPackageName::GetAssetPackageExtension());
    FSavePackageArgs Args;
    Args.TopLevelFlags = RF_Public | RF_Standalone;
    return UPackage::SavePackage(Package, Tree, *File, Args);
}
#endif

EResidentPhase UResidentExecution::DesiredPhase() const
{
    const auto &M = *Motion.Get();
    if (Blocked || (M.Paused && !M.Talking && M.FacePeer.IsEmpty()))
        return EResidentPhase::Wait;
    if (M.Seat > 0 && (!M.Seated || !M.Route.IsEmpty()))
        return EResidentPhase::Rise;
    if (!M.Paused && !M.Route.IsEmpty())
        return EResidentPhase::Approach;
    if (M.Seated && M.Seat < 1)
        return EResidentPhase::Sit;
    if (M.Action == TEXT("queue"))
        return EResidentPhase::Wait;
    return M.Action == TEXT("idle") && Interaction.IsEmpty() ? EResidentPhase::Idle : EResidentPhase::Perform;
}

bool FResidentPhaseCondition::TestCondition(FStateTreeExecutionContext &Context) const
{
    return CastChecked<UResidentExecution>(Context.GetOwner())->DesiredPhase() == Context.GetInstanceData(*this).Phase;
}

EStateTreeRunStatus FResidentPhaseTask::EnterState(FStateTreeExecutionContext &Context,
    const FStateTreeTransitionResult &) const
{
    auto *Run = CastChecked<UResidentExecution>(Context.GetOwner());
    auto &Data = Context.GetInstanceData(*this);
    Data.EventId = Run->InteractionId;
    UE_LOG(LogTemp, Display, TEXT("TW_STATE_TREE id=%s phase=%s intent=%s interaction=%s event=%s location_id=%s resource_id=%s"),
           *Run->Id, *StaticEnum<EResidentPhase>()->GetNameStringByValue(int64(Data.Phase)),
           *Run->Intent, *Run->Interaction, *Run->InteractionId, *Run->LocationId, *Run->ResourceId);
    return EStateTreeRunStatus::Running;
}

EStateTreeRunStatus FResidentPhaseTask::Tick(FStateTreeExecutionContext &Context, float Delta) const
{
    auto *Run = CastChecked<UResidentExecution>(Context.GetOwner());
    const auto &Data = Context.GetInstanceData(*this);
    if (Run->DesiredPhase() != Data.Phase || Run->InteractionId != Data.EventId)
        return EStateTreeRunStatus::Succeeded;
    auto *Anim = Run->Motion.Get();
    if (Data.Phase == EResidentPhase::Wait && Run->Blocked)
    {
        if (Anim->Wait)
            Anim->Pose(Anim->Wait, FMath::Fmod(Anim->Time + Delta, Anim->Wait->GetPlayLength()), Delta);
    }
    else
        Anim->Advance(*Anim->GetOwningActor(), Delta, Run->Peers);
    return EStateTreeRunStatus::Running;
}

bool UResidentExecution::Step(float Delta, TConstArrayView<FResidentPeer> Neighbors)
{
    if (!Tree)
        Tree = LoadObject<UStateTree>(nullptr, TEXT("/Game/Generated/Automation/ST_Resident.ST_Resident"));
    if (!Tree || !Tree->IsReadyToRun() || !Motion.IsValid() || !Motion->GetOwningActor())
        return false;
    FStateTreeExecutionContext Context(*this, *Tree, Instance);
    if (!Started)
        Started = Context.Start() == EStateTreeRunStatus::Running;
    Peers = Neighbors;
    const bool Ok = Started && (Delta <= 0 || Context.Tick(Delta) == EStateTreeRunStatus::Running);
    Peers = {};
    return Ok;
}

void UResidentExecution::Stop()
{
    if (Started)
    {
        FStateTreeExecutionContext Context(*this, *Tree, Instance);
        Context.Stop();
        Started = false;
    }
}
