#pragma once

#include "CoreMinimal.h"

class AActor;
class ASkeletalMeshActor;
class UAudioComponent;
class UInstancedStaticMeshComponent;

struct FTownAtmosphere
{
    void Init(AActor *Sun);
    void Step(AActor *Sun, const TMap<FString, TWeakObjectPtr<ASkeletalMeshActor>> &Residents,
              bool Rain, bool Inside, bool Paused);
    void ToggleMute();

private:
    struct FStride
    {
        FVector Last = FVector::ZeroVector;
        double Distance = 0;
        bool Held = false;
    };
    TWeakObjectPtr<UInstancedStaticMeshComponent> Shower;
    TArray<FVector> Seeds;
    TArray<FTransform> Streaks;
    TWeakObjectPtr<UAudioComponent> Surf, Roof;
    struct FVoice
    {
        TWeakObjectPtr<UAudioComponent> Source;
        double Until = 0;
    };
    FVoice Actions[4];
    TMap<FString, FStride> Strides;
    FRandomStream Noise{413};
    float Low = 0, Swell = 0;
    bool Muted = false;
};
