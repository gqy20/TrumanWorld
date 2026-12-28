#include "StreetNavigation.h"
#include "TownFootprints.h"
#include "Misc/AutomationTest.h"

namespace
{
// The island and its piers fit inside +/- 30 m. Keep a blocked rim for neighbour lookups.
constexpr int32 Pitch = 10, Side = 601, Cells = Side * Side;
constexpr int32 Moves[] = {-1, 1, -Side, Side, -Side-1, -Side+1, Side-1, Side+1};

int32 Cell(FVector P)
{
    if (FMath::Abs(P.X) > 3000 || FMath::Abs(P.Y) > 3000)
        return 0;
    return Cells/2 + FMath::RoundToInt(P.X/Pitch) + Side * FMath::RoundToInt(P.Y/Pitch);
}

FVector CenterOfCell(int32 I, double Z = 0)
{
    return FVector((I%Side - Side/2)*Pitch, (I/Side - Side/2)*Pitch, Z);
}

bool CanCross(const TBitArray<> &Mask, int32 I, int32 Step)
{
    if (!Mask[I+Step]) return false;
    if (FMath::Abs(Step) == 1 || FMath::Abs(Step) == Side) return true;
    const int32 Row = Step > 0 ? Side : -Side;
    return Mask[I+Row] && Mask[I+Step-Row];
}

bool HitsBarrier(FVector A, FVector B, TConstArrayView<FBox> Barriers)
{
    A.Z = B.Z = 0;
    for (const FBox &Box : Barriers)
        if (Box.IsInsideOrOnXY(A) || FMath::LineBoxIntersection(Box, A, B, B-A))
            return true;
    return false;
}
}

bool FStreetNavigation::Build(const FTownFootprints &Ground, TConstArrayView<FBox> Buildings)
{
    TBitArray<> Open(false, Cells);
    TArray<FBox> Solids;
    for (const FBox &Box : Ground.Obstacles)
        Solids.Add(Box.ExpandBy(32. + 8.)); // body radius and half a cell diagonal
    for (int32 I = Side; I < Cells-Side; ++I)
    {
        if (I%Side == 0 || I%Side == Side-1) continue;
        const FVector P = CenterOfCell(I);
        if (!Ground.OnPaving(P)) continue;
        auto Contains = [P](const FBox &Box) { return Box.IsInsideOrOnXY(P); };
        Open[I] = !Solids.ContainsByPredicate(Contains) && !Buildings.ContainsByPredicate(Contains);
    }

    // Ignore disconnected decorative paving when choosing a street-side waiting point.
    Connected.Reset();
    TArray<int32> Area;
    for (int32 Seed = Side; Seed < Cells-Side; ++Seed)
    {
        if (!Open[Seed]) continue;
        Area.Reset();
        Area.Add(Seed);
        Open[Seed] = false;
        for (int32 K = 0; K < Area.Num(); ++K)
            for (int32 Step : {-Side, Side, -1, 1})
            {
                const int32 Next = Area[K]+Step;
                if (!Open[Next]) continue;
                Open[Next] = false;
                Area.Add(Next);
            }
        if (Area.Num() > Connected.Num())
            Swap(Area, Connected);
    }
    Walkable.Init(false, Cells);
    for (int32 I : Connected) Walkable[I] = true;
    UE_LOG(LogTemp, Display, TEXT("TW_STREET_GRID cells=%d obstacles=%d buildings=%d"),
           Connected.Num(), Solids.Num(), Buildings.Num());
    return IsReady();
}

FVector FStreetNavigation::Project(FVector Point) const
{
    if (!IsReady() || Walkable[Cell(Point)]) return Point;
    double Best = DBL_MAX;
    FVector Result = Point;
    for (int32 I : Connected)
    {
        const FVector P = CenterOfCell(I, Point.Z);
        const double Cost = FVector::DistSquared2D(P, Point);
        if (Cost < Best)
        {
            Best = Cost;
            Result = P;
        }
    }
    return Result;
}

bool FStreetNavigation::Clear(FVector A, FVector B, TConstArrayView<FBox> Barriers) const
{
    if (!IsReady()) return false;
    int32 I = Cell(A);
    const int32 End = Cell(B);
    if (!Walkable[I] || !Walkable[End] || HitsBarrier(A, B, Barriers)) return false;
    // Traverse every touched cell, including both neighbours when crossing a corner.
    const FVector D = B-A;
    const int32 X = D.X > 0 ? 1 : -1, Y = D.Y > 0 ? 1 : -1;
    const FVector Offset = CenterOfCell(I)-A;
    double TX = (Offset.X + X*Pitch*.5) * X * FMath::Abs(D.Y);
    double TY = (Offset.Y + Y*Pitch*.5) * Y * FMath::Abs(D.X);
    while (I != End)
    {
        const bool Across = I%Side != End%Side;
        const bool Down = I/Side != End/Side;
        const bool MoveX = Across && (!Down || TX <= TY);
        const bool MoveY = Down && (!Across || TY <= TX);
        const int32 Step = (MoveX ? X : 0) + (MoveY ? Y*Side : 0);
        if (!CanCross(Walkable, I, Step)) return false;
        I += Step;
        if (MoveX) TX += Pitch * FMath::Abs(D.Y);
        if (MoveY) TY += Pitch * FMath::Abs(D.X);
    }
    return true;
}

bool FStreetNavigation::Route(FVector Start, FVector Goal, TConstArrayView<FBox> Barriers,
                              TArray<FVector> &Path) const
{
    Path.Reset();
    if (Clear(Start, Goal, Barriers))
    {
        if (!Start.Equals(Goal,.01)) Path.Add(Goal);
        return true;
    }
    if (!Clear(Start, Start, Barriers) || !Clear(Goal, Goal, Barriers)) return false;
    struct FVisit
    {
        int32 Index;
        double Cost;
        bool operator<(const FVisit &Other) const { return Cost < Other.Cost; }
    };
    const int32 First = Cell(Start), Last = Cell(Goal);
    TArray<FVisit> Pending;
    TBitArray<> Visited(false, Cells);
    TArray<double> Cost;
    TArray<int32> Parent;
    Cost.Init(DBL_MAX, Cells);
    Parent.Init(INDEX_NONE, Cells);
    Cost[First] = 0;
    Pending.HeapPush(FVisit{First, 0});
    while (!Pending.IsEmpty())
    {
        FVisit Visit;
        Pending.HeapPop(Visit, EAllowShrinking::No);
        const int32 I = Visit.Index;
        if (Visited[I]) continue;
        Visited[I] = true;
        if (I == Last)
        {
            // Walk backwards, retaining a corner whenever the shortcut would cut across grass.
            FVector Anchor = Goal;
            Path.Add(Goal);
            for (int32 K = Last; K != First; K = Parent[K])
            {
                const FVector Prev = Parent[K] == First ? Start : CenterOfCell(Parent[K], Goal.Z);
                if (!Clear(Anchor, Prev, Barriers))
                {
                    Anchor = CenterOfCell(K, Goal.Z);
                    Path.Add(Anchor);
                }
            }
            return true;
        }
        const FVector A = I == First ? Start : CenterOfCell(I);
        for (int32 Step : Moves)
        {
            if (!CanCross(Walkable, I, Step)) continue;
            const int32 J = I+Step;
            if (Visited[J]) continue;
            const FVector B = J == Last ? Goal : CenterOfCell(J);
            const double NewCost = Cost[I]+FVector::Dist2D(A, B);
            if (NewCost >= Cost[J] || !Clear(A, B, Barriers)) continue;
            Cost[J] = NewCost;
            Parent[J] = I;
            Pending.HeapPush(FVisit{J, NewCost+FVector::Dist2D(B, Goal)});
        }
    }
    return false;
}

#if WITH_DEV_AUTOMATION_TESTS
IMPLEMENT_SIMPLE_AUTOMATION_TEST(FStreetRouteTest, "TrumanWorld.StreetNavigation",
    EAutomationTestFlags::ClientContext | EAutomationTestFlags::EngineFilter)

bool FStreetRouteTest::RunTest(const FString &Parameters)
{
    const FVector A(-500,0,3), Corner(0,0,3), B(0,500,3), Lamp(-250,0,0);
    FTownFootprints Ground;
    Ground.Road(A, Corner, 264);
    Ground.Road(Corner, B, 264);
    Ground.Obstacles.Add(FBox::BuildAABB(Lamp, {15,15,110}));
    FStreetNavigation Map;
    TestTrue(TEXT("Bake connected paving"), Map.Build(Ground, {}));
    TestFalse(TEXT("No lawn shortcut"), Map.Clear(A, B, {}));
    TestFalse(TEXT("No tunneling through lamp"), Map.Clear(A, Corner, {}));
    TestFalse(TEXT("Keep shoulder away from pole"), Map.Clear({-300,38,3}, {-200,38,3}, {}));
    TestTrue(TEXT("Project blocked landing"), Map.Clear(Map.Project(Lamp), Map.Project(Lamp), {}));
    TArray<FVector> Path;
    TestTrue(TEXT("Route around lamp and lawn"), Map.Route(A, B, {}, Path));
    TestTrue(TEXT("No straight shortcut"), Path.Num() > 1);
    FVector Prev = A;
    while (!Path.IsEmpty())
    {
        const FVector Next = Path.Pop();
        TestTrue(TEXT("Check full movement segment"), Map.Clear(Prev, Next, {}));
        for (int32 Sample = 0; Sample <= 100; ++Sample)
        {
            const FVector P = FMath::Lerp(Prev, Next, Sample / 100.);
            TestTrue(TEXT("Foot on paving"), Ground.OnPaving(P));
            TestTrue(TEXT("Shoulder clears lamp"), FVector::Dist2D(P, Lamp) > 47);
        }
        Prev = Next;
    }
    TestTrue(TEXT("Arrive exactly"), Prev.Equals(B));
    const TArray<FBox> Fence = {FBox::BuildAABB({0,250,0}, {200,5,1})};
    TestFalse(TEXT("No fallback through a barricade"), Map.Route(A, B, Fence, Path));
    return true;
}
#endif
