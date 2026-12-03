@echo off
setlocal
set "ENGINE=C:\Project\YunReal"
set "PROJ=%~dp0"
if "%PROJ:~-1%"=="\" set "PROJ=%PROJ:~0,-1%"
powershell -ExecutionPolicy Bypass -File "%ENGINE%\scripts\package.ps1" -Project "%PROJ%"
pause
