#include "SandboxGameMode.h"
#include "ResidentMotion.h"
#include "ResidentTree.h"
#include "TownExterior.h"
#include "TownDirector.h"
#include "SmartObjectSubsystem.h"
#include "Animation/AnimSingleNodeInstance.h"
#include "Animation/AnimSequence.h"
#include "Animation/SkeletalMeshActor.h"
#include "Camera/CameraActor.h"
#include "Camera/CameraComponent.h"
#include "GameFramework/PlayerController.h"
#include "Components/DirectionalLightComponent.h"
#include "Components/SkeletalMeshComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Engine/DirectionalLight.h"
#include "Engine/SkeletalMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "Engine/Engine.h"
#include "Engine/AssetManager.h"
#include "Engine/StreamableManager.h"
#include "Misc/PackageName.h"
#include "Json.h"
#include "Materials/MaterialInterface.h"
#include "Misc/FileHelper.h"
#if WITH_DEV_AUTOMATION_TESTS
#include "Misc/AutomationTest.h"
#endif
#include "HAL/FileManager.h"
#include "HAL/PlatformMemory.h"
#include "DynamicRHI.h"
#include "RenderUtils.h"
#include "RHIStats.h"
#include "TimerManager.h"
#include "UnrealClient.h"
#if WITH_EDITOR
#include "AssetCompilingManager.h"
#endif

DEFINE_LOG_CATEGORY_STATIC(LogTrumanSnapshot, Log, All);
DEFINE_LOG_CATEGORY_STATIC(LogTrumanReplay, Log, All);

namespace
{
using FRow = TSharedPtr<FJsonObject>;

bool BindResidentMesh(USkeletalMeshComponent *Component, USkeletalMesh *Mesh)
{
    Component->SetCollisionEnabled(ECollisionEnabled::NoCollision);
    Component->SetSkeletalMeshAsset(Mesh);
    if (GUsingNullRHI)
        return true;
    const auto Platform = GetFeatureLevelShaderPlatform(Component->GetWorld()->GetFeatureLevel());
    const int32 Lods = Component->GetNumLODs();
    int32 Cached = 0;
    for (int32 Lod = 0; Lod < Lods; ++Lod)
        Cached += Component->IsSkinCacheAllowed(Lod, Component->GetWorld()->GetFeatureLevel()) ? 1 : 0;
    const bool Inline = AreInlineSkinningShadersEnabled(Platform);
    UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_SKIN_PATH mesh=%s lods=%d cached=%d inline=%d morphs=%d"),
           *Mesh->GetName(), Lods, Cached, Inline, Mesh->GetMorphTargets().Num());
    if (Inline || !IsGPUSkinCacheAvailable(Platform) || Lods == 0 || Cached != Lods)
    {
        UE_LOG(LogTrumanSnapshot, Error, TEXT("TW_SKIN_UNAVAILABLE mesh=%s reason=check_cooked_skin_cache"), *Mesh->GetName());
        return false;
    }
    return true;
}

bool ReadPoint(const FRow &Row, const TCHAR *Key, FVector &Point)
{
    const TArray<TSharedPtr<FJsonValue>> *V = nullptr;
    return Row->TryGetArrayField(Key, V) && V->Num() == 3 && (*V)[0]->TryGetNumber(Point.X) &&
           (*V)[1]->TryGetNumber(Point.Y) && (*V)[2]->TryGetNumber(Point.Z) && !Point.ContainsNaN();
}

template <typename T> T *GeneratedAsset(const FString &Path, const TCHAR *Folder)
{
    if (!Path.StartsWith(FString(TEXT("/Game/Generated/Automation/")) + Folder) ||
        Path.Contains(TEXT("..")))
        return nullptr;
    return LoadObject<T>(nullptr, *Path);
}
} // namespace

template <typename T> T *ASandboxGameMode::ResidentAsset(const FString &Path)
{
    if (auto *Cached = ResidentAssets.FindRef(Path).Get())
        return Cast<T>(Cached);
    T *Asset = GeneratedAsset<T>(Path, TEXT("Characters/"));
    if (Asset)
        ResidentAssets.Add(Path, Asset);
    return Asset;
}

bool ASandboxGameMode::BuildCafe(const FRow &Cafe, FVector Center)
{
    const auto &Meshes = Cafe->GetObjectField(TEXT("meshes"));
#if WITH_EDITOR
    for (const auto &Pair : Meshes->Values)
        if (!GeneratedAsset<UStaticMesh>(Pair.Value->AsString(), TEXT("LOD/")))
            return false;
    for (const TCHAR *Name : {TEXT("Oak"), TEXT("Paper"), TEXT("Pine"), TEXT("Sand")})
        if (!GeneratedAsset<UMaterialInterface>(
            FString::Printf(TEXT("/Game/Generated/Automation/Previews/M_%s.M_%s"), Name, Name),
            TEXT("Previews/")))
            return false;
    FAssetCompilingManager::Get().FinishAllCompilation();
#endif
    auto Spawn = [this](UStaticMesh *Mesh, FVector P, double Yaw, FVector Scale) {
        auto *Actor = GetWorld()->SpawnActor<AStaticMeshActor>(P, FRotator(0, Yaw, 0));
        auto *C = Actor->GetStaticMeshComponent();
        C->SetMobility(EComponentMobility::Movable);
        C->SetStaticMesh(Mesh);
        C->SetCollisionEnabled(ECollisionEnabled::QueryOnly);
        Actor->SetActorScale3D(Scale);
        return C;
    };
    auto Prop = [&](const TCHAR *Key, FVector P, double Height, double Yaw) {
        auto *Mesh = GeneratedAsset<UStaticMesh>(Meshes->GetStringField(Key), TEXT("LOD/"));
        if (!Mesh || Mesh->GetBoundingBox().GetSize().Z <= 0)
            return false;
        auto Box = Mesh->GetBoundingBox();
        double Scale = Height / Box.GetSize().Z;
        auto Pivot = Box.GetCenter();
        Pivot.Z = Box.Min.Z;
        Spawn(Mesh, P - FRotator(0,Yaw,0).RotateVector(Pivot) * Scale, Yaw, FVector(Scale));
        return true;
    };
    auto *Cube = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cube.Cube"));
    auto Box = [&](FVector P, FVector Size, FString Color) {
        if (P.Z > 0)
            Footprints.Add(FBox::BuildAABB(Center + FVector(P.X,P.Y,0),
                FVector(Size.X/2 + 32, Size.Y/2 + 32, 1)));
        auto *C = Spawn(Cube, Center + P, 0, Size / 100.);
        auto *Mat = GeneratedAsset<UMaterialInterface>(
            FString::Printf(TEXT("/Game/Generated/Automation/Previews/M_%s.M_%s"), *Color, *Color),
            TEXT("Previews/"));
        if (Mat)
            C->SetMaterial(0, Mat);
    };
    Box({0,-50,0}, {510,760,6}, TEXT("Oak"));
    Box({250,-50,118}, {10,760,236}, TEXT("Pine"));
    Box({0,-425,46}, {500,10,92}, TEXT("Paper"));
    Box({105,255,50}, {230,74,100}, TEXT("Pine"));
    Box({105,255,103}, {240,80,6}, TEXT("Sand"));
    Box({60,-200,39}, {80,80,78}, TEXT("Oak"));
    Footprints.Add(FBox::BuildAABB(Center + FVector(-210,-380,0), FVector(65,65,1)));
    for (const auto &Value : Cafe->GetArrayField(TEXT("slots")))
    {
        auto Row = Value->AsObject();
        FVector P;
        if (Row->GetStringField(TEXT("kind")) != TEXT("sit"))
            continue;
        if (!ReadPoint(Row, TEXT("position"), P) ||
            !Prop(TEXT("chair"), P, 91, Row->GetNumberField(TEXT("yaw")) + 90))
            return false;
        Chairs.Add(P);
    }
    FVector Entry;
    if (!ReadPoint(Cafe, TEXT("entrance"), Entry))
        return false;
    const FVector Outside = Entry + FVector(-210,0,95);
    const FVector Inside = Center + FVector(0,0,95);
    auto Blocked = [&](FVector A, FVector B) {
        return GetWorld()->SweepTestByChannel(A, B, FQuat::Identity, ECC_Visibility,
                                               FCollisionShape::MakeCapsule(32, 88));
    };
    if (Blocked(Outside, Inside) || Blocked(Inside, Outside) ||
        !Blocked(Inside, Inside + FVector(0,255,0)))
    {
        UE_LOG(LogTrumanSnapshot, Error, TEXT("TW_CAFE_CLEARANCE_FAILED"));
        return false;
    }
    UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_CAFE_CLEARANCE entrance=clear exit=clear counter=blocked"));
    return Prop(TEXT("tv"), Center + FVector(223,-100,135), 60, 180) &&
           Prop(TEXT("plant"), Center + FVector(-210,-380,3), 95, 0) &&
           Prop(TEXT("coffee_machine"), Center + FVector(15,250,106), 54, 0) &&
           Prop(TEXT("cup"), Center + FVector(58,240,106), 10, 0) &&
           Prop(TEXT("cup"), Center + FVector(59,-200,78), 10, 0);
}

bool ASandboxGameMode::SyncCafe(const FRow &Data)
{
    const FRow *Cafe = nullptr;
    if (!Data->TryGetObjectField(TEXT("cafe"), Cafe))
        return !CafeDefinition;
    auto *System = GetWorld()->GetSubsystem<USmartObjectSubsystem>();
    const auto &Rows = (*Cafe)->GetArrayField(TEXT("slots"));
    if (!System || Rows.IsEmpty())
        return false;
    if (!CafeDefinition)
    {
        CafeDefinition = NewObject<USmartObjectDefinition>(this);
        for (const auto &Value : Rows)
        {
            auto Row = Value->AsObject();
            FVector P;
            if (!ReadPoint(Row, TEXT("position"), P))
                return false;
            auto &Slot = CafeDefinition->DebugAddSlot();
            Slot.Offset = FVector3f(P);
            Slot.Rotation = FRotator3f(0, Row->GetNumberField(TEXT("yaw")), 0);
            Slot.BehaviorDefinitions.Add(NewObject<UTrumanSlotBehavior>(CafeDefinition));
        }
        auto Handle = System->CreateSmartObject(*CafeDefinition, FTransform::Identity, FConstStructView());
        TArray<FSmartObjectSlotHandle> Handles;
        System->GetAllSlots(Handle, Handles);
        if (Handles.Num() != Rows.Num())
            return false;
        for (int32 I = 0; I < Handles.Num(); ++I)
        {
            auto Row = Rows[I]->AsObject();
            FString Id = Row->GetStringField(TEXT("id"));
            CafeSlots.Add(Id, Handles[I]);
            UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_SLOT id=%s zone=%s"), *Id,
                   *Row->GetStringField(TEXT("zone")));
        }
    }
    TMap<FString, FString> Next;
    for (const auto &Value : Rows)
    {
        auto Row = Value->AsObject();
        FString Id = Row->GetStringField(TEXT("id"));
        FString AgentId = Row->GetStringField(TEXT("owner"));
        if (!CafeSlots.Contains(Id))
            return false;
        if (!AgentId.IsEmpty())
            Next.Add(Id, AgentId);
    }
    for (const auto &Pair : CafeOwners)
        if (Next.FindRef(Pair.Key) != Pair.Value)
        {
            if (!System->MarkSlotAsFree(CafeClaims.FindChecked(Pair.Key)))
                return false;
            CafeClaims.Remove(Pair.Key);
            UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_RELEASE slot=%s agent=%s"), *Pair.Key, *Pair.Value);
        }
    for (const auto &Pair : Next)
        if (!CafeClaims.Contains(Pair.Key))
        {
            auto Claim = System->MarkSlotAsClaimed(CafeSlots.FindChecked(Pair.Key), ESmartObjectClaimPriority::Normal);
            if (!Claim.IsValid() || !System->MarkSlotAsOccupied(Claim, UTrumanSlotBehavior::StaticClass()))
                return false;
            CafeClaims.Add(Pair.Key, Claim);
            UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_OCCUPIED slot=%s agent=%s"), *Pair.Key, *Pair.Value);
        }
    CafeOwners = MoveTemp(Next);
    return true;
}

FString ASandboxGameMode::EvidenceDir()
{
    FString Id;
    if (!FParse::Value(FCommandLine::Get(), TEXT("TWEvidence="), Id) || Id.IsEmpty() ||
        Id.Len() > 64)
        return FString();
    for (TCHAR C : Id)
        if (!FChar::IsAlnum(C) && C != TEXT('-'))
            return FString();
    return FPaths::ConvertRelativePathToFull(FPaths::ProjectSavedDir() / TEXT("Automation/runs") / Id);
}

bool ASandboxGameMode::ReadScene(const FString &RelativePath, TSharedPtr<FJsonObject> &OutScene) const
{
    FString File;
    if (EvidenceDir().IsEmpty() || !FFileHelper::LoadFileToString(File, *(EvidenceDir() / RelativePath)))
        return false;
    TSharedPtr<FJsonObject> Data;
    if (!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(File), Data) || !Data.IsValid())
        return false;
    const TArray<TSharedPtr<FJsonValue>> *Items = nullptr;
    const TArray<TSharedPtr<FJsonValue>> *Roads = nullptr;
    if (!Data->TryGetArrayField(TEXT("items"), Items) || !Data->TryGetArrayField(TEXT("roads"), Roads) ||
        Items->IsEmpty() || Items->Num() > 512 || Roads->Num() > 2048)
        return false;
    OutScene = Data;
    return true;
}

// Only the two surveyed positions can move geometry, including in offline replays.
static FVector ProjectSite(const FString& Id, const FVector& Origin, const FJsonObject& Project)
{
    double Site, X, Y;
    if (!Project.TryGetNumberField(TEXT("site"), Site) || Site != 1 ||
        !Project.TryGetNumberField(TEXT("x"), X) || !Project.TryGetNumberField(TEXT("y"), Y))
        return Origin;
    const FVector Candidate = Origin + (Id == TEXT("square") ? FVector(0,-100,0) : FVector(100,0,0));
    return Candidate.X == X && Candidate.Y == Y ? Candidate : Origin;
}

void ASandboxGameMode::BindDelivery(const FString& Id, ASkeletalMeshActor* Avatar)
{
    auto* Body = Avatar->GetSkeletalMeshComponent();
    for (auto& Pair : Lots)
    {
        auto& Lot = Pair.Value;
        if (Lot.Worker != Id || !Lot.Delivery.IsValid() || Lot.Hands.Get() == Body)
            continue;
        if (Lot.Hands.IsValid())
            Lot.Hands->UnregisterOnBoneTransformsFinalizedDelegate(Lot.HandUpdate);
        Lot.Hands = Body;
        const FBox Box = CastChecked<AStaticMeshActor>(Lot.Delivery.Get())->GetStaticMeshComponent()
            ->GetStaticMesh()->GetBoundingBox();
        const FVector Grip = Box.GetCenter() * Lot.Delivery->GetActorScale3D();
        // Sample both wrists after the walk/carry blend. Keep the load upright instead of copying wrist roll.
        Lot.HandUpdate = Body->RegisterOnBoneTransformsFinalizedDelegate(
            FOnBoneTransformsFinalizedMultiCast::FDelegate::CreateWeakLambda(this,
                [Hands = Lot.Hands, Prop = Lot.Delivery, Grip]() {
                    if (!Hands.IsValid() || !Prop.IsValid())
                        return;
                    const FVector Forward = Hands->GetRightVector();
                    const FVector Mid = Hands->DoesSocketExist(TEXT("hand_l")) && Hands->DoesSocketExist(TEXT("hand_r"))
                        ? (Hands->GetSocketLocation(TEXT("hand_l")) + Hands->GetSocketLocation(TEXT("hand_r"))) * .5
                        : Hands->GetComponentLocation() + Forward * 36 + FVector(0,0,97);
                    const FRotator Turn(0, Forward.Rotation().Yaw, 0);
                    Prop->SetActorLocationAndRotation(Mid + Forward * 8 - Turn.RotateVector(Grip), Turn);
                }));
        Lot.Delivery->SetActorHiddenInGame(SelectedLot == Pair.Key && LotLayer == 2);
        UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_FURNITURE_CARRY id=%s project_id=%s"), *Id, *Pair.Key);
    }
}

void ASandboxGameMode::ShowLotLayer(const FString& Key, int32 Layer)
{
    SelectedLot = Key;
    LotLayer = Layer;
    for (auto& Pair : Lots)
    {
        auto& Lot = Pair.Value;
        const bool Selected = Key == Pair.Key;
        const bool Preview = Selected && Layer == 2 && !Lot.Phase.IsEmpty();
        if (Lot.Delivery.IsValid())
            Lot.Delivery->SetActorHiddenInGame(Preview || !Lot.Hands.IsValid());
        for (auto& Prop : Lot.Furniture)
            if (Prop.IsValid())
                Prop->SetActorHiddenInGame(!Preview && Lot.Phase != TEXT("active"));
        for (int32 I = 0; I < Lot.Markers.Num(); ++I)
            if (Lot.Markers[I].IsValid())
            {
                const bool Show = I > 4 ? Lot.Phase == TEXT("building") && !Preview :
                    I == 4 ? Selected && Layer == 3 :
                    Layer == 1 || (Selected && Layer != 0) || Lot.Phase == TEXT("building");
                Lot.Markers[I]->SetActorHiddenInGame(!Show);
            }
    }
}

bool ASandboxGameMode::UpdateLots(const TSharedPtr<FJsonObject>& Scene)
{
    if (Lots.IsEmpty())
        return false;
    const FRow* Society = nullptr;
    const TArray<TSharedPtr<FJsonValue>>* Records = nullptr;
    if (Scene->TryGetObjectField(TEXT("town_society"), Society))
        (*Society)->TryGetArrayField(TEXT("projects"), Records);
    bool Changed = false;
    LotBarriers.Reset();
    for (auto& Pair : Lots)
    {
        auto& Lot = Pair.Value;
        FString Phase, Worker;
        FVector Center = Lot.Origin;
        if (Records)
            for (const auto& Value : *Records)
            {
                const FRow* Row = nullptr;
                FString Id;
                if (Value->TryGetObject(Row) && (*Row)->TryGetStringField(TEXT("id"), Id) && Id == Pair.Key)
                {
                    (*Row)->TryGetStringField(TEXT("status"), Phase);
                    Center = ProjectSite(Pair.Key, Lot.Origin, **Row);
                    if (Phase == TEXT("building"))
                        (*Row)->TryGetStringField(TEXT("worker_id"), Worker);
                    break;
                }
            }
        if (Lot.Worker != Worker || !Lot.Hands.IsValid())
        {
            if (Lot.Hands.IsValid())
                Lot.Hands->UnregisterOnBoneTransformsFinalizedDelegate(Lot.HandUpdate);
            Lot.Hands.Reset();
            Lot.Worker = Worker;
        }
        const FVector Delta = Center - Lot.Center;
        const bool Moved = !Delta.IsNearlyZero();
        if (Moved)
        {
            for (auto& Prop : Lot.Furniture)
                if (Prop.IsValid())
                    Prop->AddActorWorldOffset(Delta);
            for (auto& Marker : Lot.Markers)
                if (Marker.IsValid())
                    Marker->AddActorWorldOffset(Delta);
            Lot.Center = Center;
        }
        if (Phase == TEXT("active") || Phase == TEXT("building"))
            LotBarriers.Add(FBox::BuildAABB(Lot.Center, Lot.Size + FVector(12,12,1)));
        if (Phase != Lot.Phase || Moved)
        {
            Changed = true;
            Lot.Phase = Phase;
            UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_PROJECT id=%s phase=%s center=%s"), *Pair.Key, *Phase, *Lot.Center.ToString());
        }
    }
    ShowLotLayer(SelectedLot, LotLayer);
    return Changed;
}

void ASandboxGameMode::UpdatePublicDetails(const TSharedPtr<FJsonObject> &Scene)
{
    const FRow* Society = nullptr;
    TownSociety = Scene->TryGetObjectField(TEXT("town_society"), Society) ? *Society : FRow();
    PublicResidents.Reset();
    PublicPlaces.Reset();
    PublicSpeech.Reset();
    auto Label = [](const FRow &Row, const TCHAR *Key, int32 Max = 128) {
        FString Text;
        if (!Row->TryGetStringField(Key, Text) || Text.Len() > Max || Text.Contains(TEXT("\n")) ||
            Text.Contains(TEXT("\r")))
            return FString();
        return Text;
    };
    for (const auto &Value : Scene->GetArrayField(TEXT("items")))
    {
        const FRow Row = Value->AsObject();
        if (!Row)
            continue;
        const FString Id = Row->GetStringField(TEXT("id"));
        const FString Kind = Row->GetStringField(TEXT("kind"));
        if (Kind == TEXT("agent"))
        {
            auto &Person = PublicResidents.Add(Id);
            Person.Name = Label(Row, TEXT("name"));
            Person.Occupation = Label(Row, TEXT("occupation"));
            Person.LocationId = Label(Row, TEXT("current_location_id"), 320);
            Person.RoomId = Label(Row, TEXT("room_id"), 24);
            Person.Action = Label(Row, TEXT("action"));
            Person.ActivityLabel = Label(Row, TEXT("activity_label"), 48);
            Person.Reaction = Label(Row, TEXT("reaction"), 16);
            Person.PeerId = Label(Row, TEXT("face_peer"), 320);
            Person.PublicMood = Label(Row, TEXT("public_mood"), 16);
            double Progress;
            if (Row->TryGetNumberField(TEXT("activity_progress"), Progress) && Progress >= 0 && Progress <= 1)
                Person.ActivityProgress = float(Progress);
        }
        else if (Kind == TEXT("place"))
        {
            auto &Place = PublicPlaces.Add(Id);
            Place.Name = Label(Row, TEXT("name"));
            Place.Asset = Label(Row, TEXT("asset"));
            Row->TryGetBoolField(TEXT("closed_by_director"), Place.bClosed);
            Row->TryGetBoolField(TEXT("power_outage"), Place.bPowerOutage);
        }
    }
    for (auto &Pair : PublicResidents)
    {
        if (!PublicPlaces.Contains(Pair.Value.LocationId))
            Pair.Value.LocationId.Reset();
        if (Pair.Value.PeerId == Pair.Key || !PublicResidents.Contains(Pair.Value.PeerId))
            Pair.Value.PeerId.Reset();
    }

    const int32 Tick = Scene->GetIntegerField(TEXT("tick"));
    PublicTick = Tick;
    PublicTimeline.Reset();
    const TArray<TSharedPtr<FJsonValue>> *TimelineRows;
    if (Scene->TryGetArrayField(TEXT("timeline"), TimelineRows) && TimelineRows->Num() <= 128)
    {
        for (const auto &Value : *TimelineRows)
        {
            const FRow *Row;
            double At;
            if (!Value->TryGetObject(Row) || !(*Row)->TryGetNumberField(TEXT("tick"), At) ||
                !(At >= 0 && At <= Tick) || At != int32(At))
                continue;
            FTimelineEvent Entry;
            Entry.Id = Label(*Row, TEXT("id"), 320);
            Entry.Link = Label(*Row, TEXT("link"), 352);
            Entry.Tick = int32(At);
            Entry.ActorId = Label(*Row, TEXT("actor_id"), 320);
            Entry.TargetId = Label(*Row, TEXT("target_id"), 320);
            Entry.LocationId = Label(*Row, TEXT("location_id"), 320);
            Entry.Kind = Label(*Row, TEXT("event_type"), 48);
            Entry.Message = Label(*Row, TEXT("text"), 320);
            Entry.Stamp = Label(*Row, TEXT("stamp"), 16);
            const bool SystemEvent = Entry.ActorId.IsEmpty() && !Entry.Id.IsEmpty() &&
                (Entry.Kind == TEXT("business") || Entry.Kind == TEXT("issue") ||
                 Entry.Kind == TEXT("contract") || Entry.Kind == TEXT("organization"));
            if (SystemEvent || (PublicResidents.Contains(Entry.ActorId) && !Entry.Kind.IsEmpty()))
                PublicTimeline.Add(MoveTemp(Entry));
        }
    }

    const TArray<TSharedPtr<FJsonValue>> *Turns;
    if (!Scene->TryGetArrayField(TEXT("public_speech"), Turns) || Turns->Num() > 32)
        return;
    for (const auto &Value : *Turns)
    {
        const FRow *Row;
        double At;
        if (!Value->TryGetObject(Row) || !(*Row)->TryGetNumberField(TEXT("tick"), At) ||
            !(At >= 0 && At <= Tick) || At != int32(At))
            continue;
        FPublicSpeech Turn;
        Turn.Tick = int32(At);
        Turn.ActorId = Label(*Row, TEXT("actor_id"), 320);
        Turn.TargetId = Label(*Row, TEXT("target_id"), 320);
        Turn.Message = Label(*Row, TEXT("message"), 320);
        Turn.EventId = Label(*Row, TEXT("event_id"), 320);
        Turn.ConversationId = Label(*Row, TEXT("conversation_id"), 320);
        if (!PublicResidents.Contains(Turn.TargetId))
            Turn.TargetId.Reset();
        if (PublicResidents.Contains(Turn.ActorId) && !Turn.Message.IsEmpty())
            PublicSpeech.Add(MoveTemp(Turn));
    }
}

bool ASandboxGameMode::BuildWorld(const TSharedPtr<FJsonObject> &Data,
                                  TMap<FString, ASkeletalMeshActor *> &OutAgents)
{
    const TArray<TSharedPtr<FJsonValue>> *Items = nullptr;
    const TArray<TSharedPtr<FJsonValue>> *Roads = nullptr;
    Data->TryGetArrayField(TEXT("items"), Items);
    Data->TryGetArrayField(TEXT("roads"), Roads);
    const int32 Tick = Data->GetIntegerField(TEXT("tick"));
    UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_SNAPSHOT_BEGIN run=%s tick=%d map=%s"),
           *Data->GetStringField(TEXT("run")), Tick, *Data->GetStringField(TEXT("map_id")));
    UWorld *World = GetWorld();
    const double BuildStart = FPlatformTime::Seconds();
    auto *Cube = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cube.Cube"));
    auto *Ground = GeneratedAsset<UMaterialInterface>(
        TEXT("/Game/Generated/Automation/MI_ground.MI_ground"), TEXT("MI_"));
    auto *Road = GeneratedAsset<UMaterialInterface>(TEXT("/Game/Generated/Automation/MI_road.MI_road"),
                                                    TEXT("MI_"));
    if (!Cube || !Road || !Ground)
        return false;
    auto SpawnMesh = [World](UStaticMesh *Mesh, FVector Pos, float Yaw) {
        auto *Actor = World->SpawnActor<AStaticMeshActor>(Pos, FRotator(0, Yaw, 0));
        auto *Component = Actor->GetStaticMeshComponent();
        Component->SetMobility(EComponentMobility::Movable);
        Component->SetStaticMesh(Mesh);
        Component->SetCollisionEnabled(ECollisionEnabled::NoCollision);
        return Actor;
    };
    FString GardenPath;
    const bool Town = Data->TryGetStringField(TEXT("garden_mesh"), GardenPath);
    TMap<FString, UStaticMesh *> Props;
    if (Town && Data->HasField(TEXT("street_props")))
    {
        const FRow *Paths;
        if (!Data->TryGetObjectField(TEXT("street_props"), Paths))
            return false;
        TArray<FString> Keys = {TEXT("oak"), TEXT("shrub"), TEXT("lamp"), TEXT("bench"),
                               TEXT("mailbox"), TEXT("bike"), TEXT("car")};
        if ((*Paths)->HasField(TEXT("reef")))
            Keys.Append({TEXT("reef"), TEXT("pine"), TEXT("blossom"), TEXT("dunegrass")});
        for (const auto &Key : Keys)
        {
            FString Path;
            if (!(*Paths)->TryGetStringField(Key, Path))
                return false;
            auto *Mesh = GeneratedAsset<UStaticMesh>(Path, TEXT("LOD/Classic_"));
            if (!Mesh || Mesh->GetBoundingBox().GetSize().Z <= 0)
                return false;
            Props.Add(Key, Mesh);
        }
        UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_STREET_PROPS_READY count=%d"), Props.Num());
    }
    const bool HasNature = Props.Contains(TEXT("reef"));
    Streets = FTownFootprints{};
    auto PlaceProp = [&](const TCHAR *Key, FVector Pos, double Height, float Yaw) {
        auto *Mesh = Props.FindChecked(Key);
        const FBox Box = Mesh->GetBoundingBox();
        const FVector Base(Box.GetCenter().X, Box.GetCenter().Y, Box.Min.Z);
        const double Scale = Height / Box.GetSize().Z;
        auto *Actor = SpawnMesh(Mesh, Pos - FRotator(0, Yaw, 0).RotateVector(Base) * Scale, Yaw);
        Actor->SetActorScale3D(FVector(Scale));
        if (Mesh == Props.FindRef(TEXT("oak")) || Mesh == Props.FindRef(TEXT("pine")) ||
            Mesh == Props.FindRef(TEXT("blossom")))
            Streets.Obstacles.Add(FBox::BuildAABB(Pos, FVector(26)));
        else if (Mesh != Props.FindRef(TEXT("reef")) && Mesh != Props.FindRef(TEXT("dunegrass")))
            Streets.Obstacles.Add(Actor->GetComponentsBoundingBox(true));
    };
    auto Paint = [](const TCHAR *Name) {
        return GeneratedAsset<UMaterialInterface>(
            FString::Printf(TEXT("/Game/Generated/Automation/Previews/M_%s.M_%s"), Name, Name),
            TEXT("Previews/"));
    };
    auto Surface = [&](const TCHAR *Name, const TCHAR *Fallback) {
        auto *Mat = Paint(Name);
        return Mat ? Mat : Paint(Fallback);
    };
    auto *Sand = Town ? Surface(TEXT("GroundSand"), TEXT("Sand")) : Ground;
    auto *Paper = Town ? Paint(TEXT("Paper")) : Road;
    auto *Gold = Town ? Paint(TEXT("Brass")) : Road;
    auto *Mortar = Town ? Paint(TEXT("Mortar")) : nullptr;
    auto *Paver = Town ? Surface(TEXT("GroundPaver"), TEXT("Paver")) : nullptr;
    auto *Tar = Town ? Surface(TEXT("GroundAsphalt"), TEXT("Tar")) : nullptr;
    if (!Mortar || !Paver || !Tar)
    {
        Mortar = Road;
        Paver = Sand;
        Tar = nullptr;
    }
    auto *Disc = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cylinder.Cylinder"));
    // Batch decorative markings separately from the underlying walkable surfaces.
    AActor *StreetOwner = Town ? World->SpawnActor<AActor>() : nullptr;
    TMap<TPair<UStaticMesh *, UMaterialInterface *>, UInstancedStaticMeshComponent *> Batches;
    auto Detail = [&](UStaticMesh *Mesh, UMaterialInterface *Mat, FVector Pos, FVector Size, float Yaw = 0) {
        auto *&Batch = Batches.FindOrAdd({Mesh, Mat});
        if (!Batch)
        {
            Batch = NewObject<UInstancedStaticMeshComponent>(StreetOwner);
            Batch->SetStaticMesh(Mesh);
            if (Mat)
                Batch->SetMaterial(0, Mat);
            Batch->SetCollisionEnabled(ECollisionEnabled::NoCollision);
            Batch->RegisterComponent();
        }
        Batch->AddInstance(FTransform(FRotator(0, Yaw, 0), Pos, Size / 100.), true);
    };
    auto Pave = [&](UMaterialInterface *Mat, FVector Center, FVector Size) {
        Detail(Cube, Mat, Center, Size);
        Streets.Pave(Center, Size);
    };
    if (Town)
    {
        Ground = Surface(TEXT("GroundLawn"), TEXT("Lawn"));
        Road = Paint(TEXT("Asphalt"));
        auto *Water = Paint(TEXT("TidePool"));
        auto *Wood = Paint(TEXT("Oak"));
        auto *Garden = GeneratedAsset<UStaticMesh>(GardenPath, TEXT("Models/"));
        if (!Sand || !Paper || !Gold || !Ground || !Road || !Water || !Wood || !Garden || !Disc)
            return false;
        auto *Ocean = Paint(TEXT("DeepBlue"));
        auto *Dune = Paint(TEXT("Dune"));
        auto *Boulder = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Sphere.Sphere"));
        if (!Ocean || !Dune || !Boulder)
            return false;
        FTownExterior Exterior{SpawnMesh, Streets, {}};
        if (!Exterior.Load(Data))
            return false;
        const FRow *Society = nullptr;
        const bool DynamicLots = Data->TryGetObjectField(TEXT("town_society"), Society) &&
            (*Society)->HasField(TEXT("projects")) && Props.Contains(TEXT("bench")) &&
            Exterior.Meshes.Contains(TEXT("B09")) && Exterior.Meshes.Contains(TEXT("G03")) &&
            Exterior.Meshes.Contains(TEXT("B10"));
        Exterior.Dress(Boulder, Water, DynamicLots);
        if (DynamicLots)
        {
            Exterior.Meshes.Add(TEXT("bench"), Props.FindChecked(TEXT("bench")));
            auto Setup = [&](const TCHAR* Key, FVector Center, FVector Size) -> FLotActors& {
                auto& Lot = Lots.FindOrAdd(Key);
                Lot.Origin = Lot.Center = Center;
                Lot.Size = Size;
                // Reuse a set of survey markers across construction and director overlays.
                for (int I = 0; I < 5; ++I)
                {
                    const bool Side = I < 2;
                    const double Sign = I % 2 ? 1. : -1.;
                    const FVector Offset = I == 4 ? FVector(-Size.X - 48, 0, 0) :
                        (Side ? FVector(Sign * Size.X, 0, 0) : FVector(0, Sign * Size.Y, 0));
                    auto* Edge = SpawnMesh(Cube, Center + Offset + FVector(0,0,5), 0);
                    Edge->SetActorScale3D(I == 4 ? FVector(.12, 3.5, .045) :
                        (Side ? FVector(.065, Size.Y / 50, .05) : FVector(Size.X / 50, .065, .05)));
                    Edge->GetStaticMeshComponent()->SetMaterial(0, I == 4 ? Paper : Gold);
                    Edge->SetActorHiddenInGame(true);
                    Lot.Markers.Add(Edge);
                }
                // A strapped crate, loose boards and a small striped safety rail while the lot is closed.
                auto Part = [&](FVector Offset, FVector Dimensions, UMaterialInterface* PaintMat) {
                    auto* Piece = SpawnMesh(Cube, Center + Offset, 0);
                    Piece->SetActorScale3D(Dimensions / 100.);
                    Piece->GetStaticMeshComponent()->SetMaterial(0, PaintMat);
                    Lot.Markers.Add(Piece);
                };
                Part({-24,0,25}, {56,54,46}, Wood);
                Part({-24,0,50}, {59,56,5}, Sand);
                for (int Side : {-1,1})
                {
                    Part({-24,Side*19.,28}, {60,4,51}, Gold);
                    Part({26,Side*39.,35}, {6,6,68}, Wood);
                }
                for (int I=0; I<7; ++I)
                    Part({22,(I-3)*14.,61}, {6,14,14}, I%2 ? Gold : Paper);
                for (int I=0; I<3; ++I)
                    Part({-21,39,6.+I*6}, {76,13,5}, I%2 ? Sand : Wood);
                return Lot;
            };
            auto& Patio = Setup(TEXT("terrace"), {725,175,0}, {100,100,0});
            Patio.Furniture.Add(Exterior.Movable(TEXT("B09"), Patio.Center, 206, 190, 192));
            if (Exterior.Meshes.Contains(TEXT("chair")))
                Patio.Delivery = Exterior.Movable(TEXT("chair"), Patio.Center, 85, 0, 60);
            auto& Park = Setup(TEXT("square"), {-275,425,0}, {87.5,75,0});
            Park.Furniture.Add(Exterior.Movable(TEXT("bench"), Park.Center + FVector(23,0,0), 84, 0, 153));
            Park.Furniture.Add(Exterior.Movable(TEXT("B10"), Park.Center - FVector(49,0,0), 64, 170, 72));
            Park.Delivery = Exterior.Movable(TEXT("B10"), Park.Center, 64, 170, 72);
            auto& Yard = Setup(TEXT("yard"), {625,-875,0}, {62.5,50,0});
            Yard.Furniture.Add(Exterior.Movable(TEXT("G03"), Yard.Center + FVector(0,26,0), 60, 95, 61));
            Yard.Furniture.Add(Exterior.Movable(TEXT("B10"), Yard.Center - FVector(0,26,0), 74, 0, 64));
            Yard.Delivery = Exterior.Movable(TEXT("B10"), Yard.Center, 74, 0, 64);
            UpdateLots(Data);
        }
        Detail(Cube, Ocean, {0, 0, -101}, {80000, 80000, 10});
        Detail(Cube, Wood, {300, 0, -63}, {3310, 4610, 86});
        Detail(Cube, Sand, {300, 0, -24}, {3330, 4630, 16});
        // Overlap shallow shelves to round off the four corners without changing the walkable banks.
        auto Shore = [&](FVector Along, FVector Out, double HalfLength, double Offset, float Yaw, int Seed) {
            constexpr double Spacing = 260;
            static_assert(Spacing < 640 / 2, "Adjacent sand shelves must overlap");
            const int Steps = FMath::CeilToInt(HalfLength * 2 / Spacing);
            for (int I = 0; I <= Steps; ++I)
            {
                const int K = I + Seed;
                const double Swell = 35 * FMath::Sin(K * 1.29) + 22 * FMath::Cos(K * 0.57);
                const FVector Base = FVector(300, 0, 0) + Out * Offset + Along * (HalfLength * (2. * I / Steps - 1));
                Detail(Disc, Dune, Base + FVector(0, 0, -99), {650, 426 + 2 * Swell, 18}, Yaw);
                Detail(Disc, Sand, Base + FVector(0, 0, -89), {640, 292 + 2 * Swell, 30}, Yaw);
                if (HasNature)
                {
                    const double PierX = Out.Y > 0 ? -260 : 860;
                    if (Out.Y != 0 && FMath::Abs(Base.X - PierX) < 245)
                        continue;
                    if (K % 3 == 0 || K % 7 == 1)
                    {
                        const FVector Reef = Base + Out * (223 + Swell * 1.4);
                        PlaceProp(TEXT("reef"), Reef + FVector(0, 0, -110), 62 + K % 5 * 11, Yaw + K * 47);
                    }
                    if (K % 3 != 1)
                    {
                        const FVector Tuft = Base + Out * (54 + Swell * .45) + FVector(0, 0, -78);
                        PlaceProp(TEXT("dunegrass"), Tuft, 36 + K % 4 * 6, Yaw + K * 37);
                        if (K % 2 == 0)
                            PlaceProp(TEXT("dunegrass"), Tuft + Along * 65 - Out * 16, 29, Yaw - K * 31);
                    }
                }
                else if (K % 4 == 0)
                {
                    const FVector Reef = Base + Out * (218 + Swell);
                    Detail(Disc, Paper, Reef + FVector(0, 0, -92), {157, 96, 8}, Yaw);
                    Detail(Boulder, Road, Reef + FVector(0, 0, -78), {104, 80, 76}, Yaw + 18);
                    Detail(Boulder, Wood, Reef + Along * 56 + FVector(0, 0, -86), {67, 52, 59}, Yaw);
                }
            }
        };
        for (int Side : {-1, 1})
        {
            Shore({1, 0, 0}, {0, Side * 1., 0}, 1650, 2300, 0, Side > 0 ? 5 : 2);
            Shore({0, 1, 0}, {Side * 1., 0, 0}, 2300, 1650, 90, 9 + Side);
            // Two staggered runs of flagstones with a pale border on the sea side.
            Pave(Mortar, {300, Side * 2100., 0}, {3150, 125, 1.2});
            Detail(Cube, Paper, {300, Side * 2156., 0}, {3150, 12, 2.4});
            for (int RowIndex = 0; RowIndex < 2; ++RowIndex)
                for (int I = 0; I < 42 + RowIndex; ++I)
                {
                    const double Left = FMath::Max(0., I * 75. - RowIndex * 37.5);
                    const double Right = FMath::Min(3150., (I + 1) * 75. - RowIndex * 37.5);
                    checkSlow(Right - Left > 2);
                    Detail(Cube, (I + 2 * RowIndex) % 5 == 0 ? Paver : Sand,
                           {-1275 + (Left + Right) / 2, Side * (2066. + RowIndex * 56), 0},
                           {Right - Left - 2, 54, 2});
                }
            // Seat people facing the water, clear of the 125 cm promenade.
            constexpr double BenchY = 1995;
            static_assert(BenchY + 27 < 2100 - 125 * 0.5);
            for (double X : {-260., 430., 1120.})
            {
                Detail(Cube, Sand, {X, Side * BenchY, 0}, {192, 86, 2});
                if (!Props.IsEmpty())
                    PlaceProp(TEXT("bench"), {X, BenchY * Side, 1}, 82, Side * 90.f);
                else
                {
                    for (int I : {-1, 0, 1})
                        Detail(Cube, Wood, {X, Side * (BenchY + 16 * I), 44}, {164, 14, 6});
                    for (int I : {-1, 1})
                    {
                        Detail(Cube, Road, {X + I * 62, Side * BenchY, 21}, {9, 44, 40});
                        Detail(Cube, Road, {X + I * 62, Side * (BenchY - 22), 63}, {8, 7, 44});
                        Detail(Cube, Wood, {X, Side * (BenchY - 16), 69. + I * 9}, {164, 6, 15});
                    }
                }
                const FVector Bin(X + 122, Side * BenchY, 0);
                if (Exterior.Place(TEXT("A05"), Bin, 73, Side * 90.f, 52))
                    continue;
                Detail(Disc, Road, Bin + FVector(0, 0, 33), {42, 42, 66});
                Detail(Disc, Gold, Bin + FVector(0, 0, 67), {47, 47, 7});
                Detail(Disc, Road, Bin + FVector(0, 0, 71), {29, 29, 2});
            }
            const int PierBay = Side > 0 ? 3 : 7;
            const double PierX = -1100 + PierBay * 280;
            LightAnchors.Add(FVector(PierX - 91, Side * 2280., 230));
            LightAnchors.Add(FVector(PierX + 85, Side * 2570., 196));
            Exterior.Place(TEXT("A04"), {PierX + 198, Side * 2190., 0}, 132, Side * -90.f, 71);
            for (int I = 0; I < 12; ++I)
                Exterior.Module(TEXT("A03"), {-1226.25 + I * 277.5, Side * 2298., -80},
                                {278, 29, 80}, Side > 0 ? 0 : 180);
            const bool Rail = Exterior.Meshes.Contains(TEXT("A02"));
            for (int I = 0; I < 12; I++)
            {
                if (Rail)
                {
                    if (I < 11 && I != PierBay)
                        Exterior.Module(TEXT("A02"), {-1100. + I * 280, Side * 2240., 0},
                                        {280, 20, 77}, Side > 0 ? 0 : 180);
                    continue;
                }
                Detail(Cube, Paper, {-1240. + I * 280, Side * 2240., 32}, {15, 15, 64});
                Detail(Disc, Gold, {-1240. + I * 280, Side * 2240., 65}, {24, 24, 7});
                if (I < 11 && I != PierBay)
                    Detail(Cube, Paper, {-1100. + I * 280, Side * 2240., 47}, {280, 8, 9});
            }
            Pave(Wood, {PierX, Side * 2165., 0}, {265, 60, 1.6});
            Streets.Pave({PierX, Side * 2405., 0}, {265, 475, 1});
            if (!Exterior.Module(TEXT("A01"), {PierX, Side * 2405., -119}, {475, 265, 178}, Side * 90.f))
            {
                for (int I = 0; I < 19; ++I)
                    Detail(Cube, Wood, {PierX, Side * (2180. + I * 25), -3}, {265, 24, 12});
                for (int Edge : {-1, 1})
                    for (double Y : {2350., 2480., 2610.})
                    {
                        const FVector Post(PierX + Edge * 119, Side * Y, 0);
                        Detail(Disc, Wood, Post + FVector(0, 0, -31), {28, 28, 150});
                        Detail(Disc, Paper, Post + FVector(0, 0, 42), {31, 31, 9});
                    }
            }
            for (auto P : {FVector(-145, 315, 0), FVector(-837, 617, 0), FVector(1260, 326, 0),
                           FVector(-1045, 1210, 0), FVector(-270, 927, 0)})
            {
                P.Y *= Side;
                LightAnchors.Add(P + FVector(0, 0, 186));
                Streets.Obstacles.Add(FBox::BuildAABB(P, FVector(51, 76, 1)));
                if (Props.IsEmpty())
                    Detail(Garden, nullptr, P, {82, 82, 82}, 90);
                else
                {
                    Detail(Disc, Sand, P, {122, 172, 10});
                    PlaceProp(TEXT("lamp"), P + FVector(0, 0, 5), 218, 180);
                    for (int Edge : {-1, 1})
                        PlaceProp(TEXT("shrub"), P + FVector(0, Edge * 45., 5), 44, Edge * 73.f);
                }
            }
            Pave(Sand, {-890, Side * 1590., 0}, {98, 990, 1});
            Pave(Sand, {-688, Side * 1130., 0}, {420, 94, 1});
        }
        if (!Props.IsEmpty())
        {
            PlaceProp(TEXT("mailbox"), {-306, -1374, 0}, 115, 180);
            PlaceProp(TEXT("mailbox"), {535, -1390, 0}, 115, 175);
            PlaceProp(TEXT("bike"), {554, -80, 0}, 104, 180);
            PlaceProp(TEXT("bike"), {535, 1320, 0}, 102, 165);
            // Join the parallel parking bay to the road across the raised curb.
            Detail(Cube, Road, {-779, -240, 0}, {286, 438, 2.2});
            for (int Side : {-1, 1})
                Detail(Cube, Paper, {-819, -240. + Side * 198., 1.4}, {176, 6, 0.5});
            Detail(Cube, Paper, {-906, -240, 1.4}, {6, 400, 0.5});
            PlaceProp(TEXT("car"), {-817, -240, 1.1}, 142, 180);
        }
        // Small clumps on lawn islands, outside the road and entrance ribbons.
        auto *Clover = Surface(TEXT("GroundClover"), TEXT("Clover"));
        auto *Petal = Paint(TEXT("Petal"));
        if (!Clover || !Petal)
            return false;
        FRandomStream Scatter(1729);
        // Thin overlapping patches stay below the lowest paving layer (0.45 cm).
        for (int I = 0; I < 270; ++I)
        {
            const double X = Scatter.FRandRange(-1220.f, 1810.f);
            const double Y = Scatter.FRandRange(-2150.f, 2150.f);
            const double Span = Scatter.FRandRange(34.f, 181.f);
            Detail(Disc, Clover, {X, Y, 0.03}, {Span, Span * 0.56, 0.24}, I * 41.f);
        }
        for (int Side : {-1, 1})
        {
            for (const FVector &Plot : {FVector(-1090, 336, 160), FVector(-925, 1032, 32),
                                        FVector(-93, 337, 104), FVector(150, 1430, 78),
                                        FVector(1240, 30, 76)})
            {
                for (int I = 0; I < 46; ++I)
                {
                    const double Radius = Plot.Z * FMath::Sqrt(Scatter.FRand());
                    const double A = Scatter.FRand() * 2 * PI;
                    const FVector P(Plot.X + Radius * FMath::Cos(A), Side * (Plot.Y + Radius * FMath::Sin(A)), 2);
                    Detail(Boulder, Clover, P, {18, 11, 10}, I * 67.f);
                    if (I % 4 == 0)
                        Detail(Boulder, I % 8 ? Gold : Paper, P + FVector(0, 0, 6), {7, 7, 5});
                }
            }
            // Two striped farmers' stalls on the lawn beside the promenade.
            FVector Stall(-1105, 856, 0);
            if (Data->HasField(TEXT("stall")) && !ReadPoint(Data, TEXT("stall"), Stall))
                return false;
            Stall.Y *= Side;
            Detail(Cube, Sand, Stall, {202, 216, 3});
            if (!Exterior.Place(Side > 0 ? TEXT("B02") : TEXT("B03"), Stall, 215, 0, 215))
            {
                Detail(Cube, Wood, Stall + FVector(0, 0, 42), {85, 164, 84});
                for (int Edge : {-1, 1})
                    Detail(Cube, Wood, Stall + FVector(0, Edge * 75., 98), {9, 9, 196});
                for (int I = -4; I <= 4; ++I)
                {
                    const FVector Strip = Stall + FVector(0, I * 22., 192);
                    auto *Fabric = I % 2 ? Paper : (Side > 0 ? Petal : Water);
                    Detail(Cube, Fabric, Strip, {147, 22, 10});
                    Detail(Cube, Fabric, Strip - FVector(0, 0, 9), {147, 22, 16});
                    Detail(Boulder, I % 2 ? Gold : Petal, Stall + FVector(0, I * 17., 90), {55, 19, 20});
                }
            }
            Pave(Sand, Stall + FVector(136, 0, 0), {146, 118, 1.5});
            Pave(Sand, {-890, Side * 970., 0}, {98, 310, 1});
            if (!Props.IsEmpty())
            {
                PlaceProp(TEXT("oak"), {-1160, Side * 580., 0}, 246, Side * 27.f);
                PlaceProp(TEXT("shrub"), Stall + FVector(0, Side * 140., 0), 62, 180);
                PlaceProp(TEXT("bench"), {-1110, Side * 280., 0}, 82, 0);
                PlaceProp(TEXT("oak"), {1210, Side * 492., 0}, 217, Side * 53.f);
                PlaceProp(TEXT("shrub"), {72, Side * 289., 0}, 65, 182);
            }
        }
        constexpr double PlazaWidth = 510;
        Streets.Road(FVector::ZeroVector, FVector::ZeroVector, PlazaWidth);
        Detail(Disc, Sand, {0, 0, 0}, {PlazaWidth, PlazaWidth, 1.8});
        Detail(Disc, Gold, {0, 0, 0}, {469, 469, 2});
        Detail(Disc, Paper, {0, 0, 0}, {452, 452, 2.2});
    }
    auto *Floor = SpawnMesh(Cube, FVector(300, 0, -10), 0);
    Floor->SetActorScale3D(FVector(33, 46, 0.2));
    Floor->GetStaticMeshComponent()->SetMaterial(0, Ground);
    // Keep the tree belt outside the narrative map's entrances and navigation graph.
    FString OakPath;
    if (Data->TryGetStringField(TEXT("oak_mesh"), OakPath))
    {
        auto *Oak = Props.IsEmpty() ? GeneratedAsset<UStaticMesh>(OakPath, TEXT("Models/"))
                                    : Props.FindChecked(TEXT("oak"));
        if (!Oak || Oak->GetBoundingBox().GetSize().Z <= 0)
            return false;
        const FBox Box = Oak->GetBoundingBox();
        const FVector Base(Box.GetCenter().X, Box.GetCenter().Y, Box.Min.Z);
        const TArray<TSharedPtr<FJsonValue>> *Belt = nullptr;
        if (Data->HasField(TEXT("tree_belt")) && !Data->TryGetArrayField(TEXT("tree_belt"), Belt))
            return false;
        for (int32 Side : {-1, 1})
            for (int32 I = 0; I < (Belt ? Belt->Num() : 8); ++I)
            {
                // Leave the waterfront approach at X = -890 free of trunks.
                FVector Point(Town && I == 0 ? -1110 : -850 + 345 * I, 1690 + 137 * (I % 2), 0);
                if (Belt && (!(*Belt)[I]->AsObject() || !ReadPoint((*Belt)[I]->AsObject(), TEXT("position"), Point)))
                    return false;
                Point.Y *= Side;
                const double Scale = (200 + (I * 41) % 115) / Box.GetSize().Z;
                const float Yaw = Side * I * 53.f;
                if (HasNature)
                {
                    const int Kind = (I + 1 + Side) % 4;
                    const TCHAR *Species = Kind == 0 ? TEXT("blossom") : Kind == 2 ? TEXT("oak") : TEXT("pine");
                    const FVector Root = Point + FVector(34 * FMath::Sin(Yaw), 28 * FMath::Cos(Yaw), -3);
                    PlaceProp(Species, Root, (Kind == 0 ? 217 : 252) + (I * 41) % 82, Yaw);
                    if (I > 0 && Kind != 2)
                        PlaceProp(TEXT("dunegrass"), Root + FVector(64, -Side * 47., 0), 40, Yaw + 135);
                    continue;
                }
                Streets.Obstacles.Add(FBox::BuildAABB(Point, FVector(26)));
                auto *Tree = SpawnMesh(Oak, Point - FRotator(0, Yaw, 0).RotateVector(Base) * Scale, Yaw);
                Tree->SetActorScale3D(FVector(Scale));
            }
    }
    TSet<FVector> Junctions;
    for (const auto &Value : *Roads)
    {
        auto Row = Value->AsObject();
        FVector A, B;
        if (!Row || !ReadPoint(Row, TEXT("start"), A) || !ReadPoint(Row, TEXT("end"), B))
            return false;
        const FVector Mid = (A + B) * 0.5;
        const float Heading = (B - A).Rotation().Yaw;
        if (Town)
        {
            const double Length = (B - A).Size();
            // Keep the stone courses below the asphalt to hide curbs inside junctions.
            constexpr double RoadWidth = 264;
            Streets.Road(A, B, RoadWidth);
            Detail(Cube, Paver, Mid, {Length, RoadWidth, 1.1}, Heading);
            Detail(Cube, Paper, Mid, {Length, 178, 1.7}, Heading);
            Detail(Cube, Road, Mid, {Length, 159, 2}, Heading);
            if (Tar)
                Detail(Cube, Tar, Mid, {Length, 144, 2.4}, Heading);
            for (const FVector &End : {A, B})
            {
                if (Junctions.Contains(End))
                    continue;
                Junctions.Add(End);
                Detail(Disc, Paver, End, {RoadWidth, RoadWidth, 1.1});
                Detail(Disc, Paper, End, {178, 178, 1.7});
                Detail(Disc, Road, End, {159, 159, 2});
                if (Tar)
                    Detail(Disc, Tar, End, {144, 144, 2.4});
            }
            const FVector Along = (B - A).GetSafeNormal();
            const FVector Across(-Along.Y, Along.X, 0);
            const int Slabs = FMath::Clamp(FMath::RoundToInt((Length - 264) / 61), 0, 64);
            for (int I = 0; I < Slabs; ++I)
            {
                const double Pitch = (Length - 264) / Slabs;
                const FVector Station = Mid + Along * ((I - (Slabs - 1) * 0.5) * Pitch);
                for (int Side : {-1, 1})
                {
                    Detail(Cube, Sand, Station + Across * (Side * 110.), {Pitch - 2.5, 39, 1.45}, Heading);
                    Detail(Cube, Mortar, Station + Along * (Pitch * 0.5) + Across * (Side * 84.),
                           {2, 8, 1.86}, Heading);
                }
            }
            // Short access lanes stay unmarked. Reserve the crossing before spacing dashes.
            if (Length > 580)
            {
                for (int I = -2; I <= 2; I++)
                    Detail(Cube, Paper, A + Along * 162 + Across * (I * 28) + FVector(0, 0, 1.6),
                           {54, 15, 0.5}, Heading);
                const int Count = FMath::Clamp(FMath::FloorToInt((Length - 340) / 84), 0, 64);
                for (int I = 0; I < Count; I++)
                    Detail(Cube, Gold, Mid + Along * (38 + (I - (Count - 1) * 0.5) * 84) + FVector(0, 0, 1.6),
                           {44, 6, 0.5}, Heading);
            }
            continue;
        }
        auto *Paving = SpawnMesh(Cube, Mid, Heading);
        Paving->SetActorScale3D(FVector((B - A).Size() / 100 + 1.9, 2.05, 0.006));
        auto *Strip = SpawnMesh(Cube, Mid, Heading);
        Strip->SetActorScale3D(FVector((B - A).Size() / 100 + 1, 1.6, 0.01));
        Strip->GetStaticMeshComponent()->SetMaterial(0, Road);
    }
    // Rear lots dress the lane without creating new destinations or simulation obstacles.
    if (Town && Data->HasField(TEXT("backlots")))
    {
        const TArray<TSharedPtr<FJsonValue>> *BackLots;
        if (!Data->TryGetArrayField(TEXT("backlots"), BackLots) || BackLots->Num() > 256)
            return false;
        TArray<double> Frontages;
        FRearStreet Lane;
        for (const auto &Value : *BackLots)
        {
            const auto Row = Value->AsObject();
            FVector Lot;
            double Yaw = 180;
            if (!Row || !ReadPoint(Row, TEXT("position"), Lot) ||
                (Row->HasField(TEXT("yaw")) && (!Row->TryGetNumberField(TEXT("yaw"), Yaw) ||
                                              (Yaw != 0 && Yaw != 180))))
                return false;
            if (Yaw == 180)
                Frontages.Add(Lot.Y);
        }
        const bool Planned = Lane.Plan(Junctions, Frontages);
        if (Planned)
        {
            const double Length = Lane.End - Lane.Start;
            const int Count = FMath::Clamp(FMath::RoundToInt(Length / 59), 1, 256);
            const double Pitch = Length / Count;
            Pave(Mortar, {Lane.X, (Lane.Start + Lane.End) * .5, 0}, {120, Length, 1.6});
            for (int I = 0; I < Count; ++I)
                Detail(Cube, I % 3 ? Sand : Paver, {Lane.X, Lane.Start + (I + .5) * Pitch, 1},
                       {116, Pitch - 2, .6});
            Pave(Sand, {Lane.X - 165, Lane.Junction.Y, 0}, {330, 96, 1.3});
            UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_PCG_BLOCK lots=%d tiles=%d x=%.1f junction_y=%.1f"),
                   Frontages.Num(), Count, Lane.X, Lane.Junction.Y);
        }
        for (const auto &Value : *BackLots)
        {
            const auto Row = Value->AsObject();
            FVector Lot;
            double Height;
            FString Path;
            if (!Row || !ReadPoint(Row, TEXT("position"), Lot) || !Row->TryGetStringField(TEXT("mesh"), Path) ||
                !Row->TryGetNumberField(TEXT("height_cm"), Height) || !(Height > 0 && Height <= 2000))
                return false;
            auto *Mesh = GeneratedAsset<UStaticMesh>(Path, TEXT("LOD/Classic_"));
            if (!Mesh || Mesh->GetBoundingBox().GetSize().Z <= 0)
                return false;
            const FBox Box = Mesh->GetBoundingBox();
            double Yaw = 180;
            Row->TryGetNumberField(TEXT("yaw"), Yaw);
            const double Size = FMath::Min(Height / Box.GetSize().Z, 325. / FMath::Max(Box.GetSize().X, Box.GetSize().Y));
            if (Planned && Yaw == 180)
                Lot.X = Lane.LotCenter(Box.GetSize().X * Size);
            const FVector Base(Box.GetCenter().X, Box.GetCenter().Y, Box.Min.Z);
            auto *Facade = SpawnMesh(Mesh, Lot - FRotator(0, Yaw, 0).RotateVector(Base) * Size, Yaw);
            Facade->SetActorScale3D(FVector(Size));
            Streets.Obstacles.Add(Facade->GetComponentsBoundingBox(true));
            const double Front = Yaw == 0 ? 1 : -1;
            Detail(Cube, Sand, Lot + FVector(Front * 36, 0, 0), {410, 334, 1});
            if (!Props.IsEmpty())
                PlaceProp(TEXT("shrub"), Lot + FVector(Front * 192, 103, 1), 61, Yaw);
        }
        UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_BACKLOTS_READY count=%d"), BackLots->Num());
    }
    if (!SyncCafe(Data))
        return false;
    int32 Agents = 0;
    for (const auto &Value : *Items)
    {
        auto Row = Value->AsObject();
        FVector Pos;
        if (!Row || !ReadPoint(Row, TEXT("position"), Pos))
            return false;
        FString Id = Row->GetStringField(TEXT("id"));
        FString MeshPath = Row->GetStringField(TEXT("mesh"));
        FString Kind = Row->GetStringField(TEXT("kind"));
        FVector Logical = Pos;
        if (Row->HasField(TEXT("logical_position")) && !ReadPoint(Row, TEXT("logical_position"), Logical))
            return false;
        UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_ENTITY tick=%d id=%s kind=%s logical_cm=%s mesh=%s"),
               Tick, *Id, *Kind, *Logical.ToString(), *MeshPath);
        AActor *Actor = nullptr;
        if (Kind == TEXT("place"))
        {
            bool Interior = false;
            if (Row->TryGetBoolField(TEXT("interior"), Interior) && Interior)
            {
                if (!BuildCafe(Data->GetObjectField(TEXT("cafe")), Pos))
                    return false;
                continue;
            }
            const bool Studio = MeshPath.StartsWith(TEXT("/Game/Generated/Automation/LOD/Classic_"));
            auto *Mesh = GeneratedAsset<UStaticMesh>(MeshPath, Studio ? TEXT("LOD/Classic_") : TEXT("Models/"));
            if (!Mesh)
                return false;
            const FBox Box = Mesh->GetBoundingBox();
            if (Box.GetSize().Z <= 0)
                return false;
            const FString Asset = Row->GetStringField(TEXT("asset"));
            if (Asset == TEXT("cafe.corner"))
                CafeLocationId = Id;
            const float Yaw = Studio ? 180.f : 90.f;
            double Height = 320;
            if (Studio)
            {
                if (Asset == TEXT("home.central") || Asset == TEXT("office.midrise"))
                    Height = 495;
                else if (Asset == TEXT("civic.clock"))
                    Height = 350;
                else if (Asset != TEXT("mall.harbor"))
                    Height = 380;
            }
            // Display offsets leave the logical entrances in the simulation unchanged.
            if (Studio && Row->HasField(TEXT("display_offset")))
            {
                FVector Offset;
                if (!ReadPoint(Row, TEXT("display_offset"), Offset))
                    return false;
                Pos += Offset;
            }
            const double Scale = Height / Box.GetSize().Z;
            if (Town && Asset != TEXT("civic.clock"))
            {
                LightCenters.Add(Id, Pos);
                const bool House = Asset == TEXT("home.row") || Asset == TEXT("home.central");
                const double HalfWidth = (Studio ? Box.GetExtent().Y : Box.GetExtent().X) * Scale;
                const double PathWidth = House ? 142 : 196;
                // Connect the displaced facade to the street-side waiting point (225 cm west).
                Pave(Sand, Pos + FVector(-90, 0, 0), {328, PathWidth + 18, 1});
                for (int I = 0; I < 4; ++I)
                    for (int Side : {-1, 1})
                        Detail(Cube, Paper, Pos + FVector(-83.5 + I * 45, Side * PathWidth / 4, 0),
                               {42, PathWidth / 2 - 2, 1.4});
                if (Studio)
                {
                    auto *Leaf = Paint(TEXT("Pine"));
                    auto *Coral = Paint(TEXT("Petal"));
                    auto *Honey = Paint(TEXT("Marigold"));
                    auto *Bloom = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Sphere.Sphere"));
                    if (!Leaf || !Coral || !Honey || !Bloom)
                        return false;
                    // Keep all raised details beside the walls, clear of the entrance and its queue.
                    const double Length = FMath::Min(240., Box.GetSize().X * Scale - 90.);
                    if (Length < 90)
                        return false;
                    for (int Side : {-1, 1})
                    {
                        const FVector Bed = Pos + FVector(118 + Length / 2, Side * (HalfWidth + 44), 0);
                        Streets.Obstacles.Add(FBox::BuildAABB(Bed, FVector(Length * .5, 32, 1)));
                        Detail(Cube, Sand, Bed + FVector(0, 0, 8), {Length, 64, 16});
                        Detail(Cube, Leaf, Bed + FVector(0, 0, 17), {Length - 8, 55, 11});
                        if (!Props.IsEmpty())
                        {
                            for (int I : {-1, 0, 1})
                                PlaceProp(TEXT("shrub"), Bed + FVector(I * Length * .31, 0, 21),
                                          FMath::Min(46., Length * .23), 180 + I * 17);
                        }
                        else
                        {
                            for (int I = 0; I < 7; ++I)
                            {
                                const double X = (I - 3) * (Length - 38) / 6;
                                const FVector Bud = Bed + FVector(X, I % 2 ? 10 : -10, 26);
                                Detail(Bloom, Leaf, Bud, {45, 42, 32});
                                Detail(Bloom, I % 3 == 0 ? Paper : (Side == 1 ? Honey : Coral),
                                       Bud + FVector(-4, 0, 14), {24, 24, 19});
                            }
                        }
                        if (House)
                        {
                            const FVector Fence = Bed + FVector(0, Side * 46, 0);
                            for (int I = -5; I <= 5; ++I)
                                Detail(Cube, Paper, Fence + FVector(I * Length / 10, 0, 31), {12, 8, 62});
                            for (double Z : {16., 44.})
                                Detail(Cube, Paper, Fence + FVector(0, Side * 6, Z), {Length, 6, 8});
                        }
                    }
                }
            }
            // 剖面展示：建筑向入口背面退让，避免遮挡初始在室内的居民。
            const FRotator Facing(0, Yaw, 0);
            Pos.X += Studio ? 58 + Box.GetExtent().X * Scale : 215;
            Pos -= Facing.RotateVector(
                       FVector(Box.GetCenter().X, Box.GetCenter().Y, Box.Min.Z)) *
                   Scale;
            Actor = SpawnMesh(Mesh, Pos, Yaw);
            UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_MATERIAL id=%s material=%s"), *Id,
                   *GetNameSafe(Mesh->GetMaterial(0)));
            Actor->SetActorScale3D(FVector(Scale));
            const FBox Bounds = Actor->GetComponentsBoundingBox(true);
            // Only the trunk obstructs pedestrians below the canopy.
            const FVector Extent = Row->GetStringField(TEXT("asset")) == TEXT("park.old-oak")
                ? FVector(65,65,1) : FVector(Bounds.GetExtent().X + 32, Bounds.GetExtent().Y + 32, 1);
            Footprints.Add(FBox::BuildAABB(FVector(Bounds.GetCenter().X, Bounds.GetCenter().Y, 0), Extent));
        }
        else if (Kind == TEXT("agent"))
        {
            auto *Mesh = ResidentAsset<USkeletalMesh>(MeshPath);
            auto *Clip = ResidentAsset<UAnimSequence>(Row->GetStringField(TEXT("clip")));
            if (!Mesh || !Clip || Mesh->GetSkeleton() != Clip->GetSkeleton())
                return false;
            Pos.Y += Row->GetNumberField(TEXT("offset"));
            auto *Avatar = World->SpawnActor<ASkeletalMeshActor>(
                Pos, FRotator(0, Row->GetNumberField(TEXT("yaw")), 0));
            auto *Component = Avatar->GetSkeletalMeshComponent();
            // 回放依赖确定位置：关闭碰撞避免外力扰动。
            if (!BindResidentMesh(Component, Mesh))
                return false;
            Component->PlayAnimation(Clip, true);
            if (!Data->HasField(TEXT("live_version")) && Row->GetStringField(TEXT("action")) == TEXT("carry"))
                BindDelivery(Id, Avatar);
            bool Seated = false;
            if (Row->TryGetBoolField(TEXT("seated"), Seated) && Seated)
            {
                Component->SetPosition(Clip->GetPlayLength() - 0.001f, false);
                Component->bPauseAnims = true;
            }
            if (Row->GetBoolField(TEXT("paused")))
                Component->Stop();
            UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_POSE tick=%d id=%s clip=%s playing=%d"), Tick,
                   *Id, *Clip->GetName(), Component->IsPlaying());
            Actor = Avatar;
            OutAgents.Add(Id, Avatar);
            ++Agents;
        }
        if (!Actor)
            return false;
        Actor->Tags.Add(FName(*Id));
        UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_PRESENT id=%s actual_cm=%s"), *Id,
               *Actor->GetActorLocation().ToString());
    }
#if WITH_EDITOR
    // 动态加载的网格未经过地图预加载，首帧截图前必须等待着色器就绪。
    FAssetCompilingManager::Get().FinishAllCompilation();
#endif
    auto *Sun = World->SpawnActor<ADirectionalLight>(FVector(0, 0, 1800),
                                                    Town ? FRotator(-46, 30, 0) : FRotator(-55, 25, 0));
    Sun->GetLightComponent()->SetMobility(EComponentMobility::Movable);
    Sun->GetLightComponent()->SetCastShadows(Town);
    Sun->GetLightComponent()->SetIntensity(Town ? 2.75f : 4.f);
    if (Town)
    {
        Sun->GetLightComponent()->SetLightColor(FLinearColor(1.f, 0.92f, 0.8f));
        CastChecked<UDirectionalLightComponent>(Sun->GetLightComponent())->SetLightSourceAngle(3.f);
    }
    auto *Camera = World->SpawnActor<ACameraActor>(FVector(-1900, 0, 2450), FRotator(-45, 0, 0));
    Camera->Tags.Add(TEXT("sandbox_camera"));
    if (!CafeDefinition)
    {
        auto *Fill = World->SpawnActor<ADirectionalLight>(
            FVector(0, 0, 1600), Town ? FRotator(-20, -42, 0) : FRotator(-22, -46, 0));
        Fill->GetLightComponent()->SetMobility(EComponentMobility::Movable);
        Fill->GetLightComponent()->SetCastShadows(false);
        Fill->GetLightComponent()->SetIntensity(Town ? 2.25f : 2.4f);
        FVector Eye(-1630, 0, 2110);
        FRotator View(-46, 0, 0);
        if (Town)
        {
            Fill->GetLightComponent()->SetLightColor(FLinearColor(0.9f, 0.95f, 1.f));
            Fill->GetLightComponent()->SetSpecularScale(0.f);
            double StartHour = 12;
            Data->TryGetNumberField(TEXT("hour"), StartHour);
            InitTownWeather(Sun, LightAnchors, Data, Streets);
            InitDaylight(Sun, Fill, StartHour);
            auto &Post = Camera->GetCameraComponent()->PostProcessSettings;
            Post.bOverride_ReflectionMethod = true;
            Post.ReflectionMethod = EReflectionMethod::ScreenSpace;
            Post.bOverride_ScreenSpaceReflectionMaxRoughness = true;
            Post.ScreenSpaceReflectionMaxRoughness = 0.35f;
            FString Shot;
            FParse::Value(FCommandLine::Get(), TEXT("TWTownView="), Shot);
            Eye = FVector(-2420, 0, 3550);
            View = (FVector(80, 0, 0) - Eye).Rotation();
            if (Shot == TEXT("Garden") || Shot == TEXT("Lane") || Shot == TEXT("Coast"))
                Camera->GetCameraComponent()->SetFieldOfView(76.f);
            if (Shot == TEXT("Garden"))
            {
                Eye = FVector(-867, -765, 632);
                View = (FVector(-85, -1180, 115) - Eye).Rotation();
            }
            else if (Shot == TEXT("Coast"))
            {
                Eye = FVector(-900, 3110, 860);
                View = (FVector(-200, 2130, 0) - Eye).Rotation();
            }
            else if (Shot == TEXT("Pier"))
            {
                Camera->GetCameraComponent()->SetFieldOfView(57.f);
                Eye = FVector(-801, 3080, 215);
                View = (FVector(-225, 2520, -50) - Eye).Rotation();
            }
            else if (Shot == TEXT("Lane"))
            {
                Eye = FVector(951, -752, 567);
                View = (FVector(1590, -614, 95) - Eye).Rotation();
            }
        }
        int32 ProjectTab = -1;
        const FRow* PublicTown = nullptr;
        const TArray<TSharedPtr<FJsonValue>>* Projects = nullptr;
        if (FParse::Value(FCommandLine::Get(),TEXT("TWSociety="),ProjectTab) && ProjectTab == 4 &&
            Data->TryGetObjectField(TEXT("town_society"), PublicTown) &&
            (*PublicTown)->TryGetArrayField(TEXT("projects"), Projects) && Projects->Num())
        {
            const FRow* First = nullptr;
            FString ProjectKey;
            if ((*Projects)[0]->TryGetObject(First) && (*First)->TryGetStringField(TEXT("id"), ProjectKey))
                if (const auto* Site = Lots.Find(ProjectKey))
                {
                    const FVector Aim = Site->Center + FVector(0,132,58);
                    Eye = Aim + FVector(-480,0,424);
                    View = (Aim-Eye).Rotation();
                }
        }
        Camera->SetActorLocationAndRotation(Eye, View);
    }
    if (CafeDefinition)
    {
        FVector Entry;
        if (!ReadPoint(Data->GetObjectField(TEXT("cafe")), TEXT("entrance"), Entry))
            return false;
        Camera->SetActorLocationAndRotation(Entry + FVector(-345,-85,445), FRotator(-39,5,0));
        for (auto Rot : {FRotator(-15,-55,0), FRotator(-35,170,0), FRotator(35,0,0)})
        {
            auto *Fill = World->SpawnActor<ADirectionalLight>(Entry, Rot);
            Fill->GetLightComponent()->SetMobility(EComponentMobility::Movable);
            Fill->GetLightComponent()->SetCastShadows(false);
            Fill->GetLightComponent()->SetIntensity(1.6f);
        }
    }
    if (Town && !CafeDefinition && !StreetNav.Build(Streets, Footprints))
        return false;
    if (Town && !CafeDefinition && !Data->HasField(TEXT("live_version")))
        UpdatePublicDetails(Data);
    if (Town && !CafeDefinition && (!InitInteriors(Data, Camera) || !InitDirector(Data, Camera, OutAgents)))
        return false;
    if (Town && !CafeDefinition)
    {
        // Only throttle visual pose evaluation. StateTree and avoidance run at the same rate.
        GetWorldTimerManager().SetTimer(DetailTimer, FTimerDelegate::CreateWeakLambda(this,
            [this, Last = FIntVector(-1), NextSample = 0.]() mutable {
                const auto *Player = GetWorld()->GetFirstPlayerController();
                if (!Player)
                    return;
                FVector Eye;
                FRotator View;
                Player->GetPlayerViewPoint(Eye, View);
                FIntVector Counts(0);
                const bool Dense = Last.X + Last.Y + Last.Z >= 48;
                for (TActorIterator<ASkeletalMeshActor> It(GetWorld()); It; ++It)
                {
                    if (It->Tags.IsEmpty())
                        continue;
                    auto *Body = It->GetSkeletalMeshComponent();
                    const double Range = FVector::Dist(Eye, It->GetActorLocation());
                    const float Previous = Body->GetComponentTickInterval();
                    const int32 Tier = It->IsHidden() || Range > (Previous >= .1f ? 2600 : 3000) ? 2 :
                        Range > (Previous > 0 ? 1100 : 1300) ? 1 : 0;
                    const float Interval = Tier == 2 ? .1f : Tier == 1 ? 1.f / 30.f : 0.f;
                    Body->SetCastShadow(!Dense || Tier < 2);
                    if (Interval != Previous)
                    {
                        Body->SetComponentTickInterval(Interval);
                        if (Body->GetNumLODs() > 1)
                            Body->OverrideMinLOD(FMath::Min(Tier, Body->GetNumLODs() - 1));
                    }
                    ++Counts[Tier];
                }
                if (Counts != Last)
                {
                    UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_RESIDENT_BUDGET near=%d mid=%d far=%d"),
                        Counts.X, Counts.Y, Counts.Z);
                    Last = Counts;
                }
                const double Now = GetWorld()->GetRealTimeSeconds();
                if (Now >= NextSample && GDynamicRHI)
                {
                    FTextureMemoryStats Stats;
                    RHIGetTextureMemoryStats(Stats);
                    const auto Memory = FPlatformMemory::GetStats();
                    UE_LOG(LogTrumanSnapshot, Display,
                        TEXT("TW_TOWN_HEALTH seconds=%.2f frames=%llu rss_mib=%.1f texture_mib=%.1f resident_assets=%d"),
                        Now, static_cast<unsigned long long>(GFrameCounter), Memory.UsedPhysical / 1048576.,
                        (Stats.StreamingMemorySize + Stats.NonStreamingMemorySize) / 1048576., ResidentAssets.Num());
                    NextSample = Now + 10.;
                }
            }), .25f, true);
        UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_TOWN_LOAD residents=%d resident_assets=%d build_ms=%.2f"),
               Agents, ResidentAssets.Num(), (FPlatformTime::Seconds() - BuildStart) * 1000.);
    }
    UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_WORLD_BUILT tick=%d agents=%d places=%d roads=%d"), Tick,
           Agents, Items->Num() - Agents, Roads->Num());
    return true;
}

bool ASandboxGameMode::LoadSnapshot()
{
    TSharedPtr<FJsonObject> Data;
    if (!ReadScene(TEXT("scene.json"), Data))
        return false;
    TMap<FString, ASkeletalMeshActor *> Agents;
    if (!BuildWorld(Data, Agents))
        return false;
    const TArray<TSharedPtr<FJsonValue>> *Items = nullptr;
    const TArray<TSharedPtr<FJsonValue>> *Roads = nullptr;
    Data->TryGetArrayField(TEXT("items"), Items);
    Data->TryGetArrayField(TEXT("roads"), Roads);
    UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_SNAPSHOT_READY tick=%d agents=%d places=%d roads=%d"),
           Data->GetIntegerField(TEXT("tick")), Agents.Num(), Items->Num() - Agents.Num(), Roads->Num());
    return true;
}

bool ASandboxGameMode::StartReplay()
{
    TSharedPtr<FJsonObject> Data;
    if (!ReadScene(TEXT("replay-scene.json"), Data))
        return false;
    const TArray<TSharedPtr<FJsonValue>> *Frames = nullptr;
    if (!Data->TryGetArrayField(TEXT("frames"), Frames) || Frames->Num() < 2 || Frames->Num() > 10000)
        return false;
    TMap<FString, ASkeletalMeshActor *> Agents;
    if (!BuildWorld(Data, Agents))
        return false;
    for (auto &Pair : Agents)
        WorldAgents.Add(Pair.Key, Pair.Value);
    for (const auto &Value : *Frames)
    {
        auto Row = Value->AsObject();
        const TSharedPtr<FJsonObject> *AgentRows = nullptr;
        if (!Row || !Row->TryGetObjectField(TEXT("agents"), AgentRows))
            return false;
        FReplayFrame Frame;
        Frame.Seconds = Row->GetNumberField(TEXT("seconds"));
        Frame.Tick = Row->GetIntegerField(TEXT("tick"));
        for (auto &Entry : (*AgentRows)->Values)
        {
            auto Agent = Entry.Value->AsObject();
            // UE5.9 JSON 键是 FSharedString，需显式转 FString 才能进我们的 TMap。
            const FString Key(Entry.Key);
            FWorldAgentState State;
            if (!Agent || !ReadPoint(Agent, TEXT("position"), State.Position))
                return false;
            State.Yaw = Agent->GetNumberField(TEXT("yaw"));
            State.Action = Agent->GetStringField(TEXT("action"));
            State.ClipPath = Agent->GetStringField(TEXT("clip"));
            State.bPaused = Agent->GetBoolField(TEXT("paused"));
            State.Clip = ResidentAsset<UAnimSequence>(State.ClipPath);
            TWeakObjectPtr<ASkeletalMeshActor> *ActorSlot = WorldAgents.Find(Key);
            ASkeletalMeshActor *Actor = ActorSlot ? ActorSlot->Get() : nullptr;
            auto *Mesh = Actor ? Actor->GetSkeletalMeshComponent()->GetSkeletalMeshAsset() : nullptr;
            if (!State.Clip || !Mesh || Mesh->GetSkeleton() != State.Clip->GetSkeleton())
            {
                UE_LOG(LogTrumanReplay, Error, TEXT("TW_REPLAY_FAILED reason=bad_clip id=%s clip=%s"),
                       *Key, *State.ClipPath);
                return false;
            }
            Frame.Agents.Add(Key, MoveTemp(State));
        }
        if (Frame.Agents.Num() != WorldAgents.Num())
            return false;
        ReplayFrames.Add(MoveTemp(Frame));
    }
    ReplayShots.Add(TPair<double, FString>(1.5, EvidenceDir() / TEXT("Replay000.png")));
    ReplayShots.Add(TPair<double, FString>(9.0, EvidenceDir() / TEXT("Replay001.png")));
    ReplayShots.Add(TPair<double, FString>(13.5, EvidenceDir() / TEXT("Replay002.png")));
    ApplyReplayFrame(0);
    GetWorldTimerManager().SetTimer(ReplayTimer, this, &ASandboxGameMode::StepReplay, 1.f / 30.f, true);
    FScreenshotRequest::OnScreenshotRequestProcessed().AddLambda([this] {
        bShotPending = false;
        if (bReplayFinished && ReplayShotIndex >= ReplayShots.Num())
            FGenericPlatformMisc::RequestExit(false);
    });
    UE_LOG(LogTrumanReplay, Display,
           TEXT("TW_REPLAY_READY run=%s source=%s frames=%d duration_s=%.1f agents=%d"),
           *Data->GetStringField(TEXT("run")), *Data->GetStringField(TEXT("source")), ReplayFrames.Num(),
           ReplayFrames.Last().Seconds, WorldAgents.Num());
    return true;
}

void ASandboxGameMode::ApplyAgentClip(ASkeletalMeshActor &Actor, const FWorldAgentState &State,
                                       int32 Tick)
{
    // UE 自动名无法与计划键对应，日志一律用 Actor Tag 里的贯穿 ID。
    const FString Id = Actor.Tags.Num() ? Actor.Tags[0].ToString() : Actor.GetName();
    auto *Component = Actor.GetSkeletalMeshComponent();
    auto *Instance = Component->GetSingleNodeInstance();
    auto *Current = Instance ? Cast<UAnimSequence>(Instance->GetCurrentAsset()) : nullptr;
    // 暂停不等于冻结：交谈中的居民保持播放交谈动作。
    const bool bShouldPlay = State.Action == TEXT("talk") || !State.bPaused;
    if (Current != State.Clip)
    {
        UE_LOG(LogTrumanReplay, Display, TEXT("TW_AGENT_TRANSITION tick=%d id=%s from=%s to=%s"), Tick,
               *Id, *GetNameSafe(Current), *State.ClipPath);
        Component->PlayAnimation(State.Clip, true);
    }
    if (State.bSeated)
    {
        Component->SetPosition(State.Clip->GetPlayLength() - 0.001f, false);
        Component->bPauseAnims = true;
        return;
    }
    if (bShouldPlay != Component->IsPlaying())
    {
        if (bShouldPlay)
            Component->PlayAnimation(State.Clip, true);
        else
            Component->Stop();
        UE_LOG(LogTrumanReplay, Display, TEXT("TW_ANIMATION_CHANGED tick=%d id=%s playing=%d"), Tick,
               *Id, bShouldPlay ? 1 : 0);
    }
}

void ASandboxGameMode::ApplyReplayFrame(int32 Index)
{
    const FReplayFrame &Frame = ReplayFrames[Index];
    UE_LOG(LogTrumanReplay, Display, TEXT("TW_FRAME_BEGIN tick=%d index=%d"), Frame.Tick, Index);
    ApplyWorldFrame(Frame.Tick, Frame.Agents);
    UE_LOG(LogTrumanReplay, Display, TEXT("TW_FRAME_APPLIED tick=%d seconds=%.2f index=%d"), Frame.Tick,
           Frame.Seconds, Index);
}

void ASandboxGameMode::ApplyWorldFrame(int32 Tick, const TMap<FString, FWorldAgentState> &Agents)
{
    for (auto &Pair : WorldAgents)
    {
        ASkeletalMeshActor *Actor = Pair.Value.Get();
        const FWorldAgentState *State = Agents.Find(Pair.Key);
        if (!Actor || !State)
        {
            UE_LOG(LogTrumanReplay, Error, TEXT("TW_REPLAY_FAILED reason=missing_agent id=%s"),
                   *Pair.Key);
            FGenericPlatformMisc::RequestExitWithStatus(false, 1);
            return;
        }
        Actor->SetActorLocation(State->Position, false, nullptr, ETeleportType::TeleportPhysics);
        Actor->SetActorRotation(FRotator(0.f, State->Yaw, 0.f));
        ApplyAgentClip(*Actor, *State, Tick);
        UE_LOG(LogTrumanReplay, Display,
               TEXT("TW_AGENT_POSITION tick=%d id=%s planned_cm=%s playing=%d"), Tick, *Pair.Key,
               *State->Position.ToString(), Actor->GetSkeletalMeshComponent()->IsPlaying() ? 1 : 0);
        const double Drift = (Actor->GetActorLocation() - State->Position).Size();
        if (Drift > 1.0)
            UE_LOG(LogTrumanReplay, Error, TEXT("TW_POSITION_DRIFT tick=%d id=%s delta_cm=%.2f"), Tick, *Pair.Key,
                   Drift);
    }
}

void ASandboxGameMode::StepReplay()
{
    ReplayTime += 1.0 / 30.0;
    while (ReplayFrameIndex + 1 < ReplayFrames.Num() &&
           ReplayTime >= ReplayFrames[ReplayFrameIndex + 1].Seconds)
        ApplyReplayFrame(++ReplayFrameIndex);
    if (ReplayFrameIndex + 1 < ReplayFrames.Num())
    {
        const FReplayFrame &From = ReplayFrames[ReplayFrameIndex];
        const FReplayFrame &To = ReplayFrames[ReplayFrameIndex + 1];
        const float Alpha =
            static_cast<float>((ReplayTime - From.Seconds) / (To.Seconds - From.Seconds));
        for (auto &Pair : WorldAgents)
        {
            ASkeletalMeshActor *Actor = Pair.Value.Get();
            const FWorldAgentState *A = From.Agents.Find(Pair.Key);
            const FWorldAgentState *B = To.Agents.Find(Pair.Key);
            if (Actor && A && B)
                Actor->SetActorLocation(FMath::Lerp(A->Position, B->Position, Alpha), false, nullptr,
                                        ETeleportType::TeleportPhysics);
        }
    }
    if (!bShotPending && ReplayShotIndex < ReplayShots.Num() &&
        ReplayTime >= ReplayShots[ReplayShotIndex].Key)
    {
        bShotPending = true;
        UE_LOG(LogTrumanReplay, Display, TEXT("TW_CAPTURE_REQUEST file=%s"),
               *ReplayShots[ReplayShotIndex].Value);
        FScreenshotRequest::RequestScreenshot(ReplayShots[ReplayShotIndex].Value, false, false);
        ++ReplayShotIndex;
    }
    if (!bReplayFinished && ReplayTime >= ReplayFrames.Last().Seconds)
        FinishReplay();
}

void ASandboxGameMode::FinishReplay()
{
    if (bReplayFinished)
        return;

    bReplayFinished = true;
    GetWorldTimerManager().ClearTimer(ReplayTimer);
    TArray<FString> Keys;
    WorldAgents.GetKeys(Keys);
    Keys.Sort();
    FString Out = TEXT("{\n");
    for (const FString &Key : Keys)
    {
        auto *Actor = WorldAgents[Key].Get();
        const FVector P = Actor ? Actor->GetActorLocation() : FVector::ZeroVector;
        auto *Component = Actor ? Actor->GetSkeletalMeshComponent() : nullptr;
        auto *Instance = Component ? Component->GetSingleNodeInstance() : nullptr;
        Out += FString::Printf(
            TEXT("  \"%s\": {\"position_cm\": [%.2f, %.2f, %.2f], \"clip\": \"%s\"},\n"), *Key, P.X, P.Y,
            P.Z, Instance ? *GetNameSafe(Instance->GetCurrentAsset()) : TEXT("none"));
    }
    Out += FString::Printf(TEXT("  \"frames\": %d\n}\n"), ReplayFrames.Num());
    if (!FFileHelper::SaveStringToFile(Out,
                                  *(EvidenceDir() / TEXT("replay-final.json")),
                                  FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM))
    {
        UE_LOG(LogTrumanReplay, Error, TEXT("TW_REPLAY_FAILED reason=write_final"));
        FGenericPlatformMisc::RequestExitWithStatus(false, 1);
        return;
    }
    UE_LOG(LogTrumanReplay, Display, TEXT("TW_REPLAY_DONE agents=%d frames=%d duration_s=%.2f"),
           WorldAgents.Num(), ReplayFrames.Num(), ReplayFrames.Last().Seconds);
    if (!bShotPending && ReplayShotIndex >= ReplayShots.Num())
        FGenericPlatformMisc::RequestExit(false);
}

// Older bridges did not send a version. Only the local render envelope is versioned.
static const TCHAR *LiveEnvelopeError(const FJsonObject &Data, int32 PreviousTick,
    const FString &Run, const FString &Map, const FString &Hash)
{
    double Version = 1, Tick, Speed;
    FString Id, MapId, Digest, Request, Status;
    if (Data.HasField(TEXT("live_version")) &&
        (!Data.HasTypedField<EJson::Number>(TEXT("live_version")) ||
         !Data.TryGetNumberField(TEXT("live_version"), Version) || Version != 1))
        return TEXT("incompatible_version");
    if (!Data.TryGetStringField(TEXT("request_id"), Request) || Request.IsEmpty() ||
        !Data.TryGetStringField(TEXT("run"), Id) || Id.IsEmpty() ||
        !Data.TryGetStringField(TEXT("map_id"), MapId) || MapId.IsEmpty() ||
        !Data.TryGetStringField(TEXT("map_content_hash"), Digest) || Digest.IsEmpty())
        return TEXT("missing_identity");
    if (PreviousTick >= 0 && (Id != Run || MapId != Map || Digest != Hash))
        return TEXT("identity_changed");
    if (!Data.TryGetNumberField(TEXT("tick"), Tick) || !FMath::IsFinite(Tick) ||
        Tick < 0 || Tick > MAX_int32 || Tick != int32(Tick) || Tick < PreviousTick)
        return TEXT("invalid_tick");
    if (!Data.TryGetStringField(TEXT("status"), Status) ||
        !(Status == TEXT("running") || Status == TEXT("paused") || Status == TEXT("created") ||
          Status == TEXT("completed") || Status == TEXT("stopped") || Status == TEXT("failed")) ||
        !Data.TryGetNumberField(TEXT("speed"), Speed) || !(Speed >= .25 && Speed <= 8))
        return TEXT("invalid_controls");
    return nullptr;
}

#if WITH_DEV_AUTOMATION_TESTS
IMPLEMENT_SIMPLE_AUTOMATION_TEST(FLiveEnvelopeTest, "TrumanWorld.LiveEnvelope",
    EAutomationTestFlags::ClientContext | EAutomationTestFlags::EngineFilter)

bool FLiveEnvelopeTest::RunTest(const FString &Parameters)
{
    FJsonObject Data;
    const FVector Cafe(725,175,0);
    TestTrue(TEXT("Legacy lot"), ProjectSite(TEXT("terrace"), Cafe, Data).Equals(Cafe));
    Data.SetNumberField(TEXT("site"), 1);
    Data.SetNumberField(TEXT("x"), 825);
    Data.SetNumberField(TEXT("y"), 175);
    TestTrue(TEXT("Alternate cafe"), ProjectSite(TEXT("terrace"), Cafe, Data).Equals(FVector(825,175,0)));
    Data.SetNumberField(TEXT("y"), -999);
    TestTrue(TEXT("Reject off-site coordinates"), ProjectSite(TEXT("terrace"), Cafe, Data).Equals(Cafe));
    Data.SetNumberField(TEXT("x"), -275);
    Data.SetNumberField(TEXT("y"), 325);
    TestTrue(TEXT("Alternate square"), ProjectSite(TEXT("square"), FVector(-275,425,0), Data).Equals(FVector(-275,325,0)));
    Data.SetStringField(TEXT("run"), TEXT("run1"));
    Data.SetStringField(TEXT("map_id"), TEXT("town"));
    Data.SetStringField(TEXT("map_content_hash"), TEXT("hash"));
    Data.SetStringField(TEXT("request_id"), TEXT("req"));
    Data.SetStringField(TEXT("status"), TEXT("paused"));
    Data.SetNumberField(TEXT("tick"), 5);
    Data.SetNumberField(TEXT("speed"), 1);
    auto Accepted = [&] { return !LiveEnvelopeError(Data, 5, TEXT("run1"), TEXT("town"), TEXT("hash")); };
    TestTrue(TEXT("Legacy same-tick control"), Accepted());
    Data.SetNumberField(TEXT("live_version"), 2);
    TestFalse(TEXT("Unsupported bridge version"), Accepted());
    Data.SetNumberField(TEXT("live_version"), 1);
    TestTrue(TEXT("Current bridge version"), Accepted());
    Data.SetNumberField(TEXT("tick"), 4);
    TestFalse(TEXT("Reject rollback"), Accepted());
    Data.SetNumberField(TEXT("tick"), 7);
    Data.SetStringField(TEXT("run"), TEXT("run2"));
    TestFalse(TEXT("Reject cross-run frame"), Accepted());
    Data.SetStringField(TEXT("run"), TEXT("run1"));
    Data.SetStringField(TEXT("map_content_hash"), TEXT("changed"));
    TestFalse(TEXT("Reject changed map"), Accepted());
    return true;
}
#endif

// The CLI publishes a single validated scene and waits for deletion before publishing again.
bool ASandboxGameMode::ConsumeLive(const FString &File)
{
    FRow Data;
    if (!ReadScene(File, Data))
        return false;
    if (const TCHAR *Reason = LiveEnvelopeError(*Data, LiveTick, LiveRunId, LiveMapId, LiveMapHash))
    {
        UE_LOG(LogTrumanSnapshot, Error, TEXT("TW_LIVE_REJECTED reason=%s previous_tick=%d"), Reason, LiveTick);
        return false;
    }
    const int32 Tick = Data->GetIntegerField(TEXT("tick"));
    UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_LIVE_BEGIN tick=%d request_id=%s live_version=1"),
           Tick, *Data->GetStringField(TEXT("request_id")));
    if (LiveTick >= 0 && !SyncCafe(Data))
        return false;
    if (LiveTick < 0)
    {
        LiveRunId = Data->GetStringField(TEXT("run"));
        LiveMapId = Data->GetStringField(TEXT("map_id"));
        LiveMapHash = Data->GetStringField(TEXT("map_content_hash"));
        TMap<FString, ASkeletalMeshActor *> Initial;
        if (!BuildWorld(Data, Initial))
            return false;
        for (auto &Pair : Initial)
            WorldAgents.Add(Pair.Key, Pair.Value);
    }
#if !UE_BUILD_SHIPPING
    const double RoomsStart = FPlatformTime::Seconds();
#endif
    if (!PrepareTownInterior(Data) || !SyncAllTownInteractions(Data))
        return false;
    const FString Status = Data->GetStringField(TEXT("status"));
    const float Speed = Data->GetNumberField(TEXT("speed"));
#if !UE_BUILD_SHIPPING
    const double ResidentsStart = FPlatformTime::Seconds();
#endif
    struct FLiveAgent : FWorldAgentState
    {
        FRow Source;
        UAnimSequence *Wait = nullptr;
        UAnimSequence *Upper = nullptr;
        bool Jogging = false;
        FString FacePeer;
    };
    TMap<FString, FLiveAgent> States;
    TMap<FString, USkeletalMesh *> Meshes;
    TMap<FString, UAnimSequence *> Walks;
    for (const auto &Value : Data->GetArrayField(TEXT("items")))
    {
        const FRow Row = Value->AsObject();
        if (!Row)
            return false;
        if (Row->GetStringField(TEXT("kind")) != TEXT("agent"))
            continue;
        const FString Id = Row->GetStringField(TEXT("id"));
        auto *Mesh = ResidentAsset<USkeletalMesh>(Row->GetStringField(TEXT("mesh")));
        FLiveAgent State;
        State.Source = Row;
        State.Action = Row->GetStringField(TEXT("action"));
        Row->TryGetBoolField(TEXT("seated"), State.bSeated);
        State.ClipPath = Row->GetStringField(TEXT("clip"));
        State.Clip = ResidentAsset<UAnimSequence>(State.ClipPath);
        auto *Walk = ResidentAsset<UAnimSequence>(Row->GetStringField(TEXT("walk_clip")));
        if (!Walk || !Mesh || Walk->GetSkeleton() != Mesh->GetSkeleton())
            return false;
        auto OptionalClip = [&](const TCHAR *Key, UAnimSequence *&Clip) {
            if (!Row->HasField(Key))
                return true;
            Clip = ResidentAsset<UAnimSequence>(Row->GetStringField(Key));
            return Clip && Clip->GetSkeleton() == Mesh->GetSkeleton() && Clip->GetPlayLength() > 0;
        };
        if (!OptionalClip(TEXT("wait_clip"), State.Wait) || !OptionalClip(TEXT("upper_clip"), State.Upper))
            return false;
        Row->TryGetStringField(TEXT("face_peer"), State.FacePeer);
        Row->TryGetBoolField(TEXT("jogging"), State.Jogging);
        Walks.Add(Id, Walk);
        if (!Mesh || !State.Clip || Mesh->GetSkeleton() != State.Clip->GetSkeleton() ||
            !ReadPoint(Row, TEXT("position"), State.Position) || States.Contains(Id))
            return false;
        State.Position.Y += Row->GetNumberField(TEXT("offset"));
        ClearTownLanding(State.Position);
        State.Yaw = Row->GetNumberField(TEXT("yaw"));
        State.bPaused = Row->GetBoolField(TEXT("paused"));
        States.Add(Id, State);
        Meshes.Add(Id, Mesh);
    }

    for (auto It = WorldAgents.CreateIterator(); It; ++It)
    {
        auto *Actor = It.Value().Get();
        if (!Actor || !States.Contains(It.Key()) ||
            Actor->GetSkeletalMeshComponent()->GetSkeletalMeshAsset() != Meshes[It.Key()])
        {
            if (Actor)
                Actor->Destroy();
            if (auto *Run = Executions.FindRef(It.Key()).Get())
                Run->Stop();
            UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_AGENT_REMOVED id=%s"), *It.Key());
            Executions.Remove(It.Key());
            It.RemoveCurrent();
        }
    }
#if !UE_BUILD_SHIPPING
    const double LotsStart = FPlatformTime::Seconds();
#endif
    const bool LotsChanged = UpdateLots(Data);
    if (StreetNav.IsReady())
    {
        // Different social offsets can project onto the same pavement edge. Keep the player's
        // location and authored interaction slots fixed, then spread waiting residents around them.
        const FRow *Player = nullptr;
        FString PlayerId;
        if (Data->TryGetObjectField(TEXT("player"), Player))
            (*Player)->TryGetStringField(TEXT("id"), PlayerId);
        TArray<FVector> Standing;
        auto Fixed = [&](const auto &Pair) {
            return Pair.Key == PlayerId || Pair.Value.bSeated || Pair.Value.Action == TEXT("carry");
        };
        for (const auto &Pair : States)
            if (Fixed(Pair))
                Standing.Add(Pair.Value.Position);
        for (auto &Pair : States)
        {
            if (Fixed(Pair))
                continue;
            FVector &P = Pair.Value.Position;
            auto Occupied = [&](const FVector &Point) {
                return InDoorway(Point) || Standing.ContainsByPredicate([&](const FVector &Other) {
                    return FVector::DistSquared2D(Point, Other) < 68. * 68.;
                }) || LotBarriers.ContainsByPredicate([&](const FBox &Box) {
                    return Box.IsInsideOrOnXY(Point);
                });
            };
            for (int32 Ring = 1; Occupied(P) && Ring <= 6; ++Ring)
                for (int32 I = 0; I < 8 * Ring; ++I)
                {
                    const FVector Slot = P + FVector(0, 76. * Ring, 0).RotateAngleAxis(I * 45. / Ring, FVector::UpVector);
                    if (!Occupied(Slot) && StreetNav.Clear(P, Slot, LotBarriers))
                    {
                        P = Slot;
                        break;
                    }
                }
            Standing.Add(P);
        }
    }
    MotionRate = Status == TEXT("running") ? Speed : 0.f;
#if !UE_BUILD_SHIPPING
    bFilm = FParse::Param(FCommandLine::Get(), TEXT("TWFilm"));
#endif
    for (auto &Pair : States)
    {
        auto &Slot = WorldAgents.FindOrAdd(Pair.Key);
        auto &State = Pair.Value;
        if (!Slot.IsValid())
        {
            auto *Avatar = GetWorld()->SpawnActor<ASkeletalMeshActor>(State.Position, FRotator::ZeroRotator);
            if (!Avatar)
                return false;
            Avatar->Tags.Add(FName(*Pair.Key));
            if (!BindResidentMesh(Avatar->GetSkeletalMeshComponent(), Meshes[Pair.Key]))
                return false;
            Slot = Avatar;
        }
        auto *Component = Slot->GetSkeletalMeshComponent();
        Component->bPauseAnims = false;
        auto *Motion = Cast<UResidentMotion>(Component->GetAnimInstance());
        bool Initial = !Motion;
        if (Initial)
        {
            Component->SetAnimationMode(EAnimationMode::AnimationBlueprint);
            Component->SetAnimInstanceClass(UResidentMotion::StaticClass());
            Motion = Cast<UResidentMotion>(Component->GetAnimInstance());
            if (!Motion)
                return false;
        }
        auto &Run = Executions.FindOrAdd(Pair.Key);
        if (!Run)
            Run = NewObject<UResidentExecution>(this);
        Run->Id = Pair.Key;
        Motion->StreetNav = StreetNav.IsReady() ? &StreetNav : nullptr;
        Run->Motion = Motion;
        Run->Intent = State.Action;
        Run->Interaction.Reset();
        Run->InteractionId.Reset();
        Run->LocationId.Reset();
        Run->ResourceId.Reset();
        State.Source->TryGetStringField(TEXT("intent"), Run->Intent);
        State.Source->TryGetStringField(TEXT("interaction"), Run->Interaction);
        State.Source->TryGetStringField(TEXT("interaction_id"), Run->InteractionId);
        State.Source->TryGetStringField(TEXT("location_id"), Run->LocationId);
        State.Source->TryGetStringField(TEXT("resource_id"), Run->ResourceId);
        Motion->Walk = Walks[Pair.Key];
        Motion->Wait = State.Wait;
        Motion->Jogging = State.Jogging;
        Motion->FacePeer = State.FacePeer;
        if (State.Action == TEXT("carry") && Run->ResourceId.StartsWith(TEXT("project:")))
        {
            State.Upper = State.Clip;
            BindDelivery(Pair.Key, Slot.Get());
        }
        Motion->UseUpper = State.Upper != nullptr;
        if (State.Upper && Motion->Upper != State.Upper)
        {
            Motion->Upper = State.Upper;
            Motion->UpperTime = Motion->UpperWeight = 0;
        }
        Motion->Goal = State.Clip;
        Motion->Facing = State.Yaw;
        Motion->Paused = State.bPaused;
        Motion->Talking = State.Action == TEXT("talk");
        Motion->Action = State.Action;
        Motion->Seated = State.bSeated;
        if (State.bSeated)
            Motion->Sit = State.Clip;
        // Manual ticks arrive paused. Pose the new snapshot once without advancing simulation time.
        const bool Snap = MotionRate == 0 && (Initial || Tick != LiveTick);
        if (Snap)
        {
            Motion->Route.Reset();
            Run->Blocked = false;
            Motion->Upper = State.Upper;
            Motion->UpperWeight = State.Upper ? 1.f : 0.f;
            Motion->UpperTime = State.Upper ? .32f * State.Upper->GetPlayLength() : 0.f;
        }
        FVector Goal = State.Position;
        if (State.bSeated)
            Goal.Z += 32;
        if (Initial)
        {
            Motion->HasExpressions = Meshes[Pair.Key]->FindMorphTarget(TEXT("Blink")) &&
                Meshes[Pair.Key]->FindMorphTarget(TEXT("Smile")) &&
                Meshes[Pair.Key]->FindMorphTarget(TEXT("Speak"));
            Motion->FaceTime = (GetTypeHash(Pair.Key) % 300) / 100.f;
        }
        if (Initial || Snap)
        {
            Motion->Expected = State.Position;
            Motion->Seat = State.bSeated ? 1.f : 0.f;
            const float Phase = Snap && !State.bSeated && Motion->Talking ? .32f : Motion->Seat;
            Motion->Pose(State.Clip, Phase * State.Clip->GetPlayLength(), 0);
            Motion->Blend = 1.f;
            Slot->SetActorLocationAndRotation(Motion->Expected, FRotator(0,State.Yaw,0));
        }
        if (LotsChanged && !Initial && !Snap)
            Motion->Target = FVector(0, 0, -99999);
        if (RouteTownInterior(Pair.Key, Motion, State.Position, Initial || Snap))
        {
            Run->Blocked = false;
            continue;
        }
        if (!Initial && !Snap && (Run->Blocked || !Motion->Target.Equals(Goal, 0.01)))
        {
            FVector Start = Motion->Expected;
            if (Motion->Seat > 0)
                Start.Z = Motion->GroundZ;
            auto &Barriers = Motion->Barriers;
            Motion->StreetBarriers.Reset();
            StreetBarriers(Start, Goal, Barriers);
            Run->Blocked = Motion->StreetNav ? !StreetNav.Route(Start, Goal, Barriers, Motion->Route)
                                            : !ResidentStreetRoute(Start, Goal, Barriers, Motion->Route);
            if (Run->Blocked)
            {
                UE_LOG(LogTrumanSnapshot, Warning, TEXT("TW_PATH_BLOCKED id=%s location_id=%s intent=%s %s"),
                       *Pair.Key, *Run->LocationId, *Run->Intent, *DescribeRouteFailure(Start, Goal, Barriers));
                Motion->Route.Reset();
            }
            else
                UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_PATH id=%s segments=%d goal=%s"),
                       *Pair.Key, Motion->Route.Num(), *Goal.ToString());
        }
        Motion->Target = Goal;
    }
    double Hour = LastHour;
    Data->TryGetNumberField(TEXT("hour"), Hour);
    TArray<FString> Outages;
    if (Data->HasField(TEXT("blackout_location_ids")))
    {
        if (!Data->TryGetStringArrayField(TEXT("blackout_location_ids"), Outages))
            return false;
    }
    else
    {
        bool Blackout = false;
        if (Data->TryGetBoolField(TEXT("cafe_blackout"), Blackout) && Blackout && !CafeLocationId.IsEmpty())
            Outages.Add(CafeLocationId);
    }
    if (Outages != BlackoutLocationIds)
    {
        BlackoutLocationIds = MoveTemp(Outages);
        const bool CafeDark = BlackoutLocationIds.Contains(CafeLocationId);
        if (CafeBlackout != CafeDark)
            UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_CAFE_POWER tick=%d outage=%d"), Tick, CafeDark);
        CafeBlackout = CafeDark;
        LastHour = -1;
        RefreshInteriorLights();
        UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_TOWN_POWER tick=%d outages=%s"), Tick,
               *FString::Join(BlackoutLocationIds, TEXT(",")));
    }
    SetTownHour(Hour);
    // Warm common action changes once per live world, after resolving all required assets.
    if (LiveTick < 0)
    {
        TSet<FSoftObjectPath> Pending;
        for (const auto &Pair : States)
        {
            const FRow *Clips = nullptr;
            if (!Pair.Value.Source->TryGetObjectField(TEXT("clips"), Clips))
                continue;
            for (const TCHAR *Action : {TEXT("idle"), TEXT("sit"), TEXT("talk"), TEXT("use_object"),
                                        TEXT("carry"), TEXT("drink"), TEXT("read"), TEXT("jog")})
            {
                FString Path;
                if (Pending.Num() < 180 && (*Clips)->TryGetStringField(Action, Path) &&
                    Path.StartsWith(TEXT("/Game/Generated/Automation/Characters/")) &&
                    !Path.Contains(TEXT("..")) && FPackageName::IsValidObjectPath(Path) &&
                    !ResidentAssets.Contains(Path))
                    Pending.Add(FSoftObjectPath(Path));
            }
        }
        if (!Pending.IsEmpty())
            LiveClips = UAssetManager::GetStreamableManager().RequestAsyncLoad(Pending.Array());
        UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_LIVE_PREFETCH clips=%d"), Pending.Num());
    }
    LiveTick = Tick;
    LiveSpeed = float(Data->GetNumberField(TEXT("speed")));
    UpdatePublicDetails(Data);
    if (auto *Player = GetWorld()->GetFirstPlayerController())
        if (auto *Director = Player->GetHUD<ATownDirector>())
            Director->ApplyLiveFrame(Data);
#if !UE_BUILD_SHIPPING
    const double End = FPlatformTime::Seconds();
    if (End - RoomsStart >= .012)
        UE_LOG(LogTrumanSnapshot, Display,
            TEXT("TW_LIVE_COST tick=%d rooms_ms=%.2f residents_ms=%.2f scene_ms=%.2f"),
            Tick, (ResidentsStart - RoomsStart) * 1000., (LotsStart - ResidentsStart) * 1000.,
            (End - LotsStart) * 1000.);
#endif
    UE_LOG(LogTrumanSnapshot, Display,
           TEXT("TW_LIVE_APPLIED tick=%d request_id=%s status=%s speed=%.2f agents=%d"),
           Tick, *Data->GetStringField(TEXT("request_id")), *Status, Speed, States.Num());
    return IFileManager::Get().Delete(*(EvidenceDir() / File), true);
}

void ASandboxGameMode::StepLive()
{
    // Startup can tick before the first viewport draw. Do not advance past a pending capture.
    if (ArchiveFrames > 0 && FScreenshotRequest::IsScreenshotRequested())
        return;
    ++LiveStep;
    if (ArchiveFrames > 0 && FilmFrame < ArchiveFrames)
    {
        const FString Next = FString::Printf(TEXT("archive-%d.json"), FilmFrame);
        if (IFileManager::Get().FileExists(*(EvidenceDir() / Next)) && !ConsumeLive(Next))
        {
            UE_LOG(LogTrumanSnapshot, Error, TEXT("TW_ARCHIVE_FAILED frame=%d"), FilmFrame);
            FGenericPlatformMisc::RequestExitWithStatus(false, 1);
            return;
        }
    }
    else if (ArchiveFrames > 0 || LiveStep % 6 == 0)
    {
        const FString Dir = EvidenceDir();
        auto &Files = IFileManager::Get();
        if (ArchiveFrames > 0 || Files.FileExists(*(Dir / TEXT("stop"))))
        {
            GetWorldTimerManager().ClearTimer(LiveTimer);
#if UE_BUILD_SHIPPING
            FGenericPlatformMisc::RequestExit(false);
#else
            FScreenshotRequest::OnScreenshotRequestProcessed().AddLambda([Tick = LiveTick] {
                UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_LIVE_DONE tick=%d"), Tick);
                FGenericPlatformMisc::RequestExit(false);
            });
            FScreenshotRequest::RequestScreenshot(Dir / TEXT("Live.png"),
                FParse::Param(FCommandLine::Get(), TEXT("TWDirector")), false);
#endif
            return;
        }
        const bool bStale = Files.FileExists(*(Dir / TEXT("stale")));
        if (bLiveStale != bStale)
        {
            bLiveStale = bStale;
            UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_LIVE_CONNECTION stale=%d tick=%d"),
                   bStale ? 1 : 0, LiveTick);
            if (GEngine)
            {
                if (bStale)
                    GEngine->AddOnScreenDebugMessage(13401, 86400.f, FColor::Orange,
                                                     TEXT("World offline - showing last snapshot"));
                else
                    GEngine->RemoveOnScreenDebugMessage(13401);
            }
            if (bStale)
                for (auto &Pair : WorldAgents)
                    if (auto *Actor = Pair.Value.Get())
                        Actor->GetSkeletalMeshComponent()->bPauseAnims = true;
        }
        if (!bStale && Files.FileExists(*(Dir / TEXT("live.json"))) && !ConsumeLive())
        {
            UE_LOG(LogTrumanSnapshot, Error, TEXT("TW_LIVE_FAILED reason=invalid_scene"));
            FGenericPlatformMisc::RequestExitWithStatus(false, 1);
            return;
        }
    }
    if (bLiveStale)
        return;
    TickTownDoors();
    if (bFilm && (ArchiveFrames > 0 || LiveStep % 2 == 0) && !FScreenshotRequest::IsScreenshotRequested())
        FScreenshotRequest::RequestScreenshot(EvidenceDir() / FString::Printf(TEXT("Motion%04d.png"), FilmFrame++),
            FParse::Param(FCommandLine::Get(), TEXT("TWDirector")), false);
    for (auto &Pair : WorldAgents)
    {
        auto *Actor = Pair.Value.Get();
        if (!Actor)
        {
            UE_LOG(LogTrumanSnapshot, Error, TEXT("TW_LIVE_FAILED reason=missing_actor id=%s"), *Pair.Key);
            FGenericPlatformMisc::RequestExitWithStatus(false, 1);
            return;
        }
        auto *Motion = CastChecked<UResidentMotion>(Actor->GetSkeletalMeshComponent()->GetAnimInstance());
        const double Drift = (Actor->GetActorLocation() - Motion->Expected).Size();
        if (Drift > 1.0)
            UE_LOG(LogTrumanSnapshot, Error, TEXT("TW_POSITION_DRIFT tick=%d id=%s delta_cm=%.2f"),
                   LiveTick, *Pair.Key, Drift);
        TArray<FResidentPeer, TInlineAllocator<8>> Peers;
        float Turn = 0.f;
        if (!Motion->FacePeer.IsEmpty() && ShareTownSpace(Pair.Key, Motion->FacePeer))
            if (auto *Partner = WorldAgents.FindRef(Motion->FacePeer).Get())
            {
                const FVector ToPartner = Partner->GetActorLocation() - Motion->Expected;
                const bool Anchored = Motion->IsPoseAnchored();
                if (Anchored && Motion->Route.IsEmpty())
                    Turn = SeatedTurn(Actor->GetActorRotation().Yaw, ToPartner);
                else if (!Anchored && Motion->Route.IsEmpty() && ToPartner.SizeSquared2D() > 1)
                    Motion->Facing = ToPartner.Rotation().Yaw - 90;
            }
        Motion->PeerTurn = MotionRate == 0 ? Turn
            : FMath::FInterpTo(Motion->PeerTurn, Turn, MotionRate / 30.f, 7.f);
        for (const auto &Other : WorldAgents)
        {
            if (Motion->Route.IsEmpty())
                break;
            auto *Neighbor = Other.Value.Get();
            if (!Neighbor || Neighbor == Actor)
                continue;
            const FVector Position = Neighbor->GetActorLocation();
            const FVector Relative = Position - Motion->Expected;
            if (Relative.SizeSquared2D() > 140 * 140 || !ShareTownSpace(Pair.Key, Other.Key))
                continue;
            auto *Peer = CastChecked<UResidentMotion>(Neighbor->GetSkeletalMeshComponent()->GetAnimInstance());
            FVector Direction = FVector::ZeroVector;
            if (!Peer->Paused && !Peer->Route.IsEmpty())
                Direction = (Peer->Route.Last() - Position).GetSafeNormal2D();
            // Symmetric approaches to the same landing need one leader before both start dodging.
            if (!Direction.IsNearlyZero() && Motion->Route.Last().Equals(Peer->Route.Last(), .1))
            {
                const FVector Landing = Motion->Route.Last();
                const double Gap = FVector::Dist2D(Motion->Expected, Landing) - FVector::Dist2D(Position, Landing);
                if (Gap < -1 || (FMath::Abs(Gap) <= 1 && Pair.Key < Other.Key))
                    continue;
                if (Relative.SizeSquared2D() < 95 * 95)
                    Direction = (Landing - Motion->Expected).GetSafeNormal2D();
            }
            Peers.Add(FResidentPeer{Position, Direction, Peer->IsStalled()});
        }
        auto *Run = Executions.FindRef(Pair.Key).Get();
        if (!Run || !Run->Step(MotionRate / 30.f, Peers))
        {
            UE_LOG(LogTrumanSnapshot, Error, TEXT("TW_LIVE_FAILED reason=state_tree id=%s"), *Pair.Key);
            FGenericPlatformMisc::RequestExitWithStatus(false, 1);
            return;
        }
        if (bFilm && Motion->HasExpressions && FParse::Param(FCommandLine::Get(), TEXT("TWPortrait")))
        {
            auto *Controller = GetWorld()->GetFirstPlayerController();
            auto *Camera = Controller ? Cast<ACameraActor>(Controller->GetViewTarget()) : nullptr;
            if (Camera)
            {
                const FVector Focus = Actor->GetActorLocation() + FVector(0,0,123);
                const FVector Eye = Focus + FVector(-106,42,16);
                Camera->SetActorLocationAndRotation(Eye, (Focus-Eye).Rotation());
            }
        }
    }
    StepAllTownInteractions(MotionRate / 30.f);
}
