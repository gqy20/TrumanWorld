#include "ResidentMotion.h"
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
    UAnimSequence *Current = nullptr, *Previous = nullptr;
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

void UResidentMotion::Advance(AActor &Actor, float Delta)
{
    if (Delta <= 0 || (Paused && !Talking))
        return;
    const bool Moving = !Paused && !Route.IsEmpty();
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
        const double Speed = Route.Num() == 1 ? FMath::Clamp(Distance * 7., 45., 145.) : 145.;
        const double Step = FMath::Min(Distance, Speed * Delta);
        // The imported rig faces +Y. One walk cycle covers 104 cm.
        if (Offset.SizeSquared2D() > 1)
            Yaw = Offset.Rotation().Yaw - 90;
        if (Distance <= Step)
            Expected = Route.Pop();
        else
            Expected += Offset * (Step / Distance);
        float Phase = Current == Walk ? Time : 0.f;
        Pose(Walk, FMath::Fmod(Phase + float(Step / 104.) * Walk->GetPlayLength(), Walk->GetPlayLength()), Delta);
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
