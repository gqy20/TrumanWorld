#pragma once

#include "CoreMinimal.h"

// Outdoor geometry in world centimetres. Obstacles do not include pedestrian clearance.
struct FTownFootprints
{
    TArray<FBox> Obstacles;

    void Pave(FVector Center, FVector Size);
    void Road(FVector A, FVector B, double Width);
    bool OnPaving(FVector P) const;

private:
    struct FLane
    {
        FVector2D Start, Delta;
        double LengthSquared, RadiusSquared;
    };
    TArray<FLane> Lanes;
    TArray<FBox> Tiles;
};
