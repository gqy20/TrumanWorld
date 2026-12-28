#pragma once

#include "CoreMinimal.h"
#include "Animation/AnimInstance.h"
#include "ResidentMotion.generated.h"

struct FStreetNavigation;

struct FResidentPeer
{
    FVector Position;
    FVector Direction;
    bool Stalled = false;
};

// Actors face local +Y. Keep the pelvis anchored to the seat.
inline float SeatedTurn(float ActorYaw, const FVector& ToPeer)
{
    if (ToPeer.SizeSquared2D() < 1 || ToPeer.SizeSquared2D() > 350 * 350)
        return 0.f;
    const float Angle = FMath::FindDeltaAngleDegrees(ActorYaw + 90.f, float(ToPeer.Rotation().Yaw));
    return FMath::DegreesToRadians(FMath::Clamp(Angle, -52.f, 52.f))
        * (1.f - FMath::SmoothStep(125.f, 170.f, FMath::Abs(Angle)));
}

FVector ResidentStep(FVector Start, FVector Goal, double Step, TConstArrayView<FResidentPeer> Peers,
                     TConstArrayView<FBox> Barriers, const FStreetNavigation *Street = nullptr);
bool ResidentMakeWay(FVector Start, TArray<FVector> &Route, TConstArrayView<FResidentPeer> Peers,
                     TConstArrayView<FBox> Barriers, float WaitSeconds, const FStreetNavigation *Street = nullptr);

UCLASS(Transient)
class UResidentMotion : public UAnimInstance
{
    GENERATED_BODY()

    virtual FAnimInstanceProxy *CreateAnimInstanceProxy() override;
    virtual void DestroyAnimInstanceProxy(FAnimInstanceProxy *Proxy) override;
    virtual void NativeUpdateAnimation(float DeltaSeconds) override;
    virtual void NativePostEvaluateAnimation() override;
    void Express(float Delta, bool Moving);
    bool Scripted = false;
    float GazeRemaining=0, GazeWeight=0, GazeTurn=0;
    bool SpeakingToPlayer=false;
    FVector PartnerDirection=FVector::ZeroVector;
    float Joy = 0, EyesClosed = 0, Mouth = 0;
    double WaitStarted = 0;
    float Listening = 0, Attention = 0, YieldSeconds = 0, WaitDuration = 0, PassingHold = 0;
    TOptional<FVector> PassingPoint;

  public:
    static bool PlayScript(USkeletalMeshComponent *Mesh, UAnimSequence *Clip, const TCHAR *ActionName);
    float RightGrip = 0, LeftGrip = 0, Nod = 0, Glance = 0;
    float Breath = 0, Sway = 0, CounterReach = 0;
    FVector CounterTarget = FVector::ZeroVector;
    TWeakObjectPtr<class UStaticMeshComponent> CafeCup;
    FTransform CupRest;
    float CupLift = 0, GroundZ = 3;
    void AnimateCup(float Progress);
    bool IsStalled() const { return WaitDuration >= .65f; }
    bool IsPoseAnchored() const
    {
        return Seated || Seat > 0 || CounterReach > 0 || Action == TEXT("use_object");
    }
    void LookAtPartner(const FVector& Direction, bool Speaking)
    {
        PartnerDirection=Direction;
        SpeakingToPlayer=Speaking;
        GazeRemaining=.18f;
    }
    // Local presentation only. Authoritative resource claims always win.
    // The desk requests a station, but only the room allocator can grant it.
    FString FacilityRoom, FacilitySlot, FacilityClip;
    double FacilityUntil = 0;
    bool FacilityArrived = false;
    void UseFacility(int32 Code, int32 Focus, const FString& Room, double Now);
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
    UPROPERTY()
    TObjectPtr<UAnimSequence> Wait;
    UPROPERTY()
    TObjectPtr<UAnimSequence> Upper;
    float UpperTime = 0, UpperWeight = 0;
    bool UseUpper = false, Yielding = false, Jogging = false;
    FString FacePeer;
    float PeerTurn = 0;
    TArray<FBox> Barriers;
    const FStreetNavigation *StreetNav = nullptr;
    TArray<FBox> StreetBarriers;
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
    void Advance(AActor &Actor, float Delta, TConstArrayView<FResidentPeer> Peers = {});
};

bool ResidentRoute(FVector Start, FVector End, const TArray<FBox> &Obstacles, TArray<FVector> &Route);
bool ResidentStreetRoute(FVector Start, FVector End, const TArray<FBox> &Obstacles,
                         TArray<FVector> &Route, bool PorchGoal = false);
FString DescribeRouteFailure(FVector Start, FVector Goal, const TArray<FBox> &Obstacles);
