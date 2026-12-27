@echo off
setlocal
pushd "%~dp0..\.." || exit /b 1
uv run --project backend --frozen python -X utf8 tools/unreal/play.py %*
set "result=%errorlevel%"
if not "%result%"=="0" if "%~1"=="" pause
popd
exit /b %result%
