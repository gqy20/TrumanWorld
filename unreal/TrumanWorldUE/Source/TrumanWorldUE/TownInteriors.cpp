#include "SandboxGameMode.h"
#include "ResidentMotion.h"
#include "ResidentTree.h"
#include "TownDirector.h"
#include "Animation/SkeletalMeshActor.h"
#include "Components/SkeletalMeshComponent.h"
#include "Camera/CameraActor.h"
#include "Camera/CameraComponent.h"
#include "Components/InputComponent.h"
#include "Components/PointLightComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/AssetManager.h"
#include "Engine/StreamableManager.h"
#include "Misc/PackageName.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerController.h"
#include "InputCoreTypes.h"
#include "Json.h"
#include "Materials/MaterialInterface.h"
#include "TimerManager.h"

DEFINE_LOG_CATEGORY_STATIC(LogTownInteriors, Log, All);

// The camera selects one cutaway. Slot claims, doors and paths live with the room.
struct FTownRoom
{
    FVector Center;
    static constexpr double BaseHalfWidth = 445;
    double HalfWidth = BaseHalfWidth;
    TWeakObjectPtr<AActor> Room;
    TArray<TWeakObjectPtr<UStaticMeshComponent>> Decoration;
    TArray<TWeakObjectPtr<UStaticMeshComponent>> Foreground;
    double NextSightCheck=0;
    TWeakObjectPtr<USceneComponent> Hinge;
    TWeakObjectPtr<UStaticMeshComponent> WindowCup;
    FTransform CupRest;
    TWeakObjectPtr<UResidentMotion> Drinker;
    TMap<FString, FTransform> Slots;
    TArray<FBox> Barriers;
    TArray<FVector> Seats;
    // Units reuse the cutaway geometry but own their seats and door traffic.
    TMap<FString, TSharedPtr<FTownInteraction>> Interactions;
    TMap<FString, FString> Units;
    FString VisibleUnit;
    bool UnitSelected = false;
    TMap<FString, bool> Occupants;

    bool Visible(const FString &Id) const { return Units.FindRef(Id) == VisibleUnit; }

    void SelectUnit(const FString &View, const FString &Id, bool KeepCurrent = false)
    {
        const auto *Unit = Units.Find(Id);
        if (!Unit || (UnitSelected && KeepCurrent))
            return;
        UnitSelected = true;
        if (VisibleUnit == *Unit)
            return;
        VisibleUnit = *Unit;
        UE_LOG(LogTownInteriors, Display, TEXT("TW_ROOM_UNIT view=%s unit=%s"), *View,
               VisibleUnit.IsEmpty() ? TEXT("lobby") : *VisibleUnit);
    }

    bool AbovePavement(const FVector &Position) const
    {
        return Position.Z - Center.Z > -64 && FVector::Dist2D(Position, Center) < HalfWidth + 105;
    }
    FTimerHandle DoorTimer;
    bool Closed = false;

    FVector Entry() const { return Slots.FindChecked(TEXT("entry")).GetLocation(); }
    FVector Porch() const { return Entry() + FVector(-200,0,-65); }

    double BayY(double Y) const
    {
        if (Y == 0)
            return 0;
        const double ExtraLane = HalfWidth - BaseHalfWidth;
        return Y + (Y > 0 ? ExtraLane : -ExtraLane);
    }

    TArray<FBox> Furniture(FVector A, FVector B, bool OtherUnit = false) const
    {
        TArray<FBox> Obstacles = Barriers;
        if (OtherUnit && Closed)
            Obstacles.Pop();
        for (const FVector &Chair : Seats)
        {
            const FBox Space = FBox::BuildAABB(FVector(Chair.X,Chair.Y,0), FVector(54,54,1));
            if (!Space.IsInsideXY(A) && !Space.IsInsideXY(B))
                Obstacles.Add(Space);
        }
        return Obstacles;
    }

    static bool BlocksFace(const FBox& Bounds, const FVector& Eye, const FVector& Face, bool Hidden)
    {
        // A small release margin avoids flicker when a shoulder passes a shelf edge.
        return FMath::LineBoxIntersection(Bounds.ExpandBy(Hidden ? 11. : 4.), Eye, Face, Face-Eye);
    }

    void Reveal(const FVector& Eye, const AActor* Subject)
    {
        for (const auto& Weak : Foreground)
            if (auto* Part=Weak.Get())
            {
                const bool Hidden=Part->bHiddenInGame;
                const bool Blocked=Subject && BlocksFace(Part->Bounds.GetBox(),Eye,
                    Subject->GetActorLocation()+FVector(0,0,138),Hidden);
                if (Blocked!=Hidden)
                    Part->SetHiddenInGame(Blocked);
            }
    }

    void Display(bool Visible)
    {
        if (Room.IsValid())
        {
            if (!Visible)
            {
                Reveal(FVector::ZeroVector,nullptr);
                NextSightCheck=0;
            }
            Room->SetActorHiddenInGame(!Visible);
            Room->SetActorEnableCollision(Visible);
            int32 Changed = 0;
            for (const auto &Part : Decoration)
            {
                if (!Part.IsValid() || Part->IsRegistered() == Visible)
                    continue;
                if (Visible)
                    Part->RegisterComponent();
                else
                    Part->UnregisterComponent();
                if (ensureMsgf(Part->IsRegistered() == Visible, TEXT("TW_ROOM_DETAIL_FAILED visible=%d"), Visible))
                    ++Changed;
            }
            UE_LOG(LogTownInteriors, Display, TEXT("TW_ROOM_DETAIL view=%s visible=%d changed=%d total=%d"),
                   *Room->Tags[0].ToString(), Visible, Changed, Decoration.Num());
        }
    }
};

struct FTownInteriors
{
    TWeakObjectPtr<ACameraActor> Camera;
    FTransform Outside;
    float Fov = 0;
    TMap<FString, FVector> Centers;
    TMap<FString, FString> LocationIds;
    TMap<FString, FString> Paths;
    TSharedPtr<FStreamableHandle> OfficeAssets;
    TArray<TWeakObjectPtr<AActor>> Hidden;
    TMap<FString, FTownRoom> Rooms;
    FString Active;
    bool Automatic = false;
};

bool ASandboxGameMode::InitInteriors(const TSharedPtr<FJsonObject> &Scene, ACameraActor *Camera)
{
    Interiors = MakeShared<FTownInteriors>();
    auto &State = *Interiors;
    State.Camera = Camera;
    const TMap<FString, FString> Views = {{TEXT("home.row"), TEXT("Home")},
        {TEXT("home.central"), TEXT("Flat")}, {TEXT("cafe.corner"), TEXT("Cafe")},
        {TEXT("office.midrise"), TEXT("Office")}, {TEXT("clinic.corner"), TEXT("Clinic")},
        {TEXT("mall.harbor"), TEXT("Mall")}};
    for (const auto &Value : Scene->GetArrayField(TEXT("items")))
    {
        auto Item = Value->AsObject();
        if (Item->GetStringField(TEXT("kind")) != TEXT("place"))
            continue;
        const auto *View = Views.Find(Item->GetStringField(TEXT("asset")));
        if (!View)
            continue;
        // BuildWorld has already validated both vectors. Clear the exterior garden borders.
        FVector Center(290, 0, 68);
        for (const TCHAR *Key : {TEXT("position"), TEXT("display_offset")})
        {
            const TArray<TSharedPtr<FJsonValue>> *XYZ;
            if (Item->TryGetArrayField(Key, XYZ) && XYZ->Num() == 3)
                Center += FVector((*XYZ)[0]->AsNumber(), (*XYZ)[1]->AsNumber(), (*XYZ)[2]->AsNumber());
        }
        State.Centers.Add(*View, Center);
#if !UE_BUILD_SHIPPING
        const FVector Porch = Center - FVector(405,0,65);
        const FVector Landing = StreetNav.Project(Porch);
        UE_LOG(LogTownInteriors, Display, TEXT("TW_STREET_ENTRY view=%s offset=%.1f landing=%s"),
               **View, FVector::Dist2D(Porch, Landing), *Landing.ToString());
#endif
        State.LocationIds.Add(*View, Item->GetStringField(TEXT("id")));
    }
#if !UE_BUILD_SHIPPING
    if (FParse::Param(FCommandLine::Get(), TEXT("TWShowcase")) ||
        FParse::Param(FCommandLine::Get(), TEXT("TWDeskCheck")))
    {
        int32 Pairs = 0;
        for (const auto &A : State.Centers)
            for (const auto &B : State.Centers)
            {
                if (A.Key.Compare(B.Key) >= 0) continue;
                FVector Point = A.Value - FVector(405,0,65);
                const FVector Goal = B.Value - FVector(405,0,65);
                TArray<FBox> Barriers;
                StreetBarriers(Point, Goal, Barriers);
                TArray<FVector> Path;
                const bool Found = StreetNav.Route(Point, Goal, Barriers, Path);
                while (!Path.IsEmpty())
                {
                    const FVector Next = Path.Pop();
                    if (!StreetNav.Clear(Point, Next, Barriers)) break;
                    Point = Next;
                }
                if (!Found || !Point.Equals(Goal))
                {
                    UE_LOG(LogTownInteriors, Error, TEXT("TW_STREET_DISCONNECTED from=%s to=%s"), *A.Key, *B.Key);
                    return false;
                }
                ++Pairs;
            }
        UE_LOG(LogTownInteriors, Display, TEXT("TW_STREET_CONNECTED entries=%d pairs=%d"), State.Centers.Num(), Pairs);
    }
#endif
    const TSharedPtr<FJsonObject> *Models;
    if (Scene->TryGetObjectField(TEXT("demo_assets"), Models))
        for (const auto &Pair : (*Models)->Values)
        {
            FString Path;
            if (!Pair.Value->TryGetString(Path) ||
                !Path.StartsWith(TEXT("/Game/Generated/Automation/LOD/Classic_")) || Path.Contains(TEXT("..")))
                return false;
            State.Paths.Add(FString(Pair.Key), Path);
        }
    if (State.Centers.Contains(TEXT("Office")) && FParse::Param(FCommandLine::Get(), TEXT("TWLive")))
    {
        TArray<FSoftObjectPath> Pending;
        for (const TCHAR *Key : {TEXT("F01"), TEXT("F02"), TEXT("F03"), TEXT("F04"), TEXT("F05"), TEXT("cup")})
            if (const FString *Path = State.Paths.Find(Key); Path && FPackageName::IsValidObjectPath(*Path))
                Pending.Emplace(*Path);
        if (!Pending.IsEmpty())
            State.OfficeAssets = UAssetManager::GetStreamableManager().RequestAsyncLoad(Pending);
        UE_LOG(LogTownInteriors, Display, TEXT("TW_OFFICE_PREFETCH meshes=%d"), Pending.Num());
    }
    auto *Player = GetWorld()->GetFirstPlayerController();
    if (Player)
    {
        EnableInput(Player);
        auto Bind = [&](FKey Key, auto Callback) {
            FInputKeyBinding Binding(FInputChord(Key, false, true, false, false), IE_Pressed);
            Binding.KeyDelegate.GetDelegateForManualSet().BindWeakLambda(this, Callback);
            InputComponent->KeyBindings.Add(MoveTemp(Binding));
        };
        Bind(EKeys::Zero, [this] { ShowInterior(TEXT("")); });
        Bind(EKeys::One, [this] { ShowInterior(TEXT("Home")); });
        Bind(EKeys::Two, [this] { ShowInterior(TEXT("Flat")); });
        Bind(EKeys::Three, [this] { ShowInterior(TEXT("Cafe")); });
        Bind(EKeys::Four, [this] { ShowInterior(TEXT("Office")); });
        Bind(EKeys::Five, [this] { ShowInterior(TEXT("Clinic")); });
        Bind(EKeys::Six, [this] { ShowInterior(TEXT("Mall")); });
        Bind(EKeys::E, [this] {
            if (const auto *Room = Interiors->Rooms.Find(Interiors->Active))
                SetInteriorDoor(Room->Closed);
        });
    }
    FString View;
    FParse::Value(FCommandLine::Get(), TEXT("TWTownView="), View);
    return !Views.FindKey(View) || ShowInterior(View);
}

FString ASandboxGameMode::ActiveInterior() const
{
    return Interiors ? Interiors->Active : FString();
}

void ASandboxGameMode::RefreshInteriorLights() const
{
    if (!Interiors)
        return;
    for (const auto &Pair : Interiors->Rooms)
    {
        if (!Pair.Value.Room.IsValid())
            continue;
        const bool Visible = Pair.Key == Interiors->Active;
        const bool Powered = !BlackoutLocationIds.Contains(Interiors->LocationIds.FindChecked(Pair.Key));
        TInlineComponentArray<UPointLightComponent *> Lights;
        Pair.Value.Room->GetComponents(Lights);
        for (auto *Light : Lights)
            Light->SetVisibility(Visible && Powered);
        if (Visible)
            UE_LOG(LogTownInteriors, Display, TEXT("TW_INTERIOR_POWER view=%s powered=%d lights=%d"),
                   *Pair.Key, Powered, Lights.Num());
    }
}

bool ASandboxGameMode::InteriorSlot(const FString &Slot, FVector &Position, float &Yaw) const
{
    const auto *Room = Interiors ? Interiors->Rooms.Find(Interiors->Active) : nullptr;
    const auto *Placement = Room ? Room->Slots.Find(Slot) : nullptr;
    if (!Placement)
        return false;
    Position = Placement->GetLocation();
    Yaw = Placement->Rotator().Yaw;
    return true;
}

bool ASandboxGameMode::AutoTownInterior() const
{
    return Interiors && Interiors->Automatic;
}

void ASandboxGameMode::ResetAllTownInteriors()
{
    if (!Interiors)
        return;
    UpdateCafeCup(nullptr, 1.f);
    for (auto &Pair : Interiors->Rooms)
    {
        auto &Room = Pair.Value;
        GetWorldTimerManager().ClearTimer(Room.DoorTimer);
        for (auto &Unit : Room.Interactions)
        {
            TownInteractions = MoveTemp(Unit.Value);
            ResetTownInteractions();
        }
        if (Room.Room.IsValid())
            Room.Room->Destroy();
    }
    for (auto &Actor : Interiors->Hidden)
        if (Actor.IsValid())
            Actor->SetActorHiddenInGame(false);
    Interiors.Reset();
}

void ASandboxGameMode::EndPlay(const EEndPlayReason::Type Reason)
{
    GetWorldTimerManager().ClearTimer(LiveTimer);
    for (auto &Pair : Executions)
        if (IsValid(Pair.Value.Get()))
            Pair.Value->Stop();
    Executions.Reset();
    ResetAllTownInteriors();
    Super::EndPlay(Reason);
}

bool ASandboxGameMode::ShareTownSpace(const FString &A, const FString &B) const
{
    if (Interiors)
        for (const auto &Pair : Interiors->Rooms)
        {
            const auto &Room = Pair.Value;
            if (Room.Occupants.Contains(A) && Room.Occupants.Contains(B) &&
                Room.Units.FindRef(A) != Room.Units.FindRef(B))
            {
                const auto *Left = WorldAgents.FindRef(A).Get();
                const auto *Right = WorldAgents.FindRef(B).Get();
                if (Left && Right && (Room.AbovePavement(Left->GetActorLocation()) ||
                                     Room.AbovePavement(Right->GetActorLocation())))
                    return false;
            }
        }
    return true;
}

bool ASandboxGameMode::SyncAllTownInteractions(const TSharedPtr<FJsonObject> &Data)
{
    if (!Interiors)
        return true;
    for (auto &Pair : Interiors->Rooms)
        for (auto &Unit : Pair.Value.Interactions)
        {
            TGuardValue<TSharedPtr<FTownInteraction>> Scope(TownInteractions, Unit.Value);
            if (!SyncTownInteractions(Data, Unit.Key))
                return false;
        }
    return true;
}

void ASandboxGameMode::StepAllTownInteractions(float Delta)
{
    if (!Interiors)
        return;
    for (auto &Pair : Interiors->Rooms)
        for (auto &Unit : Pair.Value.Interactions)
        {
            TGuardValue<TSharedPtr<FTownInteraction>> Scope(TownInteractions, Unit.Value);
            StepTownInteractions(Delta);
        }
}

bool ASandboxGameMode::PrepareTownInterior(const TSharedPtr<FJsonObject> &Data)
{
    if (!Interiors || !Interiors->Camera.IsValid())
        return true;
    auto &S = *Interiors;
    auto *Player = GetWorld()->GetFirstPlayerController();
    auto *Director = Player ? Player->GetHUD<ATownDirector>() : nullptr;
    FString Focus = Director ? Director->FollowedResident(Data) : FString();
    const TSharedPtr<FJsonObject> *Control = nullptr;
    bool Entered = false;
    if (Data->TryGetObjectField(TEXT("player"), Control) &&
        (*Control)->TryGetBoolField(TEXT("entered"), Entered) && Entered)
        (*Control)->TryGetStringField(TEXT("id"), Focus);
    FString Desired;
    TMap<FString, FString> DefaultResident;
    for (const auto &Value : Data->GetArrayField(TEXT("items")))
    {
        const auto Row = Value->AsObject();
        if (!Row || Row->GetStringField(TEXT("kind")) != TEXT("agent"))
            continue;
        FString Location, Intent;
        Row->TryGetStringField(TEXT("intent"), Intent);
        // In transit, location_id names the destination, not an arrival.
        if (Intent == TEXT("move") || Row->GetStringField(TEXT("action")) == TEXT("walk") ||
            !Row->TryGetStringField(TEXT("location_id"), Location))
            continue;
        if (const auto *Room = S.LocationIds.FindKey(Location))
        {
            if (!EnsureTownRoom(*Room))
                return false;
            const FString Id = Row->GetStringField(TEXT("id"));
            auto &Layout = S.Rooms.FindChecked(*Room);
            FString Unit;
            Row->TryGetStringField(TEXT("room_id"), Unit);
            if (!Unit.IsEmpty())
            {
                if ((*Room != TEXT("Home") && *Room != TEXT("Flat")) || Unit.Len() > 24)
                    return false;
                for (TCHAR C : Unit)
                    if (!FChar::IsAlnum(C) && C != TEXT('_') && C != TEXT('-'))
                        return false;
                if (!Layout.Interactions.Contains(Unit))
                {
                    if (Layout.Interactions.Num() > Data->GetArrayField(TEXT("items")).Num())
                        return false;
                    RegisterTownInteractions(*Room, Location, Layout.Slots, Layout.Room.Get());
                    if (!TownInteractions)
                        return false;
                    Layout.Interactions.Add(Unit, MoveTemp(TownInteractions));
                }
            }
            Layout.Units.Add(Id, Unit);
            FString &Default = DefaultResident.FindOrAdd(*Room);
            if (Default.IsEmpty() || Id == Focus ||
                (Default != Focus && !Layout.Visible(Default) &&
                 (Layout.Visible(Id) || Unit < Layout.Units.FindChecked(Default))))
                Default = Id;
            if (Id == Focus)
                Desired = *Room;
        }
    }
    // An empty home stays empty until the viewer chooses another household.
    for (const auto &Pair : DefaultResident)
        S.Rooms.FindChecked(Pair.Key).SelectUnit(Pair.Key, Pair.Value, Pair.Key == S.Active && Pair.Value != Focus);
    if (!Director || (!S.Active.IsEmpty() && !S.Automatic))
        return true;
    return FollowInterior(Focus, Desired);
}

bool ASandboxGameMode::FollowInterior(const FString &Focus, FString Desired)
{
    if (!Interiors || !Interiors->Camera.IsValid())
        return false;
    auto &S = *Interiors;
    // Keep a departing subject visible until they reach the pavement.
    if (!Focus.IsEmpty())
        for (const auto &Pair : S.Rooms)
            if (Pair.Value.Occupants.Contains(Focus))
            {
                const auto *Avatar = WorldAgents.FindRef(Focus).Get();
                if (Avatar && Pair.Value.AbovePavement(Avatar->GetActorLocation()))
                {
                    Desired = Pair.Key;
                    break;
                }
                if (Desired.IsEmpty() && Pair.Value.Occupants.FindRef(Focus))
                    Desired = Pair.Key;
            }
    if (auto *Room = S.Rooms.Find(Desired))
        Room->SelectUnit(Desired, Focus);
    if (S.Active == Desired)
        return true;
    const FTransform PreviousView = S.Camera->GetActorTransform();
    const float PreviousFov = S.Camera->GetCameraComponent()->FieldOfView;
    if (!ApplyInterior(Desired))
        return false;
    S.Camera->SetActorTransform(PreviousView);
    S.Camera->GetCameraComponent()->SetFieldOfView(PreviousFov);
    S.Automatic = !Desired.IsEmpty();
    UE_LOG(LogTownInteriors, Display, TEXT("TW_ROOM_FOLLOW id=%s view=%s"), *Focus, *Desired);
    return true;
}

static FVector StreetEdge(FVector Requested, const TArray<FBox> &Footprints);

bool ASandboxGameMode::InDoorway(const FVector &Position) const
{
    if (!Interiors) return false;
    for (const auto &Pair : Interiors->Centers)
    {
        const FVector Local = Position - Pair.Value;
        if (Local.X >= -610 && Local.X <= -405 && FMath::Abs(Local.Y) < 75)
            return true;
    }
    return false;
}

void ASandboxGameMode::ClearTownLanding(FVector &Position) const
{
    if (!Interiors)
        return;
    // Backend locations sit on the threshold. Keep the same street-side waiting point
    // before entry, during an exit and on subsequent snapshots after releasing the room.
    for (const auto &Pair : Interiors->Centers)
    {
        const FVector Local = Position - Pair.Value;
        if (Local.X > -515 && Local.X < -180 && FMath::Abs(Local.Y) <= 215)
        {
            Position.X = Pair.Value.X - 515;
            break;
        }
    }
    // A neighbouring facade may also cover an approach point outside the landing itself.
    Position = StreetNav.Project(StreetEdge(Position, Footprints));
}

static FVector StreetEdge(FVector Requested, const TArray<FBox> &Footprints)
{
    FVector Position = Requested;
    double Best = DBL_MAX;
    for (const FBox &Box : Footprints)
    {
        if (!Box.IsInsideOrOnXY(Requested))
            continue;
        for (const FVector &Edge : {FVector(Box.Min.X - 1, Requested.Y, Requested.Z),
                                    FVector(Box.Max.X + 1, Requested.Y, Requested.Z),
                                    FVector(Requested.X, Box.Min.Y - 1, Requested.Z),
                                    FVector(Requested.X, Box.Max.Y + 1, Requested.Z)})
        {
            const double Distance = FVector::DistSquared2D(Edge, Requested);
            if (Distance < Best && !Footprints.ContainsByPredicate([&](const FBox &Other) {
                if (Other.IsInsideOrOnXY(Edge))
                    return true;
                FVector A(Requested.X, Requested.Y, 0), B(Edge.X, Edge.Y, 0);
                return !Other.IsInsideOrOnXY(A) && FMath::LineBoxIntersection(Other, A, B, B - A);
            }))
            {
                Position = Edge;
                Best = Distance;
            }
        }
    }
    return Position;
}

bool ResidentStreetRoute(FVector Start, FVector End, const TArray<FBox> &Obstacles,
                         TArray<FVector> &Route, bool PorchGoal)
{
    // A new snapshot can interrupt a porch crossing inside a neighbouring facade's clearance.
    const FVector A = StreetEdge(Start, Obstacles);
    const FVector B = PorchGoal ? StreetEdge(End, Obstacles) : End;
    if (!ResidentRoute(A, B, Obstacles, Route))
        return false;
    if (!A.Equals(Start))
        Route.Add(A);
    if (!B.Equals(End))
        Route.Insert(End, 0);
    return true;
}

void ASandboxGameMode::StreetBarriers(FVector Start, const FVector &Goal, TArray<FBox> &Out) const
{
    Out = Footprints;
    for (const auto& Bounds : LotBarriers)
        if (!Bounds.IsInsideXY(Start) && !Bounds.IsInsideXY(Goal))
            Out.Add(Bounds);
    const int32 Count = Chairs.Num();
    for (int32 I = 0; I < Count; ++I)
    {
        const FVector &Chair = Chairs[I];
        const FBox Space = FBox::BuildAABB(FVector(Chair.X,Chair.Y,0), FVector(58,58,1));
        if (!Space.IsInsideXY(Start) && !Space.IsInsideXY(Goal))
            Out.Add(Space);
    }
}

bool ASandboxGameMode::RouteTownInterior(const FString &Id, UResidentMotion *Motion,
                                         const FVector &OutdoorGoal, bool Initial)
{
    if (!Interiors || Interiors->Rooms.IsEmpty())
        return false;
    auto &S = *Interiors;
    FString Origin, Destination, Mark;
    FVector Start = Motion->Expected;
    if (Motion->Seat > 0 && !Initial)
        Start.Z = Motion->GroundZ;
    for (auto &Pair : S.Rooms)
    {
        const auto &Room = Pair.Value;
        const FVector Local = Start - Room.Center;
        if (!Initial && Room.Occupants.Contains(Id) && Local.Z > -65 &&
            Local.X > -405 && Local.X < 290 && FMath::Abs(Local.Y) < Room.HalfWidth)
            Origin = Pair.Key;
        TGuardValue<TSharedPtr<FTownInteraction>> Scope(TownInteractions,
            Room.Interactions.FindRef(Room.Units.FindRef(Id)));
        FString Slot;
        if (TownInteractionSlot(Id, Slot))
        {
            Destination = Pair.Key;
            Mark = Slot;
        }
    }
    const bool Inside = !Destination.IsEmpty();
    auto *To = S.Rooms.Find(Destination);
    auto *From = S.Rooms.Find(Origin);
    FVector Goal = OutdoorGoal;
    if (To)
    {
        const auto &Slot = To->Slots.FindChecked(Mark);
        Goal = Slot.GetLocation();
        Motion->Facing = Slot.Rotator().Yaw - 90;
    }
    if (!Initial && (To || From) && Motion->Target.Equals(Goal,.01) &&
        (!To || To->Occupants.FindRef(Id)))
        return true;
    for (auto &Pair : S.Rooms)
        Pair.Value.Occupants.Remove(Id);
    if (!To && !From)
    {
        Motion->GroundZ = 3;
        return false;
    }
    if (!Inside)
        Motion->Seated = false;
    // A newly visible occupant has no previous on-screen journey. Restore the assigned slot.
    if (Initial)
    {
        Motion->GroundZ = Goal.Z;
        Motion->Target = Goal;
        Motion->Expected = Goal - FVector(0,0,Motion->Seated ? 32 : 0);
        WorldAgents.FindRef(Id)->SetActorLocationAndRotation(Motion->Expected, FRotator(0,Motion->Facing,0));
        To->Occupants.Add(Id, true);
        return true;
    }
    if (From && From != To)
    {
        From->Occupants.Add(Id, false);
        if (From->Visible(Id))
            SetRoomDoor(Origin, true);
    }
    if (To && To->Visible(Id) && (From != To || Start.X < To->Center.X - 285))
        SetRoomDoor(Destination, true);

    TArray<FVector> Path;
    auto Append = [&](FVector A, FVector B, const FString &View, const TArray<FBox> &Barriers, const TCHAR *LegName) {
        TArray<FVector> Leg;
        if (!ResidentRoute(A, B, Barriers, Leg))
        {
            UE_LOG(LogTownInteriors, Warning, TEXT("TW_ROOM_BLOCKED id=%s view=%s slot=%s entering=%d leg=%s %s"),
                   *Id, *View, *Mark, Inside, LegName, *DescribeRouteFailure(A, B, Barriers));
            return false;
        }
        Path.Insert(Leg,0);
        return true;
    };
    auto Steps = [&](const FTownRoom &Room, bool Entering, bool OnSteps) {
        const FVector Entry = Room.Entry();
        const FVector Points[] = {Room.Porch(), Entry + FVector(-163,0,-51), Entry + FVector(-139,0,-34),
            Entry + FVector(-115,0,-17), Entry + FVector(-91,0,0), Entry + FVector(-80,0,0), Entry};
        for (int32 I = 0; I < UE_ARRAY_COUNT(Points); ++I)
        {
            const FVector P = Points[Entering ? I : UE_ARRAY_COUNT(Points)-1-I];
            if ((!OnSteps && I == 0) || (OnSteps && (Entering ? P.X <= Start.X : P.X >= Start.X)))
                continue;
            Path.Insert(P,0);
        }
    };
    const bool OnSteps = From && Start.X < From->Center.X - 285;
    const bool SameFloor = From && From == To && !OnSteps;
    bool Valid = true, Partial = false;
    Motion->StreetBarriers.Reset();
    TArray<FBox> Avoid;
    if (From && From != To)
    {
        Avoid = From->Furniture(Start, From->Entry(), !From->Visible(Id));
        if (!OnSteps)
            Valid = Append(Start, From->Entry(), Origin, Avoid, TEXT("to_exit"));
        Steps(*From, false, OnSteps);
    }
    const FString &View = To ? Destination : Origin;
    if (Valid && From != To)
    {
        const FVector StreetStart = From ? From->Porch() : Start;
        const FVector StreetEnd = To ? To->Porch() : Goal;
        auto &Street = Motion->StreetBarriers;
        StreetBarriers(StreetStart, StreetEnd, Street);
        TArray<FVector> Leg;
        if (StreetNav.Route(StreetStart, StreetEnd, Street, Leg))
            Path.Insert(Leg, 0);
        else
        {
            UE_LOG(LogTownInteriors, Warning, TEXT("TW_ROOM_BLOCKED id=%s view=%s slot=%s entering=%d leg=%s %s"),
                   *Id, *View, *Mark, Inside, To ? TEXT("to_porch") : TEXT("to_street"),
                   *DescribeRouteFailure(StreetStart, StreetEnd, Street));
            Partial = From != nullptr;
            Valid = Partial;
            Goal = StreetStart;
        }
    }
    if (Valid && To && !Partial)
    {
        if (!SameFloor)
            Steps(*To, true, OnSteps && From == To);
        const FVector A = SameFloor ? Start : To->Entry();
        const auto Arrival = To->Furniture(A, Goal, !To->Visible(Id));
        Valid = Append(A, Goal, Destination, Arrival, SameFloor ? TEXT("inside") : TEXT("to_station"));
        // Keep departure furniture for pedestrian sidesteps until the whole trip ends.
        Avoid.Append(Arrival);
    }
    if (!Valid)
    {
        Motion->Route.Reset();
        Motion->Target = Start;
        Motion->Seated = false;
        if (From)
            From->Occupants.Add(Id, false);
        return true;
    }
    if (To && !Partial)
        To->Occupants.Add(Id, true);
    if (Partial)
        Motion->Seated = false;
    Motion->Route = MoveTemp(Path);
    Motion->Target = Goal;
    Motion->Barriers = MoveTemp(Avoid);
    Motion->GroundZ = S.Rooms.FindChecked(View).Center.Z;
    UE_LOG(LogTownInteriors, Display, TEXT("TW_ROOM_ROUTE id=%s view=%s slot=%s entering=%d segments=%d partial=%d origin=%s"),
           *Id, *View, *Mark, Inside, Motion->Route.Num(), Partial, *Origin);
    return true;
}

void ASandboxGameMode::TickTownDoors()
{
    if (!Interiors)
        return;
    auto &S = *Interiors;
    TSet<FString> Hidden;
    FString DepartedFocus;
    for (auto &Pair : S.Rooms)
    {
        auto &Room = Pair.Value;
        bool Crossing = false;
        const bool HadOccupants = !Room.Occupants.IsEmpty();
        for (auto It = Room.Occupants.CreateIterator(); It; ++It)
        {
            auto *Avatar = WorldAgents.FindRef(It.Key()).Get();
            auto *Motion = Avatar ? Cast<UResidentMotion>(Avatar->GetSkeletalMeshComponent()->GetAnimInstance()) : nullptr;
            if (!Motion)
            {
                Room.Units.Remove(It.Key());
                It.RemoveCurrent();
                continue;
            }
            const FVector Local = Motion->Expected - Room.Center;
            if (!It.Value() && Local.Z <= -64)
            {
                if (S.Automatic && Pair.Key == S.Active)
                    if (auto *Player = GetWorld()->GetFirstPlayerController())
                        if (auto *Director = Player->GetHUD<ATownDirector>())
                            if (Director->FollowedResident() == It.Key())
                                DepartedFocus = It.Key();
                Room.Units.Remove(It.Key());
                It.RemoveCurrent();
                continue;
            }
            if ((Pair.Key != S.Active || !Room.Visible(It.Key())) && Local.Z > -65 && Local.X > -405 && Local.X < 290 &&
                FMath::Abs(Local.Y) < Room.HalfWidth)
                Hidden.Add(It.Key());
            if (Room.Visible(It.Key()))
                Crossing |= !It.Value() || Local.X < -220 || Local.Z < -40;
        }
        if (HadOccupants)
            SetRoomDoor(Pair.Key, Crossing);
    }
    if (S.Automatic && S.Camera.IsValid())
        if (auto* Active=S.Rooms.Find(S.Active); Active && GetWorld()->GetTimeSeconds()>=Active->NextSightCheck)
        {
            Active->NextSightCheck=GetWorld()->GetTimeSeconds()+.1;
            auto* PC=GetWorld()->GetFirstPlayerController();
            auto* Director=PC ? PC->GetHUD<ATownDirector>() : nullptr;
            const FString Focus=Director ? Director->FollowedResident() : FString();
            const auto* Subject=Active->Occupants.Contains(Focus) ? WorldAgents.FindRef(Focus).Get() : nullptr;
            Active->Reveal(S.Camera->GetActorLocation(),Subject);
        }
    // Complete the camera hand-off even if all subsequent snapshots are duplicates.
    if (!DepartedFocus.IsEmpty())
        FollowInterior(DepartedFocus);
    for (const auto &Pair : WorldAgents)
        if (Pair.Value.IsValid() && Pair.Value->IsHidden() != Hidden.Contains(Pair.Key))
            Pair.Value->SetActorHiddenInGame(Hidden.Contains(Pair.Key));
}

void ASandboxGameMode::SetInteriorDoor(bool Open)
{
    if (Interiors)
        SetRoomDoor(Interiors->Active, Open);
}

void ASandboxGameMode::SetRoomDoor(const FString &View, bool Open)
{
    auto *Room = Interiors->Rooms.Find(View);
    if (!Room || !Room->Hinge.IsValid() || Open != Room->Closed)
        return;
    if (!Open)
        for (const auto &Pair : Room->Occupants)
            if (auto *Avatar = WorldAgents.FindRef(Pair.Key).Get())
            {
                const FVector P = Avatar->GetActorLocation() - Room->Center;
                if (Room->Visible(Pair.Key) && P.X < -186 && FMath::Abs(P.Y) < 100)
                    return;
            }
    Room->Closed = !Open;
    if (Open)
        Room->Barriers.Pop();
    else
    {
        const FVector P = Room->Hinge->GetComponentLocation() + FVector(0, 64, 0);
        Room->Barriers.Add(FBox::BuildAABB({P.X, P.Y, 0}, {36, 96, 1}));
    }
    UE_LOG(LogTownInteriors, Display, TEXT("TW_DOOR view=%s open=%d"), *View, Open);
}

void ASandboxGameMode::UpdateCafeCup(USkeletalMeshComponent *Mesh, float Progress)
{
    if (!Interiors || !Interiors->Rooms.Contains(Interiors->Active))
        return;
    auto &Room = Interiors->Rooms.FindChecked(Interiors->Active);
    auto *Cup = Room.WindowCup.Get();
    auto *Motion = Mesh ? Cast<UResidentMotion>(Mesh->GetAnimInstance()) : nullptr;
    if (!Cup || !Motion || !Motion->Upper || !(Progress >= 0 && Progress < 1))
    {
        if (Room.Drinker.IsValid())
        {
            Room.Drinker->CafeCup.Reset();
            if (Cup)
                Cup->SetWorldTransform(Room.CupRest);
            Room.Drinker.Reset();
            UE_LOG(LogTownInteriors, Display, TEXT("TW_CUP state=returned"));
        }
        return;
    }
    if (!Room.Drinker.IsValid())
    {
        Room.Drinker = Motion;
        Motion->CafeCup = Cup;
        Motion->CupRest = Room.CupRest;
        UE_LOG(LogTownInteriors, Display, TEXT("TW_CUP state=reach"));
    }
    Motion->AnimateCup(Progress);
}

bool ASandboxGameMode::ShowInterior(const FString &View)
{
    // The player state can report "outside" before the visible actor has descended.
    if (View.IsEmpty() && AutoTownInterior())
        if (auto *PC = GetWorld()->GetFirstPlayerController())
            if (auto *Director = PC->GetHUD<ATownDirector>())
            {
                const FString Focus = Director->FollowedResident();
                if (!Focus.IsEmpty())
                    return FollowInterior(Focus);
            }
    return ApplyInterior(View);
}

bool ASandboxGameMode::ApplyInterior(const FString &View)
{
    if (!Interiors || !Interiors->Camera.IsValid())
        return false;
    auto &S = *Interiors;
    if (S.Active == View)
        return true;
    if (!View.IsEmpty() && !EnsureTownRoom(View))
        return false;
    auto *Camera = S.Camera.Get();
    if (auto *Previous = S.Rooms.Find(S.Active))
    {
        UpdateCafeCup(nullptr, 1.f);
        Previous->Display(false);
        for (const auto &Actor : S.Hidden)
            if (Actor.IsValid())
                Actor->SetActorHiddenInGame(false);
        S.Hidden.Reset();
        if (!S.Automatic || !View.IsEmpty())
        {
            Camera->SetActorTransform(S.Outside);
            Camera->GetCameraComponent()->SetFieldOfView(S.Fov);
        }
    }
    S.Active = View;
    S.Automatic = false;
    RefreshInteriorLights();
    UE_LOG(LogTownInteriors, Display, TEXT("TW_ROOM_VISIBLE view=%s rooms=%d"), *View, S.Rooms.Num());
    if (View.IsEmpty())
        return true;
    S.Outside = Camera->GetActorTransform();
    S.Fov = Camera->GetCameraComponent()->FieldOfView;
    auto &Current = S.Rooms.FindChecked(View);
    const FVector Center = Current.Center;
    const double Span = Current.HalfWidth + 20;
    const FBox Sight(Center - FVector(700, Span, 10), Center + FVector(310, Span, 650));
    for (TActorIterator<AStaticMeshActor> It(GetWorld()); It; ++It)
        if (!It->IsHidden() && It->GetComponentsBoundingBox(true).Intersect(Sight))
        {
            S.Hidden.Add(*It);
            It->SetActorHiddenInGame(true);
        }
    Current.Display(true);
    const FVector Eye = Center + FVector(-890,-98,745) * (Current.HalfWidth / FTownRoom::BaseHalfWidth);
    Camera->SetActorLocationAndRotation(Eye, (Center + FVector(0,0,63) - Eye).Rotation());
    Camera->GetCameraComponent()->SetFieldOfView(69.f);
    return true;
}

bool ASandboxGameMode::EnsureTownRoom(const FString &View)
{
    if (!Interiors->Centers.Contains(View))
        return false;
    if (Interiors->Rooms.Contains(View))
        return Interiors->Rooms.FindChecked(View).Room.IsValid();
    auto &S = Interiors->Rooms.Add(View);
    const FVector Center = Interiors->Centers.FindChecked(View);
    S.Center = Center;
    auto *Room = GetWorld()->SpawnActor<AActor>();
    if (!Room)
    {
        Interiors->Rooms.Remove(View);
        return false;
    }
    S.Room = Room;
    Room->Tags.Add(FName(*View));
    auto *Root = NewObject<USceneComponent>(Room);
    Room->SetRootComponent(Root);
    Root->RegisterComponent();
    Room->SetActorLocation(Center);
    auto *Cube = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cube.Cube"));
    auto *Round = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cylinder.Cylinder"));
    bool Valid = Cube && Round;
    int32 Loaded = 0;
    const bool Cafe = View == TEXT("Cafe"), Office = View == TEXT("Office"), Flat = View == TEXT("Flat");
    const bool Clinic = View == TEXT("Clinic"), Mall = View == TEXT("Mall");
    // Expand the two furnished bays away from the aisle without stretching furniture or grips.
    const double ExtraLane = Clinic || Mall ? 48. : Cafe || Office ? 32. : Flat ? 16. : 0.;
    S.HalfWidth += ExtraLane;
    const double RoomWidth = 2 * S.HalfWidth;
    TMap<FString, UStaticMesh *> Meshes;
    TMap<FString, UMaterialInterface *> Materials;
    bool Furnishing = false;
    auto Shape = [&](FVector P, FVector Size, const TCHAR *Color, bool Block = false,
                     const TCHAR *Key = nullptr, float Yaw = 180.f, bool Disc = false) {
        if (Furnishing)
            P.Y = S.BayY(P.Y);
        auto *Mesh = Disc ? Round : Cube;
        bool Textured = false;
        if (const auto *Path = Key ? Interiors->Paths.Find(Key) : nullptr)
        {
            auto &Cached = Meshes.FindOrAdd(*Path);
            if (!Cached)
                Cached = LoadObject<UStaticMesh>(nullptr, **Path);
            Mesh = Cached;
            Textured = true;
            ++Loaded;
        }
        if (!Mesh || Mesh->GetBoundingBox().GetSize().GetMin() <= 0)
        {
            Valid = false;
            return static_cast<UStaticMeshComponent *>(nullptr);
        }
        auto *Part = NewObject<UStaticMeshComponent>(Room);
        Part->SetupAttachment(Root);
        Part->SetStaticMesh(Mesh);
        Part->SetCollisionEnabled(Block ? ECollisionEnabled::QueryOnly : ECollisionEnabled::NoCollision);
        if (!Textured)
        {
            auto &Mat = Materials.FindOrAdd(Color);
            if (!Mat)
                Mat = LoadObject<UMaterialInterface>(nullptr, *FString::Printf(
                    TEXT("/Game/Generated/Automation/Previews/M_%s.M_%s"), Color, Color));
            if (Mat)
                Part->SetMaterial(0, Mat);
            else
                Valid = false;
        }
        const FBox Bounds = Mesh->GetBoundingBox();
        const FRotator Facing(0, Yaw, 0);
        const FVector Scale = Size / Bounds.GetSize();
        Part->SetRelativeTransform(FTransform(Facing, P - Facing.RotateVector(Bounds.GetCenter() * Scale), Scale));
        Part->RegisterComponent();
        if (Furnishing && P.Z+Size.Z*.5>=110 && Size.Z>=25)
            S.Foreground.Add(Part);
        if (Block)
        {
            const FVector Half = Facing.RotateVector(Size / 2).GetAbs();
            S.Barriers.Add(FBox::BuildAABB({Center.X + P.X, Center.Y + P.Y, 0},
                                          {Half.X + 32, Half.Y + 32, 1}));
        }
        return Part;
    };
    auto Slot = [&](const TCHAR *Name, double X, double Y, float Yaw, bool Seat = false) {
        const FVector Position = Center + FVector(X, Furnishing ? S.BayY(Y) : Y, 0);
        S.Slots.Add(Name, FTransform(FRotator(0, Yaw, 0), Position));
        if (Seat)
            S.Seats.Add(Position);
        UE_LOG(LogTownInteriors, Display, TEXT("TW_INTERIOR_SLOT view=%s id=%s pos=%s"),
               *View, Name, *Position.ToString());
    };
    const TCHAR *Trim = Cafe ? TEXT("Pine") : Office ? TEXT("Slate") : Flat ? TEXT("Clay") :
                        Clinic ? TEXT("Sky") : Mall ? TEXT("Dune") : TEXT("Lagoon");
    // The camera faces the open side of a shallow, roofless dollhouse.
    Shape({0,0,-8}, {580,RoomWidth,14}, TEXT("Bean"));
    for (int I = 0; I < 20; ++I)
        Shape({-275.5+I*29,0,-1}, {28,RoomWidth-4,2}, I % 3 == 0 ? TEXT("Paver") : TEXT("Sand"));
    Shape({285,0,137}, {12,RoomWidth,274}, TEXT("Paper"), true);
    Shape({276,0,52}, {8,RoomWidth-12,104}, Trim);
    for (double Z : {8., 105., 273.})
        Shape({270,0,Z}, {12,RoomWidth-4,8}, TEXT("Oak"));
    for (double Side : {-1., 1.})
    {
        Shape({0,(S.HalfWidth-6)*Side,49}, {570,12,98}, Trim, true);
        Shape({0,(S.HalfWidth-6)*Side,99}, {578,16,6}, TEXT("Oak"));
        Shape({-285,(252+ExtraLane/2)*Side,22}, {10,376+ExtraLane,44}, Trim, true);
        Shape({-285,(252+ExtraLane/2)*Side,46}, {15,376+ExtraLane,6}, TEXT("Oak"));
        Shape({-285,69*Side,108}, {15,10,216}, TEXT("Oak"));
        const double Y = Side * (258+ExtraLane);
        Shape({275,Y,190}, {6,162,122}, TEXT("Oak"));
        Shape({271,Y,190}, {4,150,110}, TEXT("Sky"));
        Shape({266,Y,190}, {6,5,110}, TEXT("Paper"));
        Shape({266,Y,190}, {6,150,5}, TEXT("Paper"));
        Shape({263,Y,130}, {22,178,6}, TEXT("Paper"));
        for (double Edge : {-1.,1.})
        {
            Shape({261,Y+Edge*81,191}, {9,15,127}, Trim);
            Shape({255,Y+Edge*81,171}, {5,16,7}, TEXT("Brass"));
        }
        Shape({261,Y,256}, {11,183,6}, TEXT("Oak"));
        Shape({252,Y-50,149}, {23,23,32}, TEXT("Pine"), false, TEXT("plant"));
    }
    for (double Y : {-244.-ExtraLane,0.,244.+ExtraLane})
    {
        auto *Light = NewObject<UPointLightComponent>(Room);
        Light->SetupAttachment(Root);
        Light->SetRelativeLocation({Y == 0 ? -170. : 18.,Y,285});
        Light->SetMobility(EComponentMobility::Movable);
        Light->SetLightFalloffExponent(2.f);
        Light->SetUseInverseSquaredFalloff(false);
        Light->SetAttenuationRadius(520);
        Light->SetIntensity(Y == 0 ? 1.2f : 2.0f);
        Light->SetLightColor(Office ? FLinearColor(1.f,.91f,.8f) : FLinearColor(1.f,.78f,.55f));
        Light->SetCastShadows(false);
        Light->RegisterComponent();
    }
    for (int I = 0; I < 4; ++I)
        Shape({-296.-I*24.,0,-9.-I*17.}, {24,128,17}, TEXT("Oak"));
    Slot(TEXT("entry"), -205, 0, 0);
    auto Rug = [&](double X, double Y, double Depth, double Width, const TCHAR *Color) {
        Shape({X,Y,.6}, {Depth,Width,1.2}, Color);
        for (double Side : {-1.,1.})
        {
            Shape({X+Side*(Depth/2-8),Y,1.4}, {3,Width-12,.4}, TEXT("Paper"));
            Shape({X,Y+Side*(Width/2-8),1.4}, {Depth-12,3,.4}, TEXT("Paper"));
        }
    };
    Rug(-221,0,112,134,Cafe ? TEXT("Clay") : TEXT("Pine"));
    auto Chair = [&](double X, double Y, const TCHAR *Key, const TCHAR *Name, float Yaw) {
        if (Interiors->Paths.Contains(Key))
            Shape({X,Y,46}, {58,55,92}, Trim, false, Key, Yaw);
        else
        {
            Shape({X,Y,21}, {48,48,42}, TEXT("Oak"));
            Shape({X,Y,44}, {54,54,8}, Trim);
            Shape({X - 23 * FMath::Cos(FMath::DegreesToRadians(Yaw)),Y,68}, {7,50,48}, Trim);
        }
        Slot(Name, X, Y, Yaw, true);
    };
    auto Table = [&](double X, double Y, double Width, const TCHAR *Key) {
        if (Interiors->Paths.Contains(Key))
            Shape({X,Y,38}, {74,Width,76}, TEXT("Oak"), true, Key);
        else
        {
            Shape({X,Y,73}, {74,Width,6}, TEXT("Oak"), true);
            for (double Side : {-1.,1.})
                Shape({X,Y+Side*(Width/2-10),35}, {48,8,70}, Trim);
        }
    };
    Furnishing = true;
    Shape({-164,147,43}, {64,64,86}, TEXT("Pine"), false, TEXT("plant"), 180, true);
    if (Cafe)
    {
        Shape({90,198,50}, {82,356,100}, Trim, true, TEXT("E01"));
        Shape({90,198,103}, {88,362,6}, TEXT("Sand"));
        Shape({90,308,132}, {60,78,52}, TEXT("Slate"), false, TEXT("coffee_machine"),0);
        Shape({90,238,127}, {32,33,42}, TEXT("Bean"), false, TEXT("E04"));
        Shape({90,157,140}, {52,94,68}, TEXT("Sky"), false, TEXT("E02"));
        Shape({90,157,184}, {44,60,20}, TEXT("Clay"), false, TEXT("E08"));
        Shape({90,91,125}, {34,32,38}, TEXT("Slate"), false, TEXT("E03"));
        if (auto *Cup = Shape({125,51,112}, {9,9,12}, TEXT("Paper"), false, TEXT("cup"), 180, true))
        {
            Cup->SetMobility(EComponentMobility::Movable);
            Cup->ComponentTags.Add(TEXT("TW_CounterCup"));
        }
        Shape({245,-50,193}, {46,98,118}, Trim, false, TEXT("E06"));
        Shape({242,160,71}, {60,113,142}, TEXT("Oak"), true);
        Shape({242,160,161}, {48,95,38}, TEXT("Brass"), false, TEXT("E05"));
        Shape({213,-224,46}, {93,320,92}, Trim, true, TEXT("E09"));
        Rug(42,-218,249,362,TEXT("Clay"));
        for (int I = 0; I < 2; ++I)
        {
            const double Y = I ? -126 : -314;
            Table(79, Y, 102, TEXT("D12"));
            Chair(7,Y,TEXT("chair"),I ? TEXT("chair") : TEXT("window"),0);
            auto *Cup = Shape({48.,Y+14.,82}, {9,9,12},
                              TEXT("Paper"), false, TEXT("cup"), 180, true);
            if (Cup)
            {
                Cup->SetMobility(EComponentMobility::Movable);
                Cup->ComponentTags.Add(I ? TEXT("TW_ChairCup") : TEXT("TW_WindowCup"));
                if (I == 0)
                {
                    S.WindowCup = Cup;
                    S.CupRest = Cup->GetComponentTransform();
                }
            }
            Shape({85,Y+25,84}, {28,35,16}, TEXT("Clay"), false, TEXT("E08"));
            Shape({204,Y,279}, {147,5,5}, TEXT("Oak"));
            Shape({135,Y,252}, {39,39,50}, TEXT("Brass"), false, TEXT("E07"), 180, true);
        }
        Slot(TEXT("service"), 174, 51, 180);
        Slot(TEXT("queue"), 9, 51, 0);
        Slot(TEXT("machine"), 9, 308, 0);
        Slot(TEXT("queue2"), -91, 51, 0);
        Slot(TEXT("standby1"), -191, 51, 0);
    }
    else if (Clinic)
    {
        Rug(4,205,257,272,TEXT("Lagoon"));
        Table(34,218,151,TEXT("F01"));
        Chair(119,218,TEXT("F02"),TEXT("desk"),180);
        Shape({32,249,104}, {44,68,56}, TEXT("Slate"),false,TEXT("F03"),0);
        Shape({27,162,79}, {29,21,6}, TEXT("Paper"));
        Shape({231,246,76}, {68,137,152}, TEXT("Paper"),true,TEXT("F04"));
        Shape({172,-268,39}, {191,137,78}, TEXT("Paper"),true,TEXT("D06"));
        Shape({234,-132,82}, {69,86,164}, Trim,true,TEXT("D14"));
        for (double Y : {-251.,-126.})
            Chair(-135,Y,TEXT("chair"),Y < -200 ? TEXT("wait") : TEXT("chair"),0);
        Shape({260,0,180}, {10,109,109}, TEXT("Paper"));
        Shape({252,0,180}, {6,76,25}, TEXT("Petal"));
        Shape({252,0,180}, {7,25,76}, TEXT("Petal"));
        Shape({145,-163,43}, {58,55,86}, TEXT("Oak"),true,TEXT("D07"));
        Slot(TEXT("reception"),-63,205,0);
        Slot(TEXT("exam"),17,-268,0);
    }
    else if (Mall)
    {
        Rug(15,-205,251,295,TEXT("Pine"));
        Shape({75,222,46}, {80,310,92}, TEXT("Oak"),true,TEXT("E01"));
        Shape({75,222,95}, {85,314,6}, TEXT("Sand"));
        Shape({73,254,118}, {33,33,40}, TEXT("Slate"),false,TEXT("E03"));
        if (auto *Item = Shape({101,213,109}, {27,30,22}, TEXT("Clay"), false, TEXT("E08")))
        {
            Item->SetMobility(EComponentMobility::Movable);
            Item->ComponentTags.Add(TEXT("TW_CheckoutItem"));
        }
        Shape({72,133,120}, {46,98,44}, TEXT("Clay"),false,TEXT("E05"));
        for (double Y : {-297.,-127.,43.})
        {
            Shape({223,Y,82}, {75,152,164}, Trim,true,TEXT("D04"));
            Shape({260,Y,196}, {14,150,32}, TEXT("Clay"));
            Shape({251,Y,196}, {6,64,15}, TEXT("Paper"));
        }
        Shape({-3,-281,41}, {91,164,82}, TEXT("Oak"),true,TEXT("B03"));
        Shape({-11,-122,43}, {77,89,86}, Trim,true,TEXT("B02"));
        Chair(-184,316,TEXT("chair"),TEXT("chair"),0);
        Slot(TEXT("checkout"),176,223,180);
        Slot(TEXT("queue"),-36,181,0);
        Slot(TEXT("browse"),109,-259,0);
        Slot(TEXT("produce"),-107,-269,0);
    }
    else if (Office)
    {
        for (int I = 0; I < 2; ++I)
        {
            const double Y = I ? 220 : -220;
            Rug(45,Y,281,263,I ? TEXT("Pine") : TEXT("Lagoon"));
            Table(31,Y,163,TEXT("F01"));
            Chair(116,Y,TEXT("F02"),I ? TEXT("chair") : TEXT("desk"),180);
            Shape({22,Y-26,105}, {44,66,58}, TEXT("Slate"), false, TEXT("F03"),0);
            Shape({41,Y+57,88}, {21,28,24}, TEXT("Bean"), false, TEXT("F05"));
            Shape({52,Y+21,77}, {26,19,2}, TEXT("Paper"),false,nullptr,7);
            Shape({58,Y+39,82}, {10,10,12}, TEXT("Paper"),false,TEXT("cup"));
            Shape({224,Y,69}, {85,121,138}, TEXT("Oak"), true, TEXT("F04"));
        }
        Slot(TEXT("phone"), 117, -127, 180);
        Furnishing = false;
        Shape({265,0,193}, {10,146,91}, TEXT("Oak"));
        Shape({258,0,193}, {5,138,83}, TEXT("Sand"));
        for (int I = 0; I < 5; ++I)
            Shape({254,-50.+25*I,185.+(I%2)*19}, {4,20,27}, I == 2 ? TEXT("Marigold") : TEXT("Paper"));
        Shape({228,0,42}, {76,130,84}, TEXT("Oak"), true);
        Shape({228,0,108}, {55,89,48}, TEXT("Paper"), false, TEXT("F06"));
        if (auto *Sheet = Shape({214,0,109}, {28,21,.4}, TEXT("Paper")))
        {
            Sheet->ComponentTags.Add(TEXT("TW_PrintSheet"));
            Sheet->SetMobility(EComponentMobility::Movable);
        }
        Slot(TEXT("printer"), 128, 0, 0);
    }
    else
    {
        Rug(-53,-170,230,222,Flat ? TEXT("Clay") : TEXT("Lagoon"));
        Shape({186,-302,39}, {170,220,78}, TEXT("Paper"), true, TEXT("D06"));
        Shape({180,-153,32}, {62,62,64}, TEXT("Oak"), true, TEXT("D07"));
        Shape({230,-45,95}, {75,124,190}, TEXT("Clay"), true, TEXT("D08"));
        Shape({-22,-389,76}, {72,98,152}, TEXT("Sky"), true, TEXT("D14"),90);
        Shape({-26,-159,45}, {88,185,90}, Trim, false, TEXT("D01"));
        Shape({-123,-162,22}, {57,100,44}, TEXT("Oak"), true, TEXT("D02"));
        Shape({-125,-180,50}, {12,12,12}, TEXT("Paper"), false, TEXT("cup"));
        Shape({-120,-143,46}, {25,19,4}, TEXT("Pine"), false, nullptr,12);
        Shape({233,93,83}, {79,74,166}, TEXT("Paper"), true, TEXT("D09"));
        Shape({232,208,50}, {80,148,100}, Trim, true, TEXT("D10"));
        Shape({232,355,50}, {80,138,100}, TEXT("Oak"), true, TEXT("D11"));
        Shape({-208,-347,70}, {50,50,140}, TEXT("Brass"), false, TEXT("D05"), 180, true);
        Shape({-221,-191,52}, {55,137,104}, TEXT("Oak"), true, TEXT("D03"), 0);
        Shape({-97,390,87}, {74,144,174}, TEXT("Oak"), true, TEXT("D04"), -90);
        Table(42,233,155,Flat ? TEXT("F01") : TEXT("D12"));
        Chair(-42,233,Flat ? TEXT("F02") : TEXT("D13"),Flat ? TEXT("desk") : TEXT("table"),0);
        Shape({43,233,Flat ? 100. : 86.}, {42,95,Flat ? 48. : 20.}, TEXT("Paper"),
              false, Flat ? TEXT("F03") : TEXT("D15"));
        Slot(TEXT("sofa"), -26, -199, 180, true);
        Slot(TEXT("sofa2"), -26, -119, 180, true);
        Slot(TEXT("kitchen"), 135, 345, 0);
        Slot(TEXT("bed"), 39, -285, 0);
        if (Flat)
            Slot(TEXT("table"), -42, 233, 0);
    }
    Furnishing = false;
    // Keep the central aisle and the threshold clear even at full occupancy.
    const FVector Entry = S.Entry();
    auto Reachable = [&](FVector Destination) {
        TArray<FVector> Path;
        return ResidentRoute(Entry, Destination, S.Furniture(Entry, Destination), Path);
    };
    int32 Extra = Cafe ? 1 : 0;
    for (double Offset = S.HalfWidth - 82; Offset >= 80 && Extra < 5; Offset -= 92)
        for (double Side : {-1.,1.})
            for (double X = -201; X <= 207 && Extra < 5; X += 102)
            {
                const double Y = Side * Offset;
                if ((X == -201 && Y < -300) ||
                    (FMath::Abs(X+164) < 64 && FMath::Abs(Y-147-ExtraLane) < 64))
                    continue;
                const FVector Point = Center + FVector(X,Y,0);
                if (S.Barriers.ContainsByPredicate([&](const FBox &B) { return B.IsInsideOrOnXY(Point); }))
                    continue;
                bool Clear = true;
                for (const auto &Existing : S.Slots)
                    Clear = Clear && FVector::Dist2D(Existing.Value.GetLocation(), Point) >= 80;
                if (Clear && Reachable(Point))
                    Slot(*FString::Printf(TEXT("standby%d"), ++Extra), X,Y, X < 0 ? 0.f : 180.f);
            }
    if (Extra != 5)
    {
        UE_LOG(LogTownInteriors, Error, TEXT("TW_STANDBY_SHORT view=%s count=%d"), *View, Extra);
        Valid = false;
    }
    for (const auto &Mark : S.Slots)
        if (!Mark.Key.StartsWith(TEXT("standby")) && !Reachable(Mark.Value.GetLocation()))
        {
            UE_LOG(LogTownInteriors, Error, TEXT("TW_SLOT_BLOCKED view=%s slot=%s"), *View, *Mark.Key);
            Valid = false;
        }
    const FVector Pivot(-285,-64,0);
    auto *Hinge = NewObject<USceneComponent>(Room);
    S.Hinge = Hinge;
    Hinge->SetupAttachment(Root);
    Hinge->SetRelativeLocation(Pivot);
    Hinge->RegisterComponent();
    auto *Door = Shape(Pivot+FVector(0,64,48), {7,125,96}, Trim);
    if (!Door || !Valid)
    {
        Room->Destroy();
        Interiors->Rooms.Remove(View);
        return false;
    }
    Door->AttachToComponent(Hinge, FAttachmentTransformRules::KeepWorldTransform);
    Door->SetCollisionEnabled(ECollisionEnabled::QueryOnly);
    auto DoorTrim = [&](FVector Offset, FVector Size, const TCHAR *Color) {
        if (auto *Part = Shape(Pivot + Offset, Size, Color))
            Part->AttachToComponent(Hinge, FAttachmentTransformRules::KeepWorldTransform);
    };
    for (double Y : {6.,122.})
        DoorTrim({0,Y,147}, {7,8,102}, Trim);
    DoorTrim({0,64,195}, {7,125,8}, Trim);
    DoorTrim({0,64,96}, {10,125,5}, TEXT("Oak"));
    DoorTrim({-6,110,85}, {10,7,7}, TEXT("Brass"));
    Hinge->SetRelativeRotation(FRotator(0, 90, 0));
    GetWorldTimerManager().SetTimer(S.DoorTimer, FTimerDelegate::CreateWeakLambda(Hinge, [this,Hinge,View] {
        const double Target = Interiors->Rooms.FindChecked(View).Closed ? 0 : 90;
        const double Angle = FMath::FixedTurn(Hinge->GetRelativeRotation().Yaw, Target, 6.);
        Hinge->SetRelativeRotation(FRotator(0, Angle, 0));
    }), 1.f/30.f, true);
    RegisterTownInteractions(View, Interiors->LocationIds.FindChecked(View), S.Slots, Room);
    S.Interactions.Add(FString(), MoveTemp(TownInteractions));
    // Keep hinges, colliders and props animated by the Live simulation registered off camera.
    TInlineComponentArray<UStaticMeshComponent *> Parts(Room);
    for (auto *Part : Parts)
        if (Part->GetAttachParent() == Root && Part->ComponentTags.IsEmpty() &&
            Part->GetCollisionEnabled() == ECollisionEnabled::NoCollision)
            S.Decoration.Add(Part);
    S.Display(false);
    TInlineComponentArray<UPointLightComponent *> Lights;
    Room->GetComponents(Lights);
    for (auto *Light : Lights)
        Light->SetVisibility(false);
    UE_LOG(LogTownInteriors, Display,
           TEXT("TW_INTERIOR_LAYOUT view=%s width_cm=%.0f barriers=%d seats=%d reachable=%d standby=%d"),
           *View, RoomWidth, S.Barriers.Num(), S.Seats.Num(), S.Slots.Num(), Extra);
    UE_LOG(LogTownInteriors, Display, TEXT("TW_INTERIOR_READY view=%s slots=%d props=%d"),
           *View, S.Slots.Num(), Loaded);
    return true;
}

#if WITH_DEV_AUTOMATION_TESTS
#include "Misc/AutomationTest.h"

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FTownRoomLayoutTest, "TrumanWorld.Interaction.RoomLayout",
    EAutomationTestFlags::ClientContext | EAutomationTestFlags::EngineFilter)

bool FTownRoomLayoutTest::RunTest(const FString &Parameters)
{
    FTownRoom Home;
    Home.Units.Add(TEXT("a"), TEXT("101"));
    Home.Units.Add(TEXT("b"), TEXT("101"));
    Home.Units.Add(TEXT("c"), TEXT("201"));
    Home.Units.Add(TEXT("guest"), FString());
    Home.SelectUnit(TEXT("Flat"), TEXT("a"));
    TestTrue(TEXT("Flatmates share the view"), Home.Visible(TEXT("b")));
    TestFalse(TEXT("Another unit stays hidden"), Home.Visible(TEXT("c")));
    TestFalse(TEXT("Lobby is separate"), Home.Visible(TEXT("guest")));
    Home.SelectUnit(TEXT("Flat"), TEXT("c"), true);
    TestFalse(TEXT("Fixed camera stays in the empty unit"), Home.Visible(TEXT("c")));
    Home.SelectUnit(TEXT("Flat"), TEXT("c"));
    TestFalse(TEXT("Switch household without leaving building"), Home.Visible(TEXT("a")));
    Home.SelectUnit(TEXT("Flat"), TEXT("guest"));
    TestTrue(TEXT("Legacy snapshots use the lobby"), Home.Visible(TEXT("legacy")));
    const FVector Eye(-400,-10,300), Face(0,0,140);
    const FBox Cabinet=FBox::BuildAABB(FVector(-200,-5,220),FVector(20,20,40));
    TestTrue(TEXT("Foreground hides the face"),FTownRoom::BlocksFace(Cabinet,Eye,Face,false));
    TestFalse(TEXT("Objects behind the resident stay visible"),
        FTownRoom::BlocksFace(Cabinet.ShiftBy(FVector(450,0,0)),Eye,Face,false));
    for (double Extra : {0.,16.,32.,48.})
    {
        FTownRoom Room;
        Room.HalfWidth += Extra;
        Room.Center = FVector::ZeroVector;
        Room.Slots.Add(TEXT("entry"), FTransform(FVector(-205,0,0)));
        TestTrue(TEXT("Keep roof open on last step"), Room.AbovePavement(Room.Entry() + FVector(-163,0,-51)));
        TestFalse(TEXT("Restore roof on pavement"), Room.AbovePavement(Room.Porch()));
        TestEqual(TEXT("Keep doorway centered"), Room.BayY(0), 0.);
        TestEqual(TEXT("Preserve cup offset"), Room.BayY(-300) - Room.BayY(-314), 14.);
        TestEqual(TEXT("Preserve shelf clearance"), Room.HalfWidth - Room.BayY(390), 55.);
        const FVector Door(-205, 0, 0), Chair(7, Room.BayY(-314), 0);
        Room.Seats.Add(Chair);
        Room.Barriers.Add(FBox::BuildAABB(FVector(79, Chair.Y, 0), FVector(69,83,1)));
        TestEqual(TEXT("Seat remains available to owner"), Room.Furniture(Door, Chair).Num(), 1);
        TestEqual(TEXT("Other paths avoid seat"), Room.Furniture(Door, FVector::ZeroVector).Num(), 2);
        TArray<FVector> Path;
        TestTrue(TEXT("Accessible table"), ResidentRoute(Door, Chair, Room.Furniture(Door, Chair), Path));
    }
    return true;
}
#endif
