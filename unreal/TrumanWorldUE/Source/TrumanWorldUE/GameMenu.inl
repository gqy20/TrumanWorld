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
    Box(24,22,234,50,Ink);
    Text(42,22,88,50,Hero ? TEXT("楚门") : Role==1 ? TEXT("观察者") : TEXT("导演"),Gold,15);
    Text(131,22,116,50,D->LiveClock,Paper,12);
    Button(W-146,24,120,40,TEXT("保存并返回"),EAction::Menu,false,60);
    if (Role==1)
    {
        Box(Mid-212,H-74,424,48,Ink);
        Text(Mid-207,H-74,414,48,TEXT("1 全岛    2 自由镜头    Tab 切换人物    8 自动跟拍"),White,12,true);
        return Layer;
    }
    const auto* Place = Town->PublicPlaces.Find(SelectedId);
    Box(Mid-320,H-121,640,102,Ink);
    Text(Mid-298,H-115,596,32,MenuMessage.IsEmpty() ? TEXT("选择地点后提交行动") : MenuMessage,Muted,12);
    Button(Mid-300,H-76,40,40,TEXT("<"),EAction::Menu,false,61);
    Text(Mid-257,H-76,150,40,Place ? Place->Name : TEXT("选择地点"),Paper,14,true);
    Button(Mid-104,H-76,40,40,TEXT(">"),EAction::Menu,false,62);
    Button(Mid-44,H-76,112,40,Hero ? TEXT("前往") : TEXT("停业 3 步"),EAction::Menu,true,63);
    Button(Mid+78,H-76,112,40,Hero ? TEXT("休息") : TEXT("断电 3 步"),EAction::Menu,false,64);
    Button(Mid+200,H-76,100,40,Hero ? TEXT("工作") : TEXT("全岛"),EAction::Menu,false,65);
    return Layer;
}
