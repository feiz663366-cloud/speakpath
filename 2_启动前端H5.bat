@echo off
cd /d "%~dp0"
if not exist "%~dp0_launcher.ps1" goto nofile
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0_launcher.ps1" -Only frontend
goto end
:nofile
echo [ERROR] _launcher.ps1 not found in %~dp0
:end
echo.
pause
