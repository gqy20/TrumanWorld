#pragma once

#include "CoreMinimal.h"
#include "Internationalization/BreakIterator.h"

namespace ResidentLabels
{
enum class EOverview { Full, Speaker, Icon, Dot };

inline EOverview Overview(bool Distant, bool Expanded, bool Speaking, bool Feedback, int32 NamedSpeakers)
{
    if (!Distant || Expanded)
        return EOverview::Full;
    if (Speaking && NamedSpeakers < 2)
        return EOverview::Speaker;
    return Speaking || Feedback ? EOverview::Icon : EOverview::Dot;
}

// Columns are full-width glyphs. Split only at grapheme boundaries, even for long words.
inline TArray<FString> Pages(const FString& Text, int32 Columns, int32 Rows)
{
    TArray<FString> Result;
    if (Text.IsEmpty() || Columns <= 0 || Rows <= 0)
        return Result;

    const auto Graphemes = FBreakIterator::CreateCharacterBoundaryIterator();
    Graphemes->SetStringRef(Text);
    TArray<int32> Cuts = {0};
    for (int32 End = Graphemes->MoveToNext(); End != INDEX_NONE; End = Graphemes->MoveToNext())
        Cuts.Add(End);

    int32 Line = 0;
    for (int32 Start = 0; Start + 1 < Cuts.Num();)
    {
        int32 End = Start, LastWord = Start, LastClause = Start;
        double Width = 0;
        while (End + 1 < Cuts.Num())
        {
            const TCHAR Ch = Text[Cuts[End]];
            if (Ch == '\n' || Ch == '\r')
                break;
            Width += Ch < 128 ? .6 : 1.;
            if (Width > Columns + .001 && End > Start)
                break;
            ++End;
            if (End + 1 >= Cuts.Num())
                break;
            const TCHAR Next = Text[Cuts[End]];
            if (FCString::Strchr(TEXT("“‘（《【「『([{"), Ch) ||
                FCString::Strchr(TEXT("，。、：；？！…）”’》】」』,.:;?!)]}"), Next))
                continue;
            if (Ch < 128 && Next < 128 && FChar::IsAlnum(Ch) && FChar::IsAlnum(Next))
                continue;
            LastWord = End;
            if (Width >= Columns * .65 && FCString::Strchr(TEXT("，。；？！：…,:;?!"), Ch))
                LastClause = End;
        }
        if (End == Start)
        {
            ++Start;
            continue;
        }
        if (End + 1 < Cuts.Num() && Text[Cuts[End]] != '\n' && Text[Cuts[End]] != '\r')
        {
            if (LastClause > Start)
                End = LastClause;
            else if (LastWord > Start)
                End = LastWord;
        }
        const FString Part = Text.Mid(Cuts[Start], Cuts[End] - Cuts[Start]).TrimStartAndEnd();
        Start = End;
        if (Part.IsEmpty())
            continue;
        if (Line++ % Rows == 0)
            Result.Add(Part);
        else
            Result.Last() += TEXT("\n") + Part;
    }
    return Result;
}

inline bool Place(FVector2D Anchor, FVector2D Size, FBox2D Bounds, const TArray<FBox2D>& Blocked, FBox2D& Out)
{
    Out = FBox2D(ForceInit);
    if (!Bounds.bIsValid || Anchor.ContainsNaN() || Size.ContainsNaN() ||
        Size.X <= 0 || Size.Y <= 0 || Size.X > Bounds.GetSize().X || Size.Y > Bounds.GetSize().Y)
        return false;

    const FVector2D Ideal(Anchor.X - Size.X / 2, Anchor.Y - Size.Y - 10);
    const FVector2D Limit = Bounds.Max - Size;
    double Best = TNumericLimits<double>::Max();
    auto Try = [&](double X, double Y)
    {
        const FVector2D P(FMath::Clamp(X, Bounds.Min.X, Limit.X), FMath::Clamp(Y, Bounds.Min.Y, Limit.Y));
        const FVector2D Offset = P - Ideal;
        if (FMath::Abs(Offset.X) > Size.X * .5 + 64 || FMath::Abs(Offset.Y) > Size.Y + 95)
            return;
        const FBox2D Box(P, P + Size);
        // Prefer a neighbor beside a speech bubble over a leader through its text.
        const double Cost = Offset.SizeSquared() + 3 * Offset.Y * Offset.Y + (Box.Max.Y > Anchor.Y ? 3600. : 0.);
        if (Cost >= Best || Box.IsInsideOrOn(Anchor))
            return;
        for (const FBox2D& Other : Blocked)
            if (Other.bIsValid && Box.Intersect(Other))
                return;
        Best = Cost;
        Out = Box;
    };
    Try(Ideal.X, Ideal.Y);
    if (Out.bIsValid)
        return true;
    // Fit along actual obstacle edges so neighboring labels can share a row.
    for (const FBox2D& Other : Blocked)
    {
        if (!Other.bIsValid)
            continue;
        Try(Ideal.X, Other.Min.Y - Size.Y - 5);
        Try(Other.Min.X - Size.X - 5, Ideal.Y);
        Try(Other.Max.X + 5, Ideal.Y);
    }
    Try(Anchor.X + 16, Anchor.Y - Size.Y * .5);
    Try(Anchor.X - Size.X - 16, Anchor.Y - Size.Y * .5);
    return Out.bIsValid;
}
}
