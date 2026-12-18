@echo off
title Nonaktifkan Auto-Start OCR On-Premise
set "STARTUP_VBS=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\OCR_OnPremise_AutoStart.vbs"
if exist "%STARTUP_VBS%" (
  del /f /q "%STARTUP_VBS%"
  echo [OK] Auto-Start OCR On-Premise berhasil dinonaktifkan.
) else (
  echo [INFO] Auto-Start sudah tidak aktif.
)
timeout /t 3 >nul
