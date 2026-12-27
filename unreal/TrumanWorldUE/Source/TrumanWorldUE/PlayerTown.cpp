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

void UDirectorDesk::ApplyPlayerFrame(ATownDirector& D, const FJsonObject& Scene)
{
    const TSharedPtr<FJsonObject>* Data = nullptr;
    if (!Scene.TryGetObjectField(TEXT("player"),Data)) return;
    const auto& P = **Data;
    const int32 Next = P.GetIntegerField(TEXT("role"));
    const FString NextId=P.GetStringField(TEXT("id"));
    const bool Changed = Next != Role || NextId!=Controlled;
    if (Changed)
    {
        CloseChat();
        Controlled=NextId;
        MenuMessage.Reset();
        NotesOpen=false;
        Reply.Reset();
        Question.Reset();
        NearbySite.Reset();
        NoteIndex=Neighbor=0;
        NextPosition=0;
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
    SelectPeer();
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
    if (Entered!=P.GetBoolField(TEXT("entered"))) MenuMessage.Reset();
    Entered=P.GetBoolField(TEXT("entered"));
    const FString Answer=P.GetStringField(TEXT("reply"));
    if (Reply!=Answer) {Reply=Answer; ReplyStart=GetWorld()->GetTimeSeconds();}
    Finding = P.GetStringField(TEXT("feedback"));
    ClueCount = P.GetIntegerField(TEXT("count"));
    ClueTitle = P.GetStringField(TEXT("title"));
    ClueDetail = P.GetStringField(TEXT("detail"));
    PendingInput = P.GetBoolField(TEXT("pending"));
    if (IsPlayer())
    {
        const auto Id = P.GetStringField(TEXT("id"));
        const int32 I = D.CastList.IndexOfByPredicate([&](const auto& R){ return R.Id == Id; });
        if (I != INDEX_NONE) D.Selected=I;
    }
    if (Changed) D.SelectMode(IsPlayer() ? 3 : Role==1 ? 8 : 1);
    if (IsPlayer() && Entered && !PlayerRoom.IsEmpty())
        D.Town->FollowInterior(Controlled, PlayerRoom);
}

void UDirectorDesk::ShowStep(ATownDirector& D, double Seconds)
{
    const int32 Tick = D.Town->LiveTick;
    if (Seconds>200)
    {
        UE_LOG(LogTemp,Error,TEXT("TW_TOUR_TIMEOUT stage=%d"),CheckStage);
        FGenericPlatformMisc::RequestExitWithStatus(false,1);
        return;
    }
    const double Age=Seconds-ShowAt;
    if (Switching || PendingInput || (CheckStage!=16 && (D.LiveStatus!=TEXT("RUNNING") || D.Town->bLiveStale))) return;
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
            Send(75);
            if (ChatInput) ChatInput->SetText(FText::FromString(TEXT("你还记得刚才停电时发生了什么吗？")));
        }
        break;
    case 5:
        if (Age>2 && ChatInput)
        {
            const FText Words=ChatInput->GetText();
            SubmitChat(Words,ETextCommit::OnEnter);
            Send(0);
        }
        break;
    case 6: if (Tick>ShowTick && Age>3) {NoteIndex=Notebook.Num()-1; Send(78);} break;
    case 7: if (Age>2 && DemoResident==Witness) Send(77); break;
    case 8: if (Tick>ShowTick && Age>2) Send(78); break;
    case 9: if (Age>5) Send(74); break;
    case 10:
    {
        const int32 Target=Roster.IndexOfByPredicate([&](const FChoice& C){return C.Id==DemoResident;});
        if (Target!=INDEX_NONE)
        {
            ListPage=Target/6;
            if (Age>2) Send(100+Target);
        }
        break;
    }
    case 11: if (Role==4 && Age>3 && !ShopSite.IsEmpty()) {SelectedId=ShopSite; Send(63);} break;
    case 12: if (HomeSite==ShopSite && OnSite && !Arriving && Age>4) Send(80); break;
    case 13: if (Entered && Age>3 && Tick>=14) Send(76); break;
    case 14:
        if (Tick>ShowTick && Age>4)
        {
            if (Finding.StartsWith(TEXT("已购买咖啡"))) Send(80);
            else if (Finding.StartsWith(TEXT("本次未成交"))) { --CheckStage; Send(76); }
        }
        break;
    case 15: if (!Entered && Age>2) Send(81); break;
    case 16: if (PausedWorld && Age>2) Send(81); break;
    case 17: if (!PausedWorld && Age>2) Send(71); break;
    case 18: if (Role==1 && Age>4) Send(73); break;
    case 19: if (Role==3 && Age>4) Send(60); break;
    }
}

void UDirectorDesk::PlayerStep(ATownDirector& D)
{
    const double Now = GetWorld()->GetTimeSeconds();
    if (ShowStart<0) ShowStart=Now;
    const double Elapsed = Now-ShowStart;
    if (Showcase) ShowStep(D,Elapsed);
    if (!IsPlayer() || !D.CastList.IsValidIndex(D.Selected)) return;
    auto* Hero = D.ActorAt(D.Selected);
    if (!Hero || Hero->IsHidden()) return;
    auto* Motion = Cast<UResidentMotion>(Hero->GetSkeletalMeshComponent()->GetAnimInstance());
    if (!Motion || Motion->Paused || D.Town->bLiveStale || PausedWorld || Arriving) return;
    PlayerControls(D,*Motion,Now);
    if (Entered || !D.Town->ActiveInterior().IsEmpty() || Picking || ChatInput || Switching) return;
    auto Axis = [&](FKey A, FKey B) {
        return int(GetOwningPlayer()->IsInputKeyDown(A))-int(GetOwningPlayer()->IsInputKeyDown(B));
    };
    WalkYaw += 2.4 * Axis(EKeys::Right,EKeys::Left);
    FVector Input(Axis(EKeys::W,EKeys::S),Axis(EKeys::D,EKeys::A),0);
    if (Showcase && CheckStage==9)
    {
        const double Age=Elapsed-ShowAt;
        if (Age<1.8) Input.X=-1;
        else if (Age>2.3 && Age<4.1) Input.X=1;
    }
    const FVector Start = Motion->Expected;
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
            Motion->Facing=Hero->GetActorRotation().Yaw;
            UE_LOG(LogTemp,Display,TEXT("TW_PLAYER_STOP position=%s"),*Start.ToString());
        }
        Steering=false;
        return;
    }
    // Feed short waypoints to the same gait and avoidance code used by autonomous residents.
    const FVector Delta = FRotator(0,WalkYaw,0).RotateVector(Input.GetSafeNormal()) * 28.;
    D.Town->StreetBarriers(Start,Start,Motion->Barriers);
    auto Clear = [&](const FVector& Point) {
        if (Point.X < -1470 || Point.X > 1790 || FMath::Abs(Point.Y)>1940) return false;
        for (const auto& B : Motion->Barriers)
            if (B.IsInsideXY(Point) && !B.IsInsideXY(Start)) return false;
        return true;
    };
    FVector Goal=Start+Delta;
    if (!Clear(Goal)) Goal=Start+FVector(Delta.X,0,0);
    if (!Clear(Goal) || Goal.Equals(Start)) Goal=Start+FVector(0,Delta.Y,0);
    if (!Steering) UE_LOG(LogTemp,Display,TEXT("TW_PLAYER_WALK position=%s"),*Start.ToString());
    Steering=true;
    Motion->Route.Reset();
    if (Clear(Goal) && !Goal.Equals(Start)) Motion->Route.Add(Goal);
}
