<#
.SYNOPSIS
  Bangun paket distribusi (.zip) OCR On-Premise yang 100% BERSIH untuk klien.
  Otomatis mengecualikan private key (.pem), .env, .git, .venv, storage/, dan __pycache__.
#>
param(
    [string]$OutputZip = "D:\OCR_OnPremise_Client_Release.zip"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$TempStage   = "D:\Aplikasi ngoding\OCR Onpremise\storage\tmp\client_release_stage"

if (Test-Path $TempStage) { Remove-Item -Recurse -Force $TempStage }
New-Item -ItemType Directory -Force -Path $TempStage | Out-Null

$ExcludeDirs  = @(".git", ".venv", "storage", "__pycache__", ".pytest_cache", "node_modules", "vendor_portal")
$ExcludeFiles = @("*.pem", "*.key", "*.log", "*.zip", "*.db", "_tmp_*", ".env", "generate_license.py")

# Copy files safely with robocopy
$roboArgs = @(
    $ProjectRoot, $TempStage, "/E", "/NFL", "/NDL", "/NJH", "/NJS", "/NC", "/NS",
    "/XD"
) + $ExcludeDirs + @("/XF") + $ExcludeFiles

& robocopy @roboArgs | Out-Null
if ($LASTEXITCODE -ge 8) { throw "Robocopy gagal dengan kode $LASTEXITCODE" }

# Double-check zero private keys or vendor-only tools leaked
$leaked = Get-ChildItem -Path $TempStage -Recurse -Include "*.pem","*private*","generate_license.py","vendor_server.py",".env" -ErrorAction SilentlyContinue
if ($leaked) {
    Remove-Item -Recurse -Force $TempStage
    throw "ABORT! Ditemukan file sensitif yang tidak boleh dikirim ke klien: $($leaked.FullName -join ', ')"
}

if (Test-Path $OutputZip) { Remove-Item -Force $OutputZip }
Compress-Archive -Path "$TempStage\*" -DestinationPath $OutputZip -CompressionLevel Optimal
Remove-Item -Recurse -Force $TempStage

Write-Host "[OK] Paket klien bersih berhasil dibuat: $OutputZip" -ForegroundColor Green
