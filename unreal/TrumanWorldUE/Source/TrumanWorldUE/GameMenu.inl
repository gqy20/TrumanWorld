// Share the director desk's scale, typography and hit testing.
if (MenuPage)
{
    WorldTargets = false;
    Area(0, 0, W, H);
    const float X = W * .055f, Y = H * .5f - 220;
    Box(X, Y + 5, 364, 440, FLinearColor(0,0,0,.22f));
    Box(X, Y, 364, 440, Ink);
    Box(X + 32, Y + 35, 32, 3, Gold);
    Text(X+76, Y+23, 250, 26, TEXT("TRUMAN   /   WORLD"), Gold, 11);
    const TCHAR* Headings[] = {TEXT(""), TEXT("海滨小镇"), TEXT("新建世界"), TEXT("选择身份"), TEXT("继续游戏")};
    Text(X+32, Y+58, 304, 60, Headings[MenuPage], Paper, 31);
    auto Option = [&](int32 Row, int32 Code, FString Label, bool Active = false) {
        const float Top = Y+171+Row*54;
        const bool Hover = Area(X+32,Top,300,45,EAction::Menu,Code);
        Box(X+32,Top,300,45,Active ? Gold : Hover ? FLinearColor(.05f,.22f,.23f) : Teal);
        Text(X+51,Top,246,45,Label,Active ? Ink : White,14);
        Text(X+295,Top,26,45,Active ? TEXT("◆") : TEXT("›"),Active ? Ink : Muted,14,true);
    };
    FString Tip;
    if (MenuPage == 1)
    {
        Tip = TEXT("一天从港湾的晨光开始。");
        Option(0,1,TEXT("新建世界"),Saves.IsEmpty());
        if (Saves.Num()) Option(1,2,TEXT("继续游戏"),true);
        else Text(X+51,Y+225,246,45,TEXT("暂无本地存档"),Muted,13);
        Option(2,3,TEXT("退出游戏"));
        Text(X+32,Y+377,300,30,TEXT("本地模拟    /    自动保存"),Mint,11);
    }
    else if (MenuPage == 2)
    {
        Tip = FString::Printf(TEXT("6 位核心居民   ·   %d 位普通居民"),Population-6);
        Option(0,6,TEXT("6 人     安静社区"),Population==6);
        Option(1,12,TEXT("12 人   海港街坊"),Population==12);
        Option(2,30,TEXT("30 人   繁忙小镇"),Population==30);
    }
    else if (MenuPage == 3)
    {
        Tip = Role==1 ? TEXT("自由跟拍，观察小镇生活。") :
              Role==2 ? TEXT("选择目的地，安排自己的行动。") : TEXT("临时停业或断电，观察居民反应。");
        Option(0,41,TEXT("观察者"),Role==1);
        Option(1,42,TEXT("楚门"),Role==2);
        Option(2,43,TEXT("导演"),Role==3);
    }
    else
    {
        const int32 First = Slot / 3 * 3;
        Tip = FString::Printf(TEXT("自动保存   ·   第 %d / %d 页"), First/3+1, (Saves.Num()+2)/3);
        if (First > 0) Button(X+254,Y+119,36,32,TEXT("<"),EAction::Menu,false,53);
        if (First+3 < Saves.Num()) Button(X+296,Y+119,36,32,TEXT(">"),EAction::Menu,false,54);
        for (int32 I=0; I<3 && First+I<Saves.Num(); ++I)
            Option(I,50+I,Saves[First+I],Slot==First+I);
    }
    Text(X+32,Y+119,300,34,MenuMessage.IsEmpty() ? Tip : MenuMessage,Muted,12);
    if (MenuPage!=1)
    {
        Button(X+32,Y+366,95,42,TEXT("返回"),EAction::Menu,false,4);
        Button(X+139,Y+366,193,42,MenuPage==3 ? TEXT("进入小镇") : TEXT("选择身份"),EAction::Menu,true,5);
    }
    return Layer;
}
if (Role)
{
    const bool Hero = Role==2;
    const float Mid = W*.5f;
    const auto* Site=Town->PublicPlaces.Find(HomeSite);
    const auto* Place=Town->PublicPlaces.Find(SelectedId);
    Box(22,20,250,54,Ink);
    Box(36,33,4,28,Gold);
    Text(52,21,79,52,D->LiveClock,Paper,17);
    Text(136,22,126,50,Hero && Site ? Site->Name : TEXT("海滨小镇"),Muted,12);
    Box(Mid-156,20,312,54,Ink);
    for (int32 I=1; I<=3; ++I)
        Button(Mid-148+(I-1)*100,28,96,38,I==1 ? TEXT("观察者") : I==2 ? TEXT("楚门") : TEXT("导演"),
               EAction::Menu,Role==I,70+I);
    Button(W-159,26,136,42,TEXT("保存并返回"),EAction::Menu,false,60);
    if (Role==1)
    {
        Box(Mid-212,H-74,424,48,Ink);
        Text(Mid-207,H-74,414,48,Switching ? TEXT("切换身份…") : TEXT("1 全岛    2 自由镜头    Tab 切换人物    8 自动跟拍"),White,12,true);
        return Layer;
    }
    if (Hero)
    {
        const auto* Near=Town->PublicPlaces.Find(NearbySite);
        Box(22,84,250,43,Ink);
        Text(37,84,225,43,TEXT("WASD 步行   /   右键环视"),Paper,12);
        Box(W-325,84,302,158,Ink);
        Text(W-305,94,265,32,FString::Printf(TEXT("调查笔记     /     %02d"),ClueCount),Gold,13);
        Text(W-305,130,265,29,ClueTitle.IsEmpty() ? TEXT("留意身边的异常") : ClueTitle,White,15);
        Text(W-305,164,265,31,ClueDetail.IsEmpty() ? TEXT("按 E 调查当前地点") : ClueDetail,Muted,12);
        Text(W-305,201,265,30,Finding.IsEmpty() ? TEXT("询问在场居民，核对线索") : Finding,Mint,12);
        Box(Mid-208,H-163,416,54,Ink);
        Button(Mid-198,H-155,175,38,TEXT("E    现场调查"),EAction::Menu,true,66);
        Button(Mid-13,H-155,211,38,Witness.IsEmpty() ? TEXT("暂无问话对象") : TEXT("F    询问 ")+WitnessName,EAction::Menu,false,67);
        if (Near && NearbySite!=HomeSite)
            Button(22,137,250,42,TEXT("到访  ·  ")+Near->Name,EAction::Menu,true,68);
    }
    else if (Place)
    {
        Box(W-298,85,275,94,Ink);
        Text(W-280,95,240,30,Place->Name,Gold,14);
        Text(W-280,130,240,32,Place->bPowerOutage ? TEXT("供电中断") : Place->bClosed ? TEXT("暂停开放") : TEXT("正常运行"),Paper,13);
    }
    Box(Mid-325,H-105,650,91,Ink);
    Text(Mid-302,H-101,604,30,MenuMessage.IsEmpty() ? (Hero ? TEXT("选择目的地，或在附近步行探索") : TEXT("选定地点后，干预将在世界推进时生效")) : MenuMessage,Muted,12);
    Button(Mid-305,H-66,40,38,TEXT("<"),EAction::Menu,false,61);
    Text(Mid-260,H-66,150,38,Place ? Place->Name : TEXT("选择地点"),Paper,14,true);
    Button(Mid-104,H-66,40,38,TEXT(">"),EAction::Menu,false,62);
    Button(Mid-44,H-66,112,38,Hero ? TEXT("前往") : TEXT("停业 3 步"),EAction::Menu,!Hero,63);
    Button(Mid+78,H-66,112,38,Hero ? TEXT("休息") : TEXT("断电 3 步"),EAction::Menu,false,64);
    Button(Mid+200,H-66,100,38,Hero ? TEXT("工作") : TEXT("全岛"),EAction::Menu,false,65);
    return Layer;
}
