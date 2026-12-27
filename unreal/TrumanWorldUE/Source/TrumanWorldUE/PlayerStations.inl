// Shared by the desk's virtual-pixel paint pass and the raw viewport hit test.
struct FFacility
{
    int32 Key;
    const TCHAR* Label;
    FVector Point;
};
TArray<FFacility,TInlineAllocator<10>> Facilities;
if (Entered && OnSite && !Arriving && Town->ActiveInterior()==PlayerRoom)
{
    auto AddFacility = [&](int32 Key, const TCHAR* Mark, const TCHAR* Label, FVector Offset) {
        FVector Position;
        float Yaw;
        if (Town->InteriorSlot(Mark,Position,Yaw))
            Facilities.Add(FFacility{Key,Label,Position+Offset});
    };
    AddFacility(200,TEXT("chair"),TEXT("椅子"),{0,0,62});
    AddFacility(201,TEXT("window"),TEXT("窗边座"),{0,0,62});
    AddFacility(202,TEXT("desk"),TEXT("办公桌"),{PlayerRoom==TEXT("Flat") ? 70. : -70.,0,96});
    AddFacility(205,TEXT("entry"),TEXT("房门"),{-72,0,94});
    AddFacility(206,TEXT("sofa"),TEXT("沙发"),{0,0,62});
    AddFacility(207,TEXT("kitchen"),TEXT("料理台"),{80,0,91});
    AddFacility(208,TEXT("checkout"),TEXT("柜台"),{0,0,96});
    if (PlayerRoom==TEXT("Cafe"))
    {
        AddFacility(203,TEXT("queue"),TEXT("柜台"),{81,0,110});
        AddFacility(204,TEXT("queue"),TEXT("咖啡机"),{81,257,139});
    }
}
