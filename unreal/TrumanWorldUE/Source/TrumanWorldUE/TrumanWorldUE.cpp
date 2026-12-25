#include "SandboxGameMode.h"
#include "Camera/CameraActor.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerController.h"
#include "TimerManager.h"
#include "UnrealClient.h"

IMPLEMENT_PRIMARY_GAME_MODULE(FDefaultGameModuleImpl, TrumanWorldUE, "TrumanWorldUE");

DEFINE_LOG_CATEGORY_STATIC(LogTrumanWorld, Log, All);

ASandboxGameMode::ASandboxGameMode()
{
    DefaultPawnClass = nullptr;
}

void ASandboxGameMode::StartPlay()
{
    Super::StartPlay();
    APlayerController* Player = GetWorld()->GetFirstPlayerController();
    if (!Player)
    {
        UE_LOG(LogTrumanWorld, Error, TEXT("TW_START_FAILED reason=no_player"));
        return;
    }
    for (TActorIterator<ACameraActor> It(GetWorld()); It; ++It)
    {
        if (!It->ActorHasTag(TEXT("sandbox_camera"))) continue;
        Player->bAutoManageActiveCameraTarget = false;
        Player->SetViewTarget(*It);
        UE_LOG(LogTrumanWorld, Display, TEXT("TW_SANDBOX_READY map=%s camera=%s"),
            *GetWorld()->GetMapName(), *It->GetName());
#if !UE_BUILD_SHIPPING
        if (FParse::Param(FCommandLine::Get(), TEXT("TWCapture")))
        {
            FTimerHandle Timer;
            GetWorldTimerManager().SetTimer(Timer, []
            {
                FScreenshotRequest::OnScreenshotRequestProcessed().AddLambda([]
                {
                    UE_LOG(LogTrumanWorld, Display, TEXT("TW_CAPTURE_PROCESSED"));
                    FGenericPlatformMisc::RequestExit(false);
                });
                UE_LOG(LogTrumanWorld, Display, TEXT("TW_CAPTURE_REQUEST file=Sandbox.png"));
                FScreenshotRequest::RequestScreenshot(TEXT("Sandbox.png"), false, false);
            }, 4.f, false);
        }
#endif
        return;
    }
}
