@echo off
cd /d "%~dp0"

set "OLLAMA_MODELS=%~dp0models\ollama"
set "TEMP=%~dp0storage\tmp"
set "TMP=%~dp0storage\tmp"
if not exist "%TEMP%" mkdir "%TEMP%"

:: Tunggu 6 detik agar PostgreSQL selesai siap setelah login Windows
timeout /t 6 /nobreak >nul

:: Jalankan Master Worker (:8001) dan Load Balancer (:8000) secara independen & tersembunyi
powershell -NoProfile -WindowStyle Hidden -Command "Start-Process -FilePath '%~dp0.venv\Scripts\uvicorn.exe' -ArgumentList 'app.main:app','--host','0.0.0.0','--port','8001','--no-server-header' -WorkingDirectory '%~dp0' -WindowStyle Hidden"
powershell -NoProfile -WindowStyle Hidden -Command "Start-Process -FilePath '%~dp0.venv\Scripts\uvicorn.exe' -ArgumentList 'loadbalancer.lb_server:app','--host','0.0.0.0','--port','8000','--no-server-header' -WorkingDirectory '%~dp0' -WindowStyle Hidden"
