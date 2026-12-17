<#
.SYNOPSIS
  100% Offline Docker Loader & Runner untuk Server Windows (Docker Desktop / Docker Engine).
#>
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
  Write-Error "Docker tidak ditemukan di Windows. Install Docker Desktop / Docker Engine terlebih dahulu."
}

if (-not (Test-Path ".env")) {
  Copy-Item ".env.example" ".env"
  Write-Host "[INFO] File .env dibuat dari .env.example. Sesuaikan password & token di .env jika perlu." -ForegroundColor Yellow
}

if (Test-Path "ocr-3tier-images.tar") {
  Write-Host "[1/2] Memuat Docker images offline (ocr-3tier-images.tar)..." -ForegroundColor Cyan
  docker load -i ".\ocr-3tier-images.tar"
  if ($LASTEXITCODE -ne 0) { throw "docker load gagal." }
}

Write-Host "[2/2] Menjalankan 3-Tier Microservices (Frontend :3000, Backend :8010, OCR Engine :8012)..." -ForegroundColor Cyan
docker compose up -d --no-build
if ($LASTEXITCODE -ne 0) { throw "docker compose up gagal." }

Write-Host "`n[OK] OCR On-Premise 3-Tier aktif!" -ForegroundColor Green
Write-Host "  - Portal User : http://localhost:3000/user"
Write-Host "  - Admin CMS   : http://localhost:3000/admin"
Write-Host "  - API Docs    : http://localhost:3000/docs"
