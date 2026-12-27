#include "../ResidentLabels.h"
#include "Misc/AutomationTest.h"

#if WITH_DEV_AUTOMATION_TESTS
IMPLEMENT_SIMPLE_AUTOMATION_TEST(FResidentLabelsTest, "TrumanWorld.ResidentLabels",
    EAutomationTestFlags::ClientContext | EAutomationTestFlags::EngineFilter)

bool FResidentLabelsTest::RunTest(const FString& Parameters)
{
    using namespace ResidentLabels;
    TestTrue(TEXT("Keep nearby and focused detail"), Overview(false, false, false, false, 0) == EOverview::Full &&
        Overview(true, true, true, false, 2) == EOverview::Full);
    TestTrue(TEXT("Keep extra conversations discoverable"), Overview(true, false, true, false, 1) == EOverview::Speaker &&
        Overview(true, false, true, false, 2) == EOverview::Icon);
    TestTrue(TEXT("Only distant feedback gets an icon"), Overview(true, false, false, true, 0) == EOverview::Icon &&
        Overview(true, false, false, false, 0) == EOverview::Dot);
    TestTrue(TEXT("Invalid line count"), Pages(TEXT("Hi"), 5, 0).IsEmpty());
    TestTrue(TEXT("No empty labels"), Pages(TEXT(" \r\n "), 2, 1).IsEmpty());
    TestEqual(TEXT("Avoid leading punctuation and respect page height"),
        FString::Join(Pages(TEXT("早饭好了，来吃吧！"), 4, 2), TEXT("|")), FString(TEXT("早饭好\n了，来吃|吧！")));
    TestEqual(TEXT("Keep names intact"), FString::Join(Pages(TEXT("你好 Alice"), 4, 2), TEXT("|")),
        FString(TEXT("你好\nAlice")));
    TestEqual(TEXT("Keep emoji and ellipsis intact"),
        FString::Join(Pages(TEXT("好👋……"), 3, 1), TEXT("|")), FString(TEXT("好|👋……")));
    TestEqual(TEXT("Explicit lines"), FString::Join(Pages(TEXT("好\r\n再见"), 8, 1), TEXT("|")),
        FString(TEXT("好|再见")));

    const FBox2D Screen(FVector2D(0, 0), FVector2D(500, 280));
    const FVector2D Head(220, 200), Size(120, 42);
    FBox2D First, Second;
    TestTrue(TEXT("Above resident"), Place(Head, Size, Screen, {}, First) &&
        First.GetCenter().X == Head.X && First.Max.Y < Head.Y);
    TestTrue(TEXT("Overlapping pair"), Place(Head, Size, Screen, {First}, Second) &&
        !Second.Intersect(First) && Screen.IsInside(Second));
    TestTrue(TEXT("Screen edge"), Place(FVector2D(4, 100), Size, Screen, {}, Second) &&
        Second.Min.X >= Screen.Min.X);
    TestFalse(TEXT("Panel covers viewport"), Place(Head, Size, Screen, {Screen}, Second));
    TestFalse(TEXT("Reject oversized bubble"), Place(Head, FVector2D(510, 100), Screen, {}, Second));
    return true;
}
#endif
