#include "DirectorDesk.h"
#include "SandboxGameMode.h"
#include "TownDirector.h"
#include "GameFramework/PlayerController.h"
#include "Dom/JsonObject.h"
#include "Serialization/JsonSerializer.h"
#include "Misc/FileHelper.h"
#include "TimerManager.h"
#include "UnrealClient.h"

DEFINE_LOG_CATEGORY_STATIC(LogDirectorDesk, Log, All);

void UDirectorDesk::NativeConstruct()
{
    Super::NativeConstruct();
    if (FParse::Param(FCommandLine::Get(), TEXT("TWLive")))
    {
        CheckStage = FParse::Param(FCommandLine::Get(), TEXT("TWWorkbenchCheck")) ? 1 : 0;
        GetWorld()->GetTimerManager().SetTimer(DeskTimer, this, &UDirectorDesk::PollDesk, .4f, true);
    }
}

void UDirectorDesk::NativeDestruct()
{
    if (GetWorld())
        GetWorld()->GetTimerManager().ClearTimer(DeskTimer);
    Super::NativeDestruct();
}

bool UDirectorDesk::CanSubmit() const
{
    const auto *D = GetOwningPlayer()->GetHUD<ATownDirector>();
    return bWritable && Pending.IsEmpty() && D && D->Town.IsValid() && D->Town->LiveTick >= 0 &&
           !D->Town->bLiveStale && !LocationId().IsEmpty();
}

void UDirectorDesk::Submit()
{
    if (!bReview || !CanSubmit() || ReviewLocation != LocationId())
        return;
    bReview = false;
    const FString Folder = ASandboxGameMode::EvidenceDir();
    const FString File = Folder / TEXT("director.json");
    const FString Id = FGuid::NewGuid().ToString(EGuidFormats::Digits).ToLower();
    const FString Kind = bOutage ? TEXT("power_outage") : TEXT("shutdown");
    const auto Data = MakeShared<FJsonObject>();
    Data->SetStringField(TEXT("request_id"), Id);
    Data->SetStringField(TEXT("event_type"), Kind);
    Data->SetStringField(TEXT("location_id"), ReviewLocation);
    Data->SetNumberField(TEXT("duration_ticks"), DurationTicks);
    const auto *Town = GetOwningPlayer()->GetHUD<ATownDirector>()->Town.Get();
    LastOrder = FString::Printf(TEXT("%s · %s · %d 步"), *Town->PublicPlaces.FindChecked(ReviewLocation).Name,
                                bOutage ? TEXT("区域停电") : TEXT("临时关闭"), DurationTicks);
    FString Body;
    auto &Files = IFileManager::Get();
    const FString Temp = File + TEXT(".tmp");
    if (Folder.IsEmpty() || !Files.FileExists(*(Folder / TEXT("director.enabled"))) ||
        Files.FileExists(*File) || !FJsonSerializer::Serialize(Data, TJsonWriterFactory<>::Create(&Body)) ||
        !FFileHelper::SaveStringToFile(Body, *Temp, FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM) ||
        !Files.Move(*File, *Temp, false))
    {
        Receipt = TEXT("指令未发出，请检查桥接程序");
        UE_LOG(LogDirectorDesk, Warning, TEXT("TW_ORDER_WRITE_FAILED request_id=%s"), *Id);
        return;
    }
    Pending = Id;
    SentAt = FPlatformTime::Seconds();
    Receipt = TEXT("等待后端确认…");
    UE_LOG(LogDirectorDesk, Display, TEXT("TW_ORDER_SENT request_id=%s event_type=%s duration=%d tick=%d"),
           *Id, *Kind, DurationTicks, Town->LiveTick);
}

void UDirectorDesk::PollDesk()
{
    const FString Folder = ASandboxGameMode::EvidenceDir();
    if (Folder.IsEmpty())
        return;
    auto &Files = IFileManager::Get();
    bWritable = Files.FileExists(*(Folder / TEXT("director.enabled")));
    if (!CanSubmit())
        bReview = false;
    if (!Pending.IsEmpty())
    {
        FString Body, Id, Status;
        TSharedPtr<FJsonObject> Data;
        const FString File = Folder / TEXT("director_result.json");
        if (Files.FileExists(*File) && FFileHelper::LoadFileToString(Body, *File) &&
            FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Body), Data) && Data &&
            Data->TryGetStringField(TEXT("request_id"), Id) && Id == Pending &&
            Data->TryGetStringField(TEXT("status"), Status))
        {
            const bool Accepted = Status == TEXT("accepted"), Rejected = Status == TEXT("rejected");
            Receipt = Accepted ? TEXT("已受理 · 请核对地点状态") : Rejected ? TEXT("后端拒绝了本次干预")
                                                                      : TEXT("结果未知 · 请先核对世界状态");
            UE_LOG(LogDirectorDesk, Display, TEXT("TW_ORDER_RESULT request_id=%s status=%s"), *Pending,
                   Accepted ? TEXT("accepted") : Rejected ? TEXT("rejected") : TEXT("unknown"));
            Pending.Reset();
            if (Accepted && CheckStage == 4)
                ++CheckStage;
        }
        else if (FPlatformTime::Seconds() - SentAt > 15.)
        {
            Receipt = TEXT("回执超时 · 未自动重试");
            UE_LOG(LogDirectorDesk, Warning, TEXT("TW_ORDER_TIMEOUT request_id=%s"), *Pending);
            Pending.Reset();
        }
    }
    if (CheckStage)
        CheckWorkbench();
}

// Only the isolated Live demo launcher enables this check.
void UDirectorDesk::CheckWorkbench()
{
    if (!CanSubmit() || FScreenshotRequest::IsScreenshotRequested())
        return;
    if (CheckStage == 5)
    {
        const auto *Town = GetOwningPlayer()->GetHUD<ATownDirector>()->Town.Get();
        if (Town->PublicPlaces.FindChecked(LocationId()).bClosed)
        {
            FScreenshotRequest::RequestScreenshot(Town->EvidenceDir() / TEXT("Closed.png"), true, false);
            UE_LOG(LogDirectorDesk, Display, TEXT("TW_WORKBENCH_CHECK_OK tick=%d"), Town->LiveTick);
            CheckStage = 0;
        }
        return;
    }
    if (CheckStage > 3)
        return;
    const EAction Actions[] = {EAction::Workbench, EAction::Review, EAction::Submit};
    for (const auto &T : Targets)
        if (T.Action == Actions[CheckStage-1] && Hit(T.Rect.GetCenter()) == &T)
        {
            const auto G = GetCachedGeometry();
            const auto Point = G.LocalToAbsolute(T.Rect.GetCenter());
            const TSet<FKey> Keys;
            const FPointerEvent Event(0, Point, Point, Keys, EKeys::LeftMouseButton, 0, FModifierKeysState());
            NativeOnMouseButtonDown(G, Event);
            NativeOnMouseButtonUp(G, Event);
            ++CheckStage;
            break;
        }
}
