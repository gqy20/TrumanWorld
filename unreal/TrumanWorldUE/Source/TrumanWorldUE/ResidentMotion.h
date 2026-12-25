#pragma once

#include "CoreMinimal.h"
#include "Animation/AnimInstance.h"
#include "ResidentMotion.generated.h"

UCLASS(Transient)
class UResidentMotion : public UAnimInstance
{
    GENERATED_BODY()

    virtual FAnimInstanceProxy *CreateAnimInstanceProxy() override;
    virtual void DestroyAnimInstanceProxy(FAnimInstanceProxy *Proxy) override;

  public:
    UPROPERTY()
    TObjectPtr<UAnimSequence> Current;
    UPROPERTY()
    TObjectPtr<UAnimSequence> Previous;
    UPROPERTY()
    TObjectPtr<UAnimSequence> Walk;
    UPROPERTY()
    TObjectPtr<UAnimSequence> Goal;
    UPROPERTY()
    TObjectPtr<UAnimSequence> Sit;
    float Time = 0, PreviousTime = 0, Blend = 1, Seat = 0;
    FVector Target, Expected;
    float Facing = 0;
    bool Seated = false, Paused = false, Talking = false;
    bool HasExpressions = false;
    float FaceTime = 0, Conversation = 0;
    FString Action;
    float Surprise = 0, Doubt = 0, Frown = 0;
    TArray<FVector> Route;

    void Pose(UAnimSequence *Clip, float Seconds, float Delta);
    void Advance(AActor &Actor, float Delta);
};

bool ResidentRoute(FVector Start, FVector End, const TArray<FBox> &Obstacles, TArray<FVector> &Route);
