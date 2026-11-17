@echo off
chcp 65001 >nul
title YanLian AI - Frontend H5
cd /d "%~dp0frontend"
if not exist "node_modules" (
  echo [ERROR] node_modules not found. Please contact WorkBuddy to reinstall dependencies.
  pause
  exit /b 1
)
echo Starting H5 dev server, then open http://localhost:5173 in Chrome ...
start "" cmd /c "timeout /t 8 >nul & start http://localhost:5173"
call npm run dev:h5
pause
