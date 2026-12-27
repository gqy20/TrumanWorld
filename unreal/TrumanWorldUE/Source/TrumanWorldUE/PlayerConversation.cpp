#include "DirectorDesk.h"
#include "Dom/JsonObject.h"
#include "Engine/World.h"

void UDirectorDesk::ChoosePerson(const FString& Id)
{
    const int32 Index=Neighbors.IndexOfByPredicate([&](const FChoice& C){ return C.Id==Id; });
    if (Index==INDEX_NONE || !IsPlayer() || Switching)
    {
        MenuMessage=TEXT("请先走近对方");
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
        MenuMessage=TEXT("请确认对方在场，并等待下一步");
        return;
    }
    DialoguePeer=Witness;
    Question=Words;
    MenuInput(82);
}

void UDirectorDesk::ReadConversation(const FJsonObject& P,bool Changed)
{
    const FString Previous=Exchanges.IsEmpty() ? FString() : Exchanges.Last().Id;
    Exchanges.Reset();
    Bonds.Reset();
    Belongings.Reset();
    if (Changed)
    {
        Speaker.Reset();
        Bubble.Reset();
        JournalOffset=0;
    }
    if (!IsPlayer()) return;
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
        const auto& Latest=Exchanges.Last();
        Speaker=Latest.Peer;
        Bubble=Latest.Answer;
        BubbleStart=GetWorld()->GetTimeSeconds();
        JournalOffset=0;
        UE_LOG(LogTemp,Display,TEXT("TW_PLAY_REPLY tick=%d count=%d"),Latest.Tick,Exchanges.Num());
    }
}
