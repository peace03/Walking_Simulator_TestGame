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
if not exist "%ENGINE%\build\windows-msvc-release\apps\yunreal_editor\yunreal_editor.exe" set "PRESET=windows-msvc-debug"
powershell -ExecutionPolicy Bypass -File "%ENGINE%\scripts\run.ps1" -App editor -Preset %PRESET% -Project "%PROJ%"
if errorlevel 1 pause
