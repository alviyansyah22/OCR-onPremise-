@echo off
cd /d "%~dp0"
if not exist "models\ollama" mkdir "models\ollama"
if not exist "storage\tmp" mkdir "storage\tmp"
set "OLLAMA_MODELS=%~dp0models\ollama"
set "TEMP=%~dp0storage\tmp"
set "TMP=%~dp0storage\tmp"
if not exist ".venv\Scripts\python.exe" (
  echo Membuat virtual environment dan menginstall dependensi...
  python -m venv .venv
  .venv\Scripts\pip.exe install -r requirements.txt
)
echo Menjalankan OCR On-Premise di http://localhost:8000 (100%% Drive D)...
.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000
pause
