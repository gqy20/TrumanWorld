#include "TownAtmosphere.h"

#include "ResidentMotion.h"
#include "Animation/SkeletalMeshActor.h"
#include "AudioDefines.h"
#include "Components/AudioComponent.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Components/SkeletalMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "Materials/MaterialInterface.h"
#include "Misc/AutomationTest.h"
#include "Sound/SoundWaveProcedural.h"

namespace
{
constexpr int Rate = 24000;

UAudioComponent *Source(AActor *Owner, float Range)
{
    auto *Audio = NewObject<UAudioComponent>(Owner);
    Audio->SetAutoActivate(false);
    Audio->bStopWhenOwnerDestroyed = true;
    if (Range > 0)
    {
        FSoundAttenuationSettings Settings;
        Settings.bSpatialize = true;
        Settings.bAttenuate = true;
        Settings.AttenuationShapeExtents.X = 200;
        Settings.FalloffDistance = Range;
        Audio->AdjustAttenuation(Settings);
    }
    Audio->RegisterComponent();
    return Audio;
}

USoundWaveProcedural *NewWave(UAudioComponent *Audio)
{
    auto *Wave = NewObject<USoundWaveProcedural>(Audio);
    Wave->SetSampleRate(Rate);
    Wave->NumChannels = 1;
    Wave->Duration = INDEFINITELY_LOOPING_DURATION;
    Audio->SetSound(Wave);
    return Wave;
}

// Keep at most half a second buffered, even when a device stops consuming samples.
void Stream(UAudioComponent *Audio, bool Rain, float Gain, FRandomStream &Noise, float &Low, float &Swell)
{
    if (!Audio)
        return;
    if (Gain <= 0)
    {
        if (Audio->IsPlaying())
            Audio->Stop();
        return;
    }
    auto *Wave = Audio->IsPlaying() ? Cast<USoundWaveProcedural>(Audio->GetSound()) : NewWave(Audio);
    if (Wave && Wave->GetAvailableAudioByteCount() < Rate / 2)
    {
        int16 PCM[Rate / 4];
        for (auto &Sample : PCM)
        {
            const float White = 2 * Noise.FRand() - 1;
            if (Rain)
                Sample = int16(White * (Noise.FRand() < .003f ? 6200 : 1700));
            else
            {
                Low += (White - Low) * .105f;
                Swell = FMath::Fmod(Swell + 1.42f / Rate, 2 * PI);
                Sample = int16((Low + .075f * White) * (8500 + 3600 * FMath::Sin(Swell)));
            }
        }
        Wave->QueueAudio(reinterpret_cast<const uint8 *>(PCM), sizeof(PCM));
    }
    Audio->SetVolumeMultiplier(Gain);
    if (!Audio->IsPlaying())
        Audio->Play();
}

void Impact(UAudioComponent *Audio, FVector Point, bool Ceramic, FRandomStream &Noise)
{
    int16 PCM[Rate / 4];
    float Low = 0;
    for (int I = 0; I < Rate / 4; ++I)
    {
        const float T = float(I) / Rate;
        Low += (2 * Noise.FRand() - 1 - Low) * .14f;
        const float Contact = Ceramic
            ? .45f * FMath::Sin(2 * PI * 1690 * T) + .18f * FMath::Sin(2 * PI * 2837 * T)
            : Low + .25f * FMath::Sin(2 * PI * (125 - 160 * T) * T);
        PCM[I] = int16(10200 * Contact * FMath::Exp((Ceramic ? -24.f : -34.f) * T));
    }
    Audio->SetWorldLocation(Point);
    NewWave(Audio)->QueueAudio(reinterpret_cast<const uint8 *>(PCM), sizeof(PCM));
    Audio->Play();
}

bool Footfall(double Delta, double &Travel)
{
    if (Delta < .1 || Delta > 45)
    {
        Travel = 0;
        return false;
    }
    Travel += Delta;
    if (Travel < 62)
        return false;
    Travel -= 62;
    return true;
}

FTransform Streak(const FVector &Seed, double Time)
{
    const double Drop = FMath::Frac(Seed.Z + Time * 1.2);
    return FTransform(FRotator(-78, 0, 0), FVector(Seed.X + Drop * 200, Seed.Y, 24 + (1 - Drop) * 940),
                      FVector(.32, .013, .013));
}
}

void FTownAtmosphere::Init(AActor *Sun)
{
    auto *World = Sun->GetWorld();
    if (World->AllowAudioPlayback() && World->GetAudioDeviceRaw() && !FParse::Param(FCommandLine::Get(), TEXT("nosound")))
    {
        Surf = Source(Sun, 6400);
        Surf->SetWorldLocation(FVector(0, 2350, 30));
        Roof = Source(Sun, 0);
        for (auto &Voice : Actions)
            Voice.Source = Source(Sun, 1750);
    }
    UE_LOG(LogTemp, Display, TEXT("TW_ATMOSPHERE audio=%d"), Surf.IsValid());
}

void FTownAtmosphere::ToggleMute()
{
    Muted = !Muted;
    UE_LOG(LogTemp, Display, TEXT("TW_ATMOSPHERE muted=%d"), Muted);
}

void FTownAtmosphere::Step(AActor *Sun, const TMap<FString, TWeakObjectPtr<ASkeletalMeshActor>> &Residents,
                           bool Rain, bool Inside, bool Paused)
{
    const double Now = Sun->GetWorld()->GetTimeSeconds();
    if (Rain && !Inside && !Shower.IsValid())
    {
        auto *Drops = NewObject<UInstancedStaticMeshComponent>(Sun);
        Drops->SetStaticMesh(LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cube.Cube")));
        Drops->SetMaterial(0, LoadObject<UMaterialInterface>(nullptr, TEXT("/Game/Generated/Automation/Previews/M_Paper.M_Paper")));
        Drops->SetCollisionEnabled(ECollisionEnabled::NoCollision);
        Drops->SetCastShadow(false);
        Drops->RegisterComponent();
        FRandomStream Scatter(1989);
        for (int I = 0; I < 540; ++I)
        {
            const FVector Seed(Scatter.FRandRange(-2400.f, 2200.f), Scatter.FRandRange(-2500.f, 2500.f), Scatter.FRand());
            Seeds.Add(Seed);
            Streaks.Add(Streak(Seed, Now));
        }
        Drops->AddInstances(Streaks, false, true, false);
        Shower = Drops;
        UE_LOG(LogTemp, Display, TEXT("TW_RAIN_READY instances=%d"), Seeds.Num());
    }
    if (auto *Drops = Shower.Get())
    {
        Drops->SetVisibility(Rain && !Inside);
        if (Rain && !Inside)
        {
            for (int I = 0; I < Seeds.Num(); ++I)
                Streaks[I] = Streak(Seeds[I], Now);
            Drops->BatchUpdateInstancesTransforms(0, Streaks, true, true, true);
        }
    }
    if (!Surf.IsValid())
        return;
    Stream(Surf.Get(), false, Muted ? 0.f : Inside ? .10f : .54f, Noise, Low, Swell);
    Stream(Roof.Get(), true, !Rain || Muted ? 0.f : Inside ? .21f : .53f, Noise, Low, Swell);
    for (auto &Voice : Actions)
        if (Voice.Until > 0 && (Muted || Paused || Now >= Voice.Until))
        {
            if (Voice.Source.IsValid())
                Voice.Source->Stop();
            Voice.Until = 0;
        }
    if (Muted || Paused)
    {
        Strides.Reset();
        return;
    }
    for (auto It = Strides.CreateIterator(); It; ++It)
        if (!Residents.Contains(It.Key()))
            It.RemoveCurrent();
    for (const auto &Pair : Residents)
    {
        auto *Actor = Pair.Value.Get();
        if (!Actor || Actor->IsHidden() || Actor->GetSkeletalMeshComponent()->bPauseAnims)
        {
            Strides.Remove(Pair.Key);
            continue;
        }
        auto *Motion = Cast<UResidentMotion>(Actor->GetSkeletalMeshComponent()->GetAnimInstance());
        const FVector Here = Actor->GetActorLocation();
        const bool HasCup = Motion && Motion->CafeCup.IsValid();
        auto &Stride = Strides.FindOrAdd(Pair.Key, FStride{Here});
        const bool PutDown = HasCup && Stride.Held && Motion->CupLift <= 0;
        Stride.Held = HasCup && Motion->CupLift > 0;
        const bool StepSound = Footfall(FVector::Dist2D(Stride.Last, Here), Stride.Distance);
        Stride.Last = Here;
        if (PutDown || StepSound)
            for (auto &Voice : Actions)
                if (!Voice.Until && Voice.Source.IsValid())
                {
                    Impact(Voice.Source.Get(), PutDown ? Motion->CupRest.GetLocation() : Here, PutDown, Noise);
                    Voice.Until = Now + .35;
                    break;
                }
    }
}

#if WITH_DEV_AUTOMATION_TESTS
IMPLEMENT_SIMPLE_AUTOMATION_TEST(FTownAtmosphereTest, "TrumanWorld.TownAtmosphere",
    EAutomationTestFlags::ClientContext | EAutomationTestFlags::EngineFilter)

bool FTownAtmosphereTest::RunTest(const FString &Parameters)
{
    double Travel = 0;
    TestFalse(TEXT("Half stride"), Footfall(31, Travel));
    TestTrue(TEXT("Full stride"), Footfall(31, Travel));
    TestFalse(TEXT("Snap is silent"), Footfall(100, Travel));
    TestFalse(TEXT("No sound while stationary"), Footfall(0, Travel));
    const FVector Seed(10, 10, .1);
    const auto Start = Streak(Seed, 0).GetLocation(), End = Streak(Seed, .1).GetLocation();
    TestTrue(TEXT("Wind and gravity agree"), End.Z < Start.Z && End.X > Start.X);
    return true;
}
#endif
