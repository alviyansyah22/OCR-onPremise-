@echo off
title OCR On-Premise - Laptop 1 (Master: Worker #1 + Load Balancer)
echo ====================================================================
echo   OCR ON-PREMISE CLUSTER - LAPTOP 1 (MASTER)
echo   - Worker #1      : http://0.0.0.0:8001
echo   - Load Balancer  : http://0.0.0.0:8000
echo   - LB Dashboard   : http://localhost:8000/lb/dashboard
echo ====================================================================
echo.

cd /d "D:\Aplikasi ngoding\OCR Onpremise"
set OLLAMA_MODELS=D:\Aplikasi ngoding\OCR Onpremise\models\ollama
set TEMP=D:\Aplikasi ngoding\OCR Onpremise\storage\tmp
set TMP=D:\Aplikasi ngoding\OCR Onpremise\storage\tmp

echo [1/2] Menjalankan OCR Worker #1 di port 8001...
start "OCR Worker #1 (Port 8001)" cmd /k "cd /d \"D:\Aplikasi ngoding\OCR Onpremise\" && set OLLAMA_MODELS=D:\Aplikasi ngoding\OCR Onpremise\models\ollama && set TEMP=D:\Aplikasi ngoding\OCR Onpremise\storage\tmp && set TMP=D:\Aplikasi ngoding\OCR Onpremise\storage\tmp && .\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8001 --no-server-header"

timeout /t 3 /nobreak > nul

echo [2/2] Menjalankan Load Balancer di port 8000...
.\.venv\Scripts\uvicorn.exe loadbalancer.lb_server:app --host 0.0.0.0 --port 8000 --no-server-header
pause
