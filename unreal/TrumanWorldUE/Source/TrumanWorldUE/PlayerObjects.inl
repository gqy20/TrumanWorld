if (!Picking && !Conversation && !Journal && !ChatLayer && !Switching &&
    !PendingInput && WaitingTick<0 && (Reply.IsEmpty() || GetWorld()->GetTimeSeconds()-ReplyStart>=11))
{
    #include "PlayerStations.inl"
    const float TrayY=H-220;
    const FFacility* Focused=nullptr;
    TArray<FVector2D,TInlineAllocator<10>> Labels;
    for (const FFacility& Facility : Facilities)
    {
        if (Facility.Key==ObjectFocus) Focused=&Facility;
        FVector2D P;
        if (!Project(Facility.Point,P) || P.X<335 || P.X>W-335 || P.Y<96 || P.Y>TrayY-20)
            continue;
        if (Labels.ContainsByPredicate([&](const FVector2D& Q) {
            return FMath::Abs(P.X-Q.X)<70 && FMath::Abs(P.Y-Q.Y)<31;
        })) continue;
        Labels.Add(P);
        Button(P.X-33,P.Y-14,66,28,Facility.Label,EAction::Menu,Facility.Key==ObjectFocus,Facility.Key);
    }
    if (Focused)
    {
        const int32 Key=Focused->Key;
        if (Key==205)
            Button(Mid-69,TrayY,138,34,TEXT("走出房间"),EAction::Menu,true,80);
        else if (Key==203 || Key==204 || Key==208)
        {
            Button(Mid-132,TrayY,126,34,Key==208 ? TEXT("拿苹果") : TEXT("拿咖啡豆"),EAction::Menu,false,90);
            if (Key==203) Button(Mid+6,TrayY,126,34,TEXT("购买咖啡"),EAction::Menu,true,76);
            else if (Key==204) Button(Mid+6,TrayY,126,34,TEXT("冲泡咖啡"),EAction::Menu,true,93);
            else Button(Mid+6,TrayY,126,34,TEXT("使用物品"),EAction::Menu,true,91);
        }
        else if (Key==207)
            Button(Mid-69,TrayY,138,34,TEXT("使用物品"),EAction::Menu,true,91);
        else
        {
            Button(Mid-132,TrayY,126,34,TEXT("坐下"),EAction::Menu,true,92);
            if (Key==202) Button(Mid+6,TrayY,126,34,TEXT("开始工作"),EAction::Menu,false,65);
            else Button(Mid+6,TrayY,126,34,TEXT("使用物品"),EAction::Menu,false,91);
        }
    }
    else if (OnSite && !Arriving)
    {
        if (PlayerRoom==TEXT("Cafe") || PlayerRoom==TEXT("Mall") || (Site && Site->Asset==TEXT("plaza")))
            Button(Mid-132,TrayY,126,34,TEXT("拿取物品"),EAction::Menu,false,90);
        Button(Mid+6,TrayY,126,34,TEXT("使用物品"),EAction::Menu,!Belongings.IsEmpty(),91);
    }
}
