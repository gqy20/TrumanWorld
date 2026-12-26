@echo off
setlocal
set "user=%LOCALAPPDATA%\TrumanWorldUE"
set "id=demo-%RANDOM%-%RANDOM%"
set "run=%user%\Saved\Automation\runs\%id%"
mkdir "%run%" || exit /b 1
copy /b "%~dp0scene.json" "%run%\scene.json" >nul || exit /b 1
set "mode=-TWDemo"
if /i "%~1"=="director" set "mode=-TWDirector"
"%~dp0TrumanWorldUE.exe" /Engine/Maps/Entry -TWSnapshot %mode% -TWEvidence=%id% -UserDir="%user%" -windowed -ResX=1920 -ResY=1080
