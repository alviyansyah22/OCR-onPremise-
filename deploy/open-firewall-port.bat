@echo off
echo Membuka Windows Firewall Inbound TCP Port 8000 untuk OCR On-Premise...
netsh advfirewall firewall delete rule name="OCR On-Premise Port 8000" >nul 2>&1
netsh advfirewall firewall add rule name="OCR On-Premise Port 8000" dir=in action=allow protocol=TCP localport=8000 profile=private,domain
if %errorlevel%==0 (
  echo.
  echo BERHASIL! Port 8000 sudah dibuka untuk jaringan lokal LAN/Wi-Fi.
) else (
  echo.
  echo GAGAL: Klik kanan file ini lalu pilih "Run as administrator".
)
pause
