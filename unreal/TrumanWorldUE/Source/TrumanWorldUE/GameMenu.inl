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
        const float Top = MenuPage==3 ? Y+158+Row*49 : Y+171+Row*54;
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
              Role==2 ? TEXT("选择目的地，安排自己的行动。") :
              Role==4 ? TEXT("进入小镇后，选择一位居民。") : TEXT("临时停业或断电，观察居民反应。");
        Option(0,41,TEXT("观察者"),Role==1);
        Option(1,42,TEXT("楚门"),Role==2);
        Option(2,43,TEXT("导演"),Role==3);
        Option(3,44,TEXT("居民"),Role==4);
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
    const bool Hero = IsPlayer();
    const float Mid = W*.5f;
    const auto* Site=Town->PublicPlaces.Find(HomeSite);
    const auto* Place=Town->PublicPlaces.Find(SelectedId);
    Box(22,20,250,54,Ink);
    Box(36,33,4,28,Gold);
    Text(52,21,79,52,D->LiveClock,Paper,17);
    Text(136,22,126,50,Hero && Site ? Site->Name : TEXT("海滨小镇"),Muted,12);
    Box(Mid-181,20,362,54,Ink);
    for (int32 I=1; I<=4; ++I)
        Button(Mid-173+(I-1)*87,28,84,38,I==1 ? TEXT("观察者") : I==2 ? TEXT("楚门") : I==3 ? TEXT("导演") : TEXT("居民"),
               EAction::Menu,Role==I,70+I);
    Button(W-263,26,88,42,PausedWorld ? TEXT("继续") : TEXT("暂停"),EAction::Menu,PausedWorld,81);
    Button(W-165,26,142,42,TEXT("保存并返回"),EAction::Menu,false,60);
    if (Picking)
    {
        WorldTargets=false;
        Area(0,0,W,H);
        const float X=Mid-204, Y=H*.5f-206;
        Card(X,Y,408,412);
        Text(X+24,Y+12,260,42,TEXT("选择一位居民"),Gold,19);
        Button(X+313,Y+15,74,32,TEXT("取消"),EAction::Menu,false,87);
        Text(X+24,Y+51,360,30,TEXT("接管后由你行动，离开时交还给居民。"),Muted,12);
        const int32 First=ListPage*6;
        for (int32 I=First; I<FMath::Min(First+6,Roster.Num()); ++I)
            Button(X+22,Y+89+(I-First)*43,364,38,Roster[I].Name,EAction::Menu,Roster[I].Id==Controlled,100+I);
        if (First>0) Button(X+22,Y+355,86,36,TEXT("上一页"),EAction::Menu,false,85);
        Text(X+114,Y+355,180,36,FString::Printf(TEXT("%d / %d   ·   %d 人"),ListPage+1,FMath::Max(1,(Roster.Num()+5)/6),Roster.Num()),Paper,12,true);
        if (First+6<Roster.Num()) Button(X+300,Y+355,86,36,TEXT("下一页"),EAction::Menu,false,86);
        return Layer;
    }
    if (Role==1)
    {
        Box(Mid-228,H-74,456,48,Ink);
        Text(Mid-224,H-74,448,48,Switching ? TEXT("切换身份…") : PausedWorld ? TEXT("世界暂停  ·  按 P 继续") : TEXT("1 全岛    2 自由镜头    Tab 切换人物    8 自动跟拍"),White,12,true);
        return Layer;
    }
    if (Hero)
    {
        const auto* Near=Town->PublicPlaces.Find(NearbySite);
        Card(22,84,229,194);
        Text(39,94,102,33,PlayerName,Paper,15);
        Text(145,94,99,33,Balance,Gold,13);
        Text(39,127,198,24,Work,Muted,11);
        const TCHAR* Labels[]={TEXT("精力"),TEXT("饥饿"),TEXT("社交")};
        for (int32 I=0; I<3; ++I)
        {
            const float Y=155+I*27;
            Text(39,Y,49,21,Labels[I],White,11);
            Box(87,Y+6,112,8,Teal,true);
            const float Value=FMath::Clamp(Vitals[I],0.f,100.f);
            if (Value>0) Box(87,Y+6,Value*1.12f,8,I==1 ? Gold : Mint,true);
            Text(207,Y,40,21,Vitals[I]<0 ? TEXT("—") : FString::FromInt(FMath::RoundToInt(Value)),Muted,10);
        }
        Text(39,238,196,30,Plan,Muted,11);
        Text(39,282,208,25,TEXT("WASD 步行   /   右键环视"),White,11);
        if (Entered || (OnSite && !PlayerRoom.IsEmpty()))
            Button(22,314,228,37,Entered ? TEXT("走出房间") : TEXT("进入  ·  ")+(Site ? Site->Name : PlayerRoom),EAction::Menu,true,80);
        else if (Near && NearbySite!=HomeSite)
            Button(22,314,228,37,TEXT("到访  ·  ")+Near->Name,EAction::Menu,true,68);

        const float R=W-314;
        Card(R,84,292,NotesOpen ? 263 : 152);
        Button(R+12,96,268,32,FString::Printf(TEXT("J    调查笔记   /   %02d   %s"),ClueCount,NotesOpen ? TEXT("收起") : TEXT("展开")),EAction::Menu,NotesOpen,78);
        Text(R+17,134,260,28,ClueTitle.IsEmpty() ? TEXT("留意身边的异常") : ClueTitle,Gold,14);
        Text(R+17,164,260,25,ClueDetail.IsEmpty() ? TEXT("按 E 调查当前地点") : ClueDetail,White,11);
        Text(R+17,194,260,28,Finding.IsEmpty() ? TEXT("询问在场居民，核对线索") : Finding,Mint,11);
        if (NotesOpen && Notebook.IsValidIndex(NoteIndex))
        {
            const FString& Line=Notebook[NoteIndex].Name;
            Text(R+17,230,260,25,Line.Left(17),Paper,11);
            Text(R+17,255,260,25,Line.Mid(17,18),Muted,11);
            Button(R+12,296,44,34,TEXT("<"),EAction::Menu,false,83);
            Button(R+62,296,168,34,Witness.IsEmpty() ? TEXT("保留线索") : TEXT("分享给 ")+WitnessName,EAction::Menu,true,77);
            Button(R+236,296,44,34,TEXT(">"),EAction::Menu,false,84);
        }
        if (!Reply.IsEmpty() && GetWorld()->GetTimeSeconds()-ReplyStart<14)
        {
            const FString Words=Reply.Left(FMath::Max(1,int((GetWorld()->GetTimeSeconds()-ReplyStart)*23)));
            Card(Mid-216,H-279,432,104);
            Text(Mid-198,H-273,395,27,Question.IsEmpty() ? TEXT("行动回应") : TEXT("我  ·  ")+Question,Gold,11);
            Text(Mid-198,H-242,395,27,Words.Left(24),White,13);
            Text(Mid-198,H-213,395,27,Words.Mid(24),White,13);
        }
        Card(Mid-325,H-163,650,54);
        Button(Mid-315,H-155,124,38,OnSite ? TEXT("E  调查现场") : TEXT("离开现场"),EAction::Menu,OnSite,66);
        Button(Mid-185,H-155,151,38,Witness.IsEmpty() ? TEXT("暂无近邻") : (NotesOpen && Notebook.Num() ? TEXT("F  追问 ") : TEXT("F  询问 "))+WitnessName,EAction::Menu,false,67);
        Button(Mid-28,H-155,54,38,TEXT("换人"),EAction::Menu,false,79);
        Button(Mid+32,H-155,135,38,TEXT("T  交谈"),EAction::Menu,!Witness.IsEmpty(),75);
        Button(Mid+173,H-155,142,38,TEXT("B  买咖啡"),EAction::Menu,HomeSite==ShopSite && OnSite,76);
    }
    else if (Place)
    {
        Box(W-298,85,275,94,Ink);
        Text(W-280,95,240,30,Place->Name,Gold,14);
        Text(W-280,130,240,32,Place->bPowerOutage ? TEXT("供电中断") : Place->bClosed ? TEXT("暂停开放") : TEXT("正常运行"),Paper,13);
    }
    Box(Mid-325,H-105,650,91,Ink);
    Text(Mid-302,H-101,604,30,PausedWorld ? TEXT("世界已暂停    ·    按 P 继续") : PendingInput ? TEXT("等待下一步结算…") : MenuMessage.IsEmpty() ? (Hero ? TEXT("选择目的地，或在附近步行探索") : TEXT("选定地点后，干预将在世界推进时生效")) : MenuMessage,Muted,12);
    Button(Mid-305,H-66,40,38,TEXT("<"),EAction::Menu,false,61);
    Text(Mid-260,H-66,150,38,Place ? Place->Name : TEXT("选择地点"),Paper,14,true);
    Button(Mid-104,H-66,40,38,TEXT(">"),EAction::Menu,false,62);
    Button(Mid-44,H-66,112,38,Hero ? TEXT("前往") : TEXT("停业 3 步"),EAction::Menu,!Hero,63);
    Button(Mid+78,H-66,112,38,Hero ? TEXT("休息") : TEXT("断电 3 步"),EAction::Menu,false,64);
    Button(Mid+200,H-66,100,38,Hero ? TEXT("工作") : TEXT("全岛"),EAction::Menu,false,65);
    return Layer;
}
