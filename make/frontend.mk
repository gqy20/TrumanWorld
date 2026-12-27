.PHONY: frontend-install
frontend-install: ## 安装前端依赖
	pnpm --dir $(FRONTEND_DIR) install --frozen-lockfile

.PHONY: frontend-lint
frontend-lint: ## 检查前端
	pnpm --dir $(FRONTEND_DIR) lint

.PHONY: frontend-eslint
frontend-eslint: ## 检查 ESLint
	pnpm --dir $(FRONTEND_DIR) lint:eslint

.PHONY: frontend-typecheck
frontend-typecheck: ## 检查 TypeScript
	pnpm --dir $(FRONTEND_DIR) lint:types

.PHONY: frontend-build
frontend-build: ## 构建 Web 控制台
	pnpm --dir $(FRONTEND_DIR) build

.PHONY: frontend-test
frontend-test: ## 执行 Jest
	pnpm --dir $(FRONTEND_DIR) test --runInBand --passWithNoTests
