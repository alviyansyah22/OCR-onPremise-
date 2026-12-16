@echo off
title TIER 3 - OCR Engine Service (Port 8012)
cd /d "%~dp0"
if "%INTERNAL_OCR_TOKEN%"=="" set INTERNAL_OCR_TOKEN=ocr-internal-3tier-secret-2026
set OLLAMA_MODELS=D:\Aplikasi ngoding\OCR Onpremise\models\ollama
set TEMP=D:\Aplikasi ngoding\OCR Onpremise\storage\tmp
set TMP=D:\Aplikasi ngoding\OCR Onpremise\storage\tmp
echo ============================================================
echo   TIER 3: OCR ENGINE SERVICE (PaddleOCR + Tesseract + Hybrid + Gemini)
echo   URL Internal : http://localhost:8012
echo ============================================================
"..\..\.venv\Scripts\uvicorn.exe" main_ocr_engine:app --host 0.0.0.0 --port 8012 --no-server-header
pause
