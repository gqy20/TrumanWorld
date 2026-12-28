#include "ResidentMotion.h"
#include "StreetNavigation.h"
#include "TownFootprints.h"
#include "BoneContainer.h"
#include "ReferenceSkeleton.h"
#include "Animation/AnimInstanceProxy.h"
#include "Animation/AnimationPoseData.h"
#include "Animation/AnimSequence.h"
#include "AnimationRuntime.h"
#include "Components/SkeletalMeshComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/SkeletalMesh.h"
#include "GameFramework/Actor.h"
#include "Misc/AutomationTest.h"

namespace
{
// retarget_alice.py accessory frame, in UE centimetres, relative to the exported hand.
FTransform CupInHand(const FReferenceSkeleton &Ref, int32 Wrist)
{
    const FQuat Rest = FAnimationRuntime::GetComponentSpaceTransformRefPose(Ref, Wrist).GetRotation();
    const FQuat Grip = Rest.Inverse() * FQuat(FVector::RightVector, .56 + HALF_PI)
        * FQuat(FVector::ForwardVector, -HALF_PI);
    return FTransform(Grip, Grip.RotateVector(FVector(10.1, -4.7, .2) * 1.06));
}

// Preserve both arm lengths and wrist orientation while reaching the cup on the table.
void ReachCup(FCompactPose &Pose, FCompactPoseBoneIndex Hand, FVector Target, float Weight)
{
    const auto &Bones = Pose.GetBoneContainer();
    const auto Elbow = Bones.GetParentBoneIndex(Hand);
    if (!Elbow.IsValid())
        return;
    const auto Shoulder = Bones.GetParentBoneIndex(Elbow);
    if (!Shoulder.IsValid())
        return;
    auto ParentSpace = [&](FCompactPoseBoneIndex Bone) {
        FTransform Result = FTransform::Identity;
        for (auto I = Bones.GetParentBoneIndex(Bone); I.IsValid(); I = Bones.GetParentBoneIndex(I))
            Result *= Pose[I];
        return Result;
    };
    const FTransform Original = Pose[Hand] * ParentSpace(Hand);
    const int32 SpineIndex = Bones.GetReferenceSkeleton().FindBoneIndex(TEXT("spine_01"));
    if (SpineIndex != INDEX_NONE)
    {
        const auto Spine = Bones.MakeCompactPoseIndex(FMeshPoseBoneIndex(SpineIndex));
        if (Spine.IsValid())
        {
            const FQuat Basis = ParentSpace(Spine).GetRotation();
            const FQuat Lean = Basis.Inverse() * FQuat(FVector::ForwardVector, -.43 * Weight) * Basis;
            Pose[Spine].SetRotation((Lean * Pose[Spine].GetRotation()).GetNormalized());
        }
    }
    const FTransform Parent = ParentSpace(Shoulder);
    const FTransform Upper = Pose[Shoulder] * Parent, Lower = Pose[Elbow] * Upper;
    const FTransform Wrist = Pose[Hand] * Lower;
    const FVector A = Upper.GetLocation(), B = Lower.GetLocation(), C = Wrist.GetLocation();
    const double L = (B - A).Size(), R = (C - B).Size();
    const FVector Delta = FMath::Lerp(Original.GetLocation(), Target, double(Weight)) - A;
    const FVector Axis = Delta.GetSafeNormal();
    const FVector Bend = FVector::VectorPlaneProject(B - A, Axis).GetSafeNormal();
    if (L < .1 || R < .1 || Axis.IsNearlyZero() || Bend.IsNearlyZero())
        return;
    const double Distance = FMath::Clamp(Delta.Size(), FMath::Abs(L - R) + .01, L + R - .01);
    const double Along = (L * L - R * R + Distance * Distance) / (2 * Distance);
    const FVector Mid = A + Axis * Along + Bend * FMath::Sqrt(FMath::Max(0., L * L - Along * Along));
    const FQuat U = FQuat::FindBetweenVectors(B - A, Mid - A) * Upper.GetRotation();
    const FQuat V = FQuat::FindBetweenVectors(C - B, A + Axis * Distance - Mid) * Lower.GetRotation();
    Pose[Shoulder].SetRotation((Parent.GetRotation().Inverse() * U).GetNormalized());
    Pose[Elbow].SetRotation((U.Inverse() * V).GetNormalized());
    Pose[Hand].SetRotation((V.Inverse() * Original.GetRotation()).GetNormalized());
}

// Interpolate the displayed root and stride together. The actor stays at its navigation position.
struct FStrideSample
{
    FVector Last = FVector::ZeroVector, Step = FVector::ZeroVector;
    float Phase = 0, PhaseStep = 0, Alpha = 1;

    void Update(FVector Position, float Seconds, float Length, float Delta, bool Walking)
    {
        if (!Walking || Delta <= 0 || Delta >= 1.f / 30 || FVector::DistSquared(Position, Last) > 35 * 35)
            Alpha = 1;
        else if (!Position.Equals(Last, .001))
        {
            Step = Position - Last;
            PhaseStep = Seconds - Phase;
            if (PhaseStep < 0)
                PhaseStep += Length;
            Alpha = 0;
        }
        Last = Position;
        Phase = Seconds;
        Alpha = FMath::Min(1.f, Alpha + 30.f * Delta);
    }

    FVector Offset() const { return Step * (Alpha - 1.f); }
    float SampleTime(float Length) const
    {
        const float T = Phase - PhaseStep * (1.f - Alpha);
        return T < 0 ? T + Length : T;
    }
};

struct FResidentProxy : FAnimInstanceProxy
{
    using FAnimInstanceProxy::FAnimInstanceProxy;
    FStrideSample Stride;
    FVector RootOffset = FVector::ZeroVector;
    UAnimSequence *Current = nullptr, *Previous = nullptr, *Upper = nullptr;
    float UpperTime = 0, UpperWeight = 0;
    float Time = 0, PreviousTime = 0, Blend = 1;
    struct FJoint
    {
        int32 Index;
        FVector Axis;
        float Weight;
        bool Right;
        float Cup, Phone;
    };
    int32 CupIndex = INDEX_NONE, PhoneIndex = INDEX_NONE;
    bool ExternalCup = false;
    float Reach = 0;
    FVector WristTarget = FVector::ZeroVector;
    TArray<FJoint> Fingers;
    TWeakObjectPtr<USkeletalMesh> Rig;
    int32 HeadIndex = INDEX_NONE;
    int32 ChestIndex = INDEX_NONE;
    FVector ChestAxis = FVector::UpVector, ChestPitch = FVector::ForwardVector, ChestRoll = FVector::RightVector;
    float ChestTurn = 0, Breath = 0, Sway = 0;
    FVector HeadAxis = FVector::ForwardVector;
    FVector LookAxis = FVector::UpVector;
    float GripR = 0, GripL = 0, HeadNod = 0, HeadTurn = 0;

    void BindJoints(USkeletalMesh *Mesh)
    {
        Rig = Mesh;
        Fingers.Reset();
        const auto &Ref = Mesh->GetRefSkeleton();
        // Studio rest-pose fits in radians, index to thumb. Minimize phalanx clearance
        // error against the skinned cup (40 mm radius) and phone (18 mm thick).
        struct FFit { const TCHAR *Folder; float Cup[5], Phone[5]; };
        static constexpr FFit Fits[] = {
            {TEXT("/alice_c_v4/"),      {-.42f,-.23f,-.30f,-.42f,-.33f}, {0,0,-.02f,-.06f,-.08f}},
            {TEXT("/studio_bob/"),      {-.13f,.03f,0,-.23f,.37f},      {.02f,-.01f,-.07f,-.18f,-.09f}},
            {TEXT("/studio_friend/"),   {.11f,.16f,.18f,.02f,0},        {0,.05f,-.10f,-.30f,-.16f}},
            {TEXT("/studio_neighbor/"), {-.42f,-.21f,-.29f,-.42f,-.42f},{-.06f,-.07f,-.11f,-.15f,-.39f}},
            {TEXT("/studio_spouse/"),   {-.35f,-.15f,-.18f,-.42f,-.42f},{0,.02f,0,-.15f,-.06f}},
            {TEXT("/studio_truman/"),   {-.19f,-.07f,-.10f,-.30f,.33f}, {.10f,-.06f,-.14f,-.15f,-.09f}}
        };
        const FString Path = Mesh->GetPathName();
        const FFit *Fit = nullptr;
        for (const auto &Candidate : Fits)
            if (Path.Contains(Candidate.Folder))
                Fit = &Candidate;
        CupIndex = Ref.FindBoneIndex(TEXT("prop_drink"));
        PhoneIndex = Ref.FindBoneIndex(TEXT("prop_phone"));
        HeadIndex = Ref.FindBoneIndex(TEXT("head"));
        ChestIndex = Ref.FindBoneIndex(TEXT("spine_01"));
        if (ChestIndex == INDEX_NONE)
            ChestIndex = Ref.FindBoneIndex(TEXT("spine"));
        if (ChestIndex != INDEX_NONE)
        {
            const FQuat Basis = FAnimationRuntime::GetComponentSpaceTransformRefPose(Ref, ChestIndex).GetRotation();
            ChestAxis = Basis.UnrotateVector(FVector::UpVector);
            ChestPitch = Basis.UnrotateVector(FVector::ForwardVector);
            ChestRoll = Basis.UnrotateVector(FVector::RightVector);
        }
        if (HeadIndex != INDEX_NONE)
        {
            const FQuat Basis = FAnimationRuntime::GetComponentSpaceTransformRefPose(Ref, HeadIndex).GetRotation();
            HeadAxis = Basis.UnrotateVector(FVector::ForwardVector);
            LookAxis = Basis.UnrotateVector(FVector::UpVector);
        }
        static constexpr const TCHAR *Digits[] = {TEXT("index"), TEXT("middle"), TEXT("ring"), TEXT("pinky"), TEXT("thumb")};
        for (bool Right : {false, true})
            for (int32 D = 0; D < UE_ARRAY_COUNT(Digits); ++D)
                for (int32 N = 1; N <= 3; ++N)
                {
                    const TCHAR *Digit = Digits[D];
                    const FString Name = FString::Printf(TEXT("%s_0%d_%s"), Digit, N, Right ? TEXT("r") : TEXT("l"));
                    const int32 Index = Ref.FindBoneIndex(FName(*Name));
                    if (Index == INDEX_NONE)
                        continue;
                    // Convert the palm curl axis through each imported joint's own rest orientation.
                    const FTransform Rest = FAnimationRuntime::GetComponentSpaceTransformRefPose(Ref, Index);
                    const FVector Axis = Rest.GetRotation().UnrotateVector(FVector::RightVector);
                    const bool Thumb = FCString::Strcmp(Digit, TEXT("thumb")) == 0;
                    const float Weight = Thumb ? -.35f : (N == 1 ? .55f : N == 2 ? 1.f : .73f);
                    const float Sign = Rest.GetLocation().X < 0 ? -1.f : 1.f;
                    const float Falloff = Sign * (N == 1 ? 1.f : N == 2 ? .65f : .38f);
                    Fingers.Add(FJoint{Index, Axis, Weight * Sign, Right,
                        Fit && Right ? Fit->Cup[D] * Falloff : 0.f,
                        Fit && Right ? Fit->Phone[D] * Falloff : 0.f});
                }
        // The friend rig has only 27 articulated finger joints. Missing joints are skipped.
        UE_LOG(LogTemp, Display, TEXT("TW_GESTURE rig=%s fingers=%d head=%d"), *GetNameSafe(Mesh),
               Fingers.Num(), HeadIndex != INDEX_NONE);
    }

    void PreUpdate(UAnimInstance *Instance, float Delta) override
    {
        FAnimInstanceProxy::PreUpdate(Instance, Delta);
        auto *Motion = CastChecked<UResidentMotion>(Instance);
        auto *Mesh = Motion->GetOwningComponent()->GetSkeletalMeshAsset();
        if (Mesh && Rig.Get() != Mesh)
            BindJoints(Mesh);
        ExternalCup = Motion->CafeCup.IsValid();
        Reach = ExternalCup ? Motion->UpperWeight * (1.f - Motion->CupLift) : 0.f;
        if (Reach > 0)
        {
            auto *Cup = Motion->CafeCup.Get();
            const FVector Table = Motion->CupRest.TransformPosition(Cup->GetStaticMesh()->GetBoundingBox().GetCenter());
            WristTarget = Motion->GetOwningComponent()->GetComponentTransform().InverseTransformPosition(Table)
                - FVector(10.1, -4.7, .2) * 1.06;
        }
        else if (!ExternalCup && Motion->CounterReach > 0)
        {
            Reach = Motion->CounterReach;
            WristTarget = Motion->GetOwningComponent()->GetComponentTransform()
                .InverseTransformPosition(Motion->CounterTarget) - FVector(0, 7, 0);
        }
        GripR = FMath::Lerp(Motion->RightGrip, .4f, Motion->CounterReach);
        GripL = Motion->LeftGrip;
        HeadNod = Motion->Nod - .11f * Motion->CounterReach;
        Breath = Motion->Breath;
        Sway = Motion->Sway;
        ChestTurn = ChestIndex == INDEX_NONE ? 0.f : Motion->PeerTurn * .29f;
        HeadTurn = Motion->Glance + Motion->PeerTurn - ChestTurn;
        const bool Walking = Current && Current == Motion->Walk && Current == Motion->Current &&
            !Motion->Paused && !Motion->Seated;
        const float Length = Walking ? Current->GetPlayLength() : 0.f;
        const auto &Transform = Motion->GetOwningComponent()->GetComponentTransform();
        Stride.Update(Transform.GetLocation(), Motion->Time, Length, Delta, Walking);
        RootOffset = Transform.InverseTransformVector(Stride.Offset());
        Current = Motion->Current;
        Previous = Motion->Previous;
        Time = Stride.SampleTime(Length);
        PreviousTime = Motion->PreviousTime;
        Blend = FMath::SmoothStep(0.f, 1.f, Motion->Blend);
        Upper = Motion->Upper;
        UpperTime = Motion->UpperTime;
        UpperWeight = Motion->UpperWeight;
    }

    bool Evaluate(FPoseContext &Output) override
    {
        if (!Current)
        {
            Output.ResetToRefPose();
            return true;
        }
        FAnimationPoseData Pose(Output);
        Current->GetAnimationPose(Pose, FAnimExtractContext(double(Time)));
        if (Previous && Blend < 1)
        {
            FPoseContext Source(Output);
            FAnimationPoseData From(Source);
            Previous->GetAnimationPose(From, FAnimExtractContext(double(PreviousTime)));
            FAnimationRuntime::BlendTwoPosesTogetherInPlace(Pose, From, Blend);
        }
        if (Upper && UpperWeight > 0)
        {
            // Keep seated hips and legs. The Studio wrist carries the cup and phone bones.
            const auto &Bones = Output.Pose.GetBoneContainer();
            const auto &Ref = Bones.GetReferenceSkeleton();
            const int32 Spine = ChestIndex;
            if (Spine != INDEX_NONE)
            {
                FPoseContext Overlay(Output);
                FAnimationPoseData UpperPose(Overlay);
                Upper->GetAnimationPose(UpperPose, FAnimExtractContext(double(UpperTime)));
                for (const auto Bone : Output.Pose.ForEachBoneIndex())
                {
                    const int32 Index = Bones.MakeMeshPoseIndex(Bone).GetInt();
                    if (Index == Spine || Ref.BoneIsChildOf(Index, Spine))
                        Output.Pose[Bone].BlendWith(Overlay.Pose[Bone], UpperWeight);
                }
            }
        }
        const auto &Container = Output.Pose.GetBoneContainer();
        auto Rotate = [&](int32 Index, const FVector &Axis, float Angle) {
            const auto Bone = Container.MakeCompactPoseIndex(FMeshPoseBoneIndex(Index));
            if (Bone.IsValid())
            {
                auto &Local = Output.Pose[Bone];
                Local.SetRotation((Local.GetRotation() * FQuat(Axis, Angle)).GetNormalized());
            }
        };
        if (ChestIndex != INDEX_NONE)
        {
            Rotate(ChestIndex, ChestAxis, ChestTurn);
            Rotate(ChestIndex, ChestPitch, Breath);
            Rotate(ChestIndex, ChestRoll, Sway);
        }
        if (HeadIndex != INDEX_NONE)
        {
            Rotate(HeadIndex, HeadAxis, HeadNod);
            Rotate(HeadIndex, LookAxis, HeadTurn);
        }
        // Prop scale is animated from 0.0001 to 1. Follow the blended pose, including seated overlays.
        auto Visibility = [&](int32 Index) {
            if (Index == INDEX_NONE)
                return 0.f;
            const auto Bone = Container.MakeCompactPoseIndex(FMeshPoseBoneIndex(Index));
            return Bone.IsValid() ? FMath::SmoothStep(.001f, .98f, float(Output.Pose[Bone].GetScale3D().X)) : 0.f;
        };
        const float Cup = Visibility(CupIndex), Phone = Visibility(PhoneIndex);
        if (ExternalCup && CupIndex != INDEX_NONE)
        {
            const auto Prop = Container.MakeCompactPoseIndex(FMeshPoseBoneIndex(CupIndex));
            if (Prop.IsValid())
                Output.Pose[Prop].SetScale3D(FVector(.0001));
        }
        if (Reach > 0)
        {
            const int32 Wrist = Container.GetReferenceSkeleton().FindBoneIndex(TEXT("hand_r"));
            if (Wrist != INDEX_NONE)
            {
                const auto Hand = Container.MakeCompactPoseIndex(FMeshPoseBoneIndex(Wrist));
                if (Hand.IsValid())
                    ReachCup(Output.Pose, Hand, WristTarget, Reach);
            }
        }
        for (const auto &Joint : Fingers)
            Rotate(Joint.Index, Joint.Axis, Joint.Weight * (Joint.Right ? GripR : GripL)
                + Joint.Cup * Cup + Joint.Phone * Phone);
        Output.Pose[FCompactPoseBoneIndex(0)].AddToTranslation(RootOffset);
        return true;
    }
};
}

FAnimInstanceProxy *UResidentMotion::CreateAnimInstanceProxy() { return new FResidentProxy(this); }
void UResidentMotion::DestroyAnimInstanceProxy(FAnimInstanceProxy *Proxy) { delete static_cast<FResidentProxy *>(Proxy); }

bool UResidentMotion::PlayScript(USkeletalMeshComponent *Mesh, UAnimSequence *Clip, const TCHAR *ActionName)
{
    if (!Mesh || !Mesh->GetSkeletalMeshAsset() || !Clip || Clip->GetPlayLength() <= 0)
        return false;
    auto *Motion = Cast<UResidentMotion>(Mesh->GetAnimInstance());
    if (!Motion)
    {
        Mesh->SetAnimationMode(EAnimationMode::AnimationBlueprint);
        Mesh->SetAnimInstanceClass(UResidentMotion::StaticClass());
        Motion = Cast<UResidentMotion>(Mesh->GetAnimInstance());
        if (!Motion)
            return false;
        Motion->Scripted = true;
        Motion->HasExpressions = Mesh->GetSkeletalMeshAsset()->FindMorphTarget(TEXT("Blink")) != nullptr;
        Motion->FaceTime = (GetTypeHash(Mesh->GetSkeletalMeshAsset()->GetPathName()) % 300) / 100.f;
    }
    Mesh->bPauseAnims = false;
    Motion->Action = ActionName;
    Motion->Talking = Motion->Action == TEXT("talk");
    Motion->Seated = Motion->Action == TEXT("sit");
    if (Motion->Current != Clip)
        Motion->Pose(Clip, Motion->Seated ? Clip->GetPlayLength() : 0.f, 0);
    return true;
}

void UResidentMotion::NativeUpdateAnimation(float DeltaSeconds)
{
    Super::NativeUpdateAnimation(DeltaSeconds);
    if (!Scripted || !Current || DeltaSeconds <= 0)
        return;
    const float Length = Current->GetPlayLength();
    Pose(Current.Get(), Seated ? Length : FMath::Fmod(Time + DeltaSeconds, Length), DeltaSeconds);
    Express(DeltaSeconds, Action == TEXT("walk") || Action == TEXT("jog"));
}

static float CupContact(float Lift)
{
    return FMath::SmoothStep(0.f, 1.f, Lift);
}

static float BodyTurnRate(float CurrentYaw, float GoalYaw, bool Moving, bool Seated)
{
    const float Remaining = FMath::Abs(FMath::FindDeltaAngleDegrees(CurrentYaw, GoalYaw));
    const float Limit = Moving ? 360.f : Seated ? 95.f : 180.f;
    return FMath::Clamp(Remaining * 9.f, 18.f, Limit);
}

void UResidentMotion::AnimateCup(float Progress)
{
    if (!Upper || !CafeCup.IsValid())
        return;
    const float Edge = FMath::Min(Progress, 1.f - Progress);
    UpperWeight = FMath::SmoothStep(0.f, .07f, Edge);
    const bool Held = CupLift > 0;
    CupLift = FMath::SmoothStep(.08f, .16f, Edge);
    if (Held != (CupLift > 0))
        UE_LOG(LogTemp, Display, TEXT("TW_CUP state=%s"), CupLift > 0 ? TEXT("lift") : TEXT("placed"));
    const float Sips = FMath::Clamp((Progress - .16f) / .68f, 0.f, 1.f) * 3.f;
    UpperTime = FMath::Frac(Sips) * Upper->GetPlayLength();
}

void UResidentMotion::NativePostEvaluateAnimation()
{
    Super::NativePostEvaluateAnimation();
    auto *Cup = CafeCup.Get();
    if (!Cup)
        return;
    if (CupLift <= 0)
    {
        Cup->SetWorldTransform(CupRest);
        return;
    }
    auto *Mesh = GetOwningComponent();
    const int32 Wrist = Mesh->GetBoneIndex(TEXT("hand_r"));
    // Post-evaluation runs before the read/edit buffers swap. Use this frame's hand.
    const auto &Transforms = Mesh->GetEditableComponentSpaceTransforms();
    if (!Transforms.IsValidIndex(Wrist))
        return;
    const FTransform Held = CupInHand(Mesh->GetSkeletalMeshAsset()->GetRefSkeleton(), Wrist)
        * Transforms[Wrist] * Mesh->GetComponentTransform();
    const FVector Center = Cup->GetStaticMesh()->GetBoundingBox().GetCenter();
    const FVector Rest = CupRest.TransformPosition(Center);
    const float Contact = CupContact(CupLift);
    const FQuat Rotation = FQuat::Slerp(CupRest.GetRotation(), Held.GetRotation(), Contact);
    FVector Location = FMath::Lerp(Rest, Held.GetLocation(), double(Contact));
    Location.Z = FMath::Max(Rest.Z, Location.Z);
    Cup->SetWorldLocationAndRotation(Location - Rotation.RotateVector(Center * CupRest.GetScale3D()), Rotation);
}

void UResidentMotion::Pose(UAnimSequence *Clip, float Seconds, float Delta)
{
    if (Current != Clip)
    {
        // Brief yields can reverse an unfinished walk/idle transition.
        const bool Reverse = Previous == Clip && Blend < 1 && (Current == Walk || Clip == Walk);
        if (Reverse)
            Seconds = PreviousTime;
        Previous = Current;
        PreviousTime = Time;
        Current = Clip;
        Blend = Reverse ? 1.f - Blend : (Previous ? 0.f : 1.f);
        auto *Owner = GetOwningActor();
        const FString Id = Owner && !Owner->Tags.IsEmpty() ? Owner->Tags[0].ToString() : GetNameSafe(Owner);
        UE_LOG(LogTemp, Display, TEXT("TW_MOTION id=%s from=%s to=%s"),
               *Id, *GetNameSafe(Previous), *GetNameSafe(Current));
    }
    if (Previous && Blend < 1 && PreviousTime < Previous->GetPlayLength())
        PreviousTime = FMath::Fmod(PreviousTime + Delta, Previous->GetPlayLength());
    Blend = FMath::Min(1.f, Blend + Delta / 0.24f);
    Time = Seconds;
}

static bool ClearPassingLeg(FVector A, FVector B, TConstArrayView<FBox> Barriers, const FStreetNavigation *Street)
{
    if (Street)
        return Street->Clear(A, B, Barriers);
    A.Z = B.Z = 0;
    return !Barriers.ContainsByPredicate([&](const FBox &Box) {
        return FMath::LineBoxIntersection(Box, A, B, B - A);
    });
}

FVector ResidentStep(FVector Start, FVector Goal, double Step, TConstArrayView<FResidentPeer> Peers,
                     TConstArrayView<FBox> Barriers, const FStreetNavigation *Street)
{
    const FVector Direct = (Goal - Start).GetSafeNormal() * Step;
    const FVector Forward = Direct.GetSafeNormal2D();
    const FVector Right(-Forward.Y, Forward.X, 0.);
    double Bias = 0;
    double Pace = 1;
    for (const auto &Peer : Peers)
    {
        const FVector Diff = Peer.Position - Start;
        const double Ahead = Diff | Forward, Lateral = Diff | Right;
        if (Ahead <= 0 || Ahead > 110 || FMath::Abs(Lateral) >= 64 || FMath::Abs(Diff.Z) > 120)
            continue;
        // A following resident queues rather than overtaking in a doorway.
        if ((!Peer.Stalled && (Peer.Direction | Forward) > .7) ||
            (Peer.Direction.IsNearlyZero() && FVector::Dist2D(Peer.Position, Goal) < 64))
        {
            if (Ahead < 65 + Step)
                return FVector::ZeroVector;
            Pace = FMath::Min(Pace, .35 + .65 * FMath::SmoothStep(65., 105., Ahead));
            continue;
        }
        Bias = Lateral > 4 ? -1 : 1;
    }
    if (Bias == 0)
    {
        const FVector Move = Direct * Pace;
        if (Street && !Street->Clear(Start, Start + Move, Barriers))
            return FVector::ZeroVector;
        return Move;
    }
    // The staircase is only as wide as its treads. Yield there instead of leaving the steps.
    if (FMath::Abs(Goal.Z - Start.Z) > 6.)
        return FVector::ZeroVector;
    for (double Angle : {43., 72., 90., -43., -72., -90.})
    {
        const FVector Move = (Direct * Pace).RotateAngleAxis(Angle * Bias, FVector::UpVector);
        const FVector Next = Start + Move;
        const bool Crowded = Peers.ContainsByPredicate([&](const FResidentPeer &Peer) {
            return FMath::Abs(Peer.Position.Z - Next.Z) < 120 &&
                FVector::DistSquared2D(Next, Peer.Position) + .01 <
                    FMath::Min(64. * 64., FVector::DistSquared2D(Start, Peer.Position));
        });
        if (Crowded)
            continue;
        if (ClearPassingLeg(Start, Next, Barriers, Street) && ClearPassingLeg(Next, Goal, Barriers, Street))
            return Move;
    }
    return FVector::ZeroVector;
}

// A group standing at a bend cannot yield. Rejoin the route beyond it, before any stairs.
static bool DetourAroundGroup(FVector Start, TArray<FVector> &Route, TConstArrayView<FResidentPeer> Peers,
                              TConstArrayView<FBox> Barriers, const FStreetNavigation &Street)
{
    TArray<FBox> Avoid(Barriers);
    for (const auto &Peer : Peers)
    {
        if ((!Peer.Stalled && !Peer.Direction.IsNearlyZero()) || FMath::Abs(Peer.Position.Z - Start.Z) > 10) continue;
        const FVector Gap = Peer.Position - Start;
        const double Width = FMath::Min(65., FMath::Max(FMath::Abs(Gap.X), FMath::Abs(Gap.Y)) - 1.);
        if (Width > 0)
            Avoid.Add(FBox::BuildAABB(FVector(Peer.Position.X,Peer.Position.Y,0), {Width, Width, 1}));
    }
    if (Avoid.Num() == Barriers.Num()) return false;
    for (int32 I = Route.Num()-1; I >= 0 && Route[I].Z <= 6.; --I)
    {
        if (!Street.Clear(Route[I], Route[I], Avoid)) continue;
        TArray<FVector> Leg;
        if (!Street.Route(Start, Route[I], Avoid, Leg) || Leg.IsEmpty() || Leg.Last().Equals(Route.Last(), .1))
            continue;
        Route.SetNum(I);
        Route.Append(Leg);
        return true;
    }
    return false;
}

// In a single-file passage one walker backs out first. Never sidestep on stairs or over a queued peer.
bool ResidentMakeWay(FVector Start, TArray<FVector> &Route, TConstArrayView<FResidentPeer> Peers,
                     TConstArrayView<FBox> Barriers, float WaitSeconds, const FStreetNavigation *Street)
{
    if (Route.IsEmpty() || FMath::Abs(Route.Last().Z - Start.Z) > 1.)
        return false;
    const FVector Forward = (Route.Last() - Start).GetSafeNormal2D();
    if (!Peers.ContainsByPredicate([&](const FResidentPeer &Other) {
        const FVector Gap = Other.Position - Start;
        const bool First = FMath::Abs(Gap.X) > FMath::Abs(Gap.Y) ? Gap.X > 0 : Gap.Y > 0;
        return WaitSeconds >= (First ? .65f : 1.5f) && FMath::Abs(Gap.Z) < 10 &&
            (Other.Direction | Forward) < -.7 && (Gap.GetSafeNormal2D() | Forward) > .7;
    }))
        return false;
    auto Clear = [&](FVector A, FVector B) {
        if (Peers.ContainsByPredicate([&](const FResidentPeer &Other) {
            return FMath::PointDistToSegmentSquared(Other.Position, A, B) + .01 <
                FMath::Min(64. * 64., FVector::DistSquared(Other.Position, A));
        }))
            return false;
        return ClearPassingLeg(A, B, Barriers, Street);
    };
    for (double Distance : {45., 90., 135.})
    {
        const FVector Back = Start - Forward * Distance;
        if (!Clear(Start, Back))
            break;
        for (double Side : {80., -80.})
        {
            const FVector Bay = Back + FVector(-Forward.Y, Forward.X, 0) * Side;
            if (!Clear(Back, Bay))
                continue;
            // Waypoints are popped from the end. Preserve every segment of the original route.
            Route.Append({Start, Back, Bay, Back});
            return true;
        }
    }
    return false;
}

void UResidentMotion::Express(float Delta, bool Moving)
{
    FaceTime = FMath::Fmod(FaceTime + Delta, 8.3f);
    const float Beat = FaceTime * (2.f * PI / 8.3f);
    const float Gesture = FMath::Sin(7.f * Beat);
    auto Ease = [Delta](float &Value, float GoalValue) {
        Value = FMath::FInterpConstantTo(Value, GoalValue, Delta, 4.f);
    };
    const bool Speaking = GazeRemaining>0 ? SpeakingToPlayer : Talking;
    Ease(Conversation, !Moving && (Speaking || Action == TEXT("phone")) ? 1.f : 0.f);
    Ease(Listening, !Moving && !Speaking && (GazeRemaining>0 || !FacePeer.IsEmpty()) ? 1.f : 0.f);
    Ease(Attention, !Moving && (Action == TEXT("read") || Action == TEXT("use_object")) ? 1.f : 0.f);
    Ease(Surprise, !Moving && Action == TEXT("surprised") ? 1.f : 0.f);
    Ease(Doubt, !Moving && Action == TEXT("think") ? 1.f : 0.f);
    Ease(Frown, Yielding || (!Moving && Action == TEXT("queue")) ? 1.f : 0.f);
    Ease(EyesClosed, !Moving && Action == TEXT("sleep") ? 1.f : 0.f);
    Ease(Joy, !Moving && (Action == TEXT("wave") || Action == TEXT("celebrate")) ? 1.f : 0.f);
    Nod = .014f * FMath::Sin(2.f * Beat) + .083f * Conversation * Gesture
        + .065f * Doubt - .105f * Surprise + .04f * Joy * Gesture
        - .11f * Attention - .12f * Listening * FMath::Square(FMath::Max(0.f, FMath::Cos(3.f * Beat)));
    Glance = .17f * Frown * FMath::Sin(2.f * Beat) + .05f * Listening * FMath::Sin(Beat)
        + .07f * Attention * FMath::Sin(4.f * Beat);
    // Ease into the pause between phrases without disturbing a hand planted on a prop.
    const float Free = (Moving || CafeCup.IsValid() || Action == TEXT("phone")) ? 0.f :
        (1.f - CounterReach) * (1.f - EyesClosed);
    const float Inhale = FMath::Sin(2.f * Beat + .15f * FMath::Sin(Beat));
    const float Shift = FMath::Sin(Beat) * (.018f + .015f * Frown) * (1.f - .5f * Seat);
    Breath = FMath::FInterpTo(Breath, Free * (.016f * Inhale - .04f * Listening - .028f * Conversation * Gesture), Delta, 6.f);
    Sway = FMath::FInterpTo(Sway, Free * Shift, Delta, 4.f);
    Glance += Free * .095f * FMath::SmoothStep(.69f, .94f, FMath::Sin(3.f * Beat)) *
        FMath::Cos(Beat) * (1.f - Attention);

    // Drink and phone already contain a right-hand grasp. Only add small pressure changes.
    float Both = .05f;
    if (Action == TEXT("carry") && (!Moving || UseUpper))
        Both = .52f;
    else if (!Moving && Action == TEXT("read"))
        Both = .23f;
    else if (!Moving && Action == TEXT("use_object"))
        Both = .29f + .19f * Gesture;
    // Open between phrases, keeping scripted prop grasps intact.
    if (Speaking && !Moving && !UseUpper && !CafeCup.IsValid() &&
        (Action == TEXT("talk") || Action == TEXT("idle")))
        Both += Conversation * .16f * FMath::SmoothStep(-.4f, .8f, Gesture);
    Ease(LeftGrip, Both);
    Ease(RightGrip, !Moving && (Action == TEXT("drink") || Action == TEXT("phone"))
        ? .012f * Gesture : Both);
    if (!HasExpressions)
        return;
    auto *Mesh = GetOwningComponent();
    const float Gap = FMath::Min(FMath::Abs(FaceTime - 3.4f), FMath::Abs(FaceTime - 7.9f));
    Mesh->SetMorphTarget(TEXT("Blink"), FMath::Max(EyesClosed, 1.f - FMath::SmoothStep(.015f, .12f, Gap)));
    Mesh->SetMorphTarget(TEXT("Surprise"), Surprise);
    Mesh->SetMorphTarget(TEXT("Doubt"), Doubt);
    Mesh->SetMorphTarget(TEXT("Frown"), Frown);
    Mesh->SetMorphTarget(TEXT("Smile"), FMath::Min(1.f, .16f + (.38f + .07f * Gesture) * Conversation
        + .78f * Joy + (.2f + .09f * Inhale) * Listening)
        * (1.f - Frown) * (1.f - Surprise) * (1.f - Doubt) * (1.f - EyesClosed));
    // Alternate stressed and short syllables, with quiet intervals for breathing and listening.
    const float Phrase = FMath::SmoothStep(-.55f, .15f, FMath::Cos(4.f * Beat + .5f * Gesture));
    const float Pulse = FMath::Sin(14.f * Beat + .58f * Gesture + .28f * FMath::Sin(11.f * Beat));
    const float Voice = Phrase * FMath::Square(Pulse) * (.73f + .23f * FMath::Cos(9.f * Beat));
    const float TargetMouth = .62f * Surprise + Conversation * Voice;
    Mouth = FMath::FInterpTo(Mouth, TargetMouth, Delta, TargetMouth > Mouth ? 21.f : 16.f);
    Mesh->SetMorphTarget(TEXT("Speak"), FMath::Clamp(Mouth, 0.f, 1.f));
}

static float ConversationLook(float ActorYaw, const FVector &Direction, bool Anchored)
{
    const float Turn = SeatedTurn(ActorYaw, Direction);
    const float Lead = FMath::DegreesToRadians(28.f);
    return Anchored ? Turn : FMath::Clamp(Turn, -Lead, Lead);
}

void UResidentMotion::Advance(AActor &Actor, float Delta, TConstArrayView<FResidentPeer> Peers)
{
    if (Delta <= 0 || (Paused && !Talking && FacePeer.IsEmpty()))
        return;
    const bool Moving = !Paused && !Route.IsEmpty();
    if (!Moving)
    {
        if (Yielding)
            UE_LOG(LogTemp, Display, TEXT("TW_YIELD id=%s waiting=0 seconds=%.2f wall_s=%.3f reason=route_end"),
                *Actor.Tags[0].ToString(), WaitDuration, FPlatformTime::Seconds()-WaitStarted);
        WaitDuration = 0;
        Yielding = false;
        PassingHold = YieldSeconds = 0;
        PassingPoint.Reset();
    }
    if (Upper)
    {
        const bool Active = UseUpper && ((Seated && Seat >= .99f && !Moving) ||
            (Action == TEXT("carry") && Moving && Seat <= .01f));
        UpperWeight = FMath::FInterpConstantTo(UpperWeight, Active ? 1.f : 0.f, Delta, 5.f);
        UpperTime = FMath::Fmod(UpperTime + Delta, Upper->GetPlayLength());
        if (!UseUpper && UpperWeight <= 0)
            Upper = nullptr;
    }
    // Refresh only while both actors can see each other. Never overwrite a snapshot's talk flag.
    GazeRemaining=Moving ? 0.f : FMath::Max(0.f,GazeRemaining-Delta);
    GazeWeight=FMath::FInterpConstantTo(GazeWeight,GazeRemaining>0 ? 1.f : 0.f,Delta,4.f);
    const bool Anchored = IsPoseAnchored();
    const float Look = GazeRemaining > 0
        ? ConversationLook(Actor.GetActorRotation().Yaw, PartnerDirection, Anchored) : 0.f;
    GazeTurn=FMath::FInterpTo(GazeTurn,Look,Delta,9.f);
    Express(Delta, Moving);
    Glance+=GazeTurn-GazeWeight*PeerTurn;
    const bool Rising = Seat > 0 && (Moving || !Seated);
    float Yaw = Facing;
    // Let RInterpConstantTo follow the shortest arc from the actual pose, even across +/-180.
    if (!Anchored && !Moving && GazeRemaining > 0 && PartnerDirection.SizeSquared2D() >= 1)
        Yaw = float(PartnerDirection.Rotation().Yaw) - 90.f;
    if (Rising || (Seated && !Moving))
    {
        if (Rising)
            Yaw = Actor.GetActorRotation().Yaw;
        Seat = FMath::Clamp(Seat + (Rising ? -Delta : Delta) / Sit->GetPlayLength(), 0.f, 1.f);
        Expected.Z = GroundZ - 32 * FMath::SmoothStep(0.f, 1.f, Seat);
        Pose(Sit, Seat * Sit->GetPlayLength(), Delta);
    }
    else if (Moving)
    {
        const FVector Offset = Route.Last() - Expected;
        const double Distance = Offset.Size();
        const double Cruise = Jogging ? 250. : 145.;
        const double Start = Current == Walk ? FMath::Lerp(.35, 1., double(Blend)) : .35;
        const double Stop = Route.Num() == 1 ? FMath::Clamp(Distance * 7., 45., Cruise) : Cruise;
        const double Speed = FMath::Min(Cruise * Start, Stop);
        if (Offset.SizeSquared2D() > 1)
            Yaw = Offset.Rotation().Yaw - 90;
        // Anticipate the corner with the body, never with the feet or the collision path.
        if (Route.Num() > 1 && Distance < 45. && Offset.SizeSquared2D() > 1)
        {
            const FVector Next = Route[Route.Num() - 2] - Route.Last();
            const double Bend = FMath::FindDeltaAngleDegrees(Offset.Rotation().Yaw, Next.Rotation().Yaw);
            if (Next.SizeSquared2D() > 1 && FMath::Abs(Bend) < 150.)
                Yaw += Bend * .4 * (1. - FMath::SmoothStep(0., 45., Distance));
        }
        // The imported rig faces +Y. One walk cycle covers 104 cm.
        const double Turn = FMath::Abs(FMath::FindDeltaAngleDegrees(Actor.GetActorRotation().Yaw, double(Yaw)));
        const double Step = FMath::Min(Distance, Speed * Delta * (1. - .74 * FMath::SmoothStep(28., 115., Turn)));
        PassingHold = FMath::Max(0.f, PassingHold - Delta);
        // Street Z is 0–3 cm, the first stair is at 17 cm. Mixed routes also carry indoor furniture.
        const auto *Street = Expected.Z <= 6. && Route.Last().Z <= 6. ? StreetNav : nullptr;
        const auto &Avoid = Street && !StreetBarriers.IsEmpty() ? StreetBarriers : Barriers;
        const FVector Move = PassingHold > 0 ? FVector::ZeroVector :
            ResidentStep(Expected, Route.Last(), Step, Peers, Avoid, Street);
        const bool Hold = Move.IsNearlyZero() && Distance > .01;
        YieldSeconds = Hold && PassingHold <= 0 ? YieldSeconds + Delta : 0;
        // A moving leader may stop after our first attempt. Retry at bounded intervals.
        if (Street && YieldSeconds >= .65f &&
            (YieldSeconds - Delta < .65f || FMath::FloorToInt(YieldSeconds - .65f) != FMath::FloorToInt(YieldSeconds - Delta - .65f)) &&
            DetourAroundGroup(Expected, Route, Peers, Avoid, *Street))
        {
            YieldSeconds = 0;
            UE_LOG(LogTemp, Display, TEXT("TW_AVOID id=%s leg=detour"), *Actor.Tags[0].ToString());
        }
        if (YieldSeconds >= .65f && ResidentMakeWay(Expected, Route, Peers, Avoid, YieldSeconds, Street))
        {
            PassingPoint = Route[Route.Num() - 2];
            UE_LOG(LogTemp, Display, TEXT("TW_AVOID id=%s leg=step_aside seconds=%.2f"),
                   *Actor.Tags[0].ToString(), YieldSeconds);
            YieldSeconds = 0;
        }
        if (Hold) WaitDuration += Delta;
        if (Hold != Yielding)
        {
            Yielding = Hold;
            const double Now = FPlatformTime::Seconds();
            if (Hold) WaitStarted = Now;
            UE_LOG(LogTemp, Display, TEXT("TW_YIELD id=%s waiting=%d seconds=%.2f wall_s=%.3f"),
                   *Actor.Tags[0].ToString(), Hold, WaitDuration, Now-WaitStarted);
            if (!Hold) WaitDuration = 0;
        }
        if (Move.Equals(Offset, .01))
        {
            Expected = Route.Pop();
            if (PassingPoint.IsSet() && Expected.Equals(PassingPoint.GetValue(), .01) && Route.Num() >= 3)
            {
                PassingHold = 1.2f;
                PassingPoint.Reset();
            }
        }
        else
            Expected += Move;
        auto *Clip = Hold && Wait ? Wait.Get() : Walk.Get();
        const float Phase = Current == Clip ? Time : 0.f;
        const float AdvanceBy = Hold ? Delta : float(Move.Size() / (Jogging ? 150. : 104.)) * Clip->GetPlayLength();
        Pose(Clip, FMath::Fmod(Phase + AdvanceBy, Clip->GetPlayLength()), Delta);
        if (Route.IsEmpty())
            UE_LOG(LogTemp, Display, TEXT("TW_ARRIVED id=%s position=%s"), *Actor.Tags[0].ToString(), *Expected.ToString());
    }
    else
    {
        float Phase = Current == Goal ? Time : 0.f;
        Pose(Goal, FMath::Fmod(Phase + Delta, Goal->GetPlayLength()), Delta);
    }
    Actor.SetActorLocationAndRotation(Expected, FMath::RInterpConstantTo(Actor.GetActorRotation(),
        FRotator(0,Yaw,0), Delta, BodyTurnRate(Actor.GetActorRotation().Yaw, Yaw, Moving, Seated)));
}

FString DescribeRouteFailure(FVector Start, FVector Goal, const TArray<FBox> &Obstacles)
{
    FString Details = FString::Printf(TEXT("start=%s goal=%s obstacles=%d"),
        *Start.ToString(), *Goal.ToString(), Obstacles.Num());
    for (const FBox &Box : Obstacles)
        if (Box.IsInsideOrOnXY(Start) || Box.IsInsideOrOnXY(Goal))
            return Details + FString::Printf(TEXT(" reason=%s bounds_min=%s bounds_max=%s"),
                Box.IsInsideOrOnXY(Start) ? TEXT("start_obstructed") : TEXT("goal_obstructed"),
                *Box.Min.ToString(), *Box.Max.ToString());
    return Details + TEXT(" reason=no_route");
}

// Shortest path over visible corners of expanded footprints. Last point is consumed first.
bool ResidentRoute(FVector Start, FVector End, const TArray<FBox> &Obstacles, TArray<FVector> &Route)
{
    Route.Reset();
    if (Start.Equals(End, 0.01))
        return true;
    auto Clear = [&](FVector A, FVector B) {
        A.Z = B.Z = 0;
        for (const auto &Box : Obstacles)
            if (FMath::LineBoxIntersection(Box, A, B, B - A))
                return false;
        return true;
    };
    if (Clear(Start, End))
    {
        Route.Add(End);
        return true;
    }
    TArray<FVector> Points = {Start, End};
    for (const auto &Box : Obstacles)
        for (double X : {Box.Min.X - 1, Box.Max.X + 1})
            for (double Y : {Box.Min.Y - 1, Box.Max.Y + 1})
                Points.Add(FVector(X,Y,End.Z));
    TArray<double> Costs;
    TArray<int32> Parent;
    Costs.Init(DBL_MAX, Points.Num());
    Parent.Init(-1, Points.Num());
    Costs[0] = 0;
    TBitArray<> Done(false, Points.Num());
    while (true)
    {
        int32 Best = -1;
        for (int32 I = 0; I < Points.Num(); ++I)
            if (!Done[I] && Costs[I] < (Best < 0 ? DBL_MAX : Costs[Best]))
                Best = I;
        if (Best < 0)
            return false;
        if (Best == 1)
            break;
        Done[Best] = true;
        for (int32 I = 1; I < Points.Num(); ++I)
        {
            double Cost = Costs[Best] + FVector::Dist(Points[Best], Points[I]);
            if (!Done[I] && Cost < Costs[I] && Clear(Points[Best], Points[I]))
            {
                Parent[I] = Best;
                Costs[I] = Cost;
            }
        }
    }
    for (int32 I = 1; I > 0; I = Parent[I])
        Route.Add(Points[I]);
    return true;
}

#if WITH_DEV_AUTOMATION_TESTS
IMPLEMENT_SIMPLE_AUTOMATION_TEST(FResidentStrideTest, "TrumanWorld.ResidentStride",
    EAutomationTestFlags::ClientContext | EAutomationTestFlags::EngineFilter)

bool FResidentStrideTest::RunTest(const FString &Parameters)
{
    FTownFootprints Road;
    Road.Road({0,0,0}, {360,0,0}, 264);
    FStreetNavigation Street;
    Street.Build(Road, {});
    TArray<FVector> Path = {{360,0,0}, {120,0,0}};
    const TArray<FResidentPeer> Group = {{{110,0,0}, FVector::ZeroVector}};
    TestTrue(TEXT("Rejoin beyond occupied corner"), DetourAroundGroup(FVector::ZeroVector, Path, Group, {}, Street));
    TestTrue(TEXT("Preserve final destination"), Path.Num() > 1 && Path[0].Equals(FVector(360,0,0)));
    FStrideSample Sample;
    Sample.Update(FVector::ZeroVector, .95f, 1, 1.f/60, false);
    Sample.Update(FVector(10,0,0), .05f, 1, 1.f/60, true);
    TestTrue(TEXT("Interpolate root at 60 Hz"), Sample.Offset().Equals(FVector(-5,0,0)));
    TestTrue(TEXT("Interpolate across stride wrap"), FMath::IsNearlyZero(FMath::Min(
        Sample.SampleTime(1), 1.f - Sample.SampleTime(1))));
    Sample.Update(FVector(10,0,0), .05f, 1, 1.f/60, true);
    TestTrue(TEXT("Catch up after two frames"), Sample.Offset().IsNearlyZero());
    Sample.Update(FVector(120,0,0), .4f, 1, 1.f/60, true);
    TestTrue(TEXT("Never blend a teleport"), Sample.Offset().IsNearlyZero());
    TestTrue(TEXT("Cup follows the whole lift instead of snapping at a quarter"),
        CupContact(0.f)==0.f && CupContact(.25f)<.25f && CupContact(.5f)==.5f && CupContact(1.f)==1.f);
    TestTrue(TEXT("Ease the final turn across the yaw seam"),
        BodyTurnRate(178.f,-178.f,false,false) < BodyTurnRate(0.f,90.f,false,false));
    TestEqual(TEXT("Do not slow a walking pivot"), BodyTurnRate(0.f,90.f,true,false), 360.f);
    TestTrue(TEXT("Head leads the standing body by at most 28 degrees"),
        FMath::IsNearlyEqual(ConversationLook(0.f,FVector(-100,0,0),false),FMath::DegreesToRadians(28.f)));
    TestTrue(TEXT("Relax the neck when the torso faces the partner"),
        FMath::IsNearlyZero(ConversationLook(90.f,FVector(-100,0,0),false)));
    TestTrue(TEXT("Seated gaze stays within a natural angle"),
        FMath::IsNearlyEqual(SeatedTurn(0.f,FVector(-100,0,0)),FMath::DegreesToRadians(52.f)));
    TestTrue(TEXT("No gaze through the back of a chair"),
        FMath::IsNearlyZero(SeatedTurn(0.f,FVector(0,-100,0))));
    TestTrue(TEXT("No tracking beyond conversation range"),
        FMath::IsNearlyZero(SeatedTurn(0.f,FVector(400,0,0))));
    return true;
}
#endif
