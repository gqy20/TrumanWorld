#pragma once

#include "CoreMinimal.h"
#include "StateTreeConditionBase.h"
#include "StateTreeInstanceData.h"
#include "StateTreeSchema.h"
#include "StateTreeTaskBase.h"
#include "ResidentTree.generated.h"

UENUM()
enum class EResidentPhase : uint8 { Wait, Rise, Approach, Sit, Perform, Idle };

UCLASS()
class UResidentTreeSchema : public UStateTreeSchema
{
    GENERATED_BODY()
  public:
    virtual bool IsStructAllowed(const UScriptStruct *Type) const override;
#if WITH_EDITOR
    UFUNCTION(BlueprintCallable, Category="Town")
    static bool BuildResidentTree();
#endif
};

USTRUCT()
struct FResidentPhaseData
{
    GENERATED_BODY()
    UPROPERTY()
    EResidentPhase Phase = EResidentPhase::Idle;
    UPROPERTY()
    FString EventId;
};

USTRUCT()
struct FResidentPhaseCondition : public FStateTreeConditionBase
{
    GENERATED_BODY()
    using FInstanceDataType = FResidentPhaseData;
    virtual const UStruct *GetInstanceDataType() const override { return FInstanceDataType::StaticStruct(); }
    virtual bool TestCondition(FStateTreeExecutionContext &Context) const override;
};

USTRUCT()
struct FResidentPhaseTask : public FStateTreeTaskBase
{
    GENERATED_BODY()
    using FInstanceDataType = FResidentPhaseData;
    virtual const UStruct *GetInstanceDataType() const override { return FInstanceDataType::StaticStruct(); }
    virtual EStateTreeRunStatus EnterState(FStateTreeExecutionContext &Context,
        const FStateTreeTransitionResult &Transition) const override;
    virtual EStateTreeRunStatus Tick(FStateTreeExecutionContext &Context, float Delta) const override;
};

UCLASS(Transient)
class UResidentExecution : public UObject
{
    GENERATED_BODY()
    UPROPERTY()
    TObjectPtr<class UStateTree> Tree;
    UPROPERTY()
    FStateTreeInstanceData Instance;
    bool Started = false;
  public:
    TWeakObjectPtr<class UResidentMotion> Motion;
    TConstArrayView<struct FResidentPeer> Peers;
    FString Id, Intent, Interaction, InteractionId, LocationId, ResourceId;
    bool Blocked = false;
    EResidentPhase DesiredPhase() const;
    bool Step(float Delta, TConstArrayView<FResidentPeer> Neighbors);
    void Stop();
};
