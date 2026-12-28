#pragma once

#include "CoreMinimal.h"

struct FTownFootprints;

// One grid per world. Static clearance is baked once; furniture can change on every snapshot.
struct FStreetNavigation
{
    bool Build(const FTownFootprints &Ground, TConstArrayView<FBox> Buildings);
    bool IsReady() const { return !Connected.IsEmpty(); }
    FVector Project(FVector Point) const;
    bool Clear(FVector A, FVector B, TConstArrayView<FBox> Barriers) const;
    bool Route(FVector Start, FVector Goal, TConstArrayView<FBox> Barriers, TArray<FVector> &Path) const;

private:
    TBitArray<> Walkable;
    TArray<int32> Connected;
};
