# TrumanWorld 单机包构建脚本（Windows）
# 产物: dist/TrumanWorld/TrumanWorld.exe（onedir 目录，可 zip 分发）
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot

# 1) 前端静态导出
Push-Location "$repo/frontend"
$env:EXPORT_STATIC = "1"
pnpm exec next build
if ($LASTEXITCODE -ne 0) { Pop-Location; exit 1 }
Remove-Item Env:EXPORT_STATIC
Pop-Location

# 2) 后端最小构建环境（独立 venv，不影响开发环境）
$env:UV_PROJECT_ENVIRONMENT = "$repo/backend/.venv-build"
Push-Location "$repo/backend"
uv sync --no-default-groups
if ($LASTEXITCODE -ne 0) { Pop-Location; exit 1 }

# 3) PyInstaller 打包
uv run --with "pyinstaller>=6" pyinstaller "..\packaging\trumanworld.spec" `
    --noconfirm --distpath "..\dist" --workpath "..\build"
if ($LASTEXITCODE -ne 0) { Pop-Location; exit 1 }
Pop-Location

Write-Host ""
Write-Host "打包完成: $repo\dist\TrumanWorld\TrumanWorld.exe"
Write-Host "分发: 将整个 dist\TrumanWorld 目录 zip 后发送即可"
