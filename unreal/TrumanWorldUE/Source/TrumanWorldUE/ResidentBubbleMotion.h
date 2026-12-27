#pragma once

#include "CoreMinimal.h"

struct FResidentBubbleMotion
{
    TArray<FString> Lines;
    FString Pager;
    float Opacity = 0.f;
    float OffsetY = 6.f;

    void Reset() { *this = FResidentBubbleMotion(); }

    bool Update(double Now, const TArray<FString>& Page, const FString& Counter)
    {
        const bool Showing = !Page.IsEmpty();
        if (!Showing && Lines.IsEmpty())
            return false;

        // Finish a skipped transition before reversing it, even after a camera cut.
        const float T = Lines.IsEmpty() ? 0.f : FMath::SmoothStep(0.f, Entering ? .20f : .16f, float(Now - Start));
        Opacity = FMath::Lerp(FromOpacity, Entering ? 1.f : 0.f, T);
        OffsetY = FMath::Lerp(FromY, Entering ? 0.f : -6.f, T);
        if (!Entering && T >= 1.f)
            Reset();
        if (Entering != Showing)
        {
            Entering = Showing;
            Start = Now;
            FromOpacity = Opacity;
            FromY = OffsetY;
        }
        if (Showing && (Lines != Page || Pager != Counter))
        {
            Lines = Page;
            Pager = Counter;
        }
        if (!Showing && Opacity <= 0.f)
            Reset();
        return !Lines.IsEmpty();
    }

private:
    bool Entering = false;
    double Start = 0;
    float FromOpacity = 0.f;
    float FromY = 6.f;
};
