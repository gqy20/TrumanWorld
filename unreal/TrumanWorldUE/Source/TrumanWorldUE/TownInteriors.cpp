#include "SandboxGameMode.h"
#include "ResidentMotion.h"
#include "Components/SkeletalMeshComponent.h"
#include "Camera/CameraActor.h"
#include "Camera/CameraComponent.h"
#include "Components/InputComponent.h"
#include "Components/PointLightComponent.h"
#include "Components/StaticMeshComponent.h"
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

// Keep one cutaway resident. The actor owns all furniture, query colliders and lights.
struct FTownInteriors
{
    TWeakObjectPtr<ACameraActor> Camera;
    FTransform Outside;
    float Fov = 0;
    TMap<FString, FVector> Centers;
    TMap<FString, FString> LocationIds;
    TMap<FString, FString> Paths;
    TSet<FString> Closed;
    TWeakObjectPtr<AActor> Room;
    TWeakObjectPtr<USceneComponent> Hinge;
    TWeakObjectPtr<UStaticMeshComponent> WindowCup;
    FTransform CupRest;
    TWeakObjectPtr<UResidentMotion> Drinker;
    TArray<TWeakObjectPtr<AActor>> Hidden;
    TMap<FString, FTransform> Slots;
    TArray<FBox> OutsideBarriers;
    int32 OutsideSeats = 0;
    FString Active;
};

bool ASandboxGameMode::InitInteriors(const TSharedPtr<FJsonObject> &Scene, ACameraActor *Camera)
{
    Interiors = MakeShared<FTownInteriors>();
    auto &State = *Interiors;
    State.Camera = Camera;
    const TMap<FString, FString> Views = {{TEXT("home.row"), TEXT("Home")},
        {TEXT("home.central"), TEXT("Flat")}, {TEXT("cafe.corner"), TEXT("Cafe")},
        {TEXT("office.midrise"), TEXT("Office")}};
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
        State.LocationIds.Add(*View, Item->GetStringField(TEXT("id")));
    }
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
        Bind(EKeys::E, [this] { SetInteriorDoor(Interiors->Closed.Contains(Interiors->Active)); });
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
    if (!Interiors || !Interiors->Room.IsValid())
        return;
    const FString &Location = Interiors->LocationIds.FindChecked(Interiors->Active);
    const bool Powered = !BlackoutLocationIds.Contains(Location);
    TInlineComponentArray<UPointLightComponent *> Lights;
    Interiors->Room->GetComponents(Lights);
    for (auto *Light : Lights)
        Light->SetVisibility(Powered);
    UE_LOG(LogTownInteriors, Display, TEXT("TW_INTERIOR_POWER view=%s powered=%d lights=%d"),
           *Interiors->Active, Powered, Lights.Num());
}

bool ASandboxGameMode::InteriorSlot(const FString &Slot, FVector &Position, float &Yaw) const
{
    const auto *Placement = Interiors ? Interiors->Slots.Find(Slot) : nullptr;
    if (!Placement)
        return false;
    Position = Placement->GetLocation();
    Yaw = Placement->Rotator().Yaw;
    return true;
}

void ASandboxGameMode::SetInteriorDoor(bool Open)
{
    if (!Interiors || !Interiors->Hinge.IsValid())
        return;
    auto &S = *Interiors;
    const bool WasClosed = S.Closed.Contains(S.Active);
    if (Open != WasClosed)
        return;
    // The doorway is the last obstacle, independent of the animated leaf's angle.
    if (Open)
    {
        S.Closed.Remove(S.Active);
        Footprints.Pop();
    }
    else
    {
        S.Closed.Add(S.Active);
        const FVector P = S.Hinge->GetComponentLocation() + FVector(0, 64, 0);
        Footprints.Add(FBox::BuildAABB({P.X, P.Y, 0}, {36, 96, 1}));
    }
    UE_LOG(LogTownInteriors, Display, TEXT("TW_DOOR view=%s open=%d"), *S.Active, Open);
}

void ASandboxGameMode::UpdateCafeCup(USkeletalMeshComponent *Mesh, float Progress)
{
    if (!Interiors)
        return;
    auto &Room = *Interiors;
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
    const float Edge = FMath::Min(Progress, 1.f - Progress);
    Motion->UpperWeight = FMath::SmoothStep(0.f, .07f, Edge);
    const bool Held = Motion->CupLift > 0;
    Motion->CupLift = FMath::SmoothStep(.08f, .16f, Edge);
    if (Held != (Motion->CupLift > 0))
        UE_LOG(LogTownInteriors, Display, TEXT("TW_CUP state=%s"),
               Motion->CupLift > 0 ? TEXT("lift") : TEXT("placed"));
    const float Sips = FMath::Clamp((Progress - .16f) / .68f, 0.f, 1.f) * 3.f;
    Motion->UpperTime = FMath::Frac(Sips) * Motion->Upper->GetPlayLength();
}

bool ASandboxGameMode::ShowInterior(const FString &View)
{
    if (!Interiors || !Interiors->Camera.IsValid())
        return false;
    auto &S = *Interiors;
    if (S.Active == View)
        return true;
    if (!View.IsEmpty() && !S.Centers.Contains(View))
        return false;
    auto *Camera = S.Camera.Get();
    if (S.Room.IsValid())
    {
        UpdateCafeCup(nullptr, 1.f);
        S.WindowCup.Reset();
        S.Room->Destroy();
        S.Slots.Reset();
        for (const auto &Actor : S.Hidden)
            if (Actor.IsValid())
                Actor->SetActorHiddenInGame(false);
        S.Hidden.Reset();
        Footprints = MoveTemp(S.OutsideBarriers);
        Chairs.SetNum(S.OutsideSeats);
        Camera->SetActorTransform(S.Outside);
        Camera->GetCameraComponent()->SetFieldOfView(S.Fov);
    }
    S.Active = View;
    if (View.IsEmpty())
        return true;
    S.Outside = Camera->GetActorTransform();
    S.Fov = Camera->GetCameraComponent()->FieldOfView;
    S.OutsideBarriers = Footprints;
    S.OutsideSeats = Chairs.Num();
    const FVector Center = S.Centers.FindChecked(View);
    const FBox Floor = FBox::BuildAABB(Center, FVector(285, 440, 20));
    Footprints.RemoveAll([&](const FBox &B) { return B.IntersectXY(Floor); });
    const FBox Sight(Center - FVector(700, 465, 10), Center + FVector(310, 465, 650));
    for (TActorIterator<AStaticMeshActor> It(GetWorld()); It; ++It)
        if (!It->IsHidden() && It->GetComponentsBoundingBox(true).Intersect(Sight))
        {
            S.Hidden.Add(*It);
            It->SetActorHiddenInGame(true);
        }

    auto *Room = GetWorld()->SpawnActor<AActor>();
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
    auto Shape = [&](FVector P, FVector Size, const TCHAR *Color, bool Block = false,
                     const TCHAR *Key = nullptr, float Yaw = 180.f, bool Disc = false) {
        auto *Mesh = Disc ? Round : Cube;
        bool Textured = false;
        if (const auto *Path = Key ? S.Paths.Find(Key) : nullptr)
        {
            Mesh = LoadObject<UStaticMesh>(nullptr, **Path);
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
            auto *Mat = LoadObject<UMaterialInterface>(nullptr, *FString::Printf(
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
        if (Block)
        {
            const FVector Half = Facing.RotateVector(Size / 2).GetAbs();
            Footprints.Add(FBox::BuildAABB({Center.X + P.X, Center.Y + P.Y, 0},
                                          {Half.X + 32, Half.Y + 32, 1}));
        }
        return Part;
    };
    auto Slot = [&](const TCHAR *Name, double X, double Y, float Yaw, bool Seat = false) {
        const FVector Position = Center + FVector(X, Y, 0);
        S.Slots.Add(Name, FTransform(FRotator(0, Yaw, 0), Position));
        if (Seat)
            Chairs.Add(Position);
        UE_LOG(LogTownInteriors, Display, TEXT("TW_INTERIOR_SLOT view=%s id=%s pos=%s"),
               *View, Name, *Position.ToString());
    };
    const bool Cafe = View == TEXT("Cafe"), Office = View == TEXT("Office"), Flat = View == TEXT("Flat");
    const TCHAR *Trim = Cafe ? TEXT("Pine") : Office ? TEXT("Slate") : Flat ? TEXT("Clay") : TEXT("Lagoon");
    // The camera faces the open side of a shallow, roofless dollhouse.
    Shape({0,0,-8}, {580,890,14}, TEXT("Bean"));
    for (int I = 0; I < 20; ++I)
        Shape({-275.5+I*29,0,-1}, {28,886,2}, I % 3 == 0 ? TEXT("Paver") : TEXT("Sand"));
    Shape({285,0,137}, {12,890,274}, TEXT("Paper"), true);
    Shape({276,0,52}, {8,878,104}, Trim);
    for (double Z : {8., 105., 273.})
        Shape({270,0,Z}, {12,886,8}, TEXT("Oak"));
    for (double Side : {-1., 1.})
    {
        Shape({0,439*Side,49}, {570,12,98}, Trim, true);
        Shape({0,439*Side,99}, {578,16,6}, TEXT("Oak"));
        Shape({-285,252*Side,22}, {10,376,44}, Trim, true);
        Shape({-285,252*Side,46}, {15,376,6}, TEXT("Oak"));
        Shape({-285,69*Side,108}, {15,10,216}, TEXT("Oak"));
        const double Y = Side * 258;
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
    for (double Y : {-244.,0.,244.})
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
    RefreshInteriorLights();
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
        if (S.Paths.Contains(Key))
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
        if (S.Paths.Contains(Key))
            Shape({X,Y,38}, {74,Width,76}, TEXT("Oak"), true, Key);
        else
        {
            Shape({X,Y,73}, {74,Width,6}, TEXT("Oak"), true);
            for (double Side : {-1.,1.})
                Shape({X,Y+Side*(Width/2-10),35}, {48,8,70}, Trim);
        }
    };
    if (Cafe)
    {
        Shape({90,198,50}, {82,356,100}, Trim, true, TEXT("E01"));
        Shape({90,198,103}, {88,362,6}, TEXT("Sand"));
        Shape({90,308,132}, {60,78,52}, TEXT("Slate"), false, TEXT("coffee_machine"),0);
        Shape({90,238,127}, {32,33,42}, TEXT("Bean"), false, TEXT("E04"));
        Shape({90,157,140}, {52,94,68}, TEXT("Sky"), false, TEXT("E02"));
        Shape({90,157,184}, {44,60,20}, TEXT("Clay"), false, TEXT("E08"));
        Shape({90,78,125}, {34,32,38}, TEXT("Slate"), false, TEXT("E03"));
        Shape({245,-50,193}, {46,98,118}, Trim, false, TEXT("E06"));
        Shape({242,160,71}, {60,113,142}, TEXT("Oak"), true);
        Shape({242,160,161}, {48,95,38}, TEXT("Brass"), false, TEXT("E05"));
        Shape({213,-224,46}, {93,320,92}, Trim, true, TEXT("E09"));
        Rug(42,-218,249,362,TEXT("Clay"));
        for (int I = 0; I < 2; ++I)
        {
            const double Y = I ? -126 : -314;
            Table(79, Y, 102, TEXT("D12"));
            Chair(I ? 0 : 7,Y,TEXT("chair"),I ? TEXT("chair") : TEXT("window"),0);
            auto *Cup = Shape({I ? 68. : 48., Y + (I ? 0. : 14.), 82}, {9,9,12},
                              TEXT("Paper"), false, TEXT("cup"), 180, true);
            if (I == 0 && Cup)
            {
                Cup->SetMobility(EComponentMobility::Movable);
                S.WindowCup = Cup;
                S.CupRest = Cup->GetComponentTransform();
            }
            Shape({85,Y+25,84}, {28,35,16}, TEXT("Clay"), false, TEXT("E08"));
            Shape({204,Y,279}, {147,5,5}, TEXT("Oak"));
            Shape({135,Y,252}, {39,39,50}, TEXT("Brass"), false, TEXT("E07"), 180, true);
        }
        Slot(TEXT("service"), 174, 51, 180);
        Slot(TEXT("queue"), -23, 51, 0);
        Slot(TEXT("queue2"), -126, 52, 0);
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
        Shape({265,0,193}, {10,146,91}, TEXT("Oak"));
        Shape({258,0,193}, {5,138,83}, TEXT("Sand"));
        for (int I = 0; I < 5; ++I)
            Shape({254,-50.+25*I,185.+(I%2)*19}, {4,20,27}, I == 2 ? TEXT("Marigold") : TEXT("Paper"));
        Shape({228,0,42}, {76,130,84}, TEXT("Oak"), true);
        Shape({228,0,108}, {55,89,48}, TEXT("Paper"), false, TEXT("F06"));
        Slot(TEXT("phone"), 117, -127, 180);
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
        Slot(TEXT("sofa"), -26, -159, 180, true);
        Slot(TEXT("kitchen"), 135, 345, 0);
        Slot(TEXT("bed"), 39, -285, 0);
        if (Flat)
            Slot(TEXT("table"), -42, 233, 0);
    }
    Shape({-164,147,43}, {64,64,86}, TEXT("Pine"), false, TEXT("plant"), 180, true);
    for (const auto &Mark : S.Slots)
        if (Footprints.ContainsByPredicate([&](const FBox &B) { return B.IsInsideXY(Mark.Value.GetLocation()); }))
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
        ShowInterior(TEXT(""));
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
    Hinge->SetRelativeRotation(FRotator(0, S.Closed.Contains(View) ? 0 : 90, 0));
    if (S.Closed.Remove(View))
        SetInteriorDoor(false);
    FTimerHandle Handle;
    GetWorldTimerManager().SetTimer(Handle, FTimerDelegate::CreateWeakLambda(Hinge, [this,Hinge] {
        const double Target = Interiors->Closed.Contains(Interiors->Active) ? 0 : 90;
        const double Angle = FMath::FixedTurn(Hinge->GetRelativeRotation().Yaw, Target, 6.);
        Hinge->SetRelativeRotation(FRotator(0, Angle, 0));
    }), 1.f/30.f, true);
    const FVector Eye = Center + FVector(-890,-98,745);
    Camera->SetActorLocationAndRotation(Eye, (Center + FVector(0,0,63) - Eye).Rotation());
    Camera->GetCameraComponent()->SetFieldOfView(69.f);
    UE_LOG(LogTownInteriors, Display, TEXT("TW_INTERIOR_READY view=%s slots=%d props=%d"),
           *View, S.Slots.Num(), Loaded);
    return true;
}
