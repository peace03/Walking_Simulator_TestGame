@echo off
setlocal
set "ENGINE=C:\Project\YunReal"
set "PROJ=%~dp0"
if "%PROJ:~-1%"=="\" set "PROJ=%PROJ:~0,-1%"
set "PRESET=windows-msvc-release"
if not exist "%ENGINE%\build\windows-msvc-release\apps\yunreal_editor\yunreal_editor.exe" set "PRESET=windows-msvc-debug"
powershell -ExecutionPolicy Bypass -File "%ENGINE%\scripts\run.ps1" -App editor -Preset %PRESET% -Project "%PROJ%"
if errorlevel 1 pause
