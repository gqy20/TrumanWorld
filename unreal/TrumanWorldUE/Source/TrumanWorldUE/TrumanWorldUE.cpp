#include "SandboxGameMode.h"
#include "Camera/CameraActor.h"
#include "Containers/Ticker.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerController.h"
#include "TimerManager.h"
#include "Misc/CoreDelegates.h"
#include "Misc/FileHelper.h"
#if UE_BUILD_SHIPPING
#include "GameFramework/GameUserSettings.h"
#include "Scalability.h"
#include "HAL/IConsoleManager.h"
#endif
#include "UnrealClient.h"
#if PLATFORM_WINDOWS
#include "Windows/WindowsHWrapper.h"
#endif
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
#if PLATFORM_WINDOWS && defined(PROCESS_POWER_THROTTLING_IGNORE_TIMER_RESOLUTION)
    // Preserve UE's 1 ms sleep resolution when Windows treats an offscreen window as occluded.
    if (FParse::Param(FCommandLine::Get(), TEXT("RenderOffscreen")))
    {
        PROCESS_POWER_THROTTLING_STATE Timing{PROCESS_POWER_THROTTLING_CURRENT_VERSION,
            PROCESS_POWER_THROTTLING_IGNORE_TIMER_RESOLUTION, 0};
        if (!::SetProcessInformation(::GetCurrentProcess(), ProcessPowerThrottling, &Timing, sizeof(Timing)))
            UE_LOG(LogTrumanWorld, Warning, TEXT("TW_FRAME_PACING system_timer=default"));
    }
#endif
    APlayerController *Player = GetWorld()->GetFirstPlayerController();
    if (!Player)
    {
        UE_LOG(LogTrumanWorld, Error, TEXT("TW_START_FAILED reason=no_player"));
        FGenericPlatformMisc::RequestExitWithStatus(false, 1);
        return;
    }
#if !UE_BUILD_SHIPPING
    if (FParse::Param(FCommandLine::Get(), TEXT("TWRecordHUD")))
    {
        extern void StartHudRecording(const FString &Directory);
        StartHudRecording(EvidenceDir());
    }
#endif
    const bool bLive = FParse::Param(FCommandLine::Get(), TEXT("TWLive"));
    const bool bSnapshot = FParse::Param(FCommandLine::Get(), TEXT("TWSnapshot"));
#if UE_BUILD_SHIPPING
    int32 Quality = 1, MaxFPS = 60;
    FParse::Value(FCommandLine::Get(), TEXT("TWQuality="), Quality);
    FParse::Value(FCommandLine::Get(), TEXT("TWMaxFPS="), MaxFPS);
    auto* Settings = UGameUserSettings::GetGameUserSettings();
    if (!Settings || Quality < 0 || Quality > 3 || (MaxFPS != 30 && MaxFPS != 60) ||
        bLive == bSnapshot || EvidenceDir().IsEmpty())
    {
        FGenericPlatformMisc::RequestExitWithStatus(false, 1);
        return;
    }
    for (const TCHAR* Flag : {TEXT("TWShowcase"), TEXT("TWMenuCheck"), TEXT("TWWorkbenchCheck"),
         TEXT("TWActionCheck"), TEXT("TWRetryCheck"), TEXT("TWGuideCheck"), TEXT("TWModelDialogue"), TEXT("TWControlCheck"), TEXT("TWStoryFilm"), TEXT("TWFilm"),
         TEXT("TWRecordHUD"), TEXT("TWReplay"), TEXT("TWCapture"), TEXT("TWTour")})
        if (FParse::Param(FCommandLine::Get(), Flag))
        {
            FGenericPlatformMisc::RequestExitWithStatus(false, 1);
            return;
        }
    if (FParse::Param(FCommandLine::Get(), TEXT("TWDemo")))
    {
        float StorySeconds = 0;
        if (!bSnapshot || !FParse::Param(FCommandLine::Get(), TEXT("TWDemoExit")) ||
            !FParse::Value(FCommandLine::Get(), TEXT("TWDemoSeconds="), StorySeconds) || StorySeconds != 600.f)
        {
            FGenericPlatformMisc::RequestExitWithStatus(false, 1);
            return;
        }
    }
    Settings->SetOverallScalabilityLevel(Quality);
    Settings->SetFrameRateLimit(float(MaxFPS));
    Settings->ApplyNonResolutionSettings();
#endif
    if (bLive)
    {
#if !UE_BUILD_SHIPPING
        FParse::Value(FCommandLine::Get(), TEXT("TWArchiveFrames="), ArchiveFrames);
#endif
        if (!ConsumeLive())
        {
            UE_LOG(LogTrumanWorld, Error, TEXT("TW_LIVE_FAILED reason=initial_scene"));
            FGenericPlatformMisc::RequestExitWithStatus(false, 1);
            return;
        }
#if !UE_BUILD_SHIPPING
        if (FParse::Param(FCommandLine::Get(), TEXT("TWFrameTimes")))
        {
            const auto Started = MakeShared<double>(0.);
            FCoreUObjectDelegates::GetPreGarbageCollectDelegate().AddWeakLambda(this, [Started] {
                *Started = FPlatformTime::Seconds();
            });
            FCoreUObjectDelegates::GetPostGarbageCollect().AddWeakLambda(this, [Started] {
                if (*Started > 0.)
                    UE_LOG(LogTrumanWorld, Display, TEXT("TW_GC ms=%.3f"), (FPlatformTime::Seconds() - *Started) * 1000.);
                *Started = 0.;
            });
            // The simulation clock is fixed during archive export. Sample real engine frames.
            FCoreDelegates::OnEndFrame.AddWeakLambda(this, [Last = 0.0]() mutable {
                const double Now = FPlatformTime::Seconds();
                if (Last > 0)
                    UE_LOG(LogTrumanWorld, Display, TEXT("TW_FRAME_TIME ms=%.3f"), (Now - Last) * 1000);
                Last = Now;
            });
        }
#endif
        GetWorldTimerManager().SetTimer(LiveTimer, this, &ASandboxGameMode::StepLive, 1.f / 30.f, true);
    }
#if !UE_BUILD_SHIPPING
    const bool bReplay = FParse::Param(FCommandLine::Get(), TEXT("TWReplay"));
    if (bReplay && !StartReplay())
    {
        UE_LOG(LogTrumanWorld, Error, TEXT("TW_REPLAY_FAILED check=replay-scene.json"));
        FGenericPlatformMisc::RequestExitWithStatus(false, 1);
        return;
    }
#endif
    if (bSnapshot && !LoadSnapshot())
    {
        UE_LOG(LogTrumanWorld, Error, TEXT("TW_SNAPSHOT_FAILED check=scene.json"));
        FGenericPlatformMisc::RequestExitWithStatus(false, 1);
        return;
    }
    for (TActorIterator<ACameraActor> It(GetWorld()); It; ++It)
    {
        if (!It->ActorHasTag(TEXT("sandbox_camera")))
            continue;
        Player->bAutoManageActiveCameraTarget = false;
        Player->SetViewTarget(*It);
        UE_LOG(LogTrumanWorld, Display, TEXT("TW_SANDBOX_READY map=%s camera=%s"),
               *GetWorld()->GetMapName(), *It->GetName());
#if UE_BUILD_SHIPPING
        // The installed engine compiles out Shipping logs. A fresh run directory replaces stdout markers.
        const auto Levels = Scalability::GetQualityLevels();
        const auto* Limit = IConsoleManager::Get().FindConsoleVariable(TEXT("t.MaxFPS"));
        const FString Ready = FString::Printf(TEXT("%s %d %d %d"), bLive ? TEXT("live") : TEXT("snapshot"),
            Levels.ShadowQuality, Levels.TextureQuality, Limit ? Limit->GetInt() : -1);
        if (!FFileHelper::SaveStringToFile(Ready,
            *(EvidenceDir() / TEXT("ready.txt")), FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM))
            FGenericPlatformMisc::RequestExitWithStatus(false, 1);
        if (FParse::Param(FCommandLine::Get(), TEXT("TWDeviceCheck")))
        {
            if (!bSnapshot || !FParse::Param(FCommandLine::Get(), TEXT("RenderOffscreen")) ||
                FParse::Param(FCommandLine::Get(), TEXT("TWLean")))
            {
                FGenericPlatformMisc::RequestExitWithStatus(false, 1);
                return;
            }
            StartTour(*It);
            return;
        }
#else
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
#if UE_BUILD_SHIPPING
    FGenericPlatformMisc::RequestExitWithStatus(false, 1);
#endif
}
