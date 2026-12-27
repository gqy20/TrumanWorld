// Shared with the timeline's layout and hit testing in UDirectorDesk::NativePaint.
const float L = W - 414, Top = 76;
static const TCHAR *Tabs[] = {TEXT("经营"), TEXT("议事"), TEXT("契约"), TEXT("组织"), TEXT("空间")};
static const TCHAR *Sections[] = {TEXT("businesses"), TEXT("issues"), TEXT("contracts"), TEXT("organizations"), TEXT("projects")};
static const TCHAR *Links[] = {TEXT("business_id:"), TEXT("issue_id:"), TEXT("contract_id:"), TEXT("organization_id:"), TEXT("project_id:")};
static const TCHAR *Empty[] = {TEXT("暂无经营记录"), TEXT("暂无公共议题"), TEXT("暂无公开契约"), TEXT("暂无组织记录"), TEXT("尚无改造提案")};
const int32 Tab = FMath::Clamp(SocietyTab, 0, 4);
using FRows = TArray<TSharedPtr<FJsonValue>>;
auto Rows = [](const FJsonObject *Obj, const TCHAR *Key) -> const FRows & {
    static const FRows None;
    const FRows *Found = nullptr;
    return Obj && Obj->TryGetArrayField(Key, Found) && Found ? *Found : None;
};
auto Record = [](const FRows &List, int32 Index) -> const FJsonObject * {
    const TSharedPtr<FJsonObject> *Obj = nullptr;
    return List.IsValidIndex(Index) && List[Index] && List[Index]->TryGetObject(Obj) && Obj ? Obj->Get() : nullptr;
};
auto Field = [](const FJsonObject *Obj, const TCHAR *Key) {
    FString Value;
    if (Obj && Obj->TryGetStringField(Key, Value))
    {
        Value.ReplaceInline(TEXT("\n"), TEXT(" "));
        Value.ReplaceInline(TEXT("\r"), TEXT(" "));
    }
    return Value;
};
auto Money = [](const FJsonObject *Obj, const TCHAR *Key) -> FString {
    int64 Cents;
    if (!Obj || !Obj->TryGetNumberField(Key, Cents))
        return TEXT("—");
    return FString::Printf(TEXT("%s¥%lld.%02lld"), Cents < 0 ? TEXT("−") : TEXT(""),
                           FMath::Abs(Cents / 100), FMath::Abs(Cents % 100));
};
auto Number = [](const FJsonObject *Obj, const TCHAR *Key) -> FString {
    int32 Value;
    return Obj && Obj->TryGetNumberField(Key, Value) ? FString::FromInt(Value) : FString(TEXT("—"));
};
auto Term = [](const FString &Value) -> FString {
    static const TMap<FString, FString> Terms = {
        {TEXT("open"), TEXT("讨论中")}, {TEXT("voting"), TEXT("表决中")}, {TEXT("passed"), TEXT("已通过")},
        {TEXT("support"), TEXT("支持")}, {TEXT("oppose"), TEXT("反对")}, {TEXT("abstain"), TEXT("弃权")},
        {TEXT("loan"), TEXT("借贷")}, {TEXT("cooperation"), TEXT("合作")}, {TEXT("employment"), TEXT("雇佣")}, {TEXT("proposed"), TEXT("待回应")}, {TEXT("active"), TEXT("履行中")},
        {TEXT("fulfilled"), TEXT("已履行")}, {TEXT("rejected"), TEXT("未通过")},
        {TEXT("breached"), TEXT("已违约")}, {TEXT("compensated"), TEXT("已补偿")}};
    if (const FString *Translated = Terms.Find(Value))
        return *Translated;
    return Value.IsEmpty() ? FString(TEXT("—")) : Value;
};
auto Person = [&](float Left, float Row, float Width, const FString &Id) {
    const int32 Index = D->CastList.IndexOfByPredicate([&](const auto &R) { return R.Id == Id; });
    if (Index == INDEX_NONE)
        Text(Left, Row, Width, 26, DisplayName(Id), Teal, 10);
    else
        Button(Left, Row, Width, 26, DisplayName(Id), EAction::Resident, false, Index, Id);
};
auto Trace = [&](const FJsonObject *Obj, float Row) {
    const FString Id = Field(Obj, TEXT("id"));
    const FString Link = Links[Tab] + Id;
    if (!Id.IsEmpty() && Town->PublicTimeline.ContainsByPredicate([&](const auto &Entry) {
            return StoryCamera::SameThread(Link, Entry.Link) && StoryCamera::EventNames().Contains(Entry.Kind);
        }))
        Button(L + 292, Row, 78, 27, TEXT("追踪"), EAction::TimelineFilter, false, 4, Link);
};

// Extra pages keep every member or position reachable without shrinking the text.
const auto &Businesses = Rows(Society.Get(), TEXT("businesses"));
const auto &Source = Rows(Society.Get(), Sections[Tab]);
FRows Deals;
if (Tab == 2)
{
    // Show recent voluntary agreements before the standing employment contracts.
    for (bool Jobs : {false, true})
        for (int32 I = Source.Num() - 1; I >= 0; --I)
            if ((Field(Record(Source, I), TEXT("kind")) == TEXT("employment")) == Jobs)
                Deals.Add(Source[I]);
}
const auto &Items = Tab == 2 ? Deals : Source;
const TCHAR *Details = Tab == 1 ? TEXT("positions") : TEXT("members");
const int32 PerPage = Tab == 2 ? 2 : 1;
TArray<TPair<int32, int32>, TInlineAllocator<8>> Pages;
for (int32 I = 0; I < Items.Num(); I += PerPage)
{
    const int32 Count = Tab == 1 || Tab == 3 ? Rows(Record(Items, I), Details).Num() : 0;
    for (int32 Offset = 0; Offset < FMath::Max(1, Count); Offset += 6)
        Pages.Emplace(I, Offset);
}
SocietyPages = FMath::Max(1, Pages.Num());
const int32 Current = FMath::Clamp(SocietyPage, 0, SocietyPages - 1);
const int32 Start = Pages.IsEmpty() ? 0 : Pages[Current].Key;
const auto *Item = Record(Items, Start);
Card(L, Top, 396, 470);
Text(L + 18, Top, 127, 48, TEXT("小镇社会"), White, 14);
Text(L + 148, Top, 192, 48, Stale ? FString(TEXT("断线前记录")) :
     FString::Printf(TEXT("%s   ·   %d 条记录"), Tabs[Tab], Items.Num()), Stale ? Gold : Muted, 10, true);
Button(L + 352, Top + 8, 34, 32, TEXT("×"), EAction::Close);
for (int32 I = 0; I < UE_ARRAY_COUNT(Tabs); ++I)
    Button(L + 12 + 75 * I, Top + 49, 70, 32, Tabs[I], EAction::SocietyTab, Tab == I, I);
Box(L + 6, Top + 91, 384, 326, Paper);
if (Tab == 0)
{
    bool HasTraffic = false;
    if (Item)
    {
        Box(L + 14, Top + 99, 368, 106, Teal);
        Text(L + 26, Top + 102, 158, 35, Field(Item, TEXT("name")), White, 13);
        int32 Closing;
        const auto* Site = Town->PublicPlaces.Find(Field(Item, TEXT("location_id")));
        const bool Office = Site && Site->Asset == TEXT("office.midrise");
        if (!Office && Item->TryGetNumberField(TEXT("closing_hour"), Closing))
            Text(L + 186, Top + 102, 101, 35, FString::Printf(TEXT("%02d:00 打烊"), Closing), Muted, 10);
        Trace(Item, Top + 106);
        auto Highlight = [&](float Left, float Width, const TCHAR *Title, const FString &Value) {
            Text(L + Left, Top + 141, Width, 22, Title, Muted, 10);
            Text(L + Left, Top + 164, Width, 30, Value, Gold, 13);
        };
        Highlight(26, 143, TEXT("经营资金"), Money(Item, TEXT("balance")));
        if (Office)
            Highlight(174, 172, TEXT("业务类型"), TEXT("办公服务"));
        else
        {
            Highlight(174, 110, TEXT("单价"), Money(Item, TEXT("price")));
            Highlight(289, 81, TEXT("库存"), Number(Item, TEXT("stock")));
        }
        static const TCHAR *Captions[] = {TEXT("销售收入"), TEXT("经营成本"), TEXT("工资"), TEXT("欠薪")};
        static const TCHAR *Keys[] = {TEXT("sales"), TEXT("costs"), TEXT("wages"), TEXT("arrears")};
        for (int32 I = 0; I < 4; ++I)
        {
            Text(L + 14 + I * 92, Top + 210, 92, 23, Office && I == 0 ? TEXT("服务收入") : Captions[I], Teal, 10, true);
            Text(L + 14 + I * 92, Top + 233, 92, 29, Money(Item, Keys[I]), Ink, 11, true);
        }
        HasTraffic = !Office && Item->HasField(TEXT("visitors"));
        if (HasTraffic)
        {
            Text(L+24, Top+262, 350, 24, TEXT("到店  ")+Number(Item,TEXT("visitors"))+
                TEXT("      接待  ")+Number(Item,TEXT("served"))+TEXT("      流失  ")+Number(Item,TEXT("lost")), Ink, 11);
            Text(L+24, Top+286, 350, 24, TEXT("累计等候  ")+Number(Item,TEXT("wait_minutes"))+
                TEXT(" 分钟      外摆销售额  ")+Money(Item,TEXT("outdoor_sales")), Teal, 10);
        }
    }
    else
        Text(L + 18, Top + 148, 360, 52, Empty[Tab], Teal, 12, true);
    const FString FocusId = D->CastList.IsValidIndex(D->Selected) ? D->CastList[D->Selected].Id : FString();
    const auto &Residents = Rows(Society.Get(), TEXT("residents"));
    const FJsonObject *Account = nullptr;
    for (int32 I = 0; !FocusId.IsEmpty() && I < Residents.Num(); ++I)
        if (Field(Record(Residents, I), TEXT("id")) == FocusId)
        {
            Account = Record(Residents, I);
            break;
        }
    const float AccountTop = Top + (HasTraffic ? 316 : 268);
    Box(L + 14, AccountTop, 368, Top + 408 - AccountTop, White);
    Text(L + 26, AccountTop + 6, 126, 28, TEXT("居民收支"), Ink, 12);
    if (!FocusId.IsEmpty())
        Person(L + 262, AccountTop + 7, 108, FocusId);
    if (Account)
    {
        static const TCHAR *Captions[] = {TEXT("现金"), TEXT("收入"), TEXT("支出"), TEXT("待领工资")};
        static const TCHAR *Keys[] = {TEXT("cash"), TEXT("income"), TEXT("spent"), TEXT("arrears")};
        for (int32 I = 0; I < 4; ++I)
        {
            const float Left = L + 14 + I * 92;
            const float Row = AccountTop + (HasTraffic ? 37 : 55);
            Text(Left, Row, 92, 22, Captions[I], Teal, 10, true);
            Text(Left, Row + 22, 92, 26, Money(Account, Keys[I]), Ink, 11, true);
        }
    }
    else
        Text(L + 24, AccountTop + 37, 348, 48, FocusId.IsEmpty() ? TEXT("请选择居民") : TEXT("该居民暂无收支记录"), Teal, 11, true);
}
else if (!Item)
    Text(L + 18, Top + 219, 360, 52, Empty[Tab], Teal, 12, true);
else if (Tab == 4)
{
    const FString Id = Field(Item, TEXT("id"));
    const FString Phase = Field(Item, TEXT("status"));
    static const TMap<FString,FString> Phases = {
        {TEXT("proposed"),TEXT("待审议")},{TEXT("revised"),TEXT("已缩减")},
        {TEXT("approved"),TEXT("待施工")},{TEXT("building"),TEXT("施工中")},
        {TEXT("active"),TEXT("使用中")},{TEXT("stored"),TEXT("已收起")},
        {TEXT("rejected"),TEXT("未通过")},{TEXT("removed"),TEXT("已撤除")}};
    Box(L+14,Top+99,368,76,Teal);
    Text(L+25,Top+103,183,33,Field(Item,TEXT("name")),White,13);
    Text(L+203,Top+103,82,33,Phases.FindRef(Phase),Gold,11);
    Trace(Item,Top+105);
    Text(L+25,Top+137,337,30,Field(Item,TEXT("rights")) + TEXT("    /    ") +
        DisplayName(Field(Item,TEXT("proposer_id"))),Muted,10);
    Text(L+24,Top+178,350,24,Field(Item,TEXT("reason")),Ink,11);
    const FString Decision = Field(Item,TEXT("decision"));
    if (!Decision.IsEmpty())
    {
        const bool ModelAdvice = Field(Item,TEXT("source")) == TEXT("llm");
        Box(L+22,Top+204,68,22,ModelAdvice ? Mint : White,true);
        Text(L+22,Top+204,68,22,ModelAdvice ? TEXT("模型建议") : TEXT("规则建议"),Ink,10,true);
        Text(L+98,Top+203,277,24,Decision,Teal,10);
    }
    Text(L+24,Top+230,350,22,TEXT("预算  ")+Money(Item,TEXT("cost"))+
        TEXT("     已付  ")+Money(Item,TEXT("paid"))+TEXT("     人工  ")+Money(Item,TEXT("labor")),Teal,10);
    Text(L+24,Top+252,350,22,Number(Item,TEXT("width"))+TEXT(" × ")+Number(Item,TEXT("depth"))+
        TEXT(" cm     剩余通道  ")+Number(Item,TEXT("clearance"))+TEXT(" cm"),Teal,10);
    int32 SiteIndex;
    if (Item->TryGetNumberField(TEXT("site"), SiteIndex) && (SiteIndex == 0 || SiteIndex == 1))
        Text(L+24,Top+274,350,22,FString(SiteIndex == 1 ? TEXT("候选地 B") : TEXT("候选地 A"))+
            TEXT("      投诉  ")+Number(Item,TEXT("complaints"))+TEXT("      迁移  ")+Number(Item,TEXT("moves")),Ink,10);
    Text(L+24,Top+296,350,22,Id == TEXT("yard") ? FString(TEXT("私人庭院    无需公共表决")) :
        TEXT("赞成  ")+Number(Item,TEXT("support"))+TEXT("      反对  ")+Number(Item,TEXT("oppose"))+
        TEXT("      弃权  ")+Number(Item,TEXT("abstain")),Ink,11);
    const FString Worker = Field(Item,TEXT("worker_id"));
    Text(L+24,Top+318,350,22,TEXT("施工  ")+(Worker.IsEmpty()?FString(TEXT("待定")):DisplayName(Worker))+
        TEXT("    座位  ")+Number(Item,TEXT("seats"))+TEXT("    使用  ")+Number(Item,TEXT("visits"))+TEXT(" 人次"),Teal,10);
    const int32 ViewLayer = Town->SelectedLot == Id ? Town->LotLayer : 0;
    static const TCHAR* Notes[] = {TEXT("现场   ·   实际布置"),TEXT("黄色边界   ·   三处可用地块"),
        TEXT("方案预览   ·   不改变实际通行"),TEXT("白线   ·   保留通道一侧")};
    Text(L+24,Top+341,350,22,Notes[ViewLayer],Teal,10);
    static const TCHAR* Modes[] = {TEXT("看现场"), TEXT("地块"), TEXT("预览"), TEXT("通行")};
    for (int I=0; I<4; ++I)
        Button(L+16+92*I,Top+369,86,33,Modes[I],EAction::LotView,ViewLayer==I,I,Id);
}
else if (Tab == 2)
{
    for (int32 I = 0; I < PerPage && Items.IsValidIndex(Start + I); ++I)
    {
        const auto *Deal = Record(Items, Start + I);
        const float Row = Top + 99 + I * 158;
        Box(L + 14, Row, 368, 151, White);
        Text(L + 26, Row + 4, 145, 33, Term(Field(Deal, TEXT("kind"))) + TEXT("约定"), Ink, 13);
        Box(L + 176, Row + 7, 105, 27, Gold, true);
        Text(L + 176, Row + 7, 105, 27, Term(Field(Deal, TEXT("status"))), Ink, 10, true);
        Trace(Deal, Row + 7);
        const bool Job = Field(Deal, TEXT("kind")) == TEXT("employment");
        const FString From = Field(Deal, TEXT("from_id"));
        if (Job)
        {
            FString Employer = TEXT("未知雇主");
            for (int32 J = 0; J < Businesses.Num(); ++J)
                if (Field(Record(Businesses, J), TEXT("id")) == From)
                    Employer = Field(Record(Businesses, J), TEXT("name"));
            Text(L + 26, Row + 46, 111, 26, Employer, Teal, 10, true);
        }
        else
            Person(L + 26, Row + 46, 111, From);
        Text(L + 140, Row + 46, 26, 26, TEXT("›"), Teal, 14, true);
        Person(L + 169, Row + 46, 111, Field(Deal, TEXT("to_id")));
        Text(L + 26, Row + 80, 168, 29, (Job ? TEXT("每分钟   ") : TEXT("金额   ")) + Money(Deal, TEXT("amount")), Ink);
        if (!Job)
            Text(L + 198, Row + 80, 172, 29, TEXT("补偿   ") + Money(Deal, TEXT("compensation")), Ink);
        Text(L + 26, Row + 110, 344, 30, TEXT("到期   第 ") + Number(Deal, TEXT("due")) + TEXT(" 步"), Teal, 10);
    }
}
else
{
    const auto &List = Rows(Item, Details);
    const int32 Offset = Pages[Current].Value;
    Box(L + 14, Top + 99, 368, 119, White);
    Text(L + 26, Top + 102, 255, 35, Field(Item, Tab == 1 ? TEXT("title") : TEXT("name")), Ink, 13);
    Trace(Item, Top + 106);
    if (Tab == 1)
    {
        Text(L + 26, Top + 137, 110, 27, DisplayName(Field(Item, TEXT("proposer_id"))) + TEXT(" 提议"), Teal, 10);
        Text(L + 137, Top + 137, 111, 27, Term(Field(Item, TEXT("status"))), Ink, 11, true);
        Text(L + 249, Top + 137, 121, 27, TEXT("第 ") + Number(Item, TEXT("deadline")) + TEXT(" 步截止"), Teal, 10, true);
        const FLinearColor Colors[] = {Mint, FLinearColor(.99f, .31f, .19f), Muted};
        const TCHAR *Votes[] = {TEXT("support"), TEXT("oppose"), TEXT("abstain")};
        double Counts[3] = {};
        double Total = 0;
        for (int32 I = 0; I < 3; ++I)
        {
            Item->TryGetNumberField(Votes[I], Counts[I]);
            Counts[I] = FMath::Max(0., Counts[I]);
            Total += Counts[I];
            Box(L + 30 + 116 * I, Top + 176, 9, 9, Colors[I], true);
            Text(L + 46 + 116 * I, Top + 166, 88, 29, Term(Votes[I]) + TEXT("  ") + Number(Item, Votes[I]), Ink, 10);
        }
        Box(L + 26, Top + 198, 344, 8, Paper, true);
        float Left = L + 26;
        for (int32 I = 0; Total > 0 && I < 3; ++I)
            if (Counts[I] > 0)
            {
                const float Width = 344.f * Counts[I] / Total;
                Box(Left, Top + 198, Width, 8, Colors[I], true);
                Left += Width;
            }
        const FString Result = Field(Item, TEXT("result"));
        Text(L + 23, Top + 220, 350, 29, Result.IsEmpty() ? TEXT("居民立场") : TEXT("结果   ") + Term(Result), Teal, 10);
    }
    else
    {
        Text(L + 26, Top + 138, 344, 31, TEXT("目标   ") + Field(Item, TEXT("goal")), Teal);
        Text(L + 26, Top + 171, 344, 36, TEXT("共同资金   ") + Money(Item, TEXT("balance")), Ink, 12);
        Text(L + 23, Top + 220, 350, 29, FString::Printf(TEXT("成员与职责   ·   %d 人"), List.Num()), Teal, 10);
    }
    for (int32 I = 0; I < 6 && List.IsValidIndex(Offset + I); ++I)
    {
        const auto *Member = Record(List, Offset + I);
        const float Row = Top + 249 + 27 * I;
        Person(L + 21, Row, 97, Field(Member, TEXT("id")));
        if (Tab == 1)
        {
            Text(L + 119, Row, 64, 26, Term(Field(Member, TEXT("stance"))), Ink, 10, true);
            Text(L + 184, Row, 187, 26, Field(Member, TEXT("reason")), Teal, 10);
        }
        else
            Text(L + 133, Row, 235, 26, Term(Field(Member, TEXT("role"))), Ink, 11);
    }
    if (List.IsEmpty())
        Text(L + 23, Top + 278, 350, 32, Tab == 1 ? TEXT("暂无公开立场") : TEXT("暂无成员记录"), Teal, 11, true);
}
if (Current > 0)
    Button(L + 14, Top + 425, 93, 35, TEXT("上一页"), EAction::SocietyPage, false, Current - 1);
Text(L + 108, Top + 425, 180, 35, FString::Printf(TEXT("第 %d / %d 页"), Current + 1, SocietyPages), White, 11, true);
if (Current + 1 < SocietyPages)
    Button(L + 289, Top + 425, 93, 35, TEXT("下一页"), EAction::SocietyPage, false, Current + 1);
