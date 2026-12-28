#include "TownDirector.h"
#include "DirectorDesk.h"
#include "SandboxGameMode.h"
#include "ResidentMotion.h"
#include "Animation/AnimSequence.h"
#include "Animation/SkeletalMeshActor.h"
#include "Camera/CameraActor.h"
#include "Camera/CameraComponent.h"
#include "Components/InputComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Components/SkeletalMeshComponent.h"
#include "Engine/Canvas.h"
#include "Engine/Engine.h"
#include "Engine/SkeletalMesh.h"
#include "Engine/StaticMeshActor.h"
#include "EngineUtils.h"
#include "Engine/World.h"
#include "UnrealClient.h"
#include "GameFramework/PlayerController.h"
#include "InputCoreTypes.h"
#include "Json.h"
#include "TimerManager.h"

DEFINE_LOG_CATEGORY_STATIC(LogTownDirector, Log, All);

namespace
{
const TCHAR *ShotNames[] = {TEXT(""), TEXT("Island"), TEXT("Free camera"), TEXT("Follow"),
    TEXT("Portrait"), TEXT("Dialogue"), TEXT("Cutaway"), TEXT("Street"), TEXT("Activity")};

struct FDemoCue
{
    int32 Start, Shot;
    const TCHAR *Label, *Room, *Action, *Mark;
    const TCHAR *Partner = nullptr, *Reply = nullptr, *SecondMark = nullptr;
};

// Authored shots only. This sequence never sends messages to the simulation.
constexpr FDemoCue Story[] = {
    {0,1,TEXT("First light"),TEXT(""),TEXT("idle"),TEXT("home")},
    {40,6,TEXT("A morning at home"),TEXT("Home"),TEXT("think"),TEXT("bed")},
    {57,6,TEXT("Breakfast"),TEXT("Home"),TEXT("use_object"),TEXT("kitchen"),TEXT("spouse"),TEXT("sit"),TEXT("table")},
    {80,6,TEXT("See you tonight"),TEXT("Home"),TEXT("wave"),TEXT("entry"),TEXT("spouse"),TEXT("talk"),TEXT("kitchen")},
    {100,5,TEXT("A familiar face"),TEXT(""),TEXT("wave"),TEXT("home"),TEXT("neighbor"),TEXT("talk"),TEXT("garden")},
    {126,3,TEXT("Across town"),TEXT(""),TEXT("walk"),TEXT("home")},
    {150,6,TEXT("The corner cafe"),TEXT("Cafe"),TEXT("queue"),TEXT("queue"),TEXT("alice"),TEXT("use_object"),TEXT("service")},
    {179,6,TEXT("The usual"),TEXT("Cafe"),TEXT("talk"),TEXT("queue"),TEXT("alice"),TEXT("carry"),TEXT("service")},
    {202,6,TEXT("A coffee break"),TEXT("Cafe"),TEXT("drink"),TEXT("window"),TEXT("alice"),TEXT("wave"),TEXT("service")},
    {221,6,TEXT("A seat by the window"),TEXT("Cafe"),TEXT("sit"),TEXT("window"),TEXT("bob"),TEXT("sit"),TEXT("chair")},
    {240,3,TEXT("To the harbor office"),TEXT(""),TEXT("walk"),TEXT("cafe")},
    {260,6,TEXT("Desk duty"),TEXT("Office"),TEXT("sit"),TEXT("desk"),TEXT("bob"),TEXT("sit"),TEXT("chair")},
    {283,6,TEXT("An incoming call"),TEXT("Office"),TEXT("phone"),TEXT("phone"),TEXT("bob"),TEXT("use_object"),TEXT("printer")},
    {300,4,TEXT("A note in the square"),TEXT(""),TEXT("read"),TEXT("plaza")},
    {334,5,TEXT("Comparing notes"),TEXT(""),TEXT("talk"),TEXT("plaza"),TEXT("friend"),TEXT("think"),TEXT("east")},
    {360,7,TEXT("A change of plans"),TEXT(""),TEXT("phone"),TEXT("cafe")},
    {386,4,TEXT("Something feels different"),TEXT(""),TEXT("surprised"),TEXT("cafe")},
    {420,5,TEXT("A second encounter"),TEXT(""),TEXT("think"),TEXT("plaza"),TEXT("neighbor"),TEXT("talk"),TEXT("east")},
    {450,6,TEXT("A visit downtown"),TEXT("Flat"),TEXT("talk"),TEXT("entry"),TEXT("friend"),TEXT("read"),TEXT("sofa")},
    {480,5,TEXT("On the promenade"),TEXT(""),TEXT("talk"),TEXT("shore"),TEXT("friend"),TEXT("wave"),TEXT("bench")},
    {508,3,TEXT("Last light on the water"),TEXT(""),TEXT("think"),TEXT("pier")},
    {540,6,TEXT("Back home"),TEXT("Home"),TEXT("sit"),TEXT("sofa"),TEXT("spouse"),TEXT("read"),TEXT("table")},
    {570,1,TEXT("Night falls"),TEXT(""),TEXT("idle"),TEXT("home")}
};
static_assert([] {
    int32 Previous = -1;
    for (const auto &Beat : Story)
    {
        if (Beat.Start <= Previous || Beat.Start >= 600 || Beat.Shot < 1 || Beat.Shot > 8)
            return false;
        Previous = Beat.Start;
    }
    return true;
}());

// Hide teleports and set changes, but keep uninterrupted coverage at the same marks.
bool StoryCut(int32 Index)
{
    if (Index <= 0 || Index >= UE_ARRAY_COUNT(Story))
        return false;
    const auto &Before = Story[Index-1];
    const auto &After = Story[Index];
    if (After.Start == 100 || After.Start == 150 || After.Start == 240)
        return false;
    return Before.Shot != After.Shot || FCString::Strcmp(Before.Room, After.Room) != 0 ||
           FCString::Strcmp(Before.Mark, After.Mark) != 0 ||
           FCString::Strcmp(Before.SecondMark ? Before.SecondMark : TEXT(""),
                            After.SecondMark ? After.SecondMark : TEXT("")) != 0;
}
}

bool ASandboxGameMode::InitDirector(const TSharedPtr<FJsonObject> &Scene, ACameraActor *Camera,
                                    const TMap<FString, ASkeletalMeshActor *> &Agents)
{
    if (!FParse::Param(FCommandLine::Get(), TEXT("TWDemo")) &&
        !FParse::Param(FCommandLine::Get(), TEXT("TWDirector")))
        return true;
    auto *Player = GetWorld()->GetFirstPlayerController();
    if (!Player || Agents.IsEmpty())
        return false;
    for (const auto &Pair : Agents)
        WorldAgents.Add(Pair.Key, Pair.Value);
    Player->ClientSetHUD(ATownDirector::StaticClass());
    auto *Director = Player->GetHUD<ATownDirector>();
    return Director && Director->Start(this, Camera, Scene);
}

ASkeletalMeshActor *ATownDirector::ActorAt(int32 Index) const
{
    return Town->WorldAgents.FindRef(CastList[Index].Id).Get();
}

bool ATownDirector::Start(ASandboxGameMode *OwnerTown, ACameraActor *Lens, const TSharedPtr<FJsonObject> &Scene)
{
    Town = OwnerTown;
    Camera = Lens;
    Script = FParse::Param(FCommandLine::Get(), TEXT("TWDemo"));
    int32 StartupTab = -1;
    if (FParse::Param(FCommandLine::Get(), TEXT("TWLive")))
        Mode = 8;
    else if (FParse::Value(FCommandLine::Get(), TEXT("TWSociety="), StartupTab) &&
             StartupTab == 4 && Town->TownSociety.IsValid() &&
             Town->TownSociety->HasField(TEXT("projects")) && !Town->Lots.IsEmpty())
        Mode = 2;
    if (Script && FParse::Param(FCommandLine::Get(), TEXT("TWStoryFilm")))
        FilmFrame = 0;
    if (Script && (FParse::Param(FCommandLine::Get(), TEXT("TWLive")) ||
                   FParse::Param(FCommandLine::Get(), TEXT("TWReplay"))))
        return false;
    FParse::Value(FCommandLine::Get(), TEXT("TWDemoSeconds="), Duration);
    if (!(Duration >= 1 && Duration <= 3600))
        return false;
    for (const auto &Value : Scene->GetArrayField(TEXT("items")))
    {
        auto Row = Value->AsObject();
        const FString Asset = Row->GetStringField(TEXT("asset"));
        if (Row->GetStringField(TEXT("kind")) == TEXT("place"))
        {
            const auto &P = Row->GetArrayField(TEXT("position"));
            Places.Add(Asset, FVector(P[0]->AsNumber(), P[1]->AsNumber(), P[2]->AsNumber()));
            FVector Target = Places.FindChecked(Asset);
            const TArray<TSharedPtr<FJsonValue>> *Offset;
            if (Row->TryGetArrayField(TEXT("display_offset"), Offset) && Offset->Num() == 3)
                Target += FVector((*Offset)[0]->AsNumber(), (*Offset)[1]->AsNumber(), (*Offset)[2]->AsNumber());
            PlaceTargets.Add(Asset, Target);
            continue;
        }
        const TSharedPtr<FJsonObject> *Clips = nullptr;
        if (!Row->TryGetObjectField(TEXT("clips"), Clips) && Script)
            return false;
        if (Asset == TEXT("truman"))
            Selected = CastList.Num();
        const FString Id = Row->GetStringField(TEXT("id"));
        const auto Avatar = Town->WorldAgents.FindRef(Id);
        if (!Avatar.IsValid())
            return false;
        CastList.Add(FResident{Id, Asset, Row->GetStringField(TEXT("action")),
                               Clips ? *Clips : nullptr, Avatar->GetActorTransform(), {}});
    }
    if (CastList.IsEmpty())
        return false;
    HeroIndex = Selected;
    if (!Script)
    {
        // Exterior meshes have no collision. Cache their bounds and skip facades hidden by cutaways.
        for (TActorIterator<AStaticMeshActor> It(GetWorld()); It; ++It)
        {
            const FBox Bounds = It->GetComponentsBoundingBox(true);
            if (!Bounds.IsValid || Bounds.Max.Z < 130) continue;
            const FVector Size = Bounds.GetSize();
            if (Size.Z >= 90 || (Size.X >= 160 && Size.Y >= 160 && Bounds.Min.Z > 150))
                Blockers.Add(FBlocker{*It, Bounds});
        }
    }
    if (Script && CastList[HeroIndex].Name != TEXT("truman"))
        return false;
    EnableInput(GetOwningPlayerController());
    auto Bind = [&](FKey Key, auto Callback) {
        FInputKeyBinding Binding(FInputChord(Key), IE_Pressed);
        Binding.KeyDelegate.GetDelegateForManualSet().BindWeakLambda(this, Callback);
        InputComponent->KeyBindings.Add(MoveTemp(Binding));
    };
    int32 PlayRole = 0;
    FParse::Value(FCommandLine::Get(), TEXT("TWPlayRole="), PlayRole);
    if (PlayRole == 2) Mode = 3;
    if (!FParse::Param(FCommandLine::Get(), TEXT("TWMenu")))
    {
        int32 LensIndex = 0;
        for (const FKey &Key : {EKeys::One, EKeys::Two, EKeys::Three, EKeys::Four,
                                 EKeys::Five, EKeys::Six, EKeys::Seven, EKeys::Eight})
        {
            ++LensIndex;
            Bind(Key, [this,LensIndex] { if (!Desk || !Desk->IsPlayer()) SelectMode(LensIndex); });
        }
        Bind(EKeys::Tab, [this] {
            if (CastList.IsEmpty() || (Desk && Desk->IsPlayer()))
                return;
            Selected = (Selected + 1) % CastList.Num();
            if (Desk)
                Desk->FollowSelection(CastList[Selected].Id);
            SelectMode(3);
        });
        Bind(EKeys::H, [this] {
            HideOverlay = !HideOverlay;
            if (Desk)
                Desk->SetVisibility(HideOverlay ? ESlateVisibility::Collapsed : ESlateVisibility::Visible);
        });
    }
    if (PlayRole)
    {
        Bind(EKeys::E, [this] { if (Desk && Desk->IsPlayer()) Desk->MenuInput(66); });
        Bind(EKeys::T, [this] { if (Desk && Desk->IsPlayer()) Desk->MenuInput(75); });
        Bind(EKeys::B, [this] { if (Desk && Desk->IsPlayer()) Desk->MenuInput(76); });
        Bind(EKeys::J, [this] { if (Desk && Desk->IsPlayer()) Desk->MenuInput(78); });
        Bind(EKeys::P, [this] { if (Desk) Desk->MenuInput(81); });
        Bind(EKeys::F, [this] { if (Desk && Desk->IsPlayer()) Desk->MenuInput(67); });
    }
    Bind(EKeys::SpaceBar, [this] {
        if (Script)
        {
            Paused = !Paused;
            for (int32 I = 0; I < CastList.Num(); ++I)
                if (auto *Avatar = ActorAt(I))
                    Avatar->GetSkeletalMeshComponent()->bPauseAnims = Paused;
        }
    });
    UE_LOG(LogTownDirector, Display, TEXT("TW_DIRECTOR_READY scripted=%d residents=%d duration=%.1f"),
           Script, CastList.Num(), Duration);
    if (Script && !Stage(0))
        return false;
    if (!Town->ActiveInterior().IsEmpty())
        Mode = 6;
    if (!Script)
    {
        auto *Player = GetOwningPlayerController();
        Desk = CreateWidget<UDirectorDesk>(Player);
        if (!Desk)
            return false;
        Desk->SetVisibility(ESlateVisibility::Visible);
        Desk->ForceVolatile(true);
        Desk->AddToViewport();
        Player->SetShowMouseCursor(true);
        Player->SetInputMode(FInputModeGameAndUI().SetHideCursorDuringCapture(false)
            .SetLockMouseToViewportBehavior(EMouseLockMode::DoNotLock));
        UE_LOG(LogTownDirector, Display, TEXT("TW_DESK_READY residents=%d places=%d"), CastList.Num(), PlaceTargets.Num());
#if WITH_EDITOR
        if (FParse::Param(FCommandLine::Get(), TEXT("TWDeskCheck")))
            Desk->CheckControls();
#endif
    }
    GetWorldTimerManager().SetTimer(Clock, this, &ATownDirector::Advance, 1.f / 30, true);
    return true;
}

namespace
{
struct FDirectorShot
{
    FString Focus, Peer;
    int32 Priority = 0;
    bool StorySelected = false;
};

// Use the incoming scene for both cutaway and camera, even before UE has applied the frame.
FDirectorShot PickShot(const FJsonObject &Scene, const FString &Previous, double Elapsed)
{
    FDirectorShot Shot, Current;
    int32 Best = -1, CurrentRank = -1;
    const TArray<TSharedPtr<FJsonValue>> *Events = nullptr;
    FString Lead, Listener;
    bool Outing = false;
    if (Scene.TryGetArrayField(TEXT("story"), Events) && !Events->IsEmpty())
    {
        const TSharedPtr<FJsonObject> *Latest = nullptr;
        int32 Tick;
        if (Events->Last()->TryGetObject(Latest) && (*Latest)->TryGetNumberField(TEXT("tick"), Tick)
            && Tick == Scene.GetIntegerField(TEXT("tick")))
        {
            (*Latest)->TryGetStringField(TEXT("actor_id"), Lead);
            (*Latest)->TryGetStringField(TEXT("target_id"), Listener);
            FString Link;
            Outing = (*Latest)->TryGetStringField(TEXT("outing_id"), Link) && !Link.IsEmpty();
        }
    }
    for (const auto &Value : Scene.GetArrayField(TEXT("items")))
    {
        const auto Row = Value->AsObject();
        if (!Row || Row->GetStringField(TEXT("kind")) != TEXT("agent"))
            continue;
        const FString Id = Row->GetStringField(TEXT("id"));
        FString Intent, Resource, Other;
        Row->TryGetStringField(TEXT("intent"), Intent);
        Row->TryGetStringField(TEXT("resource_id"), Resource);
        Row->TryGetStringField(TEXT("face_peer"), Other);
        const FString Action = Row->GetStringField(TEXT("action"));
        const bool Using = !Resource.IsEmpty() && (Action == TEXT("drink") || Action == TEXT("use_object"));
        const bool Narrated = Lead == Id;
        if (Narrated && !Listener.IsEmpty())
            Other = Listener;
        const int32 Score = Using ? 5 :
            (Narrated || Intent == TEXT("talk") || Action == TEXT("talk")) && !Other.IsEmpty() ? 4 :
            Action == TEXT("walk") ? 2 : Narrated ? 3 : Action == TEXT("sit") ? 1 : Action == TEXT("idle") ? 0 : 3;
        const int32 Rank = Narrated && Outing ? 8 : Using ? 7 : Narrated ? 6 : Score;
        if (Id == Previous)
        {
            Current = {Id, Other, Score, Narrated};
            CurrentRank = Rank;
        }
        if (Rank > Best || (Rank == Best && Id == Previous))
        {
            Best = Rank;
            Shot = {Id, Other, Score, Narrated};
        }
    }
    if (Shot.Focus != Previous && Shot.Peer != Previous && StoryCamera::KeepSubject(Elapsed, CurrentRank, Best))
        return Current;
    return Shot;
}
}

void ATownDirector::ApplyLiveFrame(const TSharedPtr<FJsonObject> &Scene)
{
    LiveStatus = Scene->GetStringField(TEXT("status")).ToUpper();
    LiveClock = TEXT("--:--");
    double Hour;
    if (Scene->TryGetNumberField(TEXT("hour"), Hour) && Hour >= 0 && Hour < 24)
    {
        const int32 Minutes = FMath::RoundToInt(Hour * 60.) % 1440;
        LiveClock = FString::Printf(TEXT("%02d:%02d"), Minutes / 60, Minutes % 60);
    }

    // Follow the accepted simulation frame even in free camera and interior views.
    FString Focus = CastList.IsValidIndex(Selected) ? CastList[Selected].Id : FString();
    const auto Shot = PickShot(*Scene, AutoFocus.IsEmpty() ? Focus : AutoFocus,
                               GetWorld()->GetTimeSeconds() - LastSubjectChange);
    if (AutoFocus != Shot.Focus)
        LastSubjectChange = GetWorld()->GetTimeSeconds();
    AutoFocus = Shot.Focus;
    const int32 Priority = Shot.Priority;
    TArray<FResident> Next;
    for (const auto &Value : Scene->GetArrayField(TEXT("items")))
    {
        const auto Row = Value->AsObject();
        if (Row->GetStringField(TEXT("kind")) != TEXT("agent"))
            continue;
        const FString Id = Row->GetStringField(TEXT("id"));
        const FString Action = Row->GetStringField(TEXT("action"));
        FString Intent, Conversation;
        if (Row->TryGetStringField(TEXT("intent"), Intent) && (Intent == TEXT("talk") || Intent == TEXT("listen")))
            Row->TryGetStringField(TEXT("interaction_id"), Conversation);
        Next.Add(FResident{Id, Row->GetStringField(TEXT("asset")), Action, nullptr,
                           FTransform::Identity, MoveTemp(Conversation)});
    }
    CastList = MoveTemp(Next);
    StoryLines.Reset();
    const TArray<TSharedPtr<FJsonValue>> *Events = nullptr;
    FString Lead, Latest;
    int32 LatestTick = -1;
    if (Scene->TryGetArrayField(TEXT("story"), Events))
    {
        for (int32 I = FMath::Max(0, Events->Num()-4); I < Events->Num(); ++I)
        {
            const TSharedPtr<FJsonObject> *Event = nullptr;
            if (!(*Events)[I]->TryGetObject(Event))
                continue;
            int32 Tick;
            FString Actor, Kind, Id;
            if (!(*Event)->TryGetNumberField(TEXT("tick"), Tick) || Tick < 0 || Tick > Town->LiveTick ||
                !(*Event)->TryGetStringField(TEXT("actor_id"), Actor) ||
                !(*Event)->TryGetStringField(TEXT("event_type"), Kind) ||
                !(*Event)->TryGetStringField(TEXT("id"), Id))
                continue;
            auto *Resident = CastList.FindByPredicate([&](const FResident &R) { return R.Id == Actor; });
            if (!Resident)
                continue;
            FString Name, Target, Location, Words;
            (*Event)->TryGetStringField(TEXT("actor_name"), Name);
            (*Event)->TryGetStringField(TEXT("target_name"), Target);
            (*Event)->TryGetStringField(TEXT("location_name"), Location);
            (*Event)->TryGetStringField(TEXT("text"), Words);
            if (Name.IsEmpty())
            {
                const auto *Profile = Town->PublicResidents.Find(Actor);
                Name = Profile && !Profile->Name.IsEmpty() ? Profile->Name : TEXT("未具名居民");
            }
            const auto* Chinese = StoryCamera::EventNames().Find(Kind);
            if (!Chinese)
                continue;
            FString Detail = *Chinese;
            if (Kind == TEXT("speech") && !Words.IsEmpty())
                Detail = Words;
            else if (!Target.IsEmpty() && Target != Name)
                Detail += TEXT("  /  ") + Target;
            else if (!Location.IsEmpty())
                Detail += TEXT("  /  ") + Location;
            StoryLines.Add(FString::Printf(TEXT("%d    %s     %s"), Tick, *Name, *Detail));
            Lead = Actor;
            Latest = Id;
            LatestTick = Tick;
        }
    }
    bool Closed = false;
    Scene->TryGetBoolField(TEXT("cafe_closed"), Closed);
    const bool Incident = Town->CafeBlackout || Closed;
    if (Incident || !Shot.StorySelected || Lead != Shot.Focus)
        StoryLines.Reset();
    else if (Mode == 8 && LatestTick >= 0 && Town->LiveTick - LatestTick <= 1)
    {
        if (Latest != LastEvent)
            UE_LOG(LogTownDirector, Display, TEXT("TW_LIVE_STORY tick=%d event=%s size=%d focus=%s"),
                   LatestTick, *Latest, StoryLines.Num(), *Lead);
        LastEvent = Latest;
    }
    const int32 Lens = Incident ? 7 : Priority == 4 ? 5 : Priority == 2 ? 3 : Priority ? 8 : 1;
    const FString Beat = Town->CafeBlackout ? TEXT("Cafe power outage") :
        Closed ? TEXT("Cafe closed") : Priority == 4 ? TEXT("Conversation") :
        Priority == 2 ? TEXT("On the move") : Priority ? TEXT("Daily activity") : TEXT("Town overview");
    if (Mode == 8 && !Incident && !AutoFocus.IsEmpty())
        Focus = AutoFocus;
    if (Mode == 8 && (Beat != LiveBeat || !CastList.IsValidIndex(Selected) || CastList[Selected].Id != Focus))
        UE_LOG(LogTownDirector, Display, TEXT("TW_AUTO_SHOT tick=%d lens=%d reason=%s focus=%s"),
               Town->LiveTick, Lens, *Beat, *Focus);
    LiveLens = Lens;
    LiveBeat = Beat;
    Peer = Shot.Peer;
    Selected = FMath::Max(0, CastList.IndexOfByPredicate([&](const FResident &R) { return R.Id == Focus; }));
    if (Desk && Desk->Role) Desk->ApplyPlayerFrame(*this, *Scene);
}

FString ATownDirector::FollowedResident(const TSharedPtr<FJsonObject> &Scene) const
{
    if (!Script && Mode == 8 && Scene)
    {
        bool Closed = false, Blackout = false;
        Scene->TryGetBoolField(TEXT("cafe_closed"), Closed);
        Scene->TryGetBoolField(TEXT("cafe_blackout"), Blackout);
        if (Closed || Blackout)
            return {};
        const FString Current = CastList.IsValidIndex(Selected) ? CastList[Selected].Id : FString();
        return PickShot(*Scene, AutoFocus.IsEmpty() ? Current : AutoFocus,
                        GetWorld()->GetTimeSeconds() - LastSubjectChange).Focus;
    }
    if (Mode == 8 && LiveLens == 7 && Town->ActiveInterior() != TEXT("Cafe"))
        return {};
    if (Script || !CastList.IsValidIndex(Selected) || (Mode != 3 && Mode != 4 && Mode != 5 && Mode != 8))
        return {};
    return CastList[Selected].Id;
}

void ATownDirector::SelectMode(int32 Next)
{
    if (!Script && Next != Mode && Next != 2)
        ExitFrames = 12;
    Zoom = 1.f;
    Mode = Next;
    if (Next == 8 && !AutoFocus.IsEmpty())
    {
        const int32 Found = CastList.IndexOfByPredicate([&](const FResident &R) { return R.Id == AutoFocus; });
        if (Found != INDEX_NONE)
            Selected = Found;
    }
    if (Mode == 6)
    {
        if (Town->ActiveInterior().IsEmpty())
            Town->ShowInterior(TEXT("Home"));
    }
    else if (!Town->ActiveInterior().IsEmpty() &&
             (!Town->AutoTownInterior() || FollowedResident().IsEmpty()))
        Town->ShowInterior(TEXT(""));
    if (!Script && Town->LiveTick >= 0 && (Mode == 3 || Mode == 4 || Mode == 5 || Mode == 8))
        Town->FollowInterior(FollowedResident());
    if (CastList.IsValidIndex(Selected))
        UE_LOG(LogTownDirector, Display, TEXT("TW_DIRECTOR_SHOT lens=%d id=%s"), Mode, *CastList[Selected].Id);
}

bool ATownDirector::Play(int32 I, const TCHAR *Action, bool SeatedRead)
{
    if (I == INDEX_NONE || !ActorAt(I) || !CastList[I].Clips)
        return false;
    FString Path;
    if (!CastList[I].Clips->TryGetStringField(Action, Path) ||
        !Path.StartsWith(TEXT("/Game/Generated/Automation/Characters/")) || Path.Contains(TEXT("..")))
        return false;
    auto *Clip = LoadObject<UAnimSequence>(nullptr, *Path);
    auto *Avatar = ActorAt(I);
    auto *Mesh = Avatar->GetSkeletalMeshComponent();
    if (!Clip || Clip->GetPlayLength() <= 0 || !Mesh->GetSkeletalMeshAsset() ||
        Clip->GetSkeleton() != Mesh->GetSkeletalMeshAsset()->GetSkeleton())
        return false;
    if (SeatedRead && !Play(I, TEXT("sit")))
        return false;
    if (!SeatedRead && !UResidentMotion::PlayScript(Mesh, Clip, Action))
        return false;
    auto *Motion = CastChecked<UResidentMotion>(Mesh->GetAnimInstance());
    Motion->Upper = SeatedRead ? Clip : nullptr;
    Motion->UpperTime = 0;
    Motion->UpperWeight = SeatedRead ? 1.f : 0.f;
    CastList[I].Action = Action;
    return true;
}

bool ATownDirector::Pose(const TCHAR *CastName, const TCHAR *Action, const TCHAR *Mark)
{
    const int32 I = CastList.IndexOfByPredicate([&](const FResident &R) { return R.Name == CastName; });
    const bool SeatedRead = (FCString::Strcmp(Action, TEXT("read")) == 0 &&
        (FCString::Strcmp(Mark, TEXT("sofa")) == 0 || FCString::Strcmp(Mark, TEXT("table")) == 0)) ||
        (FCString::Strcmp(Action, TEXT("drink")) == 0 && FCString::Strcmp(Mark, TEXT("window")) == 0);
    if (!Play(I, Action, SeatedRead))
        return false;
    FVector Point;
    float Yaw = 90;
    if (!Town->ActiveInterior().IsEmpty())
    {
        if (!Town->InteriorSlot(Mark, Point, Yaw))
            return false;
        Yaw -= 90;
    }
    else
    {
        const FString Key(Mark);
        if (Key == TEXT("home") || Key == TEXT("garden"))
            Point = Places.FindRef(TEXT("home.row")) + FVector(-174, Key == TEXT("home") ? -57 : 77, 3);
        else if (Key == TEXT("plaza") || Key == TEXT("east"))
            Point = Places.FindRef(TEXT("civic.clock")) + FVector(-244, Key == TEXT("plaza") ? -58 : 76, 3);
        else if (Key == TEXT("cafe"))
            Point = Places.FindRef(TEXT("cafe.corner")) + FVector(-174, 0, 3);
        else if (Key == TEXT("shore") || Key == TEXT("bench"))
            Point = FVector(Key == TEXT("shore") ? -335 : -201, 2100, 3);
        else if (Key == TEXT("pier"))
            Point = FVector(-260, 2510, 5);
        else
            return false;
        if (Key != TEXT("pier") && Key != TEXT("shore") && Key != TEXT("bench"))
            Point = Town->StreetNav.Project(Point);
    }
    const bool Sit = SeatedRead || FCString::Strcmp(Action, TEXT("sit")) == 0;
    Point.Z -= Sit ? 32 : 0;
    ActorAt(I)->SetActorLocationAndRotation(Point, FRotator(0, Yaw, 0));
    return true;
}

bool ATownDirector::Stage(int32 Index)
{
    Cue = Index;
    const auto &Beat = Story[Cue];
    Caption = Beat.Label;
    InPassage = false;
    Route.Reset();
    Selected = HeroIndex;
    if (!Town->ShowInterior(Beat.Room) ||
        !Pose(TEXT("truman"), Beat.Action, Beat.Mark) ||
        (Beat.Partner && !Pose(Beat.Partner, Beat.Reply, Beat.SecondMark)))
        return false;
    Mode = Beat.Shot;
    if (Mode == 6)
    {
        Town->SetInteriorDoor(FCString::Strcmp(Beat.Mark, TEXT("entry")) == 0 ||
                              Beat.Start == 150 || Beat.Start == 221);
        RoomEye = Camera->GetActorLocation();
        RoomAim = ActorAt(HeroIndex)->GetActorLocation() + FVector(0,0,90);
        RoomFov = Camera->GetCameraComponent()->FieldOfView;
    }
    for (int32 I = 0; I < CastList.Num(); ++I)
    {
        auto *Avatar = ActorAt(I);
        if (!Avatar || I == Selected)
            continue;
        auto *Hero = ActorAt(Selected);
        if (Beat.Partner && CastList[I].Name == Beat.Partner)
        {
            Avatar->SetActorHiddenInGame(false);
            if (Mode == 6)
                RoomAim = (RoomAim + Avatar->GetActorLocation() + FVector(0,0,90)) * .5;
            if (Mode == 5 || Beat.Start == 80 || Beat.Start == 450)
            {
                const float Yaw = (Avatar->GetActorLocation() - Hero->GetActorLocation()).Rotation().Yaw;
                Hero->SetActorRotation(FRotator(0,Yaw-90,0));
                if (Beat.Start != 450)
                    Avatar->SetActorRotation(FRotator(0,Yaw+90,0));
            }
        }
        else if (Mode == 1)
        {
            Avatar->SetActorTransform(CastList[I].Start);
            if (Index > 0 && !Play(I, TEXT("idle")))
                return false;
            Avatar->SetActorHiddenInGame(false);
        }
        else
            Avatar->SetActorHiddenInGame(true);
    }
    if (FCString::Strcmp(Beat.Action, TEXT("walk")) == 0)
    {
        const FVector End = Beat.Start == 126
            ? Places.FindRef(TEXT("cafe.corner")) + FVector(-174,0,3)
            : Places.FindRef(TEXT("office.midrise")) + FVector(-180,-420,3);
        const FVector Start = ActorAt(Selected)->GetActorLocation();
        const FVector Goal = Town->StreetNav.Project(End);
        TArray<FBox> Barriers;
        Town->StreetBarriers(Start, Goal, Barriers);
        if (!Town->StreetNav.Route(Start, Goal, Barriers, Route))
            return false;
    }
    UE_LOG(LogTownDirector, Display, TEXT("TW_DEMO_CUE source=script index=%d time=%d location=%s action=%s"),
           Cue, Beat.Start, Beat.Room, Beat.Action);
    return true;
}

void ATownDirector::WalkThroughDoor(int32 Beat, float Progress)
{
    auto *Hero = ActorAt(HeroIndex);
    FVector Entry, SeatOrQueue;
    float Facing = 0;
    const bool LeavingHome = Beat == 80;
    const bool Entering = Beat == 150;
    if (!Hero || Town->ActiveInterior() != Story[Cue].Room ||
        !Town->InteriorSlot(TEXT("entry"), Entry, Facing) ||
        (!LeavingHome && !Town->InteriorSlot(Entering ? TEXT("queue") : TEXT("window"), SeatOrQueue, Facing)))
        return;
    if (!InPassage)
    {
        Town->SetInteriorDoor(true);
        InPassage = true;
        UE_LOG(LogTownDirector, Display, TEXT("TW_DOOR_WALK room=%s entering=%d"), Story[Cue].Room, Entering);
    }
    // Build from the outside in. Each stair is 24 cm deep with a 17 cm rise.
    TArray<FVector, TInlineAllocator<12>> Points;
    if (LeavingHome)
        Points.Add(Entry + FVector(-259,-57,-65));
    Points.Add(Entry + FVector(-259,0,-65));
    Points.Add(Entry + FVector(-187,0,-65));
    for (int32 I = 3; I >= 0; --I)
        Points.Add(Entry + FVector(-91 - I*24,0,-17*I));
    Points.Add(Entry + FVector(-80,0,0));
    Points.Add(Entry);
    if (Entering)
    {
        Points.Add(Entry + FVector(85,0,0));
        Points.Add(SeatOrQueue);
    }
    else if (!LeavingHome)
    {
        // Step sideways past the chair back before joining the clear aisle.
        Points.Add(Entry + FVector(90,0,0));
        Points.Add(SeatOrQueue + FVector(-115,78,0));
        Points.Add(SeatOrQueue + FVector(0,78,0));
        Points.Add(SeatOrQueue);
        if (Progress < .09f)
        {
            if (CastList[HeroIndex].Action != TEXT("idle"))
                Play(HeroIndex, TEXT("idle"));
            Hero->SetActorLocation(SeatOrQueue - FVector(0,0,32*(1-FMath::SmoothStep(0.f,.09f,Progress))));
            return;
        }
        Progress = (Progress - .09f) / .91f;
    }
    double Length = 0;
    for (int32 I = 1; I < Points.Num(); ++I)
        Length += FVector::Dist(Points[I-1], Points[I]);
    double Along = Length * (Entering ? Progress : 1.f-Progress);
    for (int32 I = 1; I < Points.Num(); ++I)
    {
        const FVector Segment = Points[I] - Points[I-1];
        const double Span = Segment.Size();
        if (Along > Span && I+1 < Points.Num())
        {
            Along -= Span;
            continue;
        }
        const float TargetYaw = Entering && Progress >= 1 ? Facing-90.f :
            Segment.Rotation().Yaw + (Entering ? -90.f : 90.f);
        const auto Turn = FMath::RInterpConstantTo(Hero->GetActorRotation(),
            FRotator(0,TargetYaw,0), 20.f / Duration, 330.f);
        Hero->SetActorLocationAndRotation(Points[I-1] + Segment * FMath::Clamp(Along/Span,0.,1.), Turn);
        break;
    }
    const TCHAR *Action = Entering && Progress >= 1 ? TEXT("queue") : TEXT("walk");
    if (CastList[HeroIndex].Action != Action && !Play(HeroIndex, Action))
        UE_LOG(LogTownDirector, Error, TEXT("TW_DEMO_FAILED door index=%d"), Cue);
}

void ATownDirector::BlendPorchView(float Weight)
{
    // Look down at the pavement while the off-camera facade replaces the cutaway.
    const FVector Focus = ActorAt(HeroIndex)->GetActorLocation() + FVector(0,0,84);
    const FVector Eye = FMath::Lerp(Camera->GetActorLocation(), Focus + FVector(-32,0,372), Weight);
    const FQuat Look = FQuat::Slerp(Camera->GetActorQuat(), (Focus-Eye).Rotation().Quaternion(), Weight);
    Camera->SetActorLocationAndRotation(Eye, Look);
    auto *Lens = Camera->GetCameraComponent();
    Lens->SetFieldOfView(FMath::Lerp(Lens->FieldOfView, 45.f, Weight));
}

void ATownDirector::Advance()
{
    if (!Town.IsValid() || !Camera.IsValid())
        return;
    if (Script && !Paused)
    {
        const float Step = 20.f / Duration;
        Seconds += Step;
        if (Seconds >= 600)
        {
            GetWorldTimerManager().ClearTimer(Clock);
            UE_LOG(LogTownDirector, Display, TEXT("TW_DEMO_DONE source=script cues=%d"), Cue+1);
            if (FParse::Param(FCommandLine::Get(), TEXT("TWDemoExit")))
                FGenericPlatformMisc::RequestExit(false);
            return;
        }
        while (Cue+1 < UE_ARRAY_COUNT(Story) && Seconds >= Story[Cue+1].Start)
            if (!Stage(Cue+1))
            {
                UE_LOG(LogTownDirector, Error, TEXT("TW_DEMO_FAILED index=%d"), Cue);
                GetWorldTimerManager().ClearTimer(Clock);
                if (FParse::Param(FCommandLine::Get(), TEXT("TWDemoExit")))
                    FGenericPlatformMisc::RequestExitWithStatus(false, 1);
                return;
            }
        Town->SetTownHour(6.f + 17.f * Seconds / 600.f);
        for (int32 I = 0; I < CastList.Num(); ++I)
            if (auto *Actor = ActorAt(I); Actor && !Actor->IsHidden())
                if (auto *Motion = Cast<UResidentMotion>(Actor->GetSkeletalMeshComponent()->GetAnimInstance());
                    Motion && Motion->Upper)
                    Motion->UpperTime = FMath::Fmod(Motion->UpperTime + 1.f/30, Motion->Upper->GetPlayLength());
        Town->UpdateCafeCup(ActorAt(HeroIndex)->GetSkeletalMeshComponent(), (Seconds - 202.f) / 19.f);
        const int32 Beat = Story[Cue].Start;
        if (Beat == 80 && Seconds >= 94)
            WalkThroughDoor(Beat, (Seconds-94)/6);
        if (Beat == 150 && Seconds <= 158)
            WalkThroughDoor(Beat, FMath::Min(1.f, (Seconds-150)/7));
        if (Beat == 221 && Seconds >= 230)
            WalkThroughDoor(Beat, (Seconds-230)/10);
        if (!Route.IsEmpty())
        {
            auto *Hero = ActorAt(HeroIndex);
            const FVector Offset = Route.Last() - Hero->GetActorLocation();
            const double Distance = Offset.Size();
            if (!Offset.IsNearlyZero())
                Hero->SetActorRotation(FMath::RInterpConstantTo(Hero->GetActorRotation(),
                    FRotator(0, Offset.Rotation().Yaw - 90, 0), Step, 330.f));
            Hero->AddActorWorldOffset(Offset.GetSafeNormal() * FMath::Min(Distance, 145. * Step));
            if (Distance <= 145. * Step)
            {
                Route.Pop();
                if (Route.IsEmpty() && !Play(HeroIndex, TEXT("idle")))
                    UE_LOG(LogTownDirector, Error, TEXT("TW_DEMO_FAILED idle index=%d"), Cue);
            }
        }
    }
    if (Desk && Desk->Role && !Desk->MenuPage) Desk->PlayerStep(*this);
    if (!(Script && Paused && InPassage))
        Frame();
    if (Script && !Paused && Cue >= 0 && ActorAt(HeroIndex))
    {
        const int32 Beat = Story[Cue].Start;
        if (InPassage && Town->ActiveInterior() == Story[Cue].Room &&
            (Beat != 150 || Seconds <= 157))
        {
            Camera->SetActorLocationAndRotation(RoomEye, (RoomAim-RoomEye).Rotation());
            const float T = Beat == 80 ? (Seconds-94)/6 :
                Beat == 150 ? (157-Seconds)/7 : (Seconds-230)/10;
            BlendPorchView(FMath::SmoothStep(0.f,1.f,T));
        }
        else if ((Beat == 100 || Beat == 240) && Seconds < Beat+3)
            BlendPorchView(1.f-FMath::SmoothStep(0.f,3.f,Seconds-Beat));
        else if (Beat == 126 && Seconds > 147)
            BlendPorchView(FMath::SmoothStep(147.f,150.f,Seconds));
    }
    if (FilmFrame >= 0 && !FScreenshotRequest::IsScreenshotRequested())
        FScreenshotRequest::RequestScreenshot(
            Town->EvidenceDir() / FString::Printf(TEXT("Frame%04d.png"), FilmFrame++), false, false);
}

FBox ATownDirector::ConversationBounds(TArray<FVector, TInlineAllocator<6>>& Points) const
{
    const FVector Center = ActorAt(Selected)->GetActorLocation() + FVector(0, 0, 87);
    FBox Bounds(ForceInit);
    Bounds += Center;
    Points.Add(Center);
    const FString& Group = CastList[Selected].Conversation;
    FVector Closest = Center;
    double Limit = 800.;
    for (int32 I = 0; I < CastList.Num(); ++I)
    {
        const auto* Partner = ActorAt(I);
        if (I == Selected || !Partner || Partner->IsHidden())
            continue;
        const FVector Person = Partner->GetActorLocation() + FVector(0, 0, 87);
        const double Gap = FVector::Distance(Center, Person);
        if (Gap >= 800.)
            continue;
        if (StoryCamera::SameThread(Group, CastList[I].Conversation) || (Mode == 8 && CastList[I].Id == Peer))
        {
            Points.Add(Person);
            Bounds += Person;
        }
        else if (Mode != 8 && Gap < Limit)
        {
            Closest = Person;
            Limit = Gap;
        }
    }
    if (Points.Num() == 1 && Limit < 800.)
    {
        Points.Add(Closest);
        Bounds += Closest;
    }
    return Bounds;
}

void ATownDirector::Frame()
{
    if (!Script)
    {
        // Expand the spare axis instead of cropping the subject or drawing camera bars.
        int32 Width = 0, Height = 0;
        GetOwningPlayerController()->GetViewportSize(Width, Height);
        auto *View = Camera->GetCameraComponent();
        View->SetConstraintAspectRatio(false);
        View->bOverrideAspectRatioAxisConstraint = true;
        View->SetAspectRatioAxisConstraint(Width > Height * View->AspectRatio ?
                                          AspectRatio_MaintainYFOV : AspectRatio_MaintainXFOV);
    }
    const bool CafeIncident = Mode == 8 && LiveLens == 7 && Town->ActiveInterior() != TEXT("Cafe");
    if (!Town->ActiveInterior().IsEmpty() && !CafeIncident)
    {
        if (!Script && Town->AutoTownInterior())
        {
            ExitFrames = 16;
            FVector Entry;
            float Yaw;
            auto *Subject = CastList.IsValidIndex(Selected) ? ActorAt(Selected) : nullptr;
            if (!Subject || Subject->IsHidden() || !Town->InteriorSlot(TEXT("entry"), Entry, Yaw))
                return;
            const FVector Person = Subject->GetActorLocation();
            const FVector Center = Entry + FVector(205,0,0);
            const float Inside = FMath::SmoothStep(-180.f,100.f,float(Person.X-Entry.X)) *
                (1.f - FMath::SmoothStep(460.f,620.f,float(FVector::Dist2D(Person,Center))));
            FVector Focus = FMath::Lerp(Person + FVector(0,0,91), Center + FVector(0,0,72), .58f*Inside);
            FVector Desired = FMath::Lerp(Person + FVector(-360,-92,368),
                Center + FVector(-815,-95,680),Inside);
            if (Mode == 5 || (Mode == 8 && LiveLens == 5))
            {
                TArray<FVector, TInlineAllocator<6>> Points;
                const FBox Group = ConversationBounds(Points);
                if (Points.Num() >= 2)
                {
                    const FVector Target = Group.GetCenter();
                    const double Distance = FMath::Clamp(400. + Group.GetSize().Size2D(), 475., 900.);
                    Focus = FMath::Lerp(Focus, Target, Inside);
                    Desired = FMath::Lerp(Desired, Target + FVector(-Distance, -95, Distance * .65), Inside);
                }
            }
            const FVector Eye = FMath::VInterpTo(Camera->GetActorLocation(), Desired,1.f/30,4.f);
            Camera->SetActorLocationAndRotation(Eye,FMath::RInterpTo(Camera->GetActorRotation(),
                (Focus-Eye).Rotation(),1.f/30,6.f));
            auto *Lens = Camera->GetCameraComponent();
            Lens->SetFieldOfView(FMath::FInterpTo(Lens->FieldOfView,54.f+10.f*Inside,1.f/30,4.f));
            return;
        }
        Mode = 6;
        if (Script && !Paused && Cue >= 0 && Cue+1 < UE_ARRAY_COUNT(Story) &&
            Town->ActiveInterior() == Story[Cue].Room)
        {
            // Pan and zoom from the open side, never travel through a wall.
            const float Progress = (Seconds - Story[Cue].Start) / (Story[Cue+1].Start - Story[Cue].Start);
            const float Ease = FMath::SmoothStep(0.f,1.f,Progress);
            const auto Aim = (RoomAim - RoomEye).Rotation();
            Camera->SetActorRotation(FMath::RInterpTo(Camera->GetActorRotation(), Aim, 1.f/30, 2.4f));
            Camera->GetCameraComponent()->SetFieldOfView(FMath::Lerp(RoomFov, 49.f, Ease));
        }
        return;
    }
    if (Mode == 6)
        Mode = 1;
    const int32 Lens = Mode == 8 && Town->LiveTick >= 0 ? LiveLens : Mode;
    if (Mode == 2)
    {
        auto *PC = GetOwningPlayerController();
        auto Axis = [&](FKey A, FKey B) { return int(PC->IsInputKeyDown(A))-int(PC->IsInputKeyDown(B)); };
        auto Turn = Camera->GetActorRotation();
        Turn.Yaw += Axis(EKeys::Right,EKeys::Left) * 2.;
        Turn.Pitch = FMath::Clamp(Turn.Pitch + Axis(EKeys::Up,EKeys::Down)*2., -89., -5.);
        FVector Eye = Camera->GetActorLocation() +
            FRotator(0,Turn.Yaw,0).RotateVector(FVector(Axis(EKeys::W,EKeys::S),
                Axis(EKeys::D,EKeys::A), Axis(EKeys::E,EKeys::Q))) * 16.;
        Eye.Z = FMath::Clamp(Eye.Z, 40., 4800.);
        Camera->SetActorLocationAndRotation(Eye,Turn);
        Camera->GetCameraComponent()->SetFieldOfView(70.f * Zoom);
        return;
    }
    if (!CastList.IsValidIndex(Selected))
        return;
    auto *Avatar = ActorAt(Selected);
    if (!Avatar || (Avatar->IsHidden() && Lens != 1 && Lens != 7))
        return;
    FVector Aim = Avatar->GetActorLocation() + FVector(0,0,87);
    TArray<FVector, TInlineAllocator<6>> Subjects;
    FVector Eye;
    float Fov = 55;
    if (Lens == 1 && FParse::Param(FCommandLine::Get(), TEXT("TWMenu")))
    {
        Aim = {80,-1550,0};
        Eye = {-3570,-1550,2980};
        Fov = 84;
    }
    else if (Lens == 1)
    {
        Aim = {80,0,0};
        Eye = FRotator(0,Script ? 10 * FMath::Sin(Seconds*.07f) : 0,0).RotateVector({-2420,0,3550});
        Fov = 90;
    }
    else if (Desk && Desk->IsPlayer() && Lens==3)
    {
        Aim.Z += 12;
        Eye = Aim + FRotator(0,Desk->WalkYaw,0).RotateVector(FVector(-438,0,225));
        Fov = 62;
    }
    else if (Lens == 4)
    {
        Aim.Z += 54;
        Eye = Aim + Avatar->GetActorRightVector() * 214 + FVector(-42,0,39);
        Fov = 45;
    }
    else if (Lens == 5)
    {
        const FBox Group = ConversationBounds(Subjects);
        Aim = Group.GetCenter();
        const FVector Span = Group.GetSize();
        FVector Side = Subjects.Num() == 2 ?
            FVector::CrossProduct(FVector::UpVector, Subjects[1] - Subjects[0]).GetSafeNormal2D() :
            (Span.X > Span.Y ? FVector(0,-1,0) : FVector(-1,0,0));
        if (Side.IsNearlyZero())
            Side = FVector(-1,0,0);
        if (!Script && FVector::DotProduct(Side, Camera->GetActorLocation()-Aim) < 0)
            Side *= -1;
        Eye = Aim + Side * FMath::Max(412., Span.Size2D()*1.5) + FVector(0,0,Subjects.Num() > 2 ? 230 : 138);
    }
    else if (Lens == 7)
    {
        Aim = Places.FindRef(TEXT("cafe.corner")) + FVector(0,0,94);
        Eye = Aim + FVector(-670,-272,490);
        Fov = 68;
    }
    else
    {
        Eye = Aim + (Lens == 8 ? FVector(-395,154,321) : FVector(-359,-126,238));
    }
    if (!Script && (Lens == 3 || Lens == 4 || Lens == 5 || Lens == 8))
    {
        if (Subjects.IsEmpty())
            Subjects.Add(Aim);
        for (auto& Block : Blockers)
            if (const auto* Mesh = Cast<AStaticMeshActor>(Block.Actor.Get()))
                Block.Bounds = Mesh->GetStaticMeshComponent()->GetBounds().GetBox();
        TArray<FBox, TInlineAllocator<6>> Bystanders;
        for (int32 I = 0; I < CastList.Num(); ++I)
            if (const auto* Person = ActorAt(I); I != Selected && Person && !Person->IsHidden())
            {
                const FVector Center = Person->GetActorLocation() + FVector(0, 0, 87);
                if (!Subjects.Contains(Center))
                    Bystanders.Add(FBox::BuildAABB(Center, FVector(30, 30, 81)));
            }
        auto Clear = [&](const FVector &From) {
            for (const auto& Subject : Subjects)
            {
                const FVector Face = Subject + FVector(0,0,Lens == 4 ? 5 : 58);
                for (const auto &Block : Blockers)
                    if (Block.Actor.IsValid() && !Block.Actor->IsHidden() &&
                        (StoryCamera::BlocksSubject(Block.Bounds, From, Subject) ||
                         StoryCamera::BlocksSubject(Block.Bounds, From, Face)))
                        return false;
                for (const FBox& Body : Bystanders)
                    if (StoryCamera::BlocksSubject(Body, From, Subject) ||
                        StoryCamera::BlocksSubject(Body, From, Face))
                        return false;
            }
            return true;
        };
        const FVector Offset = Eye - Aim;
        // A 90-degree turn aligns a conversation pair in depth and hides the listener.
        const FVector Raised = Offset + FVector(0, 0, 115);
        const FVector HighSide = Offset.GetSafeNormal2D() * (Offset.Size() * .64) + FVector(0, 0, Offset.Size() * .82);
        const double Turn = Subjects.Num() > 1 ? 44. : 90.;
        const FVector Candidates[] = {Eye, Aim + FVector(-Offset.X,-Offset.Y,Offset.Z),
            Aim + Raised.RotateAngleAxis(Turn, FVector::UpVector),
            Aim + Raised.RotateAngleAxis(-Turn, FVector::UpVector),
            Aim + Raised.RotateAngleAxis(136., FVector::UpVector),
            Aim + Raised.RotateAngleAxis(-136., FVector::UpVector),
            Aim + HighSide,
            Aim + FVector(-HighSide.X, -HighSide.Y, HighSide.Z),
            Aim + HighSide.RotateAngleAxis(55., FVector::UpVector),
            Aim + HighSide.RotateAngleAxis(-55., FVector::UpVector),
            Aim + FVector(-32,0,FMath::Max(320., Offset.Size()))};
        auto Separated = [&](const FVector& From) {
            const FVector Head(0,0,58);
            for (int32 I=1; I<Subjects.Num(); ++I)
                for (int32 J=0; J<I; ++J)
                    if (StoryCamera::FacesOverlap(From, Subjects[I]+Head, Subjects[J]+Head))
                        return false;
            return true;
        };
        int32 Angle = LastAngle;
        const double Now = GetWorld()->GetTimeSeconds();
        if (Now - LastAngleChange >= 1.25 || !Clear(Candidates[Angle]) || !Separated(Candidates[Angle]))
        {
            int32 Fallback = INDEX_NONE;
            for (int32 I = 0; I < UE_ARRAY_COUNT(Candidates); ++I)
            {
                if (!Clear(Candidates[I])) continue;
                if (Fallback == INDEX_NONE) Fallback = I;
                if (Separated(Candidates[I]))
                {
                    Fallback = I;
                    break;
                }
            }
            if (Fallback != INDEX_NONE) Angle = Fallback;
        }
        Eye = Candidates[Angle];
        // Frame runs on the 30 Hz director clock. Cut when the blended view would hide the subject.
        const FVector Previous = Camera->GetActorLocation();
        if (!ExitFrames && FVector::DistSquared(Previous, Eye) < 180 * 180)
        {
            const FVector Smooth = FMath::Lerp(Previous, Eye, .30);
            if (Clear(Smooth) && Separated(Smooth))
                Eye = Smooth;
        }
        if (Angle != LastAngle)
        {
            UE_LOG(LogTownDirector, Display, TEXT("TW_CAMERA_ANGLE lens=%d id=%s angle=%d"), Lens, *CastList[Selected].Id, Angle);
            LastAngle = Angle;
            LastAngleChange = Now;
        }
        if (ExitFrames)
        {
            const FVector Blend = FMath::Lerp(Previous, Eye, StoryCamera::TransitionStep(ExitFrames));
            if (!Clear(Blend) || !Separated(Blend) || !StoryCamera::CanBlendToSubject(Blend, Camera->GetActorForwardVector(), Aim))
                ExitFrames = 0;
        }
    }
    FRotator ViewRotation = (Aim-Eye).Rotation();
    Fov = FMath::Clamp(Fov * Zoom, 22.f, 106.f);
    if (!Script && ExitFrames > 0)
    {
        const float Alpha = StoryCamera::TransitionStep(ExitFrames--);
        Eye = FMath::Lerp(Camera->GetActorLocation(),Eye,Alpha);
        ViewRotation = FQuat::Slerp(Camera->GetActorQuat(), ViewRotation.Quaternion(), Alpha).Rotator();
        Fov = FMath::Lerp(Camera->GetCameraComponent()->FieldOfView,Fov,Alpha);
    }
    Camera->GetCameraComponent()->SetFieldOfView(Fov);
    Camera->SetActorLocationAndRotation(Eye, ViewRotation);
}

void ATownDirector::EndPlay(const EEndPlayReason::Type Reason)
{
    if (Desk)
        Desk->RemoveFromParent();
    Super::EndPlay(Reason);
}

void ATownDirector::DrawHUD()
{
    Super::DrawHUD();
    if (!Canvas || !Town.IsValid() || HideOverlay || !Script)
        return;
    if (Script && Cue >= 0)
    {
        const float Span = FMath::Clamp(190.f / Duration, .08f, 3.2f);
        float Gap = StoryCut(Cue) ? Seconds - Story[Cue].Start : Span;
        if (StoryCut(Cue+1))
            Gap = FMath::Min(Gap, Story[Cue+1].Start - Seconds);
        if (Gap < Span)
            DrawRect(FLinearColor(.007f,.013f,.022f,1.f-FMath::SmoothStep(0.f,Span,Gap)),
                     0,0,Canvas->SizeX,Canvas->SizeY);
    }
    const float Scale = FMath::Clamp(Canvas->SizeX / 1250.f, .75f, 1.65f);
    const FLinearColor Gold(.98f,.71f,.36f), Ink(.016f,.033f,.043f,.86f);
    const int32 Time = FMath::FloorToInt(360+Seconds*1.7f);
    const FString Heading = FString::Printf(TEXT("SCRIPTED DEMO    %02d:%02d     %s%s"), Time/60,Time%60,*Caption,
                          Paused ? TEXT("   /   PAUSED") : TEXT(""));
    DrawRect(Ink,18*Scale,18*Scale,458*Scale,62*Scale);
    DrawRect(Gold,18*Scale,18*Scale,3*Scale,62*Scale);
    DrawText(Heading,Gold,32*Scale,27*Scale,GEngine->GetMediumFont(),.95f*Scale);
    if (!CastList.IsValidIndex(Selected))
        return;
    const auto &Person = CastList[Selected];
    const FString Label = FString::Printf(TEXT("%s     /     %s     /     %s   %s"),
        *Person.Name.ToUpper(), *Person.Action, ShotNames[Mode], *Town->ActiveInterior());
    DrawText(Label,FLinearColor::White,32*Scale,51*Scale,GEngine->GetMediumFont(),Scale);
    DrawRect(Gold,18*Scale,80*Scale,458*Scale*Seconds/600,2*Scale);
}
