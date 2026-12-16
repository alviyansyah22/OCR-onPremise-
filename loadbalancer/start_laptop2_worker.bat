@echo off
title OCR On-Premise - Laptop 2 (Worker Node #2)
echo ====================================================================
echo   OCR ON-PREMISE CLUSTER - LAPTOP 2 (WORKER NODE #2)
echo   Menghubungkan ke PostgreSQL Master di Laptop 1 (192.168.20.117)
echo ====================================================================
echo.

REM === KONFIGURASI POSTGRESQL MASTER (LAPTOP 1) ===
set MASTER_IP=192.168.20.117
set OCR_ONPREMISES_DB_URL=jdbc:postgresql://%MASTER_IP%:5432/OCR_Onpremises_db
set OCR_ONPREMISES_DB_USER=postgres
set OCR_ONPREMISES_DB_PASS=P@ssw0rd!@

set OLLAMA_MODELS=%~dp0..\models\ollama
set TEMP=%~dp0..\storage\tmp
set TMP=%~dp0..\storage\tmp

cd /d "%~dp0.."
echo DB Target : %OCR_ONPREMISES_DB_URL%
echo Menjalankan OCR Worker #2 di port 8001...
.\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8001 --no-server-header
pause
