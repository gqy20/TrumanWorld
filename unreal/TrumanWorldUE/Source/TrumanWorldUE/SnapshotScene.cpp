#include "SandboxGameMode.h"
#include "Animation/AnimSingleNodeInstance.h"
#include "Animation/AnimSequence.h"
#include "Animation/SkeletalMeshActor.h"
#include "Camera/CameraActor.h"
#include "Components/DirectionalLightComponent.h"
#include "Components/SkeletalMeshComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/DirectionalLight.h"
#include "Engine/SkeletalMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/World.h"
#include "Json.h"
#include "Materials/MaterialInterface.h"
#include "Misc/FileHelper.h"
#include "TimerManager.h"
#include "UnrealClient.h"
#if WITH_EDITOR
#include "AssetCompilingManager.h"
#endif

DEFINE_LOG_CATEGORY_STATIC(LogTrumanSnapshot, Log, All);
DEFINE_LOG_CATEGORY_STATIC(LogTrumanReplay, Log, All);

namespace
{
using FRow = TSharedPtr<FJsonObject>;

bool ReadPoint(const FRow &Row, const TCHAR *Key, FVector &Point)
{
    const TArray<TSharedPtr<FJsonValue>> *V = nullptr;
    return Row->TryGetArrayField(Key, V) && V->Num() == 3 && (*V)[0]->TryGetNumber(Point.X) &&
           (*V)[1]->TryGetNumber(Point.Y) && (*V)[2]->TryGetNumber(Point.Z) && !Point.ContainsNaN();
}

template <typename T> T *GeneratedAsset(const FString &Path, const TCHAR *Folder)
{
    if (!Path.StartsWith(FString(TEXT("/Game/Generated/Automation/")) + Folder) ||
        Path.Contains(TEXT("..")))
        return nullptr;
    return LoadObject<T>(nullptr, *Path);
}
} // namespace

FString ASandboxGameMode::EvidenceDir()
{
    FString Id;
    if (!FParse::Value(FCommandLine::Get(), TEXT("TWEvidence="), Id) || Id.IsEmpty() ||
        Id.Len() > 64)
        return FString();
    for (TCHAR C : Id)
        if (!FChar::IsAlnum(C) && C != TEXT('-'))
            return FString();
    return FPaths::ConvertRelativePathToFull(FPaths::ProjectSavedDir() / TEXT("Automation/runs") / Id);
}

bool ASandboxGameMode::ReadScene(const FString &RelativePath, TSharedPtr<FJsonObject> &OutScene) const
{
    FString File;
    if (EvidenceDir().IsEmpty() || !FFileHelper::LoadFileToString(File, *(EvidenceDir() / RelativePath)))
        return false;
    TSharedPtr<FJsonObject> Data;
    if (!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(File), Data) || !Data.IsValid())
        return false;
    const TArray<TSharedPtr<FJsonValue>> *Items = nullptr;
    const TArray<TSharedPtr<FJsonValue>> *Roads = nullptr;
    if (!Data->TryGetArrayField(TEXT("items"), Items) || !Data->TryGetArrayField(TEXT("roads"), Roads) ||
        Items->IsEmpty() || Items->Num() > 512 || Roads->Num() > 2048)
        return false;
    OutScene = Data;
    return true;
}

bool ASandboxGameMode::BuildWorld(const TSharedPtr<FJsonObject> &Data,
                                  TMap<FString, ASkeletalMeshActor *> &OutAgents)
{
    const TArray<TSharedPtr<FJsonValue>> *Items = nullptr;
    const TArray<TSharedPtr<FJsonValue>> *Roads = nullptr;
    Data->TryGetArrayField(TEXT("items"), Items);
    Data->TryGetArrayField(TEXT("roads"), Roads);
    const int32 Tick = Data->GetIntegerField(TEXT("tick"));
    UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_SNAPSHOT_BEGIN run=%s tick=%d map=%s"),
           *Data->GetStringField(TEXT("run")), Tick, *Data->GetStringField(TEXT("map_id")));
    UWorld *World = GetWorld();
    auto *Cube = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cube.Cube"));
    auto *Ground = GeneratedAsset<UMaterialInterface>(
        TEXT("/Game/Generated/Automation/MI_ground.MI_ground"), TEXT("MI_"));
    auto *Road = GeneratedAsset<UMaterialInterface>(TEXT("/Game/Generated/Automation/MI_road.MI_road"),
                                                    TEXT("MI_"));
    if (!Cube || !Road || !Ground)
        return false;
    auto SpawnMesh = [World](UStaticMesh *Mesh, FVector Pos, float Yaw) {
        auto *Actor = World->SpawnActor<AStaticMeshActor>(Pos, FRotator(0, Yaw, 0));
        auto *Component = Actor->GetStaticMeshComponent();
        Component->SetMobility(EComponentMobility::Movable);
        Component->SetStaticMesh(Mesh);
        Component->SetCollisionEnabled(ECollisionEnabled::NoCollision);
        return Actor;
    };
    auto *Floor = SpawnMesh(Cube, FVector(300, 0, -10), 0);
    Floor->SetActorScale3D(FVector(33, 46, 0.2));
    Floor->GetStaticMeshComponent()->SetMaterial(0, Ground);
    for (const auto &Value : *Roads)
    {
        auto Row = Value->AsObject();
        FVector A, B;
        if (!Row || !ReadPoint(Row, TEXT("start"), A) || !ReadPoint(Row, TEXT("end"), B))
            return false;
        auto *Strip = SpawnMesh(Cube, (A + B) * 0.5, (B - A).Rotation().Yaw);
        Strip->SetActorScale3D(FVector((B - A).Size() / 100 + 1, 1.6, 0.01));
        Strip->GetStaticMeshComponent()->SetMaterial(0, Road);
    }
    int32 Agents = 0;
    for (const auto &Value : *Items)
    {
        auto Row = Value->AsObject();
        FVector Pos;
        if (!Row || !ReadPoint(Row, TEXT("position"), Pos))
            return false;
        FString Id = Row->GetStringField(TEXT("id"));
        FString MeshPath = Row->GetStringField(TEXT("mesh"));
        FString Kind = Row->GetStringField(TEXT("kind"));
        UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_ENTITY tick=%d id=%s kind=%s logical_cm=%s mesh=%s"),
               Tick, *Id, *Kind, *Pos.ToString(), *MeshPath);
        AActor *Actor = nullptr;
        if (Kind == TEXT("place"))
        {
            auto *Mesh = GeneratedAsset<UStaticMesh>(MeshPath, TEXT("Models/"));
            if (!Mesh)
                return false;
            const FBox Box = Mesh->GetBoundingBox();
            if (Box.GetSize().Z <= 0)
                return false;
            const double Scale = 320.0 / Box.GetSize().Z;
            // 剖面展示：建筑向入口背面退让，避免遮挡初始在室内的居民。
            Pos.X += 215;
            Pos -= FRotator(0, 90, 0).RotateVector(
                       FVector(Box.GetCenter().X, Box.GetCenter().Y, Box.Min.Z)) *
                   Scale;
            Actor = SpawnMesh(Mesh, Pos, 90);
            UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_MATERIAL id=%s material=%s"), *Id,
                   *GetNameSafe(Mesh->GetMaterial(0)));
            Actor->SetActorScale3D(FVector(Scale));
        }
        else if (Kind == TEXT("agent"))
        {
            auto *Mesh = GeneratedAsset<USkeletalMesh>(MeshPath, TEXT("Characters/"));
            auto *Clip =
                GeneratedAsset<UAnimSequence>(Row->GetStringField(TEXT("clip")), TEXT("Characters/"));
            if (!Mesh || !Clip || Mesh->GetSkeleton() != Clip->GetSkeleton())
                return false;
            Pos.Y += Row->GetNumberField(TEXT("offset"));
            auto *Avatar = World->SpawnActor<ASkeletalMeshActor>(
                Pos, FRotator(0, Row->GetNumberField(TEXT("yaw")), 0));
            auto *Component = Avatar->GetSkeletalMeshComponent();
            // 回放依赖确定位置：关闭碰撞避免外力扰动。
            Component->SetCollisionEnabled(ECollisionEnabled::NoCollision);
            Component->SetSkeletalMeshAsset(Mesh);
            Component->PlayAnimation(Clip, true);
            if (Row->GetBoolField(TEXT("paused")))
                Component->Stop();
            UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_POSE tick=%d id=%s clip=%s playing=%d"), Tick,
                   *Id, *Clip->GetName(), Component->IsPlaying());
            Actor = Avatar;
            OutAgents.Add(Id, Avatar);
            ++Agents;
        }
        if (!Actor)
            return false;
        Actor->Tags.Add(FName(*Id));
        UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_PRESENT id=%s actual_cm=%s"), *Id,
               *Actor->GetActorLocation().ToString());
    }
#if WITH_EDITOR
    // 动态加载的网格未经过地图预加载，首帧截图前必须等待着色器就绪。
    FAssetCompilingManager::Get().FinishAllCompilation();
#endif
    auto *Sun = World->SpawnActor<ADirectionalLight>(FVector(0, 0, 1800), FRotator(-55, 25, 0));
    Sun->GetLightComponent()->SetMobility(EComponentMobility::Movable);
    Sun->GetLightComponent()->SetCastShadows(false);
    Sun->GetLightComponent()->SetIntensity(4.f);
    auto *Camera = World->SpawnActor<ACameraActor>(FVector(-1900, 0, 2450), FRotator(-45, 0, 0));
    Camera->Tags.Add(TEXT("sandbox_camera"));
    UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_WORLD_BUILT tick=%d agents=%d places=%d roads=%d"), Tick,
           Agents, Items->Num() - Agents, Roads->Num());
    return true;
}

bool ASandboxGameMode::LoadSnapshot()
{
    TSharedPtr<FJsonObject> Data;
    if (!ReadScene(TEXT("scene.json"), Data))
        return false;
    TMap<FString, ASkeletalMeshActor *> Agents;
    if (!BuildWorld(Data, Agents))
        return false;
    const TArray<TSharedPtr<FJsonValue>> *Items = nullptr;
    const TArray<TSharedPtr<FJsonValue>> *Roads = nullptr;
    Data->TryGetArrayField(TEXT("items"), Items);
    Data->TryGetArrayField(TEXT("roads"), Roads);
    UE_LOG(LogTrumanSnapshot, Display, TEXT("TW_SNAPSHOT_READY tick=%d agents=%d places=%d roads=%d"),
           Data->GetIntegerField(TEXT("tick")), Agents.Num(), Items->Num() - Agents.Num(), Roads->Num());
    return true;
}

bool ASandboxGameMode::StartReplay()
{
    TSharedPtr<FJsonObject> Data;
    if (!ReadScene(TEXT("replay-scene.json"), Data))
        return false;
    const TArray<TSharedPtr<FJsonValue>> *Frames = nullptr;
    if (!Data->TryGetArrayField(TEXT("frames"), Frames) || Frames->Num() < 2 || Frames->Num() > 10000)
        return false;
    TMap<FString, ASkeletalMeshActor *> Agents;
    if (!BuildWorld(Data, Agents))
        return false;
    for (auto &Pair : Agents)
        WorldAgents.Add(Pair.Key, Pair.Value);
    for (const auto &Value : *Frames)
    {
        auto Row = Value->AsObject();
        const TSharedPtr<FJsonObject> *AgentRows = nullptr;
        if (!Row || !Row->TryGetObjectField(TEXT("agents"), AgentRows))
            return false;
        FReplayFrame Frame;
        Frame.Seconds = Row->GetNumberField(TEXT("seconds"));
        Frame.Tick = Row->GetIntegerField(TEXT("tick"));
        for (auto &Entry : (*AgentRows)->Values)
        {
            auto Agent = Entry.Value->AsObject();
            // UE5.9 JSON 键是 FSharedString，需显式转 FString 才能进我们的 TMap。
            const FString Key(Entry.Key);
            FWorldAgentState State;
            if (!Agent || !ReadPoint(Agent, TEXT("position"), State.Position))
                return false;
            State.Yaw = Agent->GetNumberField(TEXT("yaw"));
            State.Action = Agent->GetStringField(TEXT("action"));
            State.ClipPath = Agent->GetStringField(TEXT("clip"));
            State.bPaused = Agent->GetBoolField(TEXT("paused"));
            State.Clip = GeneratedAsset<UAnimSequence>(State.ClipPath, TEXT("Characters/"));
            TWeakObjectPtr<ASkeletalMeshActor> *ActorSlot = WorldAgents.Find(Key);
            ASkeletalMeshActor *Actor = ActorSlot ? ActorSlot->Get() : nullptr;
            auto *Mesh = Actor ? Actor->GetSkeletalMeshComponent()->GetSkeletalMeshAsset() : nullptr;
            if (!State.Clip || !Mesh || Mesh->GetSkeleton() != State.Clip->GetSkeleton())
            {
                UE_LOG(LogTrumanReplay, Error, TEXT("TW_REPLAY_FAILED reason=bad_clip id=%s clip=%s"),
                       *Key, *State.ClipPath);
                return false;
            }
            Frame.Agents.Add(Key, MoveTemp(State));
        }
        if (Frame.Agents.Num() != WorldAgents.Num())
            return false;
        ReplayFrames.Add(MoveTemp(Frame));
    }
    ReplayShots.Add(TPair<double, FString>(1.5, EvidenceDir() / TEXT("Replay000.png")));
    ReplayShots.Add(TPair<double, FString>(9.0, EvidenceDir() / TEXT("Replay001.png")));
    ReplayShots.Add(TPair<double, FString>(13.5, EvidenceDir() / TEXT("Replay002.png")));
    ApplyReplayFrame(0);
    GetWorldTimerManager().SetTimer(ReplayTimer, this, &ASandboxGameMode::StepReplay, 1.f / 30.f, true);
    FScreenshotRequest::OnScreenshotRequestProcessed().AddLambda([this] {
        bShotPending = false;
        if (bReplayFinished && ReplayShotIndex >= ReplayShots.Num())
            FGenericPlatformMisc::RequestExit(false);
    });
    UE_LOG(LogTrumanReplay, Display,
           TEXT("TW_REPLAY_READY run=%s source=%s frames=%d duration_s=%.1f agents=%d"),
           *Data->GetStringField(TEXT("run")), *Data->GetStringField(TEXT("source")), ReplayFrames.Num(),
           ReplayFrames.Last().Seconds, WorldAgents.Num());
    return true;
}

void ASandboxGameMode::ApplyAgentClip(ASkeletalMeshActor &Actor, const FWorldAgentState &State,
                                       int32 Tick)
{
    // UE 自动名无法与计划键对应，日志一律用 Actor Tag 里的贯穿 ID。
    const FString Id = Actor.Tags.Num() ? Actor.Tags[0].ToString() : Actor.GetName();
    auto *Component = Actor.GetSkeletalMeshComponent();
    auto *Instance = Component->GetSingleNodeInstance();
    auto *Current = Instance ? Cast<UAnimSequence>(Instance->GetCurrentAsset()) : nullptr;
    // 暂停不等于冻结：交谈中的居民保持播放交谈动作。
    const bool bShouldPlay = State.Action == TEXT("talk") || !State.bPaused;
    if (Current != State.Clip)
    {
        UE_LOG(LogTrumanReplay, Display, TEXT("TW_AGENT_TRANSITION tick=%d id=%s from=%s to=%s"), Tick,
               *Id, *GetNameSafe(Current), *State.ClipPath);
        Component->PlayAnimation(State.Clip, true);
    }
    if (bShouldPlay != Component->IsPlaying())
    {
        if (bShouldPlay)
            Component->PlayAnimation(State.Clip, true);
        else
            Component->Stop();
        UE_LOG(LogTrumanReplay, Display, TEXT("TW_ANIMATION_CHANGED tick=%d id=%s playing=%d"), Tick,
               *Id, bShouldPlay ? 1 : 0);
    }
}

void ASandboxGameMode::ApplyReplayFrame(int32 Index)
{
    const FReplayFrame &Frame = ReplayFrames[Index];
    UE_LOG(LogTrumanReplay, Display, TEXT("TW_FRAME_BEGIN tick=%d index=%d"), Frame.Tick, Index);
    ApplyWorldFrame(Frame.Tick, Frame.Agents);
    UE_LOG(LogTrumanReplay, Display, TEXT("TW_FRAME_APPLIED tick=%d seconds=%.2f index=%d"), Frame.Tick,
           Frame.Seconds, Index);
}

void ASandboxGameMode::ApplyWorldFrame(int32 Tick, const TMap<FString, FWorldAgentState> &Agents)
{
    for (auto &Pair : WorldAgents)
    {
        ASkeletalMeshActor *Actor = Pair.Value.Get();
        const FWorldAgentState *State = Agents.Find(Pair.Key);
        if (!Actor || !State)
        {
            UE_LOG(LogTrumanReplay, Error, TEXT("TW_REPLAY_FAILED reason=missing_agent id=%s"),
                   *Pair.Key);
            FGenericPlatformMisc::RequestExitWithStatus(false, 1);
            return;
        }
        Actor->SetActorLocation(State->Position, false, nullptr, ETeleportType::TeleportPhysics);
        Actor->SetActorRotation(FRotator(0.f, State->Yaw, 0.f));
        ApplyAgentClip(*Actor, *State, Tick);
        UE_LOG(LogTrumanReplay, Display,
               TEXT("TW_AGENT_POSITION tick=%d id=%s planned_cm=%s playing=%d"), Tick, *Pair.Key,
               *State->Position.ToString(), Actor->GetSkeletalMeshComponent()->IsPlaying() ? 1 : 0);
        const double Drift = (Actor->GetActorLocation() - State->Position).Size();
        if (Drift > 1.0)
            UE_LOG(LogTrumanReplay, Error, TEXT("TW_POSITION_DRIFT tick=%d id=%s delta_cm=%.2f"), Tick, *Pair.Key,
                   Drift);
    }
}

void ASandboxGameMode::StepReplay()
{
    ReplayTime += 1.0 / 30.0;
    while (ReplayFrameIndex + 1 < ReplayFrames.Num() &&
           ReplayTime >= ReplayFrames[ReplayFrameIndex + 1].Seconds)
        ApplyReplayFrame(++ReplayFrameIndex);
    if (ReplayFrameIndex + 1 < ReplayFrames.Num())
    {
        const FReplayFrame &From = ReplayFrames[ReplayFrameIndex];
        const FReplayFrame &To = ReplayFrames[ReplayFrameIndex + 1];
        const float Alpha =
            static_cast<float>((ReplayTime - From.Seconds) / (To.Seconds - From.Seconds));
        for (auto &Pair : WorldAgents)
        {
            ASkeletalMeshActor *Actor = Pair.Value.Get();
            const FWorldAgentState *A = From.Agents.Find(Pair.Key);
            const FWorldAgentState *B = To.Agents.Find(Pair.Key);
            if (Actor && A && B)
                Actor->SetActorLocation(FMath::Lerp(A->Position, B->Position, Alpha), false, nullptr,
                                        ETeleportType::TeleportPhysics);
        }
    }
    if (!bShotPending && ReplayShotIndex < ReplayShots.Num() &&
        ReplayTime >= ReplayShots[ReplayShotIndex].Key)
    {
        bShotPending = true;
        UE_LOG(LogTrumanReplay, Display, TEXT("TW_CAPTURE_REQUEST file=%s"),
               *ReplayShots[ReplayShotIndex].Value);
        FScreenshotRequest::RequestScreenshot(ReplayShots[ReplayShotIndex].Value, false, false);
        ++ReplayShotIndex;
    }
    if (!bReplayFinished && ReplayTime >= ReplayFrames.Last().Seconds)
        FinishReplay();
}

void ASandboxGameMode::FinishReplay()
{
    if (bReplayFinished)
        return;

    bReplayFinished = true;
    GetWorldTimerManager().ClearTimer(ReplayTimer);
    TArray<FString> Keys;
    WorldAgents.GetKeys(Keys);
    Keys.Sort();
    FString Out = TEXT("{\n");
    for (const FString &Key : Keys)
    {
        auto *Actor = WorldAgents[Key].Get();
        const FVector P = Actor ? Actor->GetActorLocation() : FVector::ZeroVector;
        auto *Component = Actor ? Actor->GetSkeletalMeshComponent() : nullptr;
        auto *Instance = Component ? Component->GetSingleNodeInstance() : nullptr;
        Out += FString::Printf(
            TEXT("  \"%s\": {\"position_cm\": [%.2f, %.2f, %.2f], \"clip\": \"%s\"},\n"), *Key, P.X, P.Y,
            P.Z, Instance ? *GetNameSafe(Instance->GetCurrentAsset()) : TEXT("none"));
    }
    Out += FString::Printf(TEXT("  \"frames\": %d\n}\n"), ReplayFrames.Num());
    if (!FFileHelper::SaveStringToFile(Out,
                                  *(EvidenceDir() / TEXT("replay-final.json")),
                                  FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM))
    {
        UE_LOG(LogTrumanReplay, Error, TEXT("TW_REPLAY_FAILED reason=write_final"));
        FGenericPlatformMisc::RequestExitWithStatus(false, 1);
        return;
    }
    UE_LOG(LogTrumanReplay, Display, TEXT("TW_REPLAY_DONE agents=%d frames=%d duration_s=%.2f"),
           WorldAgents.Num(), ReplayFrames.Num(), ReplayFrames.Last().Seconds);
    if (!bShotPending && ReplayShotIndex >= ReplayShots.Num())
        FGenericPlatformMisc::RequestExit(false);
}
