#pragma once

#include "CoreMinimal.h"

class AStaticMeshActor;
class UMaterialInterface;
class UStaticMesh;
class FJsonObject;
class AActor;
struct FTownFootprints;

void InitTownWeather(AActor *Sun, TArray<FVector> &LightAnchors, const TSharedPtr<FJsonObject> &Scene,
                     FTownFootprints &Streets);
void SetTownWeather(AActor *Sun, bool Overcast, bool Raining);

// West-facing backlots front a shared promenade beyond the easternmost junction.
struct FRearStreet
{
    double X = 0;
    double Start = 0;
    double End = 0;
    FVector Junction = FVector::ZeroVector;

    bool Plan(const TSet<FVector> &Junctions, const TArray<double> &Frontages);
    double LotCenter(double Depth) const { return X + 102. + Depth * .5; }
};

struct FTownExterior
{
    TFunctionRef<AStaticMeshActor *(UStaticMesh *, FVector, float)> Spawn;
    FTownFootprints &Streets;
    TMap<FString, UStaticMesh *> Meshes;

    bool Load(const TSharedPtr<FJsonObject> &Scene);
    AStaticMeshActor *Movable(const TCHAR *Id, FVector Base, double Height, float Yaw, double MaxSpan);
    AStaticMeshActor *Place(const TCHAR *Id, FVector Base, double Height, float Yaw, double MaxSpan);
    bool Module(const TCHAR *Id, FVector Base, FVector Dimensions, float Yaw);
    void Dress(UStaticMesh *Sphere, UMaterialInterface *Water, bool DynamicLots);
};
