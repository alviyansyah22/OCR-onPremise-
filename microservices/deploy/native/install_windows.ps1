<#
.SYNOPSIS
  Portable Native Installer untuk Windows Server (Tanpa Docker, 100% Offline via wheelhouse/).
.EXAMPLE
  .\install_windows.ps1 -Tier frontend -Port 3000 -BackendUrl "http://192.168.1.20:8010" -RegisterService
  .\install_windows.ps1 -Tier backend -Port 8010 -OcrEngineUrls "http://192.168.1.30:8012,http://192.168.1.31:8012" -RegisterService
  .\install_windows.ps1 -Tier ocr_engine -Port 8012 -RegisterService
#>
param(
  [ValidateSet("frontend", "backend", "ocr_engine", "all")]
  [string]$Tier = "all",
  [string]$InstallRoot = $PSScriptRoot,
  [string]$BackendUrl = "http://127.0.0.1:8010",
  [string]$OcrEngineUrls = "http://127.0.0.1:8012",
  [string]$InternalToken = "ocr-internal-3tier-secret-2026",
  [int]$FrontendPort = 3000,
  [int]$BackendPort = 8010,
  [int]$OcrEnginePort = 8012,
  [switch]$RegisterService
)

$ErrorActionPreference = "Stop"

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
  Write-Error "Python 3.11+ tidak ditemukan di PATH. Install Python terlebih dahulu."
}

$VenvDir = Join-Path $InstallRoot ".venv"
$WheelDir = Join-Path $InstallRoot "wheelhouse"
$PyExe = Join-Path $VenvDir "Scripts\python.exe"
$UvicornExe = Join-Path $VenvDir "Scripts\uvicorn.exe"

if (-not (Test-Path $PyExe)) {
  Write-Host "[1/3] Membuat virtual environment di $VenvDir ..." -ForegroundColor Cyan
  python -m venv $VenvDir
}

$tiers = if ($Tier -eq "all") { @("frontend", "backend", "ocr_engine") } else { @($Tier) }
$folderMap = @{
  "frontend"   = @{ Dir = "1_Frontend_Server"; App = "frontend_server:app"; Port = $FrontendPort; Svc = "OCR-Tier1-Frontend" }
  "backend"    = @{ Dir = "2_Backend_Core_API_CMS"; App = "main_backend:app"; Port = $BackendPort; Svc = "OCR-Tier2-Backend" }
  "ocr_engine" = @{ Dir = "3_OCR_Engine_Service"; App = "main_ocr_engine:app"; Port = $OcrEnginePort; Svc = "OCR-Tier3-OCREngine" }
}

Write-Host "[2/3] Menginstal dependensi Python..." -ForegroundColor Cyan
foreach ($t in $tiers) {
  $cfg = $folderMap[$t]
  $reqPath = Join-Path $InstallRoot "$($cfg.Dir)\requirements.txt"
  if (Test-Path $reqPath) {
    if (Test-Path $WheelDir) {
      & $PyExe -m pip install --no-index --find-links="$WheelDir" -r $reqPath
    } else {
      & $PyExe -m pip install -r $reqPath
    }
    if ($LASTEXITCODE -ne 0) { throw "pip install gagal untuk tier $t" }
  }
}

Write-Host "[3/3] Membuat launcher & konfigurasi service Windows..." -ForegroundColor Cyan
foreach ($t in $tiers) {
  $cfg = $folderMap[$t]
  $tierDir = Join-Path $InstallRoot $cfg.Dir
  $runBat = Join-Path $tierDir "run_service.bat"
  $batContent = @(
    "@echo off",
    "set BACKEND_API_URL=$BackendUrl",
    "set OCR_ENGINE_URLS=$OcrEngineUrls",
    "set INTERNAL_OCR_TOKEN=$InternalToken",
    "cd /d `"$tierDir`"",
    "`"$UvicornExe`" $($cfg.App) --host 0.0.0.0 --port $($cfg.Port) --no-server-header"
  ) -join "`r`n"
  Set-Content -Path $runBat -Value $batContent -Encoding ASCII

  if ($RegisterService) {
    $action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$runBat`"" -WorkingDirectory $tierDir
    $trigger = New-ScheduledTaskTrigger -AtStartup
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
    Register-ScheduledTask -TaskName $cfg.Svc -Action $action -Trigger $trigger -Settings $settings -User "SYSTEM" -RunLevel Highest -Force | Out-Null
    Start-ScheduledTask -TaskName $cfg.Svc
    Write-Host "  [SERVICE OK] $($cfg.Svc) terdaftar & berjalan di port $($cfg.Port)" -ForegroundColor Green
  } else {
    Write-Host "  [READY] Jalankan manual: $runBat (atau tambah -RegisterService untuk auto-start Windows)" -ForegroundColor Green
  }
}

Write-Host "`nInstalasi Windows Native Selesai!" -ForegroundColor Green
