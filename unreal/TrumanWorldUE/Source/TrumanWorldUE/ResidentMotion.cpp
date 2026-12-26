#include "ResidentMotion.h"
#include "BoneContainer.h"
#include "ReferenceSkeleton.h"
#include "Animation/AnimInstanceProxy.h"
#include "Animation/AnimationPoseData.h"
#include "Animation/AnimSequence.h"
#include "AnimationRuntime.h"
#include "Components/SkeletalMeshComponent.h"
#include "Engine/SkeletalMesh.h"
#include "GameFramework/Actor.h"

namespace
{
struct FResidentProxy : FAnimInstanceProxy
{
    using FAnimInstanceProxy::FAnimInstanceProxy;
    UAnimSequence *Current = nullptr, *Previous = nullptr, *Upper = nullptr;
    float UpperTime = 0, UpperWeight = 0;
    float Time = 0, PreviousTime = 0, Blend = 1;
    struct FJoint
    {
        int32 Index;
        FVector Axis;
        float Weight;
        bool Right;
    };
    TArray<FJoint> Fingers;
    TWeakObjectPtr<USkeletalMesh> Rig;
    int32 HeadIndex = INDEX_NONE;
    FVector HeadAxis = FVector::ForwardVector;
    float GripR = 0, GripL = 0, HeadNod = 0;

    void BindJoints(USkeletalMesh *Mesh)
    {
        Rig = Mesh;
        Fingers.Reset();
        const auto &Ref = Mesh->GetRefSkeleton();
        HeadIndex = Ref.FindBoneIndex(TEXT("head"));
        if (HeadIndex != INDEX_NONE)
            HeadAxis = FAnimationRuntime::GetComponentSpaceTransformRefPose(Ref, HeadIndex)
                .GetRotation().UnrotateVector(FVector::ForwardVector);
        for (bool Right : {false, true})
            for (const TCHAR *Digit : {TEXT("index"), TEXT("middle"), TEXT("ring"), TEXT("pinky"), TEXT("thumb")})
                for (int32 N = 1; N <= 3; ++N)
                {
                    const FString Name = FString::Printf(TEXT("%s_0%d_%s"), Digit, N, Right ? TEXT("r") : TEXT("l"));
                    const int32 Index = Ref.FindBoneIndex(FName(*Name));
                    if (Index == INDEX_NONE)
                        continue;
                    // Convert the palm curl axis through each imported joint's own rest orientation.
                    const FTransform Rest = FAnimationRuntime::GetComponentSpaceTransformRefPose(Ref, Index);
                    const FVector Axis = Rest.GetRotation().UnrotateVector(FVector::RightVector);
                    const bool Thumb = FCString::Strcmp(Digit, TEXT("thumb")) == 0;
                    const float Weight = Thumb ? -.35f : (N == 1 ? .55f : N == 2 ? 1.f : .73f);
                    Fingers.Add(FJoint{Index, Axis, Weight * (Rest.GetLocation().X < 0 ? -1.f : 1.f), Right});
                }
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
        GripR = Motion->RightGrip;
        GripL = Motion->LeftGrip;
        HeadNod = Motion->Nod;
        Current = Motion->Current;
        Previous = Motion->Previous;
        Time = Motion->Time;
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
            int32 Spine = Ref.FindBoneIndex(TEXT("spine_01"));
            if (Spine == INDEX_NONE)
                Spine = Ref.FindBoneIndex(TEXT("spine"));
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
        if (HeadIndex != INDEX_NONE)
            Rotate(HeadIndex, HeadAxis, HeadNod);
        for (const auto &Joint : Fingers)
            Rotate(Joint.Index, Joint.Axis, Joint.Weight * (Joint.Right ? GripR : GripL));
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

void UResidentMotion::Pose(UAnimSequence *Clip, float Seconds, float Delta)
{
    if (Current != Clip)
    {
        Previous = Current;
        PreviousTime = Time;
        Current = Clip;
        Blend = Previous ? 0.f : 1.f;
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

FVector ResidentStep(FVector Start, FVector Goal, double Step, TConstArrayView<FResidentPeer> Peers,
                     TConstArrayView<FBox> Barriers)
{
    const FVector Direct = (Goal - Start).GetSafeNormal() * Step;
    const FVector Forward = Direct.GetSafeNormal2D();
    const FVector Right(-Forward.Y, Forward.X, 0.);
    double Bias = 0;
    for (const auto &Peer : Peers)
    {
        const FVector Diff = Peer.Position - Start;
        const double Ahead = Diff | Forward, Lateral = Diff | Right;
        if (Ahead <= 0 || Ahead > 110 || FMath::Abs(Lateral) >= 64 || FMath::Abs(Diff.Z) > 120)
            continue;
        // A following resident queues rather than overtaking in a doorway.
        if ((Peer.Direction | Forward) > .7 ||
            (Peer.Direction.IsNearlyZero() && FVector::Dist2D(Peer.Position, Goal) < 64))
        {
            if (Ahead < 65 + Step)
                return FVector::ZeroVector;
            continue;
        }
        Bias = Lateral > 4 ? -1 : 1;
    }
    if (Bias == 0)
        return Direct;
    for (double Angle : {43., 72., 90., -43., -72., -90.})
    {
        const FVector Move = Direct.RotateAngleAxis(Angle * Bias, FVector::UpVector);
        const FVector Next = Start + Move;
        const bool Crowded = Peers.ContainsByPredicate([&](const FResidentPeer &Peer) {
            return FMath::Abs(Peer.Position.Z - Next.Z) < 120 &&
                FVector::DistSquared2D(Next, Peer.Position) + .01 <
                    FMath::Min(64. * 64., FVector::DistSquared2D(Start, Peer.Position));
        });
        if (Crowded)
            continue;
        FVector A(Start.X, Start.Y, 0), B(Next.X, Next.Y, 0), C(Goal.X, Goal.Y, 0);
        if (!Barriers.ContainsByPredicate([&](const FBox &Box) {
            return FMath::LineBoxIntersection(Box, A, B, B - A) ||
                   FMath::LineBoxIntersection(Box, B, C, C - B);
        }))
            return Move;
    }
    return FVector::ZeroVector;
}

void UResidentMotion::Express(float Delta, bool Moving)
{
    FaceTime = FMath::Fmod(FaceTime + Delta, 8.3f);
    const float Beat = FaceTime * (2.f * PI / 8.3f);
    const float Gesture = FMath::Sin(7.f * Beat);
    auto Ease = [Delta](float &Value, float GoalValue) {
        Value = FMath::FInterpConstantTo(Value, GoalValue, Delta, 4.f);
    };
    Ease(Conversation, !Moving && (Talking || Action == TEXT("phone")) ? 1.f : 0.f);
    Ease(Surprise, !Moving && Action == TEXT("surprised") ? 1.f : 0.f);
    Ease(Doubt, !Moving && Action == TEXT("think") ? 1.f : 0.f);
    Ease(Frown, Yielding || (!Moving && Action == TEXT("queue")) ? 1.f : 0.f);
    Ease(EyesClosed, !Moving && Action == TEXT("sleep") ? 1.f : 0.f);
    Ease(Joy, !Moving && (Action == TEXT("wave") || Action == TEXT("celebrate")) ? 1.f : 0.f);
    Nod = .014f * FMath::Sin(2.f * Beat) + .083f * Conversation * Gesture
        + .065f * Doubt - .105f * Surprise + .04f * Joy * Gesture;

    // Drink and phone already contain a right-hand grasp. Only add small pressure changes.
    float Both = .05f;
    if (!Moving && Action == TEXT("carry"))
        Both = .52f;
    else if (!Moving && Action == TEXT("read"))
        Both = .23f;
    else if (!Moving && Action == TEXT("use_object"))
        Both = .29f + .19f * Gesture;
    Ease(LeftGrip, Both);
    Ease(RightGrip, !Moving && (Action == TEXT("drink") || Action == TEXT("phone"))
        ? .045f + .035f * Gesture : Both);
    if (!HasExpressions)
        return;
    auto *Mesh = GetOwningComponent();
    const float Gap = FMath::Min(FMath::Abs(FaceTime - 3.4f), FMath::Abs(FaceTime - 7.9f));
    Mesh->SetMorphTarget(TEXT("Blink"), FMath::Max(EyesClosed, 1.f - FMath::SmoothStep(.015f, .12f, Gap)));
    Mesh->SetMorphTarget(TEXT("Surprise"), Surprise);
    Mesh->SetMorphTarget(TEXT("Doubt"), Doubt);
    Mesh->SetMorphTarget(TEXT("Frown"), Frown);
    Mesh->SetMorphTarget(TEXT("Smile"), (.16f + .45f * Conversation + .78f * Joy)
        * (1.f - Frown) * (1.f - Surprise) * (1.f - Doubt));
    const float Voice = FMath::Square(FMath::Sin(13.f * Beat + .65f * Gesture))
        * FMath::SmoothStep(-1.f, .1f, FMath::Cos(5.f * Beat));
    Mesh->SetMorphTarget(TEXT("Speak"), .75f * Surprise + Conversation * Voice);
}

void UResidentMotion::Advance(AActor &Actor, float Delta, TConstArrayView<FResidentPeer> Peers)
{
    if (Delta <= 0 || (Paused && !Talking && FacePeer.IsEmpty()))
        return;
    const bool Moving = !Paused && !Route.IsEmpty();
    if (Upper)
    {
        const bool Active = UseUpper && Seated && Seat >= .99f && !Moving;
        UpperWeight = FMath::FInterpConstantTo(UpperWeight, Active ? 1.f : 0.f, Delta, 5.f);
        UpperTime = FMath::Fmod(UpperTime + Delta, Upper->GetPlayLength());
        if (!UseUpper && UpperWeight <= 0)
            Upper = nullptr;
    }
    Express(Delta, Moving);
    const bool Rising = Seat > 0 && (Moving || !Seated);
    float Yaw = Facing;
    if (Rising || (Seated && !Moving))
    {
        if (Rising)
            Yaw = Actor.GetActorRotation().Yaw;
        Seat = FMath::Clamp(Seat + (Rising ? -Delta : Delta) / Sit->GetPlayLength(), 0.f, 1.f);
        Expected.Z = 3 - 32 * FMath::SmoothStep(0.f, 1.f, Seat);
        Pose(Sit, Seat * Sit->GetPlayLength(), Delta);
    }
    else if (Moving)
    {
        const FVector Offset = Route.Last() - Expected;
        const double Distance = Offset.Size();
        const double Cruise = Jogging ? 250. : 145.;
        const double Speed = Route.Num() == 1 ? FMath::Clamp(Distance * 7., 45., Cruise) : Cruise;
        const double Step = FMath::Min(Distance, Speed * Delta);
        // The imported rig faces +Y. One walk cycle covers 104 cm.
        if (Offset.SizeSquared2D() > 1)
            Yaw = Offset.Rotation().Yaw - 90;
        const FVector Move = ResidentStep(Expected, Route.Last(), Step, Peers, Barriers);
        const bool Hold = Move.IsNearlyZero() && Distance > .01;
        if (Hold != Yielding)
        {
            Yielding = Hold;
            UE_LOG(LogTemp, Display, TEXT("TW_YIELD id=%s waiting=%d"), *Actor.Tags[0].ToString(), Hold);
        }
        if (Move.Equals(Offset, .01))
            Expected = Route.Pop();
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
        FRotator(0,Yaw,0), Delta, 360));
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
