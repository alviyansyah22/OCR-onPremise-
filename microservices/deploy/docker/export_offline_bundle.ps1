<#
.SYNOPSIS
  Vendor Script: Build & Export 100% Offline Docker Bundle (.tar) untuk Server Klien Windows / Linux (Air-Gapped).
.EXAMPLE
  .\microservices\deploy\docker\export_offline_bundle.ps1 -OutDir "D:\OCR_Release_Bundle\docker_offline"
#>
param(
  [string]$OutDir = "D:\OCR_Release_Bundle\docker_offline",
  [switch]$IncludePostgres
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path "$PSScriptRoot\..\..\..").Path
$MsDir = Join-Path $RepoRoot "microservices"

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
  Write-Error "Docker CLI tidak ditemukan. Pastikan Docker Desktop / Docker Engine terpasang di mesin build."
}

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

Write-Host "[1/4] Building 3-Tier Docker Images..." -ForegroundColor Cyan
Push-Location $MsDir
try {
  docker compose build frontend-web backend-core ocr-engine-1
  if ($LASTEXITCODE -ne 0) { throw "Docker build gagal." }
} finally {
  Pop-Location
}

$images = @(
  "ocr-onpremise/frontend-web:latest",
  "ocr-onpremise/backend-core:latest",
  "ocr-onpremise/ocr-engine:latest"
)
if ($IncludePostgres) {
  Write-Host "[2/4] Pulling postgres:16-alpine untuk bundel offline..." -ForegroundColor Cyan
  docker pull postgres:16-alpine
  $images += "postgres:16-alpine"
} else {
  Write-Host "[2/4] Melewati postgres:16-alpine (tambahkan -IncludePostgres jika klien belum punya PostgreSQL)." -ForegroundColor Yellow
}

$tarPath = Join-Path $OutDir "ocr-3tier-images.tar"
Write-Host "[3/4] Exporting Docker images ke $tarPath ..." -ForegroundColor Cyan
docker save -o $tarPath @images
if ($LASTEXITCODE -ne 0) { throw "docker save gagal." }

Write-Host "[4/4] Menyalin docker-compose.yml, .env.example, model ONNX & installer klien..." -ForegroundColor Cyan
Copy-Item (Join-Path $MsDir "docker-compose.yml") (Join-Path $OutDir "docker-compose.yml") -Force
Copy-Item (Join-Path $MsDir ".env.docker.example") (Join-Path $OutDir ".env.example") -Force
Copy-Item (Join-Path $PSScriptRoot "import_and_run_linux.sh") (Join-Path $OutDir "import_and_run_linux.sh") -Force
Copy-Item (Join-Path $PSScriptRoot "import_and_run_windows.ps1") (Join-Path $OutDir "import_and_run_windows.ps1") -Force

$modelsSrc = Join-Path $RepoRoot "models"
$modelsDst = Join-Path $OutDir "models"
if (Test-Path $modelsSrc) {
  New-Item -ItemType Directory -Force -Path $modelsDst | Out-Null
  Get-ChildItem -Path $modelsSrc -Filter "*.onnx" -ErrorAction SilentlyContinue | Copy-Item -Destination $modelsDst -Force
}

Write-Host "`nSELESAI! Paket Docker Offline siap dikirim ke server klien (Windows / Linux):" -ForegroundColor Green
Write-Host "  Folder : $OutDir"
Write-Host "  Image  : $tarPath"
