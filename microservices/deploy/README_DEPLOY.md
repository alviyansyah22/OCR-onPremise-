# Panduan Deploy 3-Tier Microservices — Lintas OS (Windows & Linux, 100% Offline)

Tersedia **2 paket deployable** yang siap digunakan untuk semua environment server klien (Windows Server maupun Linux Ubuntu/Debian/RHEL/Rocky) tanpa koneksi internet:

---

## Paket 1 — Docker / OCI 3-Tier Offline Bundle (Rekomendasi Utama)

### A. Di Laptop Vendor (Membuat Paket Offline `.tar`)
```powershell
.\microservices\deploy\docker\export_offline_bundle.ps1 -OutDir "D:\OCR_Release_Bundle\docker_offline" -IncludePostgres
```
Output folder `D:\OCR_Release_Bundle\docker_offline` berisi `ocr-3tier-images.tar`, `docker-compose.yml`, `.env.example`, model ONNX, dan script loader Windows/Linux.

### B. Di Server Klien Linux (Ubuntu / RHEL / Rocky)
```bash
chmod +x import_and_run_linux.sh
./import_and_run_linux.sh
```

### C. Di Server Klien Windows (Docker Desktop / Docker Engine)
```powershell
.\import_and_run_windows.ps1
```

### D. Scaling 2+ Node OCR Engine
Edit `.env` → `OCR_ENGINE_URLS=http://ocr-engine-1:8012,http://ocr-engine-2:8012`, lalu jalankan:
```bash
docker compose --profile scale up -d --no-build
```

---

## Paket 2 — Portable Native OS Service Bundle (Tanpa Docker)

Cocok untuk bank / BUMN / instansi yang **tidak mengizinkan Docker** di server produksi.

### A. Di Laptop Vendor (Membuat Paket + Wheelhouse Offline)
- Untuk target **Windows Server**:
  ```powershell
  .\microservices\deploy\native\build_offline_wheelhouse.ps1 -OutDir "D:\OCR_Release_Bundle\native_win" -Tier all
  ```
- Untuk target **Linux Server**:
  ```powershell
  .\microservices\deploy\native\build_offline_wheelhouse.ps1 -OutDir "D:\OCR_Release_Bundle\native_linux" -Tier all -DownloadLinuxWheels
  ```

### B. Di Server Klien Windows (Auto-Start Background Service)
Salin folder paket ke server klien, lalu jalankan PowerShell sebagai Administrator:
```powershell
# Server 1 (Frontend)
.\install_windows.ps1 -Tier frontend -FrontendPort 3000 -BackendUrl "http://192.168.1.20:8010" -RegisterService

# Server 2 (Backend Core API & CMS)
.\install_windows.ps1 -Tier backend -BackendPort 8010 -OcrEngineUrls "http://192.168.1.30:8012,http://192.168.1.31:8012" -RegisterService

# Server 3, 4, dst. (OCR Engine Worker)
.\install_windows.ps1 -Tier ocr_engine -OcrEnginePort 8012 -RegisterService
```

### C. Di Server Klien Linux (`systemd` Auto-Restart)
```bash
chmod +x install_linux.sh

# Server 1 (Frontend)
sudo ./install_linux.sh --tier frontend --port 3000 --backend-url http://192.168.1.20:8010 --install-systemd

# Server 2 (Backend Core API & CMS)
sudo ./install_linux.sh --tier backend --port 8010 --ocr-engine-urls http://192.168.1.30:8012,http://192.168.1.31:8012 --install-systemd

# Server 3, 4, dst. (OCR Engine Worker)
sudo ./install_linux.sh --tier ocr_engine --port 8012 --install-systemd
```
Cek status & log di Linux:
```bash
sudo systemctl status ocr-frontend ocr-backend ocr-engine
sudo journalctl -u ocr-engine -f
```
