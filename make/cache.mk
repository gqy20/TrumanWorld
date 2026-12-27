CACHE_TOOL := $(PY) tools/unreal/project_cache.py
CACHE_DAYS ?= 14
.PHONY: ue-encode
ue-encode: ## 归档帧序列，指定 RUN_ID、SERIES、FPS 和 SOURCE，APPLY=1 验证后删除原帧
	$(CACHE_TOOL) encode "$(RUN_ID)" --source "$(or $(SOURCE),packaged)" --series "$(SERIES)" --fps "$(FPS)" $(if $(filter 1,$(APPLY)),--remove-frames)

LOG_RETENTION_DAYS ?= 7
.PHONY: cache-status cache-prune logs-prune
cache-status: ## 项目缓存占用
	@$(CACHE_TOOL) status --days $(CACHE_DAYS)

cache-prune: ## 预览缓存清理，APPLY=1 执行
	@$(CACHE_TOOL) prune --days $(CACHE_DAYS) $(if $(filter 1,$(APPLY)),--apply)

logs-prune: ## 预览过期开发日志，APPLY=1 执行
	@$(CACHE_TOOL) prune --logs-only --days $(LOG_RETENTION_DAYS) $(if $(filter 1,$(APPLY)),--apply)
