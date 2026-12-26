#include "SandboxGameMode.h"
#include "Camera/CameraActor.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerController.h"
#include "TimerManager.h"
#include "UnrealClient.h"
#if WITH_EDITOR
#include "ShaderCompiler.h"
#endif

IMPLEMENT_PRIMARY_GAME_MODULE(FDefaultGameModuleImpl, TrumanWorldUE, "TrumanWorldUE");

DEFINE_LOG_CATEGORY_STATIC(LogTrumanWorld, Log, All);

ASandboxGameMode::ASandboxGameMode()
{
    DefaultPawnClass = nullptr;
}

void ASandboxGameMode::StartPlay()
{
    Super::StartPlay();
    APlayerController *Player = GetWorld()->GetFirstPlayerController();
    if (!Player)
    {
        UE_LOG(LogTrumanWorld, Error, TEXT("TW_START_FAILED reason=no_player"));
        return;
    }
#if !UE_BUILD_SHIPPING
    if (FParse::Param(FCommandLine::Get(), TEXT("TWLive")))
    {
        if (!ConsumeLive())
        {
            UE_LOG(LogTrumanWorld, Error, TEXT("TW_LIVE_FAILED reason=initial_scene"));
            FGenericPlatformMisc::RequestExitWithStatus(false, 1);
            return;
        }
        GetWorldTimerManager().SetTimer(LiveTimer, this, &ASandboxGameMode::StepLive, 1.f / 30.f, true);
    }
    const bool bReplay = FParse::Param(FCommandLine::Get(), TEXT("TWReplay"));
    if (bReplay && !StartReplay())
    {
        UE_LOG(LogTrumanWorld, Error, TEXT("TW_REPLAY_FAILED check=replay-scene.json"));
        FGenericPlatformMisc::RequestExitWithStatus(false, 1);
        return;
    }
    const bool bSnapshot = FParse::Param(FCommandLine::Get(), TEXT("TWSnapshot"));
    if (bSnapshot && !LoadSnapshot())
    {
        UE_LOG(LogTrumanWorld, Error, TEXT("TW_SNAPSHOT_FAILED check=scene.json"));
        FGenericPlatformMisc::RequestExitWithStatus(false, 1);
        return;
    }
#endif
    for (TActorIterator<ACameraActor> It(GetWorld()); It; ++It)
    {
        if (!It->ActorHasTag(TEXT("sandbox_camera")))
            continue;
        Player->bAutoManageActiveCameraTarget = false;
        Player->SetViewTarget(*It);
        UE_LOG(LogTrumanWorld, Display, TEXT("TW_SANDBOX_READY map=%s camera=%s"),
               *GetWorld()->GetMapName(), *It->GetName());
#if !UE_BUILD_SHIPPING
        if (FParse::Param(FCommandLine::Get(), TEXT("TWTour")))
        {
            StartTour(*It);
            return;
        }
        if (FParse::Param(FCommandLine::Get(), TEXT("TWCapture")))
        {
#if WITH_EDITOR
            if (GShaderCompilingManager)
                GShaderCompilingManager->FinishAllCompilation();
#endif
            FTimerHandle Timer;
            GetWorldTimerManager().SetTimer(
                Timer,
                [bSnapshot] {
                    FScreenshotRequest::OnScreenshotRequestProcessed().AddLambda([] {
                        UE_LOG(LogTrumanWorld, Display, TEXT("TW_CAPTURE_PROCESSED"));
                        FGenericPlatformMisc::RequestExit(false);
                    });
                    if (EvidenceDir().IsEmpty())
                    {
                        FGenericPlatformMisc::RequestExitWithStatus(false, 1);
                        return;
                    }
                    const FString Output = EvidenceDir() / (bSnapshot ? TEXT("Snapshot.png") : TEXT("Sandbox.png"));
                    UE_LOG(LogTrumanWorld, Display, TEXT("TW_CAPTURE_REQUEST file=%s"), *Output);
                    FScreenshotRequest::RequestScreenshot(Output, false, false);
                },
                4.f, false);
        }
#endif
        return;
    }
}
