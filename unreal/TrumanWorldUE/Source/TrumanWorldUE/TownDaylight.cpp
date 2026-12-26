#include "SandboxGameMode.h"
#include "TownExterior.h"
#include "Components/DirectionalLightComponent.h"
#include "Components/InputComponent.h"
#include "Components/ExponentialHeightFogComponent.h"
#include "Components/PointLightComponent.h"
#include "Components/SkyAtmosphereComponent.h"
#include "Engine/DirectionalLight.h"
#include "Engine/ExponentialHeightFog.h"
#include "Engine/PointLight.h"
#include "Engine/World.h"
#include "GameFramework/PlayerController.h"
#include "InputCoreTypes.h"

void ASandboxGameMode::InitDaylight(ADirectionalLight *Sun, ADirectionalLight *Fill, float Hour)
{
    KeyLight = Sun;
    FillLight = Fill;
    auto *Sky = NewObject<USkyAtmosphereComponent>(this);
    Sky->RegisterComponent();
    CastChecked<UDirectionalLightComponent>(Sun->GetLightComponent())->SetAtmosphereSunLight(true);
    TownFog = GetWorld()->SpawnActor<AExponentialHeightFog>();
    TownFog->GetComponent()->SetMobility(EComponentMobility::Movable);
    for (const FVector &Pos : LightAnchors)
    {
        auto *Lamp = GetWorld()->SpawnActor<APointLight>(Pos, FRotator::ZeroRotator);
        auto *Light = Lamp->PointLightComponent.Get();
        Light->SetMobility(EComponentMobility::Movable);
        Light->SetCastShadows(false);
        Light->SetLightColor(FLinearColor(1.f, .53f, .21f));
        Light->SetAttenuationRadius(455);
        Lanterns.Add(Lamp);
    }
    Overcast = FParse::Param(FCommandLine::Get(), TEXT("TWOvercast"));
    FParse::Value(FCommandLine::Get(), TEXT("TWHour="), Hour);
    SetTownHour(Hour);
    auto *Player = GetWorld()->GetFirstPlayerController();
    if (Player)
    {
        EnableInput(Player);
        FInputKeyBinding Weather(FInputChord(EKeys::F9), IE_Pressed);
        Weather.KeyDelegate.GetDelegateForManualSet().BindWeakLambda(this, [this] {
            Overcast = !Overcast;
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
    const auto Gold = FMath::Lerp(FLinearColor(1,.38f,.12f), FLinearColor(1,.92f,.8f), Noon);
    auto *Sun = KeyLight->GetLightComponent();
    auto *Fill = FillLight->GetLightComponent();
    KeyLight->SetActorRotation(FRotator(-9 - 37 * FMath::Abs(Arc), 30 + (Hour - 12) * 13, 0));
    Sun->SetLightColor(FMath::Lerp(FLinearColor(.24f,.39f,.84f), Gold, Day));
    Sun->SetIntensity((.57f + Day * (1.45f + Noon * .73f)) * (Overcast ? .45f : 1.f));
    Fill->SetLightColor(FMath::Lerp(FLinearColor(.38f,.51f,.88f), FLinearColor(.9f,.95f,1), Day));
    Fill->SetIntensity(.62f + Day * (.15f + Noon * 1.48f));
    for (const auto &Lamp : Lanterns)
        if (Lamp.IsValid())
            Lamp->GetLightComponent()->SetIntensity(1300 * Lamps);
    SetTownWeather(KeyLight.Get(), Overcast);
    auto *Fog = TownFog->GetComponent();
    Fog->SetFogDensity(Overcast ? .065f : .003f + (1 - Noon) * Day * .017f);
    Fog->SetStartDistance(950);
    Fog->SetFogInscatteringColor(FMath::Lerp(FLinearColor(.015f,.025f,.08f), Gold * .65f, Day));
    if (FMath::FloorToInt(LastHour) != FMath::FloorToInt(Hour))
        UE_LOG(LogTemp, Display, TEXT("TW_DAYLIGHT hour=%.2f overcast=%d lights=%d"), Hour, Overcast, Lanterns.Num());
    LastHour = Hour;
}
