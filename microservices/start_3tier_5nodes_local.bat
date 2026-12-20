@echo off
title OCR On-Premise — 3-Tier Microservices (5 Nodes: Frontend + Backend + 3 OCR Engine)
cd /d "%~dp0\.."

set "ROOT=%CD%"
set "UVICORN=%ROOT%\.venv\Scripts\uvicorn.exe"
set "INTERNAL_OCR_TOKEN=ocr-internal-3tier-secret-2026"
set "OCR_DEFAULT_ENGINE=hybrid"
set "OLLAMA_MODELS=%ROOT%\models\ollama"
set "ONNXTR_CACHE_DIR=%ROOT%\models\doctr"
set "HF_HOME=%ROOT%\models\huggingface"
set "LLAMA_CPP_BINARY=%ROOT%\models\surya\llama_cpp\llama-server.exe"
set "TEMP=%ROOT%\storage\tmp"
set "TMP=%ROOT%\storage\tmp"
if not exist "%TEMP%" mkdir "%TEMP%"

echo ========================================================================
echo   MENYALAKAN 3-TIER MICROSERVICES CLUSTER (5 NODES)
echo   - Tier 1 Frontend Server     : http://127.0.0.1:3000
echo   - Tier 2 Backend Core API    : http://127.0.0.1:8010
echo   - Tier 3 OCR Engine Node #1  : http://127.0.0.1:8012
echo   - Tier 3 OCR Engine Node #2  : http://127.0.0.1:8013
echo   - Tier 3 OCR Engine Node #3  : http://127.0.0.1:8014
echo ========================================================================
echo.

echo [1/5] Menyalakan Tier 3 — OCR Engine Node #1 (Port 8012)...
start "OCR Tier 3 — Engine #1 (:8012)" /min cmd /c "cd /d "%ROOT%\microservices\3_OCR_Engine_Service" && set INTERNAL_OCR_TOKEN=%INTERNAL_OCR_TOKEN% && "%UVICORN%" main_ocr_engine:app --host 0.0.0.0 --port 8012 --no-server-header"

echo [2/5] Menyalakan Tier 3 — OCR Engine Node #2 (Port 8013)...
start "OCR Tier 3 — Engine #2 (:8013)" /min cmd /c "cd /d "%ROOT%\microservices\3_OCR_Engine_Service" && set INTERNAL_OCR_TOKEN=%INTERNAL_OCR_TOKEN% && "%UVICORN%" main_ocr_engine:app --host 0.0.0.0 --port 8013 --no-server-header"

echo [3/5] Menyalakan Tier 3 — OCR Engine Node #3 (Port 8014)...
start "OCR Tier 3 — Engine #3 (:8014)" /min cmd /c "cd /d "%ROOT%\microservices\3_OCR_Engine_Service" && set INTERNAL_OCR_TOKEN=%INTERNAL_OCR_TOKEN% && "%UVICORN%" main_ocr_engine:app --host 0.0.0.0 --port 8014 --no-server-header"

echo [4/5] Menyalakan Tier 2 — Backend Core API & CMS (Port 8010)...
start "OCR Tier 2 — Backend Core (:8010)" /min cmd /c "cd /d "%ROOT%\microservices\2_Backend_Core_API_CMS" && set INTERNAL_OCR_TOKEN=%INTERNAL_OCR_TOKEN% && set OCR_ENGINE_URLS=http://127.0.0.1:8012,http://127.0.0.1:8013,http://127.0.0.1:8014 && "%UVICORN%" main_backend:app --host 0.0.0.0 --port 8010 --no-server-header"

echo [5/5] Menyalakan Tier 1 — Frontend Web Server (Port 3000)...
start "OCR Tier 1 — Frontend (:3000)" /min cmd /c "cd /d "%ROOT%\microservices\1_Frontend_Server" && set INTERNAL_OCR_TOKEN=%INTERNAL_OCR_TOKEN% && set BACKEND_API_URL=http://127.0.0.1:8010 && "%UVICORN%" frontend_server:app --host 0.0.0.0 --port 3000 --no-server-header"

echo.
echo Menunggu seluruh 5 node siap (maks 25 detik)...
powershell -NoProfile -Command "for($i=0;$i -lt 50;$i++){ try{ $a=(Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://127.0.0.1:3000/frontend/health).StatusCode; $b=(Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://127.0.0.1:8010/api/health).StatusCode; if($a -eq 200 -and $b -eq 200){ Write-Host '[OK] 5-Node 3-Tier Cluster SIAP!' -ForegroundColor Green; exit 0 } }catch{} Start-Sleep -Milliseconds 500 }; Write-Host '[INFO] Masih warm-up, cek status di http://localhost:8000/lb/dashboard' -ForegroundColor Yellow"

echo.
echo   Portal 3-Tier (Login) : http://localhost:3000/
echo   Monitor Live 5-Node   : http://localhost:8000/lb/dashboard
echo   Stop 5-Node Cluster   : microservices\stop_3tier_5nodes_local.bat
echo.
start http://localhost:3000/
timeout /t 5 >nul
