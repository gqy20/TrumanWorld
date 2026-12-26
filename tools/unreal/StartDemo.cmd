@echo off
setlocal
set "user=%LOCALAPPDATA%\TrumanWorldUE"
for %%I in ("%~dp0..\..\..") do set "repo=%%~fI"
if exist "%repo%\unreal\TrumanWorldUE\TrumanWorldUE.uproject" (
    set "user=%repo%\build\automation\TrumanWorldUE"
    if not defined UE-ZenDataPath set "UE-ZenDataPath=%repo%\build\zen"
    if not exist "%repo%\build\temp" mkdir "%repo%\build\temp"
    set "TEMP=%repo%\build\temp"
    set "TMP=%repo%\build\temp"
)
if defined TRUMANWORLD_UE_USER_DIR set "user=%TRUMANWORLD_UE_USER_DIR%"
set "id=demo-%RANDOM%-%RANDOM%"
set "run=%user%\Saved\Automation\runs\%id%"
mkdir "%run%" || exit /b 1
copy /b "%~dp0scene.json" "%run%\scene.json" >nul || exit /b 1
set "mode=-TWDemo"
if /i "%~1"=="director" set "mode=-TWDirector"
"%~dp0TrumanWorldUE.exe" /Engine/Maps/Entry -TWSnapshot %mode% -TWEvidence=%id% -UserDir="%user%" -windowed -ResX=1920 -ResY=1080
