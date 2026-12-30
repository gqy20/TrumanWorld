BACKEND_MYPY_TARGETS := app/api/errors.py app/api/auth.py app/infra/settings.py app/store
BACKEND_TEST_ENV := test-key
CLI_ARGS ?= --help
RECORD_RUN_NAME ?=
RECORD_ARGS ?= --create-run $(if $(RECORD_RUN_NAME),--name "$(RECORD_RUN_NAME)") --director-seconds 300 --stage-seconds 300
RUN_QUALITY_BASE_URL ?= http://127.0.0.1:$(BACKEND_PORT)/api
RUN_QUALITY_TICKS ?= 0
RUN_QUALITY_OUTPUT ?=

.PHONY: contracts-export contracts-check backend-install backend-lint backend-lock-check backend-format-check backend-typecheck format
.PHONY: backend-test backend-test-ci backend-integration-test benchmark-reactor-pool record-demo evaluate-run cli

contracts-export: ## 导出后端与 UE 共享契约
	$(BACKEND_RUN) python -X utf8 -m scripts.export_contracts

contracts-check: ## 验证后端快照与 UE 消费契约
	$(BACKEND_RUN) python -X utf8 -m pytest -q tests/tools/test_unreal_snapshot.py
	$(PY) -m unittest discover -s tools/unreal -p "test_contracts.py"

backend-install: ## 按锁文件安装后端与开发依赖
	uv sync --directory $(BACKEND_DIR) --group dev --frozen

backend-lint: ## 检查后端代码规范
	$(BACKEND_RUN) ruff check app tests

backend-lock-check: ## 检查后端依赖锁文件
	uv lock --directory $(BACKEND_DIR) --check

backend-format-check: ## 检查后端代码格式
	$(BACKEND_RUN) ruff format --check app tests

backend-typecheck: ## 检查后端类型
	$(BACKEND_RUN) mypy $(BACKEND_MYPY_TARGETS)

format: ## 格式化后端代码与测试
	$(BACKEND_RUN) ruff format app tests

backend-test backend-test-ci backend-integration-test: export TRUMANWORLD_LLM_API_KEY := $(BACKEND_TEST_ENV)
backend-test backend-test-ci backend-integration-test engineering-test ue-tools-test contracts-check: override export TRUMANWORLD_OFFLINE_TESTS := 1
backend-test backend-test-ci backend-integration-test: override export TRUMANWORLD_RUN_LIVE_SDK_TESTS := 0

.PHONY: backend-live-sdk-test
backend-live-sdk-test: ## 仅本地真实 SDK 诊断，显式 AI_PAID=1，可能产生费用
ifneq ($(origin AI_PAID):$(AI_PAID),command line:1)
	$(error Live SDK tests require AI_PAID=1 on the command line)
else ifneq ($(strip $(CI)$(GITHUB_ACTIONS)$(TRUMANWORLD_OFFLINE_TESTS)),)
	$(error Live SDK tests are disabled in CI and offline tests)
else
	$(BACKEND_RUN) python -X utf8 -m pytest -q tests/integration/test_sdk_initialize.py tests/integration/test_sdk_stability.py
endif
backend-live-sdk-test: export TRUMANWORLD_RUN_LIVE_SDK_TESTS := 1

backend-test: ## 运行后端非集成测试
	$(BACKEND_RUN) python -X utf8 -m pytest -m "not integration" $(PYTEST_ARGS)

backend-test-ci: ## 运行后端测试并生成覆盖率 XML
	$(BACKEND_RUN) python -X utf8 -m pytest -m "not integration" -v --cov=app --cov-report=xml

backend-integration-test: export TRUMANWORLD_TEST_POSTGRES_URL ?= $(DATABASE_URL)
backend-integration-test: ## 在指定 PostgreSQL 服务上创建临时库并运行集成测试
	$(BACKEND_RUN) python -X utf8 -m pytest -m integration --ignore=tests/integration/test_sdk_initialize.py --ignore=tests/integration/test_sdk_stability.py

benchmark-reactor-pool: ## 测量后端反应池性能
	$(BACKEND_RUN) python -X utf8 scripts/benchmark_reactor_pooling.py --base-url http://127.0.0.1:$(BACKEND_PORT)/api --ticks 10 --seed-demo

record-demo: ## 录制演示，可通过 RECORD_ARGS 指定已有运行
	$(BACKEND_RUN) --with playwright python -X utf8 scripts/record_run_demo.py --api-base http://127.0.0.1:$(BACKEND_PORT)/api --web-base http://127.0.0.1:$(FRONTEND_PORT) $(RECORD_ARGS)

evaluate-run: ## 评估 RUN_ID 对应的运行质量
	$(if $(strip $(RUN_ID)),,$(error RUN_ID is required))
	$(BACKEND_RUN) python -X utf8 scripts/evaluate_run_quality.py --base-url "$(RUN_QUALITY_BASE_URL)" --run-id "$(RUN_ID)" --ticks "$(RUN_QUALITY_TICKS)" $(if $(RUN_QUALITY_OUTPUT),--output "$(RUN_QUALITY_OUTPUT)")

cli: ## 调用后端 CLI，可通过 CLI_ARGS 传参
	@$(BACKEND_RUN) truman $(CLI_ARGS)
