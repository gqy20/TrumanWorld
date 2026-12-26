#pragma once

#include "CoreMinimal.h"
#include "Blueprint/UserWidget.h"
#include "DirectorDesk.generated.h"

UCLASS()
class UDirectorDesk : public UUserWidget
{
    GENERATED_BODY()

    enum class EAction { Block, Lens, People, Places, Resident, Room, Close, News, Help, Page,
                         Workbench, Destination, Intervention, Duration, Review, Submit };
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
    FString SelectedId;
    int32 SelectedRoom = 0;
    int32 DurationTicks = 2;
    bool bOutage = false;
    bool bReview = false;
    bool bWritable = false;
    FString ReviewLocation, Pending, Receipt, LastOrder;
    double SentAt = 0;
    FString LocationId() const;
    bool CanSubmit() const;
    void Submit();
    void PollDesk();
    virtual void NativeConstruct() override;
    virtual void NativeDestruct() override;
    FTimerHandle DeskTimer;
    int32 CheckStage = 0;
    void CheckWorkbench();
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
public:
    void FollowSelection(const FString &Id)
    {
        if (Panel == EAction::Resident)
            SelectedId = Id;
    }
#if WITH_EDITOR
    void CheckControls();
#endif
};
