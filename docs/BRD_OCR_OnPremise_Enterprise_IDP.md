# BUSINESS REQUIREMENTS DOCUMENT (BRD)
## Sistem OCR On-Premise Enterprise Intelligent Document Processing (IDP)

| Atribut Dokumen | Keterangan |
| :--- | :--- |
| **ID Dokumen** | `BRD-OCR-IDP-2026-001` |
| **Versi** | `1.0 (Final Baseline)` |
| **Tanggal** | `19 Desember 2026` |
| **Klasifikasi** | `CONFIDENTIAL — INTERNAL ENTERPRISE` |
| **Status** | `Siap Review & Persetujuan (Sign-Off)` |

---

## 1. Ringkasan Eksekutif (Executive Summary)

Dokumen **Business Requirements Document (BRD)** ini mendefinisikan kebutuhan bisnis, sasaran strategis, ruang lingkup, alur proses (*As-Is* vs *To-Be*), kebutuhan fungsional, kebutuhan non-fungsional, serta kriteria penerimaan untuk pengembangan dan implementasi **Sistem OCR On-Premise Enterprise Intelligent Document Processing (IDP)**.

Sistem ini dirancang untuk mengotomatisasi pembacaan, klasifikasi, ekstraksi metadata terstruktur, verifikasi, dan integrasi berbagai dokumen bisnis serta dokumen identitas Indonesia secara **100% On-Premise (Air-Gapped / Offline)** pada infrastruktur internal perusahaan tanpa mengirimkan data sensitif ke layanan cloud publik.

---

## 2. Latar Belakang Bisnis & Permasalahan

Organisasi memproses ratusan hingga ribuan dokumen setiap hari (KTP, NPWP, KK, Paspor, Invoice, Faktur Pajak, Surat Jalan, Rekening Koran, Kontrak/PKS, Struk Belanja, Slip Gaji, hingga dokumen medis). Proses input data secara manual menimbulkan beberapa kendala utama:

1. **Waktu Pemrosesan Lambat & Biaya Operasional Tinggi:** Entri data manual membutuhkan waktu 3–10 menit per dokumen dan menyita jam kerja staf operasional.
2. **Tingkat Human Error Tinggi:** Kesalahan ketik pada angka krusial (NIK 16 digit, NPWP, nominal tagihan, tanggal jatuh tempo) berdampak pada rekonsiliasi keuangan dan validitas data nasabah/vendor.
3. **Risiko Kepatuhan & Keamanan Data (UU PDP):** Penggunaan layanan OCR berbasis cloud publik berisiko melanggar kebijakan keamanan informasi internal dan UU Pelindungan Data Pribadi (UU PDP) karena data identitas dikirim keluar jaringan perusahaan.
4. **Kesulitan Integrasi & Pencarian Arsip:** Dokumen hasil scan berbentuk gambar/PDF statis tidak dapat dicari teksnya dan sulit diintegrasikan langsung ke ERP, DMS, atau Core System.

---

## 3. Tujuan Proyek & Target KPI Bisnis

| No | Tujuan Bisnis | Indikator Kinerja Utama (KPI) | Target |
| :---: | :--- | :--- | :--- |
| 1 | Mempercepat digitalisasi & input data | Pengurangan waktu proses entri data per dokumen | **>= 70% lebih cepat** dibanding input manual |
| 2 | Meningkatkan akurasi data terstruktur | Tingkat akurasi ekstraksi field kunci (dokumen standar) | **>= 90–95%** (dengan Human-in-the-Loop & Self-Learning) |
| 3 | Menjamin kedaulatan & privasi data | Ketergantungan internet / pengiriman data ke cloud publik | **0% (100% On-Premise & Enkripsi AES-256-GCM)** |
| 4 | Mendukung pertumbuhan volume dokumen | Kemampuan pemrosesan paralel (Multi-Node Scaling) | **Skalabel horizontal (3+ OCR Engine Node)** |
| 5 | Mempermudah integrasi sistem internal | Ketersediaan REST API, Export & otomasi ingestion | **100% API Lulus Uji (53/53 Endpoint Verified)** |

---

## 4. Analisis Proses Bisnis (As-Is vs To-Be)

| Aspek Proses | Kondisi Saat Ini (*As-Is*) | Kondisi Target (*To-Be*) |
| :--- | :--- | :--- |
| **Penerimaan Dokumen** | File scan/foto dikumpulkan manual lewat email/folder tanpa standar. | Unggah via Web Portal (Single/Batch), Hotfolder otomatis, Email IMAP, atau REST API. |
| **Klasifikasi Dokumen** | Staf memilah jenis dokumen satu per satu secara manual. | **Auto-Classification** otomatis mengenali 24 kelas dokumen Indonesia + Auto-Split PDF Bundel. |
| **Ekstraksi Data** | Staf mengetik ulang seluruh field ke Excel/ERP secara manual. | **Hybrid 3-Way OCR + Local LLM + Fixed-Structure Engine** mengekstrak field otomatis dalam hitungan detik. |
| **Validasi & Koreksi** | Pemeriksaan ulang manual rentan terlewat (tidak ada penanda error). | **Highlight-Sync UI** + **Peringatan Anomali Karakter** otomatis menandai field mencurigakan. |
| **Pembelajaran Sistem** | Kesalahan berulang tetap harus dikoreksi manual terus-menerus. | **Continuous Self-Learning** menyimpan koreksi ke Template Layout & Learning Center. |
| **Keamanan & Ekspor** | File gambar tersimpan polos (*plaintext*); ekspor manual ke Excel. | Preview terenkripsi **AES-256-GCM**, ekspor 1-klik (JSON/XLSX/TXT/PDF) + **Sensor PII (UU PDP)**. |

---

## 5. Pemangku Kepentingan & Matriks Akses (Stakeholders & RBAC)

| Peran (Role) | Tanggung Jawab Utama | Hak Akses Sistem |
| :--- | :--- | :--- |
| **Business Owner / Manajemen** | Menetapkan prioritas dokumen, memantau KPI produktivitas & kepatuhan. | Dashboard Analitik, Laporan Kepatuhan ISO, Ringkasan Ekspor. |
| **Operator / Verifikator (End User)** | Mengunggah dokumen (Single/Batch), memeriksa hasil OCR, memperbaiki anomali, dan mengekspor hasil. | Portal User (`/user`), Verifikasi, Riwayat Dokumen, Export (JSON/XLSX/TXT/PDF), Help Center. |
| **Admin CMS / Data Steward** | Mengelola kelas dokumen, template layout, aturan Learning Center, kamus kosakata, user, dan API Key. | Portal Admin CMS (`/admin`), Manajemen User/RBAC, Audit Logs, Konfigurasi Engine & Integrasi. |
| **Tim IT Infrastruktur / DevOps** | Mengelola server, PostgreSQL, 3-Tier Microservices, Load Balancer, backup, dan monitoring kesehatan node. | 3-Tier Control Plane (`/lb/dashboard`), Deployment Windows/Linux/Docker, Backup & Recovery. |
| **Sistem Eksternal (ERP / DMS / RPA)** | Mengirim dokumen dan menarik hasil ekstraksi secara otomatis mesin-ke-mesin. | REST API (`/api/ocr`, `/api/ocr/async`, `/api/batches`) via JWT/API Key & Webhook. |

---

## 6. Ruang Lingkup Proyek (Scope)

### 6.1. Dalam Ruang Lingkup (*In-Scope*)
- Portal Web Pengguna (Login, Single Upload, Batch Upload, Auto-Split PDF Bundel, Verifikasi Highlight-Sync, Export Multi-Format + PII Masking, Offline Help Center).
- Portal Admin CMS (Dashboard KPI, Antrean Verifikasi, Manajemen 24+ Kelas Dokumen, Template Layout, Learning Center, Kamus Kosakata Indonesia, Manajemen User & API Key, Audit Trail, Laporan ISO Compliance, Pengaturan Hotfolder/IMAP/Webhook/LDAP).
- Engine OCR 100% On-Premise: **Hybrid 3-Way** (PaddleOCR + Tesseract 5.5 + Smart DocTR Rescue), Surya OCR, Local Offline LLM (Ollama `qwen2.5:1.5b`), serta dukungan opsional Gemini Vision AI.
- Arsitektur 3-Tier Microservices (Frontend Server, Backend Core API & CMS, Multi-Node OCR Engine Service) dilengkapi Load Balancer & 3-Tier Control Plane (`/lb/dashboard`).
- Penyimpanan terstruktur di PostgreSQL (`OCR_Onpremises_db`) dan enkripsi preview AES-256-GCM.

### 6.2. Di Luar Ruang Lingkup (*Out-of-Scope*)
- Pengadaan perangkat keras fisik (server, scanner fisik, perangkat jaringan) di luar rekomendasi spesifikasi (*sizing*).
- Modifikasi kode internal aplikasi pihak ketiga milik perusahaan (ERP/Core Banking/SAP) — sistem menyediakan REST API standar, Swagger/OpenAPI, dan Webhook untuk dikonsumsi tim integrasi.
- Layanan penyimpanan arsip jangka panjang (*cold archive storage*) berskala petabyte di luar penyimpanan lokal/NAS yang disediakan perusahaan.

---

## 7. Kebutuhan Bisnis Fungsional (Business Requirements)

| ID | Prioritas | Nama Kebutuhan | Deskripsi Kebutuhan Bisnis | Kriteria Keberhasilan |
| :---: | :---: | :--- | :--- | :--- |
| **BR-01** | Must-Have | **Autentikasi Terpusat & Kontrol Akses (RBAC / LDAP)** | Sistem wajib menyediakan halaman login khusus sebelum pengguna mengakses Portal User maupun Admin CMS, dengan pembagian peran (Admin, Verifikator/Operator, Viewer), dukungan API Key untuk integrasi sistem, serta opsi integrasi direktori perusahaan (LDAP / Active Directory). | Tidak ada akses tanpa otorisasi; sesi JWT berjalan aman; hak akses Admin CMS terpisah dari Portal User. |
| **BR-02** | Must-Have | **Multi-Engine OCR 100% On-Premise (Air-Gapped)** | Sistem wajib mampu memproses ekstraksi teks dan dokumen secara 100% lokal tanpa ketergantungan internet melalui engine Hybrid 3-Way (PaddleOCR + Tesseract 5.5 + Smart DocTR Rescue), opsi Surya OCR, dan Local Offline LLM (Ollama qwen2.5:1.5b) untuk penyempurnaan ekstraksi. Opsi Cloud (Gemini Vision AI) bersifat opsional dan dapat dinonaktifkan sepenuhnya. | Seluruh proses OCR berjalan penuh di server internal (CPU-only) dengan tingkat akurasi tinggi tanpa kebocoran data ke internet. |
| **BR-03** | Must-Have | **Auto-Klasifikasi & Ekstraksi Terstruktur 24 Kelas Dokumen Indonesia** | Sistem wajib mengenali jenis dokumen secara otomatis (Auto-Detect) dan mengekstrak field metadata terstruktur untuk 24 kelas dokumen standar Indonesia, dilengkapi Fixed-Structure Positional Slot Engine untuk dokumen berformat baku (KTP/e-KTP, NPWP, KK, SIM, BPJS/KIS, STNK, Paspor) agar tetap akurat meski label/anchor buram atau typo. | Klasifikasi otomatis tepat dan field kunci (NIK, NPWP, No. KK, No. Invoice, Total, dll.) terisi akurat. |
| **BR-04** | Must-Have | **Deteksi Elemen Visual & Validasi Anomali Karakter** | Sistem wajib mendeteksi keberadaan tanda tangan (TTD), materai, dan QR Code/Barcode, menilai kualitas tangkapan gambar (Tajam/Cukup/Buram), serta menampilkan peringatan otomatis (Universal Field Character Anomaly Detector) jika ditemukan anomali karakter (misal huruf pada angka atau angka/simbol pada nama). | Pengguna mendapat peringatan visual instan pada field mencurigakan sebelum data disetujui. |
| **BR-05** | Must-Have | **Pemrosesan Single, Batch, Auto-Split PDF Bundel & Async Queue** | Sistem wajib mendukung unggah dokumen tunggal (Single File), banyak file sekaligus (Batch Upload hingga ratusan halaman), pemisahan otomatis PDF bundel multi-dokumen (Auto-Split PDF), serta pemrosesan antrean latar belakang (Async Job Queue) untuk beban kerja tinggi. | Batch multi-file dan PDF bundel diproses tanpa timeout dan status progres dapat dipantau secara real-time. |
| **BR-06** | Must-Have | **Verifikasi Interaktif (Human-in-the-Loop) & Highlight-Sync** | Sistem wajib menyediakan antarmuka side-by-side (Preview Dokumen di kiri, Form Metadata di kanan) dengan fitur zoom/rotate/crop dan Highlight-Sync (klik field langsung menyorot koordinat lokasi teks di dokumen) untuk mempercepat verifikasi manual. | Waktu verifikasi per dokumen turun drastis karena verifikator dapat langsung memvalidasi sumber teks di gambar. |
| **BR-07** | Must-Have | **Continuous Self-Learning (Learning Center, Template & Kamus)** | Setiap koreksi verifikator wajib dapat disimpan untuk melatih kecerdasan sistem secara mandiri melalui Template Layout (38+ template), Learning Center (256+ aturan pembelajaran tervalidasi tanpa konflik), dan Kamus Kosakata Indonesia (650+ entri wilayah/instansi/istilah). | Akurasi ekstraksi terus meningkat seiring pemakaian tanpa perlu pemrograman ulang kode inti. |
| **BR-08** | Must-Have | **Ekspor Multi-Format & Perlindungan Data Pribadi (PII Masking UU PDP)** | Sistem wajib menyediakan ekspor hasil ekstraksi ke format JSON, Excel (.xlsx), Teks (.txt), dan Searchable PDF, dilengkapi fitur Sensor PII (masking NIK, NPWP, alamat, nomor telepon, rekening) sesuai kepatuhan UU PDP Indonesia. | Seluruh format ekspor berfungsi normal baik dengan maupun tanpa sensor PII. |
| **BR-09** | Should-Have | **Integrasi Enterprise Otomatis (API, Webhook, Hotfolder, IMAP)** | Sistem wajib menyediakan REST API terdokumentasi (OpenAPI 3.1 / Swagger UI & Postman Collection), notifikasi Webhook real-time, pemantauan folder otomatis (Hotfolder Watcher), serta penarikan lampiran email otomatis (Email IMAP Ingestion) untuk integrasi ke ERP/DMS/Core System. | Sistem eksternal dapat mengirim dokumen dan menerima hasil JSON terstruktur secara otomatis end-to-end. |
| **BR-10** | Must-Have | **Admin CMS, Dashboard Analitik, Audit Trail & Laporan Kepatuhan ISO** | Sistem wajib memiliki portal Admin CMS terpisah untuk manajemen kelas dokumen, pengguna, penyimpanan, antrean verifikasi, dashboard KPI tren harian, pencatatan log audit aktivitas (Audit Trail), serta generator laporan kesiapan kepatuhan ISO 27001 / UU PDP. | Seluruh aktivitas pengguna tercatat lengkap dan laporan manajemen/audit dapat diunduh kapan saja. |
| **BR-11** | Must-Have | **Arsitektur 3-Tier Microservices, Load Balancing & Horizontal Scaling** | Sistem wajib dapat dijalankan baik sebagai instalasi tunggal maupun arsitektur terpisah 3-Tier (Frontend Server, Backend Core API & CMS, dan multi-node OCR Engine Service 3+ node) dengan Load Balancer & 3-Tier Control Plane terpadu untuk menghadapi lonjakan dokumen simultan. | Ketika banyak user mengunggah dokumen bersamaan, beban terbagi merata antar node OCR tanpa downtime. |
| **BR-12** | Should-Have | **Pusat Bantuan Interaktif Offline (Help Center) & Kemudahan Operasi** | Sistem wajib menyediakan panduan bantuan terintegrasi langsung di aplikasi (tombol Bantuan / tombol pintas F1) yang berjalan 100% offline lengkap dengan diagram alur dan panduan fitur, serta dukungan auto-start layanan saat server menyala. | Pengguna baru dapat mempelajari cara pakai secara mandiri tanpa bergantung pada tim IT atau koneksi internet. |

---

## 8. Katalog 24 Kelas Dokumen Terstruktur

| No | Kode Kelas | Nama Dokumen | Jml Field | Ringkasan Metadata Utama |
| :---: | :--- | :--- | :---: | :--- |
| 1 | `general` | **Umum / PDF** | Dinamis | Dokumen scan teks umum & PDF multi-halaman |
| 2 | `ktp` | **KTP / e-KTP** | Dinamis | Kartu Tanda Penduduk Elektronik Indonesia (lengkap seluruh field) |
| 3 | `invoice` | **Invoice / Tagihan** | Dinamis | Invoice vendor, tagihan penjualan & struk lengkap (DPP, PPN, PPh, Bank) |
| 4 | `table` | **Tabel** | Dinamis | Dokumen berbentuk tabel baris & kolom |
| 5 | `handwriting` | **Tulisan Tangan** | Dinamis | Catatan atau formulir tulisan tangan |
| 6 | `npwp` | **NPWP** | Dinamis | Nomor Pokok Wajib Pajak — Direktorat Jenderal Pajak (15 & 16 digit) |
| 7 | `surat_jalan` | **Surat Jalan / DO** | Dinamis | Delivery Order & Surat Jalan pengiriman barang |
| 8 | `kk` | **Kartu Keluarga (KK)** | Dinamis | Kartu Keluarga Dukcapil (Kepala Keluarga, Alamat & Anggota Keluarga) |
| 9 | `paspor` | **Paspor** | Dinamis | Paspor Republik Indonesia & Internasional (termasuk MRZ TD3) |
| 10 | `kwitansi` | **Kwitansi** | Dinamis | Kwitansi / Tanda Terima Pembayaran resmi (Nomor, Pembayar, Terbilang, Nominal) |
| 11 | `faktur_pajak` | **Faktur Pajak** | Dinamis | Faktur Pajak / e-Faktur DJP (Kode Seri, PKP Penjual, Pembeli, DPP, PPN, PPnBM) |
| 12 | `kontrak` | **Kontrak / Perjanjian** | Dinamis | Dokumen tidak terstruktur: PKS, MoU, Kontrak Kerja, Addendum, Berita Acara |
| 13 | `surat_resmi` | **Surat Resmi / Memo** | Dinamis | Dokumen tidak terstruktur: Surat Resmi, Surat Edaran, Undangan, Memo Internal |
| 14 | `sim` | **SIM (Surat Izin Mengemudi)** | Dinamis | Surat Izin Mengemudi Kepolisian RI (SIM A / B / C / Internasional) |
| 15 | `akta` | **Akta (Notaris / Kelahiran / Pendirian)** | Dinamis | Akta Kelahiran, Akta Nikah, Akta Pendirian PT/CV, dan Akta Notaris |
| 16 | `struk_belanja` | **Struk Belanja / POS / EDC** | Dinamis | Struk kasir minimarket, restoran, SPBU, dan struk mesin EDC |
| 17 | `bond` | **Bond / Bank Garansi / Obligasi** | Dinamis | Surety Bond, Bid Bond, Performance Bond, Bank Garansi, dan Obligasi |
| 18 | `rekening_koran` | **Rekening Koran / Mutasi Bank** | Dinamis | Laporan Mutasi Rekening Koran Bank (BCA, Mandiri, BNI, BRI, dll) |
| 19 | `resep_obat` | **Resep Obat / Medis** | Dinamis | Resep Dokter, Copy Resep Apotek, dan Instruksi Dosis Obat |
| 20 | `hasil_lab` | **Hasil Laboratorium Medis** | Dinamis | Hasil Tes Darah, Patologi Klinik, Radiologi, dan Medical Check-Up |
| 21 | `manual_teknis` | **Manual Teknis / SOP / Datasheet** | Dinamis | Buku Panduan Teknis, SOP Operasional, Datasheet Mesin & Spesifikasi |
| 22 | `stnk` | **STNK / Pajak Kendaraan** | Dinamis | Surat Tanda Nomor Kendaraan Bermotor & SKPD Pajak Kendaraan |
| 23 | `slip_gaji` | **Slip Gaji Karyawan** | Dinamis | Slip Gaji Bulanan Karyawan (Penghasilan, Potongan, PPh 21, Take Home Pay) |
| 24 | `kartu_indonesia_sehat` | **Kartu Indonesia Sehat** | Dinamis | - |

---

## 9. Kebutuhan Non-Fungsional (Non-Functional Requirements)

| ID | Kategori | Spesifikasi Kebutuhan Non-Fungsional |
| :---: | :--- | :--- |
| **NFR-01** | **Keamanan & Enkripsi Data** | Seluruh file gambar preview di penyimpanan disk wajib dienkripsi menggunakan AES-256-GCM (Encryption at Rest). Akses API dilindungi JWT/API Key, dan halaman Control Plane dilindungi HTTP Basic Auth. |
| **NFR-02** | **Kepatuhan Privasi (UU PDP & ISO 27001)** | Mendukung fitur sensor data pribadi (PII Masking) pada tampilan & ekspor, Audit Log lengkap (siapa, kapan, aksi apa), serta laporan kesiapan kepatuhan ISO otomatis. |
| **NFR-03** | **100% Air-Gapped / Offline Operation** | Tidak ada aset UI (CSS/JS/Font/Icon), model AI (PaddleOCR, Tesseract, DocTR, Surya, Ollama), maupun dokumentasi Swagger yang bergantung pada CDN atau internet publik. |
| **NFR-04** | **Performa & Skalabilitas** | Mendukung pemrosesan paralel lintas node OCR Engine (rekomendasi produksi: 1 Frontend + 1 Backend + 3 Node OCR Hybrid). Timeout batch hingga 30 menit (1800 detik) untuk dokumen tebal. |
| **NFR-05** | **Reliabilitas & Ketersediaan** | Dilengkapi health-check otomatis pada Load Balancer, failover antar node OCR worker, serta skrip Auto-Start saat server restart. |
| **NFR-06** | **Portabilitas & Deployment** | Dapat di-deploy di lingkungan Windows Server maupun Linux (Native Service maupun Docker Compose Multi-Node) dengan pemisahan penyimpanan data di drive khusus (Drive D / dedicated volume). |

---

## 10. Analisis Risiko & Strategi Mitigasi

| ID | Risiko Bisnis / Teknis | Tingkat | Strategi Mitigasi |
| :---: | :--- | :---: | :--- |
| **R-01** | Kualitas dokumen scan/foto buram, miring, atau kertas struk dot-matrix/thermal pudar. | **Tinggi** | Disediakan preprocessing otomatis (deskew, dot-matrix ink restorer), Hybrid 3-Way OCR (PaddleOCR + Tesseract + DocTR Rescue), serta deteksi anomali karakter untuk verifikasi. |
| **R-02** | Lonjakan unggahan dokumen secara bersamaan (misal 10+ user mengunggah batch bersamaan). | **Tinggi** | Implementasi arsitektur 3-Tier dengan 3+ Node OCR Engine di belakang Load Balancer serta dukungan Async Job Queue (POST /api/ocr/async). |
| **R-03** | Kebocoran data sensitif (KTP, NPWP, Slip Gaji, Rekening Koran) ke pihak ketiga. | **Kritis** | Operasional 100% On-Premise/Air-Gapped, enkripsi AES-256-GCM pada repositori preview, RBAC ketat, dan fitur Sensor PII (UU PDP). |
| **R-04** | Variasi format dokumen baru yang belum pernah ditemui sebelumnya. | **Sedang** | Penggunaan Learning Center, Template Layout dinamis, Admin Class Builder (tambah kelas baru tanpa coding), dan Fixed-Structure Positional Engine. |

---

## 11. Kriteria Penerimaan Bisnis (Acceptance Criteria / Go-Live Readiness)

1. Seluruh kebutuhan bisnis berstatus **Must-Have (`BR-01` s/d `BR-11`)** telah diimplementasikan dan lulus uji fungsional (UAT) oleh perwakilan pengguna.
2. Seluruh endpoint API utama lulus pengujian integrasi (**53/53 Endpoint — 100% PASS** sesuai dokumen *Dokumentasi Testing API*).
3. Pengujian keamanan memastikan seluruh file preview di repositori terenkripsi **AES-256-GCM** dan tidak ada panggilan ke layanan internet eksternal pada mode On-Premise.
4. Dokumen pendukung serah terima lengkap (BRD, Dokumentasi API & Testing, Panduan Arsitektur 3-Tier Microservices, Panduan Implementasi Server Klien, dan Matriks Kepatuhan ISO).

---

## 12. Lembar Pengesahan (Sign-Off & Approval)

| Peran | Nama | Jabatan | Tanggal | Tanda Tangan |
| :--- | :--- | :--- | :--- | :--- |
| **Project Sponsor / Business Owner** | _______________________ | _______________________ | ____/____/2026 | _______________ |
| **Head of IT / Enterprise Architect** | _______________________ | _______________________ | ____/____/2026 | _______________ |
| **Project Manager / Product Owner** | _______________________ | _______________________ | ____/____/2026 | _______________ |
| **Lead QA / Security Officer** | _______________________ | _______________________ | ____/____/2026 | _______________ |
