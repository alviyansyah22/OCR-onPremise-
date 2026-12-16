@echo off
title TIER 2 - Backend Core API & CMS (Port 8010)
cd /d "%~dp0"
if "%OCR_ENGINE_URLS%"=="" set OCR_ENGINE_URLS=http://127.0.0.1:8012
if "%INTERNAL_OCR_TOKEN%"=="" set INTERNAL_OCR_TOKEN=ocr-internal-3tier-secret-2026
set TEMP=D:\Aplikasi ngoding\OCR Onpremise\storage\tmp
set TMP=D:\Aplikasi ngoding\OCR Onpremise\storage\tmp
echo ============================================================
echo   TIER 2: BACKEND CORE API ^& CMS (Tanpa Beban ONNX)
echo   URL API     : http://localhost:8010
echo   OCR Engines : %OCR_ENGINE_URLS%
echo ============================================================
"..\..\.venv\Scripts\uvicorn.exe" main_backend:app --host 0.0.0.0 --port 8010 --no-server-header
pause
