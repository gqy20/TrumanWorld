#include "../DirectorDesk.h"

#if WITH_EDITOR
#include "../TownDirector.h"
#include "../SandboxGameMode.h"
#include "Camera/CameraActor.h"
#include "Camera/CameraComponent.h"
#include "GameFramework/PlayerController.h"
#include "TimerManager.h"
#include "UnrealClient.h"
#include "AssetCompilingManager.h"
#include "ShaderCompiler.h"

// Exercise the painted hit regions and UMG pointer handlers without moving the desktop cursor.
void UDirectorDesk::CheckControls()
{
    FTimerHandle Handle;
    GetWorld()->GetTimerManager().SetTimer(
        Handle,
        FTimerDelegate::CreateWeakLambda(
            this,
            [this, Step = 0]() mutable {
                if (FScreenshotRequest::IsScreenshotRequested())
                    return;
                if (Step == 0 || Step == 3 || Step == 6)
                {
                    if (GShaderCompilingManager && GShaderCompilingManager->IsCompiling())
                    {
                        GShaderCompilingManager->FinishAllCompilation();
                        return;
                    }
                    if (FAssetCompilingManager::Get().GetNumRemainingAssets() > 0)
                    {
                        FAssetCompilingManager::Get().FinishAllCompilation();
                        return;
                    }
                }
                auto *D = GetOwningPlayer()->GetHUD<ATownDirector>();
                const FString Folder = ASandboxGameMode::EvidenceDir();
                const FGeometry G = GetCachedGeometry();
                const TSet<FKey> Keys;
                auto Input = [&](FVector2D Local, FKey Key, float Wheel = 0.f) {
                    const auto Point = G.LocalToAbsolute(Local);
                    return FPointerEvent(0, Point, Point, Keys, Key, Wheel, FModifierKeysState());
                };
                auto Click = [&](EAction Action, int32 Index = 0) {
                    for (int32 I = Targets.Num() - 1; I >= 0; --I)
                    {
                        const auto &T = Targets[I];
                        if (T.Action != Action || T.Index != Index || Hit(T.Rect.GetCenter()) != &T)
                            continue;
                        const auto Event = Input(T.Rect.GetCenter(), EKeys::LeftMouseButton);
                        NativeOnMouseButtonDown(G, Event);
                        NativeOnMouseButtonUp(G, Event);
                        return true;
                    }
                    return false;
                };
                auto Capture = [&](const TCHAR *Name) {
                    FScreenshotRequest::RequestScreenshot(Folder / Name, true, false);
                };
                bool Ok = D && D->Town.IsValid() && !Folder.IsEmpty() && !Targets.IsEmpty();
                // Verify the same DPI conversion used by real mouse input on every painted panel.
                const FVector2D Size = G.GetLocalSize();
                for (const auto &T : Targets)
                {
                    if (T.World)
                        continue;
                    const auto Center = T.Rect.GetCenter();
                    const auto Point = G.AbsoluteToLocal(G.LocalToAbsolute(Center));
                    if (T.Rect.Min.X < 0 || T.Rect.Min.Y < 0 || T.Rect.Max.X > Size.X || T.Rect.Max.Y > Size.Y ||
                        (T.Action != EAction::Block && Hit(Point) != &T))
                    {
                        UE_LOG(LogTemp, Error, TEXT("TW_DESK_BOUNDS_FAILED step=%d index=%d action=%d"), Step,
                               T.Index, int32(T.Action));
                        Ok = false;
                        break;
                    }
                }
                if (Ok)
                {
                    switch (Step)
                    {
                    case 0:
                        Ok = D->Camera.IsValid() && !D->Camera->GetCameraComponent()->bConstrainAspectRatio;
                        UE_LOG(LogTemp, Display, TEXT("TW_DESK_LAYOUT width=%.1f height=%.1f dpi=%.3f"),
                               Size.X, Size.Y, G.GetAccumulatedLayoutTransform().GetScale());
                        Capture(TEXT("Overview.png"));
                        break;
                    case 1:
                        Ok = Click(EAction::People) && Panel == EAction::People && D->Mode == 1;
                        break;
                    case 2: {
                        const auto *Row = Targets.FindByPredicate([](const FTarget &T) {
                            return !T.World && T.Action == EAction::Resident && T.Index == 0;
                        });
                        if (!Row)
                        {
                            Ok = false;
                            break;
                        }
                        const auto Point = Row->Rect.GetCenter();
                        const float Zoom = D->Zoom;
                        NativeOnMouseWheel(G, Input(Point, EKeys::MouseScrollUp, 1));
                        NativeOnMouseButtonDown(G, Input(Point, EKeys::MiddleMouseButton));
                        Ok = Zoom == D->Zoom && !Drag.IsValid() && Click(EAction::Resident) &&
                             D->Mode == 3 && D->Selected == 0 &&
                             Panel == EAction::Resident && SelectedId == D->CastList[0].Id;
                        break;
                    }
                    case 3:
                        Capture(TEXT("Follow.png"));
                        break;
                    case 4:
                        Ok = Click(EAction::Places) && Panel == EAction::Places;
                        break;
                    case 5:
                        Ok = Click(EAction::Room) && D->Town->ActiveInterior() == TEXT("Cafe") &&
                             Panel == EAction::Room && SelectedRoom == 0;
                        break;
                    case 6:
                        Capture(TEXT("Cafe.png"));
                        break;
                    case 7:
                        Ok = Click(EAction::Close) && Click(EAction::Lens, 1) &&
                             D->Town->ActiveInterior().IsEmpty();
                        break;
                    case 8: {
                        const FVector2D Point = FVector2D(G.GetLocalSize()) * .3;
                        NativeOnMouseWheel(G, Input(Point, EKeys::MouseScrollUp, 1));
                        const FVector Eye = D->Camera->GetActorLocation();
                        Ok = D->Zoom < 1.f;
                        NativeOnMouseButtonDown(G, Input(Point, EKeys::MiddleMouseButton));
                        NativeOnMouseMove(G, Input(Point + FVector2D(20, 20), EKeys::MiddleMouseButton));
                        NativeOnMouseButtonUp(G, Input(Point, EKeys::MiddleMouseButton));
                        Ok &= D->Mode == 2 && !Eye.Equals(D->Camera->GetActorLocation());
                        break;
                    }
                    case 9:
                        Ok = Click(EAction::Lens, 1);
                        break;
                    case 10:
                        Ok = Click(EAction::Resident) && D->Mode == 3;
                        break;
                    case 11:
                        Ok = Click(EAction::Workbench) && Panel == EAction::Workbench;
                        break;
                    case 12:
                        Ok = !CanSubmit() && !Click(EAction::Review) && !Click(EAction::Submit) &&
                             Click(EAction::Destination, -1) && SelectedRoom == 6 &&
                             Click(EAction::Destination, 1) && SelectedRoom == 0 &&
                             Click(EAction::Duration, 4) && DurationTicks == 4 &&
                             Click(EAction::Intervention, 1) && bOutage;
                        break;
                    case 13:
                        Capture(TEXT("Workbench.png"));
                        break;
                    case 14:
                        Ok = Click(EAction::Close) && Click(EAction::People);
                        break;
                    case 15:
                        Ok = Click(EAction::Resident);
                        break;
                    case 16:
                        if (SelectedId == TEXT("fixture-alice"))
                            Ok = Click(EAction::Room) && LocationId() == TEXT("fixture-cafe");
                        break;
                    case 17:
                        if (SelectedId == TEXT("fixture-alice"))
                            Ok = Panel == EAction::Room && Click(EAction::Resident) &&
                                 Panel == EAction::Resident && SelectedId == TEXT("fixture-alice");
                        break;
                    case 18:
                        Ok = Click(EAction::Timeline) && Panel == EAction::Timeline;
                        break;
                    case 19:
                        Ok = Click(EAction::TimelineFilter, 1) && TimelineFilter == 1 &&
                             !Click(EAction::Clock) && !Click(EAction::Speed, 8);
                        break;
                    case 20:
                        Ok = Click(EAction::Workbench);
                        break;
                    case 21:
                        Ok = Click(EAction::History) && Panel == EAction::History;
                        break;
                    case 22:
                        Ok = !Click(EAction::Cancel) && Click(EAction::Close);
                        break;
                    case 23:
                        Ok = Click(EAction::Labels) && LabelMode == 1;
                        break;
                    case 24:
                        Capture(TEXT("Labels.png"));
                        Ok = Click(EAction::Labels) && LabelMode == 2;
                        break;
                    case 25:
                        Ok = Click(EAction::Labels) && LabelMode == 0;
                        if (Ok)
                        {
                            auto& Turns = D->Town->PublicSpeech;
                            Turns.Reset();
                            for (int32 I = 0; I < 3; ++I)
                            {
                                auto& Turn = Turns.AddDefaulted_GetRef();
                                Turn.Tick = D->Town->PublicTick;
                                Turn.ActorId = D->CastList[D->Selected].Id;
                                Turn.ConversationId = I == 1 ? TEXT("other") : TEXT("cafe");
                                Turn.Message = FString::Printf(TEXT("第 %d 句"), I + 1);
                            }
                        }
                        break;
                    case 26:
                        Ok = Click(EAction::Dialogue, D->Selected) && Panel == EAction::Dialogue &&
                             DialoguePages.Num() == 2 && DialoguePages[1].Contains(TEXT("第 3 句"));
                        break;
                    case 27:
                        Ok = Click(EAction::TurnPage, 1) && TurnPage == 1;
                        break;
                    case 28:
                        Ok = Click(EAction::TurnPage, -1) && TurnPage == 0 && Click(EAction::Close);
                        break;
                    case 29: {
                        D->Town->PublicSpeech.Reset();
                        auto& Events = D->Town->PublicTimeline;
                        Events.Reset();
                        const FString& Host = D->CastList[D->Selected].Id;
                        const FString& Guest = D->CastList[(D->Selected + 1) % D->CastList.Num()].Id;
                        auto Add = [&](int32 Tick, const TCHAR* Stamp, const TCHAR* Link, const FString& Actor,
                                       const TCHAR* Words) {
                            auto& Entry = Events.AddDefaulted_GetRef();
                            Entry.Id = FString::Printf(TEXT("fixture-%d"), Tick);
                            Entry.Kind = TEXT("speech");
                            Entry.ActorId = Actor;
                            Entry.Stamp = Stamp;
                            Entry.Link = Link;
                            Entry.Tick = Tick;
                            Entry.Message = Words;
                        };
                        Add(312, TEXT("2026-12-28 08:00"), TEXT("conversation_id:cafe"), Guest, TEXT("早上好，我到咖啡馆了。"));
                        Add(306, TEXT("2026-12-28 07:30"), TEXT("conversation_id:park"), Guest, TEXT("广场见。"));
                        Add(138, TEXT("2026-12-27 17:30"), TEXT("conversation_id:cafe"), Host, TEXT("明早八点在咖啡馆见。"));
                        Ok = Click(EAction::Timeline) && Panel == EAction::Timeline;
                        break;
                    }
                    case 30:
                        Ok = Click(EAction::TimelineFilter, 4) && TimelineFilter == 4 &&
                             TimelineLink == TEXT("conversation_id:cafe") && TimelinePage == 0;
                        break;
                    case 31: {
                        const auto Rows = Targets.FilterByPredicate([](const FTarget& T) {
                            return !T.World && T.Action == EAction::Resident;
                        });
                        Ok = Rows.Num() == 2 && Rows[0].Id == D->Town->PublicTimeline[0].ActorId &&
                             Rows[1].Id == D->Town->PublicTimeline[2].ActorId &&
                             !Click(EAction::TimelineFilter, 4);
                        Capture(TEXT("StoryTrace.png"));
                        break;
                    }
                    case 32:
                        Ok = Click(EAction::TimelineFilter, 0) && TimelineFilter == 0 && TimelineLink.IsEmpty();
                        break;
                    case 33:
                        Ok = Targets.FilterByPredicate([](const FTarget& T) {
                            return T.Action == EAction::TimelineFilter && T.Index == 4;
                        }).Num() == 3 && Click(EAction::Close);
                        break;
                    case 34:
                        if (D->Town->TownSociety.IsValid())
                        {
                            Ok = Click(EAction::Society) && Panel == EAction::Society && SocietyTab == 0;
                            break;
                        }
                        Ok = !Click(EAction::Society);
                        Step = 47;
                        break;
                    case 35:
                    case 37:
                    case 39:
                    case 41: {
                        const int32 Tab = (Step - 35) / 2;
                        const TCHAR* Names[] = {TEXT("Business.png"), TEXT("Issues.png"),
                                                TEXT("Contracts.png"), TEXT("Organizations.png")};
                        Ok = Panel == EAction::Society && Tab == SocietyTab && SocietyPage == 0 && SocietyPages > 0;
                        Capture(Names[Tab]);
                        break;
                    }
                    case 36:
                    case 38:
                    case 40:
                        if (SocietyPages > 1)
                        {
                            const FVector2D P(Size.X - 150 * FMath::Min(Size.X / 1040., Size.Y / 630.), Size.Y / 2);
                            NativeOnMouseWheel(G, Input(P, EKeys::MouseScrollDown, -1));
                            Ok = SocietyPage == 1;
                        }
                        Ok = Ok && Click(EAction::SocietyTab, (Step - 34) / 2);
                        break;
                    case 42:
                        Ok = Click(EAction::SocietyTab, 4);
                        break;
                    case 43:
                        Ok = Panel == EAction::Society && SocietyTab == 4 && SocietyPage == 0;
                        Capture(TEXT("Projects.png"));
                        if (!Targets.ContainsByPredicate([](const auto& T){return T.Action == EAction::LotView;}))
                            Step = 46;
                        break;
                    case 44:
                    case 45:
                    case 46:
                        Ok = Click(EAction::LotView, Step - 43) && D->Town->LotLayer == Step - 43;
                        break;
                    case 47:
                        Ok = Click(EAction::Close) && Panel == EAction::Close && !D->Town->LotLayer;
                        break;
                    case 48:
                        UE_LOG(LogTemp, Display, TEXT("TW_DESK_CHECK_OK"));
                        FGenericPlatformMisc::RequestExit(false);
                        return;
                    }
                }
                if (!Ok)
                {
                    UE_LOG(LogTemp, Error, TEXT("TW_DESK_CHECK_FAILED step=%d targets=%d"), Step, Targets.Num());
                    FGenericPlatformMisc::RequestExitWithStatus(false, 1);
                }
                ++Step;
            }),
        1.f, true, 4.f);
}
#endif
