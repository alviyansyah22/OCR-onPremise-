"""Idempotent enterprise knowledge seeder for OCR On-Premise.

Injects comprehensive Indonesian domain data into:
  1. Document Classes (all 21 structured & unstructured document types)
  2. Learning Center (65+ approved typo correction rules across all doc types)
  3. Custom Vocabulary / Kamus Lokal (180+ domain words for offline word-splitter)
  4. Visual Template Layouts (14 standard proportional ROI templates, preserving existing user templates)
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.db import (
    add_vocabulary_words,
    create_document_template,
    list_document_classes,
    list_document_templates,
    list_learned_corrections,
    list_vocabulary,
    sync_standard_document_classes,
    upsert_learned_correction,
)
from app.id_datasets import invalidate_vocab_cache


# ---------------------------------------------------------------------------
# 1. Learning Center Rules (doc_type, field_name, raw_value, corrected_value)
# ---------------------------------------------------------------------------

LEARNING_RULES = [
    # KTP / SIM / KK / Identitas
    ("ktp", "*", "LAKHLAKI", "LAKI-LAKI"),
    ("ktp", "*", "LAKI LAKI", "LAKI-LAKI"),
    ("ktp", "*", "LAK1-LAK1", "LAKI-LAKI"),
    ("ktp", "*", "PEREMPUA ", "PEREMPUAN "),
    ("ktp", "*", "BELUM KAWN", "BELUM KAWIN"),
    ("ktp", "*", "BELUM KAWlN", "BELUM KAWIN"),
    ("ktp", "*", "PELAJARA/MAHASISWA", "PELAJAR/MAHASISWA"),
    ("ktp", "*", "PELAJAR/MAHASISW", "PELAJAR/MAHASISWA"),
    ("ktp", "*", "MENGURUS RUMAH TANGG", "MENGURUS RUMAH TANGGA"),
    ("ktp", "*", "KARYAWAN SWAST", "KARYAWAN SWASTA"),
    ("ktp", "*", "BELUM/TIDAK BEKERJ", "BELUM/TIDAK BEKERJA"),
    ("ktp", "*", "SEUMUR HIDU", "SEUMUR HIDUP"),
    ("ktp", "*", "SUM BAWA", "SUMBAWA"),
    ("ktp", "*", "Termpat/TgiLahir", "Tempat/Tgl Lahir"),
    ("ktp", "*", "StatPerkawinan", "Status Perkawinan"),
    ("ktp", "*", "KelDesa", "Kel/Desa"),
    ("ktp", "*", "Kewarganegaran", "Kewarganegaraan"),
    ("kk", "*", "Narna Kepala Keluarga", "Nama Kepala Keluarga"),
    ("kk", "*", "Desa/Kelurhan", "Desa/Kelurahan"),
    ("kk", "*", "Kecarnatan", "Kecamatan"),
    ("kk", "*", "Kabupaten/Kta", "Kabupaten/Kota"),
    ("kk", "*", "Provnsi", "Provinsi"),
    ("sim", "*", "SURAT IZIN MENGEMUD", "SURAT IZIN MENGEMUDI"),
    ("sim", "*", "KEPOLISIAN NEGAR", "KEPOLISIAN NEGARA"),
    ("paspor", "*", "Kewarganegaran", "Kewarganegaraan"),
    ("paspor", "*", "Tgl Pengeluran", "Tgl Pengeluaran"),
    ("paspor", "*", "Tgl Habis Berlak", "Tgl Habis Berlaku"),
    # NPWP & Faktur Pajak
    ("npwp", "*", "DIREKTORAT JENDERAL PAJA", "DIREKTORAT JENDERAL PAJAK"),
    ("npwp", "*", "Narna Wajib Pajak", "Nama Wajib Pajak"),
    ("npwp", "*", "KPP PRATAM", "KPP PRATAMA"),
    ("faktur_pajak", "*", "Faktr Pajak", "Faktur Pajak"),
    ("faktur_pajak", "*", "Pengusaha Kena Paja", "Pengusaha Kena Pajak"),
    ("faktur_pajak", "*", "Dasar Pengenaan Paja", "Dasar Pengenaan Pajak"),
    ("faktur_pajak", "*", "Harga Jual / Penggantia", "Harga Jual / Penggantian"),
    ("faktur_pajak", "*", "Dikurangi Potongan Harg", "Dikurangi Potongan Harga"),
    ("faktur_pajak", "*", "Dikurangi Uang Muk", "Dikurangi Uang Muka"),
    # Invoice, Kwitansi & Struk Belanja
    ("invoice", "*", "Invoce No", "Invoice No"),
    ("invoice", "*", "No. Invoce", "No. Invoice"),
    ("invoice", "*", "Subtota1", "Subtotal"),
    ("invoice", "*", "Grand Tota1", "Grand Total"),
    ("invoice", "*", "Jatuh Ternpo", "Jatuh Tempo"),
    ("invoice", "*", "Tgl. Pernbayaran", "Tgl. Pembayaran"),
    ("invoice", "*", "Terbilng", "Terbilang"),
    ("kwitansi", "*", "No Kwltansi", "No Kwitansi"),
    ("kwitansi", "*", "Telah Terirna Dari", "Telah Terima Dari"),
    ("kwitansi", "*", "Uang Sejurnlah", "Uang Sejumlah"),
    ("kwitansi", "*", "Untuk Pernbayaran", "Untuk Pembayaran"),
    ("struk_belanja", "*", "Kembalia", "Kembalian"),
    ("struk_belanja", "*", "Tota1 Bayar", "Total Bayar"),
    ("struk_belanja", "*", "Terima Kaslh", "Terima Kasih"),
    # Bond & Rekening Koran
    ("bond", "*", "Bank Garans", "Bank Garansi"),
    ("bond", "*", "Jaminan Pelaksanaa", "Jaminan Pelaksanaan"),
    ("bond", "*", "Jaminan Penawara", "Jaminan Penawaran"),
    ("rekening_koran", "*", "Rekening Kora", "Rekening Koran"),
    ("rekening_koran", "*", "Saldo Awa1", "Saldo Awal"),
    ("rekening_koran", "*", "Saldo Akhi", "Saldo Akhir"),
    ("rekening_koran", "*", "Mutasi Kredi", "Mutasi Kredit"),
    # Kontrak, Akta & Surat Jalan
    ("kontrak", "*", "Pihak Pertarna", "Pihak Pertama"),
    ("kontrak", "*", "Pihak Kedu", "Pihak Kedua"),
    ("kontrak", "*", "Perjanjian Kerjasam", "Perjanjian Kerjasama"),
    ("akta", "*", "Kutipan Akt", "Kutipan Akta"),
    ("akta", "*", "Akta Pendiria", "Akta Pendirian"),
    ("surat_jalan", "*", "Surat Jala", "Surat Jalan"),
    ("surat_jalan", "*", "Delivery Orde", "Delivery Order"),
    # Medis (Resep Obat & Hasil Lab) & Manual Teknis
    ("resep_obat", "*", "Aturan Paka", "Aturan Pakai"),
    ("resep_obat", "*", "Paracetarno1", "Paracetamol"),
    ("resep_obat", "*", "Amoxicilli", "Amoxicillin"),
    ("hasil_lab", "*", "Hasil Laboratoriu", "Hasil Laboratorium"),
    ("hasil_lab", "*", "Nilai Rujuka", "Nilai Rujukan"),
    ("hasil_lab", "*", "Hemoglobi", "Hemoglobin"),
    ("hasil_lab", "*", "Kolestero", "Kolesterol"),
    ("hasil_lab", "*", "Trigliserid", "Trigliserida"),
    ("manual_teknis", "*", "Spesifikas", "Spesifikasi"),
    ("manual_teknis", "*", "Peringata", "Peringatan"),
    # Global ('all') common Indonesian OCR typos
    ("all", "*", "Alarnat", "Alamat"),
    ("all", "*", "Tangga1", "Tanggal"),
    ("all", "*", "Nornor", "Nomor"),
    ("all", "*", "Jurnlah", "Jumlah"),
    ("all", "*", "Tanda Tanga", "Tanda Tangan"),
    ("all", "*", "Matera1", "Materai"),
]


# ---------------------------------------------------------------------------
# 2. Custom Vocabulary / Kamus Lokal by Category
# ---------------------------------------------------------------------------

VOCABULARY_BY_CATEGORY = {
    "wilayah": [
        "SUMBAWA", "LOMBOK", "MATARAM", "SETELUK", "TAPIR", "CIBUNTU", "CIBITUNG",
        "SUNTER", "PRIOK", "KELAPA", "GADING", "KEMAYORAN", "SETIABUDI", "KEBAYORAN",
        "BINTARO", "SERPONG", "CIKARANG", "KARAWANG", "BEKASI", "TANGERANG", "DEPOK",
        "BOGOR", "BANDUNG", "CIMAHI", "SEMARANG", "SOLO", "SURAKARTA", "YOGYAKARTA",
        "SLEMAN", "BANTUL", "SURABAYA", "SIDOARJO", "GRESIK", "MALANG", "KEDIRI",
        "DENPASAR", "BADUNG", "MEDAN", "DELISERDANG", "PALEMBANG", "OGAN", "KOMERING",
        "LAMPUNG", "NATAR", "PEKANBARU", "BATAM", "PADANG", "MAKASSAR", "TAMALANREA",
        "MANADO", "BALIKPAPAN", "SAMARINDA", "BANJARMASIN", "PONTIANAK", "JAYAPURA",
    ],
    "identitas": [
        "PROVINSI", "KABUPATEN", "KECAMATAN", "KELURAHAN", "KEWARGANEGARAAN",
        "PERKAWINAN", "PEKERJAAN", "PENGEMUDI", "KEPOLISIAN", "KORLANTAS", "SATPAS",
        "IMIGRASI", "PASPOR", "DUKCAPIL", "PENCATATAN", "NOTARIS", "KELAHIRAN",
        "WIRASWASTA", "MAHASISWA", "KARYAWAN", "SWASTA", "PENSIUNAN", "PEREMPUAN",
    ],
    "pajak_keuangan": [
        "DIREKTORAT", "JENDERAL", "PRATAMA", "FAKTUR", "INVOICE", "KWITANSI",
        "KUITANSI", "SUBTOTAL", "DISKON", "POTONGAN", "MATERAI", "METERAI",
        "TERBILANG", "PENGENAAN", "PENGGANTIAN", "PENGUSAHA", "PEMBELI", "PENERIMA",
        "PENYERAHAN", "PEMBAYARAN", "TAGIHAN", "PELUNASAN", "KEMBALIAN", "KASIR",
        "MERCHANT", "DISCOUNT", "RECEIPT", "STATEMENT", "BALANCE", "TAXABLE",
    ],
    "perbankan": [
        "REKENING", "KORAN", "MUTASI", "SALDO", "KREDIT", "DEBET", "TRANSFER",
        "MANDIRI", "PERMATA", "DANAMON", "MAYBANK", "SINARMAS", "GARANSI", "SURETY",
        "OBLIGASI", "JAMINAN", "PRINCIPAL", "BENEFICIARY", "PERFORMANCE", "PENAWARAN",
        "PELAKSANAAN", "PEMELIHARAAN", "ASURANSI", "PENJAMINAN",
    ],
    "hukum_kontrak": [
        "PERJANJIAN", "KERJASAMA", "KONTRAK", "ADDENDUM", "MEMORANDUM", "AKTA",
        "PENDIRIAN", "PERUBAHAN", "PENGESAHAN", "KEPUTUSAN", "KUASA", "BERITA",
        "ACARA", "SERAH", "TERIMA", "PERIHAL", "LAMPIRAN", "TEMBUSAN", "DIREKTUR",
        "KOMISARIS", "PENANDATANGANAN", "BERLAKU", "JANGKA", "WAKTU",
    ],
    "logistik": [
        "DELIVERY", "ORDER", "PENGIRIM", "EKSPEDISI", "KARGO", "GUDANG", "WAREHOUSE",
        "PACKING", "CONSIGNEE", "SHIPPER", "MANIFEST", "KENDARAAN", "NOPOL", "SUPIR",
        "KUANTUM", "SATUAN", "PARTNO", "BRACKET", "CARRIER", "SUPPORT",
    ],
    "medis_lab": [
        "LABORATORIUM", "HEMOGLOBIN", "LEUKOSIT", "TROMBOSIT", "ERITROSIT",
        "HEMATOKRIT", "KOLESTEROL", "TRIGLISERIDA", "GLUKOSA", "KREATININ",
        "UREUM", "BILIRUBIN", "PATOLOGI", "RADIOLOGI", "DOKTER", "APOTEK", "KLINIK",
        "PASIEN", "DIAGNOSA", "RESEP", "PARACETAMOL", "AMOXICILLIN", "CEFIXIME",
        "OMEPRAZOLE", "METFORMIN", "AMLODIPINE", "ATORVASTATIN", "IBUPROFEN",
        "CETIRIZINE", "TABLET", "KAPSUL", "SIRUP", "RUJUKAN", "NORMAL",
    ],
    "teknis_sop": [
        "MANUAL", "TEKNIS", "SPESIFIKASI", "DATASHEET", "OPERASIONAL", "PROSEDUR",
        "INSTALASI", "KALIBRASI", "PEMELIHARAAN", "TROUBLESHOOTING", "PERINGATAN",
        "KESELAMATAN", "TEGANGAN", "FREKUENSI", "KAPASITAS", "TEMPERATUR", "REVISI",
        "DIAGRAM", "KOMPONEN", "GARANSI", "SERTIFIKASI",
    ],
    "nama": [
        "FERIAWAN", "LUKMAN", "SUPRAN", "SANTOSO", "WIJAYA", "KUSUMA", "HENDRA",
        "AMINAH", "MARLINA", "HARTONO", "FAUZI", "PRATAMA", "NUGROHO", "SAPUTRA",
        "WIBOWO", "SETIAWAN", "HIDAYAT", "RAMADHAN", "KURNIAWAN", "PERMANA",
        "CEMARA", "NUSANTARA", "SEJAHTERA", "SENTOSA", "DAIHATSU", "FUJISEAT",
    ],
}


# ---------------------------------------------------------------------------
# 3. Standard Ready-to-Use Visual Template Layouts
#    NOTE: match_keywords=[] so generic reference templates never accidentally
#    hijack a custom vendor layout; users can select them directly in dropdown
#    or customize/add vendor keywords in Admin CMS -> Template Layout!
# ---------------------------------------------------------------------------

STANDARD_TEMPLATES = [
    {
        "name": "[Standar] e-KTP Nasional Indonesia",
        "doc_type": "ktp",
        "match_keywords": [],
        "fields_schema": [
            {"name": "provinsi", "x1": 0.15, "y1": 0.03, "x2": 0.82, "y2": 0.10, "field_type": "text"},
            {"name": "kabupaten_kota", "x1": 0.15, "y1": 0.09, "x2": 0.82, "y2": 0.16, "field_type": "text"},
            {"name": "nik", "x1": 0.22, "y1": 0.17, "x2": 0.72, "y2": 0.26, "field_type": "text"},
            {"name": "nama", "x1": 0.24, "y1": 0.26, "x2": 0.70, "y2": 0.33, "field_type": "text"},
            {"name": "tempat_tgl_lahir", "x1": 0.24, "y1": 0.33, "x2": 0.70, "y2": 0.40, "field_type": "text"},
            {"name": "jenis_kelamin", "x1": 0.24, "y1": 0.39, "x2": 0.54, "y2": 0.46, "field_type": "text"},
            {"name": "gol_darah", "x1": 0.58, "y1": 0.39, "x2": 0.73, "y2": 0.46, "field_type": "text"},
            {"name": "alamat", "x1": 0.24, "y1": 0.46, "x2": 0.70, "y2": 0.53, "field_type": "text"},
            {"name": "rt_rw", "x1": 0.24, "y1": 0.52, "x2": 0.56, "y2": 0.59, "field_type": "text"},
            {"name": "kel_desa", "x1": 0.24, "y1": 0.58, "x2": 0.68, "y2": 0.65, "field_type": "text"},
            {"name": "kecamatan", "x1": 0.24, "y1": 0.64, "x2": 0.68, "y2": 0.71, "field_type": "text"},
            {"name": "agama", "x1": 0.24, "y1": 0.70, "x2": 0.52, "y2": 0.77, "field_type": "text"},
            {"name": "status_perkawinan", "x1": 0.24, "y1": 0.76, "x2": 0.68, "y2": 0.83, "field_type": "text"},
            {"name": "pekerjaan", "x1": 0.24, "y1": 0.82, "x2": 0.68, "y2": 0.89, "field_type": "text"},
            {"name": "kewarganegaraan", "x1": 0.24, "y1": 0.87, "x2": 0.56, "y2": 0.93, "field_type": "text"},
            {"name": "berlaku_hingga", "x1": 0.24, "y1": 0.92, "x2": 0.66, "y2": 0.98, "field_type": "text"},
        ],
    },
    {
        "name": "[Standar] Kartu NPWP DJP",
        "doc_type": "npwp",
        "match_keywords": [],
        "fields_schema": [
            {"name": "no_npwp", "x1": 0.08, "y1": 0.30, "x2": 0.85, "y2": 0.43, "field_type": "text"},
            {"name": "nama_wajib_pajak", "x1": 0.08, "y1": 0.43, "x2": 0.88, "y2": 0.54, "field_type": "text"},
            {"name": "nik_npwp16", "x1": 0.08, "y1": 0.53, "x2": 0.75, "y2": 0.61, "field_type": "text"},
            {"name": "alamat", "x1": 0.08, "y1": 0.61, "x2": 0.88, "y2": 0.80, "field_type": "text"},
            {"name": "kpp", "x1": 0.08, "y1": 0.80, "x2": 0.72, "y2": 0.91, "field_type": "text"},
            {"name": "tanggal_terdaftar", "x1": 0.62, "y1": 0.84, "x2": 0.96, "y2": 0.95, "field_type": "date"},
        ],
    },
    {
        "name": "[Standar] Kartu Keluarga (KK) Dukcapil",
        "doc_type": "kk",
        "match_keywords": [],
        "fields_schema": [
            {"name": "no_kk", "x1": 0.32, "y1": 0.08, "x2": 0.68, "y2": 0.14, "field_type": "text"},
            {"name": "nama_kepala_keluarga", "x1": 0.22, "y1": 0.15, "x2": 0.54, "y2": 0.19, "field_type": "text"},
            {"name": "alamat", "x1": 0.22, "y1": 0.19, "x2": 0.54, "y2": 0.23, "field_type": "text"},
            {"name": "rt_rw", "x1": 0.22, "y1": 0.23, "x2": 0.42, "y2": 0.27, "field_type": "text"},
            {"name": "kode_pos", "x1": 0.22, "y1": 0.27, "x2": 0.42, "y2": 0.31, "field_type": "text"},
            {"name": "desa_kelurahan", "x1": 0.68, "y1": 0.15, "x2": 0.95, "y2": 0.19, "field_type": "text"},
            {"name": "kecamatan", "x1": 0.68, "y1": 0.19, "x2": 0.95, "y2": 0.23, "field_type": "text"},
            {"name": "kabupaten_kota", "x1": 0.68, "y1": 0.23, "x2": 0.95, "y2": 0.27, "field_type": "text"},
            {"name": "provinsi", "x1": 0.68, "y1": 0.27, "x2": 0.95, "y2": 0.31, "field_type": "text"},
        ],
    },
    {
        "name": "[Standar] SIM Nasional Korlantas",
        "doc_type": "sim",
        "match_keywords": [],
        "fields_schema": [
            {"name": "golongan_sim", "x1": 0.78, "y1": 0.12, "x2": 0.95, "y2": 0.24, "field_type": "text"},
            {"name": "no_sim", "x1": 0.50, "y1": 0.22, "x2": 0.94, "y2": 0.30, "field_type": "text"},
            {"name": "nama", "x1": 0.32, "y1": 0.31, "x2": 0.88, "y2": 0.39, "field_type": "text"},
            {"name": "tempat_tgl_lahir", "x1": 0.32, "y1": 0.39, "x2": 0.88, "y2": 0.47, "field_type": "text"},
            {"name": "gol_darah", "x1": 0.32, "y1": 0.47, "x2": 0.60, "y2": 0.54, "field_type": "text"},
            {"name": "alamat", "x1": 0.32, "y1": 0.54, "x2": 0.90, "y2": 0.68, "field_type": "text"},
            {"name": "pekerjaan", "x1": 0.32, "y1": 0.68, "x2": 0.80, "y2": 0.76, "field_type": "text"},
            {"name": "polda_penerbit", "x1": 0.32, "y1": 0.76, "x2": 0.74, "y2": 0.84, "field_type": "text"},
            {"name": "berlaku_hingga", "x1": 0.66, "y1": 0.84, "x2": 0.95, "y2": 0.94, "field_type": "date"},
        ],
    },
    {
        "name": "[Standar] Paspor RI (Bio Page + MRZ)",
        "doc_type": "paspor",
        "match_keywords": [],
        "fields_schema": [
            {"name": "jenis_paspor", "x1": 0.32, "y1": 0.14, "x2": 0.44, "y2": 0.21, "field_type": "text"},
            {"name": "kode_negara", "x1": 0.46, "y1": 0.14, "x2": 0.60, "y2": 0.21, "field_type": "text"},
            {"name": "no_paspor", "x1": 0.64, "y1": 0.14, "x2": 0.95, "y2": 0.22, "field_type": "text"},
            {"name": "nama_lengkap", "x1": 0.32, "y1": 0.23, "x2": 0.94, "y2": 0.31, "field_type": "text"},
            {"name": "kewarganegaraan", "x1": 0.32, "y1": 0.32, "x2": 0.68, "y2": 0.39, "field_type": "text"},
            {"name": "tanggal_lahir", "x1": 0.32, "y1": 0.40, "x2": 0.62, "y2": 0.47, "field_type": "date"},
            {"name": "tempat_lahir", "x1": 0.32, "y1": 0.48, "x2": 0.68, "y2": 0.55, "field_type": "text"},
            {"name": "tanggal_pengeluaran", "x1": 0.32, "y1": 0.56, "x2": 0.62, "y2": 0.63, "field_type": "date"},
            {"name": "tanggal_habis_berlaku", "x1": 0.64, "y1": 0.56, "x2": 0.95, "y2": 0.63, "field_type": "date"},
            {"name": "mrz_line_1", "x1": 0.03, "y1": 0.80, "x2": 0.97, "y2": 0.89, "field_type": "text"},
            {"name": "mrz_line_2", "x1": 0.03, "y1": 0.89, "x2": 0.97, "y2": 0.98, "field_type": "text"},
        ],
    },
    {
        "name": "[Standar] e-Faktur Pajak DJP",
        "doc_type": "faktur_pajak",
        "match_keywords": [],
        "fields_schema": [
            {"name": "kode_nomor_seri", "x1": 0.38, "y1": 0.07, "x2": 0.88, "y2": 0.12, "field_type": "text"},
            {"name": "nama_pkp_penjual", "x1": 0.18, "y1": 0.15, "x2": 0.90, "y2": 0.19, "field_type": "text"},
            {"name": "alamat_pkp_penjual", "x1": 0.18, "y1": 0.19, "x2": 0.90, "y2": 0.24, "field_type": "text"},
            {"name": "npwp_pkp_penjual", "x1": 0.18, "y1": 0.24, "x2": 0.65, "y2": 0.28, "field_type": "text"},
            {"name": "nama_pembeli", "x1": 0.18, "y1": 0.31, "x2": 0.90, "y2": 0.35, "field_type": "text"},
            {"name": "alamat_pembeli", "x1": 0.18, "y1": 0.35, "x2": 0.90, "y2": 0.40, "field_type": "text"},
            {"name": "npwp_pembeli", "x1": 0.18, "y1": 0.40, "x2": 0.65, "y2": 0.44, "field_type": "text"},
            {"name": "dasar_pengenaan_pajak", "x1": 0.68, "y1": 0.68, "x2": 0.95, "y2": 0.73, "field_type": "number"},
            {"name": "total_ppn", "x1": 0.68, "y1": 0.73, "x2": 0.95, "y2": 0.78, "field_type": "number"},
            {"name": "total_ppnbm", "x1": 0.68, "y1": 0.78, "x2": 0.95, "y2": 0.82, "field_type": "number"},
        ],
    },
    {
        "name": "[Standar] Invoice Korporat Umum",
        "doc_type": "invoice",
        "match_keywords": [],
        "fields_schema": [
            {"name": "merchant_or_header", "x1": 0.04, "y1": 0.03, "x2": 0.52, "y2": 0.10, "field_type": "text"},
            {"name": "invoice_number", "x1": 0.58, "y1": 0.08, "x2": 0.95, "y2": 0.14, "field_type": "text"},
            {"name": "date", "x1": 0.58, "y1": 0.14, "x2": 0.95, "y2": 0.19, "field_type": "date"},
            {"name": "buyer_name", "x1": 0.04, "y1": 0.16, "x2": 0.52, "y2": 0.23, "field_type": "text"},
            {"name": "subtotal", "x1": 0.65, "y1": 0.72, "x2": 0.95, "y2": 0.77, "field_type": "number"},
            {"name": "tax", "x1": 0.65, "y1": 0.77, "x2": 0.95, "y2": 0.82, "field_type": "number"},
            {"name": "total", "x1": 0.65, "y1": 0.82, "x2": 0.95, "y2": 0.88, "field_type": "number"},
        ],
    },
    {
        "name": "[Standar] Kwitansi Pembayaran Indonesia",
        "doc_type": "kwitansi",
        "match_keywords": [],
        "fields_schema": [
            {"name": "no_kwitansi", "x1": 0.28, "y1": 0.10, "x2": 0.70, "y2": 0.18, "field_type": "text"},
            {"name": "telah_terima_dari", "x1": 0.28, "y1": 0.20, "x2": 0.92, "y2": 0.30, "field_type": "text"},
            {"name": "uang_sejumlah_terbilang", "x1": 0.28, "y1": 0.31, "x2": 0.92, "y2": 0.44, "field_type": "text"},
            {"name": "untuk_pembayaran", "x1": 0.28, "y1": 0.46, "x2": 0.92, "y2": 0.64, "field_type": "text"},
            {"name": "nominal", "x1": 0.12, "y1": 0.70, "x2": 0.50, "y2": 0.84, "field_type": "number"},
            {"name": "tanggal", "x1": 0.58, "y1": 0.66, "x2": 0.94, "y2": 0.74, "field_type": "date"},
            {"name": "penerima", "x1": 0.58, "y1": 0.82, "x2": 0.94, "y2": 0.93, "field_type": "text"},
        ],
    },
    {
        "name": "[Standar] Surat Jalan / Delivery Order",
        "doc_type": "surat_jalan",
        "match_keywords": [],
        "fields_schema": [
            {"name": "pengirim", "x1": 0.04, "y1": 0.04, "x2": 0.50, "y2": 0.12, "field_type": "text"},
            {"name": "no_surat_jalan", "x1": 0.58, "y1": 0.08, "x2": 0.95, "y2": 0.14, "field_type": "text"},
            {"name": "tanggal", "x1": 0.58, "y1": 0.14, "x2": 0.95, "y2": 0.20, "field_type": "date"},
            {"name": "no_po", "x1": 0.58, "y1": 0.20, "x2": 0.95, "y2": 0.26, "field_type": "text"},
            {"name": "penerima", "x1": 0.04, "y1": 0.16, "x2": 0.52, "y2": 0.25, "field_type": "text"},
        ],
    },
    {
        "name": "[Standar] Struk Belanja Thermal POS",
        "doc_type": "struk_belanja",
        "match_keywords": [],
        "fields_schema": [
            {"name": "nama_toko", "x1": 0.08, "y1": 0.02, "x2": 0.92, "y2": 0.12, "field_type": "text"},
            {"name": "tanggal_waktu", "x1": 0.05, "y1": 0.15, "x2": 0.95, "y2": 0.23, "field_type": "date"},
            {"name": "subtotal", "x1": 0.45, "y1": 0.65, "x2": 0.95, "y2": 0.72, "field_type": "number"},
            {"name": "total_bayar", "x1": 0.45, "y1": 0.72, "x2": 0.95, "y2": 0.80, "field_type": "number"},
            {"name": "kembalian", "x1": 0.45, "y1": 0.80, "x2": 0.95, "y2": 0.88, "field_type": "number"},
        ],
    },
    {
        "name": "[Standar] Rekening Koran Bank",
        "doc_type": "rekening_koran",
        "match_keywords": [],
        "fields_schema": [
            {"name": "nama_bank", "x1": 0.04, "y1": 0.02, "x2": 0.45, "y2": 0.09, "field_type": "text"},
            {"name": "nama_pemilik", "x1": 0.04, "y1": 0.10, "x2": 0.52, "y2": 0.16, "field_type": "text"},
            {"name": "no_rekening", "x1": 0.56, "y1": 0.08, "x2": 0.95, "y2": 0.14, "field_type": "text"},
            {"name": "periode_mutasi", "x1": 0.56, "y1": 0.14, "x2": 0.95, "y2": 0.20, "field_type": "text"},
            {"name": "saldo_awal", "x1": 0.58, "y1": 0.82, "x2": 0.95, "y2": 0.87, "field_type": "number"},
            {"name": "saldo_akhir", "x1": 0.58, "y1": 0.88, "x2": 0.95, "y2": 0.94, "field_type": "number"},
        ],
    },
    {
        "name": "[Standar] Bond / Bank Garansi",
        "doc_type": "bond",
        "match_keywords": [],
        "fields_schema": [
            {"name": "penerbit_bank_asuransi", "x1": 0.05, "y1": 0.04, "x2": 0.75, "y2": 0.12, "field_type": "text"},
            {"name": "no_bond", "x1": 0.25, "y1": 0.14, "x2": 0.78, "y2": 0.20, "field_type": "text"},
            {"name": "principal_terjamin", "x1": 0.25, "y1": 0.26, "x2": 0.90, "y2": 0.34, "field_type": "text"},
            {"name": "beneficiary_penerima", "x1": 0.25, "y1": 0.36, "x2": 0.90, "y2": 0.44, "field_type": "text"},
            {"name": "nilai_jaminan", "x1": 0.25, "y1": 0.48, "x2": 0.88, "y2": 0.56, "field_type": "number"},
            {"name": "tanggal_jatuh_tempo", "x1": 0.25, "y1": 0.60, "x2": 0.78, "y2": 0.67, "field_type": "date"},
        ],
    },
    {
        "name": "[Standar] Hasil Laboratorium Medis",
        "doc_type": "hasil_lab",
        "match_keywords": [],
        "fields_schema": [
            {"name": "nama_lab_rs", "x1": 0.05, "y1": 0.02, "x2": 0.75, "y2": 0.10, "field_type": "text"},
            {"name": "no_lab_rm", "x1": 0.56, "y1": 0.11, "x2": 0.94, "y2": 0.16, "field_type": "text"},
            {"name": "tanggal_periksa", "x1": 0.56, "y1": 0.16, "x2": 0.94, "y2": 0.21, "field_type": "date"},
            {"name": "nama_pasien", "x1": 0.14, "y1": 0.11, "x2": 0.52, "y2": 0.16, "field_type": "text"},
            {"name": "dokter_pengirim", "x1": 0.14, "y1": 0.17, "x2": 0.52, "y2": 0.22, "field_type": "text"},
            {"name": "kesimpulan_dokter", "x1": 0.05, "y1": 0.78, "x2": 0.94, "y2": 0.92, "field_type": "text"},
        ],
    },
    {
        "name": "[Standar] Akta Notaris / Kelahiran",
        "doc_type": "akta",
        "match_keywords": [],
        "fields_schema": [
            {"name": "no_akta", "x1": 0.22, "y1": 0.12, "x2": 0.82, "y2": 0.19, "field_type": "text"},
            {"name": "tanggal_akta", "x1": 0.22, "y1": 0.20, "x2": 0.80, "y2": 0.27, "field_type": "date"},
            {"name": "nama_subjek_pihak", "x1": 0.15, "y1": 0.30, "x2": 0.88, "y2": 0.42, "field_type": "text"},
            {"name": "nama_notaris_pejabat", "x1": 0.45, "y1": 0.78, "x2": 0.92, "y2": 0.90, "field_type": "text"},
        ],
    },
]


def main() -> None:
    # 1. Sync all 8 new document classes (without overwriting customized existing ones)
    new_codes = ["sim", "akta", "struk_belanja", "bond", "rekening_koran", "resep_obat", "hasil_lab", "manual_teknis"]
    synced = sync_standard_document_classes(new_codes)
    all_classes = list_document_classes()
    print(f"[1/4] Document Classes synced ({len(synced)} new) -> total active classes: {len(all_classes)}")

    # 2. Inject Learning Center rules (approved)
    added_rules = 0
    for dtype, fname, raw_v, corr_v in LEARNING_RULES:
        upsert_learned_correction(
            doc_type=dtype,
            field_name=fname,
            raw_value=raw_v,
            corrected_value=corr_v,
            created_by="system_seed",
            status="approved",
            approved_by="admin",
        )
        added_rules += 1
    total_rules = len(list_learned_corrections(status="all", doc_type="all"))
    print(f"[2/4] Learning Center rules injected ({added_rules} processed) -> total in DB: {total_rules}")

    # 3. Inject Custom Vocabulary / Kamus Lokal
    total_vocab_added = 0
    for cat, words in VOCABULARY_BY_CATEGORY.items():
        total_vocab_added += add_vocabulary_words(words, category=cat, created_by="system_seed")
    invalidate_vocab_cache()
    total_vocab = len(list_vocabulary())
    print(f"[3/4] Kamus Lokal injected ({total_vocab_added} new words) -> total in DB: {total_vocab}")

    # 4. Inject Standard Visual Template Layouts (skip if template name already exists)
    existing_tpl_names = {t["name"] for t in list_document_templates(active_only=False)}
    created_tpls = 0
    for tpl in STANDARD_TEMPLATES:
        if tpl["name"] in existing_tpl_names:
            continue
        create_document_template(
            name=tpl["name"],
            doc_type=tpl["doc_type"],
            match_keywords=tpl["match_keywords"],
            fields_schema=tpl["fields_schema"],
            created_by="system_seed",
        )
        created_tpls += 1
    total_tpls = len(list_document_templates(active_only=False))
    print(f"[4/4] Template Layouts injected ({created_tpls} new) -> total in DB: {total_tpls}")
    print("\nALL 4 ENTERPRISE KNOWLEDGE PACKS INJECTED SUCCESSFULLY!")


if __name__ == "__main__":
    main()
