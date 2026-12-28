#include "../StoryCamera.h"
#include "Misc/AutomationTest.h"

#if WITH_DEV_AUTOMATION_TESTS
IMPLEMENT_SIMPLE_AUTOMATION_TEST(FStoryCameraTest, "TrumanWorld.StoryCamera",
    EAutomationTestFlags::ClientContext | EAutomationTestFlags::EngineFilter)

bool FStoryCameraTest::RunTest(const FString& Parameters)
{
    using namespace StoryCamera;
    float Position = 0.f;
    float LastStep = 1.f;
    for (int32 Remaining = 16; Remaining > 0; --Remaining)
    {
        const float Next = FMath::Lerp(Position, 1.f, TransitionStep(Remaining));
        TestTrue(TEXT("Decelerate without overshooting"), Next > Position && Next - Position < LastStep);
        LastStep = Next - Position;
        Position = Next;
    }
    TestEqual(TEXT("Reach destination on last frame"), Position, 1.f);
    TestTrue(TEXT("Hold a conversation during routine changes"), KeepSubject(.9, 4, 5));
    TestFalse(TEXT("Switch after the minimum hold"), KeepSubject(2.5, 4, 5));
    TestFalse(TEXT("Cut from idle to speech"), KeepSubject(.1, 0, 6));
    TestFalse(TEXT("Catch a confirmed outing over incidental chat"), KeepSubject(.1, 4, 8));
    TestFalse(TEXT("Never retain removed residents"), KeepSubject(.1, -1, 1));
    TestTrue(TEXT("Match a public link across days"), SameThread(TEXT("talk:1"), TEXT("talk:1")));
    TestFalse(TEXT("No link cannot establish a story"), SameThread({}, {}));
    TestFalse(TEXT("Do not mix link namespaces"), SameThread(TEXT("move:1"), TEXT("talk:1")));
    TestTrue(TEXT("Chinese summary"), EventNames().FindRef(TEXT("conversation_started")) == TEXT("发起交谈"));
    const FBox Person = FBox::BuildAABB(FVector(100, 0, 80), FVector(30, 30, 81));
    const FVector Target(200, 0, 80);
    TestTrue(TEXT("Keep a centered transition"), CanBlendToSubject(FVector(0,0,80), FVector::ForwardVector, Target));
    TestFalse(TEXT("Cut away from foreground roof"), CanBlendToSubject(FVector(0,0,80), FVector::RightVector, Target));
    TestTrue(TEXT("Bystander blocks a low angle"), BlocksSubject(Person, FVector(0, 0, 110), Target));
    TestFalse(TEXT("Overhead clears the bystander"), BlocksSubject(Person, FVector(200, 0, 350), Target));
    TestFalse(TEXT("Ignore bounds around the subject"), BlocksSubject(Person, FVector::ZeroVector, Person.GetCenter()));
    TestTrue(TEXT("Listener behind speaker"), FacesOverlap(FVector(0,0,80), Target, Person.GetCenter()));
    TestFalse(TEXT("Side view separates speakers"), FacesOverlap(FVector(150,400,80), Target, Person.GetCenter()));
    TestTrue(TEXT("Roof crosses raised shot"), BlocksSubject(
        FBox::BuildAABB(FVector(100,0,200), FVector(55,55,8)), FVector(0,0,320), Target));
    return true;
}
#endif
