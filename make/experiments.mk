AI_MODE ?= offline
AI_TRIAL ?= first
AI_STEPS ?= 24
AI_SEED ?= 42
AI_BUDGET_USD ?= 5
AI_STUDY ?=
AI_FOCUS ?= on
AI_PLAN ?=
AI_PARTIAL ?= 0
AI_PAID ?= 0
TOWN := $(BACKEND_RUN) python -X utf8 -m

.PHONY: town-benchmark town-benchmark-view
town-benchmark town-benchmark-view: override export TRUMANWORLD_OFFLINE_TESTS := 1
town-benchmark town-benchmark-view: override export TRUMANWORLD_LLM_API_KEY := test-key
town-benchmark: ## 离线验证跨日记忆、信息传播、停电和营业复议，输出 JSON
	@$(TOWN) scripts.town_benchmark

town-benchmark-view: ## 在终端对比赴约、隔夜续谈和营业复议结果
	@$(TOWN) scripts.town_benchmark --view

.PHONY: town-trial town-report town-plan town-batch town-status town-budget town-stop town-resume town-audit
town-trial: ## 30 人单场实验，默认离线，AI_MODE=hybrid/full 付费
	$(TOWN) scripts.town_trial --mode "$(AI_MODE)" --trial "$(AI_TRIAL)" --steps "$(AI_STEPS)" --seed "$(AI_SEED)" --budget-usd "$(AI_BUDGET_USD)" --study "$(AI_STUDY)" --focus "$(AI_FOCUS)"

town-report: ## 复核公开帧和账本，AI_PARTIAL=1 单独生成阶段报告
	$(TOWN) scripts.town_study --study "$(AI_STUDY)" $(if $(filter 1,$(AI_PARTIAL)),--partial)

town-audit: ## 独立核对报告、请求、行动和预算，AI_PARTIAL=1 检查阶段报告
	$(TOWN) scripts.town_audit --study "$(AI_STUDY)" $(if $(filter 1,$(AI_PARTIAL)),--partial)

town-plan: ## 预览 AI_STUDY 的实验矩阵，AI_PLAN 默认同名
town-batch: ## 执行新批次，含付费组时默认只预览，显式 AI_PAID=1 才运行
town-status: ## 只读查看分组进度、耗时和异常
town-budget: ## 只读核对共享预算、预留与请求数
town-stop: ## 停止派发新场次，等待当前场次完成
town-resume: ## 仅继续未启动场次，不重试中断的请求
town-plan town-batch town-status town-budget town-stop town-resume:
	$(TOWN) scripts.town_batch $(@:town-%=%) --study "$(AI_STUDY)" --plan "$(AI_PLAN)" $(if $(and $(filter command line,$(origin AI_PAID)),$(filter 1,$(AI_PAID))),--paid) $(if $(filter command line,$(origin AI_BUDGET_USD)),--budget-usd "$(AI_BUDGET_USD)")
