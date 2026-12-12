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
powershell -ExecutionPolicy Bypass -File "%ENGINE%\scripts\package.ps1" -Project "%PROJ%"
pause
