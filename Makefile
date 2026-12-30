.DEFAULT_GOAL := help

BACKEND_DIR := backend
FRONTEND_DIR := frontend
BACKEND_PORT ?= 18080
FRONTEND_PORT ?= 13000
BACKEND_RUN := uv run --directory $(BACKEND_DIR) --frozen
PY := uv run --project $(BACKEND_DIR) --frozen python -X utf8
BOOT := uv run --quiet python -X utf8 scripts/project.py
UET := $(PY) tools/unreal/ue.py
export PYTHONUTF8 := 1

ifeq ($(OS),Windows_NT)
build/temp:
	@$(BOOT) mkdir "$@"
doctor backend-install frontend-install: | build/temp
ifneq ($(wildcard build/temp),)
export TEMP := $(CURDIR)/build/temp
export TMP := $(TEMP)
export TMPDIR := $(TEMP)
endif
endif

# Never allow parallel migrations or competing UE editor processes in the same worktree.
.NOTPARALLEL:

.PHONY: help doctor install sync-agent-logos
help: ## 查看全部命令
	@$(BOOT) help

doctor: ## 检查基础开发工具，UE 环境另用 ue-doctor
	@$(BOOT) doctor

install: backend-install frontend-install sync-agent-logos ## 安装开发依赖

sync-agent-logos: ## 同步居民图标
	@$(BOOT) logos

include make/frontend.mk make/assets.mk make/experiments.mk make/unreal.mk make/cache.mk make/quality.mk make/package.mk
include make/database.mk make/backend.mk make/dev.mk
