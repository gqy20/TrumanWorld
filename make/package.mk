WEB_DIST ?= dist
.PHONY: package-windows
package-windows: export EXPORT_STATIC := 1
package-windows: export UV_PROJECT_ENVIRONMENT := $(CURDIR)/backend/.venv-build
package-windows: ## Web 单机包，WEB_DIST 指定输出目录
	pnpm --dir $(FRONTEND_DIR) build
	uv run --project $(BACKEND_DIR) --frozen --no-default-groups --with "pyinstaller>=6" pyinstaller packaging/trumanworld.spec --distpath "$(WEB_DIST)" --workpath build

.PHONY: release-check release-build release-package
release-build: ## 编译独立 Win64 Shipping 试玩版
	$(MAKE) ue-package UE_CONFIG=Shipping

release-package: ## 使用最新 Shipping 构建生成便携包并核对发行清单
	$(MAKE) ue-release UE_CONFIG=Shipping
	$(MAKE) release-check

release-check: ## 复核试玩压缩包 SHA256、入口、Shipping 程序和逐文件摘要
	$(PY) tools/unreal/stage_client.py

UE_CLIENT ?= dist/UE-Demo/Windows
UE_DISPLAY ?= 1280x720
UE_QUALITY ?= medium
UE_FPS ?= 60
UE_PLAY = "$(UE_CLIENT)/Client/Python/python.exe" -EsSB -X utf8 "$(UE_CLIENT)/Client/tools/unreal/packaged_play.py" --resolution $(UE_DISPLAY) --quality $(UE_QUALITY) --fps $(UE_FPS)

.PHONY: ue-package-play ue-package-host ue-package-test ue-package-soak
ue-package-play: ## 启动独立游戏，支持 UE_DISPLAY、UE_QUALITY 和 UE_FPS
	$(UE_PLAY)

.PHONY: ue-device-check
GPU ?= 0
ue-device-check: ## 离屏核验 Development 独立包的指定显卡，GPU=0，RESOLUTION=1920x1080 或 2560x1440
	"$(UE_CLIENT)/Client/Python/python.exe" -EsSB -X utf8 "$(UE_CLIENT)/Client/tools/unreal/device_check.py" --adapter "$(GPU)" --resolution "$(or $(RESOLUTION),1920x1080)"

.PHONY: release-device
release-device: ## 核验 Shipping 包 360 帧，指定 GPU 时用 GPU_NAME 核对实际显卡
	"dist/UE-Preview/Windows/Client/Python/python.exe" -EsSB -X utf8 "dist/UE-Preview/Windows/Client/tools/unreal/device_check.py" --resolution "$(or $(RESOLUTION),1920x1080)" --quality "$(or $(QUALITY),high)" $(if $(GPU_NAME),--adapter "$(GPU)" --expect-gpu "$(GPU_NAME)")

ue-package-host: ## 使用随包运行时验证离线后端、四种身份与读档
	$(UE_PLAY) --check host

ue-package-test: ## 离屏验证独立包菜单、建档、身份切换和退出，需 FFmpeg
	$(UE_PLAY) --check showcase

ue-package-soak: ## 30 人离屏长测，DURATION 为秒，不录制，退出后复核读档
	$(UE_PLAY) --check live --duration "$(DURATION)"
