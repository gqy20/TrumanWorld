#include "SandboxGameMode.h"
#include "Camera/CameraActor.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerController.h"
#include "TimerManager.h"
#include "UnrealClient.h"

IMPLEMENT_PRIMARY_GAME_MODULE(FDefaultGameModuleImpl, TrumanWorldUE, "TrumanWorldUE");

ASandboxGameMode::ASandboxGameMode()
{
    DefaultPawnClass = nullptr;
}

void ASandboxGameMode::StartPlay()
{
    Super::StartPlay();
    APlayerController* Player = GetWorld()->GetFirstPlayerController();
    if (!Player) return;
    for (TActorIterator<ACameraActor> It(GetWorld()); It; ++It)
    {
        if (!It->ActorHasTag(TEXT("sandbox_camera"))) continue;
        Player->bAutoManageActiveCameraTarget = false;
        Player->SetViewTarget(*It);
        UE_LOG(LogTemp, Display, TEXT("TW_SANDBOX_READY"));
#if !UE_BUILD_SHIPPING
        if (FParse::Param(FCommandLine::Get(), TEXT("TWCapture")))
        {
            FTimerHandle Timer;
            GetWorldTimerManager().SetTimer(Timer, []
            {
                FScreenshotRequest::OnScreenshotRequestProcessed().AddLambda([]
                {
                    FGenericPlatformMisc::RequestExit(false);
                });
                FScreenshotRequest::RequestScreenshot(TEXT("Sandbox.png"), false, false);
            }, 4.f, false);
        }
#endif
        return;
    }
}
