#include "DirectorDesk.h"
#if !UE_BUILD_SHIPPING
#include "Engine/GameViewportClient.h"
#include "Engine/World.h"
#include "GameFramework/PlayerController.h"
#include "InputKeyEventArgs.h"
#include "Misc/Base64.h"
#include "Misc/FileHelper.h"
#include "TimerManager.h"
#include "Widgets/Input/SEditableTextBox.h"

void UDirectorDesk::OffscreenInput(const FString& Directory)
{
    auto& Files = IFileManager::Get();
    if (Files.FileExists(*(Directory / TEXT("stop"))))
    {
        FGenericPlatformMisc::RequestExit(false);
        return;
    }
    const FString Path = Directory / TEXT("input");
    if (!Files.FileExists(*Path)) return;
    FString Line;
    if (!FFileHelper::LoadFileToString(Line, *Path)) return;
    TArray<FString> Args;
    Line.ParseIntoArrayWS(Args);
    if (Args.Num() < 2) return;
    auto* PC = GetOwningPlayer();
    if (Args[0] == TEXT("type"))
    {
        FString Value;
        if (ChatInput && FBase64::Decode(Args[1], Value) && Value.Len() <= 120)
            ChatInput->SetText(FText::FromString(ChatInput->GetText().ToString() + Value));
    }
    else if (Args[0] == TEXT("key"))
    {
        const int32 Code = FCString::Atoi(*Args[1]);
        const FKey Key = FInputKeyManager::Get().GetKeyFromCodes(Code, 0);
        if (ChatInput)
        {
            if (Key == EKeys::Enter) SubmitChat(ChatInput->GetText(), ETextCommit::OnEnter);
            else if (Key == EKeys::Escape) CloseChat();
            else if (Key == EKeys::BackSpace) ChatInput->SetText(FText::FromString(ChatInput->GetText().ToString().LeftChop(1)));
        }
        else if (Key.IsValid() && PC)
        {
            const auto Emit = [PC,Key](EInputEvent Event) {
                PC->InputKey(FInputKeyEventArgs(PC->GetWorld()->GetGameViewport()->Viewport,
                    FInputDeviceId::CreateFromInternalId(0), Key, Event, FPlatformTime::Cycles64()));
            };
            Emit(IE_Pressed);
            FTimerHandle Release;
            GetWorld()->GetTimerManager().SetTimer(Release, FTimerDelegate::CreateWeakLambda(PC,
                [Emit] { Emit(IE_Released); }), .12f, false);
        }
    }
    else if (Args.Num() >= 3 && !ChatInput)
    {
        const auto G = GetCachedGeometry();
        int32 Width, Height;
        PC->GetViewportSize(Width, Height);
        if (Width <= 0 || Height <= 0) return;
        const auto Size = G.GetLocalSize();
        const FVector2D Local(FCString::Atof(*Args[1])*Size.X/Width, FCString::Atof(*Args[2])*Size.Y/Height);
        const auto Point = G.LocalToAbsolute(Local);
        const bool Wheel = Args[0]==TEXT("scroll") && Args.Num()==4;
        const float Delta = Wheel ? FCString::Atof(*Args[3]) : 0.f;
        const TSet<FKey> Keys;
        const FPointerEvent Event(0, Point, G.LocalToAbsolute(Pointer), Keys,
            Wheel ? (Delta>0 ? EKeys::MouseScrollUp : EKeys::MouseScrollDown) : EKeys::LeftMouseButton,
            Delta, FModifierKeysState());
        NativeOnMouseMove(G,Event);
        if (Wheel) NativeOnMouseWheel(G,Event);
        if (Args[0]==TEXT("click"))
        {
            NativeOnMouseButtonDown(G,Event);
            NativeOnMouseButtonUp(G,Event);
        }
    }
    Files.Delete(*Path);
}
#endif
