#pragma once

#include "CoreMinimal.h"

class AStaticMeshActor;
class UMaterialInterface;
class UStaticMesh;
class FJsonObject;
class AActor;

void InitTownWeather(AActor *Sun, TArray<FVector> &LightAnchors, const TSharedPtr<FJsonObject> &Scene);
void SetTownWeather(AActor *Sun, bool Overcast);

struct FTownExterior
{
    TFunctionRef<AStaticMeshActor *(UStaticMesh *, FVector, float)> Spawn;
    TMap<FString, UStaticMesh *> Meshes;

    bool Load(const TSharedPtr<FJsonObject> &Scene);
    AStaticMeshActor *Place(const TCHAR *Id, FVector Base, double Height, float Yaw, double MaxSpan);
    bool Module(const TCHAR *Id, FVector Base, FVector Dimensions, float Yaw);
    void Dress(UStaticMesh *Sphere, UMaterialInterface *Water);
};
