#include "TownExterior.h"
#include "TownFootprints.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Components/VolumetricCloudComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "Json.h"
#include "Materials/MaterialInterface.h"
#include "Misc/AutomationTest.h"
#include "Misc/PackageName.h"
#include "TimerManager.h"

namespace
{
FVector FloorCenter(const FBox &Bounds)
{
    return FVector(Bounds.GetCenter().X, Bounds.GetCenter().Y, Bounds.Min.Z);
}

using FStreet = TPair<FVector, FVector>;

// Keep the 264 cm paved corridor and the plaza free, including at crossing roads.
TArray<FVector> StreetBeds(const TArray<FStreet> &Roads, const TArray<FBox> &Obstacles)
{
    TArray<FVector> Beds;
    for (const auto &Road : Roads)
    {
        const FVector Delta = Road.Value - Road.Key;
        const double Length = Delta.Size();
        if (Length < 360 || Length > 6000)
            continue;
        const FVector Across(-Delta.Y / Length, Delta.X / Length, 0);
        const int32 Count = FMath::FloorToInt((Length - 360) / 132) + 1;
        for (int32 I = 0; I < Count; ++I)
        {
            const FVector Mid = Road.Key + Delta * ((180 + (Length - 360) * (I + .5) / Count) / Length);
            for (int Side : {-1, 1})
            {
                const FVector P = Mid + Across * (Side * 183.);
                if (P.SizeSquared2D() < 300 * 300 ||
                    Obstacles.ContainsByPredicate([&](const FBox &Box) { return Box.IsInsideXY(P); }) ||
                    Roads.ContainsByPredicate([&](const FStreet &Other) {
                        return FVector::DistSquared(P, FMath::ClosestPointOnSegment(P, Other.Key, Other.Value)) < 178 * 178;
                    }) ||
                    Beds.ContainsByPredicate([&](const FVector &Q) { return FVector::DistSquared(P, Q) < 96 * 96; }))
                    continue;
                Beds.Add(P);
                if (Beds.Num() == 64)
                    return Beds;
            }
        }
    }
    return Beds;
}

void PlantStreets(AActor *Owner, UStaticMesh *Flowers, const FJsonObject &Scene, const TArray<FBox> &Obstacles,
                  FTownFootprints &Streets)
{
    // SnapshotScene has validated and built these road segments before the exterior pass.
    auto Point = [](const TArray<TSharedPtr<FJsonValue>> &V) {
        return FVector(V[0]->AsNumber(), V[1]->AsNumber(), 0);
    };
    TArray<FStreet> Roads;
    for (const auto &Entry : Scene.GetArrayField(TEXT("roads")))
    {
        const auto Row = Entry->AsObject();
        const FVector A = Point(Row->GetArrayField(TEXT("start")));
        const FVector B = Point(Row->GetArrayField(TEXT("end")));
        Roads.Emplace(A, B);
    }
    const TArray<FVector> Beds = StreetBeds(Roads, Obstacles);
    auto *Batch = NewObject<UInstancedStaticMeshComponent>(Owner);
    Batch->SetStaticMesh(Flowers);
    Batch->SetCollisionEnabled(ECollisionEnabled::NoCollision);
    Batch->RegisterComponent();
    const FBox Box = Flowers->GetBoundingBox();
    FRandomStream Scatter(1729);
    uint32 Layout = 0;
    for (const FVector &P : Beds)
    {
        // Secondary lanes and entrance paths are not in the snapshot road graph.
        const double Span = Scatter.FRandRange(44.f, 62.f);
        const double Scale = Span / Box.GetSize().Size2D();
        const FRotator Facing(0, Scatter.FRandRange(0.f, 360.f), 0);
        if (Streets.OnPaving(P))
            continue;
        Streets.Obstacles.Add(FBox::BuildAABB(P, FVector(Span * .5)));
        Batch->AddInstance(FTransform(Facing, P - Facing.RotateVector(FloorCenter(Box)) * Scale, FVector(Scale)), true);
        Layout = HashCombine(Layout, GetTypeHash(P));
    }
    UE_LOG(LogTemp, Display, TEXT("TW_PCG_STREETS roads=%d beds=%d layout=%08x"), Roads.Num(), Batch->GetInstanceCount(), Layout);
}

void AnimateHarbor(AStaticMeshActor *Actor, double Phase, bool Gull)
{
    if (!Actor)
        return;
    const FVector Start = Actor->GetActorLocation();
    const FRotator Rotation = Actor->GetActorRotation();
    FTimerHandle Handle;
    Actor->GetWorld()->GetTimerManager().SetTimer(Handle, FTimerDelegate::CreateWeakLambda(
        Actor, [Actor, Start, Rotation, Phase, Gull]() {
            const double T = Actor->GetWorld()->GetTimeSeconds();
            if (Gull)
            {
                const double Angle = T * .42 + Phase;
                const double X = FMath::Cos(Angle), Y = FMath::Sin(Angle);
                const FVector Offset(710 * X, 290 * Y, 46 * FMath::Sin(2 * Angle));
                FRotator Heading = FVector(-710 * Y, 290 * X, 92 * FMath::Cos(2 * Angle)).Rotation();
                Heading.Roll = -17 + 7 * Y;
                Actor->SetActorLocationAndRotation(Start + Offset, Heading);
            }
            else
            {
                const double Wave = 1.15 * T;
                const double Lift = 2.4 * FMath::Sin(Wave) + 1.6 * FMath::Sin(Wave * 1.7 + Phase);
                const FRotator Rock(1.6 * FMath::Cos(Wave + Phase), 0., 2.2 * FMath::Sin(Wave + Phase));
                Actor->SetActorLocationAndRotation(Start + FVector(0, 0, Lift), Rotation + Rock);
            }
        }), 1.f / 30, true);
}

void Spray(AStaticMeshActor *Fountain, UStaticMesh *Sphere, UMaterialInterface *Water)
{
    const FBox Bounds = Fountain->GetComponentsBoundingBox(true);
    const FVector Base = FloorCenter(Bounds);
    const double Radius = FMath::Min(Bounds.GetExtent().X, Bounds.GetExtent().Y);
    const double Height = Bounds.GetSize().Z;
    auto *Drops = NewObject<UInstancedStaticMeshComponent>(Fountain);
    Drops->SetStaticMesh(Sphere);
    Drops->SetMaterial(0, Water);
    Drops->SetCollisionEnabled(ECollisionEnabled::NoCollision);
    Drops->SetCastShadow(false);
    Drops->RegisterComponent();
    constexpr int Count = 72;
    for (int I = 0; I < Count; ++I)
        Drops->AddInstance(FTransform(FRotator::ZeroRotator, Base, FVector::ZeroVector));
    FTimerHandle Handle;
    Fountain->GetWorld()->GetTimerManager().SetTimer(Handle, FTimerDelegate::CreateWeakLambda(
        Drops, [Drops, Base, Radius, Height]() {
            const double Time = Drops->GetWorld()->GetTimeSeconds();
            for (int I = 0; I < Count; ++I)
            {
                const double Angle = (I % 6) * PI / 3;
                const double T = FMath::Frac(Time * 1.35 + (I / 6) / 12.);
                const FVector Axis(FMath::Cos(Angle), FMath::Sin(Angle), 0);
                const FVector Pos = Base + Axis * (Radius * (.08 + .73 * T))
                    + FVector(0, 0, Height * (.87 + T * (.62 - 1.28 * T)));
                const FVector Velocity = Axis * (.73 * Radius) + FVector(0, 0, Height * (.62 - 2.56 * T));
                const FTransform Drop(Velocity.Rotation(), Pos, FVector(.095, .037, .037));
                Drops->UpdateInstanceTransform(I, Drop, true, I == Count - 1);
            }
        }), 1.f / 30, true);
}
}

void SetTownWeather(AActor *Sun, bool Overcast, bool Raining)
{
    if (Raining)
        Sun->Tags.AddUnique(TEXT("TownRain"));
    else
        Sun->Tags.Remove(TEXT("TownRain"));
    if (auto *Clouds = Sun->FindComponentByClass<UVolumetricCloudComponent>())
    {
        Clouds->SetLayerBottomAltitude(Overcast ? 1.1f : 3.f);
        Clouds->SetLayerHeight(Raining ? 8.f : Overcast ? 6.f : 2.2f);
    }
}

void InitTownWeather(AActor *Sun, TArray<FVector> &LightAnchors, const TSharedPtr<FJsonObject> &Scene,
                     FTownFootprints &Streets)
{
    // Some cooked builds omit the engine's optional default cloud material.
    const bool HasClouds = FPackageName::DoesPackageExist(
        TEXT("/Engine/EngineSky/VolumetricClouds/m_SimpleVolumetricCloud_Inst"));
    if (HasClouds)
    {
        auto *Clouds = NewObject<UVolumetricCloudComponent>(Sun);
        Clouds->SetMobility(EComponentMobility::Movable);
        Clouds->SetViewSampleCountScale(.45f);
        Clouds->SetShadowViewSampleCountScale(.25f);
        Clouds->SetReflectionViewSampleCountScale(.25f);
        Clouds->RegisterComponent();
    }
    TSet<FString> Foliage, Facades;
    auto Collect = [](const TSharedPtr<FJsonObject> &Row, const TCHAR *Key, TSet<FString> &Paths) {
        FString Path;
        if (Row && Row->TryGetStringField(Key, Path))
            Paths.Add(Path);
    };
    const TSharedPtr<FJsonObject> *Props;
    if (Scene->TryGetObjectField(TEXT("street_props"), Props))
        for (auto Key : {TEXT("oak"), TEXT("pine"), TEXT("blossom"), TEXT("dunegrass")})
            Collect(*Props, Key, Foliage);
    Collect(Scene, TEXT("oak_mesh"), Foliage);
    if (Scene->TryGetObjectField(TEXT("demo_assets"), Props))
        Collect(*Props, TEXT("G01"), Foliage);
    const TArray<TSharedPtr<FJsonValue>> *Lots;
    if (Scene->TryGetArrayField(TEXT("backlots"), Lots))
        for (const auto &Lot : *Lots)
            Collect(Lot->AsObject(), TEXT("mesh"), Facades);
    for (const auto &Item : Scene->GetArrayField(TEXT("items")))
    {
        const auto Row = Item->AsObject();
        if (Row->GetStringField(TEXT("kind")) == TEXT("place") &&
            Row->GetStringField(TEXT("asset")) != TEXT("civic.clock"))
            Collect(Row, TEXT("mesh"), Facades);
    }
    struct FStem
    {
        TWeakObjectPtr<AStaticMeshActor> Tree;
        FVector Root, Offset;
        FQuat Rest;
        double Phase, Amplitude;
    };
    TArray<FStem> Stems;
    TArray<FBox> Obstacles;
    UStaticMesh *Flowers = nullptr;
    FString FlowerPath;
    if (Scene->TryGetObjectField(TEXT("demo_assets"), Props))
        (*Props)->TryGetStringField(TEXT("G03"), FlowerPath);
    const int32 Before = LightAnchors.Num();
    for (TActorIterator<AStaticMeshActor> It(Sun->GetWorld()); It; ++It)
    {
        UStaticMesh *Mesh = It->GetStaticMeshComponent()->GetStaticMesh();
        if (!Mesh)
            continue;
        const FString Path = Mesh->GetPathName();
        if (Path == FlowerPath)
            Flowers = Mesh;
        const FBox Bounds = It->GetComponentsBoundingBox(true);
        if (Bounds.IsValid && Bounds.Max.Z > 5 && Bounds.Min.Z < 40)
        {
            Obstacles.Add(Bounds.ExpandBy(42.));
            if (Facades.Contains(Path))
            {
                const FVector Front = Bounds.GetCenter() + It->GetActorForwardVector() * (Bounds.GetExtent().X + 60);
                Obstacles.Add(FBox::BuildAABB(Front, FVector(155, 145, 1)));
            }
        }
        if (Foliage.Contains(Path))
        {
            if (!ensure(Bounds.IsValid && Bounds.GetSize().Z > 0))
                continue;
            const FVector Root = FloorCenter(Bounds);
            Stems.Add(FStem{*It, Root, It->GetActorLocation() - Root, It->GetActorQuat(),
                            Root.X * .004 + Root.Y * .0015, Bounds.GetSize().Z < 80 ? .085 : .022});
        }
        else if (Facades.Contains(Path))
        {
            if (!ensure(Bounds.IsValid && Bounds.GetSize().Z > 0))
                continue;
            const FVector Extent = Bounds.GetExtent();
            const FVector Front = It->GetActorForwardVector();
            const double Depth = FMath::Abs(Front.X) * Extent.X + FMath::Abs(Front.Y) * Extent.Y;
            LightAnchors.Add(FloorCenter(Bounds) + Front * (Depth + 34)
                + It->GetActorRightVector() * Extent.Y * .38 + FVector(0, 0, Extent.Z * .78));
        }
    }
    if (Flowers)
        PlantStreets(Sun, Flowers, *Scene, Obstacles, Streets);
    UE_LOG(LogTemp, Display, TEXT("TW_WEATHER trees=%d windows=%d clouds=%d"),
           Stems.Num(), LightAnchors.Num() - Before, HasClouds);
    if (Stems.IsEmpty())
        return;
    FTimerHandle Handle;
    Sun->GetWorld()->GetTimerManager().SetTimer(Handle, FTimerDelegate::CreateWeakLambda(
        Sun, [Sun, Stems = MoveTemp(Stems), Wind = 1.]() mutable {
            const double T = Sun->GetWorld()->GetTimeSeconds();
            Wind += ((Sun->ActorHasTag(TEXT("TownRain")) ? 2.2 : 1.) - Wind) * .08;
            for (const auto &Stem : Stems)
                if (auto *Tree = Stem.Tree.Get())
                {
                    const double Gust = FMath::Sin(T * 1.6 + Stem.Phase)
                        + .28 * FMath::Sin(T * 3.4 + Stem.Phase * 1.7);
                    const FQuat Tilt(FVector::RightVector, Wind * Gust * Stem.Amplitude);
                    Tree->SetActorLocationAndRotation(Stem.Root + Tilt.RotateVector(Stem.Offset), Tilt * Stem.Rest);
                }
        }), 1.f / 20, true);
}

bool FRearStreet::Plan(const TSet<FVector> &Junctions, const TArray<double> &Frontages)
{
    if (Junctions.IsEmpty() || Frontages.IsEmpty())
        return false;
    Start = End = Frontages[0];
    for (double Y : Frontages)
    {
        Start = FMath::Min(Start, Y);
        End = FMath::Max(End, Y);
    }
    const double Center = (Start + End) * .5;
    Junction = *Junctions.CreateConstIterator();
    for (const FVector &Node : Junctions)
    {
        const double Distance = FMath::Abs(Node.Y - Center);
        const double Best = FMath::Abs(Junction.Y - Center);
        if (Node.X > Junction.X || (Node.X == Junction.X &&
            (Distance < Best || (Distance == Best && Node.Y < Junction.Y))))
            Junction = Node;
    }
    X = Junction.X + 400;
    Start = FMath::Min(Start - 200, Junction.Y - 60);
    End = FMath::Max(End + 200, Junction.Y + 60);
    return true;
}

#if WITH_DEV_AUTOMATION_TESTS
IMPLEMENT_SIMPLE_AUTOMATION_TEST(FStreetBedTest, "TrumanWorld.Streets",
    EAutomationTestFlags::ClientContext | EAutomationTestFlags::EngineFilter)

bool FStreetBedTest::RunTest(const FString &Parameters)
{
    TArray<FStreet> Roads = {{FVector(300, 0, 0), FVector(700, 0, 0)}};
    const auto Beds = StreetBeds(Roads, {});
    TestEqual(TEXT("Both verges"), Beds.Num(), 2);
    TestTrue(TEXT("Stable layout"), Beds == StreetBeds(Roads, {}));
    const FBox Door = FBox::BuildAABB(FVector(500, 183, 0), FVector(45));
    TestEqual(TEXT("Clear doorway"), StreetBeds(Roads, {Door}).Num(), 1);
    Roads.Emplace(FVector(500, -100, 0), FVector(500, 100, 0));
    TestTrue(TEXT("Clear crossing and short lanes"), StreetBeds(Roads, {}).IsEmpty());
    FRearStreet Lane;
    TestFalse(TEXT("No backlots"), Lane.Plan({FVector::ZeroVector}, {}));
    TestTrue(TEXT("Connect lots"), Lane.Plan({FVector(410, 700, 0), FVector(410, -200, 0)}, {-500, 100}));
    TestEqual(TEXT("Nearest eastern junction"), Lane.Junction.Y, -200.);
    TestEqual(TEXT("Facade setback follows road"), Lane.LotCenter(300), 1062.);
    TestEqual(TEXT("Paving spans the block"), Lane.End - Lane.Start, 1000.);
    return true;
}
#endif

bool FTownExterior::Load(const TSharedPtr<FJsonObject> &Scene)
{
    if (!Scene->HasField(TEXT("demo_assets")))
        return true;
    const TSharedPtr<FJsonObject> *Paths;
    if (!Scene->TryGetObjectField(TEXT("demo_assets"), Paths))
        return false;
    for (const auto &Pair : (*Paths)->Values)
    {
        const FString Key(Pair.Key);
        if (!Key.StartsWith(TEXT("A")) && !Key.StartsWith(TEXT("B")) && !Key.StartsWith(TEXT("G")) &&
            Key != TEXT("chair"))
            continue;
        FString Path;
        if (!Pair.Value->TryGetString(Path) || !Path.StartsWith(TEXT("/Game/Generated/Automation/LOD/Classic_"))
            || Path.Contains(TEXT("..")))
            return false;
        auto *Mesh = LoadObject<UStaticMesh>(nullptr, *Path);
        if (!Mesh || !(Mesh->GetBoundingBox().GetSize().GetMin() > 0))
            return false;
        Meshes.Add(Key, Mesh);
    }
    UE_LOG(LogTemp, Display, TEXT("TW_EXTERIOR_READY count=%d"), Meshes.Num());
    return true;
}

AStaticMeshActor *FTownExterior::Place(const TCHAR *Id, FVector Base, double Height, float Yaw, double MaxSpan)
{
    auto *Actor = Movable(Id, Base, Height, Yaw, MaxSpan);
    if (Actor && Base.Z >= -3 && Base.Z <= 5)
        Streets.Obstacles.Add(FCString::Strcmp(Id, TEXT("G01")) == 0
            ? FBox::BuildAABB(Base, FVector(29))
            : Actor->GetComponentsBoundingBox(true));
    return Actor;
}

AStaticMeshActor *FTownExterior::Movable(const TCHAR *Id, FVector Base, double Height, float Yaw, double MaxSpan)
{
    auto *Mesh = Meshes.FindRef(Id);
    if (!Mesh)
        return nullptr;
    const FBox Box = Mesh->GetBoundingBox();
    const FVector Size = Box.GetSize();
    const double Scale = FMath::Min(Height / Size.Z, MaxSpan / FMath::Max(Size.X, Size.Y));
    auto *Actor = Spawn(Mesh, Base - FRotator(0, Yaw, 0).RotateVector(FloorCenter(Box)) * Scale, Yaw);
    Actor->SetActorScale3D(FVector(Scale));
    return Actor;
}

bool FTownExterior::Module(const TCHAR *Id, FVector Base, FVector Dimensions, float Yaw)
{
    auto *Mesh = Meshes.FindRef(Id);
    if (!Mesh)
        return false;
    const FBox Box = Mesh->GetBoundingBox();
    if (Box.GetSize().Y > Box.GetSize().X)
    {
        Swap(Dimensions.X, Dimensions.Y);
        Yaw += 90;
    }
    const FVector Scale = Dimensions / Box.GetSize();
    const FVector Pivot = FRotator(0, Yaw, 0).RotateVector(FloorCenter(Box) * Scale);
    auto *Actor = Spawn(Mesh, Base - Pivot, Yaw);
    Actor->SetActorScale3D(Scale);
    if (Base.Z >= 0)
        Streets.Obstacles.Add(Actor->GetComponentsBoundingBox(true));
    return true;
}

void FTownExterior::Dress(UStaticMesh *Sphere, UMaterialInterface *Water, bool DynamicLots)
{
    if (Meshes.IsEmpty())
        return;
    Place(TEXT("A08"), {1788, -1890, -1}, 575, 225, 245);
    AnimateHarbor(Place(TEXT("A06"), {182, 2730, -122}, 130, 28, 316), .4, false);
    AnimateHarbor(Place(TEXT("A07"), {1350, -3090, -133}, 465, 138, 530), 2.1, false);
    if (auto *Fountain = Place(TEXT("B01"), {-112, 0, 1}, 146, 180, 185))
        Spray(Fountain, Sphere, Water);
    Place(TEXT("B04"), {-785, 328, 0}, 240, 0, 195);
    Place(TEXT("B05"), {-282, 216, 0}, 177, 180, 118);
    Place(TEXT("B06"), {-351, -310, 0}, 193, 171, 85);
    Place(TEXT("B08"), {-795, -741, 0}, 232, 0, 181);
    if (!DynamicLots)
        Place(TEXT("B09"), {727, 191, 0}, 206, 190, 192);
    for (int Side : {-1, 1})
    {
        Place(TEXT("B07"), {145, Side * 447., 0}, 73, 180, 44);
        if (!DynamicLots || Side < 0)
            Place(TEXT("B10"), {-271, Side * 415., 0}, 82, 170, 138);
        Place(TEXT("G01"), {-1250, Side * 1920., -3}, 365, 22 * Side, 205);
        Place(TEXT("G01"), {842, Side * 1910., -3}, 307, 57 * Side, 170);
        Module(TEXT("G02"), {-1255, Side * 631., 0}, {290, 53, 87}, 90);
        Place(TEXT("G03"), {-1010, Side * 496., 0}, 62, 93 * Side, 104);
        AnimateHarbor(Place(TEXT("G04"), {165, Side * 2710., 376}, 67, 0, 113), Side * 1.6, true);
    }
}
