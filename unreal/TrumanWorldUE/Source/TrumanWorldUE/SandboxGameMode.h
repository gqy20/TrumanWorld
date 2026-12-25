#pragma once

#include "CoreMinimal.h"
#include "Engine/TimerHandle.h"
#include "GameFramework/GameModeBase.h"
#include "SmartObjectDefinition.h"
#include "SmartObjectTypes.h"
#include "SmartObjectRuntime.h"
#include "SandboxGameMode.generated.h"

class ASkeletalMeshActor;
class UAnimSequence;

UCLASS()
class UTrumanSlotBehavior : public USmartObjectBehaviorDefinition
{
    GENERATED_BODY()
};

UCLASS()
class ASandboxGameMode : public AGameModeBase
{
    GENERATED_BODY()

    struct FWorldAgentState
    {
        FVector Position = FVector::ZeroVector;
        float Yaw = 0.f;
        FString Action;
        FString ClipPath;
        UAnimSequence *Clip = nullptr;
        bool bPaused = false;
        bool bSeated = false;
    };

    struct FReplayFrame
    {
        double Seconds = 0.0;
        int32 Tick = 0;
        TMap<FString, FWorldAgentState> Agents;
    };

    static FString EvidenceDir();
    void StartTour(class ACameraActor *Camera);
    bool SyncCafe(const TSharedPtr<FJsonObject> &Data);
    bool BuildCafe(const TSharedPtr<FJsonObject> &Cafe, FVector Center);
    TMap<FString, FSmartObjectSlotHandle> CafeSlots;
    TMap<FString, FSmartObjectClaimHandle> CafeClaims;
    TMap<FString, FString> CafeOwners;
    UPROPERTY()
    TObjectPtr<USmartObjectDefinition> CafeDefinition;
    void ApplyWorldFrame(int32 Tick, const TMap<FString, FWorldAgentState> &Agents);
    bool ReadScene(const FString &RelativePath, TSharedPtr<FJsonObject> &OutScene) const;
    bool BuildWorld(const TSharedPtr<FJsonObject> &Scene,
                    TMap<FString, ASkeletalMeshActor *> &OutAgents);
    bool LoadSnapshot();
    bool ConsumeLive();
    void StepLive();
    FTimerHandle LiveTimer;
    TArray<FBox> Footprints;
    TArray<FVector> Chairs;
    float MotionRate = 0;
    int32 FilmFrame = 0;
    bool bFilm = false;
    int32 LiveTick = -1;
    int32 LiveStep = 0;
    bool bLiveStale = false;
    bool StartReplay();
    void StepReplay();
    void FinishReplay();
    void ApplyReplayFrame(int32 Index);
    void ApplyAgentClip(ASkeletalMeshActor &Actor, const FWorldAgentState &State, int32 Tick);

    TArray<FReplayFrame> ReplayFrames;
    TMap<FString, TWeakObjectPtr<ASkeletalMeshActor>> WorldAgents;
    TArray<TPair<double, FString>> ReplayShots;
    FTimerHandle ReplayTimer;
    int32 ReplayFrameIndex = 0;
    int32 ReplayShotIndex = 0;
    double ReplayTime = 0.0;
    bool bShotPending = false;
    bool bReplayFinished = false;

  public:
    ASandboxGameMode();
    virtual void StartPlay() override;
};
