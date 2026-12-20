# Dokumentasi Testing & Referensi API — OCR On-Premise Enterprise IDP

> **Tanggal Pengujian:** `2026-12-19 22:53:00 WIB`  
> **Target Environment:** `http://127.0.0.1:8000` (Load Balancer Gateway → Master Worker `:8001` + PostgreSQL `OCR_Onpremises_db`)  
> **Mode Deployment:** 100% On-Premise / Air-Gapped CPU (PaddleOCR, Tesseract 5.5, DocTR ONNX, Surya OCR, Hybrid 3-Way, Ollama Local LLM)  
> **Total Operasi OpenAPI Terdaftar:** `110` operasi pada `96` path + 3-Tier Control Plane (`/lb/*`)

---

## 1. Ringkasan Eksekutif Hasil Pengujian (QA Summary)

| Metrik Pengujian | Hasil | Status |
| :--- | :---: | :---: |
| **Total Skenario Endpoint Diuji (Live E2E)** | **53** | ✅ |
| **Berhasil (HTTP 2xx / Passed)** | **53** | ✅ |
| **Gagal (Failed / Error)** | **0** | ✅ |
| **Tingkat Keberhasilan (Pass Rate)** | **100.0%** | **LULUS 100%** |
| **Engine OCR Diuji Live** | `paddleocr`, `tesseract`, `doctr`, `hybrid` (3-Way) | ✅ |
| **Fitur Export & Keamanan Diuji** | `JSON`, `XLSX`, `TXT`, `PDF` + `mask_pii=true` + Dekripsi Preview AES-256-GCM | ✅ |
| **Mode Pemrosesan Diuji** | Single Sync, Batch Upload (2 file), Async Job Queue (`202 Accepted`) | ✅ |

### Rekapitulasi Per Modul

| Modul / Kategori | Jumlah Diuji | Passed | Failed | Rata-rata Latensi |
| :--- | :---: | :---: | :---: | :---: |
| **Health & Auth** | 3 | 3 | 0 | 461.7 ms |
| **Pengaturan & Sistem** | 12 | 12 | 0 | 478.1 ms |
| **Learning Center** | 3 | 3 | 0 | 624.1 ms |
| **Enterprise, User & Audit** | 4 | 4 | 0 | 290.8 ms |
| **Kamus & Dataset** | 1 | 1 | 0 | 243.9 ms |
| **Integrasi & Delivery** | 1 | 1 | 0 | 241.4 ms |
| **Workflow & Export** | 7 | 7 | 0 | 743.3 ms |
| **OCR, Riwayat & Batch** | 14 | 14 | 0 | 2657.5 ms |
| **Class & Metadata** | 1 | 1 | 0 | 225.2 ms |
| **API Docs & OpenAPI** | 3 | 3 | 0 | 421.6 ms |
| **Template Layout** | 1 | 1 | 0 | 236.0 ms |
| **Cluster & Load Balancer** | 3 | 3 | 0 | 840.8 ms |

---

## 2. Panduan Autentikasi API

Aplikasi mendukung **3 mekanisme autentikasi** tergantung target layanan:

1. **JWT Bearer Token (Rekomendasi untuk Portal & Integrasi App):**
   - Kirim `POST /api/auth/login` dengan body JSON `{ "username": "...", "password": "..." }`.
   - Sertakan header `Authorization: Bearer <access_token>` pada setiap request `/api/*`.
2. **API Key (Integrasi Server-to-Server / ERP / RPA):**
   - Buat API Key di menu **Admin CMS → API Keys** (`GET /api/keys`).
   - Sertakan header `X-API-Key: <api_key>` pada request integrasi.
3. **HTTP Basic Auth (Khusus 3-Tier Control Plane `/lb/*`):**
   - Digunakan untuk endpoint `/lb/dashboard`, `/lb/status`, `/lb/topology` dengan kredensial admin (`LB_ADMIN_USER` / `LB_ADMIN_PASS` di `.env`).

---

## 3. Rincian Hasil Pengujian Live Seluruh Endpoint

### 3.1. Health & Auth

| Method | Endpoint | HTTP Status | Latensi | Status | Catatan Verifikasi |
| :---: | :--- | :---: | :---: | :---: | :--- |
| `GET` | `/api/health` | `200` | 357.5 ms | ✅ PASS | 6 engines, DB=True |
| `POST` | `/api/auth/login` | `200` | 898.1 ms | ✅ PASS | JWT token issued |
| `GET` | `/api/auth/me` | `200` | 129.5 ms | ✅ PASS | actor=admin, role=admin |

### 3.2. Pengaturan & Sistem

| Method | Endpoint | HTTP Status | Latensi | Status | Catatan Verifikasi |
| :---: | :--- | :---: | :---: | :---: | :--- |
| `GET` | `/api/admin/compliance/iso-report` | `200` | 1273.7 ms | ✅ PASS | keys=['generated_at', 'application', 'deployment_mode', 'overall_score_pct'] |
| `GET` | `/api/admin/config/export` | `200` | 996.3 ms | ✅ PASS | keys=['bundle_version', 'exported_at', 'system_settings', 'document_classes'] |
| `GET` | `/api/admin/dashboard` | `200` | 444.6 ms | ✅ PASS | keys=['days', 'kpis', 'verification_ratio', 'daily_trend'] |
| `GET` | `/api/admin/export-deliveries` | `200` | 222.5 ms | ✅ PASS | 0 items |
| `GET` | `/api/admin/gemini/config` | `200` | 220.8 ms | ✅ PASS | keys=['enabled', 'ready', 'model', 'has_api_key'] |
| `GET` | `/api/admin/hotfolder/status` | `200` | 239.9 ms | ✅ PASS | keys=['enabled', 'inbox_dir', 'output_dir', 'processed_dir'] |
| `GET` | `/api/admin/imap/status` | `200` | 238.9 ms | ✅ PASS | keys=['enabled', 'host', 'port', 'use_ssl'] |
| `GET` | `/api/admin/ldap/config` | `200` | 214.6 ms | ✅ PASS | keys=['ldap_enabled', 'ldap_server_url', 'ldap_base_dn', 'ldap_user_dn_template'] |
| `GET` | `/api/admin/ml/status` | `200` | 218.9 ms | ✅ PASS | keys=['ready', 'total_golden_docs', 'class_counts', 'vocab_size'] |
| `GET` | `/api/admin/settings` | `200` | 244.8 ms | ✅ PASS | keys=['max_file_size_mb', 'max_pdf_pages', 'pdf_render_dpi', 'default_ocr_engine'] |
| `GET` | `/api/admin/storage` | `200` | 1076.4 ms | ✅ PASS | keys=['storage', 'settings'] |
| `GET` | `/api/admin/verification` | `200` | 346.2 ms | ✅ PASS | 77 items |

### 3.3. Learning Center

| Method | Endpoint | HTTP Status | Latensi | Status | Catatan Verifikasi |
| :---: | :--- | :---: | :---: | :---: | :--- |
| `GET` | `/api/admin/learning/health` | `200` | 645.4 ms | ✅ PASS | keys=['conflicts', 'conflict_count', 'class_health', 'drift_alerts'] |
| `GET` | `/api/learning` | `200` | 240.8 ms | ✅ PASS | 200 items |
| `POST` | `/api/admin/id-knowledge/enrich` | `200` | 986.0 ms | ✅ PASS | idempotent classes=24 |

### 3.4. Enterprise, User & Audit

| Method | Endpoint | HTTP Status | Latensi | Status | Catatan Verifikasi |
| :---: | :--- | :---: | :---: | :---: | :--- |
| `GET` | `/api/admin/license/status` | `200` | 336.3 ms | ✅ PASS | keys=['valid', 'mode', 'algorithm', 'status'] |
| `GET` | `/api/admin/users` | `200` | 278.6 ms | ✅ PASS | 4 items |
| `GET` | `/api/audit-logs` | `200` | 226.5 ms | ✅ PASS | 100 items |
| `GET` | `/api/keys` | `200` | 321.6 ms | ✅ PASS | 1 items |

### 3.5. Kamus & Dataset

| Method | Endpoint | HTTP Status | Latensi | Status | Catatan Verifikasi |
| :---: | :--- | :---: | :---: | :---: | :--- |
| `GET` | `/api/admin/vocabulary` | `200` | 243.9 ms | ✅ PASS | 500 items |

### 3.6. Integrasi & Delivery

| Method | Endpoint | HTTP Status | Latensi | Status | Catatan Verifikasi |
| :---: | :--- | :---: | :---: | :---: | :--- |
| `GET` | `/api/admin/webhooks` | `200` | 241.4 ms | ✅ PASS | 0 items |

### 3.7. Workflow & Export

| Method | Endpoint | HTTP Status | Latensi | Status | Catatan Verifikasi |
| :---: | :--- | :---: | :---: | :---: | :--- |
| `GET` | `/api/admin/workflows` | `200` | 393.1 ms | ✅ PASS | 3 items |
| `GET` | `/api/history/{id}/export/json?mask_pii=true` | `200` | 567.6 ms | ✅ PASS | 4679 bytes |
| `GET` | `/api/history/{id}/export/xlsx?mask_pii=true` | `200` | 1452.5 ms | ✅ PASS | 7141 bytes |
| `GET` | `/api/history/{id}/export/txt?mask_pii=true` | `200` | 568.3 ms | ✅ PASS | 105 bytes |
| `GET` | `/api/history/{id}/export/pdf?mask_pii=true` | `200` | 1450.6 ms | ✅ PASS | 36449 bytes |
| `GET` | `/api/batches/{id}/export/json` | `200` | 353.1 ms | ✅ PASS | 3890 bytes |
| `GET` | `/api/batches/{id}/export/xlsx` | `200` | 417.6 ms | ✅ PASS | 6411 bytes |

### 3.8. OCR, Riwayat & Batch

| Method | Endpoint | HTTP Status | Latensi | Status | Catatan Verifikasi |
| :---: | :--- | :---: | :---: | :---: | :--- |
| `GET` | `/api/batches` | `200` | 282.9 ms | ✅ PASS | 15 items |
| `GET` | `/api/history` | `200` | 279.4 ms | ✅ PASS | 50 items |
| `GET` | `/api/ocr/jobs` | `200` | 335.6 ms | ✅ PASS | 0 items |
| `POST` | `/api/ocr (engine=paddleocr)` | `200` | 6129.9 ms | ✅ PASS | doc_type=invoice |
| `POST` | `/api/ocr (engine=tesseract)` | `200` | 4679.4 ms | ✅ PASS | doc_type=invoice |
| `POST` | `/api/ocr (engine=doctr)` | `200` | 7394.6 ms | ✅ PASS | doc_type=invoice |
| `POST` | `/api/ocr (engine=hybrid)` | `200` | 5167.7 ms | ✅ PASS | doc_type=invoice |
| `GET` | `/api/history/{id}` | `200` | 333.0 ms | ✅ PASS | detail dokumen |
| `GET` | `/api/history/{id}/preview` | `200` | 286.9 ms | ✅ PASS | AES decrypted 32067 bytes |
| `POST` | `/api/ocr/batch` | `200` | 8284.0 ms | ✅ PASS | 2 files, batch_id=c3d185d8 |
| `GET` | `/api/batches/{id}` | `200` | 430.3 ms | ✅ PASS | detail batch |
| `POST` | `/api/ocr/async` | `202` | 576.1 ms | ✅ PASS | job_id=4ffec3e3-0d9 |
| `GET` | `/api/ocr/jobs/{job_id}` | `200` | 367.8 ms | ✅ PASS | status=processing |
| `DELETE` | `/api/history/{id} (cleanup)` | `200` | - | ✅ PASS | cleaned 4/4 QA docs |

### 3.9. Class & Metadata

| Method | Endpoint | HTTP Status | Latensi | Status | Catatan Verifikasi |
| :---: | :--- | :---: | :---: | :---: | :--- |
| `GET` | `/api/classes` | `200` | 225.2 ms | ✅ PASS | 24 items |

### 3.10. API Docs & OpenAPI

| Method | Endpoint | HTTP Status | Latensi | Status | Catatan Verifikasi |
| :---: | :--- | :---: | :---: | :---: | :--- |
| `GET` | `/api/docs/openapi-download` | `200` | 1111.0 ms | ✅ PASS | keys=['openapi', 'info', 'paths', 'components'] |
| `GET` | `/api/docs/openapi.json` | `200` | 24.6 ms | ✅ PASS | keys=['openapi', 'info', 'paths', 'components'] |
| `GET` | `/api/docs/postman-collection` | `200` | 129.3 ms | ✅ PASS | keys=['info', 'auth', 'variable', 'item'] |

### 3.11. Template Layout

| Method | Endpoint | HTTP Status | Latensi | Status | Catatan Verifikasi |
| :---: | :--- | :---: | :---: | :---: | :--- |
| `GET` | `/api/templates` | `200` | 236.0 ms | ✅ PASS | 38 items |

### 3.12. Cluster & Load Balancer

| Method | Endpoint | HTTP Status | Latensi | Status | Catatan Verifikasi |
| :---: | :--- | :---: | :---: | :---: | :--- |
| `GET` | `/lb/dashboard` | `200` | 259.0 ms | ✅ PASS | 3-Tier Control Plane |
| `GET` | `/lb/status` | `200` | 169.2 ms | ✅ PASS | 3-Tier Control Plane |
| `GET` | `/lb/topology` | `200` | 2094.1 ms | ✅ PASS | 3-Tier Control Plane |

---

## 4. Contoh Penggunaan API (cURL & Payload)

### 4.1. Login & Mendapatkan JWT Token
```bash
curl -X POST http://localhost:8000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username": "admin", "password": "<PASSWORD_ADMIN>"}'
```
**Response (`200 OK`):**
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer",
  "username": "admin",
  "role": "admin"
}
```

### 4.2. Ekstraksi OCR Single File (Hybrid 3-Way)
```bash
curl -X POST http://localhost:8000/api/ocr \
  -H "Authorization: Bearer <TOKEN>" \
  -F "file=@dokumen_invoice.png" \
  -F "engine=hybrid" \
  -F "doc_type=auto" \
  -F "include_preview=true"
```
> **Pilihan `engine`:** `hybrid` (default — PaddleOCR + Tesseract + Smart DocTR Rescue), `paddleocr`, `tesseract`, `doctr`, `surya`, `gemini`.

### 4.3. Ekstraksi Batch Multi-Dokumen
```bash
curl -X POST http://localhost:8000/api/ocr/batch \
  -H "Authorization: Bearer <TOKEN>" \
  -F "files=@doc1.png" \
  -F "files=@doc2.pdf" \
  -F "engine=hybrid" \
  -F "doc_type=auto" \
  -F "batch_name=Batch_Harian_01"
```

### 4.4. Ekstraksi Asynchronous (Antrean Background / High Concurrency)
```bash
curl -X POST http://localhost:8000/api/ocr/async \
  -H "Authorization: Bearer <TOKEN>" \
  -F "file=@dokumen_besar.pdf" \
  -F "engine=hybrid" \
  -F "external_ref_id=ERP-INV-2026-001"
```
Cek status pekerjaan dengan `job_id` yang dikembalikan (`202 Accepted`):
```bash
curl -X GET http://localhost:8000/api/ocr/jobs/<JOB_ID> \
  -H "Authorization: Bearer <TOKEN>"
```

### 4.5. Export Hasil OCR dengan Sensor PII (UU PDP)
Format tersedia: `json`, `xlsx`, `txt`, `pdf` (Searchable PDF).
```bash
curl -X GET "http://localhost:8000/api/history/<DOCUMENT_ID>/export/xlsx?mask_pii=true" \
  -H "Authorization: Bearer <TOKEN>" \
  --output hasil_ocr.xlsx
```

### 4.6. Monitoring Cluster & Topologi 3-Tier
```bash
curl -u admin:<PASSWORD_ADMIN> http://localhost:8000/lb/topology
```

---

## 5. Dokumentasi Interaktif & Ekspor Postman (100% Offline)

Tim developer/integrator dapat langsung mengakses dokumentasi interaktif dan mengunduh koleksi Postman secara offline:

- **Swagger UI Interaktif:** `http://localhost:8000/docs`
- **OpenAPI 3.1 JSON Spec:** `GET http://localhost:8000/api/docs/openapi.json`
- **Download File OpenAPI:** `GET http://localhost:8000/api/docs/openapi-download`
- **Download Postman Collection v2.1:** `GET http://localhost:8000/api/docs/postman-collection`
- **Dashboard 3-Tier Control Plane:** `http://localhost:8000/lb/dashboard`
