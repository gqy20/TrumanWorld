@echo off
setlocal
pushd "%~dp0..\.." || exit /b 1
uv run --project backend --no-sync python tools/unreal/live_demo.py
if errorlevel 1 pause
popd
