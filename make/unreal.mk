.PHONY: ue-launch
ue-launch: ## 启动已打包的 UE 客户端，参数通过 UE_ARGS 传入
	$(PY) tools/unreal/package_demo.py launch $(UE_ARGS)

PLAY := $(PY) tools/unreal/play.py
DURATION ?= 120
.PHONY: ue-doctor ue-build ue-import ue-characters ue-test ue-check ue-tools-test ue-logs ue-snapshot ue-play ue-live ue-test-menu ue-test-live ue-test-retry ue-test-guide ue-showcase ue-benchmark ue-record ue-video ue-package ue-release ue-run
ue-doctor: ## 检查 UE 5.9 与编译工具链
	$(UET) doctor

ue-build: ue-doctor ## 增量编译与居民行为树
	$(UET) build

ue-test: ue-build ## UE 自动化测试
	$(UET) test

ue-check: ## 重建资产并跑 UE 全管线
	$(UET) check

ue-tools-test: ## 无需引擎的 UE 工具链测试
	$(PY) -m unittest discover -s tools/unreal

ue-import: ## 导入小镇资产
	$(UET) import $(UE_ARGS)

ue-characters: ## 构建基础居民
	$(UET) characters

ue-snapshot: ## Studio 场景截图，VIEW=Island
	$(UET) snapshot --studio-cast $(if $(VIEW),--town-view "$(VIEW)") $(UE_ARGS)

ue-logs: ## 查询最近一次或指定 RUN_ID 的日志
	$(UET) logs $(if $(RUN_ID),--run-id "$(RUN_ID)")

AI_MODE ?= offline
AI_TRIAL ?= first
AI_STEPS ?= 24
AI_SEED ?= 42
AI_BUDGET_USD ?= 5
AI_STUDY ?=
AI_FOCUS ?= on
.PHONY: town-trial town-report ue-ai-play ue-ai-check
town-trial: ## 30 人定步实验，AI_STEPS=312 跨日，AI_SEED=42，AI_MODE=hybrid/full 付费，AI_STUDY 共用预算
	uv run --directory backend --frozen python -m scripts.town_trial --mode "$(AI_MODE)" --trial "$(AI_TRIAL)" --steps "$(AI_STEPS)" --seed "$(AI_SEED)" --budget-usd "$(AI_BUDGET_USD)" --study "$(AI_STUDY)" --focus "$(AI_FOCUS)"

town-report: ## 本地复核跨日对照请求、费用、公开事件和配对差值，指定 AI_STUDY
	uv run --directory backend --frozen python -m scripts.town_study --study "$(AI_STUDY)"

ue-ai-play: ue-build ## 30 人独立实验存档，AI_MODE=hybrid/full 时对话和决策付费
	$(PLAY) --ai-mode "$(AI_MODE)" --trial "$(AI_TRIAL)" --population 30 --role truman

ue-ai-check: ue-build ## 离屏跑导演引导与对话，AI_MODE=hybrid/full 付费
	$(PLAY) --ai-mode "$(AI_MODE)" --trial "$(AI_TRIAL)" --check guide

ue-play: ## 本地存档，选填 POPULATION=30 ROLE=director
	$(PLAY) $(if $(POPULATION),--population "$(POPULATION)") $(if $(ROLE),--role "$(ROLE)")

ue-live: ## 用已打包客户端启动临时世界
	$(PY) tools/unreal/live_demo.py $(UE_ARGS)

ue-record: ## 录制打包客户端，DURATION 为秒，OUTPUT 为新 MP4 路径
	$(PY) tools/unreal/live_demo.py --duration "$(DURATION)" --record "$(or $(OUTPUT),build/live.mp4)"

ue-test-menu: ## 验证菜单
	$(PLAY) --check menu

ue-test-guide: ue-build ## 离屏验证停电、恢复供电、交谈与返回导演工作台
	$(PLAY) --check guide

ue-test-retry: ue-build ## 离屏验证交谈冲突、草稿隔离与手动重发
	$(PLAY) --check retry

ue-test-live: ## 验证实时行动
	$(PLAY) --check live

ue-benchmark: ue-build ## 同一 30 人玩法路线离屏测帧，不录制
	$(PLAY) --check benchmark

ue-showcase: ue-build ## 临时世界完整玩法验收、录制、拼接与解码
	$(PLAY) --check showcase

ue-video: ## 重新拼接 MENU_ID 和 RUN_ID 对应的 HUD 录像
	$(PY) tools/unreal/hud_video.py "$(MENU_ID)" "$(RUN_ID)"

UE_CONFIG ?= Development
ue-package: ## 构建 Win64，默认 Development，UE_CONFIG=Shipping 生成试玩版
	$(PY) tools/unreal/package_demo.py build --config "$(UE_CONFIG)"

ue-release: ## 生成便携客户端，UE_CONFIG 对应构建配置
	$(PY) tools/unreal/package_demo.py release --config "$(UE_CONFIG)"

ue-run: ## 其他 UE 子命令，UE_ARGS 指定完整参数
	$(UET) $(UE_ARGS)

PROFILE ?= newcomer
VISIBLE ?= 0
export PROFILE RUN VISIBLE RESOLUTION QUALITY FPS
ifeq ($(VISIBLE),0)
ue-playtest ue-playtest-suite: ue-build
endif
PLAYTEST := $(PY) tools/unreal/playtest.py
.PHONY: ue-playtest ue-playtest-suite ue-playtest-step ue-playtest-report ue-playtest-summary
ue-playtest: ## 默认离屏 AI 试玩，指定 RUN 和 PROFILE，VISIBLE=1 打开正式版
	$(PLAYTEST) one

ue-playtest-suite: ## 串行启动三名玩家，指定 RUN 批次
	$(PLAYTEST) suite

ue-playtest-step: ## 通过标准输入发送一条 JSON 操作，指定 RUN 局名
	@$(PLAYTEST) step

ue-playtest-report: ## 重建单局字幕、视频与报告，指定 RUN
	$(PLAYTEST) report

ue-playtest-summary: ## 汇总各局与版本对比，RUN 为汇总文件名
	$(PLAYTEST) summary
