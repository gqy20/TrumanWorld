#include "SandboxGameMode.h"
#include "ResidentMotion.h"
#include "Animation/AnimSequence.h"
#include "Animation/SkeletalMeshActor.h"
#include "Components/SkeletalMeshComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/World.h"
#include "Engine/StaticMesh.h"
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
    FString Agent, Action, Event, Interaction;
    bool Occupied = false;
    TWeakObjectPtr<UStaticMeshComponent> Prop;
    TWeakObjectPtr<UResidentMotion> User;
    FTransform Rest;
    float Seconds = 0;

    void PutBack(const FString &View, const FString &Key, const TCHAR *Reason)
    {
        if (User.IsValid())
            User->CounterReach = 0.f;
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
        Interaction.Reset();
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
    int32 FirstTick = 0;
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
            return {TEXT("queue2"), TEXT("standby1")};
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
        if (A.FirstTick != B.FirstTick)
            return A.FirstTick < B.FirstTick;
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
    // Rank overflow first, then keep its occupants in place. Explicit queue claims win above.
    TArray<FString, TInlineAllocator<5>> Available;
    for (int32 N = 1; N <= 5; ++N)
    {
        const FString Key = FString::Printf(TEXT("standby%d"), N);
        if (Stations.Contains(Key) && !Used.Contains(Key))
            Available.Add(Key);
    }
    TArray<FString, TInlineAllocator<5>> Overflow;
    for (auto &Request : Requests)
    {
        if (Next.Contains(Request.Id))
            continue;
        if (Request.Priority > 0)
            Request.Action = TEXT("queue");
        if (Overflow.Num() < Available.Num())
            Overflow.Add(Request.Id);
    }
    for (int32 I = Available.Num() - 1; I >= 0; --I)
    {
        const FString &Id = Stations.FindChecked(Available[I]).Agent;
        if (Overflow.RemoveSingle(Id))
        {
            Next.Add(Id, Available[I]);
            Available.RemoveAt(I);
        }
    }
    for (int32 I = 0; I < Overflow.Num(); ++I)
        Next.Add(Overflow[I], Available[I]);
    return Next;
}

// The cup slides freely across the middle of the counter between the two reachable edges.
struct FCounterPose
{
    float Sender, Receiver, Slide, Lift;
    int32 Stage;
};

FCounterPose CounterPose(float Time)
{
    const float Sender = FMath::SmoothStep(0.f, .55f, Time) * (1.f - FMath::SmoothStep(.9f, 1.25f, Time));
    const float Receiver = FMath::SmoothStep(1.25f, 1.65f, Time) * (1.f - FMath::SmoothStep(2.85f, 3.4f, Time));
    const float Slide = FMath::SmoothStep(.72f, 1.85f, Time);
    const float Lift = FMath::SmoothStep(1.85f, 2.25f, Time) * (1.f - FMath::SmoothStep(2.4f, 2.85f, Time));
    return {Sender, Receiver, Slide, Lift, Time < .72f ? 0 : Time < 1.65f ? 1 : Time < 3.4f ? 2 : 3};
}

}

struct FTownInteraction
{
    FString View, Location;
    TStrongObjectPtr<USmartObjectDefinition> Definition;
    FSmartObjectHandle Handle;
    TMap<FString, FTownStation> Stations;
    TMap<FString, FString> Assignments;
    TMap<FString, int32> Arrival;
    FString ServedOrder, ServedAgent;

    void Counter(UResidentMotion *Sender, UResidentMotion *Receiver, float Delta)
    {
        auto *From = Stations.Find(TEXT("service"));
        auto *To = Stations.Find(TEXT("queue"));
        if (!From || !To || !From->Prop.IsValid())
            return;
        if (!Sender || !Receiver || From->Interaction != TEXT("work") ||
            To->Interaction != TEXT("order_coffee") || To->Event.IsEmpty() ||
            From->Action != TEXT("use_object") || To->Action != TEXT("use_object"))
        {
            if (From->User.IsValid() || To->User.IsValid())
            {
                From->PutBack(View, TEXT("service"), TEXT("interrupted"));
                To->PutBack(View, TEXT("queue"), TEXT("interrupted"));
            }
            return;
        }
        if (From->Seconds == 0 && ServedOrder == To->Event && ServedAgent == To->Agent)
            return;
        From->User = Sender;
        To->User = Receiver;
        const int32 Last = From->Seconds == 0 ? -1 : CounterPose(From->Seconds).Stage;
        if (Last == 3)
            return;
        From->Seconds += Delta;
        const auto Pose = CounterPose(From->Seconds);
        if (Pose.Stage != Last)
        {
            static const TCHAR *Stages[] = {TEXT("reach"), TEXT("slide"), TEXT("receive"), TEXT("placed")};
            UE_LOG(LogTemp, Display, TEXT("TW_HANDOFF view=Cafe order=%s from=%s to=%s phase=%s"),
                   *To->Event, *From->Agent, *To->Agent, Stages[Pose.Stage]);
        }
        if (Pose.Stage == 3)
        {
            ServedAgent = To->Agent;
            ServedOrder = To->Event;
        }
        auto *Cup = From->Prop.Get();
        Cup->SetWorldLocation(From->Rest.GetLocation() + FVector(-70 * Pose.Slide, 0, 9 * Pose.Lift));
        Sender->CounterTarget = Receiver->CounterTarget = Cup->GetComponentTransform()
            .TransformPosition(Cup->GetStaticMesh()->GetBoundingBox().GetCenter());
        Sender->CounterReach = Pose.Sender;
        Receiver->CounterReach = Pose.Receiver;
    }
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
            : Prop->ComponentHasTag(TEXT("TW_CounterCup")) ? TEXT("service")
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

void UResidentMotion::UseFacility(int32 Code, int32 Focus, const FString& Room, double Now)
{
    FacilityRoom=Room;
    FacilitySlot.Reset();
    FacilityClip=TEXT("use_object");
    FacilityArrived=false;
    FacilityUntil=Now+14.;
    if (Code==92 || Code==91)
    {
        if (Code==92) FacilityClip=TEXT("sit");
        if (Room==TEXT("Cafe"))
        {
            FacilitySlot=Focus==200 ? TEXT("chair") : TEXT("window");
            if (Code==91) FacilityClip=TEXT("drink");
        }
        else if (Room==TEXT("Home") || Room==TEXT("Flat"))
            FacilitySlot=Focus==202 ? TEXT("desk") : TEXT("sofa");
        else
            FacilitySlot=Focus==202 ? TEXT("desk") : TEXT("chair");
    }
    else if (Code==65 && (Room==TEXT("Office") || Room==TEXT("Flat")))
        FacilitySlot=TEXT("desk");
    else if (Code==93 && Room==TEXT("Cafe"))
        FacilitySlot=TEXT("machine");
    else if (Code==90 && Room==TEXT("Mall"))
        FacilitySlot=TEXT("checkout");
    else if ((Code==76 || Code==90) && Room==TEXT("Cafe"))
        FacilitySlot=TEXT("queue");
    if (!FacilitySlot.IsEmpty())
        UE_LOG(LogTemp,Display,TEXT("TW_FACILITY_REQUEST code=%d slot=%s"),Code,*FacilitySlot);
}

bool ASandboxGameMode::SyncTownInteractions(const TSharedPtr<FJsonObject> &Data, const FString &Unit)
{
    if (!TownInteractions)
        return true;
    auto &State = *TownInteractions;
    auto *System = GetWorld()->GetSubsystem<USmartObjectSubsystem>();
    if (!System)
        return false;
    TArray<FStationRequest> Requests;
    const int32 Tick = Data->GetIntegerField(TEXT("tick"));
    const TSharedPtr<FJsonObject>* Player=nullptr;
    FString Controlled;
    bool Entered=false;
    if (Data->TryGetObjectField(TEXT("player"),Player) && (*Player)->TryGetBoolField(TEXT("entered"),Entered) && Entered)
        (*Player)->TryGetStringField(TEXT("id"),Controlled);
    for (const auto &Value : Data->GetArrayField(TEXT("items")))
    {
        const auto Row = Value->AsObject();
        FString Location;
        if (!Row || Row->GetStringField(TEXT("kind")) != TEXT("agent") ||
            !Row->TryGetStringField(TEXT("location_id"), Location) || Location != State.Location ||
            Row->GetStringField(TEXT("action")) == TEXT("walk"))
            continue;
        FString Residence, Intent;
        Row->TryGetStringField(TEXT("room_id"), Residence);
        Row->TryGetStringField(TEXT("intent"), Intent);
        if (Residence != Unit || Intent == TEXT("move"))
            continue;
        auto &Request = Requests.AddDefaulted_GetRef();
        Request.Row = Row;
        Request.Id = Row->GetStringField(TEXT("id"));
        const auto *Arrival = State.Arrival.Find(Request.Id);
        Request.FirstTick = Arrival ? *Arrival : Tick;
        Request.Action = Row->GetStringField(TEXT("action"));
        FString Resource, Interaction;
        Row->TryGetStringField(TEXT("resource_id"), Resource);
        Row->TryGetStringField(TEXT("interaction"), Interaction);
        if (Request.Action == TEXT("idle") &&
            (((State.View == TEXT("Office") || State.View == TEXT("Clinic") || State.View == TEXT("Cafe")) &&
              Interaction == TEXT("work")) ||
             (State.View == TEXT("Office") && Interaction == TEXT("print")) ||
             (State.View == TEXT("Mall") && Interaction == TEXT("pay"))))
            Request.Action = TEXT("use_object");
        Request.Choices = PreferredStations(State.View, Resource, Request.Action, Interaction, Request.Priority);
        bool HasCue=false;
        if (Request.Id==Controlled && Request.Priority<3)
        {
            auto* Avatar=WorldAgents.FindRef(Request.Id).Get();
            auto* Motion=Avatar ? Cast<UResidentMotion>(Avatar->GetSkeletalMeshComponent()->GetAnimInstance()) : nullptr;
            if (Motion && Motion->FacilityRoom==State.View && State.Stations.Contains(Motion->FacilitySlot) &&
                Motion->FacilityUntil>GetWorld()->GetTimeSeconds())
            {
                HasCue=true;
                Request.Choices={Motion->FacilitySlot};
                if (State.View==TEXT("Cafe") && IsChair(Motion->FacilitySlot))
                    Request.Choices.Add(Motion->FacilitySlot==TEXT("window") ? TEXT("chair") : TEXT("window"));
                Request.Action=Motion->FacilityClip;
                Request.Priority=2;
            }
        }
        const FString Old = State.Assignments.FindRef(Request.Id);
        Request.Incumbent = Request.Choices.Contains(Old);
        if (!HasCue && Request.Incumbent && Request.Action != TEXT("queue"))
            Request.Choices.Swap(0, Request.Choices.Find(Old));
    }
    const auto Next = AssignStations(Requests, State.Stations);
    for (auto &Pair : State.Stations)
        if (Pair.Value.Claim.IsValid() && Next.FindRef(Pair.Value.Agent) != Pair.Key)
            Pair.Value.Release(*System, State.View, Pair.Key);

    State.Assignments.Reset();
    State.Arrival.Reset();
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
        FString Event, Interaction;
        Row->TryGetStringField(TEXT("interaction_id"), Event);
        Row->TryGetStringField(TEXT("interaction"), Interaction);
        if (Station.Action != Request.Action || Station.Event != Event || Station.Interaction != Interaction)
            Station.PutBack(State.View, Key, TEXT("interrupted"));
        Station.Interaction = Interaction;
        Station.Action = Request.Action;
        Station.Event = Event;
        State.Assignments.Add(Request.Id, Key);
        State.Arrival.Add(Request.Id, Request.FirstTick);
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
    if (State.View == TEXT("Cafe"))
    {
        const auto *From = State.Stations.Find(TEXT("service"));
        const auto *To = State.Stations.Find(TEXT("queue"));
        if (From && To && From->User.IsValid() != To->User.IsValid())
            State.Counter(nullptr, nullptr, 0);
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
    UResidentMotion *Sender = nullptr, *Receiver = nullptr;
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
        if (!Motion->FacilityArrived && Motion->FacilityRoom==TownInteractions->View &&
            Motion->FacilityUntil>GetWorld()->GetTimeSeconds() && Motion->FacilityClip==Station.Action &&
            (Pair.Key==Motion->FacilitySlot || (IsChair(Pair.Key) && IsChair(Motion->FacilitySlot))))
        {
            Motion->FacilityArrived=true;
            UE_LOG(LogTemp,Display,TEXT("TW_FACILITY_READY slot=%s agent=%s clip=%s seated=%d"),
                   *Pair.Key,*Station.Agent,*Station.Action,Motion->Seated);
        }
        if (Pair.Key == TEXT("service"))
            Sender = Motion;
        if (Pair.Key == TEXT("queue"))
            Receiver = Motion;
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
    if (TownInteractions->View == TEXT("Cafe"))
        TownInteractions->Counter(Sender, Receiver, Delta);
}

#if WITH_DEV_AUTOMATION_TESTS
#include "Misc/AutomationTest.h"

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FTownStationTest, "TrumanWorld.Interaction.StationClaims",
    EAutomationTestFlags::ClientContext | EAutomationTestFlags::EngineFilter)

bool FTownStationTest::RunTest(const FString &Parameters)
{
    auto* Guest=NewObject<UResidentMotion>(NewObject<USkeletalMeshComponent>());
    Guest->UseFacility(92,201,TEXT("Cafe"),0.);
    TestEqual(TEXT("Window seat"),Guest->FacilitySlot,FString(TEXT("window")));
    Guest->UseFacility(91,201,TEXT("Cafe"),1.);
    TestEqual(TEXT("Drink using the seated overlay"),Guest->FacilityClip,FString(TEXT("drink")));
    Guest->UseFacility(93,204,TEXT("Cafe"),2.);
    TestEqual(TEXT("Coffee machine"),Guest->FacilitySlot,FString(TEXT("machine")));
    Guest->UseFacility(65,202,TEXT("Office"),3.);
    TestEqual(TEXT("Desk"),Guest->FacilitySlot,FString(TEXT("desk")));
    Guest->UseFacility(93,204,TEXT("Office"),4.);
    TestTrue(TEXT("No coffee machine in the office"),Guest->FacilitySlot.IsEmpty());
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
    Stations.FindChecked(TEXT("standby1")).Agent = TEXT("bob");
    Next = AssignStations(People, Stations);
    TestEqual(TEXT("Explicit queue displaces overflow"), Next.FindRef(TEXT("zoe")), FString(TEXT("standby1")));
    People.Reset();
    for (const TCHAR *Id : {TEXT("alice"), TEXT("bob"), TEXT("zoe")})
        People.AddDefaulted_GetRef().Id = Id;
    Stations.FindChecked(TEXT("standby2")).Agent = TEXT("zoe");
    Next = AssignStations(People, Stations);
    TestEqual(TEXT("Keep the waiting spot across ranking changes"), Next.FindRef(TEXT("bob")), FString(TEXT("standby1")));
    TestEqual(TEXT("First arrival gets remaining spot"), Next.FindRef(TEXT("alice")), FString(TEXT("standby2")));
    TestFalse(TEXT("Previous spot cannot skip the queue"), Next.Contains(TEXT("zoe")));
    Stations.Add(TEXT("queue2"));
    People.Reset();
    for (const TCHAR *Id : {TEXT("zoe"), TEXT("alice")})
    {
        auto &Waiting = People.AddDefaulted_GetRef();
        Waiting.Id = Id;
        Waiting.FirstTick = Waiting.Id == TEXT("zoe") ? 1 : 2;
        Waiting.Action = TEXT("queue");
        Waiting.Choices = PreferredStations(TEXT("Cafe"), TEXT(""), Waiting.Action, TEXT("wait"), Waiting.Priority);
    }
    Next = AssignStations(People, Stations);
    TestEqual(TEXT("Earlier arrival leads the queue"), Next.FindRef(TEXT("zoe")), FString(TEXT("queue2")));
    TestEqual(TEXT("Second customer stays in line"), Next.FindRef(TEXT("alice")), FString(TEXT("standby1")));
    const TArray<FResidentPeer> Line = {{FVector(85,0,0), FVector::ForwardVector}};
    const auto Approach = ResidentStep(FVector::ZeroVector, FVector(200,0,0), 5., Line, {});
    TestTrue(TEXT("Slow before queuing without stepping out of line"),
        Approach.X > 0 && Approach.X < 5 && Approach.Y == 0);
    float Distance = 0;
    for (int32 Frame = 0; Frame <= 110; ++Frame)
    {
        const auto Pose = CounterPose(Frame / 30.f);
        TestTrue(TEXT("Only one grip at a time"), Pose.Sender * Pose.Receiver == 0.f);
        TestTrue(TEXT("Cup stays on counter until held"), Pose.Lift == 0.f || Pose.Receiver == 1.f);
        TestTrue(TEXT("No backward sliding"), Pose.Slide >= Distance);
        Distance = Pose.Slide;
    }
    const auto End = CounterPose(3.5f);
    TestTrue(TEXT("Cup released on receiving edge"), End.Slide == 1 && End.Lift == 0 && End.Receiver == 0);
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
