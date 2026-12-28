#include "Misc/AutomationTest.h"
#include "../ResidentMotion.h"
#include "../StreetNavigation.h"
#include "../TownFootprints.h"
#include "Animation/AnimSequence.h"
#include "Animation/AnimSingleNodeInstance.h"
#include "Animation/SkeletalMeshActor.h"
#include "Components/SkeletalMeshComponent.h"
#include "Engine/Engine.h"
#include "Engine/StaticMeshActor.h"
#include "Components/StaticMeshComponent.h"
#include "PhysicsEngine/BodySetup.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerController.h"

#if WITH_DEV_AUTOMATION_TESTS
IMPLEMENT_SIMPLE_AUTOMATION_TEST(FSandboxTest, "TrumanWorld.Sandbox",
    EAutomationTestFlags::ClientContext | EAutomationTestFlags::EngineFilter)

bool FSandboxTest::RunTest(const FString& Parameters)
{
    TestTrue(TEXT("Seated gaze left"), SeatedTurn(0, FVector(100,0,0)) < -.8f);
    TestTrue(TEXT("Seated gaze wraps yaw"), SeatedTurn(90, FVector(0,-100,0)) > .8f);
    TestEqual(TEXT("No neck flip behind seat"), SeatedTurn(0, FVector(0,-100,0)), 0.f);
    TestEqual(TEXT("Ignore distant peer"), SeatedTurn(0, FVector(400,0,0)), 0.f);
    TArray<FVector> Route;
    const FVector Start(-100,0,0), Goal(100,0,0);
    const TArray<FBox> Table = {FBox::BuildAABB(FVector::ZeroVector, FVector(40,40,1))};
    TestTrue(TEXT("Direct path"), ResidentRoute(Start, Goal, {}, Route));
    TestEqual(TEXT("Direct segment"), Route.Num(), 1);
    TestTrue(TEXT("Walk around table"), ResidentRoute(Start, Goal, Table, Route));
    TestEqual(TEXT("Two turns"), Route.Num(), 3);
    FVector P = Start;
    while (!Route.IsEmpty())
    {
        FVector Q = Route.Pop();
        TestFalse(TEXT("No segment clips table"), FMath::LineBoxIntersection(Table[0], P, Q, Q-P));
        P = Q;
    }
    TestTrue(TEXT("Reached target"), P.Equals(Goal));
    TestFalse(TEXT("Blocked goal"), ResidentRoute(Start, FVector::ZeroVector, Table, Route));
    TestTrue(TEXT("Identify blocked destination"), DescribeRouteFailure(Start, FVector::ZeroVector, Table)
        .Contains(TEXT("reason=goal_obstructed bounds_min=")));
    TestTrue(TEXT("Identify blocked origin"), DescribeRouteFailure(FVector::ZeroVector, Goal, Table)
        .Contains(TEXT("reason=start_obstructed")));
    TArray<FVector> StreetPath;
    const FVector Interrupted(1155.473, 1107.437, .138), Plaza(0, 70, 0);
    const TArray<FBox> Facade = {FBox(FVector(646, 785.92, -1), FVector(1160.987, 1450.08, 1))};
    TestTrue(TEXT("Retarget after Office exit"), ResidentStreetRoute(Interrupted, Plaza, Facade, StreetPath));
    TestTrue(TEXT("Exit on nearest edge"), StreetPath.Num() >= 3 && StreetPath.Last().Equals(FVector(1161.987,1107.437,.138), .001));
    while (StreetPath.Num() > 1)
    {
        FVector A = StreetPath.Pop(), B = StreetPath.Last();
        A.Z = B.Z = 0;
        TestFalse(TEXT("Stay outside facade"), FMath::LineBoxIntersection(Facade[0], A, B, B-A));
    }
    TestFalse(TEXT("Reject obstructed street goal"), ResidentStreetRoute(Plaza, Interrupted, Facade, StreetPath));
    TestTrue(TEXT("Allow final porch crossing"), ResidentStreetRoute(Plaza, Interrupted, Facade, StreetPath, true)
        && StreetPath.Num() >= 3 && StreetPath[0].Equals(Interrupted));
    TestTrue(TEXT("No stale path"), Route.IsEmpty());
    TArray<FResidentPeer> Peers = {{FVector(67,0,0), FVector::ForwardVector}};
    TestTrue(TEXT("Queue behind leader"), ResidentStep(FVector::ZeroVector, Goal, 5, Peers, {}).IsNearlyZero());
    Peers[0].Stalled = true;
    TestTrue(TEXT("Pass a stalled leader on open pavement"), ResidentStep(FVector::ZeroVector, Goal, 5, Peers, {}).Y > 0);
    Peers[0].Stalled = false;
    Peers[0].Direction = -FVector::ForwardVector;
    TestTrue(TEXT("Pass on the right"), ResidentStep(FVector::ZeroVector, Goal, 5, Peers, {}).Y > 0);
    FTownFootprints Pavement;
    Pavement.Pave(FVector::ZeroVector, FVector(400, 36, 2));
    FStreetNavigation Street;
    TestTrue(TEXT("Single file pavement"), Street.Build(Pavement, {}));
    TestTrue(TEXT("No long step across grass"), ResidentStep(FVector::ZeroVector, FVector(0, 80, 0),
        80, {}, {}, &Street).IsNearlyZero());
    TestTrue(TEXT("No passing on grass"), ResidentStep(FVector::ZeroVector, Goal, 16, Peers, {}, &Street).IsNearlyZero());
    TestTrue(TEXT("No passing on steps"), ResidentStep(FVector::ZeroVector, FVector(100, 0, 17),
        5, Peers, {}).IsNearlyZero());
    TArray<FVector> NarrowPath = {Goal};
    TestFalse(TEXT("No passing bay on grass"),
        ResidentMakeWay(FVector::ZeroVector, NarrowPath, Peers, {}, 2.f, &Street));
    TestEqual(TEXT("Original route retained"), NarrowPath.Num(), 1);
    const TArray<FBox> Passage = {
        FBox::BuildAABB(FVector(0,10,0), FVector(40,9,1)),
        FBox::BuildAABB(FVector(0,-10,0), FVector(40,9,1))};
    TestTrue(TEXT("Yield in narrow doorway"), ResidentStep(FVector::ZeroVector, Goal, 5, Peers, Passage).IsNearlyZero());
    TestTrue(TEXT("Continue when clear"), ResidentStep(FVector::ZeroVector, Goal, 5, {}, Passage).Equals(FVector(5,0,0)));
    Route.Add(Goal);
    TestFalse(TEXT("Wait for crossing before retreat"), ResidentMakeWay(FVector::ZeroVector, Route, Peers, Passage, .3f));
    TestTrue(TEXT("Step out of head-on deadlock"), ResidentMakeWay(FVector::ZeroVector, Route, Peers, Passage, .8f));
    TestTrue(TEXT("Retreat to a bay, backtrack and resume original route"), Route.Num() == 5 &&
        Route[4].X < -40 && FMath::Abs(Route[3].Y) > 64 && Route[2].Equals(Route[4]) &&
        Route[1].IsNearlyZero() && Route[0].Equals(Goal));
    Route.Reset();
    Route.Add(Goal);
    Peers.Add({FVector(-67,0,0), FVector::ForwardVector});
    TestFalse(TEXT("Never back into a queue"), ResidentMakeWay(FVector::ZeroVector, Route, Peers, Passage, 2.f));
    Route.Reset();
    for (const FWorldContext& Context : GEngine->GetWorldContexts())
    {
        UWorld* World = Context.World();
        if (!World || !World->IsGameWorld()) continue;
        for (const TCHAR* Tag : {TEXT("home"), TEXT("cafe"), TEXT("oak"), TEXT("alice"), TEXT("bob"),
                                 TEXT("ground"), TEXT("road"), TEXT("sun"), TEXT("sandbox_camera")})
        {
            int32 Count = 0;
            for (TActorIterator<AActor> It(World); It; ++It)
            {
                if (!It->ActorHasTag(Tag)) continue;
                ++Count;
                if (It->ActorHasTag(TEXT("alice")) || It->ActorHasTag(TEXT("bob")))
                {
                    auto* Actor = Cast<ASkeletalMeshActor>(*It);
                    auto* Mesh = Actor ? Actor->GetSkeletalMeshComponent() : nullptr;
                    auto* Player = Mesh ? Mesh->GetSingleNodeInstance() : nullptr;
                    if (!TestNotNull(Tag, Player)) return false;
                    TestTrue(TEXT("Head bone"), Mesh->GetBoneIndex(TEXT("head")) != INDEX_NONE);
                    TestTrue(TEXT("Spine bone"), Mesh->GetBoneIndex(TEXT("spine")) != INDEX_NONE);
                    TestTrue(TEXT("Playing"), Player->IsPlaying());
                    auto* Original = Player->GetCurrentAsset();
                    if (!TestNotNull(TEXT("Animation"), Original)) return false;
                    for (const TCHAR* Action : {TEXT("idle"), TEXT("walk"), TEXT("talk")})
                    {
                        const FString Path = FString::Printf(
                            TEXT("/Game/Generated/Automation/Characters/%s/character%s.character%s"),
                            Tag, Action, Action);
                        auto* Clip = LoadObject<UAnimSequence>(nullptr, *Path);
                        if (!TestNotNull(*Path, Clip)) return false;
                        Player->SetAnimationAsset(Clip);
                        Player->SetPlaying(true);
                        Player->SetPosition(0.25f, false);
                        TestTrue(Action, Player->GetCurrentAsset() == Clip && Player->GetCurrentTime() > 0);
                        Player->SetPlaying(false);
                        TestFalse(TEXT("Paused"), Player->IsPlaying());
                        Player->SetPlaying(true);
                        TestTrue(TEXT("Resumed"), Player->IsPlaying());
                        AddInfo(FString::Printf(TEXT("TW_PLAYBACK id=%s action=%s bones=%d time=%.3f"),
                            Tag, Action, Mesh->GetNumBones(), Player->GetCurrentTime()));
                    }
                    Player->SetAnimationAsset(Original);
                }
                if (It->ActorHasTag(TEXT("home")) || It->ActorHasTag(TEXT("cafe")) ||
                    It->ActorHasTag(TEXT("oak")))
                {
                    const auto* Actor = Cast<AStaticMeshActor>(*It);
                    auto* Component = Actor ? Actor->GetStaticMeshComponent() : nullptr;
                    const auto* Body = Component ? Component->GetBodySetup() : nullptr;
                    TestTrue(Tag, Body && Body->AggGeom.BoxElems.Num() == 1);
                }
            }
            TestEqual(Tag, Count, 1);
        }
        const APlayerController* Player = World->GetFirstPlayerController();
        return TestTrue(TEXT("Sandbox camera active"), Player && Player->GetViewTarget() &&
            Player->GetViewTarget()->ActorHasTag(TEXT("sandbox_camera")));
    }
    AddError(TEXT("Missing game world"));
    return false;
}
#endif
