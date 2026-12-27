#include "DirectorDesk.h"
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
    const bool Changed = Next != Role || HomeSite.IsEmpty();
    if (Next != Role)
    {
        MenuMessage.Reset();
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
    Witness = P.GetStringField(TEXT("peer"));
    WitnessName = P.GetStringField(TEXT("peer_name"));
    Finding = P.GetStringField(TEXT("feedback"));
    ClueCount = P.GetIntegerField(TEXT("count"));
    ClueTitle = P.GetStringField(TEXT("title"));
    ClueDetail = P.GetStringField(TEXT("detail"));
    PendingInput = P.GetBoolField(TEXT("pending"));
    if (Role==2)
    {
        const auto Id = P.GetStringField(TEXT("id"));
        const int32 I = D.CastList.IndexOfByPredicate([&](const auto& R){ return R.Id == Id; });
        if (I != INDEX_NONE) D.Selected=I;
    }
    if (Changed) D.SelectMode(Role==2 ? 3 : Role==1 ? 8 : 1);
}

void UDirectorDesk::ShowStep(ATownDirector& D, double Seconds)
{
    const int32 Tick = D.Town->LiveTick;
    if (Seconds>85)
    {
        UE_LOG(LogTemp,Error,TEXT("TW_TOUR_TIMEOUT stage=%d"),CheckStage);
        FGenericPlatformMisc::RequestExitWithStatus(false,1);
        return;
    }
    if (Switching || PendingInput || D.LiveStatus!=TEXT("RUNNING") || D.Town->bLiveStale) return;
    auto Send = [&](int32 Code) {
        UE_LOG(LogTemp,Display,TEXT("TW_TOUR_STEP stage=%d tick=%d input=%d"),CheckStage,Tick,Code);
        MenuInput(Code);
        ShowTick = Tick;
        ++CheckStage;
    };
    switch (CheckStage)
    {
    case 0: if (Seconds>3 && Role==3 && !HomeSite.IsEmpty()) Send(64); break;
    case 1: if (Tick>ShowTick && Role==3) Send(72); break;
    case 2: if (Role==2 && Seconds>10) Send(66); break;
    case 3: if (Tick>ShowTick && Role==2 && !Witness.IsEmpty()) Send(67); break;
    case 4: if (Tick>ShowTick && Seconds>31) Send(71); break;
    case 5: if (Role==1 && Seconds>38) {D.SelectMode(1); ++CheckStage;} break;
    case 6: if (Seconds>43) Send(73); break;
    case 7: if (Role==3 && Seconds>49) Send(60); break;
    }
}

void UDirectorDesk::PlayerStep(ATownDirector& D)
{
    const double Now = GetWorld()->GetTimeSeconds();
    if (ShowStart<0) ShowStart=Now;
    const double Elapsed = Now-ShowStart;
    if (Showcase) ShowStep(D,Elapsed);
    if (Role!=2 || !D.CastList.IsValidIndex(D.Selected) || !D.Town->ActiveInterior().IsEmpty()) return;
    auto* Hero = D.ActorAt(D.Selected);
    if (!Hero || Hero->IsHidden()) return;
    auto* Motion = Cast<UResidentMotion>(Hero->GetSkeletalMeshComponent()->GetAnimInstance());
    if (!Motion || Motion->Paused || D.Town->bLiveStale) return;
    auto Axis = [&](FKey A, FKey B) {
        return int(GetOwningPlayer()->IsInputKeyDown(A))-int(GetOwningPlayer()->IsInputKeyDown(B));
    };
    WalkYaw += 2.4 * Axis(EKeys::Right,EKeys::Left);
    FVector Input(Axis(EKeys::W,EKeys::S),Axis(EKeys::D,EKeys::A),0);
    if (Showcase)
    {
        if (Elapsed>15 && Elapsed<17) Input.X=-1;
        if (Elapsed>18 && Elapsed<20) Input.Y=1;
        if (Elapsed>22 && Elapsed<25) WalkYaw+=1.4;
        if (Elapsed>26 && Elapsed<28) Input.X=-1;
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
