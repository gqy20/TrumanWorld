.PHONY: db-test-local acceptance-local
db-test-local: ## 临时 PostgreSQL 集群，仅验收迁移与集成测试
	$(PY) scripts/test_cluster.py --database-only

acceptance-local: ## 使用 PG_BIN 下的 PostgreSQL 创建临时集群并执行 acceptance
	$(PY) scripts/test_cluster.py

PRE_COMMIT := uv run --project $(BACKEND_DIR) --frozen pre-commit
.PHONY: hooks-install pre-commit pre-push lint quality test ci acceptance engineering-test
hooks-install: ## 配置提交检查
	$(PRE_COMMIT) install --hook-type pre-commit --hook-type pre-push

pre-commit: ## 检查全部文件
	$(PRE_COMMIT) run --all-files

pre-push: ## 执行推送前检查
	$(PRE_COMMIT) run --hook-stage pre-push --all-files

lint: backend-lint backend-typecheck frontend-lint ## 前后端静态检查

quality: backend-lock-check backend-lint backend-format-check backend-typecheck frontend-eslint frontend-typecheck ## 锁文件、格式、类型和静态检查

.PHONY: docs-check
docs-check: ## 检查本地文档链接、标题锚点和首页可达性
	$(PY) scripts/check_docs.py

ENGINEERING_FILES := scripts/check_docs.py scripts/test_docs.py scripts/project.py scripts/test_cluster.py scripts/test_project.py scripts/dev_services.py scripts/database_tasks.py tools/unreal/hud_video.py tools/unreal/test_hud_video.py tools/unreal/play.py backend/scripts/town_batch.py backend/scripts/town_audit.py backend/scripts/town_study.py backend/scripts/town_benchmark.py backend/scripts/town_cases.py backend/scripts/outing_replay.py

engineering-test: docs-check ## 工程命令回归
	uv run --project $(BACKEND_DIR) --frozen ruff check $(ENGINEERING_FILES)
	$(PY) -m unittest discover -s scripts -p "test_*.py"

test: backend-test frontend-test engineering-test ue-tools-test ## 无数据库快速测试

ci: docs-check quality backend-test-ci backend-migration-check backend-integration-test frontend-test frontend-build engineering-test ue-tools-test ## 完整 CI，需独立测试数据库

acceptance: doctor ci ue-test ue-showcase ## 本机综合验收，含 UE 实机录像
