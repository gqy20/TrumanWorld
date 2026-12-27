@echo off
setlocal
pushd "%~dp0..\.." || exit /b 1
uv run --project backend --frozen python -X utf8 tools/unreal/live_demo.py
set "result=%errorlevel%"
if not "%result%"=="0" pause
popd
exit /b %result%
