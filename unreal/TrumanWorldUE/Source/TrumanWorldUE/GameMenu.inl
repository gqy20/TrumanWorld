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
    const TCHAR* Headings[] = {TEXT(""), TEXT("海滨小镇"), TEXT("新建世界"), TEXT("选择身份"), TEXT("我的世界"), TEXT("显示设置")};
    Text(X+32, Y+58, 304, 60, Headings[MenuPage], Paper, 31);
    auto Option = [&](int32 Row, int32 Code, FString Label, bool Active = false) {
        const float Top = MenuPage==1 ? Y+153+Row*52 : MenuPage==3 ? Y+158+Row*49 : Y+171+Row*54;
        const bool Hover = Area(X+32,Top,300,45,EAction::Menu,Code);
        Box(X+32,Top,300,45,Active ? Gold : Hover ? FLinearColor(.05f,.22f,.23f) : Teal);
        Text(X+51,Top,246,45,Label,Active ? Ink : White,14);
        Text(X+295,Top,26,45,Active ? TEXT("◆") : TEXT("›"),Active ? Ink : Muted,14,true);
    };
    FString Tip;
    if (LeavingMenu)
    {
        Text(X+32,Y+150,300,42,MenuMessage,Mint,15);
        return Layer;
    }
    if (MenuPage == 1)
    {
        Tip = Saves.Num() ? TEXT("欢迎回来。小镇还记得你。") : TEXT("从一个不寻常的早晨开始。");
        if (Saves.Num()) Option(0,271,TEXT("继续游玩"),true);
        Option(Saves.Num()?1:0,270,TEXT("开始体验    ·    新手引导"),Saves.IsEmpty());
        Option(Saves.Num()?2:1,1,TEXT("自定义世界"));
        if (DesktopPreview || Saves.Num()) Option(Saves.Num()?3:2,2,TEXT("我的世界"));
        if (DesktopPreview)
        {
            Button(X+32,Y+370,94,35,TEXT("显示设置"),EAction::Menu,false,273);
            Button(X+133,Y+370,94,35,TEXT("观看演示"),EAction::Menu,false,274);
        }
        Button(X+234,Y+370,98,35,TEXT("退出游戏"),EAction::Menu,false,3);
        Text(X+32,Y+404,300,29,TEXT("0.1.0-alpha.2    /    离线    /    自动保存"),Mint,10);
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
    else if (MenuPage==5)
    {
        Tip=TEXT("点选切换，保存后重新加载菜单。");
        const TCHAR* Sizes[]={TEXT("1280 × 720"),TEXT("1600 × 900"),TEXT("1920 × 1080"),TEXT("2560 × 1440")};
        const TCHAR* Levels[]={TEXT("低"),TEXT("中"),TEXT("高"),TEXT("极高")};
        Option(0,276,FString(TEXT("分辨率       "))+Sizes[DisplaySize]);
        Option(1,277,FString(TEXT("画质           "))+Levels[DetailLevel]);
        Option(2,278,FrameLimit ? TEXT("帧率上限    60 FPS") : TEXT("帧率上限    30 FPS"));
    }
    else
    {
        if (DesktopPreview) Button(X+209,Y+73,123,33,TEXT("管理与备份"),EAction::Menu,false,272);
        const int32 First = Slot / 3 * 3;
        Tip = Saves.IsEmpty() ? TEXT("暂无存档，可从备份恢复。") : FString::Printf(TEXT("自动保存   ·   第 %d / %d 页"), First/3+1, (Saves.Num()+2)/3);
        if (First > 0) Button(X+254,Y+119,36,32,TEXT("<"),EAction::Menu,false,53);
        if (First+3 < Saves.Num()) Button(X+296,Y+119,36,32,TEXT(">"),EAction::Menu,false,54);
        for (int32 I=0; I<3 && First+I<Saves.Num(); ++I)
            Option(I,50+I,Saves[First+I],Slot==First+I);
    }
    Text(X+32,Y+119,300,34,MenuMessage.IsEmpty() ? Tip : MenuMessage,Muted,12);
    if (MenuPage!=1)
    {
        Button(X+32,Y+366,95,42,TEXT("返回"),EAction::Menu,false,4);
        if (MenuPage==5) Button(X+139,Y+366,193,42,TEXT("保存设置"),EAction::Menu,true,279);
        else if (MenuPage!=4 || Saves.Num()) Button(X+139,Y+366,193,42,MenuPage==3 ? TEXT("进入小镇") : TEXT("选择身份"),EAction::Menu,true,5);
    }
    return Layer;
}
if (Role && !FullDesk)
{
    const bool Hero = IsPlayer();
    const float Mid = W*.5f;
    if (Hero && !Picking)
    {
        for (int32 I=0; I<D->CastList.Num(); ++I)
        {
            const auto& Key=D->CastList[I].Id;
            if (Key==Controlled) continue;
            const auto* Actor=D->ActorAt(I);
            if (!Actor || Actor->IsHidden()) continue;
            FVector2D Head,Chest;
            if (!Project(Actor->GetActorLocation()+FVector(0,0,105),Chest)) continue;
            if (!Project(Actor->GetActorLocation()+FVector(0,0,168),Head)) Head=Chest-FVector2D(0,62);
            const float Height=FMath::Clamp(float(Chest.Y-Head.Y),26.f,165.f);
            const float Half=Height*.47f;
            const bool Hover=Area(Chest.X-Half,Head.Y-12,2*Half,Height*2.65f,EAction::Menu,89,Key);
            if (Hover && !Conversation && !Journal)
            {
                const auto* Profile=Town->PublicResidents.Find(Key);
                Box(Head.X-65,Head.Y-38,130,30,Ink,true);
                Text(Head.X-65,Head.Y-38,130,30,Profile ? Profile->Name : TEXT("交谈"),Gold,12,true);
            }
            if (!Bubble.IsEmpty() && Key==Speaker && !Conversation && !Journal && !ChatInput)
            {
                const float Age=GetWorld()->GetTimeSeconds()-BubbleStart;
                if (Age<7.f)
                {
                    const float Alpha=FMath::Clamp(FMath::Min(Age*5.f,(7.f-Age)*3.f),0.f,1.f);
                    const float BX=FMath::Clamp(float(Head.X)-128.f,258.f,W-574.f);
                    const float BY=FMath::Clamp(float(Head.Y)-52.f+6*(1-Alpha),82.f,H-332.f);
                    Box(BX,BY,256,42,FLinearColor(Ink.R,Ink.G,Ink.B,Alpha*.96f));
                    Text(BX+12,BY,232,42,Bubble,FLinearColor(1,.95f,.8f,Alpha),12,true);
                    Area(BX,BY,256,42,EAction::Menu,96);
                }
            }
        }
    }
    WorldTargets=false;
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
    if (Guide>0 && Guide<=8 && !Conversation && !Journal)
    {
        const TCHAR* Prompts[]={
            TEXT(""),TEXT("观察街区。按 Tab 跟拍居民，或切换导演。"),
            TEXT("试着让选中地点停电三步，再听听居民怎么说。"),
            TEXT("停电已生效。换到楚门，看看他能发现什么。"),
            TEXT("按 E 调查现场。错过停电也可按 T 交谈。"),
            TEXT("靠近居民，按 T 输入问题，回车发送。"),
            TEXT("回复已记下。换成另一人，比较各自的记录。"),
            TEXT("这是你自己的日程。按 J 翻阅个人笔记。"),
            TEXT("打开工作台，观察干预之后的小镇动态。")};
        const TCHAR* NextLabels[]={TEXT(""),TEXT("成为导演"),TEXT("断电 3 步"),TEXT("成为楚门"),TEXT("调查现场"),
            TEXT("交谈"),TEXT("选择居民"),TEXT("切回导演"),TEXT("工作台")};
        const float GX=Mid-233;
        Card(GX,85,466,78);
        FString Prompt=Prompts[Guide];
        if (Guide==3)
            if (const auto* OutagePlace=Town->PublicPlaces.Find(OutageSite))
                Prompt=OutagePlace->Name+(GuideRestored ? TEXT("已恢复供电，换到楚门询问居民。") : TEXT("停电中，换到楚门调查。"));
        if (Guide==5 && GuideRestored)
            Prompt=Witness.IsEmpty() ? TEXT("靠近居民询问停电，或切换身份。") : TEXT("电力已恢复，按 T 询问身边的居民。");
        Text(GX+14,91,346,28,Prompt,White,11);
        Text(GX+14,122,195,31,FString::Printf(TEXT("初见小镇    %02d / 08"),Guide),Mint,11);
        Button(GX+246,120,88,32,TEXT("跳过"),EAction::Menu,false,280);
        Button(GX+340,120,112,32,Guide==5 && Witness.IsEmpty() ? TEXT("换位体验") : NextLabels[Guide],EAction::Menu,true,281);
    }
    if (Role==1)
    {
        Box(Mid-228,H-74,456,48,Ink);
        Text(Mid-224,H-74,448,48,Switching ? TEXT("切换身份…") : PausedWorld ? TEXT("世界暂停  ·  按 P 继续") : TEXT("1 全岛    2 自由镜头    Tab 切换人物    8 自动跟拍"),White,12,true);
        return Layer;
    }
    if (Role==3) Button(22,86,184,38,TEXT("导演工作台   ›"),EAction::Menu,true,88);
    if (Hero)
    {
        const auto* Near=Town->PublicPlaces.Find(NearbySite);
        Card(22,84,229,194);
        Text(39,94,102,33,PlayerName,Paper,15);
        Text(145,94,99,33,Balance,Gold,13);
        Text(39,127,198,24,Work,Muted,11);
        const TCHAR* NeedLabels[]={TEXT("精力"),TEXT("饥饿"),TEXT("社交")};
        for (int32 I=0; I<3; ++I)
        {
            const float Y=155+I*27;
            Text(39,Y,49,21,NeedLabels[I],White,11);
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
        #include "PlayerObjects.inl"
        Button(22,359,110,33,TEXT("交谈记录"),EAction::Menu,Journal,96);
        Button(140,359,110,33,TEXT("附近居民"),EAction::Menu,Conversation,99);
        Box(22,397,228,33,Ink);
        if (!WatchPeer.IsEmpty()) Button(Mid-80,84,160,35,TEXT("结束跟拍"),EAction::Menu,true,265);
        Text(31,400,219,26,Belongings.IsEmpty() ? TEXT("随身物品  ·  空") : TEXT("随身  ·  ")+FString::Join(Belongings,TEXT("、")),Paper,11);
        if (ChatInput) Text(Mid-215,H*.5f+32,430,30,FailedPeer==Witness ?
            TEXT("已恢复草稿    ·    回车重发    ·    Esc 取消") :
            TEXT("回车发送    ·    Esc 取消    ·    以“大家，”开头可群聊"),Paper,12,true);
        const bool Waiting=PendingInput || WaitingTick>=0;
        if (!ChatInput && !Waiting && !Conversation && !Journal && !Reply.IsEmpty() && GetWorld()->GetTimeSeconds()-ReplyStart<11)
        {
            const FString Words=Reply.Left(FMath::Max(1,int((GetWorld()->GetTimeSeconds()-ReplyStart)*23)));
            const bool Offer=Reply.Contains(TEXT("确认赴约")) && !Witness.IsEmpty() && Speaker==Witness && DialoguePeer==Witness;
            Card(Mid-216,H-279,432,104);
            if (Offer)
            {
                Button(Mid-157,H-319,151,34,TEXT("确认赴约"),EAction::Menu,true,253);
                Button(Mid+6,H-319,151,34,TEXT("取消提议"),EAction::Menu,false,255);
            }
            const FString Caption=ReplyName.IsEmpty() ? FString(TEXT("行动回应")) : ReplyName;
            Text(Mid-198,H-274,395,23,Caption,Gold,11);
            for (int32 Row=0; Row<3; ++Row)
                Text(Mid-198,H-251+Row*23,395,23,Words.Mid(Row*24,24),White,12);
        }
        if (WaitingTick>=0 && !AwaitedPeer.IsEmpty() && !ChatInput && !Journal && !Conversation)
        {
            const int32 Seconds=FMath::Max(0,int(GetWorld()->GetTimeSeconds()-TalkSentAt));
            const bool Nearby=Neighbors.ContainsByPredicate([&](const FChoice& C){return C.Id==AwaitedPeer;});
            const FString Progress=PausedWorld ? TEXT("时间暂停，按 P 继续") :
                !Nearby ? TEXT("对方已离开，等待核实结果") :
                PendingInput || MenuMessage.StartsWith(TEXT("已排队")) ? TEXT("已送达，等待下一步回应") :
                Seconds>=5 ? TEXT("仍在等待回执，请勿重复发送") : TEXT("正在发送…");
            Card(Mid-200,H-244,400,68);
            Text(Mid-184,H-238,368,26,TEXT("与 ")+ReplyName+TEXT(" 交谈"),Paper);
            Text(Mid-184,H-211,368,26,FString::Printf(TEXT("%s    %d 秒"),*Progress,Seconds),Gold,12);
        }
        Card(Mid-325,H-163,650,54);
        Button(Mid-315,H-155,124,38,OnSite ? TEXT("E  调查现场") : TEXT("离开现场"),EAction::Menu,OnSite,66);
        Button(Mid-185,H-155,151,38,Witness.IsEmpty() ? TEXT("暂无近邻") : (NotesOpen && Notebook.Num() ? TEXT("F  追问 ") : TEXT("F  询问 "))+WitnessName,EAction::Menu,false,67);
        Button(Mid-28,H-155,54,38,TEXT("换人"),EAction::Menu,false,79);
        Button(Mid+32,H-155,135,38,!FailedPeer.IsEmpty() && FailedPeer==Witness ? TEXT("T  查看草稿") : TEXT("T  交谈"),EAction::Menu,!Witness.IsEmpty(),75);
        Button(Mid+173,H-155,142,38,TEXT("B  买咖啡"),EAction::Menu,HomeSite==ShopSite && OnSite,76);
    }
    else if (Place)
    {
        Box(W-298,85,275,94,Ink);
        Text(W-280,95,240,30,Place->Name,Gold,14);
        Text(W-280,130,240,32,Place->bPowerOutage ? TEXT("供电中断") : Place->bClosed ? TEXT("暂停开放") : TEXT("正常运行"),Paper,13);
    }
    Box(Mid-325,H-105,650,91,Ink);
    Text(Mid-302,H-101,604,30,PausedWorld ? TEXT("世界已暂停    ·    按 P 继续") : (PendingInput || WaitingTick>=0) ? TEXT("等待下一步结算…") : MenuMessage.IsEmpty() ? (Hero ? TEXT("选择目的地，或在附近步行探索") : TEXT("选定地点后，干预将在世界推进时生效")) : MenuMessage,Muted,12);
    Button(Mid-305,H-66,40,38,TEXT("<"),EAction::Menu,false,61);
    Text(Mid-260,H-66,150,38,Place ? Place->Name : TEXT("选择地点"),Paper,14,true);
    Button(Mid-104,H-66,40,38,TEXT(">"),EAction::Menu,false,62);
    Button(Mid-44,H-66,112,38,Hero ? TEXT("前往") : TEXT("停业 3 步"),EAction::Menu,!Hero,63);
    Button(Mid+78,H-66,112,38,Hero ? TEXT("休息") : TEXT("断电 3 步"),EAction::Menu,false,64);
    Button(Mid+200,H-66,100,38,Hero ? TEXT("工作") : TEXT("全岛"),EAction::Menu,false,65);
    if (Hero && (Conversation || Journal))
    {
        const float L=W-358, Top=82;
        Area(0,0,W,H,EAction::Menu,95);
        Card(L,Top,336,350);
        Button(L+275,Top+12,47,30,TEXT("关闭"),EAction::Menu,false,95);
        if (Conversation)
        {
            Text(L+18,Top+10,186,34,WitnessName,Gold,16);
            Button(L+201,Top+12,66,30,TEXT("下一位"),EAction::Menu,false,79);
            Text(L+18,Top+47,302,30,Bonds.FindRef(Witness),Mint,12);
            const TCHAR* Actions[]={TEXT("自由交谈"),TEXT("询问线索"),TEXT("打招呼"),TEXT("约喝咖啡"),TEXT("问工作"),TEXT("问候大家"),TEXT("赠送物品"),TEXT("交谈记录")};
            const int32 Codes[]={75,67,250,251,254,252,94,96};
            for (int32 I=0;I<8;++I)
                Button(L+16+156*(I%2),Top+86+48*(I/2),148,39,Actions[I],EAction::Menu,I==0,Codes[I]);
            Text(L+18,Top+284,300,26,Belongings.IsEmpty() ? TEXT("暂无物品可赠送") : TEXT("赠送  ·  ")+Belongings[0],Muted);
            Button(L+16,Top+311,148,31,TEXT("跟拍对方"),EAction::Menu,false,265);
            Button(L+172,Top+311,148,31,TEXT("取消提议"),EAction::Menu,false,255);
        }
        else
        {
            Text(L+18,Top+10,235,32,FailedPeer.IsEmpty() ? TEXT("我的交谈记录") : TEXT("历史记录 · 有未确认消息"),Gold,15);
            if (Exchanges.IsEmpty()) Text(L+18,Top+60,295,30,TEXT("靠近居民，按 T 开始交谈"),Muted);
            else
            {
                const auto& Turn=Exchanges[Exchanges.Num()-1-JournalOffset];
                Text(L+18,Top+45,300,28,FString::Printf(TEXT("历史 · %s   /   第 %d 步"),*Turn.Name,Turn.Tick),Mint,12);
                const FString Said=Turn.Words.IsEmpty() ? FString(TEXT("居民回应或行动结果")) : TEXT("我  ·  ")+Turn.Words;
                const int32 Rows=FMath::Clamp((Said.Len()+20)/21,1,6);
                for (int32 I=0; I<Rows; ++I)
                    Text(L+18,Top+75+I*17,300,17,Said.Mid(21*I,21),Muted,10);
                for (int32 I=0; I<4; ++I)
                    Text(L+18,Top+80+Rows*17+I*17,300,17,Turn.Answer.Mid(21*I,21),White,10);
                Button(L+16,Top+254,96,34,TEXT("上一条"),EAction::Menu,false,97);
                Text(L+116,Top+254,106,34,FString::Printf(TEXT("%d / %d"),Exchanges.Num()-JournalOffset,Exchanges.Num()),Paper,11,true);
                Button(L+224,Top+254,96,34,TEXT("下一条"),EAction::Menu,false,98);
                if (Neighbors.ContainsByPredicate([&](const FChoice& C){return C.Id==Turn.Peer;}))
                    Button(L+16,Top+300,304,35,TEXT("继续交谈   ·   ")+Turn.Name,EAction::Menu,true,89,Turn.Peer);
                else
                    Text(L+16,Top+300,304,35,TEXT("对方不在附近，走近后可继续交谈"),Muted,11,true);
            }
        }
    }
    return Layer;
}
