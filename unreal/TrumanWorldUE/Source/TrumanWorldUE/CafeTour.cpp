#include "SandboxGameMode.h"
#include "Camera/CameraActor.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Containers/Ticker.h"
#include "DynamicRHI.h"
#include "Engine/StaticMeshActor.h"
#include "UnrealClient.h"
#include "Engine/World.h"
#include "Engine/GameEngine.h"
#include "Slate/SceneViewport.h"
#include "EngineUtils.h"
#include "Materials/MaterialInterface.h"
#include "Misc/FileHelper.h"
#include "RHIStats.h"

DEFINE_LOG_CATEGORY_STATIC(LogCafeTour, Log, All);

namespace
{
void BatchFurniture(UWorld *World)
{
    TMap<TPair<UStaticMesh *, UMaterialInterface *>, TArray<AStaticMeshActor *>> Groups;
    for (TActorIterator<AStaticMeshActor> It(World); It; ++It)
    {
        auto *C = It->GetStaticMeshComponent();
        if (C->GetStaticMesh() && C->GetNumMaterials() == 1)
            Groups.FindOrAdd({C->GetStaticMesh(), C->GetMaterial(0)}).Add(*It);
    }
    int32 Instances = 0, Batches = 0;
    for (auto &Pair : Groups)
    {
        if (Pair.Value.Num() < 2)
            continue;
        auto *Owner = World->SpawnActor<AActor>();
        auto *Batch = NewObject<UInstancedStaticMeshComponent>(Owner);
        Owner->SetRootComponent(Batch);
        Batch->SetMobility(EComponentMobility::Static);
        Batch->SetStaticMesh(Pair.Key.Key);
        Batch->SetMaterial(0, Pair.Key.Value);
        Batch->SetCollisionEnabled(ECollisionEnabled::NoCollision);
        for (AStaticMeshActor *Actor : Pair.Value)
        {
            Batch->AddInstance(Actor->GetActorTransform());
            Actor->Destroy();
        }
        Batch->RegisterComponent();
        Instances += Batch->GetInstanceCount();
        ++Batches;
    }
    UE_LOG(LogCafeTour, Display, TEXT("TW_ISM instances=%d batches=%d"), Instances, Batches);
}
}

void ASandboxGameMode::StartTour(ACameraActor *Camera)
{
    const bool Fixed = FParse::Param(FCommandLine::Get(), TEXT("TWSnapshot"));
    const bool Lean = FParse::Param(FCommandLine::Get(), TEXT("TWLean"));
    const FString Dir = EvidenceDir();
    if (Dir.IsEmpty())
    {
        FGenericPlatformMisc::RequestExitWithStatus(false, 1);
        return;
    }
    if (Lean)
        BatchFurniture(GetWorld());
    const FVector Start = Camera->GetActorLocation();
    const FRotator Rotation = Camera->GetActorRotation();
    const FString File = Dir / (Lean ? (FParse::Param(FCommandLine::Get(), TEXT("TWMips")) ?
        TEXT("lean.csv") : TEXT("ism.csv")) : TEXT("baseline.csv"));
    FTSTicker::GetCoreTicker().AddTicker(FTickerDelegate::CreateWeakLambda(this,
        [Camera, Start, Rotation, File, Fixed, Frame = Fixed ? -240 : -120, Last = 0.0,
         Csv = FString(TEXT("frame,ms,gpu_ms,draws,primitives,texture_mib\n"))](float) mutable
        {
            const double Now = FPlatformTime::Seconds();
            if (Frame >= 360)
            {
#if UE_BUILD_SHIPPING
                // The offscreen viewport can still be 0x0 in StartPlay.
                const auto* Game = Cast<UGameEngine>(GEngine);
                const FIntPoint Size = Game && Game->SceneViewport ? Game->SceneViewport->GetSizeXY() : FIntPoint::ZeroValue;
                const FString Device = FString::Printf(TEXT("%s\n%s\n%s\n%dx%d"),
                    GDynamicRHI ? GDynamicRHI->GetName() : TEXT(""), *GRHIAdapterName,
                    *GRHIAdapterUserDriverVersion, Size.X, Size.Y);
                const bool Saved = FFileHelper::SaveStringToFile(Device, *(FPaths::GetPath(File) / TEXT("gpu.txt")),
                    FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM);
                FGenericPlatformMisc::RequestExitWithStatus(false, Saved ? 0 : 1);
                return false;
#else
                if (Fixed)
                {
                    FScreenshotRequest::OnScreenshotRequestProcessed().AddLambda([] {
                        FGenericPlatformMisc::RequestExit(false);
                    });
                    FScreenshotRequest::RequestScreenshot(File.LeftChop(4) + TEXT(".png"), false, false);
                    return false;
                }
                // Capture the route again outside the measured interval.
                int32 Step = (Frame - 360) / 30;
                if (Step == 5)
                {
                    FGenericPlatformMisc::RequestExitWithStatus(false, 0);
                    return false;
                }
                double T = Step / 4.;
                Camera->SetActorLocationAndRotation(FMath::Lerp(Start, FVector(-109,-103,157),T),
                    FMath::Lerp(Rotation, FRotator(-9,23,0),T));
                if (++Frame % 30 == 22)
                    FScreenshotRequest::RequestScreenshot(File.LeftChop(4) + FString::Printf(TEXT("-%d.png"), Step), false, false);
                return true;
#endif
            }
            if (Frame >= 0)
            {
                FTextureMemoryStats Stats;
                RHIGetTextureMemoryStats(Stats);
                Csv += FString::Printf(TEXT("%d,%.4f,%.4f,%d,%d,%.3f\n"), Frame,
                    (Now - Last) * 1000., FPlatformTime::ToMilliseconds(RHIGetGPUFrameCycles()),
                    GNumDrawCallsRHI[0], GNumPrimitivesDrawnRHI[0],
                    (Stats.StreamingMemorySize + Stats.NonStreamingMemorySize) / 1048576.);
            }
            Last = Now;
            if (++Frame == 360)
            {
                const bool Saved = FFileHelper::SaveStringToFile(Csv, *File, FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM);
                UE_LOG(LogCafeTour, Display, TEXT("TW_TOUR_DONE samples=360 saved=%d"), Saved);
                if (!Saved)
                    FGenericPlatformMisc::RequestExitWithStatus(false, 1);
                return Saved;
            }
            if (Fixed)
                return true;
            const double Alpha = FMath::Clamp(Frame / 359., 0., 1.);
            Camera->SetActorLocationAndRotation(FMath::Lerp(Start, FVector(-109,-103,157),Alpha),
                FMath::Lerp(Rotation, FRotator(-9,23,0),Alpha));
            return true;
        }));
}
