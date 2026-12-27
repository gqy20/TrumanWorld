DEV_TOOL = $(PY) scripts/dev_services.py
export BACKEND_PORT FRONTEND_PORT

.PHONY: backend-dev frontend-dev frontend-clean-port check-ports kill-ports
.PHONY: dev local-dev dev-services docker-dev docker-down docker-clean
.NOTPARALLEL: dev local-dev frontend-dev

backend-dev: ## 启动后端并监听代码变化
	@$(DEV_TOOL) backend-dev

frontend-dev: frontend-clean-port sync-agent-logos ## 同步图标并启动前端
	@$(DEV_TOOL) frontend-dev

frontend-clean-port: ## 检查前端端口，保留 Next.js 锁
	@$(DEV_TOOL) frontend-clean-port

check-ports: ## 检查前后端端口是否可用
	@$(DEV_TOOL) check-ports

kill-ports: ## 停止本工作树托管的开发服务，需 APPLY=1
	@$(DEV_TOOL) kill-ports $(if $(filter 1,$(APPLY)),--confirm)

dev: check-ports migrate sync-agent-logos dev-services ## 使用根目录环境配置启动前后端

  local-dev: export TRUMANWORLD_DATABASE_URL := $(DATABASE_URL)
local-dev: check-ports db-start local-db-migrate sync-agent-logos dev-services ## 使用本地数据库启动前后端

dev-services: ## 启动前后端并分开保存日志，跳过迁移
	@$(DEV_TOOL) dev-services

docker-dev: ## 构建并启动 Compose 服务，分开保存日志
	@$(DEV_TOOL) docker-dev

docker-down: ## 停止 Compose 服务并保留数据卷
	@$(DEV_TOOL) docker-down

docker-clean: ## 移除 Compose 服务和数据卷，需 APPLY=1
	@$(DEV_TOOL) docker-clean $(if $(filter 1,$(APPLY)),--confirm)
