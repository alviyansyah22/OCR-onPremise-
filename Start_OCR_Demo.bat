@echo off
title OCR On-Premise — Launcher Demo 1-Klik
cd /d "%~dp0"

set "OLLAMA_MODELS=%~dp0models\ollama"
set "TEMP=%~dp0storage\tmp"
set "TMP=%~dp0storage\tmp"
if not exist "%TEMP%" mkdir "%TEMP%"

echo ========================================================
echo   MENYALAKAN OCR ON-PREMISE (MASTER WORKER + LOAD BALANCER)
echo ========================================================
echo.

echo [1/3] Menyalakan Master Worker #1 (Port 8001)...
start "OCR Master Worker :8001" /min cmd /c ""%~dp0.venv\Scripts\uvicorn.exe" app.main:app --host 0.0.0.0 --port 8001 --no-server-header"

echo [2/3] Menyalakan Load Balancer & Control Plane (Port 8000)...
start "OCR Load Balancer :8000" /min cmd /c ""%~dp0.venv\Scripts\uvicorn.exe" loadbalancer.lb_server:app --host 0.0.0.0 --port 8000 --no-server-header"

echo [3/3] Menunggu layanan siap (maks 20 detik)...
powershell -NoProfile -Command "for($i=0;$i -lt 40;$i++){ try{ if((Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://127.0.0.1:8000/api/health).StatusCode -eq 200){ Write-Host '[OK] OCR On-Premise SIAP!' -ForegroundColor Green; exit 0 } }catch{} Start-Sleep -Milliseconds 500 }; Write-Host '[INFO] Masih warm-up, silakan refresh browser sebentar lagi.' -ForegroundColor Yellow"

echo.
echo Membuka Halaman Login OCR di browser...
start http://localhost:8000/
echo.
echo   Halaman Login : http://localhost:8000/
echo   Portal User   : http://localhost:8000/user
echo   Admin CMS     : http://localhost:8000/admin
echo   Cluster Panel : http://localhost:8000/lb/dashboard
echo.
echo Untuk mematikan & menghemat RAM setelah demo, klik ganda: Stop_OCR_Demo.bat
timeout /t 5 >nul
