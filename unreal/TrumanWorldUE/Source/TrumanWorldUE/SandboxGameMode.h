#pragma once

#include "CoreMinimal.h"
#include "GameFramework/GameModeBase.h"
#include "SandboxGameMode.generated.h"

UCLASS()
class ASandboxGameMode : public AGameModeBase
{
    GENERATED_BODY()
    bool LoadSnapshot();
public:
    ASandboxGameMode();
    virtual void StartPlay() override;
};
