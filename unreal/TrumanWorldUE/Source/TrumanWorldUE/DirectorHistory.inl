        const float L = W - 405, Top = 76;
        Card(L, Top, 387, 468);
        Text(L + 18, Top, 124, 50, TEXT("干预记录"), White, 15);
        Button(L + 211, Top + 9, 122, 32, TEXT("返回工作台"), EAction::Workbench);
        Button(L + 343, Top + 9, 34, 32, TEXT("×"), EAction::Close);
        Box(L + 6, Top + 50, 375, 358, Paper);
        const int32 Pages = FMath::Max(1, (History.Num() + 2) / 3);
        const int32 Current = FMath::Clamp(HistoryPage, 0, Pages - 1);
        if (!HistoryAvailable || History.IsEmpty())
            Text(L + 20, Top + 165, 347, 60, !Live ? TEXT("离线快照没有干预记录") :
                 !HistoryAvailable ? TEXT("暂时无法读取记录") : TEXT("本次运行暂无干预"), Teal, 12, true);
        for (int32 I = 0; HistoryAvailable && I < 3 && History.IsValidIndex(Current * 3 + I); ++I)
        {
            const auto &O = History[Current * 3 + I];
            const auto *Site = Town->PublicPlaces.Find(O.Location);
            if (!Site)
                continue;
            const float Row = Top + 60 + I * 114;
            Box(L + 15, Row, 357, 106, White);
            Text(L + 26, Row + 4, 242, 34, Site->Name + (O.Outage ? TEXT("  ·  停电") : TEXT("  ·  关停")), Ink, 13);
            const bool Active = O.Status == TEXT("active");
            Text(L + 26, Row + 39, 225, 26,
                 FString::Printf(TEXT("第 %d 步起  ·  %s %d 步"), O.Start, Active ? TEXT("计划") : TEXT("持续"),
                                 O.End - O.Start), Teal, 10);
            Text(L + 26, Row + 69, 331, 26, O.Reaction.IsEmpty() ? TEXT("暂无公开反应记录") : O.Reaction, Teal, 10);
            Text(L + 265, Row + 5, 96, 28, Active ? TEXT("生效中") : O.Status == TEXT("cancelled") ?
                 TEXT("已撤销") : TEXT("已到期"), Ink, 11, true);
            if (Active && CanSubmit())
            {
                const bool Confirm = CancelId == O.Id;
                Button(L + 265, Row + 35, 96, 31, Confirm ? TEXT("确认撤销") : TEXT("撤销"),
                       Confirm ? EAction::ConfirmCancel : EAction::Cancel, Confirm, 0, O.Id);
            }
        }
        if (Current > 0)
            Button(L + 12, Top + 418, 73, 36, TEXT("上一页"), EAction::HistoryPage, false, Current - 1);
        Text(L + 87, Top + 416, 213, 40, Receipt.IsEmpty() ? FString::Printf(TEXT("%d / %d"), Current + 1, Pages)
             : LastOrder + TEXT(" · ") + Receipt, Muted, 10, true);
        if (Current + 1 < Pages)
            Button(L + 302, Top + 418, 73, 36, TEXT("下一页"), EAction::HistoryPage, false, Current + 1);
