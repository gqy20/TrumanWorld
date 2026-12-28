#include "DirectorDesk.h"
#include "SandboxGameMode.h"
#include "TownDirector.h"
#include "GameFramework/PlayerController.h"
#include "Misc/FileHelper.h"
#include "UnrealClient.h"
#include "Engine/World.h"
#include "TimerManager.h"

void UDirectorDesk::MenuInput(int32 Index)
{
    auto* D = GetOwningPlayer()->GetHUD<ATownDirector>();
    if (LeavingMenu || !D || !D->Town.IsValid()) return;
    const FString Dir = ASandboxGameMode::EvidenceDir();
    if (Dir.IsEmpty()) return;
    MenuMessage.Reset();
    auto Write = [&](const FString& Name, const FString& Value) {
        const FString Path = Dir / Name;
        if (!FFileHelper::SaveStringToFile(Value, *(Path+TEXT(".tmp")), FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM) ||
            !IFileManager::Get().Move(*Path, *(Path+TEXT(".tmp")), true))
        {
            MenuMessage = TEXT("写入失败，请检查磁盘空间");
            return false;
        }
        return true;
    };
    auto Leave = [&](const FString& Choice) {
        if (!Write(TEXT("choice.txt"),Choice)) return;
        LeavingMenu=true;
        MenuMessage=TEXT("正在准备小镇，请稍候…");
        FTimerHandle Handle;
        GetWorld()->GetTimerManager().SetTimer(Handle, [](){ FGenericPlatformMisc::RequestExit(false); }, .12f, false);
    };
    if ((MenuPage==1 || MenuPage==4) && Index>=270 && Index<=275)
    {
        if (Index==273) { MenuPage=5; return; }
        const TCHAR* Actions[]={TEXT("guide"),TEXT("resume"),TEXT("manage"),TEXT(""),TEXT("story"),TEXT("advanced")};
        Leave(Actions[Index-270]);
        return;
    }
    if (MenuPage==5)
    {
        if (Index==4) MenuPage=1;
        if (Index==276) DisplaySize=(DisplaySize+1)%3;
        if (Index==277) DetailLevel=(DetailLevel+1)%4;
        if (Index==278) FrameLimit=1-FrameLimit;
        if (Index==279) Leave(FString::Printf(TEXT("display %d%d%d"),DisplaySize,DetailLevel,FrameLimit));
        return;
    }
    if (Index==280) { Guide=0; return; }
    if (Index==281 && Guide)
    {
        if (Guide==1) MenuInput(73);
        else if (Guide==2 && Role==3) MenuInput(64);
        else if (Guide==3) MenuInput(72);
        else if (Guide==4) MenuInput(66);
        else if (Guide==5) MenuInput(Witness.IsEmpty() ? 74 : 75);
        else if (Guide==6) MenuInput(74);
        else if (Guide==7) MenuInput(73);
        else { Guide=0; MenuInput(88); }
        return;
    }
    if (Index==264 && FullDesk)
    {
        if (ReplayLines.Num()) { ReplayLines.Reset(); return; }
        const auto& Entries=D->Town->PublicTimeline;
        for (int32 I=FMath::Min(Entries.Num(),12)-1;I>=0;--I)
        {
            const auto& Entry=Entries[I];
            const auto* Who=D->Town->PublicResidents.Find(Entry.ActorId);
            const auto* Where=D->Town->PublicPlaces.Find(Entry.LocationId);
            ReplayLines.Add(FChoice{
                FString::Printf(TEXT("第 %d 步  ·  %s  %s"),Entry.Tick,Who ? *Who->Name : TEXT("小镇"),Where ? *Where->Name : TEXT("")),
                Entry.Message.IsEmpty() ? Entry.Kind : Entry.Message});
        }
        ReplayStart=GetWorld()->GetTimeSeconds();
        return;
    }
    if (Index==265 && IsPlayer())
    {
        WatchPeer=WatchPeer.IsEmpty() ? Witness : FString();
        Conversation=false;
        return;
    }
    if (Index>=260 && Index<=263 && Role==3 && FullDesk)
    {
        if (D->Town->bLiveStale || IFileManager::Get().FileExists(*(Dir / TEXT("action.txt")))) return;
        if (Write(TEXT("action.txt"), FString::Printf(TEXT("%d %d"),D->Town->LiveTick,Index)))
            MenuMessage=TEXT("更新环境…");
        return;
    }
    if (Index==88 && Role==3)
    {
        if (!Pending.IsEmpty()) { MenuMessage=TEXT("等待导演指令回执"); return; }
        ReplayLines.Reset();
        FullDesk=!FullDesk;
        Panel=FullDesk ? EAction::Workbench : EAction::Close;
        bReview=false;
        UE_LOG(LogTemp,Display,TEXT("TW_PLAY_DESK open=%d"),int(FullDesk));
        return;
    }
    if (Index>=200 && Index<=249 && IsPlayer()) { ObjectAction(Index); return; }
    if (Index==95) { Conversation=Journal=false; return; }
    if (Index==96) { Journal=!Journal; JournalOffset=0; Conversation=false; return; }
    if (Index==97 || Index==98)
    {
        JournalOffset=FMath::Clamp(JournalOffset+(Index==97 ? 1 : -1),0,FMath::Max(0,Exchanges.Num()-1));
        return;
    }
    if (Index==99 && IsPlayer()) { ChoosePerson(Witness); return; }
    if (Index==255 && IsPlayer()) { Say(TEXT("取消")); return; }
    if (Index>=250 && Index<=254 && IsPlayer())
    {
        const TCHAR* Phrases[]={TEXT("你好，今天过得怎么样？"),TEXT("明天下午三点一起去咖啡馆喝咖啡吧"),TEXT("大家，今天过得怎么样？"),TEXT("确认赴约"),TEXT("你是做什么工作的？")};
        Say(Phrases[Index-250]);
        return;
    }
    const bool Item=Index>=90 && Index<=94;
    if (Item && !IsPlayer()) return;
    if (Index == 3 || (Index == 60 && Write(TEXT("return.txt"),TEXT("menu"))))
        FGenericPlatformMisc::RequestExit(false);
    else if (Index == 1 || Index == 2)
    {
        MenuPage = Index == 1 ? 2 : 4;
        Slot = Index == 1 ? -1 : 0;
    }
    else if (Index == 4) MenuPage = MenuPage==3 ? (Slot<0 ? 2 : 4) : 1;
    else if (Index == 5)
    {
        if (MenuPage!=3) { MenuPage=3; Role=1; }
        else Leave(FString::Printf(TEXT("%d %d %d"),Slot,Population,Role));
    }
    else if (Index==6 || Index==12 || Index==30) Population=Index;
    else if (Index>=41 && Index<=44) Role=Index-40;
    else if (Index>=50 && Index<=52) Slot=Slot/3*3+Index-50;
    else if (Index==53 || Index==54) Slot=Slot/3*3+(Index==53 ? -3 : 3);
    else if (Index==68 && !NearbySite.IsEmpty())
    {
        SelectedId=NearbySite;
        MenuInput(63);
    }
    else if (Index==74) { Conversation=Journal=false; Picking=!Picking; ListPage=0; }
    else if (Index==85 || Index==86) ListPage=FMath::Clamp(ListPage+(Index==85 ? -1 : 1),0,FMath::Max(0,(Roster.Num()-1)/6));
    else if (Index==87) Picking=false;
    else if (Index==75 && IsPlayer()) { Conversation=Journal=false; OpenChat(); }
    else if (Index==78 && IsPlayer()) { Conversation=Journal=false; NotesOpen=!NotesOpen; }
    else if (Index==79 && Neighbors.Num()) { Neighbor=(Neighbor+1)%Neighbors.Num(); SelectPeer(); }
    else if ((Index==83 || Index==84) && Notebook.Num())
        NoteIndex=(NoteIndex+Notebook.Num()+(Index==83 ? -1 : 1))%Notebook.Num();
    else if (Index==81 && Role && !MenuPage)
    {
        if (Write(TEXT("pause.txt"),PausedWorld ? TEXT("resume") : TEXT("pause")))
            MenuMessage=TEXT("同步时钟…");
    }
    else if (Index==80 && IsPlayer() && !HomeSite.IsEmpty())
    {
        if (Write(TEXT("door.txt"),Entered ? TEXT("exit") : HomeSite)) MenuMessage=TEXT("正在通过门廊…");
    }
    else if ((Index>=61 && Index<=67) || (Index>=71 && Index<=73) ||
             Item || Index==76 || Index==77 || Index==82 || (Picking && Roster.IsValidIndex(Index-100)))
    {
        TArray<FString> Keys;
        D->Town->PublicPlaces.GetKeys(Keys);
        Keys.Sort();
        if (!Keys.Num()) return;
        if (Index<=62)
        {
            const int32 Current = Keys.IndexOfByKey(SelectedId);
            SelectedId = Keys[(Keys.Num()+Current+(Index==61 ? -1 : 1))%Keys.Num()];
        }
        else if (Switching || (Index>=71 && Index<=73 && Role==Index-70)) return;
        else if (Index>=100 && Roster[Index-100].Id==Controlled) { Picking=false; return; }
        else if (Index>=100 && !Picking) return;
        else if ((Index==94 || Index==77 || Index==82) && Witness.IsEmpty()) MenuMessage=TEXT("请先靠近一位居民");
        else if (Index==77 && !Notebook.IsValidIndex(NoteIndex)) MenuMessage=TEXT("还没有可分享的线索");
        else if (Index==66 && !OnSite) MenuMessage=TEXT("请回到现场再调查");
        else if ((Item || Index<70 || Index==76 || Index==77 || Index==82) && PausedWorld) MenuMessage=TEXT("请先继续时间");
        else if ((Item || Index<70 || Index==76 || Index==77 || Index==82) && IsPlayer() && (PendingInput || WaitingTick>=0)) MenuMessage=TEXT("本步行动已提交");
        else if (Index==67 && Witness.IsEmpty()) MenuMessage=TEXT("附近暂时没有可以询问的居民");
        else if (Role==3 && Index==65) D->SelectMode(1);
        else if (Index<70 && (Role==3 || Index==63) && !Keys.Contains(SelectedId)) MenuMessage=TEXT("请先选择地点");
        else if (D->Town->bLiveStale || IFileManager::Get().FileExists(*(Dir / TEXT("action.txt"))))
            MenuMessage=TEXT("等待世界同步");
        else
        {
            FString Target = Index==67 ? Witness : (Index>=70 || Index==66) ? FString() : SelectedId;
            if (Index>=100) Target=Roster[Index-100].Id;
            if (Index==94) Target=Witness;
            if (Index==82) Target=Witness+TEXT(" ")+Question;
            if (Index==67 && NotesOpen && Notebook.IsValidIndex(NoteIndex)) Target+=TEXT(" ")+Notebook[NoteIndex].Id;
            if (Index==77) Target=Witness+TEXT(" ")+Notebook[NoteIndex].Id;
            int32 SubmitTick=D->Town->LiveTick;
#if !UE_BUILD_SHIPPING
            // Reproduce a stale client without changing the authoritative clock.
            if (Index==82 && CheckStage==1 && FParse::Param(FCommandLine::Get(),TEXT("TWRetryCheck")))
                --SubmitTick;
#endif
            if (Write(TEXT("action.txt"), FString::Printf(TEXT("%d %d %s"),SubmitTick,Index>=100 ? 74 : Index,*Target)))
            {
                if (IsPlayer() && Index<100 && !(Index>=71 && Index<=73))
                {
                    WaitingTick=D->Town->LiveTick;
                    TalkSentAt=GetWorld()->GetTimeSeconds();
                    AwaitingActionReply=Item || Index==76 || Index==66;
                    AwaitedPeer=(Index==82 || Index==67 || Index==77 || Index==94) ? Witness : FString();
                    ReplyName=AwaitedPeer.IsEmpty() ? FString() : WitnessName;
                    Reply.Reset();
                    Bubble.Reset();
                    Conversation=Journal=false;
                    if (Index!=82) Question.Reset();
                    if ((Item && Index!=94) || Index==65 || Index==76) ObjectAction(Index);
                }
                Switching = (Index>=71 && Index<=73) || Index>=100;
                Picking=false;
                MenuMessage=Switching ? TEXT("切换身份…") : TEXT("正在提交…");
            }
        }
    }
}

void UDirectorDesk::CheckMenu()
{
    if (FScreenshotRequest::IsScreenshotRequested() || GetWorld()->GetTimeSeconds()<5.f) return;
    if (Showcase)
    {
        switch (CheckStage++)
        {
        case 0: MenuInput(1); break;
        case 1: MenuInput(30); break;
        case 2: MenuInput(5); break;
        case 3: MenuInput(43); break;
        case 5: MenuInput(5); break;
        }
        return;
    }
    const TCHAR* Names[] = {TEXT("Title"), TEXT("Population"), TEXT("Roles"), TEXT("Continue")};
    if (CheckStage==1) {MenuInput(1); MenuInput(30);}
    if (CheckStage==2) {MenuInput(5); MenuInput(42);}
    if (CheckStage==3) {MenuInput(4); MenuInput(4); MenuInput(2);}
    if (CheckStage==4)
    {
        UE_LOG(LogTemp, Display, TEXT("TW_MENU_OK"));
        FGenericPlatformMisc::RequestExit(false);
        return;
    }
    FScreenshotRequest::RequestScreenshot(ASandboxGameMode::EvidenceDir() / (FString(Names[CheckStage++])+TEXT(".png")), true, false);
}
