#include "TownFootprints.h"
#include "Misc/AutomationTest.h"

namespace
{
constexpr double EdgeInset = 10.;
}

void FTownFootprints::Pave(FVector Center, FVector Size)
{
    Tiles.Add(FBox::BuildAABB(Center, Size * .5 - FVector(EdgeInset, EdgeInset, 0)));
}

void FTownFootprints::Road(FVector A, FVector B, double Width)
{
    // The painted road has a round cap on each end. A zero-length lane is a plaza.
    const FVector2D Delta(B - A);
    Lanes.Add(FLane{FVector2D(A), Delta, Delta.SizeSquared(), FMath::Square(Width * .5 - EdgeInset)});
}

bool FTownFootprints::OnPaving(FVector P) const
{
    for (const auto &Lane : Lanes)
    {
        const FVector2D Offset = FVector2D(P) - Lane.Start;
        const double T = Lane.LengthSquared > 0 ?
            FMath::Clamp((Offset | Lane.Delta) / Lane.LengthSquared, 0., 1.) : 0.;
        if ((Offset - T * Lane.Delta).SizeSquared() <= Lane.RadiusSquared)
            return true;
    }
    return Tiles.ContainsByPredicate([P](const FBox &Tile) { return Tile.IsInsideXY(P); });
}

#if WITH_DEV_AUTOMATION_TESTS
IMPLEMENT_SIMPLE_AUTOMATION_TEST(FTownPavingTest, "TrumanWorld.Paving",
    EAutomationTestFlags::ClientContext | EAutomationTestFlags::EngineFilter)

bool FTownPavingTest::RunTest(const FString &Parameters)
{
    FTownFootprints Map;
    Map.Road({-430,-1200,0}, {-550,-700,0}, 264);
    TestTrue(TEXT("Diagonal street"), Map.OnPaving({-490,-950,3}));
    TestFalse(TEXT("Grass within street AABB"), Map.OnPaving({-340,-720,3}));
    TestTrue(TEXT("Round junction"), Map.OnPaving({-550,-590,3}));
    TestFalse(TEXT("Outside junction"), Map.OnPaving({-550,-570,3}));
    Map.Road(FVector::ZeroVector, FVector::ZeroVector, 510);
    TestTrue(TEXT("Round plaza"), Map.OnPaving({0,240,3}));
    TestFalse(TEXT("Outside plaza"), Map.OnPaving({180,180,3}));
    Map.Pave({-320,-1200,0}, {180,160,1});
    TestTrue(TEXT("Porch"), Map.OnPaving({-260,-1200,3}));
    TestFalse(TEXT("Porch edge"), Map.OnPaving({-260,-1123,3}));
    return true;
}
#endif
