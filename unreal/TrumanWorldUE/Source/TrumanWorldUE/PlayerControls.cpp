#include "DirectorDesk.h"
#include "TownDirector.h"
#include "SandboxGameMode.h"
#include "ResidentMotion.h"
#include "Animation/SkeletalMeshActor.h"
#include "Components/SkeletalMeshComponent.h"
#include "Engine/GameViewportClient.h"
#include "Engine/World.h"
#include "GameFramework/PlayerController.h"
#include "Misc/FileHelper.h"
#include "Widgets/Input/SEditableTextBox.h"
#include "Widgets/Layout/SBox.h"
#include "Widgets/SOverlay.h"

void UDirectorDesk::SelectPeer()
{
    if (!Neighbors.IsValidIndex(Neighbor)) Neighbor=0;
    Witness=Neighbors.IsEmpty() ? FString() : Neighbors[Neighbor].Id;
    WitnessName=Neighbors.IsEmpty() ? FString() : Neighbors[Neighbor].Name;
}

void UDirectorDesk::OpenChat()
{
    if (ChatLayer || Picking || Switching) return;
    if (Witness.IsEmpty() || PendingInput || PausedWorld)
    {
        MenuMessage=Witness.IsEmpty() ? TEXT("请靠近居民后再交谈") : TEXT("请等待下一步");
        return;
    }
    auto* Viewport=GetWorld()->GetGameViewport();
    if (!Viewport) return;
    DialoguePeer=Witness;
    ChatLayer=SNew(SOverlay)
        + SOverlay::Slot().VAlign(VAlign_Center).HAlign(HAlign_Center)
        [
            SNew(SBox).WidthOverride(490).HeightOverride(50)
            [
                SAssignNew(ChatInput,SEditableTextBox)
                .HintText(FText::FromString(TEXT("向 ")+WitnessName+TEXT(" 说…    回车发送 · Esc 取消")))
                .Font(FCoreStyle::GetDefaultFontStyle("Regular",15))
                .RevertTextOnEscape(true)
                .OnTextCommitted_UObject(this,&UDirectorDesk::SubmitChat)
            ]
        ];
    Viewport->AddViewportWidgetContent(ChatLayer.ToSharedRef(),100);
    GetOwningPlayer()->SetInputMode(FInputModeUIOnly().SetWidgetToFocus(ChatInput));
}

void UDirectorDesk::CloseChat()
{
    if (!ChatLayer) return;
    TSharedPtr<SWidget> Removing=MoveTemp(ChatLayer);
    ChatInput.Reset();
    if (GetWorld() && GetWorld()->GetGameViewport())
        GetWorld()->GetGameViewport()->RemoveViewportWidgetContent(Removing.ToSharedRef());
    if (auto* PC=GetOwningPlayer()) PC->SetInputMode(FInputModeGameAndUI().SetHideCursorDuringCapture(false));
}

void UDirectorDesk::SubmitChat(const FText& Value, ETextCommit::Type How)
{
    if (!ChatLayer) return;
    FString Words=Value.ToString().TrimStartAndEnd();
    CloseChat();
    if (How!=ETextCommit::OnEnter || Words.IsEmpty()) return;
    if (DialoguePeer!=Witness || Words.Len()>120)
    {
        MenuMessage=TEXT("对方已离开，或消息超过 120 字");
        return;
    }
    Question=Words;
    MenuInput(82);
}

void UDirectorDesk::PlayerControls(ATownDirector& D, UResidentMotion& Motion, double Now)
{
    if (!Entered && (Steering || NextPosition>0) && (Now>=NextPosition || !Steering) &&
        (NextPosition==0 || FVector::Dist2D(Motion.Expected,SentPosition)>2.))
    {
        const FString Dir=ASandboxGameMode::EvidenceDir();
        if (Dir.IsEmpty()) return;
        const FString Path=Dir/TEXT("position.txt");
        const FString Line=FString::Printf(TEXT("%s %d %.3f %.3f"),*Controlled,D.Town->LiveTick,
                                          Motion.Expected.X,Motion.Expected.Y);
        if (FFileHelper::SaveStringToFile(Line,*(Path+TEXT(".tmp")),FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM) &&
            IFileManager::Get().Move(*Path,*(Path+TEXT(".tmp")),true))
            SentPosition=Motion.Expected;
        NextPosition=Now+.4;
    }
    if (!Steering) NextPosition=0;
    if (Steering || Witness.IsEmpty() || (!ChatInput && (Reply.IsEmpty() || Now-ReplyStart>5))) return;
    const int32 I = D.CastList.IndexOfByPredicate([&](const auto& R){return R.Id==Witness;});
    if (I==INDEX_NONE) return;
    const auto* Other=D.ActorAt(I);
    if (!Other || Other->IsHidden()) return;
    auto* PeerMotion=Cast<UResidentMotion>(Other->GetSkeletalMeshComponent()->GetAnimInstance());
    const FVector ToOther=Other->GetActorLocation()-Motion.Expected;
    if (PeerMotion && ToOther.Size2D()<450 && Motion.Route.IsEmpty() && PeerMotion->Route.IsEmpty())
    {
        Motion.Facing=ToOther.Rotation().Yaw-90;
        PeerMotion->Facing=Motion.Facing+180;
        PeerMotion->Talking=!ChatInput && Now-ReplyStart<3;
    }
}
