@echo off
title Stop 3-Tier Microservices Cluster (5 Nodes)
echo Menghentikan seluruh 5 node Microservices (Frontend :3000, Backend :8010, OCR Engine :8012-:8014)...
powershell -NoProfile -Command "$me=$PID; Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $me -and $_.Name -match 'python|uvicorn' -and $_.CommandLine -match 'frontend_server:app|main_backend:app|main_ocr_engine:app' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; Write-Host ('  [STOPPED] PID ' + $_.ProcessId) }"
echo.
echo [OK] Seluruh 5 node 3-Tier Microservices sudah dihentikan.
timeout /t 3 >nul
