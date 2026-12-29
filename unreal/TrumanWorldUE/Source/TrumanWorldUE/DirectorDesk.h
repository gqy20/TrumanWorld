#pragma once

#include "CoreMinimal.h"
#include "Blueprint/UserWidget.h"
#include "ResidentBubbleMotion.h"
#include "DirectorDesk.generated.h"

class FJsonObject;
class UResidentMotion;

struct FPlayerWalkSync
{
    FVector Sent = FVector::ZeroVector;
    double Next = 0;
    bool Pending = false;
    bool Final = false;

    bool Ready(double Now, bool Busy, bool Steering, const FVector& Position);
    bool CanAdvance(const FVector& Position) const
    {
        // Leave room for one more 28 cm waypoint within the server's paced step.
        return Next == 0 || FVector::Dist2D(Position, Sent) < 120.;
    }
};

UCLASS()
class UDirectorDesk : public UUserWidget
{
    GENERATED_BODY()

    int32 MenuPage = 0, Population = 6, Slot = -1, Role = 0;
    int32 Guide = 0, DisplaySize = 0, DetailLevel = 1, FrameLimit = 1;
    bool DesktopPreview = false;
#if !UE_BUILD_SHIPPING
    void OffscreenInput(const FString& Directory);
#endif
    friend class ATownDirector;
    FString MenuMessage, HomeSite, Witness, WitnessName, Finding, ClueTitle, ClueDetail, NearbySite;
    bool Switching = false, Steering = false, Showcase = false, PendingInput = false;
    double ShowStart = -1, WalkYaw = 0;
    int32 ShowTick = -1, ClueCount = 0;
    void ApplyPlayerFrame(class ATownDirector& D, const FJsonObject& Scene);
    void PlayerStep(class ATownDirector& D);
    void ShowStep(class ATownDirector& D, double Seconds);
    bool GuideRestored=false;
#if !UE_BUILD_SHIPPING
    void CheckGuide(ATownDirector& D);
#endif
    TArray<FString> Saves;
    bool IsPlayer() const { return Role==2 || Role==4; }
    struct FChoice { FString Id, Name; };
    TArray<FChoice> Roster, Neighbors, Notebook;
    FString Controlled, PlayerName, Work, Plan, Balance, Reply, Question, PlayerRoom;
    bool LeavingMenu=false;
    FString FailedPeer, FailedWords, OutageSite;
    FString DialoguePeer, AwaitedPeer, ReplyName;
    double TalkSentAt = 0;
    bool AwaitingActionReply = false;
    struct FExchange { FString Id, Peer, Name, Words, Answer; int32 Tick; };
    TArray<FExchange> Exchanges;
    FString WatchPeer;
    TMap<FString,FString> Bonds;
    TArray<FString> Belongings;
    bool FullDesk=false, Conversation=false, Journal=false;
    int32 JournalOffset=0, WaitingTick=-1;
    FString Speaker, Bubble;
    double BubbleStart=-100.;
    bool ReadConversation(const FJsonObject& P, bool Changed);
    void ChoosePerson(const FString& Id);
    void Say(const FString& Words);
    FString DemoResident, ShopSite;
    double ShowAt = 0;
    FPlayerWalkSync WalkSync;
    double ReplyStart = 0;
    int32 ListPage = 0, NoteIndex = 0, Neighbor = 0;
    float Vitals[3] = {-1,-1,-1};
    bool Picking = false, NotesOpen = false, PausedWorld = false, OnSite = false;
    bool Arriving = false, Entered = false;
    TSharedPtr<class SEditableTextBox> ChatInput;
    TSharedPtr<class SWidget> ChatLayer;
    void OpenChat();
    void CloseChat();
    void SubmitChat(const FText& Value, ETextCommit::Type How);
    void PlayerControls(ATownDirector& D, UResidentMotion& Motion, double Now);
    void SelectPeer();
    bool MenuCheck = false;
    void MenuInput(int32 Index);
    void CheckMenu();
    enum class EAction { Menu, Block, Lens, People, Places, Resident, Room, Close, News, Help, Page,
                         Labels, Dialogue, TurnPage, Society, SocietyTab, SocietyPage, LotView,
                         Workbench, Destination, Intervention, Duration, Review, Submit,
                         Timeline, TimelineFilter, TimelinePage, Clock, Speed, History, HistoryPage, Cancel, ConfirmCancel };
    struct FOrder
    {
        FString Id, Location, Status, Reaction;
        bool Outage = false;
        int32 Start = 0, End = 0;
    };
    TArray<FOrder> History;
    FString CancelId;
    int32 HistoryPage = 0, TimelineFilter = 0, TimelinePage = 0;
    bool HistoryAvailable = false;
    void ReadHistory(const FString &Folder);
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
    int32 LabelMode = 0, TurnPage = 0;
    FString DialogueId;
    FString TimelineLink;
    // Freeze public captions while live updates continue to reorder the timeline.
    TArray<FChoice> ReplayLines;
    double ReplayStart=0;
    int32 SocietyTab = 0, SocietyPage = 0;
    mutable int32 SocietyPages = 1;
    TArray<FString> DialoguePages;
    mutable int32 LabelTick = INDEX_NONE;
    mutable double LabelStart = 0;
    mutable TMap<FString, TArray<FString>> BubblePages;
    mutable TMap<FString, FResidentBubbleMotion> BubbleMotion;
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
    void Submit(const FString &Kind, int32 QuarterSpeed = 0);
    bool TimeOrder = false;
    bool ControlCheck = false;
    int32 PausedTick = -1;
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
    bool ObjectClick(ATownDirector& D,FVector2D Screen);
    void ObjectAction(int32 Code);
    int32 ObjectFocus=0;
    void FollowSelection(const FString &Id)
    {
        if (Panel == EAction::Resident)
            SelectedId = Id;
    }
#if WITH_EDITOR
    void CheckControls();
#endif
};
