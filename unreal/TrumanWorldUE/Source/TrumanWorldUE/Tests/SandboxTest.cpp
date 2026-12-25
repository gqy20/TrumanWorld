#include "Misc/AutomationTest.h"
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
