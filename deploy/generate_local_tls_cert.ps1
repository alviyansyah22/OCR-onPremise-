# Generate 100% Offline Self-Signed Local TLS Certificate (RSA 2048 + SAN) on Drive D
param(
    [string]$HostName = "ocr.kantor.local",
    [string]$LanIp = "192.168.20.117",
    [string]$OutDir = "D:\Aplikasi ngoding\OCR Onpremise\storage\tls"
)

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$pfxPath = Join-Path $OutDir "ocr_local.pfx"
$cerPath = Join-Path $OutDir "ocr_local.cer"

Write-Host "Membuat sertifikat TLS lokal (valid 3 tahun) untuk $HostName, localhost, $LanIp..."
$cert = New-SelfSignedCertificate `
    -DnsName $HostName, "localhost", $LanIp `
    -CertStoreLocation "Cert:\CurrentUser\My" `
    -KeyAlgorithm RSA `
    -KeyLength 2048 `
    -NotAfter (Get-Date).AddYears(3) `
    -FriendlyName "OCR On-Premise Local HTTPS"

$pwd = ConvertTo-SecureString -String "OcrLocalTls2026!" -Force -AsPlainText
Export-PfxCertificate -Cert $cert -FilePath $pfxPath -Password $pwd | Out-Null
Export-Certificate -Cert $cert -FilePath $cerPath | Out-Null

Write-Host "Sertifikat berhasil dibuat di:"
Write-Host "  PFX : $pfxPath"
Write-Host "  CER : $cerPath (import ke Trusted Root CA di PC klien agar browser langsung hijau)"
Write-Host "  (Untuk Nginx .crt/.key, jalankan: openssl pkcs12 -in ocr_local.pfx -clcerts -nokeys -out ocr_local.crt)"
