#include "DirectorDesk.h"
#include "Dom/JsonObject.h"
#include "Engine/World.h"

void UDirectorDesk::ChoosePerson(const FString& Id)
{
    const int32 Index=Neighbors.IndexOfByPredicate([&](const FChoice& C){ return C.Id==Id; });
    if (Index==INDEX_NONE || !IsPlayer() || Switching)
    {
        MenuMessage=TEXT("请走到对方身边，在同一地点相距 2.5 米以内再交谈");
        Conversation=false;
        return;
    }
    Neighbor=Index;
    SelectPeer();
    Conversation=true;
    Journal=NotesOpen=false;
    ObjectFocus=0;
    UE_LOG(LogTemp,Display,TEXT("TW_PLAY_PERSON nearby=%d"),Neighbors.Num());
}

void UDirectorDesk::Say(const FString& Words)
{
    if (Witness.IsEmpty() || PendingInput || WaitingTick>=0 || PausedWorld)
    {
        MenuMessage=PausedWorld ? TEXT("按 P 继续时间后再交谈") :
            Witness.IsEmpty() ? TEXT("附近没有居民，请走近对方") : TEXT("上次行动尚未结束");
        return;
    }
    DialoguePeer=Witness;
    Question=Words;
    MenuInput(82);
}

bool UDirectorDesk::ReadConversation(const FJsonObject& P,bool Changed)
{
    const FString Previous=Exchanges.IsEmpty() ? FString() : Exchanges.Last().Id;
    Exchanges.Reset();
    Bonds.Reset();
    Belongings.Reset();
    if (Changed)
    {
        FailedPeer.Reset();
        FailedWords.Reset();
        DialoguePeer.Reset();
        AwaitedPeer.Reset();
        ReplyName.Reset();
        Speaker.Reset();
        Bubble.Reset();
        JournalOffset=0;
    }
    if (!IsPlayer()) return false;
    const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
    if (P.TryGetArrayField(TEXT("relations"),Rows))
        for (const auto& V:*Rows)
        {
            const auto R=V->AsObject();
            Bonds.Add(R->GetStringField(TEXT("id")),R->GetStringField(TEXT("summary")));
        }
    P.TryGetStringArrayField(TEXT("inventory"),Belongings);
    if (P.TryGetArrayField(TEXT("history"),Rows))
        for (const auto& V:*Rows)
        {
            const auto R=V->AsObject();
            Exchanges.Add(FExchange{R->GetStringField(TEXT("id")),R->GetStringField(TEXT("agent_id")),
                R->GetStringField(TEXT("name")),R->GetStringField(TEXT("text")),
                R->GetStringField(TEXT("reply")),R->GetIntegerField(TEXT("tick"))});
        }
    JournalOffset=FMath::Clamp(JournalOffset,0,FMath::Max(0,Exchanges.Num()-1));
    if (!Changed && Exchanges.Num() && Exchanges.Last().Id!=Previous)
    {
        const FExchange* Turn=&Exchanges.Last();
        // Group replies follow the addressee's answer in the same tick.
        if (WaitingTick>=0 && !AwaitedPeer.IsEmpty())
        {
            Turn=nullptr;
            for (int32 I=Exchanges.Num()-1; I>=0 && Exchanges[I].Tick>WaitingTick; --I)
                if (Exchanges[I].Peer==AwaitedPeer && (Question.IsEmpty() || Exchanges[I].Words==Question))
                {
                    Turn=&Exchanges[I];
                    if (!Journal) JournalOffset=Exchanges.Num()-1-I;
                    break;
                }
            if (!Turn) return false;
        }
        Speaker=Turn->Peer;
        Bubble=Reply=Turn->Answer;
        ReplyName=Turn->Name;
        Question=Turn->Words;
        BubbleStart=ReplyStart=GetWorld()->GetTimeSeconds();
        if (!Journal && AwaitedPeer.IsEmpty()) JournalOffset=0;
        if (FailedPeer==Turn->Peer && FailedWords==Turn->Words)
        {
            FailedPeer.Reset();
            FailedWords.Reset();
        }
        UE_LOG(LogTemp,Display,TEXT("TW_PLAY_REPLY tick=%d count=%d"),Turn->Tick,Exchanges.Num());
        return true;
    }
    return false;
}
