# Jalankan sebagai Administrator untuk mendaftarkan OCR On-Premise sebagai Scheduled Task (auto-start saat boot)
$ProjectDir = Split-Path -Parent $PSScriptRoot
$PythonExe = Join-Path $ProjectDir ".venv\Scripts\uvicorn.exe"
$TaskName = "OCR-OnPremise-Server"

$Action = New-ScheduledTaskAction -Execute $PythonExe `
  -Argument "app.main:app --host 0.0.0.0 --port 8000" `
  -WorkingDirectory $ProjectDir

$Trigger = New-ScheduledTaskTrigger -AtStartup
$Principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Principal $Principal -Settings $Settings -Force
Write-Host "Task '$TaskName' berhasil didaftarkan! Jalankan: Start-ScheduledTask -TaskName '$TaskName'"
