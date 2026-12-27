#include "SandboxGameMode.h"
#include "Camera/CameraActor.h"
#include "Containers/Ticker.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerController.h"
#include "TimerManager.h"
#include "Misc/CoreDelegates.h"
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
    if (FParse::Param(FCommandLine::Get(), TEXT("TWRecordHUD")))
    {
        extern void StartHudRecording(const FString &Directory);
        StartHudRecording(EvidenceDir());
    }
    if (FParse::Param(FCommandLine::Get(), TEXT("TWLive")))
    {
        FParse::Value(FCommandLine::Get(), TEXT("TWArchiveFrames="), ArchiveFrames);
        if (!ConsumeLive())
        {
            UE_LOG(LogTrumanWorld, Error, TEXT("TW_LIVE_FAILED reason=initial_scene"));
            FGenericPlatformMisc::RequestExitWithStatus(false, 1);
            return;
        }
        if (FParse::Param(FCommandLine::Get(), TEXT("TWFrameTimes")))
        {
            // The simulation clock is fixed during archive export. Sample real engine frames.
            FCoreDelegates::OnEndFrame.AddWeakLambda(this, [Last = 0.0]() mutable {
                const double Now = FPlatformTime::Seconds();
                if (Last > 0)
                    UE_LOG(LogTrumanWorld, Display, TEXT("TW_FRAME_TIME ms=%.3f"), (Now - Last) * 1000);
                Last = Now;
            });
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
            if (bSnapshot && FParse::Param(FCommandLine::Get(), TEXT("TWSequence")))
            {
                const FString Dir = EvidenceDir();
                if (Dir.IsEmpty())
                {
                    FGenericPlatformMisc::RequestExitWithStatus(false, 1);
                    return;
                }
                FTSTicker::GetCoreTicker().AddTicker(FTickerDelegate::CreateWeakLambda(this,
                    [Dir, Frame = -240](float) mutable {
#if WITH_EDITOR
                        // First visibility can queue additional material permutations after StartPlay.
                        if (Frame == -30 && GShaderCompilingManager)
                            GShaderCompilingManager->FinishAllCompilation();
#endif
                        if (FScreenshotRequest::IsScreenshotRequested())
                            return true;
                        if (Frame == 150)
                        {
                            UE_LOG(LogTrumanWorld, Display, TEXT("TW_SEQUENCE_DONE frames=150"));
                            FGenericPlatformMisc::RequestExit(false);
                            return false;
                        }
                        if (Frame >= 0)
                            FScreenshotRequest::RequestScreenshot(
                                Dir / FString::Printf(TEXT("Frame%03d.png"), Frame), false, false);
                        ++Frame;
                        return true;
                    }));
                return;
            }
            FTimerHandle Timer;
            GetWorldTimerManager().SetTimer(
                Timer,
                [bSnapshot] {
#if WITH_EDITOR
                    if (GShaderCompilingManager)
                        GShaderCompilingManager->FinishAllCompilation();
#endif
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
                    FScreenshotRequest::RequestScreenshot(Output,
                        FParse::Param(FCommandLine::Get(), TEXT("TWDirector")), false);
                },
                4.f, false);
        }
#endif
        return;
    }
}
