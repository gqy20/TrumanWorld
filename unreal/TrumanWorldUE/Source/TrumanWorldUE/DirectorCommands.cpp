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
#if !UE_BUILD_SHIPPING
    const FString Driver = FPlatformMisc::GetEnvironmentVariable(TEXT("TW_PLAYTEST_DIR"));
    if (!Driver.IsEmpty() && FParse::Param(FCommandLine::Get(), TEXT("RenderOffscreen"))
        && FParse::Param(FCommandLine::Get(), TEXT("TWPlaytest")))
    {
        FTimerHandle Poll;
        GetWorld()->GetTimerManager().SetTimer(Poll, FTimerDelegate::CreateWeakLambda(this,
            [this,Driver]{ OffscreenInput(Driver); }), .05f, true);
    }
#endif
    DesktopPreview = !FPlatformMisc::GetEnvironmentVariable(TEXT("TW_PREVIEW")).IsEmpty();
    if (DesktopPreview)
    {
        const FString Prefs = FPlatformMisc::GetEnvironmentVariable(TEXT("TW_DISPLAY"));
        if (Prefs.Len()==3)
        {
            DisplaySize=FMath::Clamp(Prefs[0]-'0',0,3);
            DetailLevel=FMath::Clamp(Prefs[1]-'0',0,3);
            FrameLimit=FMath::Clamp(Prefs[2]-'0',0,1);
        }
    }
    if (IFileManager::Get().FileExists(*(ASandboxGameMode::EvidenceDir() / TEXT("guide.txt")))) Guide=1;
    Showcase = FParse::Param(FCommandLine::Get(), TEXT("TWShowcase"));
    if (FParse::Param(FCommandLine::Get(), TEXT("TWMenu")))
    {
        MenuPage = 1;
        FFileHelper::LoadFileToStringArray(Saves, *(ASandboxGameMode::EvidenceDir() / TEXT("slots.txt")));
        MenuCheck = FParse::Param(FCommandLine::Get(), TEXT("TWMenuCheck"));
        if (MenuCheck || Showcase)
            GetWorld()->GetTimerManager().SetTimer(DeskTimer, this, &UDirectorDesk::CheckMenu, 1.5f, true);
        return;
    }
    FParse::Value(FCommandLine::Get(), TEXT("TWPlayRole="), Role);
    if (Role==4) { Role=1; Picking=true; }
    FParse::Value(FCommandLine::Get(), TEXT("TWLabelMode="), LabelMode);
    LabelMode = FMath::Clamp(LabelMode, 0, 2);
    int32 Tab;
    if (FParse::Value(FCommandLine::Get(), TEXT("TWSociety="), Tab) && Tab >= 0 && Tab < 5)
    {
        SocietyTab = Tab;
        Panel = EAction::Society;
    }
    if (FParse::Param(FCommandLine::Get(), TEXT("TWLive")))
    {
        CheckStage = FParse::Param(FCommandLine::Get(), TEXT("TWWorkbenchCheck")) ? 1 : 0;
        ControlCheck = CheckStage && FParse::Param(FCommandLine::Get(), TEXT("TWControlCheck"));
        GetWorld()->GetTimerManager().SetTimer(DeskTimer, this, &UDirectorDesk::PollDesk, .4f, true);
    }
}

void UDirectorDesk::NativeDestruct()
{
    if (GetWorld())
        GetWorld()->GetTimerManager().ClearTimer(DeskTimer);
    CloseChat();
    Super::NativeDestruct();
}

bool UDirectorDesk::CanSubmit() const
{
    const auto *D = GetOwningPlayer()->GetHUD<ATownDirector>();
    return bWritable && Pending.IsEmpty() && D && D->Town.IsValid() && D->Town->LiveTick >= 0 &&
           !D->Town->bLiveStale && !LocationId().IsEmpty();
}

void UDirectorDesk::Submit(const FString &Kind, int32 QuarterSpeed)
{
    if (!CanSubmit())
        return;
    const bool Place = Kind == TEXT("shutdown") || Kind == TEXT("power_outage");
    const bool Cancel = Kind == TEXT("cancel");
    if (Place && (!bReview || ReviewLocation != LocationId()))
        return;
    bReview = false;
    const FString Folder = ASandboxGameMode::EvidenceDir();
    const FString File = Folder / TEXT("director.json");
    const FString Id = FGuid::NewGuid().ToString(EGuidFormats::Digits).ToLower();
    const auto Data = MakeShared<FJsonObject>();
    Data->SetStringField(TEXT("request_id"), Id);
    Data->SetStringField(TEXT("event_type"), Kind);
    const auto *Town = GetOwningPlayer()->GetHUD<ATownDirector>()->Town.Get();
    TimeOrder = !Place && !Cancel;
    if (Place)
    {
        Data->SetStringField(TEXT("location_id"), ReviewLocation);
        Data->SetNumberField(TEXT("duration_ticks"), DurationTicks);
        LastOrder = FString::Printf(TEXT("%s · %s · %d 步"), *Town->PublicPlaces.FindChecked(ReviewLocation).Name,
                                    bOutage ? TEXT("区域停电") : TEXT("临时关闭"), DurationTicks);
    }
    else if (Cancel)
    {
        if (!HistoryAvailable || !History.ContainsByPredicate([&](const FOrder &O) {
            return O.Id == CancelId && O.Status == TEXT("active");
        }))
            return;
        Data->SetStringField(TEXT("intervention_id"), CancelId);
        LastOrder = TEXT("撤销干预");
    }
    else if (Kind == TEXT("speed"))
    {
        Data->SetNumberField(TEXT("speed"), QuarterSpeed * .25);
        LastOrder = FString::Printf(TEXT("切换至 %g ×"), QuarterSpeed * .25);
    }
    else
        LastOrder = Kind == TEXT("pause") ? TEXT("暂停模拟") : Kind == TEXT("step") ? TEXT("推进一步") : TEXT("继续模拟");
    SentAt = FPlatformTime::Seconds();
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
    Receipt = TEXT("等待后端确认…");
    UE_LOG(LogDirectorDesk, Display, TEXT("TW_ORDER_SENT request_id=%s event_type=%s duration=%d tick=%d"),
           *Id, *Kind, Place ? DurationTicks : 0, Town->LiveTick);
}

void UDirectorDesk::ReadHistory(const FString &Folder)
{
    HistoryAvailable = false;
    const auto *D = GetOwningPlayer()->GetHUD<ATownDirector>();
    const auto *Town = D ? D->Town.Get() : nullptr;
    FString Body, Run;
    TSharedPtr<FJsonObject> Root;
    const TArray<TSharedPtr<FJsonValue>> *Items = nullptr;
    const FString Path = Folder / TEXT("director_history.json");
    const int64 Bytes = IFileManager::Get().FileSize(*Path);
    if (!Town || Bytes < 1 || Bytes > 1024 * 1024 || !FFileHelper::LoadFileToString(Body, *Path) ||
        !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Body), Root) || !Root ||
        !Root->TryGetStringField(TEXT("run_id"), Run) || Run != Town->LiveRunId ||
        !Root->TryGetArrayField(TEXT("items"), Items) || !Items || Items->Num() > 32)
        return;
    History.Reset();
    HistoryAvailable = true;
    for (const auto &Value : *Items)
    {
        const TSharedPtr<FJsonObject> *Row = nullptr;
        FOrder Order;
        FString Kind;
        if (!Value->TryGetObject(Row) || !(*Row)->TryGetStringField(TEXT("id"), Order.Id) ||
            !(*Row)->TryGetStringField(TEXT("event_type"), Kind) ||
            !(*Row)->TryGetStringField(TEXT("location_id"), Order.Location) ||
            !Town->PublicPlaces.Contains(Order.Location) || !(*Row)->TryGetStringField(TEXT("status"), Order.Status) ||
            !(*Row)->TryGetNumberField(TEXT("start_tick"), Order.Start) ||
            !(*Row)->TryGetNumberField(TEXT("end_tick"), Order.End) ||
            (Kind != TEXT("shutdown") && Kind != TEXT("power_outage")))
            continue;
        Order.Outage = Kind == TEXT("power_outage");
        const TArray<TSharedPtr<FJsonValue>> *Reactions = nullptr;
        if ((*Row)->TryGetArrayField(TEXT("reactions"), Reactions))
        {
            for (const auto &Reaction : *Reactions)
            {
                const TSharedPtr<FJsonObject> *Event = nullptr;
                FString Actor, Reason;
                int32 Tick;
                if (!Reaction->TryGetObject(Event) || !(*Event)->TryGetStringField(TEXT("actor_id"), Actor) ||
                    !(*Event)->TryGetStringField(TEXT("kind"), Reason) || !(*Event)->TryGetNumberField(TEXT("tick"), Tick) ||
                    (Reason != TEXT("departed") && Reason != (Order.Outage ? TEXT("power_outage_restriction") : TEXT("location_closed"))))
                    continue;
                if (const auto *Profile = Town->PublicResidents.Find(Actor))
                {
                    Order.Reaction = Reason == TEXT("departed") ?
                        FString::Printf(TEXT("第 %d 步 · %s 在此期间离开"), Tick, *Profile->Name) :
                        FString::Printf(TEXT("第 %d 步 · %s 的行动因%s被拒绝"), Tick, *Profile->Name,
                                                     Order.Outage ? TEXT("停电") : TEXT("关停"));
                    break;
                }
            }
        }
        History.Add(MoveTemp(Order));
    }
}

void UDirectorDesk::PollDesk()
{
    if (Role)
    {
        if (!CheckStage && Role==2 && FParse::Param(FCommandLine::Get(),TEXT("TWActionCheck")))
        {
            MenuInput(62);
            MenuInput(64);
            CheckStage=1;
        }
        const FString File = ASandboxGameMode::EvidenceDir() / TEXT("receipt.txt");
        if (IFileManager::Get().FileExists(*File) && FFileHelper::LoadFileToString(MenuMessage, *File))
        {
            IFileManager::Get().Delete(*File);
            if (MenuMessage.Contains(TEXT("失败")) || MenuMessage.Contains(TEXT("未接受")))
            {
                if (!AwaitedPeer.IsEmpty() && !Question.IsEmpty())
                {
                    FailedPeer=AwaitedPeer;
                    FailedWords=Question;
                    Reply.Reset();
                    Bubble.Reset();
                }
                WaitingTick=-1;
                AwaitedPeer.Reset();
            }
            if (Switching && MenuMessage.Contains(TEXT("失败"))) Switching=false;
        }
        if (!FullDesk) return;
    }
    const FString Folder = ASandboxGameMode::EvidenceDir();
    if (Folder.IsEmpty())
        return;
    auto &Files = IFileManager::Get();
    bWritable = Files.FileExists(*(Folder / TEXT("director.enabled")));
    if (Panel == EAction::History || ControlCheck)
        ReadHistory(Folder);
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
            Receipt = Accepted ? TEXT("已受理") : Rejected ? TEXT("操作被拒绝，请核对权限和状态")
                                                                      : TEXT("结果未知 · 请先核对世界状态");
            UE_LOG(LogDirectorDesk, Display, TEXT("TW_ORDER_RESULT request_id=%s status=%s"), *Pending,
                   Accepted ? TEXT("accepted") : Rejected ? TEXT("rejected") : TEXT("unknown"));
            Pending.Reset();
            if (!Role && Accepted && (CheckStage == 4 || CheckStage == 7 || CheckStage == 10 ||
                             CheckStage == 12 || CheckStage == 14 || CheckStage == 16))
                ++CheckStage;
        }
        else if (FPlatformTime::Seconds() - SentAt > 15.)
        {
            Receipt = TEXT("回执超时 · 未自动重试");
            UE_LOG(LogDirectorDesk, Warning, TEXT("TW_ORDER_TIMEOUT request_id=%s"), *Pending);
            Pending.Reset();
        }
    }
    if (!Role && CheckStage)
        CheckWorkbench();
}

// Only the isolated Live demo launcher enables this check.
void UDirectorDesk::CheckWorkbench()
{
    if (!CanSubmit() || FScreenshotRequest::IsScreenshotRequested())
        return;
    const auto *D = GetOwningPlayer()->GetHUD<ATownDirector>();
    const auto *Town = D->Town.Get();
    auto Capture = [&](const TCHAR *Name) {
        FScreenshotRequest::RequestScreenshot(Town->EvidenceDir() / Name, true, false);
    };
    if (CheckStage == 5)
    {
        if (Town->PublicPlaces.FindChecked(LocationId()).bClosed)
        {
            Capture(TEXT("Closed.png"));
            UE_LOG(LogDirectorDesk, Display, TEXT("TW_WORKBENCH_CHECK_OK tick=%d"), Town->LiveTick);
            CheckStage = ControlCheck ? 6 : 0;
        }
        return;
    }
    EAction Action;
    int32 Index = 0;
    switch (CheckStage)
    {
    case 1: Action = EAction::Workbench; break;
    case 2: Action = EAction::Review; break;
    case 3: Action = EAction::Submit; break;
    case 6: Action = EAction::Clock; break;
    case 8:
        if (D->LiveStatus != TEXT("PAUSED"))
            return;
        PausedTick = Town->LiveTick;
        Action = EAction::History;
        break;
    case 9:
        Action = CancelId.IsEmpty() ? EAction::Cancel : EAction::ConfirmCancel;
        if (CancelId.IsEmpty())
            Capture(TEXT("History.png"));
        break;
    case 11:
        if (Town->PublicPlaces.FindChecked(LocationId()).bClosed ||
            !History.ContainsByPredicate([](const FOrder &O) { return O.Status == TEXT("cancelled"); }))
            return;
        Action = EAction::Clock;
        Index = 2;
        break;
    case 13:
        if (Town->LiveTick != PausedTick + 1 || D->LiveStatus != TEXT("PAUSED"))
            return;
        Capture(TEXT("Stepped.png"));
        Action = EAction::Speed;
        Index = 8;
        break;
    case 15:
        if (Town->LiveSpeed != 2.f)
            return;
        Action = EAction::Clock;
        Index = 1;
        break;
    case 17:
        if (D->LiveStatus != TEXT("RUNNING") || Town->PublicTimeline.IsEmpty())
            return;
        Action = EAction::Timeline;
        break;
    case 18:
        if (Panel == EAction::Timeline && Town->LiveTick > PausedTick + 1)
        {
            Capture(TEXT("Timeline.png"));
            UE_LOG(LogDirectorDesk, Display, TEXT("TW_CONTROL_CHECK_OK tick=%d speed=%.2f"), Town->LiveTick, Town->LiveSpeed);
            CheckStage = 0;
        }
        return;
    default: return;
    }
    for (const auto &T : Targets)
        if (T.Action == Action && T.Index == Index && Hit(T.Rect.GetCenter()) == &T)
        {
            const auto G = GetCachedGeometry();
            const auto Point = G.LocalToAbsolute(T.Rect.GetCenter());
            const TSet<FKey> Keys;
            const FPointerEvent Event(0, Point, Point, Keys, EKeys::LeftMouseButton, 0, FModifierKeysState());
            NativeOnMouseButtonDown(G, Event);
            NativeOnMouseButtonUp(G, Event);
            if (Action != EAction::Cancel)
                ++CheckStage;
            break;
        }
}
