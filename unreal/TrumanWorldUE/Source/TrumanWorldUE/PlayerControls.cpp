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
    if (Witness.IsEmpty() || PendingInput || WaitingTick>=0 || PausedWorld)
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
                // Let Slate handle IME composition and Enter. Escape cancels in one press.
                .OnKeyDownHandler(FOnKeyDown::CreateWeakLambda(this,[this](const FGeometry&, const FKeyEvent& Key) {
                    if (Key.GetKey()!=EKeys::Escape) return FReply::Unhandled();
                    CloseChat();
                    return FReply::Handled();
                }))
                .OnTextCommitted_UObject(this,&UDirectorDesk::SubmitChat)
            ]
        ];
    if (FailedPeer==Witness)
    {
        ChatInput->SetText(FText::FromString(FailedWords));
        MenuMessage=TEXT("已恢复草稿，请核对交谈记录后再发送");
    }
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
    Words.ReplaceInline(TEXT("\r"),TEXT(" "));
    Words.ReplaceInline(TEXT("\n"),TEXT(" "));
    CloseChat();
    if (How!=ETextCommit::OnEnter || Words.IsEmpty()) return;
    Words.ReplaceInline(TEXT("\t"),TEXT(" "));
    if (DialoguePeer!=Witness || Words.Len()>120)
    {
        MenuMessage=TEXT("对方已离开，或消息超过 120 字");
        return;
    }
    Say(Words);
}

bool FPlayerWalkSync::Ready(double Now, bool Busy, bool Steering, const FVector& Position)
{
    // A new tap may start and finish while the previous stop is still in flight.
    if (Steering) Final = false;
    if (Busy) return false;
    if (Pending)
    {
        // Standing adjustments from the next server view are not player input.
        if (Final)
        {
            *this = {};
            return false;
        }
        Pending = false;
        // The bridge removes position.read after the POST. Pace from receipt, not file creation.
        Next = FMath::Max(Next, Now + .25);
    }
    if (Next > 0 && FVector::Dist2D(Position, Sent) <= 2.)
    {
        if (!Steering) Next = 0;
        return false;
    }
    return (Steering || Next > 0) && Now >= Next;
}

void UDirectorDesk::PlayerControls(ATownDirector& D, UResidentMotion& Motion, double Now)
{
    if (!Entered && (Steering || WalkSync.Next>0) && (WalkSync.Pending || Now>=WalkSync.Next))
    {
        const FString Dir=ASandboxGameMode::EvidenceDir();
        if (Dir.IsEmpty()) return;
        const FString Path=Dir/TEXT("position.txt");
        auto& Files=IFileManager::Get();
        const bool Busy=Files.FileExists(*Path) || Files.FileExists(*(Dir/TEXT("position.read")));
        if (WalkSync.Ready(Now, Busy, Steering, Motion.Expected))
        {
            const FString Line=FString::Printf(TEXT("%s %d %.3f %.3f"),*Controlled,D.Town->LiveTick,
                                              Motion.Expected.X,Motion.Expected.Y);
            if (FFileHelper::SaveStringToFile(Line,*(Path+TEXT(".tmp")),FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM) &&
                Files.Move(*Path,*(Path+TEXT(".tmp")),false))
                WalkSync={Motion.Expected,Now+.4,true,!Steering};
        }
    }
    if (Steering || Switching || !Motion.Route.IsEmpty()) return;
    const bool Answering=!ChatInput && !Bubble.IsEmpty() && Now-BubbleStart<5.;
    const bool Asking=WaitingTick>=0 && !Question.IsEmpty() && DialoguePeer==Witness;
    if (!ChatInput && !Conversation && !Answering && !Asking) return;
    const FString& Partner=ChatInput ? DialoguePeer : Answering ? Speaker : Witness;
    if (Partner.IsEmpty() || Partner==Controlled) return;
    const int32 I = D.CastList.IndexOfByPredicate([&](const auto& R){return R.Id==Partner;});
    if (I==INDEX_NONE) return;
    const auto* Other=D.ActorAt(I);
    if (!Other || Other->IsHidden()) return;
    auto* PeerMotion=Cast<UResidentMotion>(Other->GetSkeletalMeshComponent()->GetAnimInstance());
    const FVector ToOther=Other->GetActorLocation()-Motion.Expected;
    if (!PeerMotion || !PeerMotion->Route.IsEmpty() || FMath::Abs(ToOther.Z)>85 ||
        ToOther.SizeSquared2D()<1 || ToOther.SizeSquared2D()>350*350) return;
    Motion.LookAtPartner(ToOther,Asking && !Answering);
    PeerMotion->LookAtPartner(-ToOther,Answering && Now-BubbleStart<3.);
}
