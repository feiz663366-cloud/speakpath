@echo off
chcp 65001 >nul
title YanLian AI - Backend
cd /d "%~dp0backend"
if not exist ".venv\Scripts\python.exe" (
  echo [ERROR] Python venv not found. Please contact WorkBuddy to reinstall dependencies.
  pause
  exit /b 1
)
echo Starting backend on http://127.0.0.1:8000 ...
echo API docs: http://127.0.0.1:8000/docs
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
pause
