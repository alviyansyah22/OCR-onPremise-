<#
.SYNOPSIS
  Vendor Script: Siapkan Portable Native Bundle + Offline Python Wheelhouse (Tanpa Docker) untuk Windows / Linux.
.EXAMPLE
  .\microservices\deploy\native\build_offline_wheelhouse.ps1 -OutDir "D:\OCR_Release_Bundle\native_offline" -Tier all
#>
param(
  [string]$OutDir = "D:\OCR_Release_Bundle\native_offline",
  [ValidateSet("all", "frontend", "backend", "ocr_engine")]
  [string]$Tier = "all",
  [switch]$DownloadLinuxWheels
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path "$PSScriptRoot\..\..\..").Path
$MsDir = Join-Path $RepoRoot "microservices"
$PyExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $PyExe)) { $PyExe = "python" }

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$WheelDir = Join-Path $OutDir "wheelhouse"
New-Item -ItemType Directory -Force -Path $WheelDir | Out-Null

$tierMap = @{
  "frontend"   = "1_Frontend_Server"
  "backend"    = "2_Backend_Core_API_CMS"
  "ocr_engine" = "3_OCR_Engine_Service"
}
$selected = if ($Tier -eq "all") { @("frontend", "backend", "ocr_engine") } else { @($Tier) }

foreach ($t in $selected) {
  $folderName = $tierMap[$t]
  $src = Join-Path $MsDir $folderName
  $dst = Join-Path $OutDir $folderName
  Write-Host "[COPY] Menyalin $folderName (tanpa .env, kunci privat, cache)..." -ForegroundColor Cyan
  New-Item -ItemType Directory -Force -Path $dst | Out-Null
  robocopy $src $dst /E /XD __pycache__ .venv storage /XF .env *.pem *private*.key *.pyc *.log | Out-Null

  $reqFile = Join-Path $src "requirements.txt"
  if (Test-Path $reqFile) {
    Write-Host "[PIP] Mengunduh wheel offline untuk $folderName..." -ForegroundColor Cyan
    if ($DownloadLinuxWheels) {
      & $PyExe -m pip download -r $reqFile -d $WheelDir --platform manylinux2014_x86_64 --python-version 312 --only-binary=:all:
    } else {
      & $PyExe -m pip download -r $reqFile -d $WheelDir
    }
  }
}

if ($selected -contains "ocr_engine") {
  $modelsSrc = Join-Path $RepoRoot "models"
  $modelsDst = Join-Path $OutDir "models"
  if (Test-Path $modelsSrc) {
    New-Item -ItemType Directory -Force -Path $modelsDst | Out-Null
    Get-ChildItem -Path $modelsSrc -Filter "*.onnx" -ErrorAction SilentlyContinue | Copy-Item -Destination $modelsDst -Force
  }
}

Copy-Item (Join-Path $PSScriptRoot "install_windows.ps1") (Join-Path $OutDir "install_windows.ps1") -Force
Copy-Item (Join-Path $PSScriptRoot "install_linux.sh") (Join-Path $OutDir "install_linux.sh") -Force

Write-Host "`nSELESAI! Paket Portable Native Offline siap dikirim ke server klien:" -ForegroundColor Green
Write-Host "  Folder : $OutDir"
Write-Host "  Wheels : $WheelDir"
