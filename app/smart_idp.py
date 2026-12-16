"""Smart IDP Intelligence Module (100% On-Premise / Offline).

Provides 4 AI/intelligence capabilities for Admin CMS:
1. Class & Metadata: Auto-Discover Schema & Keywords from a sample document (+ Live Extraction Test)
2. Template Layout: Anchor-Based Shift-Resistant Zone Extraction (+ Live Template Test)
3. Learning Center: Rule Conflict Detector, Per-Class Accuracy Drift Monitor & Rule Simulator
4. Vocabulary & Dataset: Bulk CSV/TXT Import, Auto-Harvest from Verified Docs & Fuzzy Match Tester
"""

from __future__ import annotations

import difflib
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

from app.db import get_conn, list_document_classes


# ---------------------------------------------------------------------------
# 1. Class & Metadata — Auto-Discover Schema & Keywords (100% Offline)
# ---------------------------------------------------------------------------

_FIELD_TYPE_RULES: List[Tuple[str, str, str]] = [
    (r"(?:^|_)(?:nik|no_ktp|ktp)(?:_|$)", "text", r"^\d{16}$"),
    (r"(?:^|_)(?:npwp)(?:_|$)", "text", r"^\d{2}\.?\d{3}\.?\d{3}\.?\d-?\d{3}\.?\d{3}$"),
    (r"(?:^|_)(?:email|surel)(?:_|$)", "text", r"^[^@\s]+@[^@\s]+\.[^@\s]+$"),
    (r"(?:^|_)(?:tgl|tanggal|date|jatuh_tempo|due_date|berlaku|lahir)(?:_|$)", "date", r"\d{1,2}[-/\s][A-Za-z0-9]{2,9}[-/\s]\d{2,4}"),
    (r"(?:^|_)(?:total|subtotal|grand_total|harga|nilai|nominal|ppn|pajak|premi|tagihan|jumlah|amount|bayar|gaji|saldo)(?:_|$)", "currency", r"[\d.,]+"),
    (r"(?:^|_)(?:qty|kuantitas|umur|usia|halaman)(?:_|$)", "number", r"^\d+([.,]\d+)?$"),
]

_STOP_LABELS = {
    "pt", "cv", "tbk", "rp", "idr", "no", "page", "hal", "halaman", "http", "https", "www",
}


def _slugify_key(label: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9]+", "_", str(label or "").strip().lower()).strip("_")
    if not clean or clean[0].isdigit():
        clean = f"field_{clean}" if clean else "field"
    return clean[:48]


def _infer_field_type_and_regex(key: str, sample_val: str) -> Tuple[str, str]:
    for pat, ftype, rx in _FIELD_TYPE_RULES:
        if re.search(pat, key, re.IGNORECASE):
            return ftype, rx
    sv = str(sample_val or "").strip()
    if re.match(r"^(?:Rp\.?|IDR)\s*[\d.,]+", sv, re.IGNORECASE):
        return "currency", r"[\d.,]+"
    if re.match(r"^\d{1,2}[-/]\d{1,2}[-/]\d{2,4}$", sv):
        return "date", r"\d{1,2}[-/]\d{1,2}[-/]\d{2,4}"
    if re.match(r"^\d{16}$", sv):
        return "text", r"^\d{16}$"
    return "text", ""


_KNOWN_ID_LABELS: List[str] = [
    # Urutkan dari yang paling panjang agar match prefix tidak terpotong
    "Faskes Tingkat I", "Faskes Tingkat 1", "Faskes Tk. I", "Faskes Tk I", "Faskes",
    "Tempat/Tgl Lahir", "Tempat Tanggal Lahir", "Tempat Lahir", "Tanggal Lahir", "Tgl Lahir", "Tgl. Lahir",
    "Nomor Kartu", "No. Kartu", "No Kartu", "Nomor Peserta", "No. Peserta", "No Peserta",
    "Nomor Polis", "No. Polis", "No Polis", "Nomor Rekening", "No. Rekening", "No Rekening",
    "Nomor Invoice", "No. Invoice", "No Invoice", "Nomor Faktur", "No. Faktur", "No Faktur",
    "Nomor Surat", "No. Surat", "No Surat", "Nomor PO", "No. PO", "No PO",
    "Nomor Sertifikat", "No. Sertifikat", "Nomor Registrasi", "No. Registrasi", "Nomor Ijazah", "No. Ijazah",
    "Nomor SEP", "No. SEP", "Nomor Rujukan", "No. Rujukan", "ID Pelanggan", "No. Meter", "Daya Listrik",
    "Nama Lengkap", "Nama Peserta", "Nama Tertanggung", "Nama Pasien", "Nama Karyawan", "Nama Pemilik",
    "Nama Vendor", "Nama Perusahaan", "Nama Pelanggan", "Nama Mahasiswa", "Nama Ibu Kandung", "Nama",
    "NIK", "No. KTP", "No KTP", "NPWP", "No. KK", "No KK", "NIP", "NIM", "NISN", "No. RM", "No. BPKB",
    "Jenis Kelamin", "Golongan Darah", "Gol. Darah", "Status Perkawinan", "Kewarganegaraan",
    "Alamat", "RT/RW", "Kel/Desa", "Kelurahan", "Kecamatan", "Kabupaten/Kota", "Kabupaten", "Kota", "Provinsi", "Kode Pos",
    "Kelas Rawat", "Hak Kelas", "Kelas", "Segmen Peserta", "PISA", "Tarif/Daya", "Stand Meter",
    "Berlaku Hingga", "Masa Berlaku", "Tanggal Berlaku", "Tanggal Terbit", "Tgl Terbit", "Tanggal", "Jatuh Tempo", "Periode",
    "Grand Total", "Total Tagihan", "Total Bayar", "Total Premi", "Subtotal", "Sub Total", "PPN", "Pajak", "Biaya Admin", "Diskon", "Total",
    "No. Telepon", "No Telepon", "No. HP", "No HP", "Email",
    "Agama", "Pekerjaan", "Jabatan", "Departemen", "Unit Kerja", "Perihal", "Kepada", "Lampiran",
    "No. Polisi", "Nomor Polisi", "No. Rangka", "No. Mesin", "Merk", "Tipe", "Jenis", "Model", "Warna", "Bahan Bakar", "Isi Silinder", "Tahun Pembuatan",
    "Gaji Pokok", "Tunjangan", "Potongan", "Take Home Pay", "Gaji Bersih", "Diagnosa", "Dokter",
    "Program Studi", "Fakultas", "Universitas", "IPK", "Predikat", "Luas Tanah", "Luas Bangunan", "Tenor", "Angsuran",
]

_KNOWN_LABEL_RE = re.compile(
    r"^(" + "|".join(re.escape(lbl) for lbl in sorted(_KNOWN_ID_LABELS, key=len, reverse=True)) + r")\b\s*[:=\-]?\s*(.*)$",
    re.IGNORECASE,
)

# Generic smart prefix detector for ANY unseen Indonesian / English label without a colon
_GENERIC_PREFIX_LABEL_RE = re.compile(
    r"^((?:No\.?|Nomor|Nama|Tgl\.?|Tanggal|Kode|ID|Jumlah|Total|Biaya|Nilai|Harga|Status|Jenis|Masa|Batas|Luas|Daya|Kelas|Tingkat|Tarif|Stand|Program|Nomor|Account|Invoice|Order|Policy|Customer|Vendor|Amount|Date|Due|Tax|Ref(?:erence)?)(?:\s+[A-Za-z/.]{2,18}){0,3})\s*[:=\-]?\s+([A-Z0-9][^\n]{1,100})$",
    re.IGNORECASE,
)

_NOISE_HEADER_WORDS = {
    "rep", "republik", "indonesia", "pemerintah", "kementerian", "direktorat", "jenderal",
    "jalan", "jl", "telp", "fax", "www", "http", "https", "terima kasih", "perhatian", "catatan",
}


def _suggest_icon(title_and_text: str) -> str:
    low = title_and_text.lower()
    if any(k in low for k in ("bpjs", "sehat", "faskes", "rumah sakit", "klinik", "resep", "pasien", "diagnosa")):
        return "🏥"
    if any(k in low for k in ("invoice", "faktur", "kwitansi", "tagihan", "ppn", "subtotal", "grand total", "listrik", "pln")):
        return "🧾"
    if any(k in low for k in ("ktp", "kartu keluarga", "npwp", "sim", "paspor", "nik")):
        return "🪪"
    if any(k in low for k in ("stnk", "bpkb", "no. rangka", "no. mesin", "no. polisi", "kendaraan")):
        return "🚗"
    if any(k in low for k in ("ijazah", "transkrip", "universitas", "program studi", "ipk")):
        return "🎓"
    if any(k in low for k in ("gaji", "payroll", "take home pay", "rekening koran", "mutasi")):
        return "💰"
    if any(k in low for k in ("surat jalan", "delivery", "pengiriman", "purchase order", "no. po")):
        return "🚚"
    if any(k in low for k in ("polis", "asuransi", "akta", "kontrak", "perjanjian", "sertifikat", "notaris")):
        return "📜"
    return "📄"


def _is_plausible_label(text: str) -> bool:
    s = str(text or "").strip(" .:-=")
    if not s or len(s) < 2 or len(s) > 34:
        return False
    if s.lower() in _STOP_LABELS or s.lower() in _NOISE_HEADER_WORDS:
        return False
    if re.search(r"\d{4,}", s) or re.match(r"^[\d.,/\-\s]+$", s):
        return False
    if len(s.split()) > 5:
        return False
    return True


def _pair_spatial_rows(blocks: Optional[List[Dict[str, Any]]]) -> List[str]:
    """Reconstruct clean 'LeftLabel : RightValue' lines from 2-column or 4-column OCR bounding boxes."""
    if not blocks:
        return []
    norm = []
    for b in blocks:
        txt = str(b.get("text") or "").strip()
        if not txt:
            continue
        bbox = b.get("bbox") or b.get("box")
        if isinstance(bbox, list) and len(bbox) == 4 and all(isinstance(v, (int, float)) for v in bbox):
            x1, y1, x2, y2 = float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])
        elif isinstance(bbox, list) and len(bbox) >= 4 and isinstance(bbox[0], (list, tuple)):
            xs = [float(p[0]) for p in bbox]
            ys = [float(p[1]) for p in bbox]
            x1, y1, x2, y2 = min(xs), min(ys), max(xs), max(ys)
        else:
            continue
        norm.append({"text": txt, "x1": x1, "y1": y1, "x2": x2, "y2": y2, "cy": (y1 + y2) / 2, "h": max(10.0, y2 - y1)})
    norm.sort(key=lambda r: (r["cy"], r["x1"]))
    rows: List[List[Dict[str, Any]]] = []
    for nb in norm:
        placed = False
        for row in rows:
            avg_cy = sum(x["cy"] for x in row) / len(row)
            avg_h = sum(x["h"] for x in row) / len(row)
            if abs(nb["cy"] - avg_cy) <= avg_h * 0.65:
                row.append(nb)
                placed = True
                break
        if not placed:
            rows.append([nb])

    merged_lines: List[str] = []
    for row in rows:
        row.sort(key=lambda x: x["x1"])
        # Handle 4-column table/form row: [Label1, Val1, Label2, Val2]
        if len(row) == 4 and _is_plausible_label(row[0]["text"]) and _is_plausible_label(row[2]["text"]):
            merged_lines.append(f"{row[0]['text'].strip(' :-')} : {row[1]['text'].strip(' :-')}")
            merged_lines.append(f"{row[2]['text'].strip(' :-')} : {row[3]['text'].strip(' :-')}")
            continue
        if len(row) >= 2:
            left = row[0]["text"].strip(" :-")
            right = " ".join(x["text"].strip() for x in row[1:]).strip(" :-")
            if _is_plausible_label(left) and right:
                merged_lines.append(f"{left} : {right}")
                continue
        merged_lines.append(" ".join(x["text"] for x in row))
    return merged_lines


def discover_schema_from_ocr_text(
    raw_text: str,
    filename: str = "",
    blocks: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Smart universal Document Class & Metadata auto-discovery (100% offline).
    Supports:
    - Colon & Colon-less Indonesian/English labels
    - 2-column & 4-column spatial bounding box pairing
    - Stacked (Label-above-Value) layouts
    - Generic prefix label inference for any unseen document type
    - Anti-PII keyword filtering (never leaks NIK / card numbers into keywords)
    """
    raw_lines = [ln.strip() for ln in str(raw_text or "").splitlines() if ln.strip()]
    spatial_lines = _pair_spatial_rows(blocks)
    lines = spatial_lines + [ln for ln in raw_lines if ln not in spatial_lines]

    seen_keys: set[str] = set()
    fields: List[Dict[str, Any]] = []
    keywords: List[str] = []

    def _add_kw(cand: str) -> None:
        c = re.sub(r"\s+", " ", str(cand or "")).strip(" :.-")
        if not c or len(c) < 3 or re.search(r"\d{4,}", c):
            return
        if c.lower() in _NOISE_HEADER_WORDS:
            return
        if c.lower() not in [k.lower() for k in keywords] and len(keywords) < 12:
            keywords.append(c)

    def _add_field(raw_lbl: str, raw_val: str) -> None:
        lbl = raw_lbl.strip(" .:-=")
        if not _is_plausible_label(lbl):
            return
        key = _slugify_key(lbl)
        # Canonicalize minor duplicates like no_kartu vs nomor_kartu
        canon_key = re.sub(r"^no_", "nomor_", key) if f"nomor_{key[3:]}" in seen_keys and key.startswith("no_") else key
        if canon_key in seen_keys or key in seen_keys:
            return
        seen_keys.add(key)
        ftype, rx = _infer_field_type_and_regex(key, raw_val)
        keep_upper = {"NIK", "NPWP", "NIP", "NIM", "NISN", "RT/RW", "PPN", "PO", "STNK", "BPKB", "IPK", "ID", "SEP"}
        pretty_lbl = lbl if lbl.upper() in keep_upper else (lbl.title() if lbl.isupper() else lbl)
        fields.append(
            {
                "name": key,
                "label": pretty_lbl,
                "type": ftype,
                "required": len(fields) < 5,
                "regex": rx,
                "aliases": [lbl.lower()],
                "sample_value": str(raw_val or "")[:120],
            }
        )
        if len(lbl) >= 4:
            _add_kw(pretty_lbl)

    # 1. Extract distinctive document heading keywords from top raw lines (no long digits)
    doc_title_hints = (
        "kartu", "bpjs", "kesehatan", "indonesia", "sehat", "surat", "faktur", "invoice",
        "kwitansi", "polis", "kontrak", "laporan", "slip", "sertifikat", "berita", "nota",
        "resep", "npwp", "sim", "stnk", "bpkb", "ijazah", "tagihan", "pln", "rekening", "akta", "perjanjian",
    )
    for ln in raw_lines[:8]:
        if re.search(r"\d{4,}", ln):
            continue
        cleaned = re.sub(r"[^A-Za-z0-9\s/\-&]", " ", ln).strip()
        words = cleaned.split()
        if 1 <= len(words) <= 6 and len(cleaned) >= 4:
            if cleaned.isupper() or any(w.lower() in doc_title_hints for w in words):
                _add_kw(cleaned)

    # 2. Multi-strategy field extraction
    kv_re = re.compile(r"^([A-Za-z][A-Za-z0-9\s/.\-&()]{1,34}?)\s*[:=]\s*(.+)$")
    for idx, ln in enumerate(lines):
        if len(fields) >= 24:
            break
        # Strategy A: Known Indonesian/English label (with or without colon)
        m_known = _KNOWN_LABEL_RE.match(ln)
        if m_known:
            lbl = m_known.group(1).strip()
            val = m_known.group(2).strip(" :-=")
            if not val and idx + 1 < len(lines) and not _KNOWN_LABEL_RE.match(lines[idx + 1]):
                val = lines[idx + 1].strip()
            _add_field(lbl, val)
            continue

        # Strategy B: Explicit "Label : Value" or "Label = Value"
        m_kv = kv_re.match(ln)
        if m_kv:
            _add_field(m_kv.group(1), m_kv.group(2).strip())
            continue

        # Strategy C: Generic prefix label without colon (e.g. "ID Pelanggan 53120988112", "Daya Listrik 2200 VA")
        m_gen = _GENERIC_PREFIX_LABEL_RE.match(ln)
        if m_gen:
            _add_field(m_gen.group(1), m_gen.group(2).strip())
            continue

    suggested_name = keywords[0] if keywords else (filename.rsplit(".", 1)[0].replace("_", " ").title() if filename else "Dokumen Baru")
    suggested_code = _slugify_key(suggested_name)
    suggested_icon = _suggest_icon(f"{suggested_name} {' '.join(keywords)} {raw_text[:300]}")

    return {
        "suggested_name": suggested_name[:60],
        "suggested_code": suggested_code[:40],
        "suggested_icon": suggested_icon,
        "auto_keywords": keywords[:12],
        "metadata_schema": fields,
        "line_count": len(raw_lines),
    }


def test_draft_schema_on_text(raw_text: str, metadata_schema: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Test an unsaved draft metadata_schema against sample OCR text and return extracted values + issues."""
    lines = [ln.strip() for ln in str(raw_text or "").splitlines() if ln.strip()]
    extracted: Dict[str, Any] = {}
    issues: List[str] = []

    for f in (metadata_schema or []):
        if not isinstance(f, dict):
            continue
        fname = str(f.get("name") or "").strip()
        if not fname:
            continue
        label = str(f.get("label") or fname).strip()
        aliases = [str(a).strip().lower() for a in (f.get("aliases") or []) if str(a).strip()]
        search_terms = list(dict.fromkeys([label.lower(), fname.replace("_", " ").lower(), *aliases]))
        rx = str(f.get("regex") or "").strip()

        found_val = ""
        for ln in lines:
            low = ln.lower()
            for term in search_terms:
                if term and term in low:
                    parts = re.split(r"[:=]", ln, maxsplit=1)
                    if len(parts) == 2 and parts[1].strip():
                        found_val = parts[1].strip()
                        break
                    idx = low.find(term)
                    rest = ln[idx + len(term):].strip(" :-=")
                    if rest:
                        found_val = rest
                        break
            if found_val:
                break

        if not found_val and rx:
            try:
                m = re.search(rx, raw_text, re.IGNORECASE)
                if m:
                    found_val = m.group(0).strip()
            except re.error:
                pass

        extracted[fname] = found_val
        if bool(f.get("required")) and not found_val:
            issues.append(f"Field wajib '{label}' belum ditemukan pada teks contoh.")
        elif found_val and rx:
            try:
                if not re.search(rx, found_val, re.IGNORECASE):
                    issues.append(f"Field '{label}' ('{found_val}') tidak cocok dengan Regex '{rx}'.")
            except re.error:
                issues.append(f"Regex tidak valid pada field '{label}': {rx}")

    filled = sum(1 for v in extracted.values() if v)
    total = max(1, len(extracted))
    return {
        "extracted": extracted,
        "issues": issues,
        "filled_count": filled,
        "total_fields": len(extracted),
        "match_rate_pct": round((filled / total) * 100, 1),
    }


# ---------------------------------------------------------------------------
# 2. Template Layout — Anchor-Based Shift-Resistant Extraction
# ---------------------------------------------------------------------------


def extract_anchor_zone_value(
    blocks: List[Dict[str, Any]],
    anchor_text: str,
    direction: str = "right",
) -> Optional[str]:
    """Find OCR block matching `anchor_text` and read the neighboring value block to its right or below.
    Resistant to scan shift / margin offset because it anchors to the label text rather than fixed pixels.
    """
    anc = str(anchor_text or "").strip().lower()
    if not anc or not blocks:
        return None

    # Normalize block rects
    norm_blocks: List[Dict[str, Any]] = []
    for b in blocks:
        txt = str(b.get("text") or "").strip()
        if not txt:
            continue
        bbox = b.get("bbox")
        if isinstance(bbox, list) and len(bbox) == 4 and all(isinstance(v, (int, float)) for v in bbox):
            x1, y1, x2, y2 = float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])
        elif isinstance(bbox, list) and len(bbox) >= 4 and isinstance(bbox[0], (list, tuple)):
            xs = [float(p[0]) for p in bbox]
            ys = [float(p[1]) for p in bbox]
            x1, y1, x2, y2 = min(xs), min(ys), max(xs), max(ys)
        else:
            continue
        norm_blocks.append({"text": txt, "x1": x1, "y1": y1, "x2": x2, "y2": y2, "cx": (x1 + x2) / 2, "cy": (y1 + y2) / 2, "h": max(8.0, y2 - y1)})

    # Find best anchor match
    anchor_blk = None
    best_score = 0.0
    for nb in norm_blocks:
        low = nb["text"].lower()
        if anc in low:
            # Inline value after colon on the same block (e.g. "Total: Rp 500.000")
            if ":" in nb["text"]:
                after = nb["text"].split(":", 1)[1].strip()
                if after and anc not in after.lower():
                    return after
            anchor_blk = nb
            best_score = 1.0
            break
        ratio = difflib.SequenceMatcher(None, anc, low).ratio()
        if ratio > 0.72 and ratio > best_score:
            best_score = ratio
            anchor_blk = nb

    if not anchor_blk:
        return None

    dir_low = str(direction or "right").strip().lower()
    candidates: List[Tuple[float, str]] = []
    ah = anchor_blk["h"]

    for nb in norm_blocks:
        if nb is anchor_blk:
            continue
        if dir_low == "below":
            dy = nb["y1"] - anchor_blk["y2"]
            dx = abs(nb["x1"] - anchor_blk["x1"])
            if -ah * 0.3 <= dy <= ah * 3.5 and dx <= max(180.0, (anchor_blk["x2"] - anchor_blk["x1"]) * 1.5):
                candidates.append((abs(dy) + dx * 0.4, nb["text"]))
        else:  # right
            dx = nb["x1"] - anchor_blk["x2"]
            dy = abs(nb["cy"] - anchor_blk["cy"])
            if -ah * 0.5 <= dx <= 600.0 and dy <= ah * 1.1:
                candidates.append((max(0.0, dx) + dy * 2.0, nb["text"]))

    if not candidates:
        return None
    candidates.sort(key=lambda t: t[0])
    return candidates[0][1].strip(" :-=")


# ---------------------------------------------------------------------------
# 3. Learning Center — Conflict Detector, Accuracy Drift & Rule Simulator
# ---------------------------------------------------------------------------


def analyze_learning_health() -> Dict[str, Any]:
    """Detect conflicting learning rules and per-class accuracy drift from PostgreSQL."""
    conflicts: List[Dict[str, Any]] = []
    class_health: List[Dict[str, Any]] = []

    with get_conn() as conn:
        with conn.cursor() as cur:
            # 1. Detect conflicting active/approved learned corrections (case-insensitive raw_value mapped to multiple targets)
            cur.execute(
                """
                SELECT id, doc_type, field_name, raw_value, corrected_value, hit_count
                FROM learned_corrections
                WHERE status IN ('approved', 'pending')
                ORDER BY id ASC
                """
            )
            grouped: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)
            for r in cur.fetchall():
                d = dict(r)
                k = (
                    str(d.get("doc_type") or "all").strip().lower(),
                    str(d.get("field_name") or "*").strip().lower(),
                    str(d.get("raw_value") or "").strip().lower(),
                )
                grouped[k].append(d)

            for (dt, fn, wv), rows in grouped.items():
                distinct_targets = {str(x.get("corrected_value") or "").strip() for x in rows}
                if len(distinct_targets) > 1:
                    conflicts.append(
                        {
                            "doc_type": dt,
                            "field_name": fn,
                            "wrong_value": wv,
                            "targets": sorted(distinct_targets),
                            "rule_ids": [int(x["id"]) for x in rows],
                        }
                    )

            # 2. Per-class accuracy & drift (last 7 days vs overall)
            cur.execute(
                """
                SELECT
                    COALESCE(LOWER(doc_type), 'general') AS doc_type,
                    COUNT(*) AS total_docs,
                    ROUND((AVG(avg_confidence) * 100)::numeric, 1) AS overall_acc,
                    ROUND((AVG(avg_confidence) FILTER (WHERE created_at >= NOW() - INTERVAL '7 days') * 100)::numeric, 1) AS recent_acc,
                    COUNT(*) FILTER (WHERE verification_status = 'needs_review') AS review_cnt,
                    COUNT(*) FILTER (WHERE is_edited = TRUE) AS edited_cnt
                FROM ocr_documents
                GROUP BY COALESCE(LOWER(doc_type), 'general')
                ORDER BY total_docs DESC
                LIMIT 20
                """
            )
            for r in cur.fetchall():
                d = dict(r)
                ov = float(d.get("overall_acc") or 0.0)
                rec = float(d["recent_acc"]) if d.get("recent_acc") is not None else ov
                drift = round(rec - ov, 1)
                total_d = max(1, int(d.get("total_docs") or 0))
                edit_rate = round((int(d.get("edited_cnt") or 0) / total_d) * 100, 1)
                status = "healthy"
                if drift <= -5.0 or rec < 75.0 or edit_rate >= 40.0:
                    status = "drift_warning"
                elif rec < 85.0 or edit_rate >= 20.0:
                    status = "watch"
                class_health.append(
                    {
                        "doc_type": d["doc_type"],
                        "total_docs": int(d.get("total_docs") or 0),
                        "overall_acc": ov,
                        "recent_acc": rec,
                        "drift": drift,
                        "edit_rate_pct": edit_rate,
                        "review_cnt": int(d.get("review_cnt") or 0),
                        "status": status,
                    }
                )

    return {
        "conflicts": conflicts,
        "conflict_count": len(conflicts),
        "class_health": class_health,
        "drift_alerts": sum(1 for c in class_health if c["status"] == "drift_warning"),
    }


def simulate_learning_rules(doc_type: str, field_name: str, sample_value: str) -> Dict[str, Any]:
    """Simulate active approved learning rules against a sample input value."""
    dt = str(doc_type or "all").strip().lower()
    fn = str(field_name or "").strip().lower()
    val = str(sample_value or "")
    matched: List[Dict[str, Any]] = []
    out = val

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, doc_type, field_name, raw_value, corrected_value
                FROM learned_corrections
                WHERE status = 'approved'
                ORDER BY hit_count DESC, id ASC
                """
            )
            for r in cur.fetchall():
                d = dict(r)
                rdt = str(d.get("doc_type") or "all").strip().lower()
                rfn = str(d.get("field_name") or "*").strip().lower()
                if rdt not in ("all", "*", dt):
                    continue
                if fn and rfn and rfn not in ("all", "*", fn):
                    continue
                wv = str(d.get("raw_value") or "")
                cv = str(d.get("corrected_value") or "")
                if not wv:
                    continue
                if out.strip().lower() == wv.strip().lower():
                    out = cv
                    matched.append(d)
                elif wv.lower() in out.lower():
                    out = re.sub(re.escape(wv), cv, out, flags=re.IGNORECASE)
                    matched.append(d)

    return {
        "input": val,
        "output": out,
        "changed": out != val,
        "matched_rules": matched,
    }


# ---------------------------------------------------------------------------
# 4. Vocabulary & Dataset — Bulk Import, Auto-Harvest & Fuzzy Match Tester
# ---------------------------------------------------------------------------


def bulk_import_vocabulary(raw_text: str, category: str = "general", actor: str = "admin") -> Dict[str, Any]:
    """Bulk import newline or comma-separated vocabulary words into custom_vocabulary."""
    cat = str(category or "general").strip().lower()[:40] or "general"
    tokens = re.split(r"[\r\n,;]+", str(raw_text or ""))
    clean_words = list(dict.fromkeys(w.strip() for w in tokens if 2 <= len(w.strip()) <= 120))
    if not clean_words:
        return {"ok": True, "inserted": 0, "skipped": 0, "total_input": 0}

    inserted = 0
    with get_conn() as conn:
        with conn.cursor() as cur:
            for w in clean_words:
                cur.execute(
                    """
                    INSERT INTO custom_vocabulary (word, category, created_by)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (word) DO NOTHING
                    RETURNING id
                    """,
                    (w, cat, actor),
                )
                if cur.fetchone():
                    inserted += 1
        conn.commit()

    return {
        "ok": True,
        "inserted": inserted,
        "skipped": len(clean_words) - inserted,
        "total_input": len(clean_words),
        "category": cat,
    }


def harvest_vocabulary_from_verified_docs(limit: int = 200, actor: str = "auto_harvest") -> Dict[str, Any]:
    """Auto-harvest clean vendor/entity/location names from approved/edited OCR documents into custom_vocabulary."""
    harvest_fields = {
        "merchant_or_header": "vendor",
        "vendor_name": "vendor",
        "nama_perusahaan": "vendor",
        "nama_faskes": "vendor",
        "kabupaten_kota": "wilayah",
        "kecamatan": "wilayah",
        "kel_desa": "wilayah",
        "provinsi": "wilayah",
    }
    found: List[Tuple[str, str]] = []
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT structured_data
                FROM ocr_documents
                WHERE verification_status = 'approved'
                ORDER BY updated_at DESC
                LIMIT %s
                """,
                (min(500, max(10, limit)),),
            )
            for r in cur.fetchall():
                sd = r.get("structured_data") or {}
                fields = sd.get("fields") if isinstance(sd, dict) else {}
                if not isinstance(fields, dict):
                    continue
                for fk, cat in harvest_fields.items():
                    val = str(fields.get(fk) or "").strip()
                    if 3 <= len(val) <= 80 and not val.isdigit():
                        found.append((val, cat))

            inserted = 0
            seen: set[str] = set()
            for word, cat in found:
                key = word.lower()
                if key in seen:
                    continue
                seen.add(key)
                cur.execute(
                    """
                    INSERT INTO custom_vocabulary (word, category, created_by)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (word) DO NOTHING
                    RETURNING id
                    """,
                    (word, cat, actor),
                )
                if cur.fetchone():
                    inserted += 1
        conn.commit()

    return {"ok": True, "scanned_candidates": len(found), "inserted": inserted}


def test_fuzzy_vocabulary_match(query_word: str, limit: int = 5) -> Dict[str, Any]:
    """Test fuzzy typo correction against custom_vocabulary entries."""
    q = str(query_word or "").strip()
    if not q:
        return {"query": "", "matches": []}

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT word, category FROM custom_vocabulary ORDER BY id DESC LIMIT 5000")
            rows = [dict(r) for r in cur.fetchall()]

    scored = []
    q_low = q.lower()
    for r in rows:
        w = str(r.get("word") or "")
        score = difflib.SequenceMatcher(None, q_low, w.lower()).ratio()
        if score >= 0.55:
            scored.append({"word": w, "category": r.get("category", "general"), "similarity_pct": round(score * 100, 1)})
    scored.sort(key=lambda x: x["similarity_pct"], reverse=True)
    return {
        "query": q,
        "best_match": scored[0] if scored else None,
        "matches": scored[:limit],
    }
