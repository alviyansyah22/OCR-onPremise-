@echo off
title Launcher 3-Tier OCR Microservices (Local Test)
cd /d "%~dp0"
echo Menjalankan 3 Tier Terpisah:
echo   1) Tier 3 - OCR Engine Service  (Port 8012)
echo   2) Tier 2 - Backend Core API    (Port 8010)
echo   3) Tier 1 - Frontend Server     (Port 3000)
echo.
start "TIER 3 - OCR Engine (8012)" cmd /k "%~dp03_OCR_Engine_Service\start_ocr_engine.bat"
timeout /t 3 /nobreak >nul
start "TIER 2 - Backend Core (8010)" cmd /k "%~dp02_Backend_Core_API_CMS\start_backend.bat"
timeout /t 3 /nobreak >nul
start "TIER 1 - Frontend UI (3000)" cmd /k "%~dp01_Frontend_Server\start_frontend.bat"
echo.
echo Semua 3 tier dijalankan! Buka browser: http://localhost:3000
pause
