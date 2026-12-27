// Inside UDirectorDesk::NativePaint, sharing the map's click targets.
const float L = W - 414, Top = 76;
const auto FocusId = D->CastList.IsValidIndex(D->Selected) ? D->CastList[D->Selected].Id : FString();
const FString Filters[] = {TEXT("全部"), TEXT("交谈"), TEXT("行程"),
                           FocusId.IsEmpty() ? FString(TEXT("当前居民")) : DisplayName(FocusId)};
const auto& Kinds = StoryCamera::EventNames();
TArray<int32, TInlineAllocator<128>> Matches;
for (int32 I = 0; I < Town->PublicTimeline.Num(); ++I)
{
    const auto &Entry = Town->PublicTimeline[I];
    if (TimelineFilter == 4 && !StoryCamera::SameThread(TimelineLink, Entry.Link))
        continue;
    if (TimelineFilter == 1 && Entry.Kind != TEXT("speech") && !Entry.Kind.StartsWith(TEXT("conversation_")) &&
        Entry.Kind != TEXT("talk_rejected"))
        continue;
    if (TimelineFilter == 2 && !Entry.Kind.StartsWith(TEXT("move")))
        continue;
    if (TimelineFilter == 3 && (FocusId.IsEmpty() || (Entry.ActorId != FocusId && Entry.TargetId != FocusId)))
        continue;
    if (Kinds.Contains(Entry.Kind))
        Matches.Add(I);
}
const int32 Pages = FMath::Max(1, (Matches.Num() + 3) / 4);
const int32 Current = FMath::Clamp(TimelinePage, 0, Pages - 1);
Card(L, Top, 396, 470);
Text(L + 18, Top, 116, 48, TimelineFilter == 4 ? TEXT("剧情追踪") : TEXT("剧情时间线"), White, 14);
if (FullDesk && Town->PublicTimeline.Num())
{
    Button(L+166,Top+9,170,31,ReplayLines.Num() ? TEXT("结束回放") : TEXT("回放最近公开事件"),EAction::Menu,ReplayLines.Num()!=0,264);
    if (ReplayLines.Num())
    {
        const int32 RowIndex=FMath::Clamp(int32((GetWorld()->GetTimeSeconds()-ReplayStart)/2.5),0,ReplayLines.Num()-1);
        const auto& Frame=ReplayLines[RowIndex];
        Card(26,204,450,118);
        Text(42,213,415,29,Frame.Id,Gold,13);
        Text(42,249,415,32,Frame.Name,Paper,12);
        Text(42,285,415,25,FString::Printf(TEXT("公开事件回放   %d / %d    ·    场景时间不回退"),RowIndex+1,ReplayLines.Num()),Muted,10);
    }
}
else Text(L + 140, Top, 204, 48, FString::Printf(TEXT("本次观察    %d 条公开事件"), Matches.Num()), Muted, 10, true);
Button(L + 352, Top + 8, 34, 32, TEXT("×"), EAction::Close);
for (int32 I = 0; I < UE_ARRAY_COUNT(Filters); ++I)
    Button(L + 12 + 92 * I, Top + 49, I == 3 ? 108 : 86, 32, Filters[I], EAction::TimelineFilter,
           TimelineFilter == I, I);
Box(L + 6, Top + 91, 384, 326, Paper);
if (Matches.IsEmpty())
    Text(L + 18, Top + 219, 360, 52, !Live ? TEXT("连接 Live 查看居民剧情") : TEXT("暂无匹配的公开事件"),
         Teal, 12, true);
for (int32 I = 0; I < 4 && Matches.IsValidIndex(Current * 4 + I); ++I)
{
    const auto &Entry = Town->PublicTimeline[Matches[Current * 4 + I]];
    const float Row = Top + 97 + 79 * I;
    Box(L + 13, Row, 370, 75, White);
    Box(L + 23, Row + 12, 8, 8, Gold, true);
    const FString Stamp = Entry.Stamp.IsEmpty() ? FString() : Entry.Stamp + TEXT("   ·   ");
    Text(L + 40, Row + 1, 218, 28, Stamp + FString::Printf(TEXT("第 %d 步"), Entry.Tick), Teal, 10);
    Text(L + 258, Row + 1, 111, 28, Kinds.FindChecked(Entry.Kind), Ink, 10, true);
    auto Follow = [&](float XPos, const FString &Id) {
        const int32 Index = D->CastList.IndexOfByPredicate([&](const auto &R) { return R.Id == Id; });
        if (Index != INDEX_NONE)
            Button(XPos, Row + 30, 96, 24, DisplayName(Id), EAction::Resident, false, Index, Id);
    };
    if (Entry.ActorId.IsEmpty())
        Text(L + 23, Row + 30, 96, 24, TEXT("小镇公告"), Teal, 10, true);
    else
        Follow(L + 23, Entry.ActorId);
    if (Town->PublicResidents.Contains(Entry.TargetId) && Entry.TargetId != Entry.ActorId)
    {
        Text(L + 119, Row + 30, 24, 24, TEXT("›"), Teal, 14, true);
        Follow(L + 143, Entry.TargetId);
    }
    if (const auto *Place = Town->PublicPlaces.Find(Entry.LocationId))
        for (int32 J = 0; J < UE_ARRAY_COUNT(DeskPlaces); ++J)
            if (Place->Asset == DeskPlaces[J].Asset)
                Button(L + 256, Row + 30, 116, 24, PlaceName(J), EAction::Room, false, J);
    const bool CanTrace = !Entry.Link.IsEmpty() && TimelineFilter != 4;
    Text(L + 24, Row + 53, CanTrace ? 266 : 346, 22, Entry.Message, Ink, 10);
    if (CanTrace)
        Button(L + 300, Row + 52, 72, 22, TEXT("追踪"), EAction::TimelineFilter, false, 4, Entry.Link);
}
if (Current > 0)
    Button(L + 14, Top + 425, 93, 35, TEXT("较新"), EAction::TimelinePage, false, Current - 1);
Text(L + 108, Top + 425, 180, 35, FString::Printf(TEXT("第 %d / %d 页"), Current + 1, Pages), White, 11, true);
if (Current + 1 < Pages)
    Button(L + 289, Top + 425, 93, 35, TEXT("较早"), EAction::TimelinePage, false, Current + 1);
