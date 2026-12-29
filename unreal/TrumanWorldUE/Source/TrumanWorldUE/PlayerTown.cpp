#include "DirectorDesk.h"
#include "Widgets/Input/SEditableTextBox.h"
#include "TownDirector.h"
#include "SandboxGameMode.h"
#include "ResidentMotion.h"
#include "Animation/SkeletalMeshActor.h"
#include "Components/SkeletalMeshComponent.h"
#include "Dom/JsonObject.h"
#include "GameFramework/PlayerController.h"
#include "Engine/World.h"
#include "Misc/AutomationTest.h"

namespace
{
FVector PlayerWaypoint(FVector Start, FVector Delta, TFunctionRef<bool(const FVector&)> Clear)
{
    if (Clear(Start + Delta)) return Start + Delta;
    // Slide along a kerb instead of stopping on diagonal input.
    if (FMath::Abs(Delta.X) > 1 && FMath::Abs(Delta.Y) > 1)
    {
        const FVector Major = FMath::Abs(Delta.X) >= FMath::Abs(Delta.Y)
            ? FVector(Delta.X, 0, 0) : FVector(0, Delta.Y, 0);
        if (Clear(Start + Major)) return Start + Major;
        const FVector Minor = Start + (Delta - Major);
        if (Clear(Minor)) return Minor;
    }
    // A 28 cm lookahead is longer than one step. Stop within 1 cm of the boundary.
    double Free = 0, Blocked = 1;
    for (int I = 0; I < 5; ++I)
    {
        const double Middle = (Free + Blocked) * .5;
        if (Clear(Start + Delta * Middle)) Free = Middle;
        else Blocked = Middle;
    }
    return Start + Delta * Free;
}
}

#if WITH_DEV_AUTOMATION_TESTS
IMPLEMENT_SIMPLE_AUTOMATION_TEST(FPlayerWaypointTest, "TrumanWorld.Player.Waypoint",
    EAutomationTestFlags::ClientContext | EAutomationTestFlags::EngineFilter)

bool FPlayerWaypointTest::RunTest(const FString &Parameters)
{
    const FVector Start(0, 0, 3);
    auto Clear = [](const FVector& End) { return End.X < 9; };
    const FVector Stop = PlayerWaypoint(Start, FVector(28, 0, 0), Clear);
    TestTrue(TEXT("Stop short of a pole"), Stop.X >= 8 && Stop.X < 9);
    TestTrue(TEXT("Hold at the edge"), PlayerWaypoint(Stop, FVector(28, 0, 0), Clear).Equals(Stop));
    TestTrue(TEXT("Slide along the kerb"),
        PlayerWaypoint(Start, FVector(20, -19, 0), Clear).Equals(FVector(0, -19, 3)));
    TestTrue(TEXT("Reverse freely"),
        PlayerWaypoint(Start, FVector(-28, 0, 0), Clear).Equals(FVector(-28, 0, 3)));

    FPlayerWalkSync Sync{Start, 1.4, true};
    const FVector End(135, 0, 3);
    TestFalse(TEXT("Do not overwrite a delayed walk"), Sync.Ready(3, true, true, End));
    TestFalse(TEXT("Hold before losing an intermediate step"), Sync.CanAdvance(End));
    TestFalse(TEXT("Pace from bridge completion"), Sync.Ready(4, false, false, End));
    TestTrue(TEXT("Flush final step even after release"), Sync.Ready(4.3, false, false, End));
    Sync = {End, 4.7, true, true};
    TestFalse(TEXT("Do not echo a correction after stopping"),
        Sync.Ready(5, false, false, End + FVector(10, 0, 0)));
    TestFalse(TEXT("No duplicate at rest"), Sync.Ready(6, false, false, End));
    TestTrue(TEXT("A later walk can start elsewhere"), Sync.CanAdvance(Start));
    Sync = {End, 6.4, true, true};
    TestFalse(TEXT("Hold a short tap while stopping"), Sync.Ready(6.1, true, true, Start));
    TestFalse(TEXT("Pace the new tap on receipt"), Sync.Ready(6.5, false, false, Start));
    TestTrue(TEXT("Flush the new tap after release"), Sync.Ready(6.8, false, false, Start));
    return true;
}
#endif

void UDirectorDesk::ApplyPlayerFrame(ATownDirector& D, const FJsonObject& Scene)
{
    const TSharedPtr<FJsonObject>* Data = nullptr;
    if (!Scene.TryGetObjectField(TEXT("player"),Data)) return;
    const auto& P = **Data;
    FString Sky;
    if (P.TryGetStringField(TEXT("weather"),Sky) && (D.Town->Raining!=(Sky==TEXT("rain")) || D.Town->Overcast!=(Sky!=TEXT("clear"))))
    {
        D.Town->Raining=Sky==TEXT("rain");
        D.Town->Overcast=Sky!=TEXT("clear");
        const float Hour=D.Town->LastHour;
        D.Town->LastHour=-1;
        D.Town->SetTownHour(Hour);
    }
    const int32 Next = P.GetIntegerField(TEXT("role"));
    if (Guide && Next==3)
    {
        FString Site;
        if (P.TryGetStringField(TEXT("observed_outage"),Site) && D.Town->PublicPlaces.Contains(Site))
            OutageSite=Site;
    }
    const FString NextId=P.GetStringField(TEXT("id"));
    const bool Changed = Next != Role || NextId!=Controlled;
    if (Changed)
    {
        CloseChat();
        FullDesk=Conversation=Journal=false;
        ReplayLines.Reset();
        WatchPeer.Reset();
        Panel=EAction::Close;
        History.Reset();
        Pending.Reset();
        bWritable=bReview=HistoryAvailable=false;
        Receipt.Reset();
        LastOrder.Reset();
        TimelineLink.Reset();
        DialoguePages.Reset();
        ObjectFocus=0;
        WaitingTick=-1;
        Controlled=NextId;
        MenuMessage.Reset();
        NotesOpen=false;
        Reply.Reset();
        Question.Reset();
        NearbySite.Reset();
        NoteIndex=Neighbor=0;
        WalkSync={};
        D.Town->ShowInterior(TEXT(""));
        Drag = FKey();
        D.AutoFocus.Reset();
        D.HideOverlay = false;
        SetVisibility(ESlateVisibility::Visible);
        Steering = Switching = false;
        WalkYaw = 0;
        Role = Next;
        UE_LOG(LogTemp,Display,TEXT("TW_ROLE_APPLIED role=%d tick=%d"),Role,D.Town->LiveTick);
    }
    HomeSite = P.GetStringField(TEXT("site"));
    if (Changed || !D.Town->PublicPlaces.Contains(SelectedId)) SelectedId = HomeSite;
    auto Load = [&](const TCHAR* Key, TArray<FChoice>& Rows){
        Rows.Reset();
        const TArray<TSharedPtr<FJsonValue>>* Items=nullptr;
        if (!P.TryGetArrayField(Key,Items)) return;
        for (const auto& Value:*Items)
        {
            const auto Obj=Value->AsObject();
            if (Obj) Rows.Add(FChoice{Obj->GetStringField(TEXT("id")),Obj->GetStringField(TEXT("name"))});
        }
    };
    Load(TEXT("roster"),Roster);
    Load(TEXT("peers"),Neighbors);
    Load(TEXT("notes"),Notebook);
    NoteIndex=FMath::Clamp(NoteIndex,0,FMath::Max(0,Notebook.Num()-1));
    if (!Changed && !Witness.IsEmpty())
        Neighbor=Neighbors.IndexOfByPredicate([&](const FChoice& C){return C.Id==Witness;});
    const bool LostPeer=!Changed && Neighbor==INDEX_NONE && (Conversation || ChatInput.IsValid());
    if (LostPeer)
    {
        Conversation=false;
        CloseChat();
        MenuMessage=WitnessName+TEXT(" 已离开交谈范围，请重新选择居民");
    }
    SelectPeer();
    const bool NewTurn=ReadConversation(P,Changed);
    PlayerName=P.GetStringField(TEXT("name"));
    Work=P.GetStringField(TEXT("job"));
    Plan=P.GetStringField(TEXT("plan"));
    Balance=P.GetStringField(TEXT("balance"));
    ShopSite=P.GetStringField(TEXT("shop"));
    PlayerRoom=P.GetStringField(TEXT("room"));
    Vitals[0]=P.GetNumberField(TEXT("energy"));
    Vitals[1]=P.GetNumberField(TEXT("hunger"));
    Vitals[2]=P.GetNumberField(TEXT("social"));
    if (PausedWorld!=P.GetBoolField(TEXT("paused"))) MenuMessage.Reset();
    PausedWorld=P.GetBoolField(TEXT("paused"));
    OnSite=P.GetBoolField(TEXT("onsite"));
    Arriving=P.GetBoolField(TEXT("transit"));
    if (Entered && !P.GetBoolField(TEXT("entered"))) D.Town->ShowInterior(TEXT(""));
    if (Entered!=P.GetBoolField(TEXT("entered"))) { ObjectFocus=0; MenuMessage.Reset(); WatchPeer.Reset(); }
    Entered=P.GetBoolField(TEXT("entered"));
    const FString Answer=P.GetStringField(TEXT("reply"));
    if (WaitingTick>=0 && D.Town->LiveTick>WaitingTick && !P.GetBoolField(TEXT("pending")))
    {
        if (!NewTurn)
        {
            if (!AwaitedPeer.IsEmpty())
            {
                MenuMessage=TEXT("本步未收到对方回应，请检查距离和交谈记录");
                if (!Question.IsEmpty())
                {
                    FailedPeer=AwaitedPeer;
                    FailedWords=Question;
                }
                Question.Reset();
            }
            else if (AwaitingActionReply && !Answer.IsEmpty())
            {
                Reply=Answer;
                ReplyStart=GetWorld()->GetTimeSeconds();
            }
        }
        WaitingTick=-1;
        AwaitedPeer.Reset();
    }
    Finding = P.GetStringField(TEXT("feedback"));
    ClueCount = P.GetIntegerField(TEXT("count"));
    ClueTitle = P.GetStringField(TEXT("title"));
    ClueDetail = P.GetStringField(TEXT("detail"));
    PendingInput = P.GetBoolField(TEXT("pending"));
    if (IsPlayer())
    {
        const auto Id = P.GetStringField(TEXT("id"));
        const int32 I = D.CastList.IndexOfByPredicate([&](const auto& R){ return R.Id == Id; });
        if (I != INDEX_NONE)
        {
            D.Selected=I;
            // Possession cuts to the live street position. Do not inherit the NPC's unfinished commute.
            auto* Hero = Changed && !Entered && !Arriving ? D.ActorAt(I) : nullptr;
            auto* Motion = Hero ? Cast<UResidentMotion>(Hero->GetSkeletalMeshComponent()->GetAnimInstance()) : nullptr;
            if (Motion && Motion->Target.Z <= 6 && D.Town->StreetNav.Clear(Motion->Target, Motion->Target, {}))
            {
                Motion->Route.Reset();
                Motion->Expected = Motion->Target;
                Motion->StreetBarriers.Reset();
                Hero->SetActorLocation(Motion->Expected);
                UE_LOG(LogTemp, Display, TEXT("TW_PLAYER_LANDING position=%s"), *Motion->Expected.ToString());
            }
        }
    }
    if (Changed) D.SelectMode(IsPlayer() ? 3 : Role==1 ? 8 : 1);
    if (IsPlayer() && Entered && !PlayerRoom.IsEmpty())
        D.Town->FollowInterior(Controlled, PlayerRoom);
}

void UDirectorDesk::ShowStep(ATownDirector& D, double Seconds)
{
    const int32 Tick = D.Town->LiveTick;
    if (Seconds>310)
    {
        UE_LOG(LogTemp,Error,TEXT("TW_TOUR_TIMEOUT stage=%d tick=%d onsite=%d steering=%d pending_walk=%d"),
            CheckStage,Tick,OnSite,Steering,WalkSync.Pending);
        FGenericPlatformMisc::RequestExitWithStatus(false,1);
        return;
    }
    const double Age=Seconds-ShowAt;
    if (Switching || PendingInput || WaitingTick>=0 || (CheckStage!=26 && (D.LiveStatus!=TEXT("RUNNING") || D.Town->bLiveStale))) return;
    auto Send = [&](int32 Code) {
        UE_LOG(LogTemp,Display,TEXT("TW_TOUR_STEP stage=%d tick=%d input=%d"),CheckStage,Tick,Code);
        if (Code) MenuInput(Code);
        ShowAt=Seconds;
        ShowTick = Tick;
        ++CheckStage;
    };
    switch (CheckStage)
    {
    case 0: if (Seconds>3 && Role==3 && !HomeSite.IsEmpty()) Send(64); break;
    case 1: if (Tick>ShowTick && Role==3) Send(72); break;
    case 2: if (Role==2 && Seconds>10) Send(66); break;
    case 3: if (Tick>ShowTick && Role==2 && !Witness.IsEmpty()) Send(67); break;
    case 4:
        if (Tick>ShowTick && Age>2 && !Witness.IsEmpty())
        {
            DemoResident=Witness;
            ChoosePerson(Witness);
            Send(0);
        }
        break;
    case 5:
        if (Conversation && Age>1.5)
        {
            Send(75);
            if (ChatInput) ChatInput->SetText(FText::FromString(TEXT("你还记得刚才停电时发生了什么吗？")));
        }
        break;
    case 6:
        if (Age>2 && ChatInput)
        {
            const FText Words=ChatInput->GetText();
            SubmitChat(Words,ETextCommit::OnEnter);
            Send(0);
        }
        break;
    case 7: if (Tick>ShowTick && Age>2) {NoteIndex=Notebook.Num()-1; Send(78);} break;
    case 8: if (Age>1.5 && DemoResident==Witness) Send(77); break;
    case 9: if (Tick>ShowTick && Age>2) {MenuInput(78); Send(251);} break;
    case 10: if (Tick>ShowTick && Age>2 && DemoResident==Witness && Reply.Contains(TEXT("确认赴约"))) Send(253); break;
    case 11: if (Tick>ShowTick && Age>2 && Exchanges.Num() && Reply.StartsWith(TEXT("约好了"))) Send(96); break;
    case 12: if (Age>2.2) Send(95); break;
    case 13:
        // Wait for the last sample of each leg before changing direction or roles.
        if (Steering || WalkSync.Next > 0) break;
        if (ShowTick >= 0 && Age > 4 && Tick > ShowTick && !OnSite)
        {
            ShowTick = -1;
            ShowAt = Seconds;
        }
        else if (ShowTick < 0 && Age > 5 && OnSite) Send(74);
        break;
    case 14:
    {
        const int32 Target=Roster.IndexOfByPredicate([&](const FChoice& C){return C.Id==DemoResident;});
        if (Target!=INDEX_NONE)
        {
            ListPage=Target/6;
            if (Age>2) Send(100+Target);
        }
        break;
    }
    case 15: if (Role==4 && Tick>ShowTick && Age>3 && !ShopSite.IsEmpty()) {SelectedId=ShopSite; Send(63);} break;
    case 16: if (HomeSite==ShopSite && OnSite && !Arriving && Age>4) Send(80); break;
    case 17: if (Entered && Age>2) Send(204); break;
    case 18: if (Age>1.3) Send(90); break;
    case 19: if (Tick>ShowTick && Age>2 && Belongings.Num()) Send(93); break;
    case 20: if (Tick>ShowTick && Age>2) Send(200); break;
    case 21: if (Age>1.2) Send(92); break;
    case 22: if (Tick>ShowTick && Age>3) Send(91); break;
    case 23: if (Tick>ShowTick && Age>2 && Tick>=14) {MenuInput(203); Send(76);} break;
    case 24:
        if (Tick>ShowTick && Age>3)
        {
            if (Finding.StartsWith(TEXT("已购买咖啡"))) Send(80);
            else if (Finding.StartsWith(TEXT("本次未成交"))) { --CheckStage; Send(76); }
        }
        break;
    case 25: if (!Entered && Age>2) Send(81); break;
    case 26: if (PausedWorld && Age>2) Send(81); break;
    case 27: if (!PausedWorld && Age>2) Send(71); break;
    case 28: if (Role==1 && Age>4) Send(73); break;
    case 29: if (Role==3 && Age>3) Send(88); break;
    case 30: if (FullDesk && Age>1.5) Send(262); break;
    case 31: if (FullDesk && CanSubmit() && Age>2) {Submit(TEXT("speed"),8); Send(0);} break;
    case 32: if (Pending.IsEmpty() && Age>2) {Panel=EAction::Society; Send(0);} break;
    case 33: if (Age>3) {Panel=EAction::Timeline; Send(264);} break;
    case 34: if (Age>3) Send(88); break;
    case 35: if (!FullDesk && Age>2) Send(60); break;
    }
}

#if !UE_BUILD_SHIPPING
void UDirectorDesk::CheckGuide(ATownDirector& D)
{
    const int32 Tick=D.Town->LiveTick;
    switch (CheckStage)
    {
    case 0:
        if (Guide!=1) return;
        MenuInput(281);
        break;
    case 1:
        if (Guide!=2 || SelectedId.IsEmpty()) return;
        DemoResident=SelectedId;
        MenuInput(281);
        MenuInput(62);
        break;
    case 2:
        if (Guide!=3 || GuideRestored || SelectedId==DemoResident || OutageSite!=DemoResident) return;
        UE_LOG(LogTemp,Display,TEXT("TW_GUIDE_OUTAGE tick=%d"),Tick);
        break;
    case 3:
        if (Guide!=3 || !GuideRestored || OutageSite!=DemoResident) return;
        UE_LOG(LogTemp,Display,TEXT("TW_GUIDE_RESTORED tick=%d"),Tick);
        MenuInput(281);
        break;
    case 4:
        if (Guide!=5 || Witness.IsEmpty()) return;
        MenuInput(281);
        if (!ChatInput) return;
        SubmitChat(FText::FromString(FParse::Param(FCommandLine::Get(), TEXT("TWModelDialogue"))
            ? TEXT("你喜欢喝什么饮料？") : TEXT("刚才停电时发生了什么？")), ETextCommit::OnEnter);
        if (WaitingTick<0) return;
        break;
    case 5:
        if (Guide!=6 || Reply.IsEmpty() || Roster.IsEmpty()) return;
        MenuInput(281);
        if (!Picking) return;
        MenuInput(100);
        break;
    case 6:
        if (Guide!=7) return;
        MenuInput(281);
        break;
    case 7:
        if (Guide!=8) return;
        MenuInput(281);
        if (!FullDesk || Guide) return;
        UE_LOG(LogTemp,Display,TEXT("TW_GUIDE_OK tick=%d"),Tick);
        break;
    }
    ++CheckStage;
}
#endif

void UDirectorDesk::PlayerStep(ATownDirector& D)
{
    const double Now = GetWorld()->GetTimeSeconds();
    if (ShowStart<0) ShowStart=Now;
    const double Elapsed = Now-ShowStart;
    if (Showcase) ShowStep(D,Elapsed);
#if !UE_BUILD_SHIPPING
    if (Role==2 && CheckStage<4 && !PendingInput && WaitingTick<0 && !Switching &&
        D.LiveStatus==TEXT("RUNNING") && !D.Town->bLiveStale && !Witness.IsEmpty() &&
        FParse::Param(FCommandLine::Get(),TEXT("TWRetryCheck")))
    {
        const FString Followup=TEXT("你平时喜欢喝什么？");
        if (CheckStage==0 && Neighbors.Num()>=2)
        {
            DemoResident=Witness;
            MenuInput(250);
            if (WaitingTick>=0) ++CheckStage;
        }
        else if (CheckStage==1 && Witness==DemoResident && Speaker==Witness && !Reply.IsEmpty())
        {
            ShowTick=D.Town->LiveTick;
            Say(Followup);
            if (WaitingTick>=0) ++CheckStage;
        }
        else if (CheckStage==2 && FailedPeer==DemoResident && FailedWords==Followup &&
                 Reply.IsEmpty() && Bubble.IsEmpty() && Neighbors.Num()>=2)
        {
            ChoosePerson(DemoResident);
            if (Witness!=DemoResident) return;
            MenuInput(79);
            MenuInput(75);
            const bool Private=ChatInput && ChatInput->GetText().IsEmpty() && Witness!=DemoResident;
            CloseChat();
            ChoosePerson(DemoResident);
            MenuInput(75);
            if (!Private || !ChatInput || ChatInput->GetText().ToString()!=Followup)
            {
                UE_LOG(LogTemp,Error,TEXT("TW_RETRY_FAILED reason=draft"));
                return;
            }
            UE_LOG(LogTemp,Display,TEXT("TW_RETRY_DRAFT tick=%d"),D.Town->LiveTick);
            const FText Draft=ChatInput->GetText();
            SubmitChat(Draft,ETextCommit::OnEnter);
            if (WaitingTick>=0) ++CheckStage;
        }
        else if (CheckStage==3 && Speaker==DemoResident && FailedPeer.IsEmpty() &&
                 FailedWords.IsEmpty() && Question==Followup && !Reply.IsEmpty() &&
                 D.Town->LiveTick>ShowTick)
        {
            UE_LOG(LogTemp,Display,TEXT("TW_RETRY_OK tick=%d"),D.Town->LiveTick);
            ++CheckStage;
        }
    }
#endif
    if (Guide && !Switching)
    {
        if (Role==1) Guide=1;
        else if (Role==3)
        {
            if (Guide>=7) Guide=8;
            else
            {
                const auto* Outage=D.Town->PublicPlaces.Find(OutageSite);
                Guide=Outage ? 3 : 2;
                GuideRestored=Outage && !Outage->bPowerOutage;
            }
        }
        else if (Role==4) Guide=7;
        else if (Role==2)
        {
            if (HomeSite==OutageSite)
                if (const auto* Site=D.Town->PublicPlaces.Find(HomeSite))
                    GuideRestored=!Site->bPowerOutage;
            const bool Answered=Exchanges.ContainsByPredicate([](const FExchange& Turn) {
                return !Turn.Words.IsEmpty() && !Turn.Answer.IsEmpty();
            });
            Guide=Answered ? 6 : (ClueCount || GuideRestored || HomeSite!=OutageSite) ? 5 : 4;
        }
    }
#if !UE_BUILD_SHIPPING
    if (Guide && !Switching && !PendingInput && WaitingTick<0 && D.LiveStatus==TEXT("RUNNING") &&
        !D.Town->bLiveStale && FParse::Param(FCommandLine::Get(),TEXT("TWGuideCheck")))
        CheckGuide(D);
#endif
    if (ReplayLines.Num() && (Panel!=EAction::Timeline || Now-ReplayStart>=ReplayLines.Num()*2.5)) ReplayLines.Reset();
    if (!IsPlayer() || !D.CastList.IsValidIndex(D.Selected)) return;
    if (!WatchPeer.IsEmpty())
    {
        const int32 Target=D.CastList.IndexOfByPredicate([&](const auto& R){return R.Id==WatchPeer;});
        if (Target!=INDEX_NONE && D.ActorAt(Target) && !D.ActorAt(Target)->IsHidden() && !Entered)
        {
            D.Selected=Target;
            return;
        }
        WatchPeer.Reset();
    }
    if (D.CastList[D.Selected].Id!=Controlled)
    {
        const int32 Own=D.CastList.IndexOfByPredicate([&](const auto& R){return R.Id==Controlled;});
        if (Own==INDEX_NONE) return;
        D.Selected=Own;
    }
    auto* Hero = D.ActorAt(D.Selected);
    if (!Hero || Hero->IsHidden()) return;
    auto* Motion = Cast<UResidentMotion>(Hero->GetSkeletalMeshComponent()->GetAnimInstance());
    if (!Motion || Motion->Paused || D.Town->bLiveStale || PausedWorld || Arriving) return;
    PlayerControls(D,*Motion,Now);
    if (Entered || !D.Town->ActiveInterior().IsEmpty() || Picking || ChatInput || Switching || Conversation || Journal) return;
    auto Axis = [&](FKey A, FKey B) {
        return int(GetOwningPlayer()->IsInputKeyDown(A))-int(GetOwningPlayer()->IsInputKeyDown(B));
    };
    WalkYaw = FRotator::NormalizeAxis(WalkYaw + 120. * GetWorld()->GetDeltaSeconds() * Axis(EKeys::Right,EKeys::Left));
    FVector Input(Axis(EKeys::W,EKeys::S),Axis(EKeys::D,EKeys::A),0);
    const FVector Start = Motion->Expected;
    if (Showcase && CheckStage==13)
    {
        // Walk the apartment approach to the junction, then return on the same pavement.
        const FVector Mark = ShowTick >= 0 ? FVector(-550,-750,Start.Z) : FVector(-485,-1200,Start.Z);
        const bool NeedsLeg = ShowTick >= 0 ? OnSite : !OnSite;
        if ((Steering || NeedsLeg) && FVector::Dist2D(Mark,Start)>12)
            Input = Mark - Start;
    }
    NearbySite.Reset();
    double Distance=290;
    for (const auto& Pair : D.Town->PublicPlaces)
        if (auto* Center = D.PlaceTargets.Find(Pair.Value.Asset))
        {
            const double Gap = FVector::Dist2D(*Center,Start);
            if (Gap<Distance) { NearbySite=Pair.Key; Distance=Gap; }
        }
    if (Input.IsNearlyZero())
    {
        if (Steering)
        {
            Motion->Route.Reset();
            Motion->StreetBarriers.Reset();
            Motion->Facing=Hero->GetActorRotation().Yaw;
            UE_LOG(LogTemp,Display,TEXT("TW_PLAYER_STOP position=%s"),*Start.ToString());
        }
        Steering=false;
        return;
    }
    if (!WalkSync.CanAdvance(Start))
    {
        Motion->Route.Reset();
        return;
    }
    // Feed short waypoints to the same gait and avoidance code used by autonomous residents.
    const FVector Delta = FRotator(0,WalkYaw,0).RotateVector(Input.GetSafeNormal()) * 28.;
    D.Town->StreetBarriers(Start,Start,Motion->Barriers);
    const FVector Goal = PlayerWaypoint(Start, Delta, [&](const FVector& Point) {
        // The waterfront piers extend beyond the play.position bounds in app/sim/play.py.
        return Point.X >= -1470 && Point.X <= 1790 && FMath::Abs(Point.Y) <= 1940 &&
               D.Town->StreetNav.Clear(Start, Point, Motion->Barriers);
    });
    if (!Steering) UE_LOG(LogTemp,Display,TEXT("TW_PLAYER_WALK position=%s"),*Start.ToString());
    Steering=true;
    Motion->Route.Reset();
    Motion->StreetBarriers.Reset();
    if (!Goal.Equals(Start)) Motion->Route.Add(Goal);
    else Motion->Facing = Hero->GetActorRotation().Yaw;
}
