#include "SandboxGameMode.h"
#include "Animation/AnimSequence.h"
#include "Animation/SkeletalMeshActor.h"
#include "Camera/CameraActor.h"
#include "Components/SkeletalMeshComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/DirectionalLight.h"
#include "Components/DirectionalLightComponent.h"
#include "Engine/SkeletalMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/World.h"
#include "Json.h"
#if WITH_EDITOR
#include "AssetCompilingManager.h"
#endif
#include "Materials/MaterialInterface.h"

DEFINE_LOG_CATEGORY_STATIC(LogTrumanSnapshot, Log, All);

namespace
{
using FRow = TSharedPtr<FJsonObject>;

bool ReadPoint(const FRow &Row, const TCHAR *Key, FVector &Point)
{
    const TArray<TSharedPtr<FJsonValue>> *V = nullptr;
    return Row->TryGetArrayField(Key, V) && V->Num() == 3 && (*V)[0]->TryGetNumber(Point.X) &&
           (*V)[1]->TryGetNumber(Point.Y) && (*V)[2]->TryGetNumber(Point.Z) && !Point.ContainsNaN();
}

template <typename T> T *GeneratedAsset(const FString &Path, const TCHAR *Folder)
{
    if (!Path.StartsWith(FString(TEXT("/Game/Generated/Automation/")) + Folder) ||
        Path.Contains(TEXT("..")))
        return nullptr;
    return LoadObject<T>(nullptr, *Path);
}
} // namespace

bool ASandboxGameMode::LoadSnapshot()
{
    FString File;
    FRow Data;
    const FString Path = FPaths::ProjectSavedDir() / TEXT("Automation/scene.json");
    if (!FFileHelper::LoadFileToString(File, *Path) ||
        !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(File), Data) || !Data.IsValid())
        return false;
    const TArray<TSharedPtr<FJsonValue>> *Items;
    const TArray<TSharedPtr<FJsonValue>> *Roads;
    if (!Data->TryGetArrayField(TEXT("items"), Items) || !Data->TryGetArrayField(TEXT("roads"), Roads) ||
        Items->IsEmpty() || Items->Num() > 512 || Roads->Num() > 2048)
        return false;
    const int32 Tick = Data->GetIntegerField(TEXT("tick"));
    UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_SNAPSHOT_BEGIN run=%s tick=%d map=%s"),
           *Data->GetStringField(TEXT("run")), Tick, *Data->GetStringField(TEXT("map_id")));
    UWorld *World = GetWorld();
    auto *Cube = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cube.Cube"));
    auto *Ground = GeneratedAsset<UMaterialInterface>(
        TEXT("/Game/Generated/Automation/MI_ground.MI_ground"), TEXT("MI_"));
    auto *Road = GeneratedAsset<UMaterialInterface>(TEXT("/Game/Generated/Automation/MI_road.MI_road"),
                                                    TEXT("MI_"));
    if (!Cube || !Road || !Ground)
        return false;
    auto SpawnMesh = [World](UStaticMesh *Mesh, FVector Pos, float Yaw) {
        auto *Actor = World->SpawnActor<AStaticMeshActor>(Pos, FRotator(0, Yaw, 0));
        auto *Component = Actor->GetStaticMeshComponent();
        Component->SetMobility(EComponentMobility::Movable);
        Component->SetStaticMesh(Mesh);
        Component->SetCollisionEnabled(ECollisionEnabled::NoCollision);
        return Actor;
    };
    auto *Floor = SpawnMesh(Cube, FVector(300, 0, -10), 0);
    Floor->SetActorScale3D(FVector(33, 46, 0.2));
    Floor->GetStaticMeshComponent()->SetMaterial(0, Ground);
    for (const auto &Value : *Roads)
    {
        auto Row = Value->AsObject();
        FVector A, B;
        if (!Row || !ReadPoint(Row, TEXT("start"), A) || !ReadPoint(Row, TEXT("end"), B))
            return false;
        auto *Strip = SpawnMesh(Cube, (A + B) * 0.5, (B - A).Rotation().Yaw);
        Strip->SetActorScale3D(FVector((B - A).Size() / 100 + 1, 1.6, 0.01));
        Strip->GetStaticMeshComponent()->SetMaterial(0, Road);
    }
    int32 Agents = 0;
    for (const auto &Value : *Items)
    {
        auto Row = Value->AsObject();
        FVector Pos;
        if (!Row || !ReadPoint(Row, TEXT("position"), Pos))
            return false;
        FString Id = Row->GetStringField(TEXT("id"));
        FString MeshPath = Row->GetStringField(TEXT("mesh"));
        FString Kind = Row->GetStringField(TEXT("kind"));
        UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_ENTITY tick=%d id=%s kind=%s logical_cm=%s mesh=%s"),
               Tick, *Id, *Kind, *Pos.ToString(), *MeshPath);
        AActor *Actor = nullptr;
        if (Kind == TEXT("place"))
        {
            auto *Mesh = GeneratedAsset<UStaticMesh>(MeshPath, TEXT("Models/"));
            if (!Mesh)
                return false;
            const FBox Box = Mesh->GetBoundingBox();
            if (Box.GetSize().Z <= 0)
                return false;
            const double Scale = 320.0 / Box.GetSize().Z;
            // 剖面展示：建筑向入口背面退让，避免遮挡初始在室内的居民。
            Pos.X += 215;
            Pos -= FRotator(0, 90, 0).RotateVector(
                       FVector(Box.GetCenter().X, Box.GetCenter().Y, Box.Min.Z)) *
                   Scale;
            Actor = SpawnMesh(Mesh, Pos, 90);
            UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_MATERIAL id=%s material=%s"), *Id,
                   *GetNameSafe(Mesh->GetMaterial(0)));
            Actor->SetActorScale3D(FVector(Scale));
        }
        else if (Kind == TEXT("agent"))
        {
            auto *Mesh = GeneratedAsset<USkeletalMesh>(MeshPath, TEXT("Characters/"));
            auto *Clip =
                GeneratedAsset<UAnimSequence>(Row->GetStringField(TEXT("clip")), TEXT("Characters/"));
            if (!Mesh || !Clip || Mesh->GetSkeleton() != Clip->GetSkeleton())
                return false;
            Pos.Y += Row->GetNumberField(TEXT("offset"));
            auto *Avatar = World->SpawnActor<ASkeletalMeshActor>(
                Pos, FRotator(0, Row->GetNumberField(TEXT("yaw")), 0));
            auto *Component = Avatar->GetSkeletalMeshComponent();
            Component->SetSkeletalMeshAsset(Mesh);
            Component->PlayAnimation(Clip, true);
            if (Row->GetBoolField(TEXT("paused")))
                Component->Stop();
            UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_POSE tick=%d id=%s clip=%s playing=%d"), Tick,
                   *Id, *Clip->GetName(), Component->IsPlaying());
            Actor = Avatar;
            ++Agents;
        }
        if (!Actor)
            return false;
        Actor->Tags.Add(FName(*Id));
        UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_PRESENT id=%s actual_cm=%s"), *Id,
               *Actor->GetActorLocation().ToString());
    }
#if WITH_EDITOR
    // 动态加载的网格未经过地图预加载，首帧截图前必须等待着色器就绪。
    FAssetCompilingManager::Get().FinishAllCompilation();
#endif
    auto *Sun = World->SpawnActor<ADirectionalLight>(FVector(0, 0, 1800), FRotator(-55, 25, 0));
    Sun->GetLightComponent()->SetMobility(EComponentMobility::Movable);
    Sun->GetLightComponent()->SetCastShadows(false);
    Sun->GetLightComponent()->SetIntensity(4.f);
    auto *Camera = World->SpawnActor<ACameraActor>(FVector(-1900, 0, 2450), FRotator(-45, 0, 0));
    Camera->Tags.Add(TEXT("sandbox_camera"));
    UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_SNAPSHOT_READY tick=%d agents=%d places=%d roads=%d"),
           Tick, Agents, Items->Num() - Agents, Roads->Num());
    return true;
}
