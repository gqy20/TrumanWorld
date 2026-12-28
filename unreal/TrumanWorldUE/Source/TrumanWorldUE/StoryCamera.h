#pragma once

#include "CoreMinimal.h"

namespace StoryCamera
{
inline const TMap<FString, FString>& EventNames()
{
    static const TMap<FString, FString> Names = {
        {TEXT("business"), TEXT("经营")}, {TEXT("issue"), TEXT("议事")},
        {TEXT("contract"), TEXT("契约")}, {TEXT("organization"), TEXT("组织")}, {TEXT("project"), TEXT("改造")},
        {TEXT("speech"), TEXT("发言")}, {TEXT("conversation_started"), TEXT("发起交谈")},
        {TEXT("conversation_joined"), TEXT("加入交谈")}, {TEXT("talk_rejected"), TEXT("交谈未成")},
        {TEXT("move"), TEXT("出发")}, {TEXT("move_arrived"), TEXT("抵达")},
        {TEXT("move_rejected"), TEXT("出行受阻")}, {TEXT("work"), TEXT("工作")},
        {TEXT("rest"), TEXT("休息")}, {TEXT("activity_started"), TEXT("开始活动")},
        {TEXT("activity_completed"), TEXT("完成活动")}};
    return Names;
}

inline bool KeepSubject(double Elapsed, int32 CurrentRank, int32 NextRank)
{
    // A new conversation or prop can interrupt a routine shot immediately.
    return Elapsed < 2.5 && CurrentRank >= 0 && NextRank < 8 && (CurrentRank >= 4 || NextRank < 4);
}

inline bool SameThread(const FString& Expected, const FString& Link)
{
    return !Expected.IsEmpty() && Expected.Equals(Link, ESearchCase::CaseSensitive);
}

// Incremental quadratic ease-out on the fixed director clock, including interrupted moves.
inline float TransitionStep(int32 Remaining)
{
    return 1.f - FMath::Square(1.f - 1.f / FMath::Max(1, Remaining));
}

inline bool CanBlendToSubject(const FVector& Eye, const FVector& Forward, const FVector& Subject)
{
    return (Forward | (Subject - Eye).GetSafeNormal()) > .96;
}

inline bool FacesOverlap(const FVector& Eye, const FVector& A, const FVector& B)
{
    const FVector Near = FVector::DistSquared(Eye,A) < FVector::DistSquared(Eye,B) ? A : B;
    const FVector Far = Near == A ? B : A;
    return FMath::PointDistToSegmentSquared(Near, Eye, Far) < 42. * 42.;
}

inline bool BlocksSubject(const FBox& Bounds, const FVector& Eye, const FVector& Subject)
{
    return !Bounds.IsInsideOrOn(Subject) &&
           FMath::LineBoxIntersection(Bounds, Eye, Subject, Subject - Eye);
}
}
