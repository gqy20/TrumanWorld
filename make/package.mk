WEB_DIST ?= dist
.PHONY: package-windows
package-windows: export EXPORT_STATIC := 1
package-windows: export UV_PROJECT_ENVIRONMENT := $(CURDIR)/backend/.venv-build
package-windows: ## Web 单机包，WEB_DIST 指定输出目录
	pnpm --dir $(FRONTEND_DIR) build
	uv run --project $(BACKEND_DIR) --frozen --no-default-groups --with "pyinstaller>=6" pyinstaller packaging/trumanworld.spec --distpath "$(WEB_DIST)" --workpath build

UE_CLIENT ?= dist/UE-Demo/Windows
UE_DISPLAY ?= 1280x720
UE_QUALITY ?= medium
UE_FPS ?= 60
UE_PLAY = "$(UE_CLIENT)/Client/Python/python.exe" -EsSB -X utf8 "$(UE_CLIENT)/Client/tools/unreal/packaged_play.py" --resolution $(UE_DISPLAY) --quality $(UE_QUALITY) --fps $(UE_FPS)

.PHONY: ue-package-play ue-package-host ue-package-test ue-package-soak
ue-package-play: ## 启动独立游戏，支持 UE_DISPLAY、UE_QUALITY 和 UE_FPS
	$(UE_PLAY)

ue-package-host: ## 使用随包运行时验证离线后端、四种身份与读档
	$(UE_PLAY) --check host

ue-package-test: ## 离屏验证独立包菜单、建档、身份切换和退出，需 FFmpeg
	$(UE_PLAY) --check showcase

ue-package-soak: ## 30 人离屏长测，DURATION 为秒，不录制，退出后复核读档
	$(UE_PLAY) --check live --duration "$(DURATION)"
