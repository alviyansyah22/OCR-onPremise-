# FUNCTIONAL SPECIFICATION DOCUMENT (FSD)
## Sistem OCR On-Premise Enterprise Intelligent Document Processing (IDP)

| Atribut Dokumen | Keterangan |
| :--- | :--- |
| **ID Dokumen** | `FSD-OCR-IDP-2026-001` |
| **Referensi BRD** | `BRD-OCR-IDP-2026-001` (Versi 1.0) |
| **Versi** | `1.0 (Final Baseline)` |
| **Tanggal** | `19 Desember 2026` |
| **Klasifikasi** | `CONFIDENTIAL — INTERNAL ENTERPRISE` |

---

## 1. Pendahuluan & Tujuan FSD

Dokumen **Functional Specification Document (FSD)** ini menjabarkan secara rinci **bagaimana** setiap kebutuhan bisnis pada `BRD-OCR-IDP-2026-001` diimplementasikan secara fungsional di dalam sistem **OCR On-Premise Enterprise IDP** — meliputi matriks hak akses (RBAC), spesifikasi modul & layar UI (Portal User, Admin CMS, 3-Tier Control Plane), aturan logika bisnis & validasi, struktur entitas data, kontrak antarmuka API, serta skenario penanganan error.

---

## 2. Matriks Hak Akses Fungsional (RBAC Permission Matrix)

| Modul / Layar / Endpoint | Admin | Operator / Verifikator | Viewer | API Client |
| :--- | :---: | :---: | :---: | :---: |
| Halaman Login (`/`, `/login`) | Publik | Publik | Publik | Via `/api/auth/login` |
| Portal User — Upload Single/Batch (`/user`) | Penuh | Penuh | Tidak | Via `/api/ocr*` |
| Verifikasi & Koreksi Metadata + Highlight-Sync | Penuh | Penuh | Baca Saja | Via `PUT /api/history/{id}` |
| Riwayat Dokumen & Export + PII Masking | Penuh | Penuh | Baca & Export | Via `/api/history/*/export/*` |
| Hapus Dokumen (`DELETE /api/history/{id}`) | Penuh | Terbatas | Tidak | Sesuai Scope Key |
| Pusat Bantuan Offline (Help Center F1) | Penuh | Penuh | Penuh | - |
| Admin CMS — Dashboard, Verifikasi & Audit (`/admin`) | Penuh | Tidak | Tidak | Admin Token |
| Admin CMS — Class, Template, Learning & Kamus | Penuh | Tidak | Tidak | Admin Token |
| Admin CMS — Users, API Keys, ISO Report & Settings | Penuh | Tidak | Tidak | Admin Token |
| 3-Tier Control Plane (`/lb/dashboard`, `/lb/topology`) | Basic Auth | Tidak | Tidak | Basic Auth |
| Swagger UI & OpenAPI Spec (`/docs`) | Penuh | Baca | Baca | Penuh |

---

## 3. Spesifikasi Fungsional Portal Pengguna (`/login` & `/user`)

![Alur Proses OCR Sisi User](alur_proses_ocr_user.png)

| ID | Nama Modul | Alur Fungsional Utama | Aturan Input & Validasi |
| :---: | :--- | :--- | :--- |
| **FS-01** | **Autentikasi & Manajemen Sesi (`/login`)** | Pengguna memasukkan username & password (lokal atau LDAP/AD). Sistem memvalidasi kredensial melalui `POST /api/auth/login`, menerbitkan JWT Bearer Token, menyimpan sesi secara aman, dan mengarahkan ke `/user` atau `/admin` sesuai role. | Username wajib diisi; password di-hash aman (bcrypt/PBKDF2); token kadaluarsa otomatis redirect ke `/login`; gagal login mengembalikan HTTP 401 tanpa membocorkan detail akun. |
| **FS-02** | **Unggah Single, Batch & Auto-Split PDF Bundel** | Mendukung drag-and-drop atau file picker untuk 1 file (`POST /api/ocr`) maupun multi-file (`POST /api/ocr/batch`). Tersedia fitur pra-proses manual (Putar/Crop gambar sebelum OCR) dan opsi Auto-Split PDF Bundel untuk memecah 1 PDF berisi banyak dokumen menjadi beberapa dokumen terpisah. | Format diizinkan: JPG, JPEG, PNG, WEBP, TIFF, PDF. Batas ukuran & jumlah halaman PDF mengikuti konfigurasi Admin Settings (`max_file_size_mb`, `max_pdf_pages`). Timeout batch hingga 1800 detik. |
| **FS-03** | **Pemilihan Engine OCR & Pemrosesan Inti** | Pengguna dapat memilih engine: Hybrid 3-Way (default: PaddleOCR + Tesseract 5.5 + Smart DocTR Rescue), PaddleOCR, Tesseract, DocTR (ONNX), Surya OCR, atau Gemini Vision AI (opsional). Jenis dokumen default Auto-Detect (24 kelas) atau dipilih manual. | Setiap halaman dirender sesuai `pdf_render_dpi`, dijalankan melalui pipeline preprocessing, ekstraksi OCR, klasifikasi, parser kelas + Fixed-Structure Engine, dan opsional penyempurnaan Local Offline LLM (Ollama qwen2.5:1.5b). |
| **FS-04** | **Verifikasi Interaktif, Highlight-Sync & Deteksi Anomali** | Menampilkan layar split-view: kiri adalah preview gambar interaktif (zoom, fit, 1:1, rotate, toggle bounding box); kanan adalah form metadata hasil ekstraksi. Mengklik field di kanan otomatis menyorot kotak lokasi teks di gambar kiri (Highlight-Sync). Menampilkan badge TTD, Materai, QR Code, skor kualitas gambar, dan peringatan kuning jika terdeteksi anomali karakter. | Perubahan nilai field atau koreksi jenis dokumen disimpan ke database melalui tombol Simpan Koreksi dan otomatis memicu pembelajaran ke Learning Center/Template. |
| **FS-05** | **Riwayat, Pencarian & Ekspor Multi-Format + Sensor PII** | Daftar riwayat dokumen & batch dapat dicari, dibuka ulang detailnya (`GET /api/history/{id}`), dan diekspor ke JSON, Excel (`.xlsx`), TXT, atau Searchable PDF (`GET /api/history/{id}/export/{fmt}`). Checkbox 'Sensor PII (UU PDP)' menyamarkan data pribadi sensitif saat ditampilkan maupun diekspor. | Preview gambar di-streaming dari disk yang terenkripsi AES-256-GCM dan didekripsi on-the-fly di memori server (`GET /api/history/{id}/preview`). |
| **FS-06** | **Pusat Bantuan Interaktif Offline (Help Center)** | Dapat dibuka kapan saja lewat tombol Bantuan di header atau tombol keyboard `F1`. Berisi panduan langkah demi langkah, daftar shortcut, penjelasan engine OCR, dan diagram alur kerja yang tersimpan 100% lokal di server. | Berjalan penuh tanpa koneksi internet (zero external CDN). |

### Diagram Alur Internal Engine OCR, Local LLM & Post-Processing
![Arsitektur Engine OCR & Ollama Qwen](arsitektur_engine_ocr_ollama_qwen.png)

---

## 4. Spesifikasi Fungsional Portal Admin CMS (`/admin`)

![Alur Proses Admin CMS](alur_proses_admin_cms.png)

| ID | Nama Modul Admin | Alur Fungsional Utama | Aturan Tata Kelola |
| :---: | :--- | :--- | :--- |
| **FS-07** | **Dashboard Analitik KPI, Antrean Verifikasi & Audit Trail** | Menampilkan total dokumen diproses, rasio verifikasi, rata-rata akurasi, tren harian (`GET /api/admin/dashboard`), daftar dokumen yang butuh verifikasi manual (`GET /api/admin/verification`), serta catatan Audit Log lengkap seluruh aksi user (`GET /api/audit-logs`). | Setiap aksi login, upload, koreksi, hapus, dan perubahan konfigurasi tercatat otomatis dengan timestamp, aktor, IP, dan detail aksi. |
| **FS-08** | **Manajemen Kelas, Template Layout, Learning Center & Kamus** | Admin dapat menambah/mengubah kelas dokumen beserta skema field-nya secara dinamis (`/api/classes`), mengelola 38+ Template Layout (`/api/templates`), meninjau 256+ aturan pembelajaran & kesehatan konflik (`/api/admin/learning/health`), serta mengelola 650+ kosakata Indonesia (`/api/admin/vocabulary`) dan menjalankan pemerkayaan idempoten (`POST /api/admin/id-knowledge/enrich`). | Deteksi konflik aturan pembelajaran otomatis mencegah aturan baru menimpa aturan valid secara tidak konsisten. |
| **FS-09** | **Manajemen User (RBAC), API Keys, Storage & ISO Compliance** | Kelola akun pengguna & role (`/api/admin/users`), pembuatan/pencabutan API Key (`/api/keys`), pemantauan kapasitas penyimpanan & retensi (`/api/admin/storage`), ekspor/impor konfigurasi sistem (`/api/admin/config/export`), serta laporan kesiapan kepatuhan ISO 27001 & UU PDP (`/api/admin/compliance/iso-report`). | API Key hanya ditampilkan penuh saat pertama kali dibuat; password user disimpan dalam bentuk hash terenkripsi. |
| **FS-10** | **Integrasi Enterprise (Webhook, Hotfolder, IMAP, LDAP)** | Konfigurasi Webhook outbound untuk push JSON hasil OCR otomatis (`/api/admin/webhooks`), pemantauan folder lokal/NAS otomatis (`/api/admin/hotfolder/status`), penarikan lampiran email otomatis (`/api/admin/imap/status`), log pengiriman ekspor (`/api/admin/export-deliveries`), dan autentikasi korporat LDAP/AD (`/api/admin/ldap/config`). | Setiap integrasi dapat diaktifkan/dinonaktifkan secara independen melalui Admin CMS tanpa mengubah kode. |

---

## 5. Spesifikasi Logika Bisnis & Aturan Validasi (Business Logic)

| ID | Aturan Logika Bisnis | Mekanisme Fungsional |
| :---: | :--- | :--- |
| **BL-01** | **Preprocessing Adaptif & Dot-Matrix/Thermal Ink Restorer** | Sebelum OCR dijalankan, gambar melalui deteksi orientasi (auto-orient), pelurusan kemiringan (deskew), penyeimbangan kontras CLAHE, dan khusus untuk struk POS/SPBU/dot-matrix diterapkan morfologi penyambungan titik tinta (Dot-Matrix Ink Restorer) agar angka pudar tetap terbaca. |
| **BL-02** | **Hybrid 3-Way Voting & Smart DocTR Rescue** | Mode default `hybrid` menjalankan PaddleOCR dan Tesseract 5.5 lalu menggabungkan hasil terbaik per baris/field berdasarkan skor kepercayaan & validitas format. Jika confidence rendah atau teks terpotong, Smart DocTR Rescue (ONNX CPU) otomatis dipanggil untuk memulihkan baris yang terlewat. |
| **BL-03** | **Fixed-Structure Positional Slot Engine (7 Dokumen Baku RI)** | Untuk e-KTP, NPWP, Kartu Keluarga (Format Lama & Baru), SIM, BPJS/KIS, STNK, dan Paspor (MRZ + Grid Biodata Visual), jika label/anchor gagal terbaca atau menyatu baris, sistem otomatis memakai fallback posisi spasial & decoder struktur baku (contoh: dekoder NIK 16 digit untuk tanggal lahir & jenis kelamin, filter watermark DJP pada NPWP, toleransi typo MRZ `1DN`/`0DN` pada Paspor). |
| **BL-04** | **Universal Field Character Anomaly Detector** | Setiap field hasil ekstraksi diperiksa kesesuaian tipenya: field numerik (NIK, NPWP, Kode Pos, Nominal) yang mengandung huruf/simbol tak wajar, atau field nama/wilayah yang mengandung angka/tanda seru (misal `HENDR!`), otomatis diberi flag anomali kuning pada UI agar diperiksa verifikator. |
| **BL-05** | **Filter Anti Salah-Deteksi Tanda Tangan (TTD) & Materai** | Detektor visual TTD & materai menyaring elemen non-TTD seperti logo/barcode struk POS, foto wajah pada KTP/Paspor, dan cap stempel agar tidak memicu false-positive. |
| **BL-06** | **Sensor Data Pribadi (PII Masking — UU PDP)** | Saat `mask_pii=true` diaktifkan, field sensitif (NIK, NPWP, No. KK, No. Paspor, Alamat, No. HP, Email, No. Rekening) otomatis disamarkan sebagian (contoh: `3204********0005`) baik di tampilan UI maupun file ekspor JSON/XLSX/TXT/PDF. |

---

## 6. Spesifikasi Arsitektur 3-Tier Microservices, Load Balancing & Scaling (`FS-11` & `FS-12`)

![Arsitektur 3-Tier Microservices](arsitektur_3tier_microservices.png)

- **`FS-11` — Pemisahan 3-Tier & Built-in Round-Robin Failover:** Tier 1 (`1_Frontend_Server`) menyajikan UI & proxy API; Tier 2 (`2_Backend_Core_API_CMS`) mengelola auth, PostgreSQL, CMS, dan distribusi beban OCR ke multi-node Tier 3 (`3_OCR_Engine_Service`) menggunakan algoritma Round-Robin + Failover otomatis (`ocr_client.py`) dengan dukungan hot-reload IP/URL via **3-Tier Control Plane (`/lb/dashboard`)**.
- **`FS-12` — Horizontal Scaling & Async Queue:** Menghadapi lonjakan pengguna simultan, sistem mendukung 3+ Node OCR Engine (mode Hybrid 3-Way) secara paralel serta antrean latar belakang (`POST /api/ocr/async` → `202 Accepted` → polling `GET /api/ocr/jobs/{job_id}`).

![Skenario Lonjakan & Horizontal Scaling](skenario_lonjakan_scaling_ocr.png)

---

## 7. Ringkasan Entitas Data & Penyimpanan (Logical Data Model)

| Entitas / Repositori | Deskripsi Data & Penyimpanan |
| :--- | :--- |
| `ocr_documents` | Menyimpan seluruh dokumen hasil OCR: `id` (UUID), `filename`, `doc_type`, `engine`, `raw_text`, `structured_data` (JSONB), `bounding_boxes` (JSONB), `visual_elements`, `quality_score`, `verification_status`, `batch_id`, `created_by`, `created_at`. |
| `ocr_batches` | Menyimpan grup unggahan batch multi-dokumen: `id`, `batch_name`, `total_files`, `processed_files`, `status`, `created_by`, `created_at`. |
| `document_classes` | Menyimpan definisi 24+ kelas dokumen: `code`, `name`, `description`, `fields` (skema metadata JSONB), `keywords`, `is_active`. |
| `layout_templates` | Menyimpan 38+ peta koordinat & pola ekstraksi template dokumen (`doc_type`, `template_name`, `field_zones`, `hit_count`). |
| `learning_rules` | Menyimpan 256+ aturan pembelajaran hasil koreksi verifikator (`doc_type`, `field_name`, `pattern`, `replacement`, `status`, `confidence`). |
| `vocabulary_entries` | Menyimpan 650+ entri kamus bahasa & wilayah Indonesia (38 provinsi, istilah pajak, imigrasi, medis, perbankan) untuk auto-koreksi typo. |
| `users & api_keys` | Menyimpan akun pengguna (username, password_hash, role, is_active) serta daftar API Key ter-hash untuk integrasi sistem eksternal. |
| `audit_logs` | Menyimpan jejak audit lengkap: `timestamp`, `actor`, `role`, `action`, `resource_type`, `resource_id`, `ip_address`, `metadata`. |
| `storage/previews/*.jpg` | Repositori file gambar preview pada disk (Drive D / volume khusus) yang seluruhnya dienkripsi menggunakan **AES-256-GCM** (*Encryption at Rest*). |

---

## 8. Ringkasan Kontrak Antarmuka API (Interface Contracts)

| Method | Endpoint | Fungsi Utama | Response |
| :---: | :--- | :--- | :---: |
| `POST` | `/api/auth/login` | Autentikasi user & penerbitan JWT Bearer Token. | `200 OK / 401` |
| `GET` | `/api/health` | Status kesehatan aplikasi, 6 engine OCR, dan koneksi PostgreSQL. | `200 OK` |
| `POST` | `/api/ocr` | Ekstraksi OCR single file secara sinkron (multipart/form-data). | `200 OK` |
| `POST` | `/api/ocr/batch` | Ekstraksi OCR multi-file batch secara sinkron (timeout 1800s). | `200 OK` |
| `POST` | `/api/ocr/async` | Pengiriman job OCR ke antrean latar belakang (high concurrency). | `202 Accepted` |
| `GET` | `/api/ocr/jobs/{job_id}` | Polling status & hasil job OCR asynchronous. | `200 OK` |
| `GET / PUT / DELETE` | `/api/history/{id}` | Ambil detail, simpan koreksi verifikasi, atau hapus dokumen. | `200 OK` |
| `GET` | `/api/history/{id}/preview` | Streaming gambar preview hasil dekripsi AES-256-GCM on-the-fly. | `200 OK` |
| `GET` | `/api/history/{id}/export/{fmt}` | Ekspor hasil (`json`, `xlsx`, `txt`, `pdf`) dengan opsional `?mask_pii=true`. | `200 OK` |
| `GET / POST` | `/api/classes & /api/templates` | Manajemen kelas dokumen & template layout dinamis. | `200 OK` |
| `GET / POST` | `/api/learning & /api/admin/id-knowledge/enrich` | Manajemen aturan Learning Center & pemerkayaan kamus Indonesia. | `200 OK` |
| `GET` | `/api/admin/compliance/iso-report` | Generate laporan kepatuhan ISO 27001 & UU PDP. | `200 OK` |
| `GET / POST` | `/lb/topology & /lb/status` | Monitoring 3-Tier Control Plane & hot-reload IP/URL antar tier. | `200 OK` |

---

## 9. Penanganan Error & Pengecualian (Error Handling Matrix)

| Kode HTTP | Kondisi Pemicu | Respons & Pemulihan Sistem |
| :---: | :--- | :--- |
| **400 Bad Request** | Format file tidak didukung, file rusak/kosong, atau parameter request tidak valid. | Tampilkan notifikasi toast merah spesifik; batalkan pemrosesan tanpa membebani engine OCR. |
| **401 Unauthorized** | Kredensial salah, JWT token tidak ada, atau sesi telah kadaluarsa. | Hapus sesi lokal di browser dan arahkan pengguna kembali ke halaman `/login`. |
| **403 Forbidden** | Pengguna dengan role `user`/`viewer` mencoba mengakses endpoint `/api/admin/*`. | Tolak request dan catat percobaan akses di `audit_logs`. |
| **413 Payload Too Large** | Ukuran file atau jumlah halaman PDF melebihi batas di Admin Settings. | Informasikan batas maksimal kepada user agar memecah file atau menyesuaikan setting. |
| **500 Internal Server Error** | Kegagalan tak terduga pada engine OCR/parser. | Tangkap exception dengan rapi, tampilkan pesan error aman (tanpa stack trace sensitif), dan catat log server. |
| **502 / 503 / 504** | Salah satu Node OCR Engine sedang down atau timeout. | Built-in Round-Robin Failover (`ocr_client.py`) otomatis mencoba ulang ke Node OCR sehat berikutnya. |

---

## 10. Matriks Traceability (BRD → FSD) & Pengesahan

| Referensi BRD | Modul FSD Terkait | Status Verifikasi |
| :--- | :--- | :---: |
| BR-01 (Login, RBAC & LDAP) | `FS-01, FS-09, FS-10` | Lulus Uji Live |
| BR-02 (Multi-Engine On-Premise) | `FS-03, BL-01, BL-02` | Lulus Uji Live (4 Engine E2E) |
| BR-03 (Auto-Classify 24 Kelas + Fixed-Structure) | `FS-03, BL-03` | Lulus Uji Live (24 Kelas) |
| BR-04 (Deteksi Visual & Anomali Karakter) | `FS-04, BL-04, BL-05` | Lulus Uji Live |
| BR-05 (Single, Batch, Auto-Split & Async) | `FS-02, FS-12` | Lulus Uji Live |
| BR-06 (Verifikasi Highlight-Sync) | `FS-04` | Lulus Uji Live |
| BR-07 (Continuous Self-Learning) | `FS-08` | Lulus Uji Live (256 Rules, 38 Templates) |
| BR-08 (Export Multi-Format + PII Masking) | `FS-05, BL-06` | Lulus Uji Live (JSON/XLSX/TXT/PDF) |
| BR-09 (Integrasi API, Webhook, Hotfolder, IMAP) | `FS-10, Bab 8` | Lulus Uji Live (53/53 API PASS) |
| BR-10 (Admin CMS, Audit & ISO Report) | `FS-07, FS-09` | Lulus Uji Live |
| BR-11 (3-Tier Microservices & Scaling) | `FS-11, FS-12` | Lulus Uji Live (`/lb/*` Verified) |
| BR-12 (Offline Help Center F1) | `FS-06` | Lulus Uji Live |

### Lembar Pengesahan (Sign-Off)

| Peran | Nama Lengkap | Tanggal | Tanda Tangan |
| :--- | :--- | :--- | :--- |
| **System Analyst / Solution Architect** | _______________________ | ____/____/2026 | _______________ |
| **Lead Developer / Engineering Manager** | _______________________ | ____/____/2026 | _______________ |
| **Business Owner / Product Owner** | _______________________ | ____/____/2026 | _______________ |
| **Lead QA / Security Reviewer** | _______________________ | ____/____/2026 | _______________ |
