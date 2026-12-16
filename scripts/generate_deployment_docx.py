"""Generate a professional corporate Word (.docx) Implementation Guide for OCR On-Premise."""

from __future__ import annotations

from pathlib import Path
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Inches, Pt, RGBColor

OUT_PATH = Path(__file__).resolve().parent.parent / "docs" / "Panduan_Implementasi_OCR_OnPremise_Server_Klien.docx"

NAVY = RGBColor(0x1E, 0x29, 0x3B)
INDIGO = RGBColor(0x43, 0x38, 0xCA)
SLATE = RGBColor(0x47, 0x55, 0x69)
DARK = RGBColor(0x0F, 0x17, 0x2A)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)


def set_cell_shading(cell, fill_hex: str) -> None:
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def set_cell_margins(cell, top=80, bottom=80, left=120, right=120) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for m, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{m}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tcMar.append(node)
    tcPr.append(tcMar)


def set_table_borders(table, color="CBD5E1") -> None:
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'  <w:top w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        f'  <w:left w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        f'  <w:bottom w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        f'  <w:right w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        f'  <w:insideH w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        f'  <w:insideV w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        f"</w:tblBorders>"
    )
    tblPr.append(borders)


def add_section_heading(doc: Document, num: str, title: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.keep_with_next = True
    pPr = p._p.get_or_add_pPr()
    pBdr = parse_xml(f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="10" w:space="4" w:color="4F46E5"/></w:pBdr>')
    pPr.append(pBdr)
    r_num = p.add_run(f"{num}  ")
    r_num.bold = True
    r_num.font.size = Pt(13.5)
    r_num.font.color.rgb = INDIGO
    r_tit = p.add_run(title)
    r_tit.bold = True
    r_tit.font.size = Pt(13.5)
    r_tit.font.color.rgb = NAVY


def add_sub_heading(doc: Document, title: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(title)
    r.bold = True
    r.font.size = Pt(11)
    r.font.color.rgb = INDIGO


def add_body(doc: Document, text: str, bold_prefix: str = "") -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(1)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.15
    if bold_prefix:
        rb = p.add_run(bold_prefix)
        rb.bold = True
        rb.font.size = Pt(10)
        rb.font.color.rgb = DARK
    r = p.add_run(text)
    r.font.size = Pt(10)
    r.font.color.rgb = DARK


def add_bullet(doc: Document, bold_prefix: str, text: str) -> None:
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_before = Pt(1)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.line_spacing = 1.15
    if bold_prefix:
        rb = p.add_run(bold_prefix)
        rb.bold = True
        rb.font.size = Pt(10)
        rb.font.color.rgb = DARK
    r = p.add_run(text)
    r.font.size = Pt(10)
    r.font.color.rgb = DARK


def add_code_block(doc: Document, code: str) -> None:
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = tbl.cell(0, 0)
    set_cell_shading(cell, "F1F5F9")
    set_cell_margins(cell, top=100, bottom=100, left=160, right=140)
    tcPr = cell._tc.get_or_add_tcPr()
    tcPr.append(
        parse_xml(
            f'<w:tcBorders {nsdecls("w")}>'
            f'  <w:top w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
            f'  <w:left w:val="single" w:sz="18" w:space="0" w:color="4F46E5"/>'
            f'  <w:bottom w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
            f'  <w:right w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
            f"</w:tcBorders>"
        )
    )
    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.08
    r = p.add_run(code.strip())
    r.font.name = "Consolas"
    r.font.size = Pt(8.8)
    r.font.color.rgb = NAVY
    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(4)


def add_callout(doc: Document, title: str, body: str, bg_hex: str = "EEF2FF", bar_hex: str = "4F46E5") -> None:
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = tbl.cell(0, 0)
    set_cell_shading(cell, bg_hex)
    set_cell_margins(cell, top=90, bottom=90, left=150, right=140)
    tcPr = cell._tc.get_or_add_tcPr()
    tcPr.append(
        parse_xml(
            f'<w:tcBorders {nsdecls("w")}>'
            f'  <w:top w:val="none"/>'
            f'  <w:left w:val="single" w:sz="24" w:space="0" w:color="{bar_hex}"/>'
            f'  <w:bottom w:val="none"/>'
            f'  <w:right w:val="none"/>'
            f"</w:tcBorders>"
        )
    )
    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(2)
    rt = p.add_run(title + "\n")
    rt.bold = True
    rt.font.size = Pt(9.8)
    rt.font.color.rgb = NAVY
    rb = p.add_run(body)
    rb.font.size = Pt(9.5)
    rb.font.color.rgb = DARK
    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(4)


def add_styled_table(doc: Document, headers: list[str], rows: list[list[str]], col_widths_cm: list[float] | None = None) -> None:
    tbl = doc.add_table(rows=len(rows) + 1, cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_borders(tbl)

    # Header
    hdr_row = tbl.rows[0]
    for ci, h in enumerate(headers):
        cell = hdr_row.cells[ci]
        set_cell_shading(cell, "1E293B")
        set_cell_margins(cell, top=90, bottom=90, left=110, right=110)
        p = cell.paragraphs[0]
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run(h)
        r.bold = True
        r.font.size = Pt(9.2)
        r.font.color.rgb = WHITE

    # Body rows
    for ri, row_data in enumerate(rows):
        row = tbl.rows[ri + 1]
        bg = "F8FAFC" if ri % 2 == 1 else "FFFFFF"
        for ci, val in enumerate(row_data):
            cell = row.cells[ci]
            set_cell_shading(cell, bg)
            set_cell_margins(cell, top=75, bottom=75, left=110, right=110)
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.12
            r = p.add_run(val)
            r.font.size = Pt(9.2)
            r.font.color.rgb = DARK
            if ci == 0:
                r.bold = True

    if col_widths_cm:
        for row in tbl.rows:
            for ci, w in enumerate(col_widths_cm):
                row.cells[ci].width = Cm(w)

    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(4)


def build_doc() -> None:
    doc = Document()

    # Page margins (A4)
    for sec in doc.sections:
        sec.page_width = Cm(21.0)
        sec.page_height = Cm(29.7)
        sec.top_margin = Cm(1.8)
        sec.bottom_margin = Cm(1.8)
        sec.left_margin = Cm(2.0)
        sec.right_margin = Cm(2.0)
        # Footer
        footer = sec.footer
        fp = footer.paragraphs[0]
        fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        fr = fp.add_run("Panduan Implementasi OCR On-Premise Enterprise IDP (100% Offline / Air-Gapped)")
        fr.font.size = Pt(8)
        fr.font.color.rgb = SLATE

    # Default font
    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Calibri"
    normal_style.font.size = Pt(10)

    # ==================== COVER BANNER ====================
    banner = doc.add_table(rows=1, cols=1)
    banner.alignment = WD_TABLE_ALIGNMENT.CENTER
    bcell = banner.cell(0, 0)
    set_cell_shading(bcell, "1E293B")
    set_cell_margins(bcell, top=220, bottom=220, left=220, right=220)
    bp = bcell.paragraphs[0]
    bp.paragraph_format.space_before = Pt(0)
    bp.paragraph_format.space_after = Pt(4)
    r_tag = bp.add_run("DOKUMEN STANDAR OPERASIONAL DEPLOYMENT (SOP)\n")
    r_tag.bold = True
    r_tag.font.size = Pt(9)
    r_tag.font.color.rgb = RGBColor(0xA5, 0xB4, 0xFC)

    r_title = bp.add_run("Panduan Implementasi OCR On-Premise\nEnterprise IDP di Server Klien\n")
    r_title.bold = True
    r_title.font.size = Pt(20)
    r_title.font.color.rgb = WHITE

    r_sub = bp.add_run(
        "100% Offline / Air-Gapped • CPU-Only • 23 Class Dokumen Indonesia • "
        "Workflow & Export Dinamis • Multi-Node Load Balancer"
    )
    r_sub.font.size = Pt(10)
    r_sub.font.color.rgb = RGBColor(0xE2, 0xE8, 0xF0)

    sp0 = doc.add_paragraph()
    sp0.paragraph_format.space_after = Pt(6)

    add_styled_table(
        doc,
        ["Informasi Dokumen", "Detail"],
        [
            ["Nama Solusi", "OCR On-Premise Enterprise IDP + Admin CMS + Cluster Load Balancer"],
            ["Versi Aplikasi", "v2.0 Enterprise (PaddleOCR PP-OCRv6 ONNX + Tesseract 5.x + Local LLM Optional)"],
            ["Mode Operasi", "100% On-Premise & Offline (Air-Gapped, tanpa koneksi internet / cloud)"],
            ["Target Server", "Linux Server (Ubuntu/Debian/RHEL), Windows Server 2019/2022, atau Docker"],
            ["Tujuan Dokumen", "Panduan teknis instalasi, konfigurasi jaringan/keamanan, kalibrasi, hingga UAT Go-Live di klien"],
        ],
        [5.2, 11.8],
    )

    # ==================== SECTION 1 ====================
    add_section_heading(doc, "1.", "Ringkasan Sistem & Nilai Keunggulan On-Premise")
    add_body(
        doc,
        "Aplikasi OCR On-Premise Enterprise IDP dirancang untuk mengekstrak teks, tabel line-item, tanda tangan, "
        "materai, QR Code, dan metadata terstruktur dari 23+ jenis dokumen bisnis Indonesia (KTP, KK, NPWP, SIM, "
        "Paspor, Invoice, Faktur Pajak, Kwitansi, Surat Jalan, STNK, Slip Gaji, Rekening Koran, Kontrak, Akta, dll.) "
        "secara 100% lokal di server milik klien tanpa mengirimkan data keluar ke cloud.",
    )
    add_bullet(doc, "Kepatuhan UU PDP & Audit Keamanan: ", "Seluruh file scan, preview, database PostgreSQL, dan model AI berjalan 100% di jaringan internal klien.")
    add_bullet(doc, "Hemat Infrastruktur (CPU-Only + Skalabilitas Horizontal): ", "Tidak wajib GPU mahal; jika volume tinggi, cukup tambah Worker Node di belakang Load Balancer (teruji ~20 dok/menit pada 2 node CPU).")
    add_bullet(doc, "Mandiri Tanpa Coding di Admin CMS: ", "Admin klien dapat menambah Class baru, menyusun Workflow & Validasi dinamis, mengatur Export dinamis (XLSX/CSV/JSON/Searchable PDF), serta melatih koreksi lewat Learning Center.")

    # ==================== SECTION 2 ====================
    add_section_heading(doc, "2.", "Spesifikasi & Sizing Server Klien")
    add_body(doc, "Pilih spesifikasi server berdasarkan perkiraan volume dokumen harian klien:")
    add_styled_table(
        doc,
        ["Skala Klien", "Volume Harian", "Spesifikasi Minimum", "Arsitektur Disarankan"],
        [
            ["Starter / UKM", "< 200 dok/hari", "4 vCPU, 8 GB RAM, 50 GB SSD", "1 Server (App + PostgreSQL)"],
            ["Business / Finance", "200 – 1.000 dok/hari", "8 vCPU, 16 GB RAM, 100 GB SSD", "1 Server (App + PostgreSQL + Optional Ollama LLM)"],
            ["Enterprise Cluster", "1.000 – 5.000+ dok/hari", "1 Master (4 vCPU, 8 GB) + 2–4 Worker (8 vCPU, 16 GB)", "Multi-Node Load Balancer + Shared PostgreSQL"],
        ],
        [3.3, 3.2, 5.2, 5.3],
    )
    add_callout(
        doc,
        "Catatan Penting Penyimpanan (Storage)",
        "Selalu arahkan folder data (storage/previews, storage/tmp, storage/hotfolder, dan models/ollama) ke partisi data "
        "(seperti Drive D: di Windows atau /data di Linux) agar partisi sistem OS (Drive C: / root) tidak penuh. "
        "Penjaga Kuota Storage & DB bawaan otomatis mengompresi preview (~80 KB/dok) dan memangkas data lama sesuai retensi.",
    )

    # ==================== SECTION 3 ====================
    add_section_heading(doc, "3.", "Arsitektur Deployment (Single Server vs Cluster)")
    add_code_block(
        doc,
        "                 [ Browser User / ERP / Scanner Hot Folder ]\n"
        "                                     |\n"
        "                        HTTPS (443) via Nginx / Caddy\n"
        "                                     |\n"
        "                       [ Load Balancer (:8000) ]\n"
        "                       (Least-Connections + Auto-Failover)\n"
        "                           /                   \\\n"
        "            [ OCR Worker #1 (:8001) ]   [ OCR Worker #2 (:8001) ]\n"
        "            (PaddleOCR + Tesseract)     (PaddleOCR + Tesseract)\n"
        "                           \\                   /\n"
        "                      [ PostgreSQL Master (:5432) ]\n"
        "                    (User, Class, Workflow, Learning, Riwayat)",
    )
    add_body(
        doc,
        "Pada arsitektur Single Server, user mengakses langsung aplikasi di port 8000 (di balik Nginx HTTPS 443). "
        "Pada arsitektur Cluster, seluruh Worker Node berbagi satu database PostgreSQL terpusat sehingga login, "
        "workflow, template, dan hasil learning langsung sinkron di semua node.",
    )

    # ==================== SECTION 4 ====================
    add_section_heading(doc, "4.", "Metode A — Instalasi Docker Offline Bundle (Rekomendasi)")
    add_body(
        doc,
        "Metode tercepat (~10 menit di lokasi klien) dan 100% bebas ketergantungan internet. Cocok untuk Linux Server "
        "(Ubuntu/Debian/RHEL) maupun Windows Server yang sudah memiliki Docker Engine.",
    )
    add_sub_heading(doc, "Tahap 1 — Persiapan Paket Offline di Kantor Implementor (Ada Internet)")
    add_code_block(
        doc,
        "# 1. Build Docker image yang sudah memuat Python, PaddleOCR ONNX, dan Tesseract ind+eng\n"
        "docker build -t ocr-onpremise:v2 .\n\n"
        "# 2. Simpan image aplikasi + PostgreSQL ke 1 file .tar offline\n"
        "docker save ocr-onpremise:v2 postgres:16-alpine -o ocr_offline_bundle.tar",
    )
    add_sub_heading(doc, "Tahap 2 — Eksekusi di Server Klien (100% Offline / Air-Gapped)")
    add_code_block(
        doc,
        "# 1. Copy ocr_offline_bundle.tar, docker-compose.yml, dan .env ke server klien\n"
        "# 2. Muat image dari file .tar\n"
        "docker load -i ocr_offline_bundle.tar\n\n"
        "# 3. Sesuaikan password & path volume data di file .env, lalu jalankan\n"
        "docker compose up -d\n\n"
        "# 4. Verifikasi layanan aktif\n"
        "curl http://127.0.0.1:8000/api/health",
    )

    # ==================== SECTION 5 ====================
    add_section_heading(doc, "5.", "Metode B — Instalasi Native Windows / Linux Server (Tanpa Docker)")
    add_body(doc, "Gunakan metode ini jika kebijakan IT klien tidak mengizinkan Docker di server produksi.")
    add_sub_heading(doc, "Tahap 1 — Siapkan Wheelhouse Offline di Kantor Implementor")
    add_code_block(
        doc,
        "# Download seluruh paket Python ke folder wheelhouse/ (sesuaikan OS & versi Python target)\n"
        "pip download -r requirements.txt -d wheelhouse",
    )
    add_sub_heading(doc, "Tahap 2 — Instalasi di Server Klien (Windows Server)")
    add_bullet(doc, "Install Prasyarat Offline: ", "Install PostgreSQL 16+, Python 3.12–3.14, dan Tesseract OCR 5.x (letakkan folder proyek di Drive D:\\OCR_Onpremise).")
    add_bullet(doc, "Buat Virtualenv & Install Paket Offline: ", "Jalankan perintah berikut tanpa internet:")
    add_code_block(
        doc,
        'cd /d "D:\\OCR_Onpremise"\n'
        "python -m venv .venv\n"
        ".\\.venv\\Scripts\\pip.exe install --no-index --find-links=wheelhouse -r requirements.txt",
    )
    add_bullet(doc, "Konfigurasi File .env: ", "Salin .env.example menjadi .env, lalu ubah OCR_ONPREMISES_DB_URL, OCR_ONPREMISES_DB_USER, OCR_ONPREMISES_DB_PASS, dan OCR_ADMIN_PASSWORD.")
    add_bullet(doc, "Daftarkan sebagai Background Service: ", "Jalankan deploy\\install-windows-service.ps1 (Windows Service) atau salin deploy/ocr-onpremise.service ke /etc/systemd/system/ (Linux systemd) agar aplikasi otomatis menyala saat server restart.")

    # ==================== SECTION 6 ====================
    add_section_heading(doc, "6.", "Konfigurasi Multi-Node Cluster & Load Balancer")
    add_body(
        doc,
        "Jika klien membutuhkan kapasitas tinggi (2+ server/VM), gunakan folder loadbalancer/ terpisah tanpa mengubah aplikasi inti:",
    )
    add_bullet(doc, "Server Master (PostgreSQL + Worker #1 + Load Balancer): ", "Aktifkan listen_addresses = '*' di postgresql.conf, tambahkan subnet LAN (mis. host all all 192.168.20.0/24 scram-sha-256) di pg_hba.conf, lalu restart service PostgreSQL.")
    add_bullet(doc, "Buka Firewall Inbound TCP: ", "Buka port 5432, 8000, 8001 di Server Master dan port 8001 di tiap Server Worker:")
    add_code_block(
        doc,
        '# Windows Server Master (PowerShell Run as Administrator)\n'
        'netsh advfirewall firewall add rule name="OCR_Cluster_Master" dir=in action=allow protocol=TCP localport=5432,8000,8001 profile=any\n\n'
        '# Windows Server Worker (PowerShell Run as Administrator)\n'
        'netsh advfirewall firewall add rule name="OCR_Worker_8001" dir=in action=allow protocol=TCP localport=8001 profile=any',
    )
    add_bullet(doc, "Hubungkan Worker Node: ", "Set variabel OCR_ONPREMISES_DB_URL=jdbc:postgresql://<IP_MASTER>:5432/OCR_Onpremises_db pada start_laptop2_worker.bat, lalu daftarkan IP seluruh worker pada loadbalancer/workers.json.")
    add_bullet(doc, "Monitoring & Uji Beban: ", "Pantau status ONLINE tiap node di http://<IP_MASTER>:8000/lb/dashboard dan jalankan uji performa dengan loadbalancer/perf_test.py sebelum serah terima.")

    # ==================== SECTION 7 ====================
    add_section_heading(doc, "7.", "Keamanan, HTTPS Lokal, Backup & Penjagaan Storage")
    add_styled_table(
        doc,
        ["Aspek", "Standar Implementasi Produksi"],
        [
            ["Kredensial & Akses", "Wajib ganti password default Admin (OCR_ADMIN_PASSWORD) dan password PostgreSQL sebelum Go-Live."],
            ["Enkripsi HTTPS", "Pasang Nginx/Caddy Reverse Proxy di port 443 (https://ocr.perusahaan.local) agar trafik LAN terenkripsi dan Clipboard/Kamera browser berjalan normal."],
            ["Firewall Terbatas", "Batasi akses port 8000/443 hanya untuk subnet kantor/VPN klien; port 5432 (DB) hanya untuk IP Worker Node."],
            ["Penjaga Storage & DB", "Aktifkan Auto-Cleanup di Admin CMS → Pengaturan & Backup (Batas Storage MB, Batas Dokumen DB, Retensi Preview/Hot Folder/Audit Log)."],
            ["Backup Harian DB", "Jadwalkan pg_dump harian (Task Scheduler / cron) ke NAS atau disk terpisah + backup konfigurasi JSON dari Admin CMS."],
        ],
        [4.2, 12.8],
    )
    add_code_block(
        doc,
        "# Contoh perintah Backup Harian PostgreSQL (Task Scheduler / Cron)\n"
        'pg_dump -U postgres -h 127.0.0.1 -F c -f "D:\\Backup_OCR\\ocr_db_%DATE%.dump" OCR_Onpremises_db',
    )

    # ==================== SECTION 8 ====================
    add_section_heading(doc, "8.", "Checklist Konfigurasi CMS, Kalibrasi & Serah Terima (UAT)")
    add_body(doc, "Gunakan tabel checklist berikut saat hari implementasi dan pengujian User Acceptance Test (UAT) bersama tim klien:")
    add_styled_table(
        doc,
        ["No", "Tahap & Item Verifikasi", "PIC", "Status"],
        [
            ["1", "Server & Database PostgreSQL berjalan, endpoint /api/health berstatus OK & connected=True", "IT / Impl", "[  ]"],
            ["2", "Password default Admin & DB sudah diganti, HTTPS & Firewall internal aktif", "IT Klien", "[  ]"],
            ["3", "Akun User Operator & Admin Klien dibuat lengkap dengan matriks Permission", "Admin", "[  ]"],
            ["4", "Class & Metadata disesuaikan dengan jenis dokumen prioritas klien (Invoice/KTP/Faktur/dll.)", "Impl", "[  ]"],
            ["5", "Workflow Builder & Export Dinamis (Format, Nama File, Filter Kolom ERP) dikonfigurasi", "Impl", "[  ]"],
            ["6", "Uji 5–10 dokumen asli klien: akurasi OCR, Zonal Learning, validasi, & Export Excel/PDF lolos", "User / Impl", "[  ]"],
            ["7", "Hot Folder scanner & Webhook ERP (jika digunakan) teruji end-to-end", "IT / Impl", "[  ]"],
            ["8", "Penjaga Kuota Storage/DB aktif & jadwal Backup harian PostgreSQL terverifikasi", "IT Klien", "[  ]"],
            ["9", "Load Balancer (jika multi-node) menunjukkan seluruh Worker ONLINE & lolos perf_test", "Impl", "[  ]"],
            ["10", "Training singkat Operator & Admin selesai + Berita Acara UAT ditandatangani", "Semua", "[  ]"],
        ],
        [1.1, 11.4, 2.5, 2.0],
    )

    # Sign-off block
    sp_end = doc.add_paragraph()
    sp_end.paragraph_format.space_before = Pt(8)
    sign_tbl = doc.add_table(rows=2, cols=2)
    sign_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_borders(sign_tbl, color="CBD5E1")
    for ci, lbl in enumerate(["Disiapkan oleh (Implementor)", "Disetujui oleh (PIC IT / Klien)"]):
        c = sign_tbl.cell(0, ci)
        set_cell_shading(c, "F1F5F9")
        set_cell_margins(c, top=70, bottom=70, left=120, right=120)
        p = c.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(lbl)
        r.bold = True
        r.font.size = Pt(9.5)
        r.font.color.rgb = NAVY

        c2 = sign_tbl.cell(1, ci)
        set_cell_margins(c2, top=220, bottom=90, left=120, right=120)
        p2 = c2.paragraphs[0]
        p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r2 = p2.add_run("\n\n( ___________________________ )\nTanggal: ____ / ____ / 202__")
        r2.font.size = Pt(9)
        r2.font.color.rgb = SLATE

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(OUT_PATH))
    print(f"GENERATED_DOCX: {OUT_PATH} ({OUT_PATH.stat().st_size} bytes)")


if __name__ == "__main__":
    build_doc()
