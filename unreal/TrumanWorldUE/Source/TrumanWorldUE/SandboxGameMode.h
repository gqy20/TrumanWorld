#pragma once

#include "CoreMinimal.h"
#include "GameFramework/GameModeBase.h"
#include "SandboxGameMode.generated.h"

UCLASS()
class ASandboxGameMode : public AGameModeBase
{
    GENERATED_BODY()
public:
    ASandboxGameMode();
    virtual void StartPlay() override;
};
