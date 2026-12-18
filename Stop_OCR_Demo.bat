@echo off
title OCR On-Premise — Stop Layanan & Hemat RAM
echo Menghentikan semua layanan OCR On-Premise yang berjalan...
powershell -NoProfile -Command "$me=$PID; Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $me -and $_.Name -match 'python|uvicorn' -and $_.CommandLine -match 'uvicorn' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; Write-Host ('  [STOPPED] PID ' + $_.ProcessId) }"
echo.
echo [OK] Semua layanan OCR sudah dihentikan dan RAM sudah dibebaskan!
timeout /t 3 >nul
