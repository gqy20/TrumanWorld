#include "SandboxGameMode.h"
#include "ResidentMotion.h"
#include "Animation/AnimSequence.h"
#include "Animation/SkeletalMeshActor.h"
#include "Components/SkeletalMeshComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/World.h"
#include "Json.h"
#include "SmartObjectSubsystem.h"
#include "UObject/StrongObjectPtr.h"

namespace
{
struct FTownStation
{
    FSmartObjectSlotHandle Slot;
    FSmartObjectClaimHandle Claim;
    FVector Position;
    FString Agent, Action, Event;
    bool Occupied = false;
    TWeakObjectPtr<UStaticMeshComponent> Prop;
    TWeakObjectPtr<UResidentMotion> User;
    FTransform Rest;
    float Seconds = 0;

    void PutBack(const FString &View, const FString &Key, const TCHAR *Reason)
    {
        if (User.IsValid() && User->CafeCup.IsValid() && User->CafeCup == Prop)
        {
            User->CafeCup.Reset();
            User->CupLift = 0;
            User->UpperWeight = 0;
        }
        if (Prop.IsValid() && (Seconds > 0 || User.IsValid()))
        {
            Prop->SetWorldTransform(Rest);
            UE_LOG(LogTemp, Display, TEXT("TW_RETURN slot=%s agent=%s view=%s reason=%s"), *Key, *Agent, *View, Reason);
        }
        User.Reset();
        Seconds = 0;
    }

    void Release(USmartObjectSubsystem &System, const FString &View, const FString &Key)
    {
        PutBack(View, Key, TEXT("released"));
        if (Claim.IsValid())
        {
            ensure(System.MarkSlotAsFree(Claim));
            UE_LOG(LogTemp, Display, TEXT("TW_RELEASE slot=%s agent=%s view=%s"), *Key, *Agent, *View);
        }
        Agent.Reset();
        Event.Reset();
        Action.Reset();
        Claim = FSmartObjectClaimHandle();
        Occupied = false;
    }
};

struct FStationRequest
{
    TSharedPtr<FJsonObject> Row;
    FString Id, Action;
    TArray<FString> Choices;
    int32 Priority = 0;
    bool Incumbent = false;
};

bool IsChair(const FString &Key)
{
    return Key == TEXT("window") || Key == TEXT("chair") || Key == TEXT("desk") ||
           Key == TEXT("table") || Key == TEXT("wait") || Key.StartsWith(TEXT("sofa"));
}

// Resource IDs from the backend take precedence over any presentation-only assignment.
TArray<FString> PreferredStations(const FString &View, const FString &Resource, const FString &Action,
                                 const FString &Interaction, int32 &Priority)
{
    static const TMap<FString,FString> Bindings = {
        {TEXT("slot:cafe:window-chair:sit"), TEXT("window")},
        {TEXT("slot:cafe:center-chair:sit"), TEXT("chair")},
        {TEXT("slot:cafe:coffee-counter:service"), TEXT("queue")},
        {TEXT("slot:cafe:coffee-counter:queue-1"), TEXT("queue2")},
        {TEXT("slot:cafe:coffee-counter:queue-2"), TEXT("standby1")},
        {TEXT("slot:apartment:living-sofa:sit-1"), TEXT("sofa")},
        {TEXT("slot:apartment:living-sofa:sit-2"), TEXT("sofa2")},
        {TEXT("slot:apartment:kitchen-counter:use"), TEXT("kitchen")}
    };
    if (const FString *Key = Bindings.Find(Resource))
    {
        Priority = 3;
        return {*Key};
    }
    Priority = Action == TEXT("idle") ? 0 : 1;
    if (View == TEXT("Cafe"))
    {
        if (Action == TEXT("drink") || Interaction == TEXT("drink"))
        {
            Priority = 2;
            return {TEXT("window"), TEXT("chair")};
        }
        if (Action == TEXT("queue"))
            return {TEXT("queue2")};
        if (Action == TEXT("use_object"))
            return {Interaction == TEXT("order_coffee") ? TEXT("queue") : TEXT("service")};
        return {TEXT("chair"), TEXT("window")};
    }
    if (View == TEXT("Office"))
    {
        if (Interaction == TEXT("work") || Interaction == TEXT("type") || Interaction == TEXT("write"))
            return {TEXT("desk"), TEXT("chair")};
        if (Action == TEXT("phone"))
            return {TEXT("phone")};
        if (Action == TEXT("use_object") || Interaction == TEXT("print"))
            return {TEXT("printer")};
        return {TEXT("desk"), TEXT("chair")};
    }
    if (View == TEXT("Mall"))
    {
        if (Action == TEXT("queue"))
            return {TEXT("queue")};
        if (Action == TEXT("use_object") || Interaction == TEXT("pay"))
            return {TEXT("checkout")};
        return {TEXT("browse"), TEXT("produce"), TEXT("chair")};
    }
    if (View == TEXT("Clinic"))
    {
        if (Interaction == TEXT("work"))
            return {TEXT("desk")};
        return {TEXT("wait"), TEXT("chair"), TEXT("reception"), TEXT("exam"), TEXT("desk")};
    }
    if (Action == TEXT("use_object") || Interaction == TEXT("prepare_meal"))
        return {TEXT("kitchen")};
    if (Action == TEXT("sleep"))
        return {TEXT("bed")};
    return {TEXT("sofa"), TEXT("sofa2"), TEXT("desk"), TEXT("table")};
}
TMap<FString, FString> AssignStations(TArray<FStationRequest> &Requests, const TMap<FString, FTownStation> &Stations)
{
    Requests.Sort([](const FStationRequest &A, const FStationRequest &B) {
        if (A.Priority != B.Priority)
            return A.Priority > B.Priority;
        if (A.Incumbent != B.Incumbent)
            return A.Incumbent;
        return A.Id < B.Id;
    });

    // Resolve all swaps before releasing old claims. Waiting residents never take the user's slot.
    TMap<FString, FString> Next;
    TSet<FString> Used;
    for (auto &Request : Requests)
    {
        for (const auto &Key : Request.Choices)
            if (Stations.Contains(Key) && !Used.Contains(Key))
            {
                Used.Add(Key);
                Next.Add(Request.Id, Key);
                break;
            }
    }
    // standby1 can itself be an authoritative queue resource. Assign overflow last.
    for (auto &Request : Requests)
    {
        if (Next.Contains(Request.Id))
            continue;
        if (Request.Priority > 0)
            Request.Action = TEXT("queue");
        for (int32 N = 1; N <= 5; ++N)
        {
            const FString Key = FString::Printf(TEXT("standby%d"), N);
            if (!Stations.Contains(Key) || Used.Contains(Key))
                continue;
            Used.Add(Key);
            Next.Add(Request.Id, Key);
            break;
        }
    }
    return Next;
}

}

struct FTownInteraction
{
    FString View, Location;
    TStrongObjectPtr<USmartObjectDefinition> Definition;
    FSmartObjectHandle Handle;
    TMap<FString, FTownStation> Stations;
    TMap<FString, FString> Assignments;
};

void ASandboxGameMode::RegisterTownInteractions(const FString &View, const FString &LocationId,
                                               const TMap<FString, FTransform> &Slots, AActor *Room)
{
    if (!FParse::Param(FCommandLine::Get(), TEXT("TWLive")) || CafeDefinition)
        return;
    ResetTownInteractions();
    auto *System = GetWorld()->GetSubsystem<USmartObjectSubsystem>();
    if (!System || LocationId.IsEmpty())
        return;
    TownInteractions = MakeShared<FTownInteraction>();
    auto &State = *TownInteractions;
    State.View = View;
    State.Location = LocationId;
    State.Definition.Reset(NewObject<USmartObjectDefinition>(this));
    TArray<FString> Keys;
    for (const auto &Pair : Slots)
    {
        if (Pair.Key == TEXT("entry") || (View == TEXT("Flat") && Pair.Key == TEXT("table")))
            continue;
        auto &Slot = State.Definition->DebugAddSlot();
        Slot.Offset = FVector3f(Pair.Value.GetLocation());
        Slot.Rotation = FRotator3f(Pair.Value.Rotator());
        Slot.BehaviorDefinitions.Add(NewObject<UTrumanSlotBehavior>(State.Definition.Get()));
        Keys.Add(Pair.Key);
    }
    State.Handle = System->CreateSmartObject(*State.Definition, FTransform::Identity, FConstStructView());
    TArray<FSmartObjectSlotHandle> Handles;
    System->GetAllSlots(State.Handle, Handles);
    if (!ensure(Handles.Num() == Keys.Num()))
    {
        ResetTownInteractions();
        return;
    }
    for (int32 I = 0; I < Keys.Num(); ++I)
    {
        auto &Station = State.Stations.Add(Keys[I]);
        Station.Slot = Handles[I];
        Station.Position = Slots.FindChecked(Keys[I]).GetLocation();
    }
    TInlineComponentArray<UStaticMeshComponent *> Props(Room);
    for (auto *Prop : Props)
    {
        const TCHAR *Key = Prop->ComponentHasTag(TEXT("TW_WindowCup")) ? TEXT("window")
            : Prop->ComponentHasTag(TEXT("TW_ChairCup")) ? TEXT("chair")
            : Prop->ComponentHasTag(TEXT("TW_PrintSheet")) ? TEXT("printer")
            : Prop->ComponentHasTag(TEXT("TW_CheckoutItem")) ? TEXT("checkout") : nullptr;
        if (Key && State.Stations.Contains(Key))
        {
            auto &Station = State.Stations[Key];
            Station.Prop = Prop;
            Station.Rest = Prop->GetComponentTransform();
        }
    }
    UE_LOG(LogTemp, Display, TEXT("TW_INTERACTIONS view=%s slots=%d"), *View, Keys.Num());
}

void ASandboxGameMode::ResetTownInteractions()
{
    if (!TownInteractions)
        return;
    if (auto *System = GetWorld()->GetSubsystem<USmartObjectSubsystem>())
    {
        for (auto &Pair : TownInteractions->Stations)
            Pair.Value.Release(*System, TownInteractions->View, Pair.Key);
        if (TownInteractions->Handle.IsValid())
            System->DestroySmartObject(TownInteractions->Handle);
    }
    TownInteractions.Reset();
}

bool ASandboxGameMode::TownInteractionSlot(const FString &Id, FString &SlotName) const
{
    if (!TownInteractions)
        return false;
    const auto *Key = TownInteractions->Assignments.Find(Id);
    if (Key)
        SlotName = *Key;
    return Key != nullptr;
}

bool ASandboxGameMode::SyncTownInteractions(const TSharedPtr<FJsonObject> &Data)
{
    if (!TownInteractions)
        return true;
    auto &State = *TownInteractions;
    auto *System = GetWorld()->GetSubsystem<USmartObjectSubsystem>();
    if (!System)
        return false;
    TArray<FStationRequest> Requests;
    for (const auto &Value : Data->GetArrayField(TEXT("items")))
    {
        const auto Row = Value->AsObject();
        FString Location;
        if (!Row || Row->GetStringField(TEXT("kind")) != TEXT("agent") ||
            !Row->TryGetStringField(TEXT("location_id"), Location) || Location != State.Location ||
            Row->GetStringField(TEXT("action")) == TEXT("walk"))
            continue;
        auto &Request = Requests.AddDefaulted_GetRef();
        Request.Row = Row;
        Request.Id = Row->GetStringField(TEXT("id"));
        Request.Action = Row->GetStringField(TEXT("action"));
        FString Resource, Interaction;
        Row->TryGetStringField(TEXT("resource_id"), Resource);
        Row->TryGetStringField(TEXT("interaction"), Interaction);
        if (Request.Action == TEXT("idle") &&
            (((State.View == TEXT("Office") || State.View == TEXT("Clinic")) && Interaction == TEXT("work")) ||
             (State.View == TEXT("Office") && Interaction == TEXT("print")) ||
             (State.View == TEXT("Mall") && Interaction == TEXT("pay"))))
            Request.Action = TEXT("use_object");
        Request.Choices = PreferredStations(State.View, Resource, Request.Action, Interaction, Request.Priority);
        const FString Old = State.Assignments.FindRef(Request.Id);
        Request.Incumbent = Request.Choices.Contains(Old);
        if (Request.Incumbent)
            Request.Choices.Swap(0, Request.Choices.Find(Old));
    }
    const auto Next = AssignStations(Requests, State.Stations);
    for (auto &Pair : State.Stations)
        if (Pair.Value.Claim.IsValid() && Next.FindRef(Pair.Value.Agent) != Pair.Key)
            Pair.Value.Release(*System, State.View, Pair.Key);

    State.Assignments.Reset();
    for (auto &Request : Requests)
    {
        const auto &Row = Request.Row;
        const FString Key = Next.FindRef(Request.Id);
        if (Key.IsEmpty())
            continue;
        auto &Station = State.Stations.FindChecked(Key);
        if (!Station.Claim.IsValid())
        {
            Station.Claim = System->MarkSlotAsClaimed(Station.Slot, ESmartObjectClaimPriority::Normal);
            if (!Station.Claim.IsValid())
                continue;
            Station.Agent = Request.Id;
            UE_LOG(LogTemp, Display, TEXT("TW_RESERVE slot=%s agent=%s view=%s"), *Key, *Station.Agent, *State.View);
        }
        FString Event;
        Row->TryGetStringField(TEXT("interaction_id"), Event);
        if (Station.Action != Request.Action || Station.Event != Event)
            Station.PutBack(State.View, Key, TEXT("interrupted"));
        Station.Action = Request.Action;
        Station.Event = Event;
        State.Assignments.Add(Request.Id, Key);
        Row->SetStringField(TEXT("interior_slot"), Key);
        const TSharedPtr<FJsonObject> *Clips;
        if (!Row->TryGetObjectField(TEXT("clips"), Clips))
            continue;
        const bool Seat = IsChair(Key);
        FString Clip;
        if (!(*Clips)->TryGetStringField(Seat ? TEXT("sit") : *Request.Action, Clip))
            continue;
        Row->SetBoolField(TEXT("seated"), Seat);
        Row->SetStringField(TEXT("clip"), Clip);
        Row->RemoveField(TEXT("upper_clip"));
        FString Upper;
        const bool Overlay = Request.Action == TEXT("drink") || Request.Action == TEXT("read") ||
            Request.Action == TEXT("talk") || Request.Action == TEXT("phone") ||
            Request.Action == TEXT("use_object") || Request.Action == TEXT("wave");
        if (Seat && Overlay && (*Clips)->TryGetStringField(Request.Action, Upper))
            Row->SetStringField(TEXT("upper_clip"), Upper);
        else if (Seat)
            Request.Action = TEXT("sit");
        Row->SetStringField(TEXT("action"), Request.Action);
    }
    return ensure(State.Assignments.Num() <= State.Stations.Num());
}

void ASandboxGameMode::StepTownInteractions(float Delta)
{
    if (!TownInteractions || Delta <= 0)
        return;
    auto *System = GetWorld()->GetSubsystem<USmartObjectSubsystem>();
    if (!System)
        return;
    for (auto &Pair : TownInteractions->Stations)
    {
        auto &Station = Pair.Value;
        if (!Station.Claim.IsValid())
            continue;
        auto *Person = WorldAgents.FindRef(Station.Agent).Get();
        if (!Person)
        {
            TownInteractions->Assignments.Remove(Station.Agent);
            Station.Release(*System, TownInteractions->View, Pair.Key);
            continue;
        }
        auto *Motion = Cast<UResidentMotion>(Person->GetSkeletalMeshComponent()->GetAnimInstance());
        if (!Motion || Motion->Paused || !Motion->Route.IsEmpty() || (Motion->Seated && Motion->Seat < .99f) ||
            FVector::DistSquared2D(Motion->Expected, Station.Position) > 64)
            continue;
        if (!Station.Occupied)
        {
            if (!System->MarkSlotAsOccupied(Station.Claim, UTrumanSlotBehavior::StaticClass()))
            {
                TownInteractions->Assignments.Remove(Station.Agent);
                Station.Release(*System, TownInteractions->View, Pair.Key);
                continue;
            }
            Station.Occupied = true;
            UE_LOG(LogTemp, Display, TEXT("TW_OCCUPIED slot=%s agent=%s view=%s"), *Pair.Key, *Station.Agent, *TownInteractions->View);
        }
        auto *Prop = Station.Prop.Get();
        if (!Prop)
            continue;
        if (Station.Action == TEXT("drink") && Motion->UseUpper && Motion->Upper && Motion->Seated)
        {
            if (!Station.User.IsValid())
            {
                Station.User = Motion;
                Motion->CafeCup = Prop;
                Motion->CupRest = Station.Rest;
                UE_LOG(LogTemp, Display, TEXT("TW_USE slot=%s agent=%s prop=cup view=%s"), *Pair.Key, *Station.Agent, *TownInteractions->View);
            }
            Station.Seconds = FMath::Fmod(Station.Seconds + Delta, 19.f);
            Motion->AnimateCup(Station.Seconds / 19.f);
        }
        else if (Pair.Key == TEXT("printer") && Station.Action == TEXT("use_object"))
        {
            if (Station.Seconds == 0)
                UE_LOG(LogTemp, Display, TEXT("TW_USE slot=printer agent=%s prop=sheet view=%s"), *Station.Agent, *TownInteractions->View);
            Station.Seconds = FMath::Min(2.f, Station.Seconds + Delta);
            const float Feed = FMath::SmoothStep(.15f, 1.9f, Station.Seconds);
            Prop->SetWorldLocation(Station.Rest.GetLocation() + FVector(-24 * Feed, 0, -3 * Feed * Feed));
        }
        else if (Pair.Key == TEXT("checkout") && Station.Action == TEXT("use_object"))
        {
            if (Station.Seconds == 0)
                UE_LOG(LogTemp, Display, TEXT("TW_USE slot=checkout agent=%s prop=item view=%s"), *Station.Agent, *TownInteractions->View);
            Station.Seconds = FMath::Min(2.f, Station.Seconds + Delta);
            const float Scan = FMath::SmoothStep(.25f, 1.65f, Station.Seconds);
            Prop->SetWorldLocation(Station.Rest.GetLocation() + FVector(-41 * Scan, 0, 32 * Scan * (1 - Scan)));
        }
    }
}

#if WITH_DEV_AUTOMATION_TESTS
#include "Misc/AutomationTest.h"

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FTownStationTest, "TrumanWorld.Interaction.StationClaims",
    EAutomationTestFlags::ClientContext | EAutomationTestFlags::EngineFilter)

bool FTownStationTest::RunTest(const FString &Parameters)
{
    TMap<FString, FTownStation> Stations;
    Stations.Add(TEXT("window"));
    Stations.Add(TEXT("standby1"));
    TArray<FStationRequest> People;
    for (const TCHAR *Id : {TEXT("alice"), TEXT("bob")})
    {
        auto &Person = People.AddDefaulted_GetRef();
        Person.Id = Id;
        Person.Action = TEXT("drink");
        Person.Choices = PreferredStations(TEXT("Cafe"),
            Person.Id == TEXT("bob") ? TEXT("slot:cafe:window-chair:sit") : TEXT(""),
            Person.Action, TEXT("drink"), Person.Priority);
    }
    auto Next = AssignStations(People, Stations);
    TestEqual(TEXT("Explicit occupant wins"), Next.FindRef(TEXT("bob")), FString(TEXT("window")));
    TestEqual(TEXT("Competing resident waits"), Next.FindRef(TEXT("alice")), FString(TEXT("standby1")));
    TestEqual(TEXT("Wait pose"), People.Last().Action, FString(TEXT("queue")));
    People.RemoveAt(0);
    Next = AssignStations(People, Stations);
    TestEqual(TEXT("Station available after release"), Next.FindRef(TEXT("alice")), FString(TEXT("window")));
    Stations.Add(TEXT("standby2"));
    for (const TCHAR *Id : {TEXT("bob"), TEXT("zoe")})
    {
        auto &Person = People.AddDefaulted_GetRef();
        Person.Id = Id;
        Person.Action = TEXT("queue");
        Person.Choices = {Person.Id == TEXT("bob") ? TEXT("window") : TEXT("standby1")};
        Person.Priority = 3;
    }
    People[0].Priority = 3;
    Next = AssignStations(People, Stations);
    TestEqual(TEXT("Keep explicit queue position"), Next.FindRef(TEXT("zoe")), FString(TEXT("standby1")));
    TestEqual(TEXT("Overflow cannot take another claim"), Next.FindRef(TEXT("bob")), FString(TEXT("standby2")));
    int32 Priority = 0;
    TestEqual(TEXT("Use desk for routine work"), PreferredStations(TEXT("Office"), TEXT(""),
        TEXT("use_object"), TEXT("work"), Priority)[0], FString(TEXT("desk")));
    FTownStation Drink;
    auto *Motion = NewObject<UResidentMotion>(NewObject<USkeletalMeshComponent>());
    auto *Cup = NewObject<UStaticMeshComponent>();
    Drink.Rest = FTransform(FVector(13,45,60));
    Drink.Prop = Cup;
    Drink.User = Motion;
    Motion->CafeCup = Cup;
    Motion->CupLift = Motion->UpperWeight = 1.f;
    Drink.PutBack(TEXT("Cafe"), TEXT("window"), TEXT("interrupted"));
    TestTrue(TEXT("Interrupted drink restores prop"), Cup->GetComponentTransform().Equals(Drink.Rest));
    TestTrue(TEXT("Interrupted drink clears grip"), !Motion->CafeCup.IsValid() &&
        Motion->CupLift == 0 && Motion->UpperWeight == 0);
    return true;
}
#endif
