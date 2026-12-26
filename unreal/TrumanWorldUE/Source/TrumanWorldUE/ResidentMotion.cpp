#include "ResidentMotion.h"
#include "BoneContainer.h"
#include "ReferenceSkeleton.h"
#include "Animation/AnimInstanceProxy.h"
#include "Animation/AnimationPoseData.h"
#include "Animation/AnimSequence.h"
#include "AnimationRuntime.h"
#include "Components/SkeletalMeshComponent.h"
#include "GameFramework/Actor.h"

namespace
{
struct FResidentProxy : FAnimInstanceProxy
{
    using FAnimInstanceProxy::FAnimInstanceProxy;
    UAnimSequence *Current = nullptr, *Previous = nullptr, *Upper = nullptr;
    float UpperTime = 0, UpperWeight = 0;
    float Time = 0, PreviousTime = 0, Blend = 1;

    void PreUpdate(UAnimInstance *Instance, float Delta) override
    {
        FAnimInstanceProxy::PreUpdate(Instance, Delta);
        auto *Motion = CastChecked<UResidentMotion>(Instance);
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
        return true;
    }
};
}

FAnimInstanceProxy *UResidentMotion::CreateAnimInstanceProxy() { return new FResidentProxy(this); }
void UResidentMotion::DestroyAnimInstanceProxy(FAnimInstanceProxy *Proxy) { delete static_cast<FResidentProxy *>(Proxy); }

void UResidentMotion::Pose(UAnimSequence *Clip, float Seconds, float Delta)
{
    if (Current != Clip)
    {
        Previous = Current;
        PreviousTime = Time;
        Current = Clip;
        Blend = Previous ? 0.f : 1.f;
        UE_LOG(LogTemp, Display, TEXT("TW_MOTION id=%s from=%s to=%s"),
               *GetOwningActor()->Tags[0].ToString(), *GetNameSafe(Previous), *GetNameSafe(Current));
    }
    Blend = FMath::Min(1.f, Blend + Delta / 0.2f);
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
    if (HasExpressions)
    {
        FaceTime = FMath::Fmod(FaceTime + Delta, 8.3f);
        const float Gap = FMath::Min(FMath::Abs(FaceTime - 3.4f), FMath::Abs(FaceTime - 7.9f));
        Conversation = FMath::FInterpConstantTo(Conversation, Talking && !Moving ? 1.f : 0.f, Delta, 5.f);
        auto *Mesh = GetOwningComponent();
        Mesh->SetMorphTarget(TEXT("Blink"), 1.f - FMath::SmoothStep(0.015f, 0.12f, Gap));
        auto Expression = [&](const TCHAR *Name, float &Value, bool Active) {
            Value = FMath::FInterpConstantTo(Value, Active && !Moving ? 1.f : 0.f, Delta, 4.f);
            Mesh->SetMorphTarget(Name, Value);
        };
        Expression(TEXT("Surprise"), Surprise, Action == TEXT("surprised"));
        Expression(TEXT("Doubt"), Doubt, Action == TEXT("think"));
        Expression(TEXT("Frown"), Frown, Action == TEXT("queue"));
        Mesh->SetMorphTarget(TEXT("Smile"), (0.18f + 0.48f * Conversation) * (1.f-Frown) * (1.f-Surprise));
        const float Beat = FaceTime * (2.f * PI / 8.3f);
        Mesh->SetMorphTarget(TEXT("Speak"), Conversation * FMath::Square(FMath::Sin(13.f*Beat))
            * FMath::SmoothStep(-1.f, 0.1f, FMath::Cos(5.f*Beat)));
    }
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
