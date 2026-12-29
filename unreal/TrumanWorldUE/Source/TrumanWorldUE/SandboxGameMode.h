#pragma once

#include "CoreMinimal.h"
#include "Engine/TimerHandle.h"
#include "GameFramework/GameModeBase.h"
#include "SmartObjectDefinition.h"
#include "SmartObjectTypes.h"
#include "SmartObjectRuntime.h"
#include "StreetNavigation.h"
#include "TownFootprints.h"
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

    struct FPublicResident
    {
        FString Name, Occupation, LocationId, RoomId, Action;
        FString ActivityLabel, Reaction, PeerId, PublicMood;
        float ActivityProgress = -1.f;
    };
    struct FPublicPlace
    {
        FString Name, Asset;
        bool bClosed = false;
        bool bPowerOutage = false;
    };
    struct FPublicSpeech
    {
        FString ActorId, TargetId, Message;
        int32 Tick = 0;
        FString EventId, ConversationId;
    };
    TMap<FString, FPublicResident> PublicResidents;
    TMap<FString, FPublicPlace> PublicPlaces;
    TArray<FPublicSpeech> PublicSpeech;
    int32 PublicTick = -1;
    struct FTimelineEvent
    {
        FString Id, Link, ActorId, TargetId, LocationId, Kind, Message, Stamp;
        int32 Tick = 0;
    };
    TArray<FTimelineEvent> PublicTimeline;
    TSharedPtr<FJsonObject> TownSociety;
    float LiveSpeed = 1.f;
    void UpdatePublicDetails(const TSharedPtr<FJsonObject> &Scene);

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
    void SetTownHour(float Hour);
    void InitDaylight(class ADirectionalLight *Sun, class ADirectionalLight *Fill, float Hour);
    TWeakObjectPtr<class ADirectionalLight> KeyLight, FillLight;
    TWeakObjectPtr<class AExponentialHeightFog> TownFog;
    TArray<FVector> LightAnchors;
    TArray<TWeakObjectPtr<class APointLight>> Lanterns;
    float LastHour = -1;
    bool CafeBlackout = false;
    FString CafeLocationId;
    TMap<FString, FVector> LightCenters;
    TArray<FString> BlackoutLocationIds;
    void RefreshInteriorLights() const;
    bool Overcast = false;
    bool Raining = false;
    bool SyncCafe(const TSharedPtr<FJsonObject> &Data);
    TSharedPtr<struct FTownInteriors> Interiors;
    TSharedPtr<struct FTownInteraction> TownInteractions;
    void RegisterTownInteractions(const FString &View, const FString &LocationId,
                                  const TMap<FString, FTransform> &Slots, AActor *Room);
    void ResetTownInteractions();
    bool SyncTownInteractions(const TSharedPtr<FJsonObject> &Data, const FString &Unit);
    bool ShareTownSpace(const FString &A, const FString &B) const;
    bool TownInteractionSlot(const FString &Id, FString &SlotName) const;
    void StepTownInteractions(float Delta);
    bool InitInteriors(const TSharedPtr<FJsonObject> &Scene, class ACameraActor *Camera);
    bool EnsureTownRoom(const FString &View);
    bool SyncAllTownInteractions(const TSharedPtr<FJsonObject> &Data);
    void StepAllTownInteractions(float Delta);
    void ResetAllTownInteriors();
    void SetRoomDoor(const FString &View, bool Open);
    friend class ATownDirector;
    friend class UDirectorDesk;
    bool InitDirector(const TSharedPtr<FJsonObject> &Scene, class ACameraActor *Camera,
                      const TMap<FString, ASkeletalMeshActor *> &Agents);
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
    bool ConsumeLive(const FString &File = TEXT("live.json"));
    void StepLive();
    FTimerHandle LiveTimer;
    FTownFootprints Streets;
    FStreetNavigation StreetNav;
    TArray<FBox> Footprints;
    struct FLotActors
    {
        TArray<TWeakObjectPtr<AActor>> Furniture;
        TArray<TWeakObjectPtr<AActor>> Markers;
        FVector Center = FVector::ZeroVector;
        FVector Size = FVector::ZeroVector;
        FString Phase;
        FString Worker;
        FVector Origin = FVector::ZeroVector;
        TWeakObjectPtr<AActor> Delivery;
        TWeakObjectPtr<class USkeletalMeshComponent> Hands;
        FDelegateHandle HandUpdate;
    };
    TMap<FString, FLotActors> Lots;
    TArray<FBox> LotBarriers;
    bool UpdateLots(const TSharedPtr<FJsonObject>& Scene);
    void BindDelivery(const FString& Id, ASkeletalMeshActor* Avatar);
    void ShowLotLayer(const FString& Key, int32 Layer);
    FString SelectedLot;
    int32 LotLayer = 0;
    TArray<FVector> Chairs;
    float MotionRate = 0;
    int32 FilmFrame = 0;
    bool bFilm = false;
    int32 LiveTick = -1;
    FString LiveRunId, LiveMapId, LiveMapHash;
    int32 LiveStep = 0;
    bool bLiveStale = false;
    bool StartReplay();
    bool ApplyInterior(const FString &View);
    void StepReplay();
    void FinishReplay();
    void ApplyReplayFrame(int32 Index);
    void ApplyAgentClip(ASkeletalMeshActor &Actor, const FWorldAgentState &State, int32 Tick);

    TArray<FReplayFrame> ReplayFrames;
    TMap<FString, TWeakObjectPtr<ASkeletalMeshActor>> WorldAgents;
    // Role changes discard actors, but the town reuses their meshes and clips until teardown.
    UPROPERTY(Transient)
    TMap<FString, TObjectPtr<UObject>> ResidentAssets;
    TSharedPtr<struct FStreamableHandle> LiveClips;
    template <typename T> T *ResidentAsset(const FString &Path);
    FTimerHandle DetailTimer;
    UPROPERTY()
    TMap<FString, TObjectPtr<class UResidentExecution>> Executions;
    TArray<TPair<double, FString>> ReplayShots;
    FTimerHandle ReplayTimer;
    int32 ReplayFrameIndex = 0;
    int32 ReplayShotIndex = 0;
    int32 ArchiveFrames = 0;
    double ReplayTime = 0.0;
    bool bShotPending = false;
    bool bReplayFinished = false;

  public:
    bool ShowInterior(const FString &View);
    bool PrepareTownInterior(const TSharedPtr<FJsonObject> &Data);
    bool InDoorway(const FVector &Position) const;
    void ClearTownLanding(FVector &Position) const;
    void StreetBarriers(FVector Start, const FVector &Goal, TArray<FBox> &Out) const;
    bool RouteTownInterior(const FString &Id, class UResidentMotion *Motion,
                           const FVector &OutdoorGoal, bool Initial);
    bool FollowInterior(const FString &Focus, FString Desired = FString());
    void TickTownDoors();
    bool AutoTownInterior() const;
    FString ActiveInterior() const;
    bool InteriorSlot(const FString &Slot, FVector &Position, float &Yaw) const;
    void SetInteriorDoor(bool Open);
    void UpdateCafeCup(class USkeletalMeshComponent *Mesh, float Progress);
    ASandboxGameMode();
    virtual void StartPlay() override;
    virtual void EndPlay(const EEndPlayReason::Type Reason) override;
};
