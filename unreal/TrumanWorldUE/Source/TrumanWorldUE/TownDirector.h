#pragma once

#include "CoreMinimal.h"
#include "GameFramework/HUD.h"
#include "StoryCamera.h"
#include "TownDirector.generated.h"

class ASandboxGameMode;
class ACameraActor;
class ASkeletalMeshActor;
class FJsonObject;
UCLASS()
class ATownDirector : public AHUD
{
    GENERATED_BODY()

    friend class UDirectorDesk;
    UPROPERTY(Transient)
    TObjectPtr<class UDirectorDesk> Desk;
    TMap<FString, FVector> PlaceTargets;
    float Zoom = 1.f;

    struct FResident
    {
        FString Id, Name, Action;
        TSharedPtr<FJsonObject> Clips;
        FTransform Start;
        FString Conversation;
    };
    TWeakObjectPtr<ASandboxGameMode> Town;
    TWeakObjectPtr<ACameraActor> Camera;
    TArray<FResident> CastList;
    TMap<FString, FVector> Places;
    FTimerHandle Clock;
    int32 Selected = 0, HeroIndex = 0, Mode = 1, Cue = -1;
    float Seconds = 0, Duration = 600;
    bool Script = false, Paused = false;
    FVector RoomEye = FVector::ZeroVector, RoomAim = FVector::ZeroVector;
    float RoomFov = 0;
    int32 ExitFrames = 0;
    bool InPassage = false;
    void WalkThroughDoor(int32 Beat, float Progress);
    void BlendPorchView(float Weight);
    int32 FilmFrame = -1;
    TArray<FVector> Route;
    FString Caption;
    FString LiveClock, LiveStatus;
    FString LiveBeat, Peer, AutoFocus;
    double LastSubjectChange = -10.;
    bool HideOverlay = false;
    struct FBlocker
    {
        TWeakObjectPtr<AActor> Actor;
        FBox Bounds;
    };
    TArray<FBlocker> Blockers;
    int32 LastAngle = 0;
    double LastAngleChange = -10.;
    TArray<FString> StoryLines;
    FString LastEvent;
    int32 LiveLens = 1;
    ASkeletalMeshActor *ActorAt(int32 Index) const;
    void SelectMode(int32 Next);
    void Advance();
    void Frame();
    FBox ConversationBounds(TArray<FVector, TInlineAllocator<6>>& Points) const;
    bool Stage(int32 Index);
    bool Play(int32 Index, const TCHAR *Action, bool SeatedRead = false);
    bool Pose(const TCHAR *CastName, const TCHAR *Action, const TCHAR *Mark);

  public:
    FString FollowedResident(const TSharedPtr<FJsonObject> &Scene = nullptr) const;
    bool Start(ASandboxGameMode *OwnerTown, ACameraActor *Lens, const TSharedPtr<FJsonObject> &Scene);
    void ApplyLiveFrame(const TSharedPtr<FJsonObject> &Scene);
    virtual void DrawHUD() override;
    virtual void EndPlay(const EEndPlayReason::Type Reason) override;
};
