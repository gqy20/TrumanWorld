#include "../StoryCamera.h"
#include "Misc/AutomationTest.h"

#if WITH_DEV_AUTOMATION_TESTS
IMPLEMENT_SIMPLE_AUTOMATION_TEST(FStoryCameraTest, "TrumanWorld.StoryCamera",
    EAutomationTestFlags::ClientContext | EAutomationTestFlags::EngineFilter)

bool FStoryCameraTest::RunTest(const FString& Parameters)
{
    using namespace StoryCamera;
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
    TestTrue(TEXT("Bystander blocks a low angle"), BlocksSubject(Person, FVector(0, 0, 110), Target));
    TestFalse(TEXT("Overhead clears the bystander"), BlocksSubject(Person, FVector(200, 0, 350), Target));
    TestFalse(TEXT("Ignore bounds around the subject"), BlocksSubject(Person, FVector::ZeroVector, Person.GetCenter()));
    return true;
}
#endif
