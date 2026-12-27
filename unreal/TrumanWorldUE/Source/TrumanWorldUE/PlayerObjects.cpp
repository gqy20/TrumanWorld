#include "DirectorDesk.h"
#include "TownDirector.h"
#include "SandboxGameMode.h"
#include "ResidentMotion.h"
#include "Animation/SkeletalMeshActor.h"
#include "Components/SkeletalMeshComponent.h"
#include "Engine/World.h"
#include "GameFramework/PlayerController.h"

bool UDirectorDesk::ObjectClick(ATownDirector& D,FVector2D Screen)
{
    auto* PC=GetOwningPlayer();
    const auto* Town=D.Town.Get();
    if (!PC || !Town || !IsPlayer() || Picking || Switching || ChatLayer) return false;
    #include "PlayerStations.inl"
    int32 Width=0,Height=0;
    PC->GetViewportSize(Width,Height);
    const double Scale=FMath::Min(Width/1040.,Height/630.);
    if (Scale<=0) return false;
    int32 Best=0;
    double Distance=46*Scale;
    for (const FFacility& Facility : Facilities)
    {
        FVector2D P;
        if (!PC->ProjectWorldLocationToScreen(Facility.Point,P,false)) continue;
        const double Gap=FVector2D::Distance(P,Screen);
        if (Gap<Distance) { Best=Facility.Key; Distance=Gap; }
    }
    ObjectFocus=Best;
    return Best!=0;
}

void UDirectorDesk::ObjectAction(int32 Code)
{
    if (!IsPlayer() || Picking || Switching || ChatLayer) return;
    if (Code>=200 && Code<=208)
    {
        ObjectFocus=ObjectFocus==Code ? 0 : Code;
        return;
    }
    auto* PC=GetOwningPlayer();
    auto* D=PC ? PC->GetHUD<ATownDirector>() : nullptr;
    if (!D || !D->Town.IsValid() || !Entered || !OnSite || Arriving ||
        D->Town->ActiveInterior()!=PlayerRoom || !D->CastList.IsValidIndex(D->Selected) ||
        D->CastList[D->Selected].Id!=Controlled) return;
    auto* Avatar=D->ActorAt(D->Selected);
    auto* Motion=Avatar ? Cast<UResidentMotion>(Avatar->GetSkeletalMeshComponent()->GetAnimInstance()) : nullptr;
    if (!Motion) return;
    Motion->UseFacility(Code,ObjectFocus,PlayerRoom,GetWorld()->GetTimeSeconds());
}
