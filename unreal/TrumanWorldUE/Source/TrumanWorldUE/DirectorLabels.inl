// Paint after the desk so the actual panel rectangles can reserve space at every DPI.
if (!Stale && !Anchors.IsEmpty())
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
        return 8 * A.Hover + 4 * Speakers.Contains(D->CastList[A.Index].Id) + 2 * A.Focus
            + Listeners.Contains(D->CastList[A.Index].Id);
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
        if (!LabelMode && !A.Hover && !Selected && !Speech && !Listening && Reaction.IsEmpty())
        {
            if (Wide && Anchors.Num() <= 12)
                Box(A.Head.X - 3, A.Head.Y - 7, 6, 6, Mint, true);
            continue;
        }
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
        FString State = R->ActivityLabel.IsEmpty() ? Label(Cast.Action) : R->ActivityLabel;
        if (Speech)
            State = TEXT("交谈中");
        else if (Listening)
            State = TEXT("•••");
        if (LabelMode == 2 && !R->PeerId.IsEmpty() && Town->PublicResidents.Contains(R->PeerId))
            State += TEXT(" · ") + DisplayName(R->PeerId);
        if (!Reaction.IsEmpty())
            State = LabelMode == 2 ? State + TEXT(" · ") + Reaction : Reaction;
        const FString Tag = Name + TEXT("   ") + State;
        const bool Progress = R->ActivityProgress >= 0 && (Near || Selected || LabelMode == 2);
        float B = FMath::Clamp(TextWidth(Tag, 11) + 46, 78.f, 228.f);
        float Height = Progress ? 37.f : 29.f;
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
            else
                Lines.Reset();
        }
        if (!Rect.bIsValid && !ResidentLabels::Place(A.Head, FVector2D(B, Height), Bounds, Blocked, Rect))
            continue;
        Blocked.Add(Rect);
        const float L = Rect.Min.X, Top = Rect.Min.Y;
        const bool Bubble = !Lines.IsEmpty();
        const bool Hovered = Area(L, Top, B, Height, Speech ? EAction::Dialogue : EAction::Resident,
                                   A.Index, Cast.Id);
        const bool Bright = Selected || A.Hover || Hovered;
        const auto Fill = Bubble ? Paper : Bright ? Gold : Ink;
        const auto Fore = Bubble || Bright ? Ink : White;
        const float TailX = FMath::Clamp(float(A.Head.X), L + 12, L + B - 12);
        const float TailY = A.Head.Y >= Top + Height ? Top + Height - 2 : Top + 2;
        FSlateDrawElement::MakeLines(Out, LeaderLayer, Geo(0, 0, W, H),
            TArray<FVector2f>{FVector2f(TailX, TailY), FVector2f(A.Head)},
            ESlateDrawEffect::None, Bubble ? Paper : Gold, true, 1.7f);
        Box(A.Head.X - 2.4f, A.Head.Y - 2.4f, 4.8f, 4.8f, Bubble ? Paper : Gold, true);
        Box(L, Top + 2, B, Height, FLinearColor(0, 0, 0, .24f));
        if (Bubble)
        {
            Box(L, Top, B, Height, Paper);
            Text(L + 13, Top + 5, B - 78, 22, Name, Teal, 12);
            Text(L + B - 57, Top + 5, 48, 22, Pager, Teal, 9, true);
            for (int32 I = 0; I < Lines.Num(); ++I)
                Text(L + 13, Top + 29 + 22 * I, B - 26, 22, Lines[I], Ink, 12);
        }
        else
        {
            Box(L, Top, B, Height, Gold);
            Box(L + 1, Top + 1, B - 2, Height - 2, Fill);
            const auto Accent = Bright ? Teal : Gold;
            const float X0 = L + 16, Y0 = Top + 14;
            auto Icon = [&](TArray<FVector2f> Points) {
                for (auto& Point : Points)
                    Point += FVector2f(X0, Y0);
                Stroke(MoveTemp(Points), Accent, 1.5f);
            };
            if (Reaction == TEXT("好感提升"))
                Icon({{0,6},{-6,0},{-6,-3},{-3,-5},{0,-3},{3,-5},{6,-3},{6,0},{0,6}});
            else if (!Reaction.IsEmpty())
                Text(L + 9, Top, 14, 28, Reaction == TEXT("已完成") ? TEXT("+") : TEXT("!"), Accent, 13, true);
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
            else if (Speech || Listening)
                Icon({{-6,-5},{6,-5},{6,3},{0,3},{-4,6},{-4,3},{-6,3},{-6,-5}});
            else
                Box(L + 12, Top + 10, 8, 8, Accent, true);
            Text(L + 28, Top, B - 36, 29, Tag, Fore, 11, true);
            if (Progress)
            {
                Box(L + 12, Top + 28, B - 24, 3, Muted, true);
                Box(L + 12, Top + 28, (B - 24) * R->ActivityProgress, 3, Accent, true);
            }
        }
    }
}
