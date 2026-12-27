WEB_DIST ?= dist
.PHONY: package-windows
package-windows: export EXPORT_STATIC := 1
package-windows: export UV_PROJECT_ENVIRONMENT := $(CURDIR)/backend/.venv-build
package-windows: ## Web 单机包，WEB_DIST 指定输出目录
	pnpm --dir $(FRONTEND_DIR) build
	uv run --project $(BACKEND_DIR) --frozen --no-default-groups --with "pyinstaller>=6" pyinstaller packaging/trumanworld.spec --distpath "$(WEB_DIST)" --workpath build
