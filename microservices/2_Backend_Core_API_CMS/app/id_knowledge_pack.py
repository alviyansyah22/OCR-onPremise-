"""Indonesian Enterprise IDP Knowledge Pack (100% Offline, Idempotent).

Enriches ALL existing Indonesian document classes across:
1. Template Layout (`document_templates`) with Smart Anchor Zones (`anchor_text` + `anchor_direction`)
   so extraction stays accurate even on shifted/skewed scans.
2. Learning Center (`learned_corrections`) with real-world Indonesian OCR typo patterns
   (PaddleOCR / Tesseract confusions for KTP, NPWP, STNK, BPJS/KIS, Slip Gaji, Invoice, Faktur Pajak,
   Rekening Koran, Kontrak, Surat Resmi, Resep Obat, Hasil Lab, Manual Teknis, Akta, Bond, SIM, Paspor, etc.).
3. Kamus & Dataset (`custom_vocabulary`) covering all 38 Indonesian provinces, major cities,
   banks/fintech, BPJS/faskes, automotive/SAMSAT, HR/payroll, tax/Coretax, legal/notary, logistics, and medical terms.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Tuple

from app.db import get_conn, list_document_classes


def _f(
    name: str,
    anchor_text: str,
    anchor_direction: str = "right",
    x1: float = 0.05,
    y1: float = 0.10,
    x2: float = 0.92,
    y2: float = 0.16,
    field_type: str = "text",
) -> Dict[str, Any]:
    return {
        "name": name,
        "field_type": field_type,
        "anchor_text": anchor_text,
        "anchor_direction": anchor_direction,
        "x1": round(x1, 4),
        "y1": round(y1, 4),
        "x2": round(x2, 4),
        "y2": round(y2, 4),
    }


# ---------------------------------------------------------------------------
# 1. SMART ANCHOR TEMPLATES (Prioritizing all 21 existing structured classes)
# ---------------------------------------------------------------------------
INDONESIAN_TEMPLATES: List[Dict[str, Any]] = [
    # --- 7 classes that previously had 0 templates ---
    {
        "name": "[Standar RI] STNK & Notice Pajak (SKPD) SAMSAT",
        "doc_type": "stnk",
        "match_keywords": ["SURAT TANDA NOMOR KENDARAAN", "STNK", "SAMSAT", "NOMOR REGISTRASI", "NOMOR RANGKA", "NOMOR MESIN", "BERLAKU SAMPAI"],
        "fields_schema": [
            _f("no_registrasi", "NOMOR REGISTRASI", "right", 0.28, 0.10, 0.56, 0.16),
            _f("nama_pemilik", "NAMA PEMILIK", "right", 0.28, 0.16, 0.78, 0.22),
            _f("alamat", "ALAMAT", "right", 0.28, 0.22, 0.85, 0.31),
            _f("merk", "MERK", "right", 0.22, 0.34, 0.48, 0.39),
            _f("type", "TYPE", "right", 0.22, 0.39, 0.48, 0.44),
            _f("jenis", "JENIS", "right", 0.22, 0.44, 0.48, 0.49),
            _f("model", "MODEL", "right", 0.22, 0.49, 0.48, 0.54),
            _f("tahun_pembuatan", "TAHUN PEMBUATAN", "right", 0.22, 0.54, 0.48, 0.59, "number"),
            _f("isi_silinder", "ISI SILINDER", "right", 0.22, 0.59, 0.48, 0.64),
            _f("no_rangka", "NOMOR RANGKA", "right", 0.62, 0.34, 0.94, 0.40),
            _f("no_mesin", "NOMOR MESIN", "right", 0.62, 0.40, 0.94, 0.46),
            _f("warna", "WARNA", "right", 0.62, 0.46, 0.90, 0.51),
            _f("bahan_bakar", "BAHAN BAKAR", "right", 0.62, 0.51, 0.90, 0.56),
            _f("warna_tnkb", "WARNA TNKB", "right", 0.62, 0.56, 0.90, 0.61),
            _f("tahun_registrasi", "TAHUN REGISTRASI", "right", 0.62, 0.61, 0.90, 0.66, "number"),
            _f("no_bpkb", "NOMOR BPKB", "right", 0.62, 0.66, 0.94, 0.72),
            _f("kode_lokasi", "KODE LOKASI", "right", 0.22, 0.66, 0.48, 0.72),
            _f("berlaku_sampai", "BERLAKU SAMPAI", "right", 0.62, 0.74, 0.94, 0.80, "date"),
        ],
    },
    {
        "name": "[Standar RI] Slip Gaji Karyawan / Payroll Korporasi",
        "doc_type": "slip_gaji",
        "match_keywords": ["SLIP GAJI", "PAYSLIP", "GAJI POKOK", "TAKE HOME PAY", "PPH 21", "BPJS KETENAGAKERJAAN", "TUNJANGAN"],
        "fields_schema": [
            _f("nama_perusahaan", "PT.", "right", 0.05, 0.03, 0.65, 0.09),
            _f("periode", "PERIODE", "right", 0.60, 0.08, 0.94, 0.14),
            _f("nik_karyawan", "NIK", "right", 0.20, 0.14, 0.48, 0.19),
            _f("nama_karyawan", "NAMA", "right", 0.20, 0.19, 0.55, 0.24),
            _f("jabatan", "JABATAN", "right", 0.20, 0.24, 0.55, 0.29),
            _f("status_karyawan", "STATUS", "right", 0.65, 0.19, 0.94, 0.24),
            _f("departemen", "DEPARTEMEN", "right", 0.65, 0.24, 0.94, 0.29),
            _f("gaji_pokok", "GAJI POKOK", "right", 0.28, 0.36, 0.52, 0.42, "currency"),
            _f("total_tunjangan", "TUNJANGAN", "right", 0.28, 0.44, 0.52, 0.50, "currency"),
            _f("total_pendapatan", "TOTAL PENDAPATAN", "right", 0.28, 0.62, 0.52, 0.68, "currency"),
            _f("total_potongan", "TOTAL POTONGAN", "right", 0.72, 0.62, 0.95, 0.68, "currency"),
            _f("pph_21", "PPH 21", "right", 0.72, 0.50, 0.95, 0.56, "currency"),
            _f("take_home_pay", "TAKE HOME PAY", "right", 0.58, 0.72, 0.95, 0.80, "currency"),
        ],
    },
    {
        "name": "[Standar RI] Kartu Indonesia Sehat (KIS / BPJS Kesehatan)",
        "doc_type": "kartu_indonesia_sehat",
        "match_keywords": ["KARTU INDONESIA SEHAT", "BPJS KESEHATAN", "NOMOR KARTU", "FASKES TINGKAT I", "JKN", "KIS"],
        "fields_schema": [
            _f("nomor_kartu", "NOMOR KARTU", "right", 0.32, 0.26, 0.88, 0.35),
            _f("nama", "NAMA", "right", 0.32, 0.35, 0.88, 0.43),
            _f("alamat", "ALAMAT", "right", 0.32, 0.43, 0.90, 0.56),
            _f("tanggal_lahir", "TANGGAL LAHIR", "right", 0.32, 0.56, 0.75, 0.64, "date"),
            _f("nik", "NIK", "right", 0.32, 0.64, 0.85, 0.72),
            _f("faskes_tingkat_i", "FASKES TINGKAT I", "right", 0.32, 0.72, 0.90, 0.81),
            _f("kelas_rawat", "KELAS", "right", 0.32, 0.81, 0.78, 0.89),
        ],
    },
    {
        "name": "[Standar RI] Kontrak / Perjanjian Kerja Sama (PKS / SPK / NDA)",
        "doc_type": "kontrak",
        "match_keywords": ["PERJANJIAN KERJA SAMA", "KONTRAK", "PIHAK PERTAMA", "PIHAK KEDUA", "SURAT PERINTAH KERJA", "PASAL 1", "NON-DISCLOSURE"],
        "fields_schema": [
            _f("judul_perjanjian", "PERJANJIAN", "below", 0.10, 0.06, 0.90, 0.15),
            _f("no_kontrak", "NOMOR", "right", 0.25, 0.14, 0.78, 0.20),
            _f("tanggal_perjanjian", "TANGGAL", "right", 0.15, 0.21, 0.85, 0.28, "date"),
            _f("pihak_pertama", "PIHAK PERTAMA", "below", 0.08, 0.28, 0.92, 0.42),
            _f("pihak_kedua", "PIHAK KEDUA", "below", 0.08, 0.43, 0.92, 0.57),
            _f("nilai_kontrak", "NILAI KONTRAK", "right", 0.25, 0.60, 0.88, 0.67, "currency"),
            _f("jangka_waktu", "JANGKA WAKTU", "right", 0.25, 0.67, 0.88, 0.74),
            _f("tanggal_mulai", "MULAI BERLAKU", "right", 0.25, 0.74, 0.65, 0.80, "date"),
            _f("tanggal_berakhir", "BERAKHIR", "right", 0.55, 0.74, 0.92, 0.80, "date"),
            _f("ruang_lingkup", "RUANG LINGKUP", "below", 0.08, 0.80, 0.92, 0.92),
        ],
    },
    {
        "name": "[Standar RI] Surat Resmi / Memo Dinas / Surat Tugas",
        "doc_type": "surat_resmi",
        "match_keywords": ["NOMOR", "LAMPIRAN", "PERIHAL", "KEPADA YTH", "MEMO INTERNAL", "SURAT TUGAS", "SURAT KEPUTUSAN", "HORMAT KAMI"],
        "fields_schema": [
            _f("pengirim_instansi", "PT.", "right", 0.10, 0.03, 0.90, 0.13),
            _f("no_surat", "NOMOR", "right", 0.22, 0.16, 0.62, 0.21),
            _f("tanggal_surat", "JAKARTA", "right", 0.62, 0.16, 0.94, 0.21, "date"),
            _f("lampiran", "LAMPIRAN", "right", 0.22, 0.21, 0.62, 0.26),
            _f("perihal", "PERIHAL", "right", 0.22, 0.26, 0.88, 0.32),
            _f("penerima_tujuan", "KEPADA YTH", "below", 0.08, 0.33, 0.72, 0.45),
            _f("ringkasan_isi", "DENGAN HORMAT", "below", 0.08, 0.46, 0.92, 0.74),
            _f("nama_penandatangan", "HORMAT KAMI", "below", 0.55, 0.78, 0.92, 0.92),
            _f("jabatan_penandatangan", "DIREKTUR", "below", 0.55, 0.86, 0.92, 0.95),
            _f("tembusan", "TEMBUSAN", "below", 0.08, 0.84, 0.55, 0.95),
        ],
    },
    {
        "name": "[Standar RI] Resep Obat / Klinik / Rumah Sakit",
        "doc_type": "resep_obat",
        "match_keywords": ["RESEP", "DR.", "SIP", "R/", "PRO:", "UMUR", "APOTEK", "KLINIK", "RUMAH SAKIT"],
        "fields_schema": [
            _f("nama_faskes_klinik", "KLINIK", "right", 0.08, 0.03, 0.92, 0.12),
            _f("nama_dokter", "DR.", "right", 0.08, 0.11, 0.65, 0.17),
            _f("no_sip_dokter", "SIP", "right", 0.08, 0.16, 0.65, 0.22),
            _f("tanggal_resep", "TANGGAL", "right", 0.60, 0.16, 0.94, 0.22, "date"),
            _f("daftar_obat", "R/", "below", 0.08, 0.25, 0.92, 0.68),
            _f("nama_pasien", "PRO", "right", 0.18, 0.70, 0.75, 0.77),
            _f("umur_tgl_lahir", "UMUR", "right", 0.18, 0.77, 0.60, 0.83),
            _f("alamat_pasien", "ALAMAT", "right", 0.18, 0.83, 0.88, 0.90),
            _f("catatan_aturan_pakai", "ATURAN PAKAI", "right", 0.18, 0.62, 0.88, 0.70),
        ],
    },
    {
        "name": "[Standar RI] Manual Teknis / SOP / Datasheet Industri",
        "doc_type": "manual_teknis",
        "match_keywords": ["STANDARD OPERATING PROCEDURE", "SOP", "DATASHEET", "USER MANUAL", "NO. DOKUMEN", "REVISI", "TANGGAL EFEKTIF", "SPESIFIKASI"],
        "fields_schema": [
            _f("judul_dokumen", "JUDUL", "right", 0.22, 0.05, 0.78, 0.14),
            _f("kode_dokumen", "NO. DOKUMEN", "right", 0.65, 0.05, 0.95, 0.11),
            _f("versi_revisi", "REVISI", "right", 0.65, 0.11, 0.95, 0.16),
            _f("tanggal_efektif", "TANGGAL EFEKTIF", "right", 0.65, 0.16, 0.95, 0.21, "date"),
            _f("model_perangkat", "MODEL", "right", 0.20, 0.22, 0.65, 0.28),
            _f("pabrikan_pembuat", "MANUFACTURER", "right", 0.20, 0.28, 0.65, 0.34),
            _f("departemen_pemilik", "DEPARTEMEN", "right", 0.20, 0.16, 0.62, 0.22),
            _f("disusun_oleh", "DISUSUN OLEH", "below", 0.08, 0.80, 0.45, 0.92),
            _f("disetujui_oleh", "DISETUJUI OLEH", "below", 0.55, 0.80, 0.92, 0.92),
        ],
    },

    # --- High-value Indonesian Variants for existing classes ---
    {
        "name": "[Standar RI] NPWP 16-Digit Coretax / DJP Terbaru",
        "doc_type": "npwp",
        "match_keywords": ["NPWP", "NPWP16", "DIREKTORAT JENDERAL PAJAK", "KPP PRATAMA", "KPP MADYA", "TERDAFTAR", "NITKU"],
        "fields_schema": [
            _f("no_npwp", "NPWP", "right", 0.12, 0.22, 0.88, 0.34),
            _f("nik_npwp16", "NPWP16", "right", 0.12, 0.30, 0.88, 0.40),
            _f("nama_wajib_pajak", "NAMA", "below", 0.12, 0.38, 0.88, 0.49),
            _f("alamat", "ALAMAT", "below", 0.12, 0.50, 0.90, 0.68),
            _f("kpp", "KPP", "right", 0.12, 0.70, 0.88, 0.80),
            _f("tanggal_terdaftar", "TERDAFTAR", "right", 0.45, 0.80, 0.90, 0.90, "date"),
        ],
    },
    {
        "name": "[Standar RI] e-Faktur Pajak Coretax 2025/2026 (DJP)",
        "doc_type": "faktur_pajak",
        "match_keywords": ["FAKTUR PAJAK", "KODE DAN NOMOR SERI FAKTUR PAJAK", "PENGUSAHA KENA PAJAK", "DASAR PENGENAAN PAJAK", "TOTAL PPN", "CORETAX"],
        "fields_schema": [
            _f("kode_nomor_seri", "KODE DAN NOMOR SERI", "right", 0.35, 0.08, 0.92, 0.14),
            _f("nama_pkp_penjual", "PENGUSAHA KENA PAJAK", "below", 0.20, 0.16, 0.88, 0.22),
            _f("alamat_pkp_penjual", "ALAMAT", "right", 0.20, 0.21, 0.90, 0.27),
            _f("npwp_pkp_penjual", "NPWP", "right", 0.20, 0.26, 0.75, 0.31),
            _f("nama_pembeli", "PEMBELI BARANG KENA PAJAK", "below", 0.20, 0.34, 0.88, 0.40),
            _f("alamat_pembeli", "ALAMAT", "right", 0.20, 0.39, 0.90, 0.45),
            _f("npwp_pembeli", "NPWP", "right", 0.20, 0.44, 0.75, 0.49),
            _f("dpp", "DASAR PENGENAAN PAJAK", "right", 0.62, 0.72, 0.94, 0.78, "currency"),
            _f("ppn", "TOTAL PPN", "right", 0.62, 0.77, 0.94, 0.83, "currency"),
            _f("tanggal_faktur", "TANGGAL", "right", 0.55, 0.84, 0.94, 0.90, "date"),
        ],
    },
    {
        "name": "[Standar RI] Purchase Order (PO) Enterprise Indonesia",
        "doc_type": "invoice",
        "match_keywords": ["PURCHASE ORDER", "PO NUMBER", "PO DATE", "KEPADA VENDOR", "SUPPLIER", "PAYMENT TERMS", "TOTAL PO"],
        "fields_schema": [
            _f("merchant_or_header", "PT.", "right", 0.04, 0.03, 0.55, 0.11),
            _f("buyer_name", "PT.", "right", 0.04, 0.03, 0.55, 0.11),
            _f("buyer_address", "JL.", "right", 0.04, 0.09, 0.55, 0.16),
            _f("vendor_name", "KEPADA VENDOR", "below", 0.04, 0.22, 0.52, 0.32),
            _f("vendor_address", "JL.", "right", 0.04, 0.28, 0.52, 0.36),
            _f("po_number", "PO NUMBER", "right", 0.60, 0.22, 0.95, 0.28),
            _f("date", "PO DATE", "right", 0.60, 0.27, 0.95, 0.33, "date"),
            _f("payment_terms", "PAYMENT TERMS", "right", 0.60, 0.35, 0.95, 0.41),
            _f("subtotal", "DPP", "right", 0.62, 0.64, 0.95, 0.70, "currency"),
            _f("tax_amount", "PPN", "right", 0.62, 0.69, 0.95, 0.75, "currency"),
            _f("grand_total", "TOTAL PO", "right", 0.62, 0.74, 0.95, 0.82, "currency"),
        ],
    },
    {
        "name": "[Standar RI] Rekening Koran Bank Nasional (BCA / Mandiri / BRI / BNI)",
        "doc_type": "rekening_koran",
        "match_keywords": ["REKENING KORAN", "MUTASI REKENING", "NO. REKENING", "SALDO AWAL", "SALDO AKHIR", "BANK CENTRAL ASIA", "BANK MANDIRI", "BANK BRI", "BANK BNI"],
        "fields_schema": [
            _f("nama_bank", "BANK", "right", 0.04, 0.03, 0.50, 0.11),
            _f("no_rekening", "NO. REKENING", "right", 0.55, 0.08, 0.95, 0.14),
            _f("nama_pemilik", "NAMA", "right", 0.04, 0.11, 0.55, 0.18),
            _f("periode_mutasi", "PERIODE", "right", 0.55, 0.14, 0.95, 0.20),
            _f("mata_uang", "MATA UANG", "right", 0.55, 0.20, 0.95, 0.25),
            _f("saldo_awal", "SALDO AWAL", "right", 0.55, 0.78, 0.95, 0.83, "currency"),
            _f("total_kredit", "MUTASI CR", "right", 0.55, 0.82, 0.95, 0.87, "currency"),
            _f("total_debet", "MUTASI DB", "right", 0.55, 0.86, 0.95, 0.91, "currency"),
            _f("saldo_akhir", "SALDO AKHIR", "right", 0.55, 0.90, 0.95, 0.96, "currency"),
        ],
    },
    {
        "name": "[Standar RI] Surat Jalan / Delivery Order (DO) Logistik",
        "doc_type": "surat_jalan",
        "match_keywords": ["SURAT JALAN", "DELIVERY ORDER", "NO. SURAT JALAN", "NO. DO", "NO. PO", "PENGIRIM", "PENERIMA", "NO. POLISI"],
        "fields_schema": [
            _f("no_surat_jalan", "NO. SURAT JALAN", "right", 0.55, 0.12, 0.95, 0.19),
            _f("tanggal", "TANGGAL", "right", 0.55, 0.18, 0.95, 0.24, "date"),
            _f("no_po", "NO. PO", "right", 0.55, 0.24, 0.95, 0.30),
            _f("pengirim", "PENGIRIM", "below", 0.04, 0.04, 0.52, 0.18),
            _f("penerima", "KEPADA", "below", 0.04, 0.20, 0.52, 0.34),
        ],
    },
    {
        "name": "[Standar RI] Kartu Keluarga (KK) Format Baru (HVS A4 + QR Dukcapil)",
        "doc_type": "kk",
        "match_keywords": ["KARTU KELUARGA", "NO.", "NAMA KEPALA KELUARGA", "DESA/KELURAHAN", "KECAMATAN", "KABUPATEN/KOTA", "KODE POS", "PROVINSI", "DIKELUARKAN TANGGAL"],
        "fields_schema": [
            _f("no_kk", "NO.", "right", 0.32, 0.10, 0.68, 0.18, "nik"),
            _f("nama_kepala_keluarga", "NAMA KEPALA KELUARGA", "right", 0.18, 0.16, 0.55, 0.22),
            _f("alamat", "ALAMAT", "right", 0.18, 0.19, 0.55, 0.25),
            _f("rt_rw", "RT/RW", "right", 0.18, 0.22, 0.45, 0.27),
            _f("kode_pos", "KODE POS", "right", 0.18, 0.24, 0.45, 0.30),
            _f("desa_kelurahan", "DESA/KELURAHAN", "right", 0.68, 0.16, 0.96, 0.22),
            _f("kecamatan", "KECAMATAN", "right", 0.68, 0.19, 0.96, 0.25),
            _f("kabupaten_kota", "KABUPATEN/KOTA", "right", 0.68, 0.22, 0.96, 0.27),
            _f("provinsi", "PROVINSI", "right", 0.68, 0.25, 0.96, 0.31),
            _f("tanggal_dikeluarkan", "DIKELUARKAN TANGGAL", "right", 0.18, 0.72, 0.42, 0.80, "date"),
        ],
    },
    {
        "name": "[Standar RI] Kartu Keluarga (KK) Format Lama (Blanko Biru Lembar I-IV)",
        "doc_type": "kk",
        "match_keywords": ["KARTU KELUARGA", "NAMA KEPALA KELUARGA", "RT/RW", "DESA/KELURAHAN", "KECAMATAN", "KABUPATEN/KOTA", "LEMBAR", "KEPALA KELUARGA"],
        "fields_schema": [
            _f("no_kk", "NO.", "right", 0.34, 0.14, 0.66, 0.22, "nik"),
            _f("nama_kepala_keluarga", "NAMA KEPALA KELUARGA", "right", 0.18, 0.19, 0.55, 0.24),
            _f("alamat", "ALAMAT", "right", 0.18, 0.21, 0.55, 0.26),
            _f("rt_rw", "RT/RW", "right", 0.18, 0.23, 0.45, 0.28),
            _f("desa_kelurahan", "DESA/KELURAHAN", "right", 0.18, 0.25, 0.52, 0.30),
            _f("kecamatan", "KECAMATAN", "right", 0.70, 0.19, 0.96, 0.24),
            _f("kabupaten_kota", "KABUPATEN/KOTA", "right", 0.70, 0.21, 0.96, 0.26),
            _f("kode_pos", "KODE POS", "right", 0.70, 0.23, 0.96, 0.28),
            _f("provinsi", "PROVINSI", "right", 0.70, 0.25, 0.96, 0.30),
            _f("tanggal_dikeluarkan", "DIKELUARKAN TANGGAL", "right", 0.22, 0.66, 0.42, 0.74, "date"),
        ],
    },
    {
        "name": "[Standar RI] Paspor Republik Indonesia (Biasa 48 Hal + MRZ)",
        "doc_type": "paspor",
        "match_keywords": ["PASPOR", "PASSPORT", "REPUBLIK INDONESIA", "KODE NEGARA", "NO. PASPOR", "KEWARGANEGARAAN", "TGL LAHIR", "TGL HABIS BERLAKU", "KANTOR YANG MENGELUARKAN", "P<IDN"],
        "fields_schema": [
            _f("jenis_paspor", "JENIS/TYPE", "below", 0.14, 0.15, 0.24, 0.26),
            _f("kode_negara", "KODE NEGARA", "below", 0.22, 0.15, 0.36, 0.26),
            _f("no_paspor", "NO. PASPOR", "below", 0.34, 0.14, 0.58, 0.28),
            _f("nama_lengkap", "NAMA LENGKAP", "below", 0.16, 0.24, 0.60, 0.36),
            _f("kewarganegaraan", "KEWARGANEGARAAN", "below", 0.16, 0.34, 0.45, 0.44),
            _f("tanggal_lahir", "TGL LAHIR", "below", 0.16, 0.42, 0.36, 0.52, "date"),
            _f("jenis_kelamin", "KELAMIN", "below", 0.28, 0.42, 0.40, 0.52),
            _f("tempat_lahir", "TEMPAT LAHIR", "below", 0.36, 0.42, 0.60, 0.52),
            _f("tanggal_pengeluaran", "TGL PENGELUARAN", "below", 0.16, 0.50, 0.36, 0.60, "date"),
            _f("tanggal_habis_berlaku", "TGL HABIS BERLAKU", "below", 0.36, 0.50, 0.60, 0.60, "date"),
            _f("no_reg", "NO. REG", "below", 0.16, 0.58, 0.38, 0.68),
            _f("kantor_imigrasi", "KANTOR YANG MENGELUARKAN", "below", 0.36, 0.58, 0.62, 0.68),
        ],
    },
    {
        "name": "[Standar RI] e-Paspor Republik Indonesia (Polikarbonat / Biometrik)",
        "doc_type": "paspor",
        "match_keywords": ["PASPOR", "PASSPORT", "REPUBLIK INDONESIA", "REPUBLIC OF INDONESIA", "NATIONALITY", "DATE OF BIRTH", "PLACE OF BIRTH", "DATE OF EXPIRY", "ISSUING OFFICE", "P<IDN"],
        "fields_schema": [
            _f("jenis_paspor", "TYPE", "below", 0.28, 0.14, 0.38, 0.25),
            _f("kode_negara", "COUNTRY CODE", "below", 0.38, 0.14, 0.54, 0.25),
            _f("no_paspor", "PASSPORT NO", "below", 0.56, 0.14, 0.90, 0.26),
            _f("nama_lengkap", "FULL NAME", "below", 0.28, 0.24, 0.90, 0.36),
            _f("kewarganegaraan", "NATIONALITY", "below", 0.28, 0.34, 0.65, 0.44),
            _f("tanggal_lahir", "DATE OF BIRTH", "below", 0.28, 0.42, 0.52, 0.52, "date"),
            _f("jenis_kelamin", "SEX", "below", 0.50, 0.42, 0.64, 0.52),
            _f("tempat_lahir", "PLACE OF BIRTH", "below", 0.62, 0.42, 0.92, 0.52),
            _f("tanggal_pengeluaran", "DATE OF ISSUE", "below", 0.28, 0.50, 0.55, 0.60, "date"),
            _f("tanggal_habis_berlaku", "DATE OF EXPIRY", "below", 0.56, 0.50, 0.90, 0.60, "date"),
            _f("no_reg", "NO. REG", "below", 0.28, 0.58, 0.58, 0.68),
            _f("kantor_imigrasi", "ISSUING OFFICE", "below", 0.56, 0.58, 0.92, 0.68),
        ],
    },
]


# ---------------------------------------------------------------------------
# 2. LEARNING CENTER RULES (Approved Indonesian OCR typo corrections)
# Tuple: (doc_type, field_name, raw_value, corrected_value)
# ---------------------------------------------------------------------------
INDONESIAN_LEARNING_RULES: List[Tuple[str, str, str, str]] = [
    # Global Indonesian OCR fixes (apply to all doc types)
    ("all", "alamat", "JI.", "Jl."),
    ("all", "alamat", "Jl,", "Jl."),
    ("all", "alamat", "J1.", "Jl."),
    ("all", "alamat", "KAV,", "Kav."),
    ("all", "alamat", "JAKARTASELATAN", "Jakarta Selatan"),
    ("all", "alamat", "JAKARTAPUSAT", "Jakarta Pusat"),
    ("all", "alamat", "JAKARTABARAT", "Jakarta Barat"),
    ("all", "alamat", "JAKARTATIMUR", "Jakarta Timur"),
    ("all", "alamat", "JAKARTAUTARA", "Jakarta Utara"),
    ("all", "alamat", "TANGERANGSELATAN", "Tangerang Selatan"),
    ("all", "merchant_or_header", "PT,", "PT."),
    ("all", "merchant_or_header", "CV,", "CV."),

    # STNK (previously 0 rules!)
    ("stnk", "bahan_bakar", "BENS1N", "BENSIN"),
    ("stnk", "bahan_bakar", "BENS1M", "BENSIN"),
    ("stnk", "bahan_bakar", "S0LAR", "SOLAR"),
    ("stnk", "warna_tnkb", "H1TAM", "HITAM"),
    ("stnk", "warna_tnkb", "PUT1H", "PUTIH"),
    ("stnk", "warna_tnkb", "KUN1NG", "KUNING"),
    ("stnk", "warna_tnkb", "MER4H", "MERAH"),
    ("stnk", "jenis", "SEPEDA M0T0R", "SEPEDA MOTOR"),
    ("stnk", "jenis", "M0BIL PENUMPANG", "MOBIL PENUMPANG"),
    ("stnk", "merk", "H0NDA", "HONDA"),
    ("stnk", "merk", "T0Y0TA", "TOYOTA"),
    ("stnk", "merk", "DA1HATSU", "DAIHATSU"),
    ("stnk", "merk", "MITSUB1SHI", "MITSUBISHI"),
    ("stnk", "merk", "SUZUK1", "SUZUKI"),
    ("stnk", "merk", "YAM4HA", "YAMAHA"),

    # Slip Gaji (previously 0 rules!)
    ("slip_gaji", "status_karyawan", "KARYAWAN TET4P", "Karyawan Tetap"),
    ("slip_gaji", "status_karyawan", "K0NTRAK", "Kontrak"),
    ("slip_gaji", "status_karyawan", "PKWTT", "PKWTT (Tetap)"),
    ("slip_gaji", "jabatan", "MAN4GER", "Manager"),
    ("slip_gaji", "jabatan", "SUPERV1SOR", "Supervisor"),
    ("slip_gaji", "jabatan", "ST4FF", "Staff"),
    ("slip_gaji", "nama_perusahaan", "PT,", "PT."),
    ("slip_gaji", "periode", "JANUAR1", "Januari"),
    ("slip_gaji", "periode", "FEBRUAR1", "Februari"),
    ("slip_gaji", "periode", "DESEM8ER", "Desember"),

    # Kartu Indonesia Sehat / BPJS (previously 0 rules!)
    ("kartu_indonesia_sehat", "faskes_tingkat_i", "PUSKESM4S", "PUSKESMAS"),
    ("kartu_indonesia_sehat", "faskes_tingkat_i", "KL1NIK", "KLINIK"),
    ("kartu_indonesia_sehat", "faskes_tingkat_i", "KLIN1K PRATAMA", "KLINIK PRATAMA"),
    ("kartu_indonesia_sehat", "kelas_rawat", "KELAS 1", "KELAS I"),
    ("kartu_indonesia_sehat", "kelas_rawat", "KELAS 2", "KELAS II"),
    ("kartu_indonesia_sehat", "kelas_rawat", "KELAS 3", "KELAS III"),
    ("kartu_indonesia_sehat", "kelas_rawat", "PB1 APBN", "PBI APBN"),
    ("kartu_indonesia_sehat", "alamat", "JI.", "Jl."),

    # Surat Resmi (previously 0 rules!)
    ("surat_resmi", "lampiran", "1 BERK4S", "1 Berkas"),
    ("surat_resmi", "lampiran", "T1DAK ADA", "-"),
    ("surat_resmi", "perihal", "UND4NGAN", "Undangan"),
    ("surat_resmi", "perihal", "PEMBER1TAHUAN", "Pemberitahuan"),
    ("surat_resmi", "perihal", "PERM0HONAN", "Permohonan"),
    ("surat_resmi", "perihal", "SURAT TUG4S", "Surat Tugas"),
    ("surat_resmi", "pengirim_instansi", "KEMENTER1AN", "KEMENTERIAN"),
    ("surat_resmi", "pengirim_instansi", "PEMER1NTAH", "PEMERINTAH"),

    # KTP & KK Indonesian OCR confusions
    ("ktp", "kewarganegaraan", "WN1", "WNI"),
    ("ktp", "kewarganegaraan", "WNl", "WNI"),
    ("ktp", "berlaku_hingga", "SEUMUR H1DUP", "SEUMUR HIDUP"),
    ("ktp", "berlaku_hingga", "SEUMUR HlDUP", "SEUMUR HIDUP"),
    ("ktp", "agama", "1SLAM", "ISLAM"),
    ("ktp", "agama", "ISUAM", "ISLAM"),
    ("ktp", "agama", "1SUAM", "ISLAM"),
    ("ktp", "provinsi", "KEPULAUAN BANGKA BELI TING", "KEPULAUAN BANGKA BELITUNG"),
    ("ktp", "provinsi", "BANGKA BELI TING", "BANGKA BELITUNG"),
    ("ktp", "pekerjaan", "PELAIARMAHASISWA", "PELAJAR/MAHASISWA"),
    ("ktp", "pekerjaan", "PELAJARMAHASISWA", "PELAJAR/MAHASISWA"),
    ("ktp", "pekerjaan", "PELAJAR MAHASISWA", "PELAJAR/MAHASISWA"),
    ("ktp", "pekerjaan", "PELAIAR/MAHASISWA", "PELAJAR/MAHASISWA"),
    ("ktp", "agama", "KR1STEN", "KRISTEN"),
    ("ktp", "agama", "KAT0LIK", "KATOLIK"),
    ("ktp", "agama", "H1NDU", "HINDU"),
    ("ktp", "status_perkawinan", "BELUM KAW1N", "BELUM KAWIN"),
    ("ktp", "status_perkawinan", "KAW1N", "KAWIN"),
    ("ktp", "status_perkawinan", "CERAI H1DUP", "CERAI HIDUP"),
    ("ktp", "jenis_kelamin", "LAKI-LAK1", "LAKI-LAKI"),
    ("ktp", "jenis_kelamin", "PEREMPU4N", "PEREMPUAN"),
    ("ktp", "pekerjaan", "KARYAWAN SW4STA", "KARYAWAN SWASTA"),
    ("ktp", "pekerjaan", "PELAJAR/MAHAS1SWA", "PELAJAR/MAHASISWA"),
    ("ktp", "pekerjaan", "MENGURUS RUMAH T4NGGA", "MENGURUS RUMAH TANGGA"),
    ("ktp", "pekerjaan", "W1RASWASTA", "WIRASWASTA"),
    ("kk", "provinsi", "DK1 JAKARTA", "DKI JAKARTA"),
    ("kk", "provinsi", "JAWA BAR4T", "JAWA BARAT"),
    ("kk", "provinsi", "JAWA TENG4H", "JAWA TENGAH"),
    ("kk", "provinsi", "JAWA T1MUR", "JAWA TIMUR"),
    ("kk", "provinsi", "SULAWES1 SELATAN", "SULAWESI SELATAN"),
    ("kk", "provinsi", "KALIMANT4N TIMUR", "KALIMANTAN TIMUR"),
    ("kk", "provinsi", "SUMATER4 UTARA", "SUMATERA UTARA"),
    ("kk", "kabupaten_kota", "LUWU TIHUR", "LUWU TIMUR"),
    ("kk", "kabupaten_kota", "E LUWU TIHUR", "LUWU TIMUR"),
    ("kk", "kabupaten_kota", "JAKARTA T1MUR", "JAKARTA TIMUR"),
    ("kk", "kabupaten_kota", "JAKARTA BAR4T", "JAKARTA BARAT"),

    # Invoice, Faktur Pajak, NPWP, Kwitansi, Rekening Koran, SIM, Paspor, Kontrak, Resep, Lab
    ("invoice", "payment_terms", "NET 30 DAY5", "NET 30 Days"),
    ("invoice", "payment_terms", "C0D", "COD"),
    ("invoice", "currency", "1DR", "IDR"),
    ("invoice", "currency", "U5D", "USD"),
    ("faktur_pajak", "nama_pkp_penjual", "PT,", "PT."),
    ("npwp", "kpp", "KPP PRAT4MA", "KPP PRATAMA"),
    ("npwp", "kpp", "KPP M4DYA", "KPP MADYA"),
    ("kwitansi", "kota_tempat", "J4KARTA", "Jakarta"),
    ("kwitansi", "kota_tempat", "SUR4BAYA", "Surabaya"),
    ("kwitansi", "kota_tempat", "B4NDUNG", "Bandung"),
    ("rekening_koran", "nama_bank", "BANK CENTR4L ASIA", "BANK CENTRAL ASIA"),
    ("rekening_koran", "nama_bank", "BANK MAND1RI", "BANK MANDIRI"),
    ("rekening_koran", "nama_bank", "BANK RAKYAT IND0NESIA", "BANK RAKYAT INDONESIA"),
    ("rekening_koran", "nama_bank", "BANK NEGARA IND0NESIA", "BANK NEGARA INDONESIA"),
    ("rekening_koran", "mata_uang", "1DR", "IDR"),
    ("sim", "golongan_sim", "S1M A", "SIM A"),
    ("sim", "golongan_sim", "S1M C", "SIM C"),
    ("sim", "golongan_sim", "S1M B1", "SIM B1"),
    ("sim", "golongan_sim", "S1M B2", "SIM B2"),
    ("sim", "jenis_kelamin", "PR1A", "PRIA"),
    ("sim", "jenis_kelamin", "WAN1TA", "WANITA"),
    ("paspor", "kode_negara", "1DN", "IDN"),
    ("paspor", "kode_negara", "0DN", "IDN"),
    ("paspor", "kode_negara", "lDN", "IDN"),
    ("paspor", "kode_negara", "DN", "IDN"),
    ("paspor", "jenis_paspor", "P<", "P"),
    ("paspor", "kewarganegaraan", "IND0NESIA", "INDONESIA"),
    ("paspor", "kewarganegaraan", "1NDONESIA", "INDONESIA"),
    ("paspor", "kewarganegaraan", "INDONES1A", "INDONESIA"),
    ("paspor", "kewarganegaraan", "INDONESTA", "INDONESIA"),
    ("paspor", "kewarganegaraan", "IND0NES1A", "INDONESIA"),
    ("paspor", "jenis_kelamin", "LAK1-LAKI", "LAKI-LAKI"),
    ("paspor", "jenis_kelamin", "PEREMPU4N", "PEREMPUAN"),
    ("paspor", "jenis_kelamin", "L/M", "LAKI-LAKI"),
    ("paspor", "jenis_kelamin", "P/F", "PEREMPUAN"),
    ("paspor", "kantor_imigrasi", "KAN1M", "KANIM"),
    ("paspor", "kantor_imigrasi", "IM1GRASI", "IMIGRASI"),
    ("paspor", "kantor_imigrasi", "SOEKARN0 HATTA", "SOEKARNO HATTA"),
    ("paspor", "kantor_imigrasi", "NGUR4H RAI", "NGURAH RAI"),
    ("paspor", "kantor_imigrasi", "TANJUNG PR1OK", "TANJUNG PRIOK"),
    ("paspor", "kantor_imigrasi", "S1NGKAWANG", "SINGKAWANG"),
    ("paspor", "kantor_imigrasi", "PONT1ANAK", "PONTIANAK"),
    ("paspor", "kantor_imigrasi", "SURAB4YA", "SURABAYA"),
    ("paspor", "kantor_imigrasi", "BAT4M", "BATAM"),
    ("paspor", "kantor_imigrasi", "MED4N", "MEDAN"),
    ("paspor", "kantor_imigrasi", "MAKASS4R", "MAKASSAR"),
    # Tambahan Pengayaan Learning Rules Paspor (MRZ, Bilingual, Kantor Imigrasi RI)
    ("paspor", "kode_negara", "1DN", "IDN"),
    ("paspor", "kode_negara", "0DN", "IDN"),
    ("paspor", "kode_negara", "lDN", "IDN"),
    ("paspor", "kode_negara", "IDM", "IDN"),
    ("paspor", "kewarganegaraan", "INDONESIAN", "INDONESIA"),
    ("paspor", "kewarganegaraan", "INDONES1AN", "INDONESIA"),
    ("paspor", "kewarganegaraan", "1NDONESIAN", "INDONESIA"),
    ("paspor", "kewarganegaraan", "REPUBLIK 1NDONESIA", "REPUBLIK INDONESIA"),
    ("paspor", "jenis_kelamin", "LIM", "LAKI-LAKI"),
    ("paspor", "jenis_kelamin", "L/N", "LAKI-LAKI"),
    ("paspor", "jenis_kelamin", "P/E", "PEREMPUAN"),
    ("paspor", "jenis_kelamin", "P/P", "PEREMPUAN"),
    ("paspor", "kantor_imigrasi", "JAKART4 SELATAN", "JAKARTA SELATAN"),
    ("paspor", "kantor_imigrasi", "JAKART4 PUSAT", "JAKARTA PUSAT"),
    ("paspor", "kantor_imigrasi", "JAKART4 BARAT", "JAKARTA BARAT"),
    ("paspor", "kantor_imigrasi", "JAKART4 TIMUR", "JAKARTA TIMUR"),
    ("paspor", "kantor_imigrasi", "JAKART4 UTARA", "JAKARTA UTARA"),
    ("paspor", "kantor_imigrasi", "B4NDUNG", "BANDUNG"),
    ("paspor", "kantor_imigrasi", "SEMAR4NG", "SEMARANG"),
    ("paspor", "kantor_imigrasi", "YOGYAKART4", "YOGYAKARTA"),
    ("paspor", "kantor_imigrasi", "DENPAS4R", "DENPASAR"),
    ("paspor", "kantor_imigrasi", "PALEMB4NG", "PALEMBANG"),
    ("paspor", "kantor_imigrasi", "PEKANB4RU", "PEKANBARU"),
    ("paspor", "kantor_imigrasi", "BALIKPAP4N", "BALIKPAPAN"),
    ("paspor", "kantor_imigrasi", "BANJARMAS1N", "BANJARMASIN"),
    ("paspor", "kantor_imigrasi", "MANAD0", "MANADO"),
    ("paspor", "kantor_imigrasi", "JAYAPUR4", "JAYAPURA"),
    ("paspor", "kantor_imigrasi", "BOG0R", "BOGOR"),
    ("paspor", "kantor_imigrasi", "BEKAS1", "BEKASI"),
    ("paspor", "kantor_imigrasi", "TANGER4NG", "TANGERANG"),
    ("paspor", "kantor_imigrasi", "DEP0K", "DEPOK"),
    ("paspor", "kantor_imigrasi", "M4LANG", "MALANG"),
    ("paspor", "kantor_imigrasi", "CIREB0N", "CIREBON"),
    ("paspor", "kantor_imigrasi", "KALI4NDA", "KALIANDA"),
    ("paspor", "kantor_imigrasi", "KAL1ANDA", "KALIANDA"),
    ("paspor", "kantor_imigrasi", "KOTABUM1", "KOTABUMI"),
    ("paspor", "kantor_imigrasi", "BAND4R LAMPUNG", "BANDAR LAMPUNG"),
    ("paspor", "kantor_imigrasi", "C1LACAP", "CILACAP"),
    ("paspor", "kantor_imigrasi", "PEMAL4NG", "PEMALANG"),
    ("paspor", "kantor_imigrasi", "WONOS0BO", "WONOSOBO"),
    ("paspor", "kantor_imigrasi", "KARAW4NG", "KARAWANG"),
    ("paspor", "kantor_imigrasi", "SUKABUM1", "SUKABUMI"),
    ("paspor", "kantor_imigrasi", "TASIKMALAY4", "TASIKMALAYA"),
    ("paspor", "kantor_imigrasi", "PONOR0GO", "PONOROGO"),
    ("paspor", "kantor_imigrasi", "JEMB3R", "JEMBER"),
    ("paspor", "kantor_imigrasi", "KED1RI", "KEDIRI"),
    ("paspor", "kantor_imigrasi", "MAD1UN", "MADIUN"),
    ("paspor", "kantor_imigrasi", "SAMAR1NDA", "SAMARINDA"),
    ("paspor", "kantor_imigrasi", "TARAK4N", "TARAKAN"),
    ("paspor", "kantor_imigrasi", "NUNUK4N", "NUNUKAN"),
    ("paspor", "kantor_imigrasi", "KUP4NG", "KUPANG"),
    ("paspor", "kantor_imigrasi", "MATAR4M", "MATARAM"),
    ("paspor", "kantor_imigrasi", "SOR0NG", "SORONG"),
    ("paspor", "kantor_imigrasi", "AMB0N", "AMBON"),
    ("paspor", "kantor_imigrasi", "TERN4TE", "TERNATE"),
    ("paspor", "tempat_lahir", "NUSA WUNGU", "NUSAWUNGU"),
    ("paspor", "jenis_kelamin", "P / F", "PEREMPUAN"),
    ("paspor", "jenis_kelamin", "L / M", "LAKI-LAKI"),
    ("paspor", "jenis_paspor", "PD", "D"),
    ("paspor", "kode_negara", "ODN", "IDN"),
    # Tambahan Pengayaan Learning Rules Kartu Keluarga (KK Format Lama & Baru)
    ("kk", "provinsi", "DKI JAKART4", "DKI JAKARTA"),
    ("kk", "provinsi", "JAWA BAR4T", "JAWA BARAT"),
    ("kk", "provinsi", "JAWA TENG4H", "JAWA TENGAH"),
    ("kk", "provinsi", "JAWA T1MUR", "JAWA TIMUR"),
    ("kk", "provinsi", "SULAWES1 SELATAN", "SULAWESI SELATAN"),
    ("kk", "provinsi", "SUMATERA UTAR4", "SUMATERA UTARA"),
    ("kk", "provinsi", "SUMATERA BAR4T", "SUMATERA BARAT"),
    ("kk", "provinsi", "SUMATERA SELAT4N", "SUMATERA SELATAN"),
    ("kk", "provinsi", "KALIMANTAN BAR4T", "KALIMANTAN BARAT"),
    ("kk", "provinsi", "KALIMANTAN T1MUR", "KALIMANTAN TIMUR"),
    ("kk", "provinsi", "KALIMANTAN SELAT4N", "KALIMANTAN SELATAN"),
    ("kk", "provinsi", "BANT3N", "BANTEN"),
    ("kk", "provinsi", "B4LI", "BALI"),
    ("kk", "provinsi", "DI YOGYAKART4", "DI YOGYAKARTA"),
    ("kk", "provinsi", "KEPULAUAN R1AU", "KEPULAUAN RIAU"),
    ("kk", "kabupaten_kota", "K0TA", "KOTA"),
    ("kk", "kabupaten_kota", "KABUPAT3N", "KABUPATEN"),
    ("kk", "kecamatan", "KEC4MATAN", "KECAMATAN"),
    ("kk", "desa_kelurahan", "KELURAH4N", "KELURAHAN"),
    ("kk", "agama", "1SLAM", "ISLAM"),
    ("kk", "agama", "ISL4M", "ISLAM"),
    ("kk", "agama", "KR1STEN", "KRISTEN"),
    ("kk", "agama", "KAT0LIK", "KATOLIK"),
    ("kk", "agama", "H1NDU", "HINDU"),
    ("kk", "agama", "BUDDH4", "BUDDHA"),
    ("kk", "status_perkawinan", "KAW1N", "KAWIN"),
    ("kk", "status_perkawinan", "BELUM KAW1N", "BELUM KAWIN"),
    ("kk", "status_perkawinan", "CERAI H1DUP", "CERAI HIDUP"),
    ("kk", "status_perkawinan", "CERAI MAT1", "CERAI MATI"),
    ("kk", "status_hubungan", "KEPALA KELUARG4", "KEPALA KELUARGA"),
    ("kk", "status_hubungan", "1STERI", "ISTERI"),
    ("kk", "status_hubungan", "ISTR1", "ISTERI"),
    ("kk", "status_hubungan", "AN4K", "ANAK"),
    ("kk", "pendidikan", "SLTA/SEDERAJ4T", "SLTA/SEDERAJAT"),
    ("kk", "pendidikan", "SLTP/SEDERAJ4T", "SLTP/SEDERAJAT"),
    ("kk", "pendidikan", "TAMAT SD/SEDERAJ4T", "TAMAT SD/SEDERAJAT"),
    ("kk", "pekerjaan", "MENGURUS RUMAH TANGG4", "MENGURUS RUMAH TANGGA"),
    ("kk", "pekerjaan", "PELAJAR/MAHAS1SWA", "PELAJAR/MAHASISWA"),
    ("kk", "pekerjaan", "BELUM/TIDAK BEKERJ4", "BELUM/TIDAK BEKERJA"),
    ("kk", "pekerjaan", "KARYAWAN SWAST4", "KARYAWAN SWASTA"),
    ("kk", "pekerjaan", "WIRASWAST4", "WIRASWASTA"),
    ("kk", "kewarganegaraan", "WN1", "WNI"),
    ("kontrak", "judul_perjanjian", "PERJANJ1AN KERJA SAMA", "PERJANJIAN KERJA SAMA"),
    ("kontrak", "judul_perjanjian", "SURAT PER1NTAH KERJA", "SURAT PERINTAH KERJA"),
    ("kontrak", "judul_perjanjian", "MEM0RANDUM OF UNDERSTANDING", "MEMORANDUM OF UNDERSTANDING"),
    ("faktur_pajak", "nama_pkp_penjual", "PT,", "PT."),
    ("faktur_pajak", "nama_pembeli", "PT,", "PT."),
    ("rekening_koran", "nama_bank", "BANK CENTR4L ASIA", "BANK CENTRAL ASIA"),
    ("rekening_koran", "nama_bank", "BANK MAND1RI", "BANK MANDIRI"),
    ("rekening_koran", "nama_bank", "BANK RAKY4T INDONESIA", "BANK RAKYAT INDONESIA"),
    ("rekening_koran", "nama_bank", "BANK NEGAR4 INDONESIA", "BANK NEGARA INDONESIA"),
    ("stnk", "bahan_bakar", "BENS1N", "BENSIN"),
    ("stnk", "bahan_bakar", "S0LAR", "SOLAR"),
    ("stnk", "warna_tnkb", "H1TAM", "HITAM"),
    ("stnk", "warna_tnkb", "PUT1H", "PUTIH"),
    ("kontrak", "pihak_pertama", "PT,", "PT."),
    ("kontrak", "pihak_kedua", "PT,", "PT."),
    ("kontrak", "jangka_waktu", "12 BUL4N", "12 Bulan"),
    ("resep_obat", "nama_faskes_klinik", "RUMAH SAK1T", "RUMAH SAKIT"),
    ("resep_obat", "nama_faskes_klinik", "KL1NIK", "KLINIK"),
    ("resep_obat", "nama_faskes_klinik", "AP0TEK", "APOTEK"),
    ("resep_obat", "catatan_aturan_pakai", "SESUD4H MAKAN", "Sesudah Makan"),
    ("resep_obat", "catatan_aturan_pakai", "SEBELUM MAK4N", "Sebelum Makan"),
    ("hasil_lab", "nama_lab_rs", "LAB0RATORIUM", "LABORATORIUM"),
    ("hasil_lab", "nama_lab_rs", "PR0DIA", "PRODIA"),
    ("hasil_lab", "nama_lab_rs", "PRAM1TA", "PRAMITA"),
    ("manual_teknis", "versi_revisi", "REV.0", "Rev. 0"),
    ("manual_teknis", "versi_revisi", "REV.1", "Rev. 1"),
    ("manual_teknis", "judul_dokumen", "STAND4RD OPERATING PROCEDURE", "STANDARD OPERATING PROCEDURE"),
    ("manual_teknis", "judul_dokumen", "USER M4NUAL", "USER MANUAL"),
    ("manual_teknis", "departemen_pemilik", "OPERAS1ONAL", "Operasional"),
    ("surat_jalan", "pengirim", "PT,", "PT."),
    ("surat_jalan", "penerima", "PT,", "PT."),
    ("surat_jalan", "pengirim", "CV,", "CV."),
    ("surat_jalan", "penerima", "CV,", "CV."),
    ("surat_jalan", "no_surat_jalan", "5J/", "SJ/"),
    ("akta", "jenis_akta", "AKTA PEND1RIAN", "AKTA PENDIRIAN"),
    ("akta", "jenis_akta", "AKTA KELAH1RAN", "AKTA KELAHIRAN"),
    ("akta", "jenis_akta", "AKTA PERUB4HAN", "AKTA PERUBAHAN"),
    ("akta", "jenis_akta", "AKTA JUAL BEL1", "AKTA JUAL BELI"),
    ("akta", "nama_notaris_pejabat", "N0TARIS", "NOTARIS"),
    ("bond", "jenis_bond", "BANK GARANS1", "BANK GARANSI"),
    ("bond", "jenis_bond", "GARANS1 BANK", "GARANSI BANK"),
    ("bond", "jenis_bond", "PERF0RMANCE BOND", "PERFORMANCE BOND"),
    ("bond", "jenis_bond", "JAM1NAN PELAKSANAAN", "JAMINAN PELAKSANAAN"),
    ("struk_belanja", "nama_toko", "1NDOMARET", "INDOMARET"),
    ("struk_belanja", "nama_toko", "ALF4MART", "ALFAMART"),
    ("struk_belanja", "nama_toko", "FERTAMINA", "PERTAMINA"),
    ("struk_belanja", "nama_toko", "PERTAM1NA", "PERTAMINA"),
    ("struk_belanja", "alamat_toko", "SP8U", "SPBU"),
]


# ---------------------------------------------------------------------------
# 3. KAMUS & DATASET INDONESIA LENGKAP (`custom_vocabulary`)
# Dict[category, List[word]]
# ---------------------------------------------------------------------------
INDONESIAN_VOCABULARY: Dict[str, List[str]] = {
    "wilayah": [
        # Seluruh 38 Provinsi Indonesia (termasuk DOB Papua terbaru)
        "Aceh", "Sumatera Utara", "Sumatera Barat", "Riau", "Kepulauan Riau", "Jambi",
        "Sumatera Selatan", "Kepulauan Bangka Belitung", "Bengkulu", "Lampung",
        "DKI Jakarta", "Banten", "Jawa Barat", "Jawa Tengah", "DI Yogyakarta", "Jawa Timur",
        "Bali", "Nusa Tenggara Barat", "Nusa Tenggara Timur",
        "Kalimantan Barat", "Kalimantan Tengah", "Kalimantan Selatan", "Kalimantan Timur", "Kalimantan Utara",
        "Sulawesi Utara", "Gorontalo", "Sulawesi Tengah", "Sulawesi Barat", "Sulawesi Selatan", "Sulawesi Tenggara",
        "Maluku", "Maluku Utara",
        "Papua", "Papua Barat", "Papua Selatan", "Papua Tengah", "Papua Pegunungan", "Papua Barat Daya",
        # Kota / Kabupaten utama
        "Jakarta Pusat", "Jakarta Utara", "Jakarta Barat", "Jakarta Selatan", "Jakarta Timur",
        "Kota Bekasi", "Kabupaten Bekasi", "Kota Depok", "Kota Bogor", "Kabupaten Bogor",
        "Kota Tangerang", "Kota Tangerang Selatan", "Kabupaten Tangerang", "Kota Bandung", "Kota Cimahi",
        "Kota Semarang", "Kota Surakarta", "Kota Yogyakarta", "Kota Surabaya", "Kabupaten Sidoarjo",
        "Kota Malang", "Kabupaten Gresik", "Kota Denpasar", "Kota Medan", "Kota Palembang",
        "Kota Pekanbaru", "Kota Batam", "Kota Padang", "Kota Bandar Lampung", "Kota Makassar",
        "Kota Manado", "Kota Balikpapan", "Kota Samarinda", "Kota Banjarmasin", "Kota Pontianak",
        "Kota Jayapura", "Cikarang", "Karawang", "Cilegon", "Serang", "Cirebon", "Tasikmalaya",
    ],
    "bpjs_kesehatan": [
        "BPJS Kesehatan", "Kartu Indonesia Sehat", "Jaminan Kesehatan Nasional", "JKN-KIS",
        "Faskes Tingkat I", "Faskes Rujukan Tingkat Lanjut", "Puskesmas", "Klinik Pratama",
        "Klinik Utama", "RSUD", "RSUP", "Rumah Sakit Umum", "PBI APBN", "PBI APBD",
        "PBPU", "PPU", "Kelas I", "Kelas II", "Kelas III", "KRIS",
        "Nomor Kartu Peserta", "Surat Rujukan", "SEP", "Surat Eligibilitas Peserta",
        "Poli Umum", "Poli Gigi", "Poli Penyakit Dalam", "Instalasi Gawat Darurat",
    ],
    "otomotif_stnk": [
        "Surat Tanda Nomor Kendaraan", "STNK", "SAMSAT", "Korlantas Polri", "Polda Metro Jaya",
        "Nomor Registrasi", "Nomor Rangka", "Nomor Mesin", "Nomor BPKB", "Warna TNKB",
        "Isi Silinder", "Bahan Bakar", "Tahun Pembuatan", "Tahun Registrasi", "Berlaku Sampai",
        "BBNKB", "PKB", "SWDKLLJ", "Biaya Administrasi STNK", "Notice Pajak", "SKPD",
        "Honda", "Toyota", "Daihatsu", "Mitsubishi", "Suzuki", "Yamaha", "Kawasaki",
        "Hino", "Isuzu", "Nissan", "Mazda", "Hyundai", "Wuling", "Chery", "Mercedes-Benz", "BMW",
        "Sepeda Motor", "Mobil Penumpang", "Minibus", "Sedan", "Jeep", "Pick Up", "Light Truck", "Truk",
        "Bensin", "Solar", "Listrik", "Hybrid", "Hitam", "Putih", "Silver", "Abu-Abu", "Merah", "Biru",
    ],
    "hr_payroll": [
        "Slip Gaji", "Payslip", "Gaji Pokok", "Tunjangan Jabatan", "Tunjangan Transport",
        "Tunjangan Makan", "Tunjangan Komunikasi", "Tunjangan Kesehatan", "Uang Lembur",
        "Insentif", "Bonus Tahunan", "Tunjangan Hari Raya", "THR", "Take Home Pay",
        "Total Pendapatan", "Total Potongan", "PPh 21", "PPh Pasal 21", "TER",
        "BPJS Ketenagakerjaan", "JHT", "Jaminan Hari Tua", "Jaminan Pensiun", "JKK", "JKM",
        "Karyawan Tetap", "PKWT", "PKWTT", "Masa Percobaan", "Probation", "NIK Karyawan",
        "Direktur", "General Manager", "Manager", "Supervisor", "Team Leader", "Staff",
    ],
    "perbankan": [
        "Bank Central Asia", "BCA", "Bank Mandiri", "Bank Rakyat Indonesia", "BRI",
        "Bank Negara Indonesia", "BNI", "Bank Syariah Indonesia", "BSI", "Bank CIMB Niaga",
        "Bank Danamon", "Bank Permata", "Bank OCBC NISP", "Bank BTN", "Bank Mega",
        "Bank Panin", "Bank BTPN", "Bank Maybank Indonesia", "Bank Sinarmas", "Bank Jago",
        "SeaBank", "Allo Bank", "Bank DKI", "Bank BJB", "Bank Jateng", "Bank Jatim",
        "Rekening Koran", "Mutasi Rekening", "Saldo Awal", "Saldo Akhir", "Debet", "Kredit",
        "BI-FAST", "SKNBI", "RTGS", "LLG", "Virtual Account", "QRIS", "Giro", "Bilyet Giro",
    ],
    "pajak_keuangan": [
        "Direktorat Jenderal Pajak", "DJP", "Coretax", "e-Faktur", "e-Bupot", "NPWP", "NPWP16", "NITKU",
        "KPP Pratama", "KPP Madya", "KPP Wajib Pajak Besar", "Pengusaha Kena Pajak", "PKP",
        "Dasar Pengenaan Pajak", "DPP", "DPP Nilai Lain", "PPN 11%", "PPN 12%", "PPnBM",
        "PPh 21", "PPh 22", "PPh 23", "PPh Final", "PPh Pasal 4 Ayat 2", "Materai 10000", "e-Meterai",
        "Purchase Order", "Delivery Order", "Goods Receipt", "Proforma Invoice", "Commercial Invoice",
        "Debit Note", "Credit Note", "Kwitansi", "Terbilang", "Lunas", "Jatuh Tempo", "NET 30 Days",
    ],
    "surat_pemerintahan": [
        "Kementerian Keuangan", "Kementerian Dalam Negeri", "Kementerian Hukum dan HAM",
        "Kementerian Kesehatan", "Kementerian Perhubungan", "Kementerian Ketenagakerjaan",
        "Pemerintah Provinsi", "Pemerintah Kota", "Pemerintah Kabupaten", "Dinas Kependudukan",
        "Kecamatan", "Kelurahan", "Desa", "Rukun Tetangga", "Rukun Warga",
        "Surat Keputusan", "Surat Tugas", "Surat Kuasa", "Surat Keterangan", "Surat Edaran",
        "Nota Dinas", "Memo Internal", "Berita Acara Serah Terima", "BAST", "Perihal", "Lampiran", "Tembusan",
        "Notaris", "PPAT", "Akta Pendirian", "Akta Perubahan", "AHU", "NIB", "OSS", "SIUP", "TDP",
    ],
    "imigrasi_paspor": [
        "Paspor", "Passport", "e-Paspor", "Paspor Biasa", "Paspor Elektronik", "Paspor Polikarbonat",
        "Paspor Diplomatik", "Paspor Dinas", "Paspor Republik Indonesia", "Republic of Indonesia",
        "Direktorat Jenderal Imigrasi", "Kementerian Imigrasi dan Pemasyarakatan", "Kantor Imigrasi",
        "Kanim", "Imigrasi", "Kewarganegaraan", "Nationality", "Indonesian", "Indonesia",
        "Kode Negara", "Country Code", "IDN", "Jenis", "Type", "No. Paspor", "Passport No.",
        "Nama Lengkap", "Full Name", "Tanggal Lahir", "Date of Birth", "Tempat Lahir", "Place of Birth",
        "Jenis Kelamin", "Kelamin", "Sex", "Tanggal Pengeluaran", "Date of Issue",
        "Tanggal Habis Berlaku", "Date of Expiry", "Nomor Registrasi", "No. Reg.",
        "Kantor yang Mengeluarkan", "Issuing Office", "Pemegang", "Holder", "Pengesahan", "Endorsement",
        "KITAS", "KITAP", "Visa", "Izin Tinggal Terbatas", "Izin Tinggal Tetap", "BAP", "TPI", "Non-TPI",
        "Klas I Khusus", "Kelas I Khusus", "Kelas I TPI", "Kelas II TPI", "Kelas III Non TPI",
        "Soekarno-Hatta", "Tanjung Priok", "Tanjung Perak", "Ngurah Rai", "Polonia", "Belawan", "Kualanamu",
        "Jakarta Pusat", "Jakarta Selatan", "Jakarta Barat", "Jakarta Timur", "Jakarta Utara",
        "Bandung", "Bogor", "Bekasi", "Depok", "Tangerang", "Karawang", "Cirebon", "Tasikmalaya", "Sukabumi",
        "Semarang", "Surakarta", "Solo", "Yogyakarta", "Pemalang", "Cilacap", "Pati", "Wonosobo",
        "Surabaya", "Malang", "Kediri", "Madiun", "Jember", "Blitar", "Pamekasan", "Ponorogo",
        "Denpasar", "Singaraja", "Mataram", "Sumbawa Besar", "Kupang", "Atambua", "Maumere", "Labuan Bajo",
        "Medan", "Pematangsiantar", "Sibolga", "Tanjung Balai Asahan", "Banda Aceh", "Lhokseumawe", "Sabang", "Meulaboh",
        "Padang", "Bukittinggi", "Agam", "Pekanbaru", "Dumai", "Bengkalis", "Siak", "Tembilahan", "Bagansiapiapi",
        "Batam", "Tanjung Pinang", "Tanjung Balai Karimun", "Ranai", "Tarempa", "Dabo Singkep",
        "Palembang", "Muara Enim", "Jambi", "Kuala Tungkal", "Kerinci", "Bengkulu", "Pangkalpinang", "Tanjung Pandan",
        "Bandar Lampung", "Kotabumi", "Kalianda",
        "Pontianak", "Singkawang", "Entikong", "Sambas", "Sanggau", "Putussibau", "Ketapang",
        "Palangkaraya", "Sampit", "Banjarmasin", "Batulicin", "Balikpapan", "Samarinda", "Tarakan", "Nunukan",
        "Makassar", "Parepare", "Palopo", "Kendari", "Baubau", "Palu", "Banggai", "Manado", "Bitung", "Kotamobagu", "Tahuna", "Gorontalo", "Polewali Mandar",
        "Ambon", "Tual", "Ternate", "Tobelo", "Jayapura", "Merauke", "Biak", "Timika", "Sorong", "Manokwari",
        "Paspor Merah Putih", "Paspor Biasa 48 Halaman", "Paspor Biasa 24 Halaman", "SPLP",
        "Surat Perjalanan Laksana Paspor", "Paspor Haji", "Paspor Umroh", "Machine Readable Zone", "MRZ",
        "Nusawungu", "Kalianda", "Lampung Selatan", "Metro", "Pringsewu", "Ciamis", "Garut", "Indramayu",
        "Subang", "Purwakarta", "Banyumas", "Purwokerto", "Kebumen", "Purworejo", "Magelang", "Klaten",
        "Sragen", "Kudus", "Jepara", "Gresik", "Sidoarjo", "Mojokerto", "Pasuruan", "Probolinggo", "Banyuwangi",
        "Badung", "Gianyar", "Tabanan", "Buleleng", "Lombok", "Sumbawa", "Ende", "Flores", "Minahasa",
    ],
    "kependudukan_kk": [
        "Kartu Keluarga", "Nomor KK", "No. KK", "Nama Kepala Keluarga", "Kepala Keluarga",
        "Dinas Kependudukan dan Pencatatan Sipil", "Disdukcapil", "Dukcapil", "Direktorat Jenderal Kependudukan",
        "Desa/Kelurahan", "Kelurahan", "Desa", "Kecamatan", "Kabupaten/Kota", "Kode Pos", "Provinsi",
        "Rukun Tetangga", "Rukun Warga", "RT/RW", "Dikeluarkan Tanggal", "Lembar", "Tanda Tangan/Cap Jempol",
        "Nama Lengkap", "NIK", "Jenis Kelamin", "Laki-Laki", "Perempuan", "Tempat Lahir", "Tanggal Lahir",
        "Agama", "Islam", "Kristen", "Katolik", "Hindu", "Buddha", "Khonghucu", "Kepercayaan Terhadap Tuhan YME",
        "Pendidikan", "Tidak/Belum Sekolah", "Belum Tamat SD/Sederajat", "Tamat SD/Sederajat",
        "SLTP/Sederajat", "SLTA/Sederajat", "Diploma I/II", "Akademi/Diploma III/Sarjana Muda",
        "Diploma IV/Strata I", "Strata II", "Strata III",
        "Jenis Pekerjaan", "Belum/Tidak Bekerja", "Mengurus Rumah Tangga", "Pelajar/Mahasiswa", "Pensiunan",
        "Pegawai Negeri Sipil", "PNS", "Tentara Nasional Indonesia", "TNI", "Kepolisian RI", "POLRI",
        "Perdagangan", "Petani/Pekebun", "Peternak", "Nelayan/Perikanan", "Industri", "Konstruksi", "Transportasi",
        "Karyawan Swasta", "Karyawan BUMN", "Karyawan BUMD", "Karyawan Honorer", "Buruh Harian Lepas",
        "Buruh Tani/Perkebunan", "Wiraswasta", "Pedagang", "Guru", "Dosen", "Dokter", "Bidan", "Perawat", "Notaris",
        "Status Perkawinan", "Belum Kawin", "Kawin", "Kawin Tercatat", "Kawin Belum Tercatat", "Cerai Hidup", "Cerai Mati",
        "Status Hubungan Dalam Keluarga", "Suami", "Isteri", "Istri", "Anak", "Menantu", "Cucu", "Orang Tua", "Mertua", "Famili Lain",
        "Kewarganegaraan", "WNI", "WNA", "Dokumen Imigrasi", "No. Paspor", "No. KITAS/KITAP", "Nama Orang Tua", "Ayah", "Ibu",
    ],
    "medis_lab": [
        "Hemoglobin", "Leukosit", "Trombosit", "Eritrosit", "Hematokrit", "LED",
        "Gula Darah Puasa", "Gula Darah Sewaktu", "HbA1c", "Kolesterol Total", "LDL", "HDL", "Trigliserida",
        "Asam Urat", "Ureum", "Kreatinin", "SGOT", "SGPT", "Bilirubin", "Urinalisis",
        "Paracetamol", "Amoxicillin", "Cefadroxil", "Omeprazole", "Metformin", "Amlodipine", "Simvastatin",
        "Aturan Pakai", "Sesudah Makan", "Sebelum Makan", "3x1 Tablet", "2x1 Kapsul", "Nomor SIP",
    ],
}


def enrich_indonesian_knowledge(actor: str = "system_pack") -> Dict[str, Any]:
    """Idempotently enrich Templates, Learning Rules, and Vocabulary for all existing Indonesian classes."""
    existing_classes = {
        str(c.get("code") or "").strip().lower()
        for c in list_document_classes(active_only=False)
        if c.get("code")
    }

    tpl_added = 0
    tpl_skipped = 0
    lr_added = 0
    lr_skipped = 0
    vocab_added = 0
    vocab_skipped = 0

    with get_conn() as conn:
        with conn.cursor() as cur:
            # 1. Enrich document_templates (only for existing classes)
            cur.execute("SELECT LOWER(name) AS lname, LOWER(doc_type) AS ldt FROM document_templates")
            existing_tpls = {(r["lname"], r["ldt"]) for r in cur.fetchall()}

            for tpl in INDONESIAN_TEMPLATES:
                dt = tpl["doc_type"].strip().lower()
                if existing_classes and dt not in existing_classes:
                    tpl_skipped += 1
                    continue
                key = (tpl["name"].strip().lower(), dt)
                if key in existing_tpls:
                    tpl_skipped += 1
                    continue
                cur.execute(
                    """
                    INSERT INTO document_templates (name, doc_type, match_keywords, fields_schema, is_active, created_by)
                    VALUES (%s, %s, %s, %s::jsonb, TRUE, %s)
                    """,
                    (
                        tpl["name"],
                        dt,
                        tpl["match_keywords"],
                        json.dumps(tpl["fields_schema"], ensure_ascii=False),
                        actor,
                    ),
                )
                existing_tpls.add(key)
                tpl_added += 1

            # 2. Enrich learned_corrections (approved Indonesian OCR typo rules)
            cur.execute(
                """
                SELECT LOWER(doc_type) AS dt, LOWER(field_name) AS fn, LOWER(raw_value) AS rv
                FROM learned_corrections
                """
            )
            existing_lr = {(r["dt"], r["fn"], r["rv"]) for r in cur.fetchall()}

            for dt, fn, raw_v, corr_v in INDONESIAN_LEARNING_RULES:
                dt_l = dt.strip().lower()
                if dt_l != "all" and existing_classes and dt_l not in existing_classes:
                    lr_skipped += 1
                    continue
                k = (dt_l, fn.strip().lower(), raw_v.strip().lower())
                if k in existing_lr:
                    lr_skipped += 1
                    continue
                cur.execute(
                    """
                    INSERT INTO learned_corrections
                        (doc_type, field_name, raw_value, corrected_value, status, created_by, approved_by, approved_at)
                    VALUES (%s, %s, %s, %s, 'approved', %s, %s, NOW())
                    """,
                    (dt_l, fn.strip().lower(), raw_v, corr_v, actor, actor),
                )
                existing_lr.add(k)
                lr_added += 1

            # 3. Enrich custom_vocabulary (unique by word)
            cur.execute("SELECT LOWER(word) AS w FROM custom_vocabulary")
            existing_voc = {r["w"] for r in cur.fetchall()}

            for cat, words in INDONESIAN_VOCABULARY.items():
                cat_l = cat.strip().lower()
                for w in words:
                    w_clean = str(w or "").strip()
                    if not w_clean:
                        continue
                    k = w_clean.lower()
                    if k in existing_voc:
                        vocab_skipped += 1
                        continue
                    cur.execute(
                        """
                        INSERT INTO custom_vocabulary (word, category, created_by)
                        VALUES (%s, %s, %s)
                        ON CONFLICT (word) DO NOTHING
                        """,
                        (w_clean, cat_l, actor),
                    )
                    existing_voc.add(k)
                    vocab_added += 1

        conn.commit()

    return {
        "status": "enriched",
        "classes_covered": len(existing_classes),
        "templates_added": tpl_added,
        "templates_skipped": tpl_skipped,
        "learning_rules_added": lr_added,
        "learning_rules_skipped": lr_skipped,
        "vocabulary_added": vocab_added,
        "vocabulary_skipped": vocab_skipped,
    }
