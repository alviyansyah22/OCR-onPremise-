"""Universal Typo-Tolerant Fuzzy Label-to-Schema Rescue Engine (100% Offline, <5ms CPU).

Solves the #1 real-world OCR structured-extraction gap across ALL document types:
when OCR accurately reads the field VALUE, but introduces a 1-3 character typo or missing space
in the field LABEL (e.g. 'Termpat/TgiLahir : TAPIR, 10-12-1989', 'StatPerkawinan : KAWIN',
'Invoce No : INV-001', 'Alarnat : JL ...', 'Jurnlah Total : 1.500.000').
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Tuple


# Rich bilingual aliases for standard fields across KTP, NPWP, KK, Paspor, Invoice, Kwitansi, Faktur Pajak, Kontrak, Surat
_FIELD_ALIASES: Dict[str, List[str]] = {
    # KTP
    "nik": ["nik", "nomor induk kependudukan", "no nik"],
    "nama": ["nama", "nama lengkap", "full name"],
    "tempat_tgl_lahir": ["tempat tgl lahir", "tempat tanggal lahir", "tmpt tgl lahir", "ttl"],
    "jenis_kelamin": ["jenis kelamin", "kelamin", "sex"],
    "gol_darah": ["gol darah", "golongan darah", "goldarah"],
    "alamat": ["alamat", "alamat kantor", "alamat wajib pajak", "address"],
    "rt_rw": ["rt rw", "rtrw"],
    "kel_desa": ["kel desa", "desa kel", "kelurahan desa", "desa kelurahan", "keldesa"],
    "kecamatan": ["kecamatan", "kec"],
    "agama": ["agama", "religion"],
    "status_perkawinan": ["status perkawinan", "status kawin", "stat perkawinan", "perkawinan"],
    "pekerjaan": ["pekerjaan", "occupation"],
    "kewarganegaraan": ["kewarganegaraan", "nationality", "warga negara"],
    "berlaku_hingga": ["berlaku hingga", "berlaku sampai", "valid until"],
    # NPWP & KK
    "no_npwp": ["npwp", "nomor npwp", "no npwp"],
    "nama_wajib_pajak": ["nama wajib pajak", "nama wp", "nama"],
    "kpp": ["kpp", "kpp terdaftar", "kpp pratama"],
    "tanggal_terdaftar": ["tanggal terdaftar", "tgl terdaftar", "terdaftar"],
    "no_kk": ["no kk", "nomor kk", "kartu keluarga"],
    "nama_kepala_keluarga": ["nama kepala keluarga", "kepala keluarga"],
    "kode_pos": ["kode pos", "kodepos"],
    "desa_kelurahan": ["desa kelurahan", "kelurahan desa", "kel desa"],
    "kabupaten_kota": ["kabupaten kota", "kab kota", "kota kabupaten"],
    "provinsi": ["provinsi", "propinsi"],
    "tanggal_dikeluarkan": ["tanggal dikeluarkan", "tgl dikeluarkan", "dikeluarkan tanggal"],
    "status_wp": ["status wp", "jenis wp", "status wajib pajak"],
    # Paspor
    "jenis_paspor": ["jenis", "type", "jenis type", "jenis paspor"],
    "kode_negara": ["kode negara", "country code"],
    "no_paspor": ["no paspor", "nomor paspor", "passport no", "passport number"],
    "nama_lengkap": ["nama lengkap", "full name", "nama"],
    "tempat_lahir": ["tempat lahir", "place of birth", "tmpt lahir"],
    "tanggal_lahir": ["tanggal lahir", "tgl lahir", "date of birth", "dob"],
    "tanggal_pengeluaran": ["tgl pengeluaran", "tanggal pengeluaran", "date of issue"],
    "tanggal_habis_berlaku": ["tgl habis berlaku", "tanggal habis berlaku", "date of expiry"],
    "no_reg": ["no reg", "reg no", "nomor registrasi"],
    "kantor_imigrasi": ["kantor yang mengeluarkan", "issuing office", "kantor imigrasi"],
    # Invoice
    "merchant_or_header": ["nama perusahaan", "company name", "nama perusahaan company name", "pembayaran dialamatkan ke"],
    "vendor_address": ["alamat npwp", "tax id address", "alamat npwp tax id address"],
    "vendor_npwp": ["npwp", "n p w p", "npwp tax id", "nomor pokok wajib pajak"],
    "invoice_number": [
        "invoice no", "no invoice", "invoice number", "no faktur", "no tagihan",
        "no tagihan invoice no", "nomor nota", "no nota", "proforma", "proforma no",
        "inv no", "bill no", "nomor",
    ],
    "po_number": ["po no", "no po", "po number", "purchase order", "no p o", "no kontrak", "contract no", "nomor d o", "nomor b l"],
    "faktur_pajak_no": ["faktur pajak no", "no faktur pajak", "nomor faktur pajak", "nomor seri", "kode dan nomor seri"],
    "date": ["tanggal", "tgl", "date", "invoice date", "tanggal invoice", "tgl invoice", "tanggal tagihan", "tanggal tagihan invoice date", "tanggal penyerahan"],
    "due_date": ["jatuh tempo", "due date", "tanggal jatuh tempo", "tgl jatuh tempo", "tgl pembayaran", "payment due", "terms of payment due date"],
    "payment_terms": ["payment term", "credit term", "syarat pembayaran", "terms", "top"],
    "buyer_name": [
        "kepada", "kepada to", "bill to", "customer", "customer name", "pembeli",
        "nama pembeli", "sold to", "untuk perusahaan", "perusahaan", "pengguna jasa",
        "nama pelanggan", "nama account", "account name",
    ],
    "subtotal": [
        "subtotal", "sub total", "dpp", "dasar pengenaan pajak", "dasar pengenaan pajak dpp",
        "jumlah harga", "jumlah sebelum ppn", "jumlah sebelum ppn 10",
    ],
    "discount": ["diskon", "discount", "potongan", "potongan harga"],
    "tax": ["ppn", "ppn 10", "ppn 11", "jumlah ppn", "jumlah ppn 10", "vat", "vat 10", "tax", "pajak"],
    "pph": ["pph", "pph 23", "withholding tax"],
    "materai": ["materai", "meterai", "stamp duty", "bea meterai", "bea meterai lunas", "biaya materai", "biaya materai awal"],
    "total": [
        "grand total", "total", "total bayar", "total tagihan", "total tagihan total amount",
        "total harus dibayar", "total harus dibayar amount due", "tagihan bulan ini",
        "amount due", "jumlah bayar", "jumlah pembayaran", "jumlah dibayarkan", "jumlah",
    ],
    "terbilang": ["terbilang", "terbilang in words", "uang sejumlah", "in words", "amount received in writing", "the sum of"],
    # Kwitansi
    "no_kwitansi": ["no kwitansi", "no kuitansi", "nomor kwitansi", "nomor"],
    "telah_terima_dari": ["telah terima dari", "sudah terima dari", "diterima dari"],
    "uang_sejumlah_terbilang": ["uang sejumlah", "banyaknya uang", "terbilang"],
    "untuk_pembayaran": ["untuk pembayaran", "guna pembayaran", "keterangan"],
    "nominal": ["jumlah", "nominal", "rp", "total"],
    # Faktur Pajak
    "kode_nomor_seri": ["kode dan nomor seri faktur pajak", "nomor seri faktur pajak", "nomor seri"],
    "dasar_pengenaan_pajak": ["dasar pengenaan pajak", "dpp"],
    "total_ppn": ["total ppn", "ppn"],
    "total_ppnbm": ["total ppnbm", "ppnbm"],
    "referensi": ["referensi", "ref"],
    # Kontrak & Surat
    "no_kontrak": ["nomor kontrak", "no kontrak", "no perjanjian", "nomor"],
    "no_surat": ["nomor surat", "no surat", "nomor"],
    "perihal": ["perihal", "hal", "subject"],
    "lampiran": ["lampiran", "attachment"],
    # STNK
    "no_registrasi": ["nomor registrasi", "no registrasi", "nomor polisi", "no pol"],
    "nama_pemilik": ["nama pemilik", "pemilik"],
    "merk": ["merk", "merek"],
    "type": ["type", "tipe"],
    "jenis": ["jenis", "jenis kendaraan"],
    "model": ["model"],
    "tahun_pembuatan": ["tahun pembuatan", "thn pembuatan"],
    "isi_silinder": ["isi silinder", "silinder", "cc"],
    "nomor_rangka": ["nomor rangka", "nomor rangka nik vin", "no rangka"],
    "nomor_mesin": ["nomor mesin", "no mesin"],
    "warna": ["warna", "warna kendaraan"],
    "bahan_bakar": ["bahan bakar", "bbm"],
    "warna_tnkb": ["warna tnkb"],
    "tahun_registrasi": ["tahun registrasi", "thn registrasi"],
    "nomor_bpkb": ["nomor bpkb", "no bpkb"],
    "berlaku_sampai": ["berlaku sampai", "masa berlaku"],
    # Slip Gaji
    "nik_karyawan": ["nik", "nip", "id karyawan", "no pegawai"],
    "nama_karyawan": ["nama", "nama karyawan", "nama pegawai"],
    "jabatan": ["jabatan", "posisi", "position"],
    "status_karyawan": ["status", "status karyawan"],
    "gaji_pokok": ["gaji pokok", "basic salary"],
    "total_penghasilan": ["total a", "total penghasilan", "jumlah penghasilan"],
    "pph21": ["pph 21", "pph21"],
    "total_potongan": ["total b", "total potongan", "jumlah potongan"],
    "penerimaan_bersih": ["penerimaan bersih", "penerimaan bersih a b", "take home pay", "gaji bersih"],
}


_LEARNED_ALIAS_CACHE: Dict[str, Dict[str, List[str]]] = {}


def invalidate_learned_aliases_cache() -> None:
    _LEARNED_ALIAS_CACHE.clear()


def _get_learned_aliases_for_doc_type(doc_type: str) -> Dict[str, List[str]]:
    dt = (doc_type or "general").strip().lower()
    if dt in _LEARNED_ALIAS_CACHE:
        return _LEARNED_ALIAS_CACHE[dt]
    mapping: Dict[str, List[str]] = {}
    try:
        from app.db import list_learned_field_aliases

        for row in list_learned_field_aliases(doc_type=dt):
            fn = str(row.get("field_name") or "").strip().lower()
            al = str(row.get("alias_label") or "").strip().lower()
            if fn and al:
                mapping.setdefault(fn, []).append(al)
    except Exception:
        pass
    _LEARNED_ALIAS_CACHE[dt] = mapping
    return mapping


def _norm_key(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _extract_label_value_pairs(full_text: str) -> List[Tuple[str, str]]:
    """Extract (label, value) pairs from OCR text, including lines with 2 pairs like 'Jenis Kelamin : LAKI-LAKI Gol. Darah : -'."""
    pairs: List[Tuple[str, str]] = []
    if not full_text:
        return pairs

    for raw_line in full_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        # Also support "LABEL = VALUE" lines (e.g. TPK KOJA: "JUMLAH DIBAYARKAN = 525,074")
        if ":" not in line and "=" in line:
            eq_idx = line.find("=")
            lbl = line[:eq_idx].strip(" -|.")
            val = line[eq_idx + 1:].strip()
            if lbl and val and len(lbl) <= 48:
                pairs.append((lbl, val))
            continue

        if ":" not in line:
            continue

        # Handle 2-column lines containing 2 colons (e.g. "Jenis kelamin : LAKI-LAKI Gol. Darah : -")
        # Avoid splitting time strings like "09:05:17"
        colons = [m.start() for m in re.finditer(r"(?<!\d):(?!\d)", line)]
        if not colons:
            continue

        if len(colons) == 1:
            idx = colons[0]
            lbl = line[:idx].strip(" -|.")
            val = line[idx + 1:].strip()
            if lbl and val:
                pairs.append((lbl, val))
        else:
            # Split multi-colon line into segments cleanly
            segments: List[Tuple[str, str]] = []
            prev_start = 0
            for i, cpos in enumerate(colons):
                left = line[prev_start:cpos].strip()
                if i == 0:
                    lbl = left
                else:
                    # Last 1-3 words before colon form the new label; earlier words belong to previous value
                    tokens = left.split()
                    split_k = min(2, max(1, len(tokens) - 1))
                    if len(tokens) >= 3 and tokens[-2].lower().rstrip(".") in ("gol", "tgl", "no", "kode", "status", "jenis", "dasar"):
                        split_k = 2
                    elif len(tokens) >= 2:
                        split_k = 2 if len(tokens[-1]) <= 6 and len(tokens[-2]) <= 6 else 1
                    else:
                        split_k = 1
                    prev_val = " ".join(tokens[:-split_k]).strip()
                    lbl = " ".join(tokens[-split_k:]).strip()
                    if segments:
                        segments[-1] = (segments[-1][0], prev_val)
                segments.append((lbl.strip(" -|."), ""))
                prev_start = cpos + 1

            tail = line[prev_start:].strip()
            if segments:
                segments[-1] = (segments[-1][0], tail)
            for l_seg, v_seg in segments:
                if l_seg and v_seg:
                    pairs.append((l_seg, v_seg))

    return pairs


def _similarity(a: str, b: str) -> float:
    na, nb = _norm_key(a), _norm_key(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    # Guard against very short strings matching long ones accidentally
    if min(len(na), len(nb)) < 3:
        return 0.0
    return SequenceMatcher(None, na, nb).ratio()


def _clean_rescued_value(field_name: str, val: str) -> Optional[str]:
    v = re.sub(r"\s+", " ", (val or "")).strip()
    if not v:
        return None
    if field_name == "gol_darah":
        m = re.search(r"(AB|A|B|O|-)", v.upper())
        return m.group(1) if m else v[:3]
    v = v.strip(" :;.,")
    if not v:
        return None
    if field_name == "status_perkawinan":
        up = v.upper()
        if "BELUM" in up:
            return "BELUM KAWIN"
        if "CERAI HIDUP" in up:
            return "CERAI HIDUP"
        if "CERAI MATI" in up:
            return "CERAI MATI"
        if "KAWIN" in up:
            return "KAWIN"
    if field_name == "jenis_kelamin":
        up = v.upper()
        if "LAK" in up:
            return "LAKI-LAKI"
        if "PEREMPUAN" in up or "WANITA" in up:
            return "PEREMPUAN"
    return v


def rescue_missing_fields_fuzzy(
    doc_type: str,
    schema: List[Dict[str, Any]],
    fields: Dict[str, Any],
    field_sources: Dict[str, str],
    full_text: str,
) -> int:
    """Fill any empty schema fields using typo-tolerant fuzzy matching on 'Label : Value' lines.

    Works generically for ALL document types (KTP, NPWP, KK, Paspor, Invoice, Kwitansi, Faktur Pajak,
    Kontrak, Surat, and any custom Class created in Admin CMS).
    Returns number of rescued fields.
    """
    if not schema or not full_text:
        return 0

    pairs = _extract_label_value_pairs(full_text)
    if not pairs:
        return 0

    rescued = 0
    used_pair_indices = set()
    learned_aliases_map = _get_learned_aliases_for_doc_type(doc_type)

    for field_def in schema:
        fname = str(field_def.get("name") or "").strip()
        if not fname:
            continue
        if str(fields.get(fname) or "").strip():
            continue  # Already filled!

        label = str(field_def.get("label") or fname).strip()
        # Skip purely derived sub-fields here (handled after parent field rescue below)
        if doc_type == "ktp" and fname in ("tempat_lahir", "tanggal_lahir"):
            continue

        candidates_names = (
            [label, fname.replace("_", " ")]
            + _FIELD_ALIASES.get(fname, [])
            + learned_aliases_map.get(fname.lower(), [])
        )

        best_score = 0.0
        best_idx = -1
        best_val = None

        for p_idx, (raw_lbl, raw_val) in enumerate(pairs):
            if p_idx in used_pair_indices:
                continue
            score = max(_similarity(raw_lbl, cand) for cand in candidates_names)
            if score > best_score:
                best_score = score
                best_idx = p_idx
                best_val = raw_val

        # Threshold 0.74 catches 1-3 char OCR typos like Termpat/TgiLahir (0.86), StatPerkawinan (0.93), KelDesa (1.0)
        if best_score >= 0.74 and best_idx >= 0 and best_val:
            cleaned = _clean_rescued_value(fname, best_val)
            if cleaned:
                fields[fname] = cleaned
                field_sources[fname] = f"fuzzy_rescue ({int(best_score * 100)}%)"
                used_pair_indices.add(best_idx)
                rescued += 1

    # Derived KTP split: if tempat_tgl_lahir was rescued, automatically fill tempat_lahir & tanggal_lahir!
    if doc_type == "ktp" and fields.get("tempat_tgl_lahir"):
        ttl = str(fields["tempat_tgl_lahir"]).strip()
        ttl_m = re.search(r"^(.*?)[,\s]+(\d{2}[-/]\d{2}[-/]\d{4})$", ttl)
        if ttl_m:
            if not str(fields.get("tempat_lahir") or "").strip():
                fields["tempat_lahir"] = ttl_m.group(1).strip(" ,:-")
                field_sources["tempat_lahir"] = "derived_ttl"
                rescued += 1
            if not str(fields.get("tanggal_lahir") or "").strip():
                fields["tanggal_lahir"] = ttl_m.group(2).strip()
                field_sources["tanggal_lahir"] = "derived_ttl"
                rescued += 1

    return rescued
