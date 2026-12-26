        const float L = W - 342, Top = 76;
        const auto *Place = Town->PublicPlaces.Find(LocationId());
        const bool Ready = CanSubmit();
        Card(L, Top, 324, 448);
        Text(L + 18, Top, 160, 50, TEXT("导演工作台"), White, 15);
        Text(L + 159, Top, 110, 50, Ready ? TEXT("可提交") : !Pending.IsEmpty() ? TEXT("等待回执") : TEXT("只读"),
             Ready ? Mint : Gold, 10, true);
        Button(L + 280, Top + 9, 34, 32, TEXT("×"), EAction::Close);
        Box(L + 6, Top + 50, 312, 306, Paper);
        Text(L + 21, Top + 58, 128, 26, TEXT("01    目标地点"), Teal, 10);
        Text(L + 161, Top + 58, 140, 26,
             !Place ? TEXT("暂无状态") : Place->bClosed && Place->bPowerOutage ? TEXT("关闭 · 停电")
             : Place->bClosed ? TEXT("已关闭") : Place->bPowerOutage ? TEXT("停电中") : TEXT("无临时限制"), Teal, 10, true);
        Button(L + 20, Top + 90, 38, 35, TEXT("‹"), EAction::Destination, false, -1);
        Text(L + 60, Top + 86, 204, 43, PlaceName(SelectedRoom), Ink, 15, true);
        Button(L + 266, Top + 90, 38, 35, TEXT("›"), EAction::Destination, false, 1);
        Text(L + 21, Top + 137, 260, 24, TEXT("02    干预方式"), Teal, 10);
        Button(L + 20, Top + 166, 138, 35, TEXT("临时关闭"), EAction::Intervention, !bOutage);
        Button(L + 166, Top + 166, 138, 35, TEXT("区域停电"), EAction::Intervention, bOutage, 1);
        Text(L + 21, Top + 211, 260, 24, TEXT("03    持续时间"), Teal, 10);
        for (int32 I = 0; I < 3; ++I)
            Button(L + 20 + I * 97, Top + 240, 90, 32, FString::Printf(TEXT("%d 步"), 1 << I),
                   EAction::Duration, DurationTicks == (1 << I), 1 << I);
        if (Ready && bReview)
        {
            Text(L + 16, Top + 274, 292, 30, FString::Printf(TEXT("确认%s%s %d 步？"),
                 bOutage ? TEXT("停电 · ") : TEXT("关闭 · "), *PlaceName(SelectedRoom), DurationTicks), Ink, 11, true);
            Button(L + 20, Top + 306, 112, 36, TEXT("取消"), EAction::Review);
            Button(L + 140, Top + 306, 164, 36, TEXT("确认提交"), EAction::Submit, true);
        }
        else if (Ready)
            Button(L + 20, Top + 299, 284, 40, TEXT("核对干预指令"), EAction::Review);
        else
        {
            Box(L + 20, Top + 295, 284, 44, Muted);
            Text(L + 23, Top + 295, 278, 44,
                 !Live ? TEXT("离线预览 · 请用 LiveDemo 启动") : Stale ? TEXT("等待连接恢复")
                 : !Pending.IsEmpty() ? TEXT("正在等待后端回执") : !Place ? TEXT("未关联真实地点")
                 : TEXT("本次运行只读"), Ink, 11, true);
        }
        Text(L + 20, Top + 362, 130, 27, TEXT("最近指令"), Gold, 10);
        Button(L + 181, Top + 360, 126, 29, TEXT("干预记录  ›"), EAction::History);
        Text(L + 20, Top + 389, 284, 24, LastOrder.IsEmpty() ? TEXT("尚未提交干预") : LastOrder, White, 11);
        Text(L + 20, Top + 414, 284, 22, Receipt.IsEmpty() ? TEXT("受理后请观察地点状态与居民反应") : Receipt, Muted, 10);
