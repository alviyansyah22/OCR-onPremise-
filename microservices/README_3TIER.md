# Arsitektur 3-Tier Microservices — OCR On-Premise Enterprise

Folder ini memisahkan aplikasi menjadi **3 layanan terpisah** agar dapat dipasang di **3 server atau lebih** (tanpa mengubah folder master monolith):

```text
Browser User
     │
     ▼
[ Server 1: 1_Frontend_Server ]       (Port 3000 / 80 / 443 — Static UI + Reverse Proxy)
     │  HTTP /api/*
     ▼
[ Server 2: 2_Backend_Core_API_CMS ]  (Port 8010 — Auth, DB PostgreSQL, Workflow, Export, Lisensi — 0 ONNX di RAM!)
     │  HTTP Internal + X-Internal-Token (Round-Robin + Auto-Failover)
     ├──► [ Server 3: 3_OCR_Engine_Service ]  (Port 8012 — PaddleOCR, Tesseract, Hybrid, Visual Detector, Gemini)
     └──► [ Server 4: 3_OCR_Engine_Service ]  (Opsional — tambah worker OCR sebanyak yang dibutuhkan!)
```

## Cara Menjalankan di 3 Server Terpisah (Produksi)
1. **Server 3 (OCR Engine Service):**
   - Copy folder `3_OCR_Engine_Service/` + `.venv` + `models/` ke Server 3 (mis. IP `192.168.1.30`).
   - Jalankan `start_ocr_engine.bat` (Port `8012`).
   - *(Opsional)* Ulangi di Server 4 (`192.168.1.31:8012`) untuk menambah kecepatan OCR 2x lipat!
2. **Server 2 (Backend Core API & CMS):**
   - Copy folder `2_Backend_Core_API_CMS/` ke Server 2 (mis. IP `192.168.1.20`).
   - Set environment variable:
     ```bat
     set OCR_ENGINE_URLS=http://192.168.1.30:8012,http://192.168.1.31:8012
     set INTERNAL_OCR_TOKEN=ocr-internal-3tier-secret-2026
     ```
   - Jalankan `start_backend.bat` (Port `8010`).
   - Cek status konektivitas ke seluruh OCR Engine: `GET http://192.168.1.20:8010/api/tier/status`.
3. **Server 1 (Frontend Server):**
   - Copy folder `1_Frontend_Server/` ke Server 1 (mis. IP `192.168.1.10`).
   - Pakai `nginx.conf` (produksi) atau jalankan `start_frontend.bat` dengan `set BACKEND_API_URL=http://192.168.1.20:8010`.
   - User mengakses `http://192.168.1.10:3000` (atau port 80/443 via Nginx).

## Uji Coba Cepat di 1 Laptop
Jalankan **`start_all_local_test.bat`** — otomatis membuka 3 jendela terpisah (Tier 1 `:3000`, Tier 2 `:8010`, Tier 3 `:8012`), lalu buka `http://localhost:3000`!
