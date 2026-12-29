// Drawn inside UDirectorDesk::NativePaint so detail links share the desk's hit regions.
if (Panel == EAction::Resident || Panel == EAction::Room)
{
    const float L = W - 322, Top = 76;
    const bool Person = Panel == EAction::Resident;
    auto Header = [&](float Height, const FString &Badge, const FString &Title, const FString &Subtitle) {
        Card(L, Top, 304, Height);
        Box(L + 5, Top + 5, 294, Height - 10, Paper);
        Box(L + 16, Top + 17, 52, 52, Teal, true);
        Text(L + 16, Top + 17, 52, 52, Badge, Gold, 14, true);
        Text(L + 80, Top + 12, 166, 34, Title, Ink, 16);
        Text(L + 80, Top + 46, 202, 24, Subtitle, Teal, 11);
        Button(L + 254, Top + 14, 34, 32, TEXT("×"), EAction::Close);
        Box(L + 18, Top + 80, 268, 1, Teal, true);
        Button(L + 16, Top + Height - 55, 130, 38, Person ? TEXT("居民一览") : TEXT("地点一览"),
               Person ? EAction::People : EAction::Places);
    };
    if (Person)
    {
        const auto *Resident = Town->PublicResidents.Find(SelectedId);
        const auto *Place = Resident ? Town->PublicPlaces.Find(Resident->LocationId) : nullptr;
        const int32 Index = D->CastList.IndexOfByPredicate([&](const auto &R) { return R.Id == SelectedId; });
        int32 Destination = INDEX_NONE;
        for (int32 I = 0; Place && I < UE_ARRAY_COUNT(DeskPlaces); ++I)
            if (Place->Asset == DeskPlaces[I].Asset && D->PlaceTargets.Contains(Place->Asset))
                Destination = I;
        const FString Name = DisplayName(SelectedId);
        Header(366, Name.Left(1).ToUpper(), Name,
               Resident && !Resident->Occupation.IsEmpty() ? Resident->Occupation : TEXT("职业未知"));
        Text(L + 20, Top + 86, 76, 40, TEXT("所在地点"), Teal);
        if (Destination != INDEX_NONE)
        {
            FString Address = PlaceName(Destination);
            if (Resident && !Resident->RoomId.IsEmpty())
                Address += TEXT(" · ") + Resident->RoomId + TEXT("室");
            Button(L + 108, Top + 90, 178, 32, Address + TEXT("   ›"), EAction::Room, false, Destination);
        }
        else
            Text(L + 110, Top + 86, 176, 40, Place && !Place->Name.IsEmpty() ? Place->Name : TEXT("未知"), Ink);
        Box(L + 16, Top + 133, 272, 44, FLinearColor(1, .81f, .38f));
        Text(L + 26, Top + 133, 78, 44, TEXT("当前动作"), Ink);
        const FString Phase = Activity(SelectedId);
        const bool HasGoal = Resident && !Resident->ActivityLabel.IsEmpty() &&
            Resident->ActivityLabel != TEXT("空闲") && Resident->ActivityLabel != Phase;
        Text(L + 110, Top + 133, 170, HasGoal ? 23 : 44, Phase, Ink, 11);
        if (HasGoal)
            Text(L + 110, Top + 155, 170, 20, TEXT("计划 · ") + Resident->ActivityLabel, Teal, 9);
        else if (Resident && Resident->ActivityProgress >= 0)
            Box(L + 110, Top + 171, 158 * Resident->ActivityProgress, 3, Teal, true);
        Text(L + 20, Top + 182, 250, 33, TEXT("近期公开对话"), Ink, 12);
        int32 Shown = 0;
        for (const auto &Speech : Town->PublicSpeech)
        {
            const bool Speaking = Speech.ActorId == SelectedId;
            if (!Speaking && Speech.TargetId != SelectedId)
                continue;
            const float Row = Top + 215 + 45 * Shown;
            const FString &Peer = Speaking ? Speech.TargetId : Speech.ActorId;
            const int32 Other = D->CastList.IndexOfByPredicate([&](const auto &R) { return R.Id == Peer; });
            const bool Link = Other != INDEX_NONE && Peer != SelectedId;
            if (Link && Area(L + 14, Row, 276, 44, EAction::Resident, Other, Peer))
                Box(L + 14, Row, 276, 44, Gold);
            Text(L + 20, Row, 78, 21, FString::Printf(TEXT("第 %d 步"), Speech.Tick), Teal, 10);
            FString Who = Speaking ? TEXT("公开发言") : TEXT("对方发言");
            if (Link)
                Who = FString(Speaking ? TEXT("对 ") : TEXT("来自 ")) + DisplayName(Peer) + TEXT("   ›");
            Text(L + 104, Row, 178, 21, Who, Teal, 10);
            Text(L + 20, Row + 20, 262, 23, Speech.Message, Ink);
            if (++Shown == 2)
                break;
        }
        if (!Shown)
            Text(L + 20, Top + 225, 264, 46, TEXT("暂无公开对话"), Teal, 11, true);
        if (Society.IsValid())
            Button(L + 174, Top + 184, 112, 28, TEXT("个人收支"), EAction::Society);
        if (Index != INDEX_NONE)
            Button(L + 156, Top + 311, 132, 38,
                   Index == D->Selected && D->Mode == 3 ? TEXT("跟拍中") : TEXT("跟拍居民"),
                   EAction::Resident, true, Index, SelectedId);
    }
    else if (SelectedRoom >= 0 && SelectedRoom < UE_ARRAY_COUNT(DeskPlaces))
    {
        const auto &Site = DeskPlaces[SelectedRoom];
        const FString PlaceId = LocationId();
        const auto *Match = Town->PublicPlaces.Find(PlaceId);
        TArray<int32, TInlineAllocator<6>> Present;
        for (int32 I = 0; Match && I < D->CastList.Num(); ++I)
        {
            const auto *R = Town->PublicResidents.Find(D->CastList[I].Id);
            if (R && R->LocationId == PlaceId)
                Present.Add(I);
        }
        const int32 Visible = FMath::Min(6, Present.Num());
        const float Height = 235 + 40 * FMath::Max(1, Visible);
        Header(Height, FString::Printf(TEXT("%02d"), SelectedRoom + 1), PlaceName(SelectedRoom),
               *Site.Room ? TEXT("室内空间") : TEXT("户外空间"));
        const bool Closed = Match && Match->bClosed, Dark = Match && Match->bPowerOutage;
        Box(L + 16, Top + 94, 272, 42, Closed || Dark ? Gold : Teal);
        const auto StatusColor = Closed || Dark ? Ink : White;
        Text(L + 16, Top + 94, 136, 42,
             !Match ? TEXT("干预未知") : Closed ? TEXT("临时关闭") : TEXT("无关停干预"), StatusColor, 11, true);
        Text(L + 152, Top + 94, 136, 42,
             !Match ? TEXT("供电未知") : Dark ? TEXT("停电") : TEXT("未报告停电"), StatusColor, 11, true);
        Text(L + 20, Top + 139, 260, 35,
             !Match ? FString(TEXT("在场居民未知"))
                    : FString::Printf(TEXT("在场居民   %d 人%s"), Present.Num(),
                                      Visible < Present.Num() ? TEXT("   ·   显示前六位") : TEXT("")), Ink, 12);
        if (!Visible)
            Text(L + 16, Top + 174, 272, 38, TEXT("暂无在场记录"), Teal, 11, true);
        for (int32 I = 0; I < Visible; ++I)
        {
            const int32 Index = Present[I];
            const FString &Id = D->CastList[Index].Id;
            const float Row = Top + 174 + I * 40;
            const bool Hover = Area(L + 14, Row, 276, 38, EAction::Resident, Index, Id);
            Box(L + 14, Row, 276, 38, Hover ? Gold : White);
            Text(L + 24, Row, 138, 38, DisplayName(Id), Ink, 12);
            const FString &Action = Town->PublicResidents.FindChecked(Id).Action;
            Text(L + 164, Row, 98, 38, Action.IsEmpty() ? TEXT("未知") : Label(Action), Teal, 10, true);
            Text(L + 262, Row, 24, 38, TEXT("›"), Teal, 14, true);
        }
        Button(L + 156, Top + Height - 55, 132, 38, TEXT("导演工作台"), EAction::Workbench, true);
    }
}
else
