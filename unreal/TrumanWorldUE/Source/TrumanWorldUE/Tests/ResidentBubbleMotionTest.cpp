#include "../ResidentBubbleMotion.h"
#include "Misc/AutomationTest.h"

#if WITH_DEV_AUTOMATION_TESTS
IMPLEMENT_SIMPLE_AUTOMATION_TEST(FResidentBubbleMotionTest, "TrumanWorld.ResidentBubbleMotion",
    EAutomationTestFlags::ClientContext | EAutomationTestFlags::EngineFilter)

bool FResidentBubbleMotionTest::RunTest(const FString& Parameters)
{
    FResidentBubbleMotion Motion;
    const TArray<FString> First{TEXT("早上好。")}, Second{TEXT("来杯咖啡吗？")};
    TestFalse(TEXT("Idle"), Motion.Update(0, {}, {}));
    TestTrue(TEXT("Enter below anchor"), Motion.Update(.05, First, TEXT("1/2")) &&
        Motion.Opacity == 0.f && Motion.OffsetY > 0.f);
    Motion.Update(.15, First, TEXT("1/2"));
    TestTrue(TEXT("Halfway"), FMath::IsNearlyEqual(Motion.Opacity, .5f) &&
        FMath::IsNearlyEqual(Motion.OffsetY, 3.f));
    Motion.Update(.26, First, TEXT("1/2"));
    Motion.Update(.27, Second, TEXT("2/2"));
    TestTrue(TEXT("Refresh and pagination do not replay entry"),
        Motion.Opacity == 1.f && Motion.OffsetY == 0.f && Motion.Lines == Second);
    Motion.Update(.28, {}, {});
    TestTrue(TEXT("Retain last page while exiting"), Motion.Update(.36, {}, {}) &&
        Motion.Lines == Second && Motion.Pager == TEXT("2/2") && Motion.OffsetY < 0.f);
    const float Alpha = Motion.Opacity, Y = Motion.OffsetY;
    Motion.Update(.36, First, TEXT("1/2"));
    TestTrue(TEXT("Reverse continuously"), Motion.Opacity == Alpha && Motion.OffsetY == Y && Motion.Lines == First);
    Motion.Update(.40, {}, {});
    TestFalse(TEXT("Exit completes"), Motion.Update(.60, {}, {}));
    TestTrue(TEXT("Release old content"), Motion.Lines.IsEmpty() && Motion.Pager.IsEmpty() && Motion.Opacity == 0.f);
    Motion.Update(1., First, {});
    Motion.Reset();
    TestFalse(TEXT("Immediate clear"), Motion.Update(1.1, {}, {}));
    return true;
}
#endif
