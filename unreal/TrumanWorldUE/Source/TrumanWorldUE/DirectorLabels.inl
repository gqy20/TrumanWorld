// Paint after the desk so the actual panel rectangles can reserve space at every DPI.
if (Stale || Anchors.IsEmpty())
    BubbleMotion.Reset();
else
{
    const int32 Step = Town->PublicTick;
    const double Now = FPlatformTime::Seconds();
    if (LabelTick != Step)
    {
        LabelTick = Step;
        LabelStart = Now;
        BubblePages.Reset();
    }
    const double Age = Now - LabelStart;
    TArray<FBox2D> Blocked;
    for (const auto& T : Targets)
        if (T.Action == EAction::Block)
            Blocked.Emplace(T.Rect.Min / S, T.Rect.Max / S);
    const FBox2D Bounds(FVector2D(9, 9), FVector2D(W - 9, H - 10));
    TMap<FString, const ASandboxGameMode::FPublicSpeech*> Speakers;
    TSet<FString> Listeners;
    for (const auto& Turn : Town->PublicSpeech)
        if (Turn.Tick == Step && !Speakers.Contains(Turn.ActorId))
        {
            Speakers.Add(Turn.ActorId, &Turn);
            Listeners.Add(Turn.TargetId);
        }
    auto LabelPriority = [&](const FAnchor& A) {
        const auto& Id = D->CastList[A.Index].Id;
        // Paint departing speakers first so an incoming turn cannot push them up a row.
        if (BubbleMotion.Contains(Id) && !Speakers.Contains(Id))
            return 32;
        return 16 * A.Hover + 4 * Speakers.Contains(Id) + (Wide && LabelMode ? 8 : 2) * A.Focus
            + Listeners.Contains(Id);
    };
    Anchors.StableSort([&](const FAnchor& A, const FAnchor& B) { return LabelPriority(A) > LabelPriority(B); });
    if (Anchors.Num() > 18)
        Anchors.SetNum(18);
    for (const auto& A : Anchors)
    {
        const double Radius = FMath::Clamp(A.Height * .16f, 6.f, 34.f);
        Blocked.Emplace(A.Head - FVector2D(Radius, 5), A.Head + FVector2D(Radius, Radius * 2));
    }
    auto Stroke = [&](TArray<FVector2f> Points, FLinearColor Color, float Weight) {
        FSlateDrawElement::MakeLines(Out, ++Layer, Geo(0, 0, W, H), MoveTemp(Points),
            ESlateDrawEffect::None, Color, true, Weight);
    };
    auto TextWidth = [&](const FString& Str, int32 Pt) {
        return float(Measure->Measure(Str, FCoreStyle::GetDefaultFontStyle(TEXT("Bold"), Pt), FontScale).X / FontScale);
    };
    const int32 LeaderLayer = ++Layer;
    int32 NamedSpeakers = 0;
    TSet<FString> PaintedBubbles;
    WorldTargets = true;
    for (const auto& A : Anchors)
    {
        const auto& Cast = D->CastList[A.Index];
        const auto* R = Town->PublicResidents.Find(Cast.Id);
        if (!R)
            continue;
        const auto* Speech = Speakers.FindRef(Cast.Id);
        const bool Near = A.Height >= 35 || !Room.IsEmpty();
        const bool Selected = A.Focus && (LabelMode || D->Mode >= 3);
        const bool Listening = Listeners.Contains(Cast.Id) && !Speech;
        const FString Reaction = Age < 4.5 ? (!R->Reaction.IsEmpty() ? R->Reaction : R->PublicMood) : FString();
        const bool Quiet = !LabelMode && !A.Hover && !Selected && !Speech && !Listening && Reaction.IsEmpty();
        const bool WasBubble = BubbleMotion.Contains(Cast.Id);
        if (Quiet && !WasBubble && (!Wide || Anchors.Num() > 12))
            continue;
        const auto* Avatar = D->ActorAt(A.Index);
        if (Avatar && Room.IsEmpty() && D->Camera.IsValid())
        {
            const FVector Eye = D->Camera->GetActorLocation();
            const FVector Tip = Avatar->GetActorLocation() + FVector(0, 0, 155);
            if (D->Blockers.ContainsByPredicate([&](const auto& Block) {
                return Block.Actor.IsValid() && !Block.Actor->IsHidden() && !Block.Bounds.IsInsideOrOn(Tip)
                    && FMath::LineBoxIntersection(Block.Bounds, Eye, Tip, Tip - Eye);
            }))
                continue;
        }
        using ResidentLabels::EOverview;
        const auto Detail = ResidentLabels::Overview(Wide && !Near, A.Hover || Selected || LabelMode == 2,
            Speech != nullptr, Listening || !Reaction.IsEmpty(), NamedSpeakers);
        if ((Quiet && !WasBubble) || Detail == EOverview::Dot)
        {
            const FVector2D Center = A.Head - FVector2D(0, 11);
            const FBox2D Dot(Center - FVector2D(5, 5), Center + FVector2D(5, 5));
            if (Bounds.IsInside(Dot) && !Blocked.ContainsByPredicate([&](const auto& Other) { return Other.Intersect(Dot); }))
            {
                Blocked.Add(Dot);
                Box(Center.X - 5, Center.Y - 5, 10, 10, Ink, true);
                Box(Center.X - 3, Center.Y - 3, 6, 6, Mint, true);
            }
            continue;
        }
        const FString Name = DisplayName(Cast.Id);
        TArray<FString> Lines;
        FString Pager;
        if (Speech && (Near || A.Hover || Selected))
        {
            auto& Pages = BubblePages.FindOrAdd(Cast.Id);
            if (Pages.IsEmpty())
                Pages = ResidentLabels::Pages(Speech->Message, 16, 2);
            if (!Pages.IsEmpty() && (Age < FMath::Max(8., 4.5 * Pages.Num()) || A.Hover || LabelMode == 2 ||
                                    D->LiveStatus == TEXT("PAUSED")))
            {
                const int32 At = int32(Age / 4.5) % Pages.Num();
                Pages[At].ParseIntoArrayLines(Lines);
                if (Pages.Num() > 1)
                    Pager = FString::Printf(TEXT("%d / %d"), At + 1, Pages.Num());
            }
        }
        const bool Leaving = Lines.IsEmpty() && WasBubble;
        float Alpha = 1.f, Slide = 0.f;
        if (Leaving || !Lines.IsEmpty())
        {
            auto& Motion = BubbleMotion.FindOrAdd(Cast.Id);
            if (Motion.Update(Now, Lines, Pager))
            {
                if (Leaving)
                {
                    Lines = Motion.Lines;
                    Pager = Motion.Pager;
                }
                Alpha = Motion.Opacity;
                Slide = Motion.OffsetY;
            }
            else
                continue;
        }
        FString State = R->ActivityLabel.IsEmpty() ? Label(Cast.Action) : R->ActivityLabel;
        if (Speech)
            State = TEXT("交谈中");
        else if (Listening)
            State = TEXT("•••");
        if (LabelMode == 2 && !R->PeerId.IsEmpty() && Town->PublicResidents.Contains(R->PeerId))
            State += TEXT(" · ") + DisplayName(R->PeerId);
        if (!Reaction.IsEmpty())
            State = LabelMode == 2 ? State + TEXT(" · ") + Reaction : Reaction;
        const bool Compact = Detail != EOverview::Full;
        const FString Tag = Compact ? Name : Name + TEXT("   ") + State;
        const bool Progress = R->ActivityProgress >= 0 && (Near || Selected || LabelMode == 2);
        float B = FMath::Clamp(TextWidth(Tag, 11) + 46, 78.f, 228.f);
        float Height = Progress ? 37.f : 29.f;
        if (Compact)
        {
            B = Detail == EOverview::Icon ? 22.f : FMath::Min(90.f, TextWidth(Name, 9) + 31);
            Height = 22;
        }
        FBox2D Rect(ForceInit);
        if (!Lines.IsEmpty())
        {
            float Width = FMath::Max(148.f, TextWidth(Name, 12) + 78);
            for (const auto& Line : Lines)
                Width = FMath::Max(Width, TextWidth(Line, 12) + 32);
            const float FullHeight = 38.f + 22 * Lines.Num();
            if (ResidentLabels::Place(A.Head, FVector2D(Width, FullHeight), Bounds, Blocked, Rect))
            {
                B = Width;
                Height = FullHeight;
            }
            else if (Leaving)
                continue;
            else
                Lines.Reset();
        }
        if (!Rect.bIsValid && !ResidentLabels::Place(A.Head, FVector2D(B, Height), Bounds, Blocked, Rect))
            continue;
        if (!Leaving)
            Blocked.Add(Rect);
        const bool Bubble = !Lines.IsEmpty();
        if (Bubble)
            PaintedBubbles.Add(Cast.Id);
        const float L = Rect.Min.X, Top = Rect.Min.Y + (Bubble ? Slide : 0.f);
        const bool Hovered = !Leaving && Area(L, Top, B, Height, Speech ? EAction::Dialogue : EAction::Resident,
                                   A.Index, Cast.Id);
        const bool Bright = Selected || A.Hover || Hovered;
        const auto Fill = Bubble ? Paper : Bright ? Gold : Ink;
        const auto Fore = Bubble || Bright ? Ink : White;
        const float TailX = FMath::Clamp(float(A.Head.X), L + 10, L + B - 10);
        const float TailY = A.Head.Y >= Top + Height ? Top + Height - 2 : Top + 2;
        const auto Fade = [&](FLinearColor Color) {
            Color.A *= Bubble ? Alpha : 1.f;
            return Color;
        };
        FSlateDrawElement::MakeLines(Out, LeaderLayer, Geo(0, 0, W, H),
            TArray<FVector2f>{FVector2f(TailX, TailY), FVector2f(A.Head)},
            ESlateDrawEffect::None, Fade(Bubble ? Paper : Gold), true, 1.7f);
        Box(A.Head.X - 2.4f, A.Head.Y - 2.4f, 4.8f, 4.8f, Fade(Bubble ? Paper : Gold), true);
        Box(L, Top + 2, B, Height, Fade(FLinearColor(0, 0, 0, .24f)));
        if (Bubble)
        {
            Box(L, Top, B, Height, Fade(Paper));
            Text(L + 13, Top + 5, B - 78, 22, Name, Fade(Teal), 12);
            Text(L + B - 57, Top + 5, 48, 22, Pager, Fade(Teal), 9, true);
            for (int32 I = 0; I < Lines.Num(); ++I)
                Text(L + 13, Top + 29 + 22 * I, B - 26, 22, Lines[I], Fade(Ink), 12);
        }
        else
        {
            Box(L, Top, B, Height, Gold);
            Box(L + 1, Top + 1, B - 2, Height - 2, Fill);
            const auto Accent = Bright ? Teal : Gold;
            const float X0 = L + (Compact ? 11 : 16), Y0 = Top + (Compact ? 11 : 14);
            auto Icon = [&](TArray<FVector2f> Points) {
                for (auto& Point : Points)
                    Point += FVector2f(X0, Y0);
                Stroke(MoveTemp(Points), Accent, 1.5f);
            };
            if ((Compact && Speech) || ((Speech || Listening) && Reaction.IsEmpty()))
                Icon({{-6,-5},{6,-5},{6,3},{0,3},{-4,6},{-4,3},{-6,3},{-6,-5}});
            else if (Reaction == TEXT("好感提升"))
                Icon({{0,6},{-6,0},{-6,-3},{-3,-5},{0,-3},{3,-5},{6,-3},{6,0},{0,6}});
            else if (!Reaction.IsEmpty())
                Text(X0 - 7, Top, 14, Compact ? 22 : 28, Reaction == TEXT("已完成") ? TEXT("+") : TEXT("!"), Accent, 13, true);
            else if (State.Contains(TEXT("咖啡")))
            {
                Icon({{-6,-2},{4,-2},{3,4},{1,6},{-3,6},{-5,4},{-6,-2},{6,-2},{6,1},{4,2}});
                Icon({{-2,-4},{-3,-6},{-2,-8}});
            }
            else if (State.StartsWith(TEXT("前往")))
                Icon({{-6,5},{5,-6},{0,-6},{5,-6},{5,-1}});
            else if (State.Contains(TEXT("工作")))
            {
                Icon({{-6,-3},{6,-3},{6,5},{-6,5},{-6,-3},{-2,-3},{-2,-6},{2,-6},{2,-3}});
                Icon({{-6,0},{0,2},{6,0}});
            }
            else
                Box(L + 12, Top + 10, 8, 8, Accent, true);
            if (Detail == EOverview::Speaker)
            {
                ++NamedSpeakers;
                Text(L + 22, Top, B - 28, Height, Tag, Fore, 9, true);
            }
            else if (!Compact)
                Text(L + 28, Top, B - 36, 29, Tag, Fore, 11, true);
            if (Progress)
            {
                Box(L + 12, Top + 28, B - 24, 3, Muted, true);
                Box(L + 12, Top + 28, (B - 24) * R->ActivityProgress, 3, Accent, true);
            }
        }
    }
    for (auto It = BubbleMotion.CreateIterator(); It; ++It)
        if (!PaintedBubbles.Contains(It.Key()))
            It.RemoveCurrent();
}
