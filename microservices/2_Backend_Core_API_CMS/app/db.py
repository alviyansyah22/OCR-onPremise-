"""PostgreSQL database layer for OCR On-Premise (OCR_Onpremises_db)."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Generator, List, Optional, Tuple
from urllib.parse import urlparse

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.config import (
    ADMIN_PASSWORD,
    ADMIN_USERNAME,
    ALLOWED_EXTENSIONS,
    DATABASE_DIR,
    DB_PASS,
    DB_URL,
    DB_USER,
    DEFAULT_OCR_ENGINE,
    MAX_FILE_SIZE_MB,
    MAX_PDF_PAGES,
    PDF_RENDER_DPI,
    TOKEN_TTL_HOURS,
)

DEFAULT_ADMIN_PERMISSIONS: Dict[str, bool] = {
    # 1. Operasional Portal User (6)
    "can_ocr_single": True,
    "can_ocr_batch": True,
    "can_edit_result": True,
    "can_export": True,
    "can_use_hybrid": True,
    "can_view_unmasked_pii": True,
    # 2. Verifikasi & Manajemen Dokumen (3)
    "can_view_history": True,
    "can_verify_documents": True,
    "can_delete_documents": True,
    # 3. Desain & AI IDP (4)
    "can_manage_classes": True,
    "can_manage_workflows": True,
    "can_manage_templates": True,
    "can_approve_learning": True,
    # 4. Integrasi, Keamanan & Sistem (5)
    "can_manage_integrations": True,
    "can_manage_users": True,
    "can_manage_settings": True,
    "can_manage_api_keys": True,
    "can_view_audit": True,
}

DEFAULT_OPERATOR_PERMISSIONS: Dict[str, bool] = {
    # 1. Operasional Portal User (6)
    "can_ocr_single": True,
    "can_ocr_batch": True,
    "can_edit_result": True,
    "can_export": True,
    "can_use_hybrid": True,
    "can_view_unmasked_pii": True,
    # 2. Verifikasi & Manajemen Dokumen (3)
    "can_view_history": False,
    "can_verify_documents": False,
    "can_delete_documents": False,
    # 3. Desain & AI IDP (4)
    "can_manage_classes": False,
    "can_manage_workflows": False,
    "can_manage_templates": False,
    "can_approve_learning": False,
    # 4. Integrasi, Keamanan & Sistem (5)
    "can_manage_integrations": False,
    "can_manage_users": False,
    "can_manage_settings": False,
    "can_manage_api_keys": False,
    "can_view_audit": False,
}


def resolve_user_permissions(role: str, raw_perms: Optional[Dict[str, Any]]) -> Dict[str, bool]:
    base = dict(DEFAULT_ADMIN_PERMISSIONS if role == "admin" else DEFAULT_OPERATOR_PERMISSIONS)
    if isinstance(raw_perms, dict):
        for k, v in raw_perms.items():
            if k in base:
                base[k] = bool(v)
    return base


def parse_pg_connection_params(
    raw_url: str = DB_URL, user: str = DB_USER, password: str = DB_PASS
) -> Dict[str, Any]:
    """Parse JDBC or standard PostgreSQL URL into psycopg connection kwargs."""
    cleaned = raw_url.strip()
    if cleaned.startswith("jdbc:"):
        cleaned = cleaned[len("jdbc:") :]
    parsed = urlparse(cleaned)
    dbname = (parsed.path or "/OCR_Onpremises_db").lstrip("/") or "OCR_Onpremises_db"
    return {
        "host": parsed.hostname or "localhost",
        "port": parsed.port or 5432,
        "dbname": dbname,
        "user": parsed.username or user,
        "password": parsed.password or password,
    }


def hash_password(password: str, salt: str | None = None) -> str:
    """Hash a password with PBKDF2-HMAC-SHA256 (stdlib only, no extra deps)."""
    salt_hex = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 200_000
    )
    return f"pbkdf2_sha256${salt_hex}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt_hex, expected_hex = stored_hash.split("$", 2)
        if scheme != "pbkdf2_sha256":
            return False
        candidate = hash_password(password, salt=salt_hex)
        return hmac.compare_digest(candidate, stored_hash)
    except ValueError:
        return False


def hash_secret(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def ensure_database_exists() -> bool:
    """Create target PostgreSQL database if it does not already exist. Returns True if created."""
    params = parse_pg_connection_params()
    target_db = params["dbname"]
    admin_params = {**params, "dbname": "postgres"}

    with psycopg.connect(**admin_params, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (target_db,))
            exists = cur.fetchone() is not None
            if not exists:
                cur.execute(
                    sql.SQL("CREATE DATABASE {}").format(sql.Identifier(target_db))
                )
                return True
    return False


@contextmanager
def get_conn() -> Generator[psycopg.Connection, None, None]:
    params = parse_pg_connection_params()
    with psycopg.connect(**params, row_factory=dict_row) as conn:
        yield conn


DEFAULT_DOCUMENT_CLASSES: List[tuple] = [
    (
        "general", "Umum / PDF", "📄", "Dokumen scan teks umum & PDF multi-halaman",
        [], [], None, 0.80, True,
    ),
    (
        "ktp", "KTP / e-KTP", "🪪", "Kartu Tanda Penduduk Elektronik Indonesia (lengkap seluruh field)",
        ["PROVINSI", "NIK", "TEMPAT/TGL LAHIR", "KEWARGANEGARAAN", "BERLAKU HINGGA"],
        [
            {"name": "provinsi", "label": "Provinsi", "field_type": "text", "required": False, "regex": ""},
            {"name": "kabupaten_kota", "label": "Kabupaten / Kota", "field_type": "text", "required": False, "regex": ""},
            {"name": "nik", "label": "NIK", "field_type": "text", "required": True, "regex": r"^\d{16}$"},
            {"name": "nama", "label": "Nama Lengkap", "field_type": "text", "required": True, "regex": ""},
            {"name": "tempat_lahir", "label": "Tempat Lahir", "field_type": "text", "required": False, "regex": ""},
            {"name": "tanggal_lahir", "label": "Tanggal Lahir", "field_type": "date", "required": False, "regex": r"^\d{2}[-/]\d{2}[-/]\d{4}$"},
            {"name": "tempat_tgl_lahir", "label": "Tempat / Tgl Lahir", "field_type": "text", "required": False, "regex": ""},
            {"name": "jenis_kelamin", "label": "Jenis Kelamin", "field_type": "text", "required": False, "regex": ""},
            {"name": "gol_darah", "label": "Golongan Darah", "field_type": "text", "required": False, "regex": ""},
            {"name": "alamat", "label": "Alamat", "field_type": "text", "required": False, "regex": ""},
            {"name": "rt_rw", "label": "RT / RW", "field_type": "text", "required": False, "regex": r"^\d{1,3}/\d{1,3}$"},
            {"name": "kel_desa", "label": "Kelurahan / Desa", "field_type": "text", "required": False, "regex": ""},
            {"name": "kecamatan", "label": "Kecamatan", "field_type": "text", "required": False, "regex": ""},
            {"name": "agama", "label": "Agama", "field_type": "text", "required": False, "regex": ""},
            {"name": "status_perkawinan", "label": "Status Perkawinan", "field_type": "text", "required": False, "regex": ""},
            {"name": "pekerjaan", "label": "Pekerjaan", "field_type": "text", "required": False, "regex": ""},
            {"name": "kewarganegaraan", "label": "Kewarganegaraan", "field_type": "text", "required": False, "regex": ""},
            {"name": "berlaku_hingga", "label": "Berlaku Hingga", "field_type": "text", "required": False, "regex": ""},
            {"name": "tanggal_penerbitan", "label": "Tanggal Penerbitan", "field_type": "date", "required": False, "regex": ""},
        ],
        30, 0.85, True,
    ),
    (
        "npwp", "NPWP", "🏛️", "Nomor Pokok Wajib Pajak — Direktorat Jenderal Pajak (15 & 16 digit)",
        ["NOMOR POKOK WAJIB PAJAK", "DIREKTORAT JENDERAL PAJAK", "NPWP", "KPP PRATAMA", "TERDAFTAR"],
        [
            {"name": "no_npwp", "label": "Nomor NPWP (15 Digit)", "field_type": "text", "required": True, "regex": r"^\d{2}\.\d{3}\.\d{3}\.\d-\d{3}\.\d{3}$"},
            {"name": "nik_npwp16", "label": "NIK / NPWP 16 Digit", "field_type": "text", "required": False, "regex": r"^\d{16}$"},
            {"name": "nama_wajib_pajak", "label": "Nama Wajib Pajak", "field_type": "text", "required": True, "regex": ""},
            {"name": "alamat", "label": "Alamat Wajib Pajak", "field_type": "text", "required": False, "regex": ""},
            {"name": "kpp", "label": "KPP Terdaftar", "field_type": "text", "required": False, "regex": ""},
            {"name": "tanggal_terdaftar", "label": "Tanggal Terdaftar", "field_type": "date", "required": False, "regex": ""},
            {"name": "status_wp", "label": "Jenis / Status WP", "field_type": "text", "required": False, "regex": ""},
        ],
        365, 0.85, False,
    ),
    (
        "kk", "Kartu Keluarga (KK)", "👨‍👩‍👧‍👦", "Kartu Keluarga Dukcapil (Kepala Keluarga, Alamat & Anggota Keluarga)",
        ["KARTU KELUARGA", "NAMA KEPALA KELUARGA", "SUSUNAN KELUARGA", "DESA/KELURAHAN", "KABUPATEN/KOTA"],
        [
            {"name": "no_kk", "label": "Nomor KK (16 Digit)", "field_type": "text", "required": True, "regex": r"^\d{16}$"},
            {"name": "nama_kepala_keluarga", "label": "Nama Kepala Keluarga", "field_type": "text", "required": True, "regex": ""},
            {"name": "alamat", "label": "Alamat", "field_type": "text", "required": False, "regex": ""},
            {"name": "rt_rw", "label": "RT / RW", "field_type": "text", "required": False, "regex": r"^\d{1,3}/\d{1,3}$"},
            {"name": "kode_pos", "label": "Kode Pos", "field_type": "text", "required": False, "regex": r"^\d{5}$"},
            {"name": "desa_kelurahan", "label": "Desa / Kelurahan", "field_type": "text", "required": False, "regex": ""},
            {"name": "kecamatan", "label": "Kecamatan", "field_type": "text", "required": False, "regex": ""},
            {"name": "kabupaten_kota", "label": "Kabupaten / Kota", "field_type": "text", "required": False, "regex": ""},
            {"name": "provinsi", "label": "Provinsi", "field_type": "text", "required": False, "regex": ""},
            {"name": "tanggal_dikeluarkan", "label": "Tanggal Dikeluarkan", "field_type": "date", "required": False, "regex": ""},
            {"name": "jumlah_anggota", "label": "Jumlah Anggota Keluarga", "field_type": "number", "required": False, "regex": ""},
            {"name": "daftar_nik_anggota", "label": "Daftar NIK Anggota", "field_type": "text", "required": False, "regex": ""},
            {"name": "daftar_nama_anggota", "label": "Daftar Nama Anggota", "field_type": "text", "required": False, "regex": ""},
            {"name": "kepala_dinas_dukcapil", "label": "Pejabat / Kadis Dukcapil", "field_type": "text", "required": False, "regex": ""},
        ],
        30, 0.85, False,
    ),
    (
        "paspor", "Paspor", "🛂", "Paspor Republik Indonesia & Internasional (termasuk MRZ TD3)",
        ["PASPOR", "PASSPORT", "REPUBLIK INDONESIA", "KODE NEGARA", "DATE OF EXPIRY", "IMIGRASI", "P<IDN"],
        [
            {"name": "jenis_paspor", "label": "Jenis / Type", "field_type": "text", "required": False, "regex": ""},
            {"name": "kode_negara", "label": "Kode Negara", "field_type": "text", "required": False, "regex": r"^[A-Z]{3}$"},
            {"name": "no_paspor", "label": "Nomor Paspor", "field_type": "text", "required": True, "regex": r"^[A-Z0-9]{6,10}$"},
            {"name": "nama_lengkap", "label": "Nama Lengkap", "field_type": "text", "required": True, "regex": ""},
            {"name": "kewarganegaraan", "label": "Kewarganegaraan", "field_type": "text", "required": False, "regex": ""},
            {"name": "tanggal_lahir", "label": "Tanggal Lahir", "field_type": "date", "required": False, "regex": ""},
            {"name": "tempat_lahir", "label": "Tempat Lahir", "field_type": "text", "required": False, "regex": ""},
            {"name": "jenis_kelamin", "label": "Jenis Kelamin", "field_type": "text", "required": False, "regex": ""},
            {"name": "tanggal_pengeluaran", "label": "Tanggal Pengeluaran", "field_type": "date", "required": False, "regex": ""},
            {"name": "tanggal_habis_berlaku", "label": "Tanggal Habis Berlaku", "field_type": "date", "required": True, "regex": ""},
            {"name": "no_reg", "label": "Nomor Registrasi", "field_type": "text", "required": False, "regex": ""},
            {"name": "kantor_imigrasi", "label": "Kantor yang Mengeluarkan", "field_type": "text", "required": False, "regex": ""},
            {"name": "mrz_line_1", "label": "MRZ Baris 1", "field_type": "text", "required": False, "regex": ""},
            {"name": "mrz_line_2", "label": "MRZ Baris 2", "field_type": "text", "required": False, "regex": ""},
        ],
        30, 0.85, False,
    ),
    (
        "invoice", "Invoice / Tagihan", "🧾", "Invoice vendor, tagihan penjualan & struk lengkap (DPP, PPN, PPh, Bank)",
        ["INVOICE", "INVOICE NO", "GRAND TOTAL", "SUBTOTAL", "JATUH TEMPO", "BILL TO", "DUE DATE"],
        [
            {"name": "merchant_or_header", "label": "Nama Vendor / Penerbit", "field_type": "text", "required": True, "regex": ""},
            {"name": "vendor_address", "label": "Alamat Vendor", "field_type": "text", "required": False, "regex": ""},
            {"name": "vendor_npwp", "label": "NPWP Vendor", "field_type": "text", "required": False, "regex": ""},
            {"name": "buyer_name", "label": "Nama Pembeli / Kepada", "field_type": "text", "required": False, "regex": ""},
            {"name": "buyer_address", "label": "Alamat Pembeli", "field_type": "text", "required": False, "regex": ""},
            {"name": "invoice_number", "label": "No. Invoice", "field_type": "text", "required": True, "regex": ""},
            {"name": "po_number", "label": "No. PO", "field_type": "text", "required": False, "regex": ""},
            {"name": "faktur_pajak_no", "label": "No. Faktur Pajak", "field_type": "text", "required": False, "regex": ""},
            {"name": "date", "label": "Tanggal Invoice", "field_type": "date", "required": True, "regex": ""},
            {"name": "due_date", "label": "Jatuh Tempo", "field_type": "date", "required": False, "regex": ""},
            {"name": "payment_terms", "label": "Syarat Pembayaran / Term", "field_type": "text", "required": False, "regex": ""},
            {"name": "currency", "label": "Mata Uang", "field_type": "text", "required": False, "regex": ""},
            {"name": "subtotal", "label": "Subtotal / DPP", "field_type": "number", "required": False, "regex": ""},
            {"name": "discount", "label": "Diskon / Potongan", "field_type": "number", "required": False, "regex": ""},
            {"name": "tax", "label": "PPN / Pajak", "field_type": "number", "required": False, "regex": ""},
            {"name": "pph", "label": "PPh 23 / Pemotongan", "field_type": "number", "required": False, "regex": ""},
            {"name": "materai", "label": "Biaya Materai", "field_type": "number", "required": False, "regex": ""},
            {"name": "total", "label": "Grand Total", "field_type": "number", "required": True, "regex": ""},
            {"name": "terbilang", "label": "Terbilang", "field_type": "text", "required": False, "regex": ""},
            {"name": "bank_account", "label": "Rekening Bank Pembayaran", "field_type": "text", "required": False, "regex": ""},
        ],
        365, 0.85, True,
    ),
    (
        "kwitansi", "Kwitansi", "💵", "Kwitansi / Tanda Terima Pembayaran resmi (Nomor, Pembayar, Terbilang, Nominal)",
        ["KWITANSI", "KUITANSI", "TELAH TERIMA DARI", "SUDAH TERIMA DARI", "UANG SEJUMLAH", "UNTUK PEMBAYARAN"],
        [
            {"name": "no_kwitansi", "label": "Nomor Kwitansi", "field_type": "text", "required": True, "regex": ""},
            {"name": "tanggal", "label": "Tanggal Kwitansi", "field_type": "date", "required": False, "regex": ""},
            {"name": "kota_tempat", "label": "Kota / Tempat", "field_type": "text", "required": False, "regex": ""},
            {"name": "telah_terima_dari", "label": "Telah Terima Dari", "field_type": "text", "required": True, "regex": ""},
            {"name": "uang_sejumlah_terbilang", "label": "Uang Sejumlah (Terbilang)", "field_type": "text", "required": False, "regex": ""},
            {"name": "nominal", "label": "Nominal / Jumlah", "field_type": "number", "required": True, "regex": ""},
            {"name": "mata_uang", "label": "Mata Uang", "field_type": "text", "required": False, "regex": ""},
            {"name": "untuk_pembayaran", "label": "Untuk Pembayaran", "field_type": "text", "required": True, "regex": ""},
            {"name": "penerima", "label": "Nama Penerima", "field_type": "text", "required": False, "regex": ""},
            {"name": "metode_pembayaran", "label": "Metode Pembayaran", "field_type": "text", "required": False, "regex": ""},
        ],
        365, 0.85, False,
    ),
    (
        "faktur_pajak", "Faktur Pajak", "📑", "Faktur Pajak / e-Faktur DJP (Kode Seri, PKP Penjual, Pembeli, DPP, PPN, PPnBM)",
        ["FAKTUR PAJAK", "KODE DAN NOMOR SERI FAKTUR PAJAK", "PENGUSAHA KENA PAJAK", "PEMBELI BARANG KENA PAJAK", "DASAR PENGENAAN PAJAK"],
        [
            {"name": "kode_nomor_seri", "label": "Kode & Nomor Seri Faktur Pajak", "field_type": "text", "required": True, "regex": r"^\d{3}\.\d{3}-\d{2}\.\d{8}$"},
            {"name": "tanggal_faktur", "label": "Tanggal Faktur Pajak", "field_type": "date", "required": False, "regex": ""},
            {"name": "nama_pkp_penjual", "label": "Nama PKP Penjual", "field_type": "text", "required": True, "regex": ""},
            {"name": "alamat_pkp_penjual", "label": "Alamat PKP Penjual", "field_type": "text", "required": False, "regex": ""},
            {"name": "npwp_pkp_penjual", "label": "NPWP PKP Penjual", "field_type": "text", "required": True, "regex": ""},
            {"name": "nama_pembeli", "label": "Nama Pembeli BKP / Penerima JKP", "field_type": "text", "required": True, "regex": ""},
            {"name": "alamat_pembeli", "label": "Alamat Pembeli", "field_type": "text", "required": False, "regex": ""},
            {"name": "npwp_pembeli", "label": "NPWP Pembeli", "field_type": "text", "required": False, "regex": ""},
            {"name": "harga_jual_penggantian", "label": "Harga Jual / Penggantian", "field_type": "number", "required": False, "regex": ""},
            {"name": "dikurangi_potongan_harga", "label": "Dikurangi Potongan Harga", "field_type": "number", "required": False, "regex": ""},
            {"name": "dikurangi_uang_muka", "label": "Dikurangi Uang Muka", "field_type": "number", "required": False, "regex": ""},
            {"name": "dasar_pengenaan_pajak", "label": "Dasar Pengenaan Pajak (DPP)", "field_type": "number", "required": True, "regex": ""},
            {"name": "total_ppn", "label": "Total PPN", "field_type": "number", "required": True, "regex": ""},
            {"name": "total_ppnbm", "label": "Total PPnBM", "field_type": "number", "required": False, "regex": ""},
            {"name": "referensi", "label": "Referensi (No. Invoice / PO)", "field_type": "text", "required": False, "regex": ""},
            {"name": "penandatangan", "label": "Nama Penandatangan", "field_type": "text", "required": False, "regex": ""},
        ],
        365, 0.85, False,
    ),
    (
        "table", "Tabel", "📊", "Dokumen berbentuk tabel baris & kolom",
        ["NO", "JUMLAH", "HARGA", "SATUAN", "TOTAL"], [], None, 0.80, True,
    ),
    (
        "handwriting", "Tulisan Tangan", "✍️", "Catatan atau formulir tulisan tangan",
        [], [], None, 0.70, True,
    ),
    (
        "surat_jalan", "Surat Jalan / DO", "🚚", "Delivery Order & Surat Jalan pengiriman barang",
        ["SURAT JALAN", "DELIVERY ORDER", "PENGIRIM", "PENERIMA"],
        [
            {"name": "no_surat_jalan", "label": "No. Surat Jalan", "field_type": "text", "required": True, "regex": ""},
            {"name": "tanggal", "label": "Tanggal", "field_type": "date", "required": True, "regex": ""},
            {"name": "no_po", "label": "No. PO", "field_type": "text", "required": False, "regex": ""},
            {"name": "pengirim", "label": "Pengirim", "field_type": "text", "required": False, "regex": ""},
            {"name": "penerima", "label": "Penerima", "field_type": "text", "required": False, "regex": ""},
        ],
        180, 0.85, False,
    ),
    (
        "kontrak", "Kontrak / Perjanjian", "📜", "Dokumen tidak terstruktur: PKS, MoU, Kontrak Kerja, Addendum, Berita Acara",
        ["PERJANJIAN", "KONTRAK", "PIHAK PERTAMA", "PIHAK KEDUA", "PASAL 1", "MEMORANDUM OF UNDERSTANDING"],
        [
            {"name": "no_kontrak", "label": "Nomor Kontrak / Perjanjian", "field_type": "text", "required": False, "regex": ""},
            {"name": "judul_perjanjian", "label": "Judul Perjanjian", "field_type": "text", "required": True, "regex": ""},
            {"name": "tanggal_perjanjian", "label": "Tanggal Perjanjian", "field_type": "date", "required": False, "regex": ""},
            {"name": "pihak_pertama", "label": "Pihak Pertama", "field_type": "text", "required": True, "regex": ""},
            {"name": "pihak_kedua", "label": "Pihak Kedua", "field_type": "text", "required": True, "regex": ""},
            {"name": "nilai_kontrak", "label": "Nilai Kontrak", "field_type": "number", "required": False, "regex": ""},
            {"name": "masa_berlaku", "label": "Jangka Waktu / Masa Berlaku", "field_type": "text", "required": False, "regex": ""},
            {"name": "lokasi_penandatanganan", "label": "Lokasi Penandatanganan", "field_type": "text", "required": False, "regex": ""},
            {"name": "daftar_pasal", "label": "Daftar Pasal Utama", "field_type": "text", "required": False, "regex": ""},
            {"name": "ringkasan", "label": "Ringkasan Isi", "field_type": "text", "required": False, "regex": ""},
        ],
        365, 0.80, False,
    ),
    (
        "surat_resmi", "Surat Resmi / Memo", "✉️", "Dokumen tidak terstruktur: Surat Resmi, Surat Edaran, Undangan, Memo Internal",
        ["PERIHAL", "LAMPIRAN", "KEPADA YTH", "HORMAT KAMI", "SURAT EDARAN", "MEMO INTERNAL"],
        [
            {"name": "no_surat", "label": "Nomor Surat", "field_type": "text", "required": False, "regex": ""},
            {"name": "tanggal_surat", "label": "Tanggal Surat", "field_type": "date", "required": False, "regex": ""},
            {"name": "lampiran", "label": "Lampiran", "field_type": "text", "required": False, "regex": ""},
            {"name": "perihal", "label": "Perihal / Subjek", "field_type": "text", "required": True, "regex": ""},
            {"name": "pengirim_instansi", "label": "Pengirim / Instansi", "field_type": "text", "required": False, "regex": ""},
            {"name": "penerima_tujuan", "label": "Kepada / Penerima", "field_type": "text", "required": False, "regex": ""},
            {"name": "tembusan", "label": "Tembusan", "field_type": "text", "required": False, "regex": ""},
            {"name": "penandatangan", "label": "Penandatangan", "field_type": "text", "required": False, "regex": ""},
            {"name": "nominal_terkait", "label": "Nominal Terkait (jika ada)", "field_type": "number", "required": False, "regex": ""},
            {"name": "ringkasan", "label": "Ringkasan Isi Surat", "field_type": "text", "required": False, "regex": ""},
        ],
        180, 0.80, False,
    ),
    (
        "sim", "SIM (Surat Izin Mengemudi)", "🚗", "Surat Izin Mengemudi Kepolisian RI (SIM A / B / C / Internasional)",
        ["SURAT IZIN MENGEMUDI", "DRIVING LICENSE", "KEPOLISIAN NEGARA", "KORLANTAS", "SIM A", "SIM C"],
        [
            {"name": "golongan_sim", "label": "Golongan SIM (A/B/C)", "field_type": "text", "required": False, "regex": ""},
            {"name": "no_sim", "label": "Nomor SIM", "field_type": "text", "required": True, "regex": ""},
            {"name": "nama", "label": "Nama Lengkap", "field_type": "text", "required": True, "regex": ""},
            {"name": "tempat_tgl_lahir", "label": "Tempat / Tgl Lahir", "field_type": "text", "required": False, "regex": ""},
            {"name": "gol_darah", "label": "Golongan Darah", "field_type": "text", "required": False, "regex": ""},
            {"name": "jenis_kelamin", "label": "Jenis Kelamin", "field_type": "text", "required": False, "regex": ""},
            {"name": "alamat", "label": "Alamat", "field_type": "text", "required": False, "regex": ""},
            {"name": "pekerjaan", "label": "Pekerjaan", "field_type": "text", "required": False, "regex": ""},
            {"name": "polda_penerbit", "label": "Polda / Satpas Penerbit", "field_type": "text", "required": False, "regex": ""},
            {"name": "berlaku_hingga", "label": "Berlaku Hingga", "field_type": "date", "required": False, "regex": ""},
        ],
        30, 0.85, False,
    ),
    (
        "akta", "Akta (Notaris / Kelahiran / Pendirian)", "⚖️", "Akta Kelahiran, Akta Nikah, Akta Pendirian PT/CV, dan Akta Notaris",
        ["KUTIPAN AKTA", "AKTA KELAHIRAN", "AKTA PENDIRIAN", "AKTA NOTARIS", "NOTARIS", "PENCATATAN SIPIL"],
        [
            {"name": "jenis_akta", "label": "Jenis Akta", "field_type": "text", "required": False, "regex": ""},
            {"name": "no_akta", "label": "Nomor Akta", "field_type": "text", "required": True, "regex": ""},
            {"name": "tanggal_akta", "label": "Tanggal Akta", "field_type": "date", "required": False, "regex": ""},
            {"name": "nama_notaris_pejabat", "label": "Nama Notaris / Pejabat", "field_type": "text", "required": False, "regex": ""},
            {"name": "nama_subjek_pihak", "label": "Nama Subjek / Perusahaan / Pihak", "field_type": "text", "required": True, "regex": ""},
            {"name": "tempat_terbit", "label": "Tempat Terbit / Kedudukan", "field_type": "text", "required": False, "regex": ""},
            {"name": "nik_atau_identitas", "label": "NIK / Identitas Terkait", "field_type": "text", "required": False, "regex": ""},
            {"name": "uraian_ringkas", "label": "Uraian / Ringkasan Akta", "field_type": "text", "required": False, "regex": ""},
        ],
        365, 0.80, False,
    ),
    (
        "struk_belanja", "Struk Belanja / POS / EDC", "🛒", "Struk kasir minimarket, restoran, SPBU, dan struk mesin EDC",
        ["STRUK", "KASIR", "KEMBALI", "KEMBALIAN", "TUNAI", "PPN INCLUDED", "TERIMA KASIH", "POS"],
        [
            {"name": "nama_toko", "label": "Nama Toko / Merchant", "field_type": "text", "required": True, "regex": ""},
            {"name": "alamat_toko", "label": "Alamat / Cabang Toko", "field_type": "text", "required": False, "regex": ""},
            {"name": "tanggal_waktu", "label": "Tanggal & Jam Transaksi", "field_type": "date", "required": False, "regex": ""},
            {"name": "no_struk", "label": "Nomor Struk / Bon", "field_type": "text", "required": False, "regex": ""},
            {"name": "kasir", "label": "Nama Kasir", "field_type": "text", "required": False, "regex": ""},
            {"name": "subtotal", "label": "Subtotal", "field_type": "number", "required": False, "regex": ""},
            {"name": "diskon", "label": "Diskon / Hemat", "field_type": "number", "required": False, "regex": ""},
            {"name": "ppn", "label": "PPN / PB1", "field_type": "number", "required": False, "regex": ""},
            {"name": "total_bayar", "label": "Total Bayar", "field_type": "number", "required": True, "regex": ""},
            {"name": "metode_pembayaran", "label": "Metode Pembayaran", "field_type": "text", "required": False, "regex": ""},
            {"name": "kembalian", "label": "Kembalian", "field_type": "number", "required": False, "regex": ""},
        ],
        180, 0.80, False,
    ),
    (
        "bond", "Bond / Bank Garansi / Obligasi", "🏦", "Surety Bond, Bid Bond, Performance Bond, Bank Garansi, dan Obligasi",
        ["BANK GARANSI", "SURETY BOND", "PERFORMANCE BOND", "BID BOND", "JAMINAN PELAKSANAAN", "JAMINAN PENAWARAN", "OBLIGASI"],
        [
            {"name": "jenis_bond", "label": "Jenis Bond / Garansi", "field_type": "text", "required": False, "regex": ""},
            {"name": "no_bond", "label": "Nomor Bond / Garansi", "field_type": "text", "required": True, "regex": ""},
            {"name": "penerbit_bank_asuransi", "label": "Penerbit (Bank / Asuransi)", "field_type": "text", "required": True, "regex": ""},
            {"name": "principal_terjamin", "label": "Terjamin (Principal)", "field_type": "text", "required": False, "regex": ""},
            {"name": "beneficiary_penerima", "label": "Penerima Jaminan (Beneficiary)", "field_type": "text", "required": False, "regex": ""},
            {"name": "nilai_jaminan", "label": "Nilai Jaminan / Nominal", "field_type": "number", "required": True, "regex": ""},
            {"name": "mata_uang", "label": "Mata Uang", "field_type": "text", "required": False, "regex": ""},
            {"name": "tanggal_terbit", "label": "Tanggal Terbit", "field_type": "date", "required": False, "regex": ""},
            {"name": "tanggal_jatuh_tempo", "label": "Tanggal Berakhir / Jatuh Tempo", "field_type": "date", "required": False, "regex": ""},
            {"name": "proyek_kontrak_ref", "label": "Referensi Proyek / Kontrak", "field_type": "text", "required": False, "regex": ""},
        ],
        365, 0.85, False,
    ),
    (
        "rekening_koran", "Rekening Koran / Mutasi Bank", "💳", "Laporan Mutasi Rekening Koran Bank (BCA, Mandiri, BNI, BRI, dll)",
        ["REKENING KORAN", "ACCOUNT STATEMENT", "MUTASI REKENING", "SALDO AWAL", "SALDO AKHIR", "NO. REKENING"],
        [
            {"name": "nama_bank", "label": "Nama Bank", "field_type": "text", "required": True, "regex": ""},
            {"name": "no_rekening", "label": "Nomor Rekening", "field_type": "text", "required": True, "regex": ""},
            {"name": "nama_pemilik", "label": "Nama Pemilik Rekening", "field_type": "text", "required": False, "regex": ""},
            {"name": "periode_mutasi", "label": "Periode Mutasi", "field_type": "text", "required": False, "regex": ""},
            {"name": "mata_uang", "label": "Mata Uang", "field_type": "text", "required": False, "regex": ""},
            {"name": "saldo_awal", "label": "Saldo Awal", "field_type": "number", "required": False, "regex": ""},
            {"name": "total_kredit", "label": "Total Mutasi Kredit", "field_type": "number", "required": False, "regex": ""},
            {"name": "total_debet", "label": "Total Mutasi Debet", "field_type": "number", "required": False, "regex": ""},
            {"name": "saldo_akhir", "label": "Saldo Akhir", "field_type": "number", "required": False, "regex": ""},
            {"name": "cabang_bank", "label": "Cabang Bank", "field_type": "text", "required": False, "regex": ""},
        ],
        365, 0.85, False,
    ),
    (
        "resep_obat", "Resep Obat / Medis", "💊", "Resep Dokter, Copy Resep Apotek, dan Instruksi Dosis Obat",
        ["RESEP", "DR.", "SIP", "R/", "APOTEK", "PRO :", "ATURAN PAKAI", "KLINIK"],
        [
            {"name": "nama_faskes_klinik", "label": "Rumah Sakit / Klinik / Apotek", "field_type": "text", "required": False, "regex": ""},
            {"name": "nama_dokter", "label": "Nama Dokter", "field_type": "text", "required": False, "regex": ""},
            {"name": "no_sip_dokter", "label": "No. SIP / STR Dokter", "field_type": "text", "required": False, "regex": ""},
            {"name": "tanggal_resep", "label": "Tanggal Resep", "field_type": "date", "required": False, "regex": ""},
            {"name": "nama_pasien", "label": "Nama Pasien", "field_type": "text", "required": True, "regex": ""},
            {"name": "umur_tgl_lahir", "label": "Umur / Tgl Lahir Pasien", "field_type": "text", "required": False, "regex": ""},
            {"name": "daftar_obat_dosis", "label": "Daftar Obat & Dosis", "field_type": "text", "required": True, "regex": ""},
            {"name": "aturan_pakai", "label": "Aturan Pakai (Signa)", "field_type": "text", "required": False, "regex": ""},
            {"name": "catatan_dokter", "label": "Catatan / Alergi", "field_type": "text", "required": False, "regex": ""},
        ],
        180, 0.75, False,
    ),
    (
        "hasil_lab", "Hasil Laboratorium Medis", "🧪", "Hasil Tes Darah, Patologi Klinik, Radiologi, dan Medical Check-Up",
        ["LABORATORIUM", "HASIL PEMERIKSAAN", "NILAI RUJUKAN", "HEMOGLOBIN", "LEUKOSIT", "NO. RM", "MEDICAL CHECK"],
        [
            {"name": "nama_lab_rs", "label": "Nama Laboratorium / RS", "field_type": "text", "required": False, "regex": ""},
            {"name": "no_lab_rm", "label": "No. Lab / Rekam Medis", "field_type": "text", "required": False, "regex": ""},
            {"name": "tanggal_periksa", "label": "Tanggal Pemeriksaan", "field_type": "date", "required": False, "regex": ""},
            {"name": "nama_pasien", "label": "Nama Pasien", "field_type": "text", "required": True, "regex": ""},
            {"name": "jenis_kelamin_umur", "label": "Jenis Kelamin / Umur", "field_type": "text", "required": False, "regex": ""},
            {"name": "dokter_pengirim", "label": "Dokter Pengirim / Penanggung Jawab", "field_type": "text", "required": False, "regex": ""},
            {"name": "jenis_pemeriksaan", "label": "Jenis Pemeriksaan", "field_type": "text", "required": False, "regex": ""},
            {"name": "hasil_abnormal_catatan", "label": "Hasil Utama / Catatan Abnormal", "field_type": "text", "required": False, "regex": ""},
            {"name": "kesimpulan_dokter", "label": "Kesimpulan / Saran", "field_type": "text", "required": False, "regex": ""},
        ],
        365, 0.80, False,
    ),
    (
        "manual_teknis", "Manual Teknis / SOP / Datasheet", "📘", "Buku Panduan Teknis, SOP Operasional, Datasheet Mesin & Spesifikasi",
        ["MANUAL", "SPESIFIKASI", "SPECIFICATION", "STANDARD OPERATING PROCEDURE", "SOP", "REVISI", "DATASHEET", "PERINGATAN"],
        [
            {"name": "judul_dokumen", "label": "Judul Manual / SOP", "field_type": "text", "required": True, "regex": ""},
            {"name": "kode_dokumen", "label": "Kode / Nomor Dokumen", "field_type": "text", "required": False, "regex": ""},
            {"name": "versi_revisi", "label": "Versi / Revisi", "field_type": "text", "required": False, "regex": ""},
            {"name": "tanggal_efektif", "label": "Tanggal Berlaku / Efektif", "field_type": "date", "required": False, "regex": ""},
            {"name": "model_perangkat", "label": "Model / Tipe Perangkat", "field_type": "text", "required": False, "regex": ""},
            {"name": "pabrikan_pembuat", "label": "Pabrikan / Departemen", "field_type": "text", "required": False, "regex": ""},
            {"name": "spesifikasi_utama", "label": "Spesifikasi Utama", "field_type": "text", "required": False, "regex": ""},
            {"name": "peringatan_keselamatan", "label": "Peringatan Keselamatan", "field_type": "text", "required": False, "regex": ""},
            {"name": "ringkasan", "label": "Ringkasan Prosedur / Isi", "field_type": "text", "required": False, "regex": ""},
        ],
        365, 0.80, False,
    ),
]


def sync_standard_document_classes(codes: Optional[List[str]] = None) -> List[str]:
    """Upsert standard Indonesian document classes & full metadata schemas into PostgreSQL."""
    updated: List[str] = []
    target_set = set(codes) if codes else None
    with get_conn() as conn:
        with conn.cursor() as cur:
            for code, name, icon, desc, kws, schema, ret_days, min_conf, is_sys in DEFAULT_DOCUMENT_CLASSES:
                if target_set is not None and code not in target_set:
                    continue
                cur.execute(
                    """
                    INSERT INTO document_classes (
                        code, name, icon, description, auto_keywords,
                        metadata_schema, retention_days, min_confidence, is_system, is_active
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE)
                    ON CONFLICT (code) DO UPDATE SET
                        name = EXCLUDED.name,
                        icon = EXCLUDED.icon,
                        description = EXCLUDED.description,
                        auto_keywords = EXCLUDED.auto_keywords,
                        metadata_schema = EXCLUDED.metadata_schema,
                        retention_days = EXCLUDED.retention_days,
                        min_confidence = EXCLUDED.min_confidence,
                        updated_at = NOW()
                    """,
                    (code, name, icon, desc, kws, Jsonb(schema), ret_days, min_conf, is_sys),
                )
                updated.append(code)
        conn.commit()
    return updated


def init_schema_and_seed() -> Dict[str, Any]:
    """Ensure DB exists, apply database/schema.sql, and seed default admin user."""
    created_db = ensure_database_exists()
    schema_sql = (DATABASE_DIR / "schema.sql").read_text(encoding="utf-8")

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(schema_sql)
            # Seed default admin user if not present
            cur.execute("SELECT id FROM users WHERE username = %s", (ADMIN_USERNAME,))
            if cur.fetchone() is None:
                cur.execute(
                    """
                    INSERT INTO users (username, full_name, password_hash, role, permissions, is_active)
                    VALUES (%s, %s, %s, 'admin', %s, TRUE)
                    """,
                    (
                        ADMIN_USERNAME,
                        "Administrator",
                        hash_password(ADMIN_PASSWORD),
                        Jsonb(DEFAULT_ADMIN_PERMISSIONS),
                    ),
                )
            # Backfill empty permissions for existing users
            cur.execute(
                "UPDATE users SET permissions = %s WHERE role = 'admin' AND (permissions IS NULL OR permissions = '{}'::jsonb)",
                (Jsonb(DEFAULT_ADMIN_PERMISSIONS),),
            )
            cur.execute(
                "UPDATE users SET permissions = %s WHERE role <> 'admin' AND (permissions IS NULL OR permissions = '{}'::jsonb)",
                (Jsonb(DEFAULT_OPERATOR_PERMISSIONS),),
            )
            # Seed default system_settings if not present
            default_settings = {
                "max_file_size_mb": str(MAX_FILE_SIZE_MB),
                "max_pdf_pages": str(MAX_PDF_PAGES),
                "pdf_render_dpi": str(PDF_RENDER_DPI),
                "default_ocr_engine": str(DEFAULT_OCR_ENGINE),
                "allowed_extensions": ",".join(sorted(ALLOWED_EXTENSIONS)),
                "retention_enabled": "true",
                "retention_doc_days": "90",
                "retention_preview_days": "30",
                "retention_audit_days": "180",
                "retention_cleanup_interval_hours": "6",
            }
            for k, v in default_settings.items():
                cur.execute(
                    """
                    INSERT INTO system_settings (key, value, updated_by)
                    VALUES (%s, %s, 'system')
                    ON CONFLICT (key) DO NOTHING
                    """,
                    (k, v),
                )
            # Seed default enterprise Document Classes & complete Metadata Schemas
            for code, name, icon, desc, kws, schema, ret_days, min_conf, is_sys in DEFAULT_DOCUMENT_CLASSES:
                cur.execute(
                    """
                    INSERT INTO document_classes (
                        code, name, icon, description, auto_keywords,
                        metadata_schema, retention_days, min_confidence, is_system, is_active
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE)
                    ON CONFLICT (code) DO NOTHING
                    """,
                    (code, name, icon, desc, kws, Jsonb(schema), ret_days, min_conf, is_sys),
                )
            cur.execute(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public'
                ORDER BY table_name
                """
            )
            tables = [row["table_name"] for row in cur.fetchall()]
        conn.commit()

    try:
        _ensure_workflows_table_and_seed()
    except Exception:
        pass

    return {
        "database": parse_pg_connection_params()["dbname"],
        "database_created": created_db,
        "tables": tables,
    }


def check_db_health() -> Tuple[bool, str]:
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT current_database() AS db, version() AS ver")
                row = cur.fetchone()
                return True, f"{row['db']}"
    except Exception as exc:
        return False, str(exc)


# ---------------------------------------------------------------------------
# Users & Sessions
# ---------------------------------------------------------------------------


def authenticate_user(username: str, password: str) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS must_change_password BOOLEAN NOT NULL DEFAULT FALSE")
            cur.execute(
                """
                SELECT id, username, full_name, password_hash, role, permissions, is_active, must_change_password
                FROM users
                WHERE username = %s
                """,
                (username,),
            )
            user = cur.fetchone()
            if not user or not user["is_active"]:
                return None
            if not verify_password(password, user["password_hash"]):
                return None
            # Auto-flag default admin password if still unchanged
            is_default_admin = (user["username"] == "admin" and password == ADMIN_PASSWORD and ADMIN_PASSWORD == "Admin@1234")
            must_chg = bool(user.get("must_change_password")) or is_default_admin
            cur.execute(
                "UPDATE users SET last_login_at = NOW(), must_change_password = %s WHERE id = %s",
                (must_chg, user["id"]),
            )
        conn.commit()
    return {
        "id": user["id"],
        "username": user["username"],
        "full_name": user["full_name"],
        "role": user["role"],
        "must_change_password": must_chg,
        "permissions": resolve_user_permissions(user["role"], user.get("permissions")),
    }


def change_user_password(username: str, current_password: str, new_password: str) -> bool:
    """Verify current password, update to new salted PBKDF2 hash, and clear must_change_password."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, password_hash FROM users WHERE username = %s AND is_active = TRUE",
                (username,),
            )
            user = cur.fetchone()
            if not user or not verify_password(current_password, user["password_hash"]):
                return False
            new_hash = hash_password(new_password)
            cur.execute(
                "UPDATE users SET password_hash = %s, must_change_password = FALSE WHERE id = %s",
                (new_hash, user["id"]),
            )
        conn.commit()
    return True


def create_session(
    user_id: int, ip_address: str = "", user_agent: str = ""
) -> Tuple[str, datetime]:
    raw_token = f"ocrs_{secrets.token_urlsafe(32)}"
    token_hash = hash_secret(raw_token)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=TOKEN_TTL_HOURS)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO user_sessions (user_id, token_hash, expires_at, ip_address, user_agent)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (user_id, token_hash, expires_at, ip_address, user_agent[:300]),
            )
        conn.commit()
    return raw_token, expires_at


def get_user_by_token(raw_token: str) -> Optional[Dict[str, Any]]:
    token_hash = hash_secret(raw_token)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT u.id, u.username, u.full_name, u.role, u.permissions,
                       COALESCE(u.department, 'ALL') AS department,
                       COALESCE(u.allowed_doc_types, '[]'::jsonb) AS allowed_doc_types,
                       COALESCE(u.must_change_password, FALSE) AS must_change_password,
                       s.expires_at
                FROM user_sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token_hash = %s
                  AND u.is_active = TRUE
                  AND s.expires_at > NOW()
                """,
                (token_hash,),
            )
            row = cur.fetchone()
            if not row:
                return None
            d = dict(row)
            d["permissions"] = resolve_user_permissions(d["role"], d.get("permissions"))
            return d


def revoke_session(raw_token: str) -> None:
    token_hash = hash_secret(raw_token)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM user_sessions WHERE token_hash = %s", (token_hash,)
            )
        conn.commit()


# ---------------------------------------------------------------------------
# API Keys
# ---------------------------------------------------------------------------


def create_api_key(name: str, created_by: str) -> Dict[str, Any]:
    raw_key = f"ocrk_{secrets.token_urlsafe(32)}"
    key_prefix = raw_key[:14]
    key_hash = hash_secret(raw_key)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO api_keys (name, key_prefix, key_hash, created_by, is_active)
                VALUES (%s, %s, %s, %s, TRUE)
                RETURNING id, name, key_prefix, created_by, is_active, created_at
                """,
                (name, key_prefix, key_hash, created_by),
            )
            row = dict(cur.fetchone())
        conn.commit()
    row["api_key"] = raw_key  # Only returned once upon creation
    row["created_at"] = row["created_at"].isoformat()
    return row


def list_api_keys() -> List[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, name, key_prefix, created_by, is_active, last_used_at, created_at
                FROM api_keys
                ORDER BY created_at DESC
                """
            )
            rows = []
            for r in cur.fetchall():
                d = dict(r)
                d["created_at"] = d["created_at"].isoformat() if d["created_at"] else None
                d["last_used_at"] = (
                    d["last_used_at"].isoformat() if d["last_used_at"] else None
                )
                rows.append(d)
            return rows


def revoke_api_key(key_id: int) -> bool:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE api_keys SET is_active = FALSE WHERE id = %s RETURNING id",
                (key_id,),
            )
            updated = cur.fetchone() is not None
        conn.commit()
    return updated


def verify_api_key(raw_key: str) -> Optional[Dict[str, Any]]:
    key_hash = hash_secret(raw_key)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE api_keys
                SET last_used_at = NOW()
                WHERE key_hash = %s AND is_active = TRUE
                RETURNING id, name, key_prefix, created_by
                """,
                (key_hash,),
            )
            row = cur.fetchone()
        conn.commit()
    return dict(row) if row else None


# ---------------------------------------------------------------------------
# OCR Batches
# ---------------------------------------------------------------------------


def create_batch(
    name: str, doc_type: str, total_files: int, created_by: str
) -> str:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO ocr_batches (name, doc_type, total_files, status, created_by)
                VALUES (%s, %s, %s, 'processing', %s)
                RETURNING id
                """,
                (name, doc_type, total_files, created_by),
            )
            batch_id = str(cur.fetchone()["id"])
        conn.commit()
    return batch_id


def finalize_batch(
    batch_id: str, completed_files: int, failed_files: int
) -> Dict[str, Any]:
    if failed_files == 0:
        status = "completed"
    elif completed_files > 0:
        status = "partial_error"
    else:
        status = "failed"

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE ocr_batches
                SET completed_files = %s,
                    failed_files = %s,
                    status = %s,
                    completed_at = NOW()
                WHERE id = %s
                RETURNING id, name, doc_type, total_files, completed_files, failed_files,
                          status, created_by, created_at, completed_at
                """,
                (completed_files, failed_files, status, batch_id),
            )
            row = dict(cur.fetchone())
        conn.commit()
    row["id"] = str(row["id"])
    row["created_at"] = row["created_at"].isoformat()
    row["completed_at"] = row["completed_at"].isoformat() if row["completed_at"] else None
    return row


def list_batches(limit: int = 30) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, name, doc_type, total_files, completed_files, failed_files,
                       status, created_by, created_at, completed_at
                FROM ocr_batches
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (limit,),
            )
            out = []
            for r in cur.fetchall():
                d = dict(r)
                d["id"] = str(d["id"])
                d["created_at"] = d["created_at"].isoformat()
                d["completed_at"] = (
                    d["completed_at"].isoformat() if d["completed_at"] else None
                )
                out.append(d)
            return out


def get_batch_with_documents(batch_id: str) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, name, doc_type, total_files, completed_files, failed_files,
                       status, created_by, created_at, completed_at
                FROM ocr_batches
                WHERE id = %s
                """,
                (batch_id,),
            )
            batch = cur.fetchone()
            if not batch:
                return None
            batch_d = dict(batch)
            batch_d["id"] = str(batch_d["id"])
            batch_d["created_at"] = batch_d["created_at"].isoformat()
            batch_d["completed_at"] = (
                batch_d["completed_at"].isoformat() if batch_d["completed_at"] else None
            )

            cur.execute(
                """
                SELECT id, filename, doc_type, total_pages, processed_pages,
                       avg_confidence, elapsed_seconds, full_text, structured_data,
                       is_edited, created_at
                FROM ocr_documents
                WHERE batch_id = %s
                ORDER BY created_at ASC
                """,
                (batch_id,),
            )
            docs = []
            for r in cur.fetchall():
                dd = dict(r)
                dd["id"] = str(dd["id"])
                dd["created_at"] = dd["created_at"].isoformat()
                docs.append(dd)
            batch_d["documents"] = docs
            return batch_d


# ---------------------------------------------------------------------------
# OCR Documents & Pages (Riwayat & Edit Hasil)
# ---------------------------------------------------------------------------


_UNIQUE_KEY_FIELDS_BY_CLASS: Dict[str, List[str]] = {
    "ktp": ["nik"],
    "npwp": ["no_npwp", "nik_npwp16"],
    "kk": ["no_kk"],
    "paspor": ["no_paspor"],
    "sim": ["no_sim"],
    "kartu_indonesia_sehat": ["nomor_kartu", "nik"],
    "stnk": ["nomor_registrasi", "nomor_rangka"],
    "invoice": ["invoice_number"],
    "faktur_pajak": ["nomor_faktur"],
    "kwitansi": ["nomor_kwitansi", "no_kwitansi"],
    "po": ["po_number", "nomor_po"],
    "surat_jalan": ["nomor_surat_jalan", "no_surat_jalan", "delivery_number"],
    "kontrak": ["nomor_kontrak"],
}


def extract_unique_doc_key(doc_type: str, structured: Optional[Dict[str, Any]]) -> str:
    """Extract a normalized unique business identifier (e.g. 'ktp:3374091408630002', 'invoice:inv-2026-0099')."""
    dt = str(doc_type or "general").strip().lower()
    if not isinstance(structured, dict):
        return ""
    fields = structured.get("fields") if isinstance(structured.get("fields"), dict) else structured
    if not isinstance(fields, dict):
        return ""
    cand_keys = _UNIQUE_KEY_FIELDS_BY_CLASS.get(dt) or ["invoice_number", "nomor_faktur", "nik", "no_npwp", "no_kk", "no_paspor"]
    for k in cand_keys:
        raw = str(fields.get(k) or "").strip()
        if not raw or raw.lower() in ("-", "null", "none", "n/a"):
            continue
        norm = re.sub(r"[^A-Za-z0-9]", "", raw).upper()
        if len(norm) >= 5:
            return f"{dt}:{norm}"[:180]
    return ""


def find_duplicate_document(
    file_sha256: str = "",
    unique_doc_key: str = "",
    exclude_doc_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Find the most recent existing document matching exact file SHA-256 or normalized unique business key."""
    sha = str(file_sha256 or "").strip().lower()
    ukey = str(unique_doc_key or "").strip()
    if not sha and not ukey:
        return None
    with get_conn() as conn:
        with conn.cursor() as cur:
            if sha:
                if exclude_doc_id:
                    cur.execute(
                        """
                        SELECT id, filename, doc_type, avg_confidence, verification_status,
                               created_by, created_at, file_sha256, unique_doc_key
                        FROM ocr_documents
                        WHERE file_sha256 = %s AND id::text <> %s
                        ORDER BY created_at DESC
                        LIMIT 1
                        """,
                        (sha, str(exclude_doc_id)),
                    )
                else:
                    cur.execute(
                        """
                        SELECT id, filename, doc_type, avg_confidence, verification_status,
                               created_by, created_at, file_sha256, unique_doc_key
                        FROM ocr_documents
                        WHERE file_sha256 = %s
                        ORDER BY created_at DESC
                        LIMIT 1
                        """,
                        (sha,),
                    )
                row = cur.fetchone()
                if row:
                    return {
                        "match_type": "exact_file",
                        "document_id": str(row["id"]),
                        "filename": row["filename"],
                        "doc_type": row["doc_type"],
                        "avg_confidence": float(row["avg_confidence"] or 0.0),
                        "verification_status": row["verification_status"] or "approved",
                        "created_by": row["created_by"] or "unknown",
                        "created_at": row["created_at"].isoformat() if row.get("created_at") else "",
                        "unique_doc_key": row.get("unique_doc_key") or "",
                    }
            if ukey:
                if exclude_doc_id:
                    cur.execute(
                        """
                        SELECT id, filename, doc_type, avg_confidence, verification_status,
                               created_by, created_at, file_sha256, unique_doc_key
                        FROM ocr_documents
                        WHERE unique_doc_key = %s AND id::text <> %s
                        ORDER BY created_at DESC
                        LIMIT 1
                        """,
                        (ukey, str(exclude_doc_id)),
                    )
                else:
                    cur.execute(
                        """
                        SELECT id, filename, doc_type, avg_confidence, verification_status,
                               created_by, created_at, file_sha256, unique_doc_key
                        FROM ocr_documents
                        WHERE unique_doc_key = %s
                        ORDER BY created_at DESC
                        LIMIT 1
                        """,
                        (ukey,),
                    )
                row = cur.fetchone()
                if row:
                    return {
                        "match_type": "same_unique_key",
                        "document_id": str(row["id"]),
                        "filename": row["filename"],
                        "doc_type": row["doc_type"],
                        "avg_confidence": float(row["avg_confidence"] or 0.0),
                        "verification_status": row["verification_status"] or "approved",
                        "created_by": row["created_by"] or "unknown",
                        "created_at": row["created_at"].isoformat() if row.get("created_at") else "",
                        "unique_doc_key": row.get("unique_doc_key") or "",
                    }
    return None


def save_ocr_document(
    result: Dict[str, Any],
    file_ext: str,
    file_size_bytes: int,
    created_by: str = "anonymous",
    batch_id: str | None = None,
    verification_status: str = "approved",
    validation_issues: Optional[List[str]] = None,
    external_ref_id: str = "",
    file_sha256: str = "",
    unique_doc_key: str = "",
) -> str:
    pages = result.get("pages", [])
    combined_text = "\n\n".join(p.get("full_text", "") for p in pages).strip()
    avg_conf = (
        sum(float(p.get("avg_confidence", 0.0)) for p in pages) / len(pages)
        if pages
        else 0.0
    )
    first_structured = pages[0].get("structured", {}) if pages else {}
    eff_ukey = str(unique_doc_key or "").strip() or extract_unique_doc_key(
        result.get("doc_type", "general"), first_structured
    )

    # Strip base64 preview images before persisting JSONB to keep DB lean
    clean_result = {
        **result,
        "pages": [
            {k: v for k, v in p.items() if k != "preview_base64"} for p in pages
        ],
    }

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO ocr_documents (
                    batch_id, filename, file_ext, file_size_bytes, doc_type, engine,
                    total_pages, processed_pages, avg_confidence, elapsed_seconds,
                    full_text, structured_data, raw_result, created_by,
                    verification_status, validation_issues, external_ref_id,
                    file_sha256, unique_doc_key
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    batch_id,
                    result.get("filename", "document"),
                    file_ext,
                    file_size_bytes,
                    result.get("doc_type", "general"),
                    result.get("engine", ""),
                    int(result.get("total_pages", 1)),
                    int(result.get("processed_pages", len(pages))),
                    round(avg_conf, 4),
                    float(result.get("elapsed_seconds", 0.0)),
                    combined_text,
                    Jsonb(first_structured),
                    Jsonb(clean_result),
                    created_by,
                    verification_status,
                    Jsonb(validation_issues or []),
                    str(external_ref_id or "").strip()[:160],
                    str(file_sha256 or "").strip().lower()[:64],
                    eff_ukey[:180],
                ),
            )
            doc_id = str(cur.fetchone()["id"])

            for p in pages:
                cur.execute(
                    """
                    INSERT INTO ocr_pages (
                        document_id, page_number, width, height,
                        full_text, avg_confidence, blocks, structured_data
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        doc_id,
                        int(p.get("page", 1)),
                        int(p.get("width", 0)),
                        int(p.get("height", 0)),
                        p.get("full_text", ""),
                        float(p.get("avg_confidence", 0.0)),
                        Jsonb(p.get("blocks", [])),
                        Jsonb(p.get("structured", {})),
                    ),
                )
        conn.commit()
    return doc_id


def list_documents(
    q: str = "", doc_type: str = "", limit: int = 50, offset: int = 0
) -> Dict[str, Any]:
    q_clean = q.strip()
    like_q = f"%{q_clean}%" if q_clean else ""
    dt_clean = doc_type.strip().lower()
    if dt_clean == "all":
        dt_clean = ""

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*) AS total
                FROM ocr_documents
                WHERE (%s = '' OR filename ILIKE %s OR full_text ILIKE %s)
                  AND (%s = '' OR doc_type = %s)
                """,
                (q_clean, like_q, like_q, dt_clean, dt_clean),
            )
            total = int(cur.fetchone()["total"])

            cur.execute(
                """
                SELECT id, batch_id, filename, file_ext, file_size_bytes, doc_type,
                       total_pages, processed_pages, avg_confidence, elapsed_seconds,
                       LEFT(full_text, 220) AS snippet, is_edited, edited_by, edited_at,
                       created_by, created_at
                FROM ocr_documents
                WHERE (%s = '' OR filename ILIKE %s OR full_text ILIKE %s)
                  AND (%s = '' OR doc_type = %s)
                ORDER BY created_at DESC
                LIMIT %s OFFSET %s
                """,
                (q_clean, like_q, like_q, dt_clean, dt_clean, limit, offset),
            )
            items = []
            for r in cur.fetchall():
                d = dict(r)
                d["id"] = str(d["id"])
                d["batch_id"] = str(d["batch_id"]) if d["batch_id"] else None
                d["created_at"] = d["created_at"].isoformat()
                d["edited_at"] = d["edited_at"].isoformat() if d["edited_at"] else None
                items.append(d)

    return {"total": total, "items": items}


def get_document(doc_id: str) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM ocr_documents WHERE id = %s", (doc_id,))
            doc = cur.fetchone()
            if not doc:
                return None
            d = dict(doc)
            d["id"] = str(d["id"])
            d["batch_id"] = str(d["batch_id"]) if d["batch_id"] else None
            for ts_col in ("created_at", "updated_at", "edited_at"):
                d[ts_col] = d[ts_col].isoformat() if d[ts_col] else None

            cur.execute(
                """
                SELECT page_number AS page, width, height, full_text,
                       avg_confidence, blocks, structured_data AS structured
                FROM ocr_pages
                WHERE document_id = %s
                ORDER BY page_number ASC
                """,
                (doc_id,),
            )
            d["pages"] = [dict(r) for r in cur.fetchall()]
            return d


def update_document(
    doc_id: str,
    full_text: Optional[str],
    structured_data: Optional[Dict[str, Any]],
    edited_by: str,
    doc_type: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    doc = get_document(doc_id)
    if not doc:
        return None

    new_text = doc["full_text"] if full_text is None else full_text
    new_structured = (
        doc["structured_data"] if structured_data is None else structured_data
    )
    new_doc_type = (doc_type or doc["doc_type"] or "general").strip().lower()

    # Keep raw_result & first page in sync so re-export reflects edits
    raw_result = dict(doc.get("raw_result") or {})
    raw_result["document_type"] = new_doc_type
    pages = raw_result.get("pages") or []
    if pages:
        pages[0]["full_text"] = new_text
        pages[0]["structured"] = new_structured
        raw_result["pages"] = pages

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE ocr_documents
                SET doc_type = %s,
                    full_text = %s,
                    structured_data = %s,
                    raw_result = %s,
                    is_edited = TRUE,
                    edited_by = %s,
                    edited_at = NOW(),
                    updated_at = NOW()
                WHERE id = %s
                """,
                (
                    new_doc_type,
                    new_text,
                    Jsonb(new_structured),
                    Jsonb(raw_result),
                    edited_by,
                    doc_id,
                ),
            )
            cur.execute(
                """
                UPDATE ocr_pages
                SET full_text = %s,
                    structured_data = %s
                WHERE document_id = %s AND page_number = 1
                """,
                (new_text, Jsonb(new_structured), doc_id),
            )
        conn.commit()
    return get_document(doc_id)


def delete_document(doc_id: str) -> bool:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM ocr_documents WHERE id = %s RETURNING id", (doc_id,)
            )
            deleted = cur.fetchone() is not None
        conn.commit()
    return deleted


# ---------------------------------------------------------------------------
# Audit Logs
# ---------------------------------------------------------------------------


def write_audit_log(
    actor: str,
    auth_method: str,
    action: str,
    resource_type: str = "",
    resource_id: str = "",
    ip_address: str = "",
    status_code: int = 200,
    details: Optional[Dict[str, Any]] = None,
) -> None:
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO audit_logs (
                        actor, auth_method, action, resource_type, resource_id,
                        ip_address, status_code, details
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        actor,
                        auth_method,
                        action,
                        resource_type,
                        str(resource_id),
                        ip_address,
                        status_code,
                        Jsonb(details or {}),
                    ),
                )
            conn.commit()
    except Exception:
        # Audit logging must never crash the primary OCR request
        pass


def list_audit_logs(limit: int = 100) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, actor, auth_method, action, resource_type, resource_id,
                       ip_address, status_code, details, created_at
                FROM audit_logs
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (limit,),
            )
            out = []
            for r in cur.fetchall():
                d = dict(r)
                d["created_at"] = d["created_at"].isoformat()
                out.append(d)
            return out


# ---------------------------------------------------------------------------
# Learned Corrections (Learning Center)
# ---------------------------------------------------------------------------


def upsert_learned_correction(
    doc_type: str,
    field_name: str,
    raw_value: str,
    corrected_value: str,
    created_by: str,
    source_document_id: Optional[str] = None,
    status: str = "pending",
    approved_by: Optional[str] = None,
) -> Dict[str, Any]:
    raw_clean = raw_value.strip()
    corr_clean = corrected_value.strip()
    dtype = (doc_type or "all").strip().lower()
    fname = (field_name or "*").strip()

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO learned_corrections (
                    doc_type, field_name, raw_value, corrected_value,
                    status, source_document_id, created_by, approved_by,
                    approved_at
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s,
                    CASE WHEN %s = 'approved' THEN NOW() ELSE NULL END
                )
                ON CONFLICT (doc_type, field_name, raw_value)
                DO UPDATE SET
                    corrected_value = EXCLUDED.corrected_value,
                    status = CASE
                        WHEN learned_corrections.status = 'approved' AND EXCLUDED.status = 'pending'
                        THEN learned_corrections.status
                        ELSE EXCLUDED.status
                    END,
                    approved_by = COALESCE(EXCLUDED.approved_by, learned_corrections.approved_by),
                    approved_at = CASE
                        WHEN EXCLUDED.status = 'approved' THEN NOW()
                        ELSE learned_corrections.approved_at
                    END
                RETURNING *
                """,
                (
                    dtype,
                    fname,
                    raw_clean,
                    corr_clean,
                    status,
                    source_document_id,
                    created_by,
                    approved_by,
                    status,
                ),
            )
            row = _serialize_learning_row(dict(cur.fetchone()))
        conn.commit()
    return row


def _serialize_learning_row(d: Dict[str, Any]) -> Dict[str, Any]:
    d["source_document_id"] = (
        str(d["source_document_id"]) if d.get("source_document_id") else None
    )
    for ts in ("created_at", "approved_at", "last_applied_at"):
        d[ts] = d[ts].isoformat() if d.get(ts) else None
    return d


def list_learned_corrections(
    status: str = "all", doc_type: str = "all", limit: int = 200
) -> List[Dict[str, Any]]:
    conds = []
    params: List[Any] = []
    st_clean = "" if (not status or status == "all") else status.strip()
    dt_clean = "" if (not doc_type or doc_type == "all") else doc_type.strip().lower()

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT lc.*, d.filename AS source_filename
                FROM learned_corrections lc
                LEFT JOIN ocr_documents d ON d.id = lc.source_document_id
                WHERE (%s = '' OR lc.status = %s)
                  AND (%s = '' OR lc.doc_type = %s OR lc.doc_type = 'all')
                ORDER BY
                    CASE lc.status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END,
                    lc.hit_count DESC,
                    lc.created_at DESC
                LIMIT %s
                """,
                (st_clean, st_clean, dt_clean, dt_clean, limit),
            )
            return [_serialize_learning_row(dict(r)) for r in cur.fetchall()]


def set_learned_correction_status(
    rule_id: int, status: str, reviewer: str
) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE learned_corrections
                SET status = %s,
                    approved_by = %s,
                    approved_at = NOW()
                WHERE id = %s
                RETURNING *
                """,
                (status, reviewer, rule_id),
            )
            row = cur.fetchone()
        conn.commit()
    return _serialize_learning_row(dict(row)) if row else None


def delete_learned_correction(rule_id: int) -> bool:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM learned_corrections WHERE id = %s RETURNING id",
                (rule_id,),
            )
            ok = cur.fetchone() is not None
        conn.commit()
    return ok


def get_approved_corrections(doc_type: str) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, doc_type, field_name, raw_value, corrected_value
                FROM learned_corrections
                WHERE status = 'approved'
                  AND (doc_type = %s OR doc_type = 'all')
                ORDER BY LENGTH(raw_value) DESC
                """,
                ((doc_type or "general").lower(),),
            )
            return [dict(r) for r in cur.fetchall()]


def increment_learning_hits(rule_ids: List[int]) -> None:
    if not rule_ids:
        return
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE learned_corrections
                    SET hit_count = hit_count + 1,
                        last_applied_at = NOW()
                    WHERE id = ANY(%s)
                    """,
                    (list(set(rule_ids)),),
                )
            conn.commit()
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Document Templates (Visual Layout ROI Templates)
# ---------------------------------------------------------------------------


def _serialize_template_row(d: Dict[str, Any]) -> Dict[str, Any]:
    d["id"] = str(d["id"])
    for ts in ("created_at", "updated_at"):
        d[ts] = d[ts].isoformat() if d.get(ts) else None
    return d


def create_document_template(
    name: str,
    doc_type: str,
    match_keywords: List[str],
    fields_schema: List[Dict[str, Any]],
    created_by: str,
) -> Dict[str, Any]:
    clean_kw = [k.strip() for k in match_keywords if k and k.strip()]
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO document_templates (
                    name, doc_type, match_keywords, fields_schema, is_active, created_by
                )
                VALUES (%s, %s, %s, %s, TRUE, %s)
                RETURNING *
                """,
                (
                    name.strip(),
                    (doc_type or "custom").strip().lower(),
                    clean_kw,
                    Jsonb(fields_schema),
                    created_by,
                ),
            )
            row = _serialize_template_row(dict(cur.fetchone()))
        conn.commit()
    return row


def list_document_templates(active_only: bool = False) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT * FROM document_templates
                WHERE (%s = FALSE OR is_active = TRUE)
                ORDER BY created_at DESC
                """,
                (bool(active_only),),
            )
            return [_serialize_template_row(dict(r)) for r in cur.fetchall()]


def get_document_template(template_id: str) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM document_templates WHERE id = %s", (template_id,)
            )
            row = cur.fetchone()
            return _serialize_template_row(dict(row)) if row else None


def update_document_template(
    template_id: str,
    name: Optional[str],
    doc_type: Optional[str],
    match_keywords: Optional[List[str]],
    fields_schema: Optional[List[Dict[str, Any]]],
    is_active: Optional[bool],
) -> Optional[Dict[str, Any]]:
    existing = get_document_template(template_id)
    if not existing:
        return None
    new_name = existing["name"] if name is None else name.strip()
    new_dtype = existing["doc_type"] if doc_type is None else doc_type.strip().lower()
    new_kw = (
        existing["match_keywords"]
        if match_keywords is None
        else [k.strip() for k in match_keywords if k and k.strip()]
    )
    new_schema = existing["fields_schema"] if fields_schema is None else fields_schema
    new_active = existing["is_active"] if is_active is None else is_active

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE document_templates
                SET name = %s,
                    doc_type = %s,
                    match_keywords = %s,
                    fields_schema = %s,
                    is_active = %s,
                    updated_at = NOW()
                WHERE id = %s
                RETURNING *
                """,
                (
                    new_name,
                    new_dtype,
                    new_kw,
                    Jsonb(new_schema),
                    new_active,
                    template_id,
                ),
            )
            row = _serialize_template_row(dict(cur.fetchone()))
        conn.commit()
    return row


def delete_document_template(template_id: str) -> bool:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM document_templates WHERE id = %s RETURNING id",
                (template_id,),
            )
            ok = cur.fetchone() is not None
        conn.commit()
    return ok


# ---------------------------------------------------------------------------
# User Management & Admin Dashboard Analytics
# ---------------------------------------------------------------------------


def list_users() -> List[Dict[str, Any]]:
    _ensure_enterprise_tables()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, username, full_name, role, permissions,
                       COALESCE(department, 'ALL') AS department,
                       COALESCE(allowed_doc_types, '[]'::jsonb) AS allowed_doc_types,
                       is_active, created_at, last_login_at
                FROM users
                ORDER BY id ASC
                """
            )
            out = []
            for r in cur.fetchall():
                d = dict(r)
                d["permissions"] = resolve_user_permissions(d["role"], d.get("permissions"))
                d["allowed_doc_types"] = list(d.get("allowed_doc_types") or [])
                d["created_at"] = d["created_at"].isoformat() if d["created_at"] else None
                d["last_login_at"] = d["last_login_at"].isoformat() if d["last_login_at"] else None
                out.append(d)
            return out


def create_user(
    username: str,
    full_name: str,
    password: str,
    role: str = "operator",
    permissions: Optional[Dict[str, bool]] = None,
    department: str = "ALL",
    allowed_doc_types: Optional[List[str]] = None,
) -> Dict[str, Any]:
    _ensure_enterprise_tables()
    clean_role = "admin" if role == "admin" else "operator"
    perms = resolve_user_permissions(clean_role, permissions)
    clean_dept = str(department or "ALL").strip()[:80] or "ALL"
    clean_types = [str(t).strip().lower() for t in (allowed_doc_types or []) if str(t).strip()]
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO users (username, full_name, password_hash, role, permissions, department, allowed_doc_types, is_active)
                VALUES (%s, %s, %s, %s, %s, %s, %s, TRUE)
                RETURNING id, username, full_name, role, permissions, department, allowed_doc_types, is_active, created_at, last_login_at
                """,
                (username.strip(), full_name.strip(), hash_password(password), clean_role, Jsonb(perms), clean_dept, Jsonb(clean_types)),
            )
            d = dict(cur.fetchone())
        conn.commit()
    d["permissions"] = resolve_user_permissions(d["role"], d.get("permissions"))
    d["allowed_doc_types"] = list(d.get("allowed_doc_types") or [])
    d["created_at"] = d["created_at"].isoformat() if d["created_at"] else None
    d["last_login_at"] = d["last_login_at"].isoformat() if d["last_login_at"] else None
    return d


def update_user_account(
    user_id: int,
    full_name: Optional[str] = None,
    role: Optional[str] = None,
    is_active: Optional[bool] = None,
    new_password: Optional[str] = None,
    permissions: Optional[Dict[str, bool]] = None,
    department: Optional[str] = None,
    allowed_doc_types: Optional[List[str]] = None,
) -> Optional[Dict[str, Any]]:
    _ensure_enterprise_tables()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM users WHERE id = %s", (user_id,))
            existing = cur.fetchone()
            if not existing:
                return None
            n_full = existing["full_name"] if full_name is None else full_name.strip()
            n_role = existing["role"] if role is None else ("admin" if role == "admin" else "operator")
            n_active = existing["is_active"] if is_active is None else is_active
            n_hash = (
                hash_password(new_password)
                if new_password and len(new_password) >= 6
                else existing["password_hash"]
            )
            n_perms = (
                resolve_user_permissions(n_role, existing.get("permissions"))
                if permissions is None
                else resolve_user_permissions(n_role, permissions)
            )
            n_dept = existing.get("department", "ALL") if department is None else (str(department or "ALL").strip()[:80] or "ALL")
            n_types = (
                list(existing.get("allowed_doc_types") or [])
                if allowed_doc_types is None
                else [str(t).strip().lower() for t in allowed_doc_types if str(t).strip()]
            )
            cur.execute(
                """
                UPDATE users
                SET full_name = %s, role = %s, is_active = %s, password_hash = %s,
                    permissions = %s, department = %s, allowed_doc_types = %s
                WHERE id = %s
                RETURNING id, username, full_name, role, permissions, department, allowed_doc_types, is_active, created_at, last_login_at
                """,
                (n_full, n_role, n_active, n_hash, Jsonb(n_perms), n_dept, Jsonb(n_types), user_id),
            )
            d = dict(cur.fetchone())
        conn.commit()
    d["permissions"] = resolve_user_permissions(d["role"], d.get("permissions"))
    d["allowed_doc_types"] = list(d.get("allowed_doc_types") or [])
    d["created_at"] = d["created_at"].isoformat() if d["created_at"] else None
    d["last_login_at"] = d["last_login_at"].isoformat() if d["last_login_at"] else None
    return d


# ---------------------------------------------------------------------------
# System Settings (Dynamic runtime configuration in PostgreSQL)
# ---------------------------------------------------------------------------


def get_system_settings() -> Dict[str, Any]:
    """Return dynamic runtime settings from PostgreSQL with env fallbacks."""
    defaults = {
        "max_file_size_mb": MAX_FILE_SIZE_MB,
        "max_pdf_pages": MAX_PDF_PAGES,
        "pdf_render_dpi": PDF_RENDER_DPI,
        "default_ocr_engine": DEFAULT_OCR_ENGINE,
        "allowed_extensions": sorted(ALLOWED_EXTENSIONS),
        "retention_enabled": True,
        "retention_doc_days": 90,
        "retention_preview_days": 30,
        "retention_audit_days": 180,
        "retention_cleanup_interval_hours": 6,
        "retention_hotfolder_days": 7,
        "retention_max_storage_mb": 1024,
        "retention_max_db_documents": 5000,
        "hotfolder_enabled": False,
        "hotfolder_inbox_dir": "",
        "hotfolder_output_dir": "",
        "hotfolder_poll_seconds": 15,
        "hotfolder_export_formats": "json,xlsx,pdf",
        "workflow_strict_export": True,
        "llm_fallback_enabled": False,
        "llm_endpoint_url": "http://127.0.0.1:11434",
        "llm_model_name": "qwen2.5:1.5b",
        "llm_trigger_mode": "fallback",
        "llm_timeout_seconds": 45,
    }
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT key, value, updated_by, updated_at FROM system_settings")
                rows = {r["key"]: r for r in cur.fetchall()}
    except Exception:
        return defaults

    def _int_val(k: str, fallback: int, lo: int, hi: int) -> int:
        try:
            v = int(rows[k]["value"]) if k in rows else fallback
            return max(lo, min(hi, v))
        except Exception:
            return fallback

    def _bool_val(k: str, fallback: bool) -> bool:
        if k not in rows:
            return fallback
        return str(rows[k]["value"]).strip().lower() in ("1", "true", "yes", "on")

    raw_exts = rows["allowed_extensions"]["value"] if "allowed_extensions" in rows else ",".join(defaults["allowed_extensions"])
    exts = [e.strip().lower() for e in raw_exts.split(",") if e.strip().startswith(".")]
    if not exts:
        exts = defaults["allowed_extensions"]

    eng = rows["default_ocr_engine"]["value"].strip().lower() if "default_ocr_engine" in rows else defaults["default_ocr_engine"]
    if eng not in ("paddleocr", "tesseract", "hybrid"):
        eng = "paddleocr"

    llm_trigger = rows["llm_trigger_mode"]["value"].strip().lower() if "llm_trigger_mode" in rows else "fallback"
    if llm_trigger not in ("fallback", "always"):
        llm_trigger = "fallback"

    out: Dict[str, Any] = {
        "max_file_size_mb": _int_val("max_file_size_mb", MAX_FILE_SIZE_MB, 1, 500),
        "max_pdf_pages": _int_val("max_pdf_pages", MAX_PDF_PAGES, 1, 500),
        "pdf_render_dpi": _int_val("pdf_render_dpi", PDF_RENDER_DPI, 100, 300),
        "default_ocr_engine": eng,
        "allowed_extensions": exts,
        "retention_enabled": _bool_val("retention_enabled", True),
        "retention_doc_days": _int_val("retention_doc_days", 90, 0, 3650),
        "retention_preview_days": _int_val("retention_preview_days", 30, 0, 3650),
        "retention_audit_days": _int_val("retention_audit_days", 180, 0, 3650),
        "retention_cleanup_interval_hours": _int_val("retention_cleanup_interval_hours", 6, 1, 168),
        "retention_hotfolder_days": _int_val("retention_hotfolder_days", 7, 0, 365),
        "retention_max_storage_mb": _int_val("retention_max_storage_mb", 1024, 0, 102400),
        "retention_max_db_documents": _int_val("retention_max_db_documents", 5000, 0, 500000),
        "hotfolder_enabled": _bool_val("hotfolder_enabled", False),
        "hotfolder_inbox_dir": (rows["hotfolder_inbox_dir"]["value"].strip() if "hotfolder_inbox_dir" in rows else ""),
        "hotfolder_output_dir": (rows["hotfolder_output_dir"]["value"].strip() if "hotfolder_output_dir" in rows else ""),
        "hotfolder_poll_seconds": _int_val("hotfolder_poll_seconds", 15, 5, 3600),
        "hotfolder_export_formats": (rows["hotfolder_export_formats"]["value"].strip() if "hotfolder_export_formats" in rows else "json,xlsx,pdf"),
        "workflow_strict_export": _bool_val("workflow_strict_export", True),
        "llm_fallback_enabled": _bool_val("llm_fallback_enabled", False),
        "llm_endpoint_url": (rows["llm_endpoint_url"]["value"].strip() if "llm_endpoint_url" in rows else defaults["llm_endpoint_url"]),
        "llm_model_name": (rows["llm_model_name"]["value"].strip() if "llm_model_name" in rows else defaults["llm_model_name"]),
        "llm_trigger_mode": llm_trigger,
        "llm_timeout_seconds": _int_val("llm_timeout_seconds", 25, 5, 120),
    }
    # Preserve dynamic enterprise settings (gemini_*, imap_*, ldap_*, offline_license_key, license_enforce_strict, etc.)
    for rk, rrow in rows.items():
        if rk not in out:
            out[rk] = rrow["value"]
    return out


def save_system_settings(updates: Dict[str, Any], updated_by: str) -> Dict[str, Any]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            for k, v in updates.items():
                if isinstance(v, list):
                    val_str = ",".join(str(x).strip().lower() for x in v if str(x).strip())
                else:
                    val_str = str(v).strip()
                cur.execute(
                    """
                    INSERT INTO system_settings (key, value, updated_by, updated_at)
                    VALUES (%s, %s, %s, NOW())
                    ON CONFLICT (key) DO UPDATE SET
                        value = EXCLUDED.value,
                        updated_by = EXCLUDED.updated_by,
                        updated_at = NOW()
                    """,
                    (k, val_str, updated_by),
                )
        conn.commit()
    return get_system_settings()


def delete_user_account(user_id: int) -> bool:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM users WHERE id = %s RETURNING id", (user_id,))
            ok = cur.fetchone() is not None
        conn.commit()
    return ok


def _parse_idr_amount(raw_val: Any) -> float:
    """Parse Indonesian/international currency string into float Rupiah safely."""
    if raw_val is None:
        return 0.0
    if isinstance(raw_val, (int, float)):
        return float(raw_val) if raw_val > 0 else 0.0
    s = str(raw_val).strip()
    if not s:
        return 0.0
    # Strip currency prefix/suffix
    s = re.sub(r"(?i)(rp\.?|idr|usd|\$|,-)", "", s).strip()
    # Keep only digits, dots, commas
    s = re.sub(r"[^0-9.,]", "", s)
    if not s:
        return 0.0
    # Handle Indonesian dot-thousands with optional comma-decimal (e.g. 1.346.946.105 or 1.250.000,00)
    if "." in s and "," in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "." in s:
        parts = s.split(".")
        if len(parts) > 2 or (len(parts) == 2 and len(parts[1]) == 3):
            s = s.replace(".", "")
    elif "," in s:
        parts = s.split(",")
        if len(parts) > 2 or (len(parts) == 2 and len(parts[1]) == 3):
            s = s.replace(",", "")
        else:
            s = s.replace(",", ".")
    try:
        v = float(s)
        return v if 0 < v < 1e14 else 0.0
    except ValueError:
        return 0.0


def get_dashboard_stats(days: int = 14) -> Dict[str, Any]:
    """Aggregate live OCR, Learning, Verification, Vendor Invoice, and Audit analytics from PostgreSQL."""
    days = max(7, min(90, int(days or 14)))
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    COUNT(*) AS total_documents,
                    COALESCE(SUM(processed_pages), 0) AS total_pages,
                    COALESCE(AVG(avg_confidence), 0.0) AS avg_confidence,
                    COALESCE(AVG(elapsed_seconds), 0.0) AS avg_elapsed,
                    COUNT(*) FILTER (WHERE is_edited = TRUE) AS edited_documents,
                    COUNT(*) FILTER (WHERE verification_status = 'approved') AS approved_documents,
                    COUNT(*) FILTER (WHERE verification_status = 'needs_review') AS needs_review_documents,
                    COUNT(*) FILTER (WHERE verification_status = 'rejected') AS rejected_documents,
                    COUNT(*) FILTER (WHERE created_at >= NOW() - INTERVAL '24 hours') AS docs_last_24h
                FROM ocr_documents
                """
            )
            doc_summary = dict(cur.fetchone())

            cur.execute("SELECT COUNT(*) AS total_batches FROM ocr_batches")
            total_batches = int(cur.fetchone()["total_batches"])

            cur.execute(
                """
                SELECT
                    COUNT(*) FILTER (WHERE status = 'pending') AS pending,
                    COUNT(*) FILTER (WHERE status = 'approved') AS approved,
                    COUNT(*) FILTER (WHERE status = 'rejected') AS rejected,
                    COALESCE(SUM(hit_count), 0) AS total_hits
                FROM learned_corrections
                """
            )
            learning_summary = dict(cur.fetchone())

            cur.execute("SELECT COUNT(*) AS total FROM document_templates WHERE is_active = TRUE")
            active_templates = int(cur.fetchone()["total"])

            cur.execute("SELECT COUNT(*) AS total FROM api_keys WHERE is_active = TRUE")
            active_api_keys = int(cur.fetchone()["total"])

            cur.execute("SELECT COUNT(*) AS total FROM users WHERE is_active = TRUE")
            active_users = int(cur.fetchone()["total"])

            # N-day daily trend (total, approved, needs_review)
            cur.execute(
                """
                SELECT
                    TO_CHAR(d.day, 'DD Mon') AS label,
                    d.day::date::text AS date,
                    COALESCE(COUNT(o.id), 0) AS count,
                    COALESCE(COUNT(o.id) FILTER (WHERE o.verification_status = 'approved'), 0) AS approved,
                    COALESCE(COUNT(o.id) FILTER (WHERE o.verification_status = 'needs_review'), 0) AS needs_review
                FROM generate_series(
                    CURRENT_DATE - (%s || ' days')::interval,
                    CURRENT_DATE,
                    INTERVAL '1 day'
                ) AS d(day)
                LEFT JOIN ocr_documents o
                    ON o.created_at::date = d.day::date
                GROUP BY d.day
                ORDER BY d.day ASC
                """,
                (str(days - 1),),
            )
            daily_trend = [
                {
                    "label": r["label"],
                    "date": r["date"],
                    "count": int(r["count"]),
                    "approved": int(r["approved"]),
                    "needs_review": int(r["needs_review"]),
                }
                for r in cur.fetchall()
            ]

            # Breakdown by doc_type (with accuracy & speed)
            cur.execute(
                """
                SELECT
                    doc_type,
                    COUNT(*) AS count,
                    ROUND(AVG(avg_confidence)::numeric * 100, 1) AS avg_conf_pct,
                    ROUND(AVG(elapsed_seconds)::numeric, 1) AS avg_seconds,
                    COUNT(*) FILTER (WHERE verification_status = 'approved') AS approved_count
                FROM ocr_documents
                GROUP BY doc_type
                ORDER BY count DESC
                """
            )
            by_doc_type = [
                {
                    "doc_type": r["doc_type"],
                    "count": int(r["count"]),
                    "avg_conf_pct": float(r["avg_conf_pct"] or 0.0),
                    "avg_seconds": float(r["avg_seconds"] or 0.0),
                    "approved_count": int(r["approved_count"] or 0),
                }
                for r in cur.fetchall()
            ]

            # Top Vendors & Total Invoice/Kwitansi/Faktur Value (IDR)
            cur.execute(
                """
                SELECT doc_type, avg_confidence, structured_data
                FROM ocr_documents
                WHERE doc_type IN ('invoice', 'kwitansi', 'faktur_pajak')
                  AND structured_data IS NOT NULL
                ORDER BY created_at DESC
                LIMIT 1000
                """
            )
            vendor_agg: Dict[str, Dict[str, Any]] = {}
            total_invoice_amount_idr = 0.0
            for r in cur.fetchall():
                sd = r["structured_data"] or {}
                fields = sd.get("fields") if isinstance(sd, dict) else {}
                if not isinstance(fields, dict):
                    continue
                raw_vendor = (
                    fields.get("merchant_or_header")
                    or fields.get("vendor_name")
                    or fields.get("nama_penjual")
                    or fields.get("penerbit")
                    or fields.get("telah_terima_dari")
                    or ""
                )
                v_name = re.sub(r"\s+", " ", str(raw_vendor).strip())
                if not v_name or len(v_name) < 2:
                    v_name = "(Vendor Tidak Teridentifikasi)"
                v_key = v_name.upper()[:60]
                amt = 0.0
                for ak in ("grand_total", "total_tagihan", "total", "nominal", "jumlah_harga_jual", "subtotal"):
                    amt = _parse_idr_amount(fields.get(ak))
                    if amt > 0:
                        break
                total_invoice_amount_idr += amt
                entry = vendor_agg.setdefault(
                    v_key,
                    {"vendor": v_name[:60], "count": 0, "total_amount_idr": 0.0, "conf_sum": 0.0},
                )
                entry["count"] += 1
                entry["total_amount_idr"] += amt
                entry["conf_sum"] += float(r["avg_confidence"] or 0.0)

            top_vendors = sorted(
                [
                    {
                        "vendor": v["vendor"],
                        "count": v["count"],
                        "total_amount_idr": round(v["total_amount_idr"], 0),
                        "avg_conf_pct": round((v["conf_sum"] / max(1, v["count"])) * 100, 1),
                    }
                    for v in vendor_agg.values()
                ],
                key=lambda x: (x["total_amount_idr"], x["count"]),
                reverse=True,
            )[:10]

            # Breakdown by engine
            cur.execute(
                """
                SELECT
                    CASE
                        WHEN engine ILIKE '%Hybrid%' THEN 'Hybrid (Paddle + Tesseract)'
                        WHEN engine ILIKE '%Tesseract%' THEN 'Tesseract OCR'
                        ELSE 'PaddleOCR (ONNX CPU)'
                    END AS engine_group,
                    COUNT(*) AS count,
                    ROUND(AVG(avg_confidence)::numeric * 100, 1) AS avg_conf_pct,
                    ROUND(AVG(elapsed_seconds)::numeric, 2) AS avg_seconds
                FROM ocr_documents
                GROUP BY engine_group
                ORDER BY count DESC
                """
            )
            by_engine = [
                {
                    "engine": r["engine_group"],
                    "count": int(r["count"]),
                    "avg_conf_pct": float(r["avg_conf_pct"] or 0.0),
                    "avg_seconds": float(r["avg_seconds"] or 0.0),
                }
                for r in cur.fetchall()
            ]

            # Accuracy Drift Detection (Per-Class & Per-Vendor recent vs threshold/baseline)
            cur.execute("SELECT code, name, min_confidence FROM document_classes")
            cls_meta = {
                r["code"]: {
                    "name": r["name"],
                    "threshold_pct": round(float(r["min_confidence"] or 0.85) * 100, 1),
                }
                for r in cur.fetchall()
            }
            cur.execute(
                """
                SELECT
                    doc_type,
                    COUNT(*) FILTER (WHERE created_at >= NOW() - INTERVAL '7 days') AS recent_cnt,
                    ROUND(AVG(avg_confidence) FILTER (WHERE created_at >= NOW() - INTERVAL '7 days')::numeric * 100, 1) AS recent_conf,
                    COUNT(*) FILTER (WHERE created_at < NOW() - INTERVAL '7 days') AS base_cnt,
                    ROUND(AVG(avg_confidence) FILTER (WHERE created_at < NOW() - INTERVAL '7 days')::numeric * 100, 1) AS base_conf
                FROM ocr_documents
                GROUP BY doc_type
                """
            )
            drift_alerts: List[Dict[str, Any]] = []
            for r in cur.fetchall():
                rc = int(r["recent_cnt"] or 0)
                if rc <= 0 or r["recent_conf"] is None:
                    continue
                recent_pct = float(r["recent_conf"])
                cm = cls_meta.get(r["doc_type"], {"name": r["doc_type"].upper(), "threshold_pct": 85.0})
                base_pct = float(r["base_conf"]) if (int(r["base_cnt"] or 0) >= 2 and r["base_conf"] is not None) else cm["threshold_pct"]
                drop_pct = round(base_pct - recent_pct, 1)
                below_thresh = recent_pct < cm["threshold_pct"]
                if drop_pct >= 5.0 or below_thresh:
                    drift_alerts.append(
                        {
                            "scope": "class",
                            "code": r["doc_type"],
                            "name": cm["name"],
                            "recent_conf_pct": recent_pct,
                            "baseline_conf_pct": base_pct,
                            "threshold_pct": cm["threshold_pct"],
                            "drop_pct": max(0.0, drop_pct),
                            "sample_count": rc,
                            "severity": "high" if (drop_pct >= 10.0 or recent_pct < cm["threshold_pct"] - 5.0) else "medium",
                            "recommendation": "Periksa kualitas scan/foto atau tambahkan koreksi di Learning Center & Template Layout.",
                        }
                    )

            # Vendor-level low accuracy drift check
            for v in top_vendors:
                if v["count"] >= 2 and v["avg_conf_pct"] < 88.0 and v["vendor"] != "(Vendor Tidak Teridentifikasi)":
                    drift_alerts.append(
                        {
                            "scope": "vendor",
                            "code": "invoice",
                            "name": v["vendor"],
                            "recent_conf_pct": v["avg_conf_pct"],
                            "baseline_conf_pct": 92.0,
                            "threshold_pct": 88.0,
                            "drop_pct": round(92.0 - v["avg_conf_pct"], 1),
                            "sample_count": v["count"],
                            "severity": "high" if v["avg_conf_pct"] < 80.0 else "medium",
                            "recommendation": "Buat Template Layout khusus atau gunakan Zonal 🎯 untuk vendor ini.",
                        }
                    )
            drift_alerts.sort(key=lambda x: (0 if x["severity"] == "high" else 1, -x["drop_pct"]))

            # Recent 6 documents
            cur.execute(
                """
                SELECT id, filename, doc_type, avg_confidence, elapsed_seconds, is_edited, created_by, created_at
                FROM ocr_documents
                ORDER BY created_at DESC
                LIMIT 6
                """
            )
            recent_docs = []
            for r in cur.fetchall():
                d = dict(r)
                d["id"] = str(d["id"])
                d["created_at"] = d["created_at"].isoformat()
                recent_docs.append(d)

            # Recent 8 audit logs
            cur.execute(
                """
                SELECT id, actor, auth_method, action, resource_type, ip_address, created_at
                FROM audit_logs
                ORDER BY created_at DESC
                LIMIT 8
                """
            )
            recent_audits = []
            for r in cur.fetchall():
                d = dict(r)
                d["created_at"] = d["created_at"].isoformat()
                recent_audits.append(d)

    total_docs_int = int(doc_summary["total_documents"])
    approved_int = int(doc_summary["approved_documents"] or 0)
    needs_rev_int = int(doc_summary["needs_review_documents"] or 0)
    rejected_int = int(doc_summary["rejected_documents"] or 0)
    denom = max(1, total_docs_int)

    return {
        "days": days,
        "kpis": {
            "total_documents": total_docs_int,
            "total_pages": int(doc_summary["total_pages"]),
            "docs_last_24h": int(doc_summary["docs_last_24h"]),
            "edited_documents": int(doc_summary["edited_documents"]),
            "approved_documents": approved_int,
            "needs_review_documents": needs_rev_int,
            "rejected_documents": rejected_int,
            "auto_pass_pct": round((approved_int / denom) * 100, 1),
            "total_invoice_amount_idr": round(total_invoice_amount_idr, 0),
            "avg_confidence_pct": round(float(doc_summary["avg_confidence"]) * 100, 1),
            "avg_elapsed_seconds": round(float(doc_summary["avg_elapsed"]), 2),
            "total_batches": total_batches,
            "learning_pending": int(learning_summary["pending"]),
            "learning_approved": int(learning_summary["approved"]),
            "learning_rejected": int(learning_summary["rejected"]),
            "learning_total_hits": int(learning_summary["total_hits"]),
            "active_templates": active_templates,
            "active_api_keys": active_api_keys,
            "active_users": active_users,
        },
        "verification_ratio": {
            "approved": approved_int,
            "needs_review": needs_rev_int,
            "rejected": rejected_int,
            "total": total_docs_int,
            "auto_pass_pct": round((approved_int / denom) * 100, 1),
            "needs_review_pct": round((needs_rev_int / denom) * 100, 1),
            "rejected_pct": round((rejected_int / denom) * 100, 1),
        },
        "daily_trend": daily_trend,
        "by_doc_type": by_doc_type,
        "top_vendors": top_vendors,
        "accuracy_drift": {
            "status": "warning" if drift_alerts else "healthy",
            "alert_count": len(drift_alerts),
            "alerts": drift_alerts[:8],
        },
        "by_engine": by_engine,
        "recent_documents": recent_docs,
        "recent_audits": recent_audits,
    }


# ---------------------------------------------------------------------------
# Document Classes & Metadata Schemas
# ---------------------------------------------------------------------------


def _serialize_class_row(d: Dict[str, Any]) -> Dict[str, Any]:
    for ts in ("created_at", "updated_at"):
        d[ts] = d[ts].isoformat() if d.get(ts) else None
    return d


def list_document_classes(active_only: bool = False) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT * FROM document_classes
                WHERE (%s = FALSE OR is_active = TRUE)
                ORDER BY is_system DESC, id ASC
                """,
                (bool(active_only),),
            )
            return [_serialize_class_row(dict(r)) for r in cur.fetchall()]


def get_document_class_by_code(code: str) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM document_classes WHERE code = %s",
                ((code or "").strip().lower(),),
            )
            r = cur.fetchone()
            return _serialize_class_row(dict(r)) if r else None


def upsert_document_class(
    code: str,
    name: str,
    icon: str,
    description: str,
    auto_keywords: List[str],
    metadata_schema: List[Dict[str, Any]],
    retention_days: Optional[int],
    min_confidence: float,
    is_active: bool = True,
) -> Dict[str, Any]:
    clean_code = re.sub(r"[^a-z0-9_]+", "_", code.strip().lower()).strip("_")
    clean_kw = [k.strip() for k in auto_keywords if k and k.strip()]
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO document_classes (
                    code, name, icon, description, auto_keywords,
                    metadata_schema, retention_days, min_confidence, is_active
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (code) DO UPDATE SET
                    name = EXCLUDED.name,
                    icon = EXCLUDED.icon,
                    description = EXCLUDED.description,
                    auto_keywords = EXCLUDED.auto_keywords,
                    metadata_schema = EXCLUDED.metadata_schema,
                    retention_days = EXCLUDED.retention_days,
                    min_confidence = EXCLUDED.min_confidence,
                    is_active = EXCLUDED.is_active,
                    updated_at = NOW()
                RETURNING *
                """,
                (
                    clean_code,
                    name.strip(),
                    (icon or "📄").strip(),
                    description.strip(),
                    clean_kw,
                    Jsonb(metadata_schema),
                    retention_days,
                    max(0.1, min(1.0, float(min_confidence))),
                    is_active,
                ),
            )
            row = _serialize_class_row(dict(cur.fetchone()))
        conn.commit()
    return row


def delete_document_class(class_id: int) -> bool:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM document_classes WHERE id = %s AND is_system = FALSE RETURNING id",
                (class_id,),
            )
            ok = cur.fetchone() is not None
        conn.commit()
    return ok


# ---------------------------------------------------------------------------
# Verification Queue
# ---------------------------------------------------------------------------


def list_verification_queue(status: str = "needs_review", limit: int = 80) -> List[Dict[str, Any]]:
    st_clean = "" if (not status or status == "all") else status.strip()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, filename, file_size_bytes, doc_type, avg_confidence,
                       verification_status, validation_issues, is_edited,
                       created_by, created_at, verified_by, verified_at
                FROM ocr_documents
                WHERE (%s = '' OR verification_status = %s)
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (st_clean, st_clean, limit),
            )
            out = []
            for r in cur.fetchall():
                d = dict(r)
                d["id"] = str(d["id"])
                d["created_at"] = d["created_at"].isoformat()
                d["verified_at"] = d["verified_at"].isoformat() if d.get("verified_at") else None
                out.append(d)
            return out


def set_document_verification(
    doc_id: str, status: str, verified_by: str
) -> Optional[Dict[str, Any]]:
    clean_status = status if status in ("approved", "rejected", "needs_review") else "approved"
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE ocr_documents
                SET verification_status = %s,
                    verified_by = %s,
                    verified_at = NOW(),
                    updated_at = NOW()
                WHERE id = %s
                RETURNING id
                """,
                (clean_status, verified_by, doc_id),
            )
            ok = cur.fetchone() is not None
        conn.commit()
    return get_document(doc_id) if ok else None


# ---------------------------------------------------------------------------
# Custom Vocabulary / Dictionary
# ---------------------------------------------------------------------------


def list_vocabulary(limit: int = 500) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM custom_vocabulary ORDER BY category ASC, word ASC LIMIT %s",
                (limit,),
            )
            out = []
            for r in cur.fetchall():
                d = dict(r)
                d["created_at"] = d["created_at"].isoformat() if d.get("created_at") else None
                out.append(d)
            return out


def add_vocabulary_words(words: List[str], category: str, created_by: str) -> int:
    added = 0
    cat = (category or "general").strip().lower()
    with get_conn() as conn:
        with conn.cursor() as cur:
            for w in words:
                clean = w.strip().upper()
                if len(clean) < 2:
                    continue
                cur.execute(
                    """
                    INSERT INTO custom_vocabulary (word, category, created_by)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (word) DO UPDATE SET category = EXCLUDED.category
                    """,
                    (clean, cat, created_by),
                )
                added += 1
        conn.commit()
    return added


def delete_vocabulary_word(word_id: int) -> bool:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM custom_vocabulary WHERE id = %s RETURNING id", (word_id,))
            ok = cur.fetchone() is not None
        conn.commit()
    return ok


# ---------------------------------------------------------------------------
# Webhooks
# ---------------------------------------------------------------------------


def _serialize_webhook(d: Dict[str, Any]) -> Dict[str, Any]:
    for ts in ("created_at", "last_triggered_at"):
        d[ts] = d[ts].isoformat() if d.get(ts) else None
    return d


def list_webhooks(active_only: bool = False) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM webhooks WHERE (%s = FALSE OR is_active = TRUE) ORDER BY id DESC",
                (bool(active_only),),
            )
            return [_serialize_webhook(dict(r)) for r in cur.fetchall()]


def create_webhook(
    name: str,
    target_url: str,
    secret_header: str,
    events: List[str],
    doc_types: List[str],
    created_by: str,
) -> Dict[str, Any]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO webhooks (name, target_url, secret_header, events, doc_types, is_active, created_by)
                VALUES (%s, %s, %s, %s, %s, TRUE, %s)
                RETURNING *
                """,
                (
                    name.strip(),
                    target_url.strip(),
                    secret_header.strip(),
                    events or ["ocr.completed"],
                    [d.strip().lower() for d in doc_types if d.strip()],
                    created_by,
                ),
            )
            row = _serialize_webhook(dict(cur.fetchone()))
        conn.commit()
    return row


def update_webhook_status(
    webhook_id: int, is_active: Optional[bool] = None
) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE webhooks SET is_active = COALESCE(%s, is_active) WHERE id = %s RETURNING *",
                (is_active, webhook_id),
            )
            r = cur.fetchone()
        conn.commit()
    return _serialize_webhook(dict(r)) if r else None


def record_webhook_delivery(
    webhook_id: int, status_code: Optional[int], error_msg: str = ""
) -> None:
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE webhooks
                    SET last_status_code = %s,
                        last_triggered_at = NOW(),
                        last_error = %s
                    WHERE id = %s
                    """,
                    (status_code, error_msg[:400], webhook_id),
                )
            conn.commit()
    except Exception:
        pass


def delete_webhook(webhook_id: int) -> bool:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM webhooks WHERE id = %s RETURNING id", (webhook_id,))
            ok = cur.fetchone() is not None
        conn.commit()
    return ok


# ---------------------------------------------------------------------------
# Cross-Vendor Label-Synonym Learning & Golden Dataset Helpers
# ---------------------------------------------------------------------------


def upsert_learned_field_alias(
    doc_type: str,
    field_name: str,
    alias_label: str,
    created_by: str = "system",
) -> Optional[Dict[str, Any]]:
    clean_alias = " ".join((alias_label or "").strip(" :#-=.").split())
    clean_field = (field_name or "").strip().lower()
    clean_dtype = (doc_type or "all").strip().lower()
    if len(clean_alias) < 2 or len(clean_alias) > 120 or not clean_field:
        return None
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO learned_field_aliases (doc_type, field_name, alias_label, hit_count, created_by)
                VALUES (%s, %s, %s, 1, %s)
                ON CONFLICT (doc_type, field_name, alias_label)
                DO UPDATE SET hit_count = learned_field_aliases.hit_count + 1
                RETURNING *
                """,
                (clean_dtype, clean_field, clean_alias.lower(), created_by),
            )
            r = cur.fetchone()
        conn.commit()
    if not r:
        return None
    d = dict(r)
    d["created_at"] = d["created_at"].isoformat() if d.get("created_at") else None
    return d


def list_learned_field_aliases(doc_type: Optional[str] = None) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            if doc_type:
                cur.execute(
                    """
                    SELECT * FROM learned_field_aliases
                    WHERE doc_type IN (%s, 'all')
                    ORDER BY hit_count DESC, id DESC
                    """,
                    (doc_type.strip().lower(),),
                )
            else:
                cur.execute("SELECT * FROM learned_field_aliases ORDER BY hit_count DESC, id DESC")
            out = []
            for r in cur.fetchall():
                d = dict(r)
                d["created_at"] = d["created_at"].isoformat() if d.get("created_at") else None
                out.append(d)
            return out


def get_golden_training_documents(
    doc_type: Optional[str] = None,
    limit: int = 250,
) -> List[Dict[str, Any]]:
    """Fetch verified/edited or high-confidence OCR documents for Offline TF-IDF ML Classifier & Few-Shot RAG."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            if doc_type:
                cur.execute(
                    """
                    SELECT id, doc_type, full_text, structured_data, is_edited, avg_confidence
                    FROM ocr_documents
                    WHERE doc_type = %s
                      AND LENGTH(COALESCE(full_text, '')) >= 20
                      AND (is_edited = TRUE OR avg_confidence >= 0.75)
                    ORDER BY is_edited DESC, updated_at DESC
                    LIMIT %s
                    """,
                    (doc_type.strip().lower(), limit),
                )
            else:
                cur.execute(
                    """
                    SELECT id, doc_type, full_text, structured_data, is_edited, avg_confidence
                    FROM ocr_documents
                    WHERE doc_type IS NOT NULL
                      AND doc_type NOT IN ('general', 'table', 'handwriting')
                      AND LENGTH(COALESCE(full_text, '')) >= 20
                      AND (is_edited = TRUE OR avg_confidence >= 0.80)
                    ORDER BY is_edited DESC, updated_at DESC
                    LIMIT %s
                    """,
                    (limit,),
                )
            out = []
            for r in cur.fetchall():
                d = dict(r)
                d["id"] = str(d["id"])
                out.append(d)
            return out


# ---------------------------------------------------------------------------
# Dynamic Document Workflows (CMS Workflow Builder)
# ---------------------------------------------------------------------------

DEFAULT_WORKFLOWS_SEED: List[Dict[str, Any]] = [
    {
        "name": "Alur Finance (Invoice, Faktur Pajak, Kwitansi)",
        "description": "Validasi field wajib + cross-check matematika Invoice, lalu approval sebelum export ke ERP/PDF.",
        "doc_types": ["invoice", "faktur_pajak", "kwitansi"],
        "priority": 20,
        "is_active": True,
        "require_validation_pass": True,
        "require_admin_approval": False,
        "auto_approve_threshold": 0.90,
        "lock_export_until_done": True,
        "auto_export_formats": ["xlsx", "pdf", "json"],
        "steps": [
            {"key": "ocr", "label": "Scan & OCR", "type": "ocr", "role": "operator", "required": True},
            {"key": "validate", "label": "Validasi Field & Matematika", "type": "validate", "role": "operator", "required": True},
            {"key": "approve", "label": "Finalisasi / Approval Finance", "type": "approval", "role": "admin", "required": True},
            {"key": "export", "label": "Export ERP & Searchable PDF", "type": "export", "role": "operator", "required": True},
        ],
    },
    {
        "name": "Alur Dokumen Identitas (KTP, KK, NPWP, SIM, Paspor)",
        "description": "Validasi ketat NIK/NPWP/No. KK lalu langsung siap export tanpa antrean panjang.",
        "doc_types": ["ktp", "kk", "npwp", "sim", "paspor"],
        "priority": 15,
        "is_active": True,
        "require_validation_pass": True,
        "require_admin_approval": False,
        "auto_approve_threshold": 0.88,
        "lock_export_until_done": True,
        "auto_export_formats": ["xlsx", "json", "pdf"],
        "steps": [
            {"key": "ocr", "label": "Scan & OCR Identitas", "type": "ocr", "role": "operator", "required": True},
            {"key": "validate", "label": "Validasi NIK / NPWP / Field Wajib", "type": "validate", "role": "operator", "required": True},
            {"key": "export", "label": "Finalisasi & Siap Export", "type": "export", "role": "operator", "required": True},
        ],
    },
    {
        "name": "Alur Default Semua Dokumen",
        "description": "Workflow standar untuk seluruh jenis dokumen lainnya yang belum memiliki alur khusus.",
        "doc_types": ["*"],
        "priority": 1,
        "is_active": True,
        "require_validation_pass": True,
        "require_admin_approval": False,
        "auto_approve_threshold": 0.85,
        "lock_export_until_done": True,
        "auto_export_formats": ["txt", "json", "xlsx", "pdf"],
        "steps": [
            {"key": "ocr", "label": "OCR Selesai", "type": "ocr", "role": "operator", "required": True},
            {"key": "validate", "label": "Validasi Data", "type": "validate", "role": "operator", "required": True},
            {"key": "approve", "label": "Finalisasi", "type": "approval", "role": "operator", "required": True},
            {"key": "export", "label": "Siap Export", "type": "export", "role": "operator", "required": True},
        ],
    },
]


def _serialize_workflow_row(r: Dict[str, Any]) -> Dict[str, Any]:
    d = dict(r)
    for ts in ("created_at", "updated_at"):
        d[ts] = d[ts].isoformat() if d.get(ts) else None
    return d


def _ensure_workflows_table_and_seed() -> None:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS document_workflows (
                    id SERIAL PRIMARY KEY,
                    name VARCHAR(160) NOT NULL,
                    description TEXT DEFAULT '',
                    doc_types JSONB NOT NULL DEFAULT '["*"]'::jsonb,
                    priority INTEGER NOT NULL DEFAULT 10,
                    is_active BOOLEAN NOT NULL DEFAULT TRUE,
                    require_validation_pass BOOLEAN NOT NULL DEFAULT TRUE,
                    require_admin_approval BOOLEAN NOT NULL DEFAULT FALSE,
                    auto_approve_threshold DOUBLE PRECISION NOT NULL DEFAULT 0.88,
                    lock_export_until_done BOOLEAN NOT NULL DEFAULT TRUE,
                    auto_export_formats JSONB NOT NULL DEFAULT '["xlsx","pdf"]'::jsonb,
                    export_fields JSONB NOT NULL DEFAULT '[]'::jsonb,
                    export_filename_pattern VARCHAR(160) DEFAULT '',
                    steps JSONB NOT NULL DEFAULT '[]'::jsonb,
                    created_by VARCHAR(80) DEFAULT 'system',
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
            cur.execute("ALTER TABLE document_workflows ADD COLUMN IF NOT EXISTS export_fields JSONB NOT NULL DEFAULT '[]'::jsonb")
            cur.execute("ALTER TABLE document_workflows ADD COLUMN IF NOT EXISTS export_filename_pattern VARCHAR(160) DEFAULT ''")
            cur.execute("ALTER TABLE document_workflows ADD COLUMN IF NOT EXISTS export_destinations JSONB NOT NULL DEFAULT '[]'::jsonb")
            cur.execute("ALTER TABLE ocr_documents ADD COLUMN IF NOT EXISTS workflow_state JSONB NOT NULL DEFAULT '{}'::jsonb")
            cur.execute("ALTER TABLE ocr_documents ADD COLUMN IF NOT EXISTS external_ref_id VARCHAR(160) DEFAULT ''")
            cur.execute("ALTER TABLE ocr_documents ADD COLUMN IF NOT EXISTS file_sha256 VARCHAR(64) DEFAULT ''")
            cur.execute("ALTER TABLE ocr_documents ADD COLUMN IF NOT EXISTS unique_doc_key VARCHAR(180) DEFAULT ''")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_ocr_docs_sha256 ON ocr_documents (file_sha256) WHERE file_sha256 <> ''")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_ocr_docs_unique_key ON ocr_documents (unique_doc_key) WHERE unique_doc_key <> ''")
            cur.execute("SELECT COUNT(*) AS cnt FROM document_workflows")
            if int(cur.fetchone()["cnt"] or 0) == 0:
                for wf in DEFAULT_WORKFLOWS_SEED:
                    cur.execute(
                        """
                        INSERT INTO document_workflows (
                            name, description, doc_types, priority, is_active,
                            require_validation_pass, require_admin_approval,
                            auto_approve_threshold, lock_export_until_done,
                            auto_export_formats, steps, created_by
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'system')
                        """,
                        (
                            wf["name"],
                            wf["description"],
                            Jsonb(wf["doc_types"]),
                            wf["priority"],
                            wf["is_active"],
                            wf["require_validation_pass"],
                            wf["require_admin_approval"],
                            wf["auto_approve_threshold"],
                            wf["lock_export_until_done"],
                            Jsonb(wf["auto_export_formats"]),
                            Jsonb(wf["steps"]),
                        ),
                    )
        conn.commit()


def list_workflows(active_only: bool = False) -> List[Dict[str, Any]]:
    _ensure_workflows_table_and_seed()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT * FROM document_workflows
                WHERE (%s = FALSE OR is_active = TRUE)
                ORDER BY priority DESC, id ASC
                """,
                (bool(active_only),),
            )
            return [_serialize_workflow_row(r) for r in cur.fetchall()]


def get_workflow(wf_id: int) -> Optional[Dict[str, Any]]:
    _ensure_workflows_table_and_seed()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM document_workflows WHERE id = %s", (wf_id,))
            r = cur.fetchone()
            return _serialize_workflow_row(r) if r else None


def save_workflow(payload: Dict[str, Any], actor: str = "admin", wf_id: Optional[int] = None) -> Dict[str, Any]:
    _ensure_workflows_table_and_seed()
    name = str(payload.get("name") or "").strip() or "Workflow Baru"
    description = str(payload.get("description") or "").strip()
    doc_types = [str(x).strip().lower() for x in (payload.get("doc_types") or ["*"]) if str(x).strip()]
    if not doc_types:
        doc_types = ["*"]
    priority = max(1, min(999, int(payload.get("priority") or 10)))
    is_active = bool(payload.get("is_active", True))
    req_val = bool(payload.get("require_validation_pass", True))
    req_admin = bool(payload.get("require_admin_approval", False))
    auto_th = max(0.0, min(1.0, float(payload.get("auto_approve_threshold", 0.88))))
    lock_exp = bool(payload.get("lock_export_until_done", True))
    exp_fmts = [str(x).strip().lower() for x in (payload.get("auto_export_formats") or ["txt", "json", "xlsx", "pdf", "csv"]) if str(x).strip()]
    exp_fields = [str(x).strip().lower() for x in (payload.get("export_fields") or []) if str(x).strip()]
    exp_pattern = str(payload.get("export_filename_pattern") or "").strip()[:160]
    raw_dests = payload.get("export_destinations") or []
    clean_dests: List[Dict[str, Any]] = []
    for d in raw_dests:
        if not isinstance(d, dict):
            continue
        dtype = str(d.get("type") or "").strip().lower()
        if dtype not in ("sql", "folder", "webhook", "dms"):
            continue
        raw_map = d.get("column_mapping") or []
        clean_map: List[Dict[str, str]] = []
        if isinstance(raw_map, list):
            for m in raw_map:
                if not isinstance(m, dict):
                    continue
                sf = str(m.get("source_field") or "").strip()
                tc = str(m.get("target_column") or "").strip()
                if not sf and not tc:
                    continue
                tr = str(m.get("transform") or "text").strip().lower()
                if tr not in ("text", "number", "integer", "date", "boolean", "json"):
                    tr = "text"
                clean_map.append(
                    {
                        "source_field": sf,
                        "target_column": tc,
                        "transform": tr,
                        "default_value": str(m.get("default_value") or ""),
                    }
                )
        wm = str(d.get("write_mode") or "upsert").strip().lower()
        if wm not in ("insert", "upsert"):
            wm = "upsert"
        clean_dests.append(
            {
                "type": dtype,
                "name": str(d.get("name") or dtype.upper()).strip()[:100],
                "enabled": bool(d.get("enabled", True)),
                "mask_pii": bool(d.get("mask_pii", False)),
                "db_type": str(d.get("db_type") or "postgresql").strip().lower(),
                "dsn": str(d.get("dsn") or "").strip(),
                "schema_name": str(d.get("schema_name") or "public").strip() or "public",
                "table_name": str(d.get("table_name") or "ocr_exported_documents").strip(),
                "write_mode": wm,
                "conflict_column": str(d.get("conflict_column") or "").strip(),
                "auto_create_table": bool(d.get("auto_create_table", True)),
                "column_mapping": clean_map,
                "folder_path": str(d.get("folder_path") or "").strip(),
                "format": str(d.get("format") or "json").strip().lower(),
                "formats": [
                    str(f).strip().lower()
                    for f in (d.get("formats") or [d.get("format") or "json"])
                    if str(f).strip().lower() in ("json", "xlsx", "csv", "txt", "pdf")
                ] or ["json"],
                "subfolder_pattern": str(d.get("subfolder_pattern") or "").strip()[:120],
                "conflict_policy": str(d.get("conflict_policy") or "overwrite").strip().lower()
                if str(d.get("conflict_policy") or "overwrite").strip().lower() in ("overwrite", "timestamp", "skip")
                else "overwrite",
                "filename_pattern": str(d.get("filename_pattern") or "").strip()[:160],
                "url": str(d.get("url") or "").strip(),
                "method": str(d.get("method") or "POST").strip().upper()
                if str(d.get("method") or "POST").strip().upper() in ("POST", "PUT", "PATCH")
                else "POST",
                "timeout_seconds": max(3, min(120, int(d.get("timeout_seconds") or 15))),
                "retry_count": max(0, min(3, int(d.get("retry_count") or 0))),
                "auth_type": str(d.get("auth_type") or "api_key").strip().lower()
                if str(d.get("auth_type") or "api_key").strip().lower() in ("none", "api_key", "bearer", "basic")
                else "api_key",
                "auth_header_name": str(d.get("auth_header_name") or "").strip(),
                "auth_header_value": str(d.get("auth_header_value") or "").strip(),
                "auth_username": str(d.get("auth_username") or "").strip(),
                "auth_password": str(d.get("auth_password") or ""),
                "custom_headers_json": str(d.get("custom_headers_json") or "").strip(),
                "payload_template": str(d.get("payload_template") or "").strip(),
                "done_value": str(d.get("done_value") or "Done").strip()[:80],
                "upload_searchable_pdf": bool(d.get("upload_searchable_pdf", True)),
            }
        )
    steps = payload.get("steps") or []
    clean_steps = []
    for idx, st in enumerate(steps, start=1):
        if not isinstance(st, dict):
            continue
        lbl = str(st.get("label") or f"Tahap {idx}").strip()
        stype = str(st.get("type") or "validate").strip().lower()
        if stype not in ("ocr", "validate", "verify", "review", "approval", "revise", "export", "archive", "custom"):
            stype = "custom"
        role = str(st.get("role") or "operator").strip().lower()
        if role not in ("operator", "admin"):
            role = "operator"
        rej_act = str(st.get("reject_action") or "reject_final").strip().lower()
        if rej_act not in ("reject_final", "return_previous", "return_start"):
            rej_act = "reject_final"
        clean_steps.append(
            {
                "key": str(st.get("key") or f"step_{idx}").strip(),
                "label": lbl,
                "type": stype,
                "role": role,
                "assignee": str(st.get("assignee") or "").strip()[:80],
                "allow_reject": bool(st.get("allow_reject", stype in ("verify", "review", "approval", "validate", "revise", "custom"))),
                "reject_action": rej_act,
                "required": bool(st.get("required", True)),
            }
        )
    if not clean_steps:
        clean_steps = DEFAULT_WORKFLOWS_SEED[-1]["steps"]

    with get_conn() as conn:
        with conn.cursor() as cur:
            if wf_id:
                cur.execute(
                    """
                    UPDATE document_workflows
                    SET name = %s, description = %s, doc_types = %s, priority = %s,
                        is_active = %s, require_validation_pass = %s, require_admin_approval = %s,
                        auto_approve_threshold = %s, lock_export_until_done = %s,
                        auto_export_formats = %s, export_fields = %s, export_filename_pattern = %s,
                        export_destinations = %s, steps = %s, updated_at = NOW()
                    WHERE id = %s
                    RETURNING *
                    """,
                    (
                        name, description, Jsonb(doc_types), priority, is_active,
                        req_val, req_admin, auto_th, lock_exp,
                        Jsonb(exp_fmts), Jsonb(exp_fields), exp_pattern,
                        Jsonb(clean_dests), Jsonb(clean_steps), wf_id,
                    ),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO document_workflows (
                        name, description, doc_types, priority, is_active,
                        require_validation_pass, require_admin_approval,
                        auto_approve_threshold, lock_export_until_done,
                        auto_export_formats, export_fields, export_filename_pattern,
                        export_destinations, steps, created_by
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING *
                    """,
                    (
                        name, description, Jsonb(doc_types), priority, is_active,
                        req_val, req_admin, auto_th, lock_exp,
                        Jsonb(exp_fmts), Jsonb(exp_fields), exp_pattern,
                        Jsonb(clean_dests), Jsonb(clean_steps), actor,
                    ),
                )
            row = cur.fetchone()
        conn.commit()
    return _serialize_workflow_row(row)


def delete_workflow(wf_id: int) -> bool:
    _ensure_workflows_table_and_seed()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM document_workflows WHERE id = %s", (wf_id,))
            deleted = cur.rowcount > 0
        conn.commit()
    return deleted


def update_document_workflow_state(
    doc_id: str,
    workflow_state: Dict[str, Any],
    verification_status: Optional[str] = None,
    verified_by: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Persist dynamic multi-verificator workflow_state (and optional verification_status) on ocr_documents."""
    _ensure_workflows_table_and_seed()
    with get_conn() as conn:
        with conn.cursor() as cur:
            if verification_status:
                cur.execute(
                    """
                    UPDATE ocr_documents
                    SET workflow_state = %s,
                        verification_status = %s,
                        verified_by = COALESCE(%s, verified_by),
                        verified_at = NOW(),
                        updated_at = NOW()
                    WHERE id = %s
                    RETURNING id
                    """,
                    (Jsonb(workflow_state), verification_status, verified_by, doc_id),
                )
            else:
                cur.execute(
                    """
                    UPDATE ocr_documents
                    SET workflow_state = %s, updated_at = NOW()
                    WHERE id = %s
                    RETURNING id
                    """,
                    (Jsonb(workflow_state), doc_id),
                )
            row = cur.fetchone()
        conn.commit()
    return get_document(doc_id) if row else None


def resolve_workflow_for_doc_type(doc_type: str) -> Dict[str, Any]:
    """Find the highest-priority active workflow matching doc_type (exact match beats wildcard '*')."""
    dt = (doc_type or "general").strip().lower()
    wfs = list_workflows(active_only=True)
    exact_matches = [w for w in wfs if dt in (w.get("doc_types") or [])]
    if exact_matches:
        return exact_matches[0]
    wildcards = [w for w in wfs if "*" in (w.get("doc_types") or [])]
    if wildcards:
        return wildcards[0]
    return DEFAULT_WORKFLOWS_SEED[-1]


# ---------------------------------------------------------------------------
# Enterprise Tables: Export Delivery Queue (DLQ), Async OCR Jobs, Departments
# ---------------------------------------------------------------------------

_ENTERPRISE_TABLES_READY = False


def _ensure_enterprise_tables() -> None:
    global _ENTERPRISE_TABLES_READY
    if _ENTERPRISE_TABLES_READY:
        return
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS department VARCHAR(80) DEFAULT 'ALL'")
            cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS allowed_doc_types JSONB NOT NULL DEFAULT '[]'::jsonb")
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS export_delivery_logs (
                    id SERIAL PRIMARY KEY,
                    document_id UUID,
                    external_ref_id VARCHAR(160) DEFAULT '',
                    workflow_id INTEGER,
                    workflow_name VARCHAR(160) DEFAULT '',
                    destination_name VARCHAR(160) NOT NULL,
                    destination_type VARCHAR(30) NOT NULL,
                    destination_config JSONB NOT NULL DEFAULT '{}'::jsonb,
                    status VARCHAR(24) NOT NULL DEFAULT 'failed',
                    attempts INTEGER NOT NULL DEFAULT 1,
                    max_attempts INTEGER NOT NULL DEFAULT 3,
                    detail TEXT DEFAULT '',
                    actor VARCHAR(80) DEFAULT 'system',
                    last_attempt_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS async_ocr_jobs (
                    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    status VARCHAR(24) NOT NULL DEFAULT 'queued',
                    filename VARCHAR(260) NOT NULL,
                    doc_type VARCHAR(80) DEFAULT 'auto',
                    engine VARCHAR(40) DEFAULT 'paddleocr',
                    external_ref_id VARCHAR(160) DEFAULT '',
                    callback_url TEXT DEFAULT '',
                    document_id UUID,
                    error_message TEXT DEFAULT '',
                    result_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
                    created_by VARCHAR(80) DEFAULT 'api',
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    completed_at TIMESTAMPTZ
                )
                """
            )
        conn.commit()
    _ENTERPRISE_TABLES_READY = True


def get_or_create_ldap_user(username: str, role: str = "operator", department: str = "Umum") -> Dict[str, Any]:
    _ensure_enterprise_tables()
    clean_u = username.strip()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, username, full_name, role, permissions,
                       COALESCE(department, 'ALL') AS department,
                       COALESCE(allowed_doc_types, '[]'::jsonb) AS allowed_doc_types,
                       is_active
                FROM users WHERE username = %s
                """,
                (clean_u,),
            )
            row = cur.fetchone()
            if row:
                cur.execute("UPDATE users SET last_login_at = NOW() WHERE id = %s", (row["id"],))
                conn.commit()
                d = dict(row)
                d["permissions"] = resolve_user_permissions(d["role"], d.get("permissions"))
                d["allowed_doc_types"] = list(d.get("allowed_doc_types") or [])
                return d
    return create_user(
        username=clean_u,
        full_name=f"{clean_u} (LDAP)",
        password=secrets.token_urlsafe(24),
        role=role,
        department=department,
    )


def create_export_delivery_log(
    document_id: Optional[str],
    external_ref_id: str,
    workflow_id: Optional[int],
    workflow_name: str,
    destination_name: str,
    destination_type: str,
    destination_config: Dict[str, Any],
    ok: bool,
    detail: str,
    actor: str = "system",
    max_attempts: int = 3,
) -> int:
    _ensure_enterprise_tables()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO export_delivery_logs (
                    document_id, external_ref_id, workflow_id, workflow_name,
                    destination_name, destination_type, destination_config,
                    status, attempts, max_attempts, detail, actor
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 1, %s, %s, %s)
                RETURNING id
                """,
                (
                    document_id or None,
                    str(external_ref_id or "")[:160],
                    workflow_id,
                    str(workflow_name or "")[:160],
                    str(destination_name or "")[:160],
                    str(destination_type or "")[:30],
                    Jsonb(destination_config or {}),
                    "success" if ok else "failed",
                    max(1, int(max_attempts or 3)),
                    str(detail or "")[:1000],
                    str(actor or "system")[:80],
                ),
            )
            lid = int(cur.fetchone()["id"])
        conn.commit()
    return lid


def update_export_delivery_log(log_id: int, ok: bool, detail: str, actor: str = "system") -> Optional[Dict[str, Any]]:
    _ensure_enterprise_tables()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE export_delivery_logs
                SET status = %s,
                    attempts = attempts + 1,
                    detail = %s,
                    actor = %s,
                    last_attempt_at = NOW()
                WHERE id = %s
                RETURNING *
                """,
                ("success" if ok else "failed", str(detail or "")[:1000], str(actor or "system")[:80], log_id),
            )
            row = cur.fetchone()
        conn.commit()
    if not row:
        return None
    d = dict(row)
    d["document_id"] = str(d["document_id"]) if d.get("document_id") else None
    d["created_at"] = d["created_at"].isoformat() if d.get("created_at") else None
    d["last_attempt_at"] = d["last_attempt_at"].isoformat() if d.get("last_attempt_at") else None
    return d


def get_export_delivery_log(log_id: int) -> Optional[Dict[str, Any]]:
    _ensure_enterprise_tables()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM export_delivery_logs WHERE id = %s", (log_id,))
            row = cur.fetchone()
    if not row:
        return None
    d = dict(row)
    d["document_id"] = str(d["document_id"]) if d.get("document_id") else None
    d["created_at"] = d["created_at"].isoformat() if d.get("created_at") else None
    d["last_attempt_at"] = d["last_attempt_at"].isoformat() if d.get("last_attempt_at") else None
    return d


def list_export_delivery_logs(status: str = "", limit: int = 100) -> Dict[str, Any]:
    _ensure_enterprise_tables()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    COUNT(*) FILTER (WHERE status = 'success') AS success_cnt,
                    COUNT(*) FILTER (WHERE status = 'failed') AS failed_cnt,
                    COUNT(*) FILTER (WHERE status = 'failed' AND attempts < max_attempts) AS retryable_cnt
                FROM export_delivery_logs
                """
            )
            stats = dict(cur.fetchone() or {})
            if status in ("success", "failed"):
                cur.execute(
                    """
                    SELECT * FROM export_delivery_logs
                    WHERE status = %s
                    ORDER BY id DESC LIMIT %s
                    """,
                    (status, min(500, max(1, limit))),
                )
            else:
                cur.execute(
                    "SELECT * FROM export_delivery_logs ORDER BY id DESC LIMIT %s",
                    (min(500, max(1, limit)),),
                )
            items = []
            for r in cur.fetchall():
                d = dict(r)
                d["document_id"] = str(d["document_id"]) if d.get("document_id") else None
                d["created_at"] = d["created_at"].isoformat() if d.get("created_at") else None
                d["last_attempt_at"] = d["last_attempt_at"].isoformat() if d.get("last_attempt_at") else None
                # Mask sensitive credentials in UI list
                cfg = dict(d.get("destination_config") or {})
                for sk in ("auth_header_value", "auth_password"):
                    if cfg.get(sk):
                        cfg[sk] = "***"
                d["destination_config"] = cfg
                items.append(d)
    return {"items": items, "stats": stats}


def list_retryable_delivery_logs(limit: int = 20) -> List[Dict[str, Any]]:
    _ensure_enterprise_tables()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT * FROM export_delivery_logs
                WHERE status = 'failed' AND attempts < max_attempts
                ORDER BY id ASC LIMIT %s
                """,
                (limit,),
            )
            out = []
            for r in cur.fetchall():
                d = dict(r)
                d["document_id"] = str(d["document_id"]) if d.get("document_id") else None
                out.append(d)
            return out


def create_async_ocr_job(
    filename: str,
    doc_type: str = "auto",
    engine: str = "paddleocr",
    external_ref_id: str = "",
    callback_url: str = "",
    created_by: str = "api",
) -> str:
    _ensure_enterprise_tables()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO async_ocr_jobs (filename, doc_type, engine, external_ref_id, callback_url, created_by)
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    str(filename or "document")[:260],
                    str(doc_type or "auto")[:80],
                    str(engine or "paddleocr")[:40],
                    str(external_ref_id or "")[:160],
                    str(callback_url or "")[:500],
                    str(created_by or "api")[:80],
                ),
            )
            jid = str(cur.fetchone()["id"])
        conn.commit()
    return jid


def update_async_ocr_job(
    job_id: str,
    status: str,
    document_id: Optional[str] = None,
    error_message: str = "",
    result_summary: Optional[Dict[str, Any]] = None,
) -> None:
    _ensure_enterprise_tables()
    done = status in ("completed", "failed")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE async_ocr_jobs
                SET status = %s,
                    document_id = COALESCE(%s, document_id),
                    error_message = %s,
                    result_summary = COALESCE(%s, result_summary),
                    completed_at = CASE WHEN %s THEN NOW() ELSE completed_at END
                WHERE id = %s
                """,
                (
                    status,
                    document_id,
                    str(error_message or "")[:1000],
                    Jsonb(result_summary) if result_summary is not None else None,
                    done,
                    job_id,
                ),
            )
        conn.commit()


def get_async_ocr_job(job_id: str) -> Optional[Dict[str, Any]]:
    _ensure_enterprise_tables()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM async_ocr_jobs WHERE id = %s", (job_id,))
            row = cur.fetchone()
    if not row:
        return None
    d = dict(row)
    d["id"] = str(d["id"])
    d["document_id"] = str(d["document_id"]) if d.get("document_id") else None
    d["created_at"] = d["created_at"].isoformat() if d.get("created_at") else None
    d["completed_at"] = d["completed_at"].isoformat() if d.get("completed_at") else None
    return d


def list_async_ocr_jobs(limit: int = 50) -> List[Dict[str, Any]]:
    _ensure_enterprise_tables()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM async_ocr_jobs ORDER BY created_at DESC LIMIT %s", (min(200, max(1, limit)),))
            out = []
            for r in cur.fetchall():
                d = dict(r)
                d["id"] = str(d["id"])
                d["document_id"] = str(d["document_id"]) if d.get("document_id") else None
                d["created_at"] = d["created_at"].isoformat() if d.get("created_at") else None
                d["completed_at"] = d["completed_at"].isoformat() if d.get("completed_at") else None
                out.append(d)
            return out
