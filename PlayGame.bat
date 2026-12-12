@echo off
setlocal
set "PROJ=%~dp0"
if "%PROJ:~-1%"=="\" set "PROJ=%PROJ:~0,-1%"
rem Engine root: YUNREAL_ROOT > yunreal.local.json > yunreal.project.json (see AGENTS.md)
set "ENGINE="
for /f "usebackq delims=" %%i in (`node "%PROJ%\tools\engine_root.mjs"`) do set "ENGINE=%%i"
if not defined ENGINE (
  echo Could not resolve the YunReal engine root. Install Node.js and set YUNREAL_ROOT or yunreal.local.json.
  pause
  exit /b 1
)
set "PRESET=windows-msvc-release"
if not exist "%ENGINE%\build\windows-msvc-release\apps\yunreal_player\yunreal_player.exe" set "PRESET=windows-msvc-debug"
powershell -ExecutionPolicy Bypass -Command "& (Join-Path $env:ENGINE 'scripts\run.ps1') -App player -Preset $env:PRESET -Project $env:PROJ '--project' $env:PROJ; exit $LASTEXITCODE"
if errorlevel 1 pause
