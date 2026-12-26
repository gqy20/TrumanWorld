#pragma once

#include "CoreMinimal.h"
#include "Blueprint/UserWidget.h"
#include "DirectorDesk.generated.h"

UCLASS()
class UDirectorDesk : public UUserWidget
{
    GENERATED_BODY()

    enum class EAction { Block, Lens, People, Places, Resident, Room, Close, News, Help, Page };
    struct FTarget
    {
        FBox2D Rect;
        EAction Action;
        int32 Index;
        FString Id;
        bool World;
    };
    mutable TArray<FTarget> Targets;
    EAction Panel = EAction::Close;
    bool News = true;
    int32 Page = 0;
    FVector2D Pointer = {-1, -1};
    FKey Drag;
    const FTarget *Hit(const FVector2D &Point) const;
    void Activate(const FTarget &Target);
    virtual int32 NativePaint(const FPaintArgs &, const FGeometry &, const FSlateRect &,
        FSlateWindowElementList &, int32, const FWidgetStyle &, bool) const override;
    virtual FReply NativeOnMouseButtonDown(const FGeometry &, const FPointerEvent &) override;
    virtual FReply NativeOnMouseButtonUp(const FGeometry &, const FPointerEvent &) override;
    virtual FReply NativeOnMouseMove(const FGeometry &, const FPointerEvent &) override;
    virtual FReply NativeOnMouseWheel(const FGeometry &, const FPointerEvent &) override;
    virtual void NativeOnMouseCaptureLost(const FCaptureLostEvent &) override;
#if WITH_EDITOR
public:
    void CheckControls();
#endif
};
