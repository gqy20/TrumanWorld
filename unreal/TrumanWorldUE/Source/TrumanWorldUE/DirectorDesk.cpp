#include "DirectorDesk.h"
#include "Dom/JsonObject.h"
#include "ResidentLabels.h"
#include "ResidentTree.h"
#include "ResidentMotion.h"
#include "TownDirector.h"
#include "SandboxGameMode.h"
#include "Animation/SkeletalMeshActor.h"
#include "Camera/CameraActor.h"
#include "Camera/CameraComponent.h"
#include "Brushes/SlateRoundedBoxBrush.h"
#include "Rendering/DrawElements.h"
#include "Styling/CoreStyle.h"
#include "GameFramework/PlayerController.h"
#include "Framework/Application/SlateApplication.h"
#include "Fonts/FontMeasure.h"
#include "Engine/LocalPlayer.h"
#include "Engine/GameViewportClient.h"
#include "SceneView.h"
#include "Containers/StringConv.h"

namespace
{
float DeskScale(const FVector2D &Size)
{
    return FMath::Min(Size.X / 1040., Size.Y / 630.);
}

struct FDeskPlace
{
    const TCHAR *Asset, *Room, *Title;
};
const FDeskPlace DeskPlaces[] = {{TEXT("cafe.corner"), TEXT("Cafe"), TEXT("海湾咖啡馆")},
                                 {TEXT("home.row"), TEXT("Home"), TEXT("海滨住宅")},
                                 {TEXT("home.central"), TEXT("Flat"), TEXT("中央公寓")},
                                 {TEXT("office.midrise"), TEXT("Office"), TEXT("办公楼")},
                                 {TEXT("clinic.corner"), TEXT("Clinic"), TEXT("社区诊所")},
                                 {TEXT("mall.harbor"), TEXT("Mall"), TEXT("港湾商场")},
                                 {TEXT("civic.clock"), TEXT(""), TEXT("钟楼广场")}};
const TCHAR *DeskLenses[] = {TEXT(""),     TEXT("全景"), TEXT("自由"), TEXT("跟随"), TEXT("特写"),
                             TEXT("对话"), TEXT("室内"), TEXT("街景"), TEXT("自动")};

FString Label(const FString &Value)
{
    static const TMap<FString, FString> Labels = {
        {TEXT("alice"), TEXT("Alice")},     {TEXT("bob"), TEXT("Bob")},
        {TEXT("truman"), TEXT("楚门")},     {TEXT("spouse"), TEXT("Meryl")},
        {TEXT("friend"), TEXT("Marlon")},   {TEXT("neighbor"), TEXT("Lauren")},
        {TEXT("walk"), TEXT("步行")},       {TEXT("move"), TEXT("前往目的地")},
        {TEXT("idle"), TEXT("闲暇")},       {TEXT("work"), TEXT("工作")},
        {TEXT("rest"), TEXT("休息")},       {TEXT("talk"), TEXT("交谈")},
        {TEXT("drink"), TEXT("喝饮品")},    {TEXT("use_object"), TEXT("使用物品")},
        {TEXT("eat"), TEXT("用餐")},        {TEXT("sleep"), TEXT("睡眠")},
        {TEXT("think"), TEXT("思考")},      {TEXT("sit"), TEXT("就座")},
        {TEXT("queue"), TEXT("候位")},      {TEXT("listen"), TEXT("倾听")},
        {TEXT("read"), TEXT("阅读")},       {TEXT("phone"), TEXT("通话")},
        {TEXT("carry"), TEXT("搬运")},      {TEXT("jog"), TEXT("慢跑")},
        {TEXT("running"), TEXT("运行中")},  {TEXT("paused"), TEXT("已暂停")},
        {TEXT("created"), TEXT("待启动")}, {TEXT("stopped"), TEXT("已停止")},
        {TEXT("failed"), TEXT("运行失败")}, {TEXT("completed"), TEXT("已结束")}};
    if (const auto *Found = Labels.Find(Value.ToLower()))
        return *Found;
    return Value.Left(14);
}
} // namespace

FString UDirectorDesk::LocationId() const
{
    const auto *D = GetOwningPlayer()->GetHUD<ATownDirector>();
    if (D && D->Town.IsValid())
        for (const auto &Pair : D->Town->PublicPlaces)
            if (Pair.Value.Asset == DeskPlaces[SelectedRoom].Asset)
                return Pair.Key;
    return {};
}

const UDirectorDesk::FTarget *UDirectorDesk::Hit(const FVector2D &Point) const
{
    for (int32 I = Targets.Num() - 1; I >= 0; --I)
        if (Targets[I].Rect.IsInsideOrOn(Point))
            return &Targets[I];
    return nullptr;
}

int32 UDirectorDesk::NativePaint(const FPaintArgs &, const FGeometry &G, const FSlateRect &,
                                 FSlateWindowElementList &Out, int32 Layer, const FWidgetStyle &, bool) const
{
    const FTarget* PreviousHit = Hit(Pointer);
    const FString HoveredBubble = PreviousHit && PreviousHit->Action == EAction::Dialogue
                                      ? PreviousHit->Id : FString();
    Targets.Reset();
    auto *PC = GetOwningPlayer();
    auto *D = PC ? PC->GetHUD<ATownDirector>() : nullptr;
    if (!D || !D->Town.IsValid())
        return Layer;
    const auto *Town = D->Town.Get();
    const FVector2D Size = G.GetLocalSize();
    const float S = DeskScale(Size);
    if (S <= 0)
        return Layer;
    const float W = Size.X / S, H = Size.Y / S;
    const float FontScale = S * G.GetAccumulatedLayoutTransform().GetScale();
    if (FontScale <= 0)
        return Layer;
    const FLinearColor Ink(.009f, .046f, .056f, .96f), Teal(.022f, .105f, .117f), Gold(1, .64f, .092f),
        Paper(1, .943f, .81f), White(1, .985f, .923f), Muted(.58f, .78f, .76f), Mint(.22f, .87f, .58f);
    static const FSlateRoundedBoxBrush Round(FLinearColor::White, 10.f);
    static const FSlateRoundedBoxBrush Pill(FLinearColor::White);
    const auto Measure = FSlateApplication::Get().GetRenderer()->GetFontMeasureService();
    auto Geo = [&](float X, float Y, float B, float A) {
        return G.ToPaintGeometry(FVector2f(B, A), FSlateLayoutTransform(S, FVector2f(X * S, Y * S)));
    };
    auto Box = [&](float X, float Y, float B, float A, FLinearColor C, bool Oval = false) {
        FSlateDrawElement::MakeBox(Out, ++Layer, Geo(X, Y, B, A), Oval ? &Pill : &Round, ESlateDrawEffect::None,
                                   C);
    };
    auto Text = [&](float X, float Y, float B, float A, FString Str, FLinearColor C, float Pt = 11,
                    bool Center = false) {
        if (Str.IsEmpty())
            return;
        const auto Font = FCoreStyle::GetDefaultFontStyle(TEXT("Bold"), Pt);
        FVector2D Extent = Measure->Measure(Str, Font, FontScale);
        if (Extent.X > B * FontScale)
        {
            const int32 Width = FMath::FloorToInt(B * FontScale - Measure->Measure(TEXT("…"), Font, FontScale).X);
            if (Width < 0)
                return;
            int32 Count = Measure->FindLastWholeCharacterIndexBeforeOffset(Str, Font, Width, FontScale) + 1;
            if (Count && StringConv::IsHighSurrogate(Str[Count - 1]))
                --Count;
            Str.LeftInline(Count, EAllowShrinking::No);
            Str += TEXT("…");
            Extent = Measure->Measure(Str, Font, FontScale);
        }
        FSlateDrawElement::MakeText(
            Out, ++Layer, Geo(X + (Center ? (B - Extent.X / FontScale) * .5f : 0), Y + (A - Extent.Y / FontScale) * .5f, B, A),
            Str, Font, ESlateDrawEffect::None, C);
    };
    bool WorldTargets = true;
    auto Area = [&](float X, float Y, float B, float A, EAction Action = EAction::Block, int32 Index = 0,
                    FString Id = {}) {
        FBox2D R(FVector2D(X * S, Y * S), FVector2D((X + B) * S, (Y + A) * S));
        Targets.Add({R, Action, Index, MoveTemp(Id), WorldTargets});
        return R.IsInsideOrOn(Pointer);
    };
    auto Button = [&](float X, float Y, float B, float A, const FString &Title, EAction Action, bool On = false,
                      int32 I = 0, FString Id = {}) {
        const bool Hover = Area(X, Y, B, A, Action, I, MoveTemp(Id));
        Box(X, Y, B, A, On ? Gold : Hover ? FLinearColor(.05f, .21f, .22f) : Teal, true);
        Text(X, Y, B, A, Title, On ? Ink : White, 11, true);
    };
    auto Card = [&](float X, float Y, float B, float A) {
        Area(X, Y, B, A);
        Box(X, Y + 3, B, A, FLinearColor(0, 0, 0, .24f));
        Box(X, Y, B, A, Ink);
    };
    int32 VX, VY;
    PC->GetViewportSize(VX, VY);
    // All markers in this paint share the same camera and constrained viewport.
    FSceneViewProjectionData View;
    const auto *Player = PC->GetLocalPlayer();
    const bool HasView = VX > 0 && VY > 0 && Player && Player->ViewportClient &&
                         Player->GetProjectionData(Player->ViewportClient->Viewport, View);
    const FMatrix Projection = HasView ? View.ComputeViewProjectionMatrix() : FMatrix::Identity;
    auto Project = [&](const FVector &World, FVector2D &P) {
        if (!HasView || !FSceneView::ProjectWorldToScreen(World, View.GetConstrainedViewRect(), Projection, P) ||
            !PC->PostProcessWorldToScreen(World, P, false))
            return false;
        P = FVector2D(P.X * W / VX, P.Y * H / VY);
        return P.X > 0 && P.X < W && P.Y > 0 && P.Y < H;
    };
    #include "GameMenu.inl"
    const bool Live = Town->LiveTick >= 0;
    auto DisplayName = [&](const FString &Id) -> FString {
        const auto *Profile = Town->PublicResidents.Find(Id);
        return Profile && !Profile->Name.IsEmpty() ? Profile->Name : FString(TEXT("未具名居民"));
    };
    auto Activity = [&](const FString& Id) -> FString {
        const auto* Profile = Town->PublicResidents.Find(Id);
        if (!Profile)
            return TEXT("未知");
        const auto* Run = Town->Executions.FindRef(Id).Get();
        const FString& Goal = Profile->ActivityLabel;
        if (Run && Run->Motion.IsValid())
        {
            switch (Run->DesiredPhase())
            {
            case EResidentPhase::Wait:
                if (Run->Blocked) return TEXT("通行受阻");
                if (Run->Motion->Paused) return TEXT("已暂停");
                return Goal.StartsWith(TEXT("等待")) ? Goal : FString(TEXT("排队候位"));
            case EResidentPhase::Rise: return TEXT("起身中");
            case EResidentPhase::Approach:
                return Goal.StartsWith(TEXT("前往")) ? Goal : FString(TEXT("走向目标"));
            case EResidentPhase::Sit: return TEXT("入座中");
            default: break;
            }
        }
        return Goal.IsEmpty() || Goal == TEXT("空闲") ? Label(Profile->Action) : Goal;
    };
    auto PlaceName = [&](int32 Index) -> FString {
        const auto &Site = DeskPlaces[Index];
        for (const auto &Pair : Town->PublicPlaces)
            if (Pair.Value.Asset == Site.Asset && !Pair.Value.Name.IsEmpty())
                return Pair.Value.Name;
        return Site.Title;
    };
    const FString Room = Town->ActiveInterior();
    const bool Wide = Room.IsEmpty() && (D->Mode == 1 || D->Mode == 2 || D->Mode == 7);
    if (Wide)
    {
        for (int32 I = 0; I < UE_ARRAY_COUNT(DeskPlaces); ++I)
        {
            const auto &Place = DeskPlaces[I];
            const FVector *Pos = D->PlaceTargets.Find(Place.Asset);
            FVector2D P;
            if (!Pos || !Project(*Pos + FVector(0, 0, 120), P))
                continue;
            const bool Hover = Area(P.X - 44, P.Y - 33, 88, 69, EAction::Room, I);
            if (Hover || Panel == EAction::Places)
            {
                const float Left = FMath::Clamp(float(P.X) - 49, 0.f, W - 98);
                const float Top = FMath::Max(float(P.Y) - 33, 0.f);
                Box(Left, Top, 98, 26, Gold, true);
                Text(Left, Top, 98, 26, PlaceName(I), Ink, 10, true);
            }
            Box(P.X - 4, P.Y - 4, 8, 8, Gold, true);
        }
    }
    struct FAnchor
    {
        int32 Index;
        FVector2D Head;
        bool Hover;
        bool Focus;
        float Height;
    };
    TArray<FAnchor> Anchors;
    for (int32 I = 0; I < D->CastList.Num(); ++I)
    {
        auto *Actor = D->ActorAt(I);
        if (!Actor || Actor->IsHidden())
            continue;
        FVector2D Head, Feet;
        if (!Project(Actor->GetActorLocation() + FVector(0, 0, 165), Head) ||
            !Project(Actor->GetActorLocation(), Feet))
            continue;
        const float B = FMath::Clamp(float(FVector2D::Distance(Head, Feet) * .42), 14.f, 58.f);
        const bool Hover = Area(Head.X - B, Head.Y - 10, 2 * B, FMath::Max(26., Feet.Y - Head.Y + 10),
                                EAction::Resident, I, D->CastList[I].Id);
        Anchors.Add({I, Head, Hover || HoveredBubble == D->CastList[I].Id, I == D->Selected,
                     float(FVector2D::Distance(Head, Feet))});
    }
    WorldTargets = false;
    Card(18, 16, 205, 42);
    Text(32, 16, 88, 42, TEXT("海湾小镇"), Gold, 14);
    const auto& Society = Town->TownSociety;
    if (Society.IsValid())
    {
        Card(231, 16, 112, 42);
        Button(236, 21, 102, 32, TEXT("小镇社会"), EAction::Society, Panel == EAction::Society);
    }
    const bool Stale = Live && Town->bLiveStale;
    Box(124, 33, 8, 8, Stale ? Gold : Mint, true);
    Text(140, 16, 80, 42, !Live ? TEXT("离线快照") : Stale ? TEXT("连接中断") : Label(D->LiveStatus), White, 10);
    if (Live)
    {
        const bool Running = D->LiveStatus == TEXT("RUNNING");
        const bool Paused = D->LiveStatus == TEXT("PAUSED") || D->LiveStatus == TEXT("CREATED");
        const bool Ready = CanSubmit() && (Running || Paused);
        const bool Feedback = TimeOrder && (!Pending.IsEmpty() || FPlatformTime::Seconds() - SentAt < 6.);
        Card(18, 68, 268, Feedback ? 113 : 88);
        auto Control = [&](float Left, float Top, float Width, const FString &Title, EAction Action, int32 Index,
                           bool Enabled, bool Active = false) {
            if (Enabled)
                Button(Left, Top, Width, 32, Title, Action, Active, Index);
            else
                Text(Left, Top, Width, 32, Title, Active ? Gold : Muted, 10, true);
        };
        Control(26, 76, 82, Running ? TEXT("暂停") : TEXT("继续"), EAction::Clock, Running ? 0 : 1, Ready);
        Control(113, 76, 82, TEXT("单步"), EAction::Clock, 2, Ready && Paused);
        Text(198, 76, 80, 32, FString::Printf(TEXT("%g ×"), Town->LiveSpeed), Mint, 13, true);
        for (int32 I = 0; I < 6; ++I)
        {
            const int32 Rate = 1 << I;
            Control(26 + I * 43, 115, 39, FString::Printf(TEXT("%g"), Rate * .25), EAction::Speed, Rate,
                    Ready, FMath::IsNearlyEqual(Town->LiveSpeed, Rate * .25f));
        }
        if (Feedback)
            Text(28, 149, 248, 26, LastOrder + TEXT("  ·  ") + Receipt, Muted, 10, true);
    }
    if (FullDesk && Panel==EAction::Workbench)
    {
        Card(18,190,268,119);
        Text(32,196,228,25,TEXT("环境与资源  /  每日可补给一次"),Gold,11);
        const TCHAR* Choices[]={TEXT("晴朗"),TEXT("阴天"),TEXT("下雨"),TEXT("补样品")};
        for (int32 I=0;I<4;++I)
            Button(26+I*64,227,60,32,Choices[I],EAction::Menu,I==(Town->Raining ? 2 : Town->Overcast ? 1 : 0),260+I);
        Text(31,264,238,33,MenuMessage,Muted,11);
    }
    const int32 Minutes = FMath::RoundToInt(Town->LastHour * 60.f) % 1440;
    const FString Time = Live          ? D->LiveClock
                         : Minutes < 0 ? TEXT("--:--")
                                       : FString::Printf(TEXT("%02d:%02d"), Minutes / 60, Minutes % 60);
    Card(W / 2 - 127, 16, 254, 42);
    Text(W / 2 - 114, 16, 48, 42, Town->Raining ? TEXT("下雨") : Town->Overcast ? TEXT("阴天") : TEXT("晴朗"), Gold, 11, true);
    Text(W / 2 - 64, 16, 76, 42, Time, White, 15, true);
    Text(W / 2 + 14, 16, 104, 42,
         Live ? FString::Printf(TEXT("步数  %d"), Town->LiveTick)
              : FString::Printf(TEXT("%d 位居民"), D->CastList.Num()),
         Muted, 11, true);
    Card(W - 137, 16, 119, 42);
    static const TCHAR* LabelModes[] = {TEXT("沉浸"), TEXT("观察"), TEXT("导演")};
    Card(W - 370, 16, 93, 42);
    Button(W - 365, 21, 83, 32, FString(LabelModes[LabelMode]) + TEXT("  ›"), EAction::Labels, LabelMode > 0);
    Card(W - 269, 16, 124, 42);
    Button(W - 264, 21, 114, 32, TEXT("导演工作台"), EAction::Workbench, Panel == EAction::Workbench);
    if (FullDesk) Button(W-132,21,109,32,TEXT("返回小镇"),EAction::Menu,true,88);
    else Button(W - 132, 21, 109, 32, TEXT("操作指南  ?"), EAction::Help, Panel == EAction::Help);
    const float Y = H - 65, X = FMath::Max(285.f, W / 2 - 241);
    Card(X, Y, 482, 47);
    for (int32 I = 1; I <= 8; ++I)
        Button(X + 6 + (I - 1) * 59, Y + 6, 56, 35, DeskLenses[I], EAction::Lens, D->Mode == I, I);
    Card(W - 192, Y, 174, 47);
    Button(W - 186, Y + 6, 78, 35, TEXT("居民"), EAction::People, Panel == EAction::People);
    Button(W - 103, Y + 6, 79, 35, TEXT("地点"), EAction::Places, Panel == EAction::Places);
    const float NY = News ? H - 144 : H - 65;
    Card(18, NY, 253, H - 18 - NY);
    Text(32, NY, 90, 43, TEXT("小镇动态"), Gold, 12);
    Button(127, NY + 7, 88, 29, TEXT("时间线"), EAction::Timeline, Panel == EAction::Timeline);
    Button(222, NY + 7, 39, 29, News ? TEXT("−") : TEXT("+"), EAction::News);
    if (News)
    {
        if (Live && !D->StoryLines.IsEmpty())
        {
            const int32 Start = FMath::Max(0, D->StoryLines.Num() - 3);
            for (int32 I = 0; Start + I < D->StoryLines.Num(); ++I)
                Text(32, NY + 42 + 24 * I, 225, 23, D->StoryLines[Start + I], I ? Muted : White, 10);
        }
        else if (D->CastList.IsValidIndex(D->Selected))
        {
            const auto &R = D->CastList[D->Selected];
            Text(32, NY + 42, 225, 23, DisplayName(R.Id) + TEXT("   /   ") + Activity(R.Id), White, 10);
            Text(32, NY + 66, 225, 23, Live ? TEXT("暂无公开动态") : TEXT("快照仅供观察，世界未推进"), Muted, 10);
        }
    }
#include "DirectorDetails.inl"
    if (Panel == EAction::Dialogue && DialoguePages.IsValidIndex(TurnPage))
    {
        const float L = W - 382, Top = 76;
        Card(L, Top, 364, 328);
        Text(L + 18, Top, 280, 46, DisplayName(DialogueId) + TEXT("   ·   公开对话"), Gold, 13);
        Button(L + 318, Top + 7, 34, 32, TEXT("×"), EAction::Close);
        Box(L + 6, Top + 46, 352, 224, Paper);
        TArray<FString> Lines;
        DialoguePages[TurnPage].ParseIntoArrayLines(Lines);
        for (int32 I = 0; I < Lines.Num(); ++I)
            Text(L + 19, Top + 55 + I * 25, 326, 25, Lines[I], Ink, 12);
        Button(L + 12, Top + 280, 86, 34, TEXT("上一页"), EAction::TurnPage, false, -1);
        Text(L + 98, Top + 280, 168, 34, FString::Printf(TEXT("%d / %d"), TurnPage + 1,
             DialoguePages.Num()), White, 11, true);
        Button(L + 266, Top + 280, 86, 34, TEXT("下一页"), EAction::TurnPage, false, 1);
    }
    else if (Panel == EAction::Workbench)
    {
#include "DirectorWorkbench.inl"
    }
    else if (Panel == EAction::Society)
    {
#include "DirectorSociety.inl"
    }
    else if (Panel == EAction::Timeline)
    {
#include "DirectorTimeline.inl"
    }
    else if (Panel == EAction::History)
    {
#include "DirectorHistory.inl"
    }
    else if (Panel != EAction::Close)
    {
        const float L = W - 278, Top = 76;
        const bool People = Panel == EAction::People, Help = Panel == EAction::Help;
        const int32 Count = People ? D->CastList.Num() : UE_ARRAY_COUNT(DeskPlaces);
        const int32 Pages = FMath::Max(1, (Count + 6) / 7);
        const int32 Start = People ? FMath::Min(Page, Pages - 1) * 7 : 0;
        const int32 N = Help ? 6 : FMath::Min(7, Count - Start);
        const float A = 60 + N * 46 + (Pages > 1 ? 43 : 0);
        Card(L, Top, 260, A);
        Text(L + 16, Top, 186, 46,
             Help     ? TEXT("操作指南")
             : People ? TEXT("小镇居民")
                      : TEXT("地点一览"),
             White, 13);
        Button(L + 216, Top + 7, 34, 32, TEXT("×"), EAction::Close);
        Box(L + 5, Top + 46, 250, A - 51, Paper);
        static const TCHAR *Tips[] = {TEXT("左键    选择居民或地点"),        TEXT("右键拖动    旋转镜头"),
                                      TEXT("中键拖动    平移镜头"),          TEXT("滚轮    调整视野"),
                                      TEXT("1–8  镜头   H  电影模式"), TEXT("Tab  跟随   右上角切换标签")};
        for (int32 I = 0; I < N; ++I)
        {
            const int32 Index = I + Start;
            const float Row = Top + 52 + 46 * I;
            if (Help)
            {
                Text(L + 20, Row, 228, 43, Tips[I], Ink, 11);
                continue;
            }
            const bool Selected =
                People ? Index == D->Selected : !Room.IsEmpty() && Room == DeskPlaces[Index].Room;
            const FString Id = People ? D->CastList[Index].Id : FString();
            const bool Hover = Area(L + 11, Row, 238, 42, People ? EAction::Resident : EAction::Room, Index, Id);
            if (Hover || Selected)
                Box(L + 11, Row, 238, 42, Hover ? Gold : FLinearColor(1, .80f, .35f));
            Box(L + 20, Row + 7, 28, 28, Teal, true);
            Text(L + 20, Row + 7, 28, 28, FString::FromInt(Index + 1), Gold, 10, true);
            Text(L + 57, Row, 107, 42, People ? DisplayName(Id) : PlaceName(Index),
                 Ink, 12);
            Text(L + 166, Row, 74, 42,
                 People ? Activity(D->CastList[Index].Id)
                        : FString(Selected     ? TEXT("当前")
                                  : Index == 6 ? TEXT("定位")
                                               : TEXT("进入")),
                 Teal, 10, true);
        }
        if (Pages > 1)
        {
            Button(L + 14, Top + A - 43, 76, 32, TEXT("上一页"), EAction::Page, false, -1);
            Text(L + 90, Top + A - 43, 80, 32, FString::Printf(TEXT("%d / %d"), Start / 7 + 1, Pages), Ink, 10,
                 true);
            Button(L + 170, Top + A - 43, 76, 32, TEXT("下一页"), EAction::Page, false, 1);
        }
    }
#include "DirectorLabels.inl"
    return Layer;
}

void UDirectorDesk::Activate(const FTarget &Target)
{
    auto *D = GetOwningPlayer()->GetHUD<ATownDirector>();
    if (!D || !D->Town.IsValid())
        return;
    if (Target.Action == EAction::Menu)
    {
        if (Target.Index==89) ChoosePerson(Target.Id);
        else MenuInput(Target.Index);
        return;
    }
    if (Target.Action != EAction::Submit && Target.Action != EAction::Review &&
        Target.Action != EAction::Block && Target.Action != EAction::News)
        bReview = false;
    if (Target.Action != EAction::ConfirmCancel && Target.Action != EAction::Block)
        CancelId.Reset();
    if (D->Town.IsValid() && D->Town->LotLayer && Target.Action != EAction::Block &&
        Target.Action != EAction::LotView)
        D->Town->ShowLotLayer(FString(), 0);
    switch (Target.Action)
    {
    case EAction::Labels:
        LabelMode = (LabelMode + 1) % 3;
        break;
    case EAction::Dialogue:
    {
        const auto* Current = D->Town->PublicSpeech.FindByPredicate([&](const auto& Turn) {
            return Turn.ActorId == Target.Id && Turn.Tick == D->Town->PublicTick;
        });
        if (!Current)
            break;
        DialoguePages.Reset();
        DialogueId = Target.Id;
        TurnPage = 0;
        for (const auto& Speech : D->Town->PublicSpeech)
        {
            if (Current->ConversationId.IsEmpty() ? &Speech != Current
                                                  : Speech.ConversationId != Current->ConversationId)
                continue;
            const auto* Actor = D->Town->PublicResidents.Find(Speech.ActorId);
            const FString Title = FString::Printf(TEXT("第 %d 步   %s"), Speech.Tick,
                Actor ? *Actor->Name : TEXT("居民"));
            for (const auto& Body : ResidentLabels::Pages(Speech.Message, 18, 7))
                DialoguePages.Add(Title + TEXT("\n") + Body);
        }
        if (!DialoguePages.IsEmpty())
            Panel = EAction::Dialogue;
        break;
    }
    case EAction::TurnPage:
        TurnPage = FMath::Clamp(TurnPage + Target.Index, 0, DialoguePages.Num() - 1);
        break;
    case EAction::Lens:
        D->SelectMode(Target.Index);
        break;
    case EAction::Room: {
        if (Target.Index < 0 || Target.Index >= UE_ARRAY_COUNT(DeskPlaces))
            break;
        const auto &Place = DeskPlaces[Target.Index];
        if (!D->PlaceTargets.Contains(Place.Asset))
            break;
        Panel = EAction::Room;
        SelectedRoom = Target.Index;
        if (*Place.Room)
        {
            if (D->Town->ShowInterior(Place.Room))
                D->SelectMode(6);
        }
        else
        {
            D->SelectMode(2);
            const FVector Aim = D->PlaceTargets.FindChecked(Place.Asset);
            D->Camera->SetActorLocationAndRotation(Aim + FVector(-630, 0, 570), FVector(630, 0, -570).Rotation());
        }
        UE_LOG(LogTemp, Display, TEXT("TW_DESK_PLACE asset=%s"), Place.Asset);
        break;
    }
    case EAction::Resident: {
        const int32 Index = D->CastList.IndexOfByPredicate([&](const auto &R) { return R.Id == Target.Id; });
        if (Index != INDEX_NONE)
        {
            D->Selected = Index;
            SelectedId = Target.Id;
            Panel = EAction::Resident;
            D->SelectMode(3);
        }
        break;
    }
    case EAction::Destination:
        SelectedRoom = (SelectedRoom + UE_ARRAY_COUNT(DeskPlaces) + Target.Index) % UE_ARRAY_COUNT(DeskPlaces);
        break;
    case EAction::Intervention:
        bOutage = Target.Index == 1;
        break;
    case EAction::Duration:
        DurationTicks = Target.Index;
        break;
    case EAction::Review:
        bReview = !bReview && CanSubmit();
        ReviewLocation = bReview ? LocationId() : FString();
        break;
    case EAction::Submit:
        Submit(bOutage ? TEXT("power_outage") : TEXT("shutdown"));
        break;
    case EAction::Clock:
        Submit(Target.Index == 0 ? TEXT("pause") : Target.Index == 1 ? TEXT("resume") : TEXT("step"));
        break;
    case EAction::Speed:
        Submit(TEXT("speed"), Target.Index);
        break;
    case EAction::Cancel:
        CancelId = Target.Id;
        break;
    case EAction::ConfirmCancel:
        if (CancelId == Target.Id)
            Submit(TEXT("cancel"));
        CancelId.Reset();
        break;
    case EAction::HistoryPage:
        HistoryPage = Target.Index;
        break;
    case EAction::LotView:
        if (D->Town.IsValid() && D->Camera.IsValid())
            if (const auto* Lot = D->Town->Lots.Find(Target.Id))
            {
                D->SelectMode(2);
                const FVector Aim = Lot->Center + FVector(0,132,58);
                const FVector Eye = Aim + FVector(-480,0,424);
                D->Camera->SetActorLocationAndRotation(Eye,(Aim-Eye).Rotation());
                D->Town->ShowLotLayer(Target.Id,Target.Index);
            }
        break;
    case EAction::SocietyTab:
        SocietyTab = Target.Index;
        SocietyPage = 0;
        break;
    case EAction::SocietyPage:
        SocietyPage = Target.Index;
        break;
    case EAction::Society:
        Panel = Panel == EAction::Society ? EAction::Close : EAction::Society;
        SocietyTab = SocietyPage = 0;
        break;
    case EAction::TimelineFilter:
        Panel = EAction::Timeline;
        TimelineLink = Target.Index == 4 ? Target.Id : FString();
        TimelineFilter = Target.Index;
        TimelinePage = 0;
        break;
    case EAction::TimelinePage:
        TimelinePage = Target.Index;
        break;
    case EAction::History:
    case EAction::Timeline:
    case EAction::Workbench:
    case EAction::People:
    case EAction::Places:
    case EAction::Help:
    case EAction::Close:
        Panel = Panel == Target.Action ? EAction::Close : Target.Action;
        HistoryPage = TimelinePage = 0;
        Page = D->Selected / 7;
        break;
    case EAction::News:
        News = !News;
        break;
    case EAction::Page:
        Page = FMath::Clamp(Page + Target.Index, 0, FMath::Max(0, (D->CastList.Num() - 1) / 7));
        break;
    default:
        break;
    }
}

FReply UDirectorDesk::NativeOnMouseButtonDown(const FGeometry &G, const FPointerEvent &Event)
{
    Pointer = G.AbsoluteToLocal(Event.GetScreenSpacePosition());
    const auto *Target = Hit(Pointer);
    const auto Key = Event.GetEffectingButton();
    if (Key == EKeys::LeftMouseButton && Target)
        Activate(*Target);
    if (Key==EKeys::LeftMouseButton && !Target && IsPlayer() && !Switching && !Picking)
    {
        int32 VX,VY;
        GetOwningPlayer()->GetViewportSize(VX,VY);
        const auto Size=G.GetLocalSize();
        auto* D=GetOwningPlayer()->GetHUD<ATownDirector>();
        if (D && Size.X>0 && Size.Y>0)
        {
            Conversation=Journal=false;
            ObjectClick(*D,FVector2D(Pointer.X*VX/Size.X,Pointer.Y*VY/Size.Y));
        }
    }
    if ((!Target || Target->World) && (Key == EKeys::RightMouseButton || Key == EKeys::MiddleMouseButton))
    {
        Drag = Key;
        return FReply::Handled().CaptureMouse(TakeWidget());
    }
    return FReply::Handled();
}

FReply UDirectorDesk::NativeOnMouseMove(const FGeometry &G, const FPointerEvent &Event)
{
    const FVector2D Next = G.AbsoluteToLocal(Event.GetScreenSpacePosition());
    const FVector2D Delta = (Next - Pointer) / FMath::Max(.01f, DeskScale(G.GetLocalSize()));
    Pointer = Next;
    auto *D = GetOwningPlayer()->GetHUD<ATownDirector>();
    if (Drag.IsValid() && !Delta.IsNearlyZero() && D && D->Camera.IsValid() && D->Town.IsValid() &&
        D->Town->ActiveInterior().IsEmpty())
    {
        if (IsPlayer())
        {
            WalkYaw += Delta.X * .24;
            return FReply::Handled();
        }
        if (D->Mode != 2)
            D->SelectMode(2);
        auto Turn = D->Camera->GetActorRotation();
        if (Drag == EKeys::RightMouseButton)
        {
            Turn.Yaw += Delta.X * .24;
            Turn.Pitch = FMath::Clamp(Turn.Pitch - Delta.Y * .24, -89., -5.);
            D->Camera->SetActorRotation(Turn);
        }
        else
        {
            const FVector Eye = D->Camera->GetActorLocation();
            D->Camera->SetActorLocation(Eye +
                                        FRotator(0, Turn.Yaw, 0).RotateVector(FVector(Delta.Y, -Delta.X, 0)) *
                                            FMath::Max(.3, Eye.Z * .0015));
        }
    }
    return FReply::Handled();
}

FReply UDirectorDesk::NativeOnMouseButtonUp(const FGeometry &, const FPointerEvent &Event)
{
    if (Event.GetEffectingButton() != Drag)
        return FReply::Handled();
    Drag = FKey();
    return FReply::Handled().ReleaseMouseCapture();
}

void UDirectorDesk::NativeOnMouseCaptureLost(const FCaptureLostEvent &Event)
{
    Drag = FKey();
    Super::NativeOnMouseCaptureLost(Event);
}

FReply UDirectorDesk::NativeOnMouseWheel(const FGeometry &G, const FPointerEvent &Event)
{
    const FVector2D Local = G.AbsoluteToLocal(Event.GetScreenSpacePosition());
    auto *D = GetOwningPlayer()->GetHUD<ATownDirector>();
    const auto *T = Hit(Local);
    if (Panel == EAction::Society && T && !T->World && Event.GetWheelDelta() != 0)
    {
        const float Scale = DeskScale(G.GetLocalSize());
        const double Right = G.GetLocalSize().X - Local.X;
        if (Right >= 18 * Scale && Right <= 414 * Scale && Local.Y >= 76 * Scale && Local.Y <= 546 * Scale)
        {
            if (D && D->Town.IsValid()) D->Town->ShowLotLayer(FString(), 0);
            SocietyPage = FMath::Clamp(SocietyPage, 0, SocietyPages - 1);
            SocietyPage = FMath::Clamp(SocietyPage + (Event.GetWheelDelta() > 0 ? -1 : 1), 0, SocietyPages - 1);
        }
    }
    if (T && !T->World)
        return FReply::Handled();
    if (!D || !D->Town.IsValid() || !D->Camera.IsValid())
        return FReply::Handled();
    const float Factor = FMath::Pow(.89f, Event.GetWheelDelta());
    if (!D->Town->ActiveInterior().IsEmpty())
    {
        auto *Lens = D->Camera->GetCameraComponent();
        Lens->SetFieldOfView(FMath::Clamp(Lens->FieldOfView * Factor, 30.f, 90.f));
    }
    else
        D->Zoom = FMath::Clamp(D->Zoom * Factor, .36f, 1.65f);
    return FReply::Handled();
}
