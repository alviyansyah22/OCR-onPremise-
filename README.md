# OCR On-Premise (PaddleOCR CPU + FastAPI + Web UI)

Aplikasi web & REST API OCR **100% lokal / on-premise** (CPU-only, tanpa cloud, tanpa CDN eksternal) menggunakan **model PaddleOCR (PP-OCRv4/v5)** yang dijalankan di atas **ONNX Runtime (`rapidocr`)** agar ringan dan cepat di server CPU.

## Fitur Utama
- **100% On-Premise & Air-Gapped Ready**: Semua model disimpan lokal di folder `models/`, frontend tidak memakai CDN eksternal sama sekali.
- **Multi-Format Input**: Mendukung gambar (`JPG`, `PNG`, `BMP`, `TIFF`, `WebP`) dan **PDF multi-halaman** (dirender lokal dengan PyMuPDF, tanpa perlu Poppler).
- **Preset Jenis Dokumen & Ekstraksi Terstruktur**:
  - **Umum / PDF Scan**: Rekonstruksi urutan baca teks otomatis.
  - **KTP / Identitas**: Ekstrak otomatis NIK, Nama, TTL, Alamat, RT/RW, Kecamatan, Agama, Pekerjaan, dll.
  - **Invoice / Struk**: Ekstrak nomor invoice, tanggal, subtotal, pajak/PPN, grand total, dan daftar baris item.
  - **Tabel**: Rekonstruksi grid baris & kolom dari bounding box OCR.
  - **Tulisan Tangan**: Preset preprocessing denoise + kontras adaptif (CLAHE).
- **Preview Visual Interaktif**: Menampilkan bounding box di atas dokumen beserta tooltip teks & skor akurasi.
- **Export Instan**: Download hasil ke `.txt`, `.json`, dan `.xlsx` (Excel multi-sheet).
- **REST API + Swagger Docs**: Siap diintegrasikan dengan ERP, DMS, atau aplikasi internal lain (`/docs`).

---

## Cara Menjalankan (Lokal / Windows & Linux)

### 1. Buat Virtual Environment & Install Dependensi
```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

### 2. (Opsional) Pre-download Model untuk Mode Offline/Air-Gapped
Jalankan sekali saat masih ada internet untuk mengunduh semua model PaddleOCR ONNX:
```powershell
python scripts/download_models.py
```
Setelah itu aplikasi bisa dijalankan sepenuhnya **tanpa koneksi internet**.

### 3. Jalankan Server
```powershell
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
Buka browser ke:
- **Web UI**: `http://localhost:8000`
- **API Docs (Swagger)**: `http://localhost:8000/docs`

---

## Cara Deploy dengan Docker (On-Premise Server)

```bash
docker compose up -d --build
```
`Dockerfile` otomatis memanggil `scripts/download_models.py` saat build, sehingga image Docker yang dihasilkan sudah membawa model OCR di dalamnya dan siap dipindah (`docker save` / `docker load`) ke server *air-gapped* tanpa internet.

---

## Contoh Pemakaian REST API

```bash
curl -X POST "http://localhost:8000/api/ocr" \
  -F "file=@contoh_invoice.jpg" \
  -F "doc_type=invoice" \
  -F "enhance_contrast=true"
```

### Endpoint Tersedia
- `GET /` — Halaman Web UI
- `GET /api/health` — Cek status server & OCR engine
- `POST /api/ocr` — Proses OCR gambar/PDF (multipart form-data)
- `POST /api/export/{format}` — Export hasil OCR (`txt`, `json`, atau `xlsx`)
