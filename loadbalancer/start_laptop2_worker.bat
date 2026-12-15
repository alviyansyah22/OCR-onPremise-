@echo off
title OCR On-Premise - Laptop 2 (Worker Node #2)
echo ====================================================================
echo   OCR ON-PREMISE CLUSTER - LAPTOP 2 (WORKER NODE #2)
echo   Pastikan IP Laptop 1 sudah benar di bawah ini!
echo ====================================================================
echo.

REM === UBAH IP LAPTOP 1 & PASSWORD POSTGRESQL SESUAI KONFIGURASI ANDA ===
set MASTER_IP=192.168.20.117
set PG_USER=postgres
set PG_PASS=postgres
set PG_DB=OCR_Onpremises_db

set DATABASE_URL=postgresql://%PG_USER%:%PG_PASS%@%MASTER_IP%:5432/%PG_DB%
set OLLAMA_MODELS=%~dp0..\models\ollama
set TEMP=%~dp0..\storage\tmp
set TMP=%~dp0..\storage\tmp

cd /d "%~dp0.."
echo Menghubungkan Worker #2 ke PostgreSQL Master di %MASTER_IP%:5432...
echo Menjalankan OCR Worker #2 di port 8001...
.\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8001
pause
