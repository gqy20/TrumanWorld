DB_CONTAINER_NAME := trumanworld-db-test
DB_PORT := 5432
DB_USER := $(or $(TRUMANWORLD_DB_USER),truman)
DB_PASSWORD := $(or $(TRUMANWORLD_DB_PASSWORD),truman)
DB_NAME := $(or $(TRUMANWORLD_DB_NAME),trumanworld)
DATABASE_URL := postgresql+psycopg://$(DB_USER):$(DB_PASSWORD)@127.0.0.1:$(DB_PORT)/$(DB_NAME)

.PHONY: migrate local-db-migrate backend-migration-check db-start db-stop db-status db-clean db-wait

migrate: ## 在当前配置的数据库执行 Alembic 迁移
	uv run --directory $(BACKEND_DIR) --frozen alembic upgrade head

backend-migration-check: ## 仅在显式指定的 PostgreSQL 测试库验证迁移
	$(PY) scripts/database_tasks.py check

DB_TASKS := db-start db-stop db-status db-clean db-wait local-db-migrate
$(DB_TASKS): export DB_CONTAINER_NAME := $(DB_CONTAINER_NAME)
$(DB_TASKS): export DB_PORT := $(DB_PORT)
$(DB_TASKS): export POSTGRES_USER := $(DB_USER)
$(DB_TASKS): export POSTGRES_DB := $(DB_NAME)
db-start local-db-migrate: export POSTGRES_PASSWORD := $(DB_PASSWORD)

db-start: ## 启动或创建本地 PostgreSQL 容器
	$(PY) scripts/database_tasks.py start

db-stop: ## 停止本地 PostgreSQL 容器
	$(PY) scripts/database_tasks.py stop

db-status: ## 查看本地 PostgreSQL 容器状态
	$(PY) scripts/database_tasks.py status

db-clean: ## 删除本地 PostgreSQL 容器，需 APPLY=1
	$(if $(filter 1,$(APPLY)),,$(error Set APPLY=1 to delete the local database container))
	$(PY) scripts/database_tasks.py clean

db-wait: ## 等待本地 PostgreSQL 容器就绪
	$(PY) scripts/database_tasks.py wait

local-db-migrate: db-wait ## 仅迁移已就绪的项目本地容器
	$(PY) scripts/database_tasks.py local-migrate
