#include "SandboxGameMode.h"
#include "TownExterior.h"
#include "Components/DirectionalLightComponent.h"
#include "Components/InputComponent.h"
#include "Components/ExponentialHeightFogComponent.h"
#include "Components/PointLightComponent.h"
#include "Components/PostProcessComponent.h"
#include "Components/SkyAtmosphereComponent.h"
#include "Engine/DirectionalLight.h"
#include "Engine/ExponentialHeightFog.h"
#include "Engine/PointLight.h"
#include "Engine/World.h"
#include "GameFramework/PlayerController.h"
#include "InputCoreTypes.h"
#include "TimerManager.h"
#include "TownAtmosphere.h"

void ASandboxGameMode::InitDaylight(ADirectionalLight *Sun, ADirectionalLight *Fill, float Hour)
{
    KeyLight = Sun;
    FillLight = Fill;
    auto *Sky = NewObject<USkyAtmosphereComponent>(this);
    Sky->RegisterComponent();
    auto *Key = CastChecked<UDirectionalLightComponent>(Sun->GetLightComponent());
    Key->SetForwardShadingPriority(1);
    Key->SetAtmosphereSunLight(true);
    Key->SetShadowBias(.36f);
    Key->SetShadowSlopeBias(.43f);
    auto *Post = NewObject<UPostProcessComponent>(Sun);
    Post->bUnbound = true;
    Post->Settings.bOverride_AutoExposureBias = true;
    Post->Settings.bOverride_ScreenSpaceReflectionQuality = true;
    Post->Settings.ScreenSpaceReflectionQuality = 65.f;
    Post->RegisterComponent();
    TownFog = GetWorld()->SpawnActor<AExponentialHeightFog>();
    TownFog->GetComponent()->SetMobility(EComponentMobility::Movable);
    for (const FVector &Pos : LightAnchors)
    {
        auto *Lamp = GetWorld()->SpawnActor<APointLight>(Pos, FRotator::ZeroRotator);
        auto *Light = Lamp->PointLightComponent.Get();
        Light->SetMobility(EComponentMobility::Movable);
        Light->SetCastShadows(false);
        Light->SetLightColor(FLinearColor(1.f, .65f, .36f));
        Light->SetSourceRadius(11.f);
        Light->SetSpecularScale(.36f);
        Light->SetAttenuationRadius(455);
        Lanterns.Add(Lamp);
    }
    Raining = FParse::Param(FCommandLine::Get(), TEXT("TWRain"));
    Overcast = Raining || FParse::Param(FCommandLine::Get(), TEXT("TWOvercast"));
    FParse::Value(FCommandLine::Get(), TEXT("TWHour="), Hour);
    SetTownHour(Hour);
    auto Atmosphere = MakeShared<FTownAtmosphere>();
    Atmosphere->Init(Sun);
    FTimerHandle WeatherTimer;
    GetWorldTimerManager().SetTimer(WeatherTimer, FTimerDelegate::CreateWeakLambda(this, [this, Atmosphere] {
        if (KeyLight.IsValid())
            Atmosphere->Step(KeyLight.Get(), WorldAgents, Raining, !ActiveInterior().IsEmpty(),
                             bLiveStale || (LiveTick >= 0 && MotionRate <= 0));
    }), 1.f / 24, true);
    auto *Player = GetWorld()->GetFirstPlayerController();
    if (Player)
    {
        EnableInput(Player);
        FInputKeyBinding Mute(FInputChord(EKeys::F8), IE_Pressed);
        Mute.KeyDelegate.GetDelegateForManualSet().BindWeakLambda(this, [Atmosphere] {
            Atmosphere->ToggleMute();
        });
        InputComponent->KeyBindings.Add(MoveTemp(Mute));
        FInputKeyBinding Weather(FInputChord(EKeys::F9), IE_Pressed);
        Weather.KeyDelegate.GetDelegateForManualSet().BindWeakLambda(this, [this] {
            const bool WasRain = Raining;
            Raining = Overcast && !WasRain;
            Overcast = !WasRain;
            const float HourNow = LastHour;
            LastHour = -1;
            SetTownHour(HourNow);
        });
        InputComponent->KeyBindings.Add(MoveTemp(Weather));
        FInputKeyBinding Clock(FInputChord(EKeys::F10), IE_Pressed);
        Clock.KeyDelegate.GetDelegateForManualSet().BindWeakLambda(this, [this] {
            SetTownHour(FMath::Fmod(LastHour + 3.f, 24.f));
        });
        InputComponent->KeyBindings.Add(MoveTemp(Clock));
    }
}

void ASandboxGameMode::SetTownHour(float Hour)
{
    if (!KeyLight.IsValid() || !FillLight.IsValid() || !FMath::IsFinite(Hour) ||
        Hour < 0 || Hour >= 24 || FMath::Abs(LastHour - Hour) < .01f)
        return;
    const float Arc = FMath::Cos((Hour - 12.5f) * PI / 12.f);
    const float Day = FMath::SmoothStep(-.16f, .20f, Arc);
    const float Noon = FMath::SmoothStep(.02f, .78f, Arc);
    const float Lamps = 1 - FMath::SmoothStep(-.08f, .2f, Arc);
    const auto Gold = FMath::Lerp(FLinearColor(1,.68f,.48f), FLinearColor(1,.94f,.86f), Noon);
    auto *Sun = CastChecked<UDirectionalLightComponent>(KeyLight->GetLightComponent());
    auto *Fill = FillLight->GetLightComponent();
    KeyLight->SetActorRotation(FRotator(-14 - 32 * FMath::Abs(Arc), 30 + (Hour - 12) * 13, 0));
    Sun->SetLightSourceAngle(Overcast ? 6.f : 3.6f - Noon * 1.6f);
    Sun->SetSpecularScale(.12f + Day * (.28f + .4f * Noon));
    Sun->SetLightColor(FMath::Lerp(FLinearColor(.30f,.44f,.81f), Gold, Day));
    Sun->SetIntensity((.48f + Day * (1.18f + Noon * 1.09f)) * (Overcast ? .45f : 1.f));
    Fill->SetLightColor(FMath::Lerp(FLinearColor(.46f,.59f,.88f), FLinearColor(.82f,.91f,1), Day));
    Fill->SetIntensity(.67f + Day * (.54f + Noon * 1.03f) + .65f * Day * (1 - Noon));
    if (auto *Post = KeyLight->FindComponentByClass<UPostProcessComponent>())
        Post->Settings.AutoExposureBias = GetDefault<UPostProcessComponent>()->Settings.AutoExposureBias
            + .22f - .27f * Day + (Overcast ? .18f : 0.f);
    for (const auto &Lamp : Lanterns)
        if (Lamp.IsValid())
        {
            const bool Dark = BlackoutLocationIds.ContainsByPredicate([&](const FString &Id) {
                const FVector *Center = LightCenters.Find(Id);
                return Center && FVector::DistSquared2D(Lamp->GetActorLocation(), *Center) <= 380. * 380.;
            });
            Lamp->GetLightComponent()->SetIntensity(Dark ? 0.f : 1120.f * Lamps);
        }
    SetTownWeather(KeyLight.Get(), Overcast, Raining);
    auto *Fog = TownFog->GetComponent();
    Fog->SetFogDensity(Raining ? .075f : Overcast ? .048f : .003f + (1 - Noon) * Day * .009f);
    Fog->SetStartDistance(950);
    Fog->SetFogInscatteringColor(FMath::Lerp(FLinearColor(.015f,.025f,.08f),
                                              FLinearColor(.45f,.53f,.65f), Day));
    if (FMath::FloorToInt(LastHour) != FMath::FloorToInt(Hour))
        UE_LOG(LogTemp, Display, TEXT("TW_DAYLIGHT hour=%.2f overcast=%d lights=%d rain=%d"), Hour, Overcast, Lanterns.Num(), Raining);
    LastHour = Hour;
}
