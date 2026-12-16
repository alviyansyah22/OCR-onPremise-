@echo off
title TIER 1 - Frontend Server (Port 3000)
cd /d "%~dp0"
if "%BACKEND_API_URL%"=="" set BACKEND_API_URL=http://127.0.0.1:8010
echo ============================================================
echo   TIER 1: FRONTEND SERVER
echo   URL Lokal   : http://localhost:3000
echo   Backend API : %BACKEND_API_URL%
echo ============================================================
"..\..\.venv\Scripts\uvicorn.exe" frontend_server:app --host 0.0.0.0 --port 3000 --no-server-header
pause
