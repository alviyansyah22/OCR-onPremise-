"""Document-type specific structured parsers (KTP, Invoice/Struk, Table, General)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

from app.id_datasets import (
    normalize_ktp_fields,
    normalize_spacing_text,
    split_glued_word,
)
from app.invoice_engine import parse_invoice_smart
from app.unstructured_engine import (
    parse_general_unstructured,
    parse_kontrak,
    parse_surat_resmi,
)


def _normalize_lines(blocks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Group OCR text blocks into reading-order visual lines based on vertical overlap."""
    if not blocks:
        return []

    enriched = []
    for b in blocks:
        box = b["box"]
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        enriched.append(
            {
                "text": b["text"].strip(),
                "confidence": b["confidence"],
                "x_min": min(xs),
                "x_max": max(xs),
                "y_min": min(ys),
                "y_max": max(ys),
                "y_center": (min(ys) + max(ys)) / 2.0,
                "height": max(1.0, max(ys) - min(ys)),
                "width": max(1.0, max(xs) - min(xs)),
            }
        )

    enriched.sort(key=lambda item: (item["y_center"], item["x_min"]))

    lines: List[List[Dict[str, Any]]] = []
    for item in enriched:
        placed = False
        for line in lines:
            avg_y = sum(x["y_center"] for x in line) / len(line)
            avg_h = sum(x["height"] for x in line) / len(line)
            # Use proportional tolerance (min 4px instead of 10px) so dense 9-12px KK/table rows never squish together!
            tol = max(4.0, min(avg_h, item["height"]) * 0.52)
            if abs(item["y_center"] - avg_y) <= tol:
                line.append(item)
                placed = True
                break
        if not placed:
            lines.append([item])

    result = []
    for line in lines:
        line.sort(key=lambda x: x["x_min"])
        joined = " ".join(x["text"] for x in line if x["text"])
        result.append(
            {
                "text": joined,
                "items": line,
                "y_center": sum(x["y_center"] for x in line) / len(line),
            }
        )
    return result


def build_reading_order_text(blocks: List[Dict[str, Any]]) -> str:
    """Reconstruct natural line-by-line plain text with Indonesian spacing normalization."""
    lines = _normalize_lines(blocks)
    cleaned_lines = []
    for line in lines:
        txt = line["text"]
        if not txt:
            continue
        txt = normalize_spacing_text(txt)
        # Split glued uppercase words on Nama/header lines (e.g. AMBARLESTARI -> AMBAR LESTARI)
        is_name_line = bool(re.match(r"^Nama\s*:", txt, re.IGNORECASE))
        parts = [split_glued_word(p, prefer_names=is_name_line) for p in txt.split()]
        cleaned_lines.append(" ".join(parts))
    return "\n".join(cleaned_lines)


# ---------------------------------------------------------------------------
# KTP / Identitas Parser (supports single-column e-KTP & multi-column layouts)
# ---------------------------------------------------------------------------

_KTP_LABEL_SPECS: List[Tuple[str, str]] = [
    ("nik", r"\bNIK\b"),
    ("nama", r"\bNama\b"),
    ("tempat_tgl_lahir", r"\bT[ea]r?mpat\s*[/\\.,]?\s*T[gqil1][l1i]\.?\s*Lahir\b"),
    ("jenis_kelamin", r"\bJenis\s*Kelamin\b"),
    ("gol_darah", r"\bGol\.?\s*Darah\b"),
    ("alamat", r"\bAlamat\b"),
    ("rt_rw", r"\bRT\s*[/\\|l1]?\s*[RB]W\b"),
    ("kel_desa", r"\b(?:Ke[l1iV/\\.]+\s*[/\\.]?\s*Desa|Desa\s*[/\\.]?\s*Ke[l1i](?:urahan)?)\b"),
    ("kecamatan", r"\bKecamatan\b"),
    ("agama", r"\bAgama\b"),
    ("status_perkawinan", r"\bStat(?:us)?\s*(?:Perkawinan|Kawin)\b"),
    ("pekerjaan", r"\bPekerjaan\b"),
    ("kewarganegaraan", r"\bKewarganegaraan\b"),
    ("berlaku_hingga", r"\bBerlaku\s*Hingga\b"),
]

_KTP_STOP_REGEX = re.compile(
    r"\b(?:KEPALA\s+DINAS|CATATAN\s*SIPIL|TANDA\s+TANGAN|SIDIK\s+JARI|NIP\s*[0-9]|"
    r"(?:KOTA|KABUPATEN)\s+[A-Z\s]+,\s*\d{2}-\d{2}-\d{4})\b",
    re.IGNORECASE,
)


def _clean_ktp_value(field: str, raw: str) -> str | None:
    if field == "gol_darah":
        m = re.search(r"(AB|A|B|O|-)", (raw or "").upper())
        return m.group(1) if m else None

    val = re.sub(r"\s+", " ", raw).strip(" :-;.,")
    if not val:
        return None

    # Truncate footer / signature stamps that bleed onto the right column
    stop_m = _KTP_STOP_REGEX.search(val)
    if stop_m:
        val = val[: stop_m.start()].strip(" :-;.,")

    if not val:
        return None

    if field == "nik":
        digits = (
            val.replace(" ", "")
            .replace("O", "0")
            .replace("o", "0")
            .replace("I", "1")
            .replace("l", "1")
            .replace("S", "5")
            .replace("B", "8")
        )
        m = re.search(r"(\d{16})", digits)
        return m.group(1) if m else val

    if field == "jenis_kelamin":
        up = val.upper()
        if "LAKI" in up:
            return "LAKI-LAKI"
        if "PEREMPUAN" in up or "WANITA" in up:
            return "PEREMPUAN"
        return val

    if field == "gol_darah":
        m = re.search(r"\b(AB|A|B|O|-)\b", val.upper())
        return m.group(1) if m else val[:3]

    if field == "rt_rw":
        m = re.search(r"(\d{1,3}\s*/\s*\d{1,3})", val)
        return m.group(1).replace(" ", "") if m else val

    if field == "kewarganegaraan":
        m = re.search(r"\b(WNI|WNA)\b", val.upper())
        return m.group(1) if m else val

    if field == "status_perkawinan":
        up = val.upper()
        if "BELUM" in up:
            return "BELUM KAWIN"
        if "CERAI HIDUP" in up:
            return "CERAI HIDUP"
        if "CERAI MATI" in up:
            return "CERAI MATI"
        if "KAWIN" in up:
            return "KAWIN"
        return val

    if field == "pekerjaan":
        # Strip issuing date / city that sits under the photo on the right side of the same row
        val = re.sub(r"\b\d{2}[-/]\d{2}[-/]\d{4}\b", "", val)
        val = re.sub(r"\b(?:KOTA|KABUPATEN|KAB\.?)\s+[A-Z\s]+$", "", val, flags=re.IGNORECASE)
        val = re.sub(r"\s+", " ", val).strip(" :-;.,")
        return val or None

    if field == "berlaku_hingga":
        if "SEUMUR" in val.upper():
            return "SEUMUR HIDUP"
        m = re.search(r"\b(\d{2}-\d{2}-\d{4})\b", val)
        return m.group(1) if m else val

    return val


def parse_ktp(blocks: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Extract Indonesian KTP fields cleanly even when 2+ fields share the same line."""
    lines = [line["text"] for line in _normalize_lines(blocks)]
    raw_full = "\n".join(lines)
    # Rejoin hyphenated line breaks such as "LAKI-\nLAKI"
    normalized_text = re.sub(r"-\s*\n\s*", "-", raw_full)

    fields: Dict[str, str | None] = {
        "provinsi": None,
        "kabupaten_kota": None,
        "nik": None,
        "nama": None,
        "tempat_tgl_lahir": None,
        "jenis_kelamin": None,
        "gol_darah": None,
        "alamat": None,
        "rt_rw": None,
        "kel_desa": None,
        "kecamatan": None,
        "agama": None,
        "status_perkawinan": None,
        "pekerjaan": None,
        "kewarganegaraan": None,
        "berlaku_hingga": None,
    }

    # Header lines: Provinsi & Kabupaten/Kota (supports glued PROVINSIJAWA / KABUPATENKEDIRI)
    for line in lines[:5]:
        norm_line = normalize_spacing_text(line)
        if not fields["provinsi"]:
            m = re.search(r"PROVINSI\s+([A-Z\s]+)", norm_line, re.IGNORECASE)
            if m:
                fields["provinsi"] = m.group(1).strip()
        if not fields["kabupaten_kota"]:
            m = re.search(r"\b((?:KABUPATEN|KOTA)\s+[A-Z\s]+)", norm_line, re.IGNORECASE)
            if m:
                fields["kabupaten_kota"] = m.group(1).strip()

    # Combine all label patterns into a single ordered scan across the full text
    combined_pattern = "|".join(f"(?P<{name}>{pat})" for name, pat in _KTP_LABEL_SPECS)
    matches = list(re.finditer(combined_pattern, normalized_text, re.IGNORECASE))

    for idx, match in enumerate(matches):
        field_name = match.lastgroup
        if not field_name or fields.get(field_name):
            continue
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(normalized_text)
        segment = normalized_text[start:end]

        # For most fields, keep only content up to the end of the line unless wrapped
        seg_lines = [ln.strip() for ln in segment.splitlines() if ln.strip()]
        if field_name == "alamat":
            segment = " ".join(seg_lines[:2])
        elif field_name == "tempat_tgl_lahir" and len(seg_lines) >= 2 and re.search(r"\d{2}[-/]\d{2}[-/]\d{4}", seg_lines[1]):
            segment = f"{seg_lines[0]}, {seg_lines[1]}"
        else:
            segment = seg_lines[0] if seg_lines else ""

        cleaned = _clean_ktp_value(field_name, segment)
        if cleaned:
            fields[field_name] = cleaned

    # Fallback NIK scan anywhere in text
    if not fields["nik"]:
        nik_m = re.search(r"\b(\d{16})\b", normalized_text.replace(" ", ""))
        if nik_m:
            fields["nik"] = nik_m.group(1)

    # Fallback RT/RW scan (3-digit/3-digit like '007/002' even if OCR mangled 'RT/RW' to 'RT/BW')
    if not fields["rt_rw"]:
        rtrw_m = re.search(r"\b(\d{3}\s*/\s*\d{3})\b", normalized_text)
        if rtrw_m:
            fields["rt_rw"] = rtrw_m.group(1).replace(" ", "")

    # Fallback Jenis Kelamin scan (even if OCR mangled 'Jenis Kelamin' -> 'Jonis kolamin')
    if not fields["jenis_kelamin"]:
        jk_m = re.search(r"\b(LAKI[\s\-]*LAKI|PEREMPUAN)\b", normalized_text, re.IGNORECASE)
        if jk_m:
            fields["jenis_kelamin"] = "LAKI-LAKI" if "LAK" in jk_m.group(1).upper() else "PEREMPUAN"

    # Fallback Tempat/Tgl Lahir scan (even if OCR mangled 'Tempat/Tgl Lahir' -> 'Tomm nhr')
    if not fields["tempat_tgl_lahir"]:
        for ln in lines:
            if re.search(r"\b(?:BERLAKU|KELUAR|KOTA\s+|KABUPATEN)\b", ln, re.IGNORECASE):
                continue
            ttl_fb = re.search(r"([A-Z][A-Z\s\.]{2,22}),\s*(\d{2}[-/]\d{2}[-/]\d{4})\b", ln)
            if ttl_fb:
                fields["tempat_tgl_lahir"] = f"{ttl_fb.group(1).strip()}, {ttl_fb.group(2).strip()}"
                break

    fields = normalize_ktp_fields(fields)

    # Split tempat_tgl_lahir into separate tempat_lahir & tanggal_lahir
    tempat_lahir = None
    tanggal_lahir = None
    ttl = fields.get("tempat_tgl_lahir") or ""
    if ttl:
        ttl_m = re.search(r"^(.*?)[,\s]+(\d{2}[-/]\d{2}[-/]\d{4})$", ttl.strip())
        if ttl_m:
            tempat_lahir = ttl_m.group(1).strip(" ,:-")
            tanggal_lahir = ttl_m.group(2).strip()
        else:
            dt_m = re.search(r"(\d{2}[-/]\d{2}[-/]\d{4})", ttl)
            if dt_m:
                tanggal_lahir = dt_m.group(1)
                tempat_lahir = ttl[: dt_m.start()].strip(" ,:-") or None

    # Extract issuance date (footer date distinct from birth date)
    tanggal_penerbitan = None
    for dt_m in re.finditer(r"\b(\d{2}[-/]\d{2}[-/]\d{4})\b", normalized_text):
        cand = dt_m.group(1)
        if cand != tanggal_lahir and cand != fields.get("berlaku_hingga"):
            tanggal_penerbitan = cand

    ordered_fields = {
        "provinsi": fields.get("provinsi"),
        "kabupaten_kota": fields.get("kabupaten_kota"),
        "nik": fields.get("nik"),
        "nama": fields.get("nama"),
        "tempat_lahir": tempat_lahir,
        "tanggal_lahir": tanggal_lahir,
        "tempat_tgl_lahir": fields.get("tempat_tgl_lahir"),
        "jenis_kelamin": fields.get("jenis_kelamin"),
        "gol_darah": fields.get("gol_darah"),
        "alamat": fields.get("alamat"),
        "rt_rw": fields.get("rt_rw"),
        "kel_desa": fields.get("kel_desa"),
        "kecamatan": fields.get("kecamatan"),
        "agama": fields.get("agama"),
        "status_perkawinan": fields.get("status_perkawinan"),
        "pekerjaan": fields.get("pekerjaan"),
        "kewarganegaraan": fields.get("kewarganegaraan"),
        "berlaku_hingga": fields.get("berlaku_hingga"),
        "tanggal_penerbitan": tanggal_penerbitan,
    }

    return {
        "document_type": "ktp",
        "fields": ordered_fields,
        "detected_fields_count": sum(1 for v in ordered_fields.values() if v),
    }


# ---------------------------------------------------------------------------
# Invoice / Struk Parser
# ---------------------------------------------------------------------------


def parse_invoice(blocks: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Extract structured header fields and line items from diverse Indonesian/English invoices using 2D spatial layout + math check."""
    return parse_invoice_smart(blocks)


# ---------------------------------------------------------------------------
# Table Parser (adaptive column clustering)
# ---------------------------------------------------------------------------


def parse_table(blocks: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Reconstruct a tabular grid from OCR bounding boxes using adaptive column clustering."""
    lines = _normalize_lines(blocks)
    if not lines:
        return {"document_type": "table", "headers": [], "rows": [], "column_count": 0, "row_count": 0}

    all_items = [item for line in lines for item in line["items"]]
    avg_height = sum(i["height"] for i in all_items) / max(1, len(all_items))
    # Adaptive horizontal tolerance scales with document resolution / font size
    tolerance = max(30.0, avg_height * 1.8)

    all_x = sorted(item["x_min"] for item in all_items)
    col_anchors: List[float] = []
    for x in all_x:
        if not col_anchors or abs(x - col_anchors[-1]) > tolerance:
            col_anchors.append(x)
        else:
            col_anchors[-1] = (col_anchors[-1] + x) / 2.0

    num_cols = max(1, len(col_anchors))
    grid: List[List[str]] = []

    for line in lines:
        row = [""] * num_cols
        for item in line["items"]:
            best_col = min(
                range(num_cols), key=lambda idx: abs(item["x_min"] - col_anchors[idx])
            )
            if row[best_col]:
                row[best_col] += " " + item["text"]
            else:
                row[best_col] = item["text"]
        if any(cell.strip() for cell in row):
            grid.append([cell.strip() for cell in row])

    non_empty_cols = [c for c in range(num_cols) if any(row[c] for row in grid)]
    cleaned_grid = [[row[c] for c in non_empty_cols] for row in grid]

    headers = cleaned_grid[0] if cleaned_grid else []
    rows = cleaned_grid[1:] if len(cleaned_grid) > 1 else []

    return {
        "document_type": "table",
        "headers": headers,
        "rows": rows,
        "column_count": len(headers),
        "row_count": len(rows),
    }


# ---------------------------------------------------------------------------
# NPWP Parser (DJP 15-digit & 16-digit NIK/NPWP)
# ---------------------------------------------------------------------------


_NPWP_WATERMARK_RE = re.compile(
    r"(?:D[I1]?R[AEI1O][CKN]?T[O0]R[A4][TY]|O?REKTOR[A4][TY]|JENDER[A4]L|PAJ[A4][KX]|PAMUK|PAJAXDREK|KEMENTERIAN\s+KEUANGAN|REPUBLIK\s+INDONESIA)",
    re.IGNORECASE,
)


def is_npwp_watermark_noise(text: str) -> bool:
    """Detect repeating silver/gold micro-print background watermarks on Indonesian NPWP cards."""
    s = str(text or "").strip()
    if not s:
        return True
    # Header / repeating DJP background watermark lines
    hits = _NPWP_WATERMARK_RE.findall(s)
    if len(hits) >= 2:
        return True
    if len(hits) == 1:
        # Remove the matched watermark token and check if anything meaningful remains (e.g. not KPP PRATAMA)
        if re.search(r"\bKPP\b", s, re.IGNORECASE):
            return False
        rem = _NPWP_WATERMARK_RE.sub("", s)
        rem = re.sub(r"[^A-Za-z0-9]", "", rem)
        if len(rem) <= 6:
            return True
    # Tiny broken micro-print fragments like "PA       RAT", "AT ... JEM"
    compact = re.sub(r"\s+", " ", s)
    if re.fullmatch(r"(?:PA|AT|A|JEM|RAT|JEN|DI|REK|TOR|PAJ)[\sA-Z]{0,12}", compact, re.IGNORECASE) and len(re.sub(r"\s+", "", compact)) <= 7:
        return True
    return False


def parse_npwp(blocks: List[Dict[str, Any]]) -> Dict[str, Any]:
    raw_lines = [line["text"] for line in _normalize_lines(blocks)]
    lines = [ln for ln in raw_lines if not is_npwp_watermark_noise(ln)]
    full_text = "\n".join(lines)

    no_npwp = None
    m_npwp = re.search(r"(?<!\d)(\d{2}\.\d{3}\.\d{3}\.\d-\d{3}\.\d{3})(?!\d)", full_text)
    if m_npwp:
        no_npwp = m_npwp.group(1)

    nik_npwp16 = None
    m_nik16 = re.search(r"\b(\d{16})\b", full_text.replace(" ", ""))
    if m_nik16:
        nik_npwp16 = m_nik16.group(1)
    else:
        m_nik_grp = re.search(r"\b(\d{4}\s+\d{4}\s+\d{4}\s+\d{4})\b", full_text)
        if m_nik_grp:
            nik_npwp16 = re.sub(r"\s+", "", m_nik_grp.group(1))

    _addr_cue_re = re.compile(
        r"\b(?:JL\.?|JLN\.?|JALAN|KP\.?|KAMPUNG|KEL\.?|KEC\.?|KOMP|PERUM|DSN\.?|DUSUN|GG\.?|GANG|RT[\.\-\s]|RW[\.\-\s]|NO\.\s*\d|BLOK|KAB\.?|KOTA|JAKARTA|BANDUNG|SURABAYA|SEMARANG|MEDAN|BEKASI|DEPOK|TANGERANG|BOGOR)\b",
        re.IGNORECASE,
    )

    nama = None
    m_nama = re.search(r"(?:^|\n)\s*NAMA(?:\s*WAJIB\s*PAJAK)?\s*[:\-]\s*([^\n]+)", full_text, re.IGNORECASE)
    if m_nama:
        cand_n = m_nama.group(1).strip(" :-")
        if not is_npwp_watermark_noise(cand_n):
            nama = cand_n
    elif m_npwp:
        # Fallback: first clean non-watermark, non-NIK, non-address line right after NPWP number
        for idx, ln in enumerate(lines):
            if no_npwp and no_npwp in ln:
                for nxt in lines[idx + 1 : idx + 4]:
                    cand = nxt.strip()
                    if not cand or is_npwp_watermark_noise(cand):
                        continue
                    if re.search(r"\b(ALAMAT|KPP|TERDAFTAR|NIK|NPWP)\b", cand, re.IGNORECASE) or re.search(r"\d{15,16}", cand):
                        break
                    if _addr_cue_re.search(cand):
                        break
                    if ":" in cand:
                        cand = cand.split(":", 1)[1].strip()
                    cand = re.sub(r"^NAMA\s*[:\-]?\s*", "", cand, flags=re.IGNORECASE).strip()
                    if cand and len(cand) >= 3 and not is_npwp_watermark_noise(cand):
                        nama = cand
                        break
                break

    alamat = None
    m_alm = re.search(r"(?:^|\n)\s*ALAMAT\s*[:\-]\s*([^\n]+(?:\n(?!(?:KPP|TERDAFTAR|NPWP|NIK)\b)[^\n]+)?)", full_text, re.IGNORECASE)
    if m_alm:
        alamat = re.sub(r"\s+", " ", m_alm.group(1)).strip(" :-")
    else:
        addr_lines = []
        capturing_addr = False
        passed_nik_or_name = False
        for ln in lines:
            if is_npwp_watermark_noise(ln):
                continue
            if no_npwp and no_npwp in ln:
                continue
            if re.search(r"\bNIK\b|\d{16}", ln, re.IGNORECASE):
                passed_nik_or_name = True
                continue
            if nama and ln.strip().upper() == nama.strip().upper():
                passed_nik_or_name = True
                continue
            clean_ln = ln.split(":", 1)[1].strip() if re.match(r"^ALAMAT\s*:", ln, re.IGNORECASE) else ln.strip()
            if (
                re.search(r"\b(?:KPP|TERDAFTAR|TANGGA[LI]|NPWP)\b", ln, re.IGNORECASE)
                or re.fullmatch(r"\d{1,2}[\-/]\d{1,2}[\-/](?:19|20)\d{2}", clean_ln)
            ):
                if capturing_addr:
                    break
                continue
            if not capturing_addr:
                if _addr_cue_re.search(ln) or (passed_nik_or_name and len(clean_ln) >= 5):
                    capturing_addr = True
                    addr_lines.append(clean_ln)
            else:
                if len(addr_lines) >= 4:
                    break
                if clean_ln:
                    addr_lines.append(clean_ln)
        if addr_lines:
            alamat = ", ".join(addr_lines)

    kpp = None
    m_kpp = re.search(r"\b(KPP\s+(?:PRATAMA|MADYA|WAJIB|PMA|BUMN|BADAN|LTO)[A-Z0-9\s\-\.]*)", full_text, re.IGNORECASE)
    if not m_kpp:
        m_kpp = re.search(r"\b(KPP\s+[A-Z0-9\s\-\.]+)", full_text, re.IGNORECASE)
    if m_kpp:
        kpp = m_kpp.group(1).splitlines()[0].strip(" :-")

    tanggal_terdaftar = None
    m_tgl = re.search(
        r"(?:TERDAFTAR|TANGGA[LI]\s*TERDAFTAR)\s*[:\-]?\s*(\d{1,2}[\s/\-\.](?:[A-Za-z]+|\d{1,2})[\s/\-\.](?:19|20)\d{2})",
        full_text,
        re.IGNORECASE,
    )
    if m_tgl:
        tanggal_terdaftar = m_tgl.group(1).strip()

    status_wp = None
    if nama:
        if re.search(r"\b(PT\.?|CV\.?|UD\.?|FIRMA|YAYASAN|KOPERASI|PERUM|BANK|PERSERO)\b", nama, re.IGNORECASE):
            status_wp = "WAJIB PAJAK BADAN"
        else:
            status_wp = "ORANG PRIBADI"

    fields = {
        "no_npwp": no_npwp,
        "nik_npwp16": nik_npwp16,
        "nama_wajib_pajak": nama,
        "alamat": alamat,
        "kpp": kpp,
        "tanggal_terdaftar": tanggal_terdaftar,
        "status_wp": status_wp,
    }
    return {
        "document_type": "npwp",
        "fields": fields,
        "detected_fields_count": sum(1 for v in fields.values() if v),
    }


# ---------------------------------------------------------------------------
# Kartu Keluarga (KK) Parser
# ---------------------------------------------------------------------------


def parse_kk(blocks: List[Dict[str, Any]]) -> Dict[str, Any]:
    lines = [line["text"] for line in _normalize_lines(blocks)]
    full_text = "\n".join(lines)

    # --- 1. 2D Spatial Left/Right Column Header Extraction (immune to slight tilt & dense 10px KK rows!) ---
    spatial_vals: Dict[str, Optional[str]] = {}
    if blocks:
        pts = []
        for b in blocks:
            box = b.get("box")
            txt = str(b.get("text") or "").strip()
            if not box or not txt:
                continue
            xs = [float(p[0]) for p in box]
            ys = [float(p[1]) for p in box]
            pts.append(
                {
                    "text": txt,
                    "x1": min(xs),
                    "x2": max(xs),
                    "y1": min(ys),
                    "y2": max(ys),
                    "xc": (min(xs) + max(xs)) / 2.0,
                    "yc": (min(ys) + max(ys)) / 2.0,
                    "h": max(4.0, max(ys) - min(ys)),
                }
            )
        if pts:
            page_w = max(p["x2"] for p in pts)
            page_h = max(p["y2"] for p in pts)
            # KK header lives in top ~34% of page, split cleanly into Left (<52% width) and Right (>=52% width)
            left_hdr = [p for p in pts if p["yc"] <= page_h * 0.34 and p["xc"] < page_w * 0.52]
            right_hdr = [p for p in pts if p["yc"] <= page_h * 0.34 and p["xc"] >= page_w * 0.52]

            kk_lbl_specs = [
                ("nama_kepala_keluarga", re.compile(r"(?:Nama\s*Kepala(?:\s*Keluarga)?|Kepala\s*Keluarga)", re.IGNORECASE)),
                ("alamat", re.compile(r"^(?:Alamat|Aama[lt]|Alarnat|Almat)\b", re.IGNORECASE)),
                ("rt_rw", re.compile(r"^(?:RT\s*[/\\|]?\s*[RB]W)\b", re.IGNORECASE)),
                ("kode_pos", re.compile(r"^(?:Kode\s*Pos|KodePos)\b", re.IGNORECASE)),
                ("desa_kelurahan", re.compile(r"(?:Desa\s*[/\\]?\s*[A-Za-z]+|Kelurahan(?:\s*/\s*Desa)?)", re.IGNORECASE)),
                ("kecamatan", re.compile(r"^(?:Kecamatan|Ke[ac]a?t[an]*)\b", re.IGNORECASE)),
                ("kabupaten_kota", re.compile(r"(?:Kabupat[eo]n(?:\s*/\s*Kot[a-z])?|Kab\.?\s*/\s*Kot[a-z])", re.IGNORECASE)),
                ("provinsi", re.compile(r"^(?:Provin[sc]i|Provin[a-z]{1,4})\b", re.IGNORECASE)),
            ]

            for col_blocks in (left_hdr, right_hdr):
                for fname, lre in kk_lbl_specs:
                    if spatial_vals.get(fname):
                        continue
                    for lb in col_blocks:
                        m = lre.search(lb["text"])
                        if not m:
                            continue
                        # A) Inline value after label on the same block
                        after = lb["text"][m.end():].strip(" :|-")
                        if after and len(after) >= 2:
                            spatial_vals[fname] = after
                            break
                        # B) Nearest right neighbor on the same row inside the SAME column
                        row_tol = max(6.0, lb["h"] * 0.85)
                        rights = [
                            rb
                            for rb in col_blocks
                            if rb is not lb
                            and abs(rb["yc"] - lb["yc"]) <= row_tol
                            and rb["x1"] >= lb["x2"] - 6.0
                            and not any(other_re.match(rb["text"]) for _, other_re in kk_lbl_specs)
                        ]
                        # Sort by vertical alignment first so tilted adjacent rows never mix into the same field!
                        rights.sort(key=lambda r: (abs(r["yc"] - lb["yc"]), r["x1"]))
                        if rights:
                            # For rt_rw, skip stray ':' / '1' noise and pick token containing '/'
                            if fname == "rt_rw":
                                rt_tok = next((r["text"] for r in rights if "/" in r["text"]), "")
                                val = rt_tok.strip(" :|-")
                            else:
                                val = rights[0]["text"].strip(" :|-")
                            if val:
                                spatial_vals[fname] = val
                                break

    def _grab(pattern: str) -> str | None:
        m = re.search(pattern, full_text, re.IGNORECASE)
        if not m:
            return None
        val = m.group(1).splitlines()[0].strip(" :-|")
        # Stop if another right-column KK header label appears on the same line (with OR without ':')
        val = re.split(
            r"\b(?:Desa\s*/\s*K[eo][a-z]+|Kelurahan\s*/\s*Desa|Kecamatan|Keatn|Kabupaten\s*/\s*Kota|Kode\s*Pos|Provin[a-z]+|RT\s*/\s*[RB]W)\b\s*[:\-]?",
            val,
            maxsplit=1,
            flags=re.IGNORECASE,
        )[0].strip(" :-|")
        return val or None

    no_kk = None
    m_kk = re.search(r"(?:No\.?\s*(?:KK)?|KARTU\s*KELUARGA)[^\d]{0,20}(\d{16})", full_text, re.IGNORECASE)
    if m_kk:
        no_kk = m_kk.group(1)
    else:
        all16 = re.findall(r"\b(\d{16})\b", full_text.replace(" ", ""))
        if all16:
            no_kk = all16[0]

    nama_kepala = spatial_vals.get("nama_kepala_keluarga") or _grab(r"Nama\s*Kepala\s*Keluarga\s*[:\-]?\s*([^\n]+)")
    alamat = spatial_vals.get("alamat") or _grab(r"\b(?:Alamat|Aamat|Alarnat)\s*[:\-]?\s*([^\n]+)")
    rt_rw = spatial_vals.get("rt_rw") or _grab(r"RT\s*/\s*[RB]W\s*[:\-]?\s*[^\d\n]{0,4}(\d{1,3}\s*/\s*\d{1,3})")
    if rt_rw:
        m_rt = re.search(r"(\d{1,3}\s*/\s*\d{1,3})", rt_rw)
        rt_rw = m_rt.group(1).replace(" ", "") if m_rt else rt_rw.replace(" ", "")
    else:
        m_rtrw = re.search(r"\b(\d{3}\s*/\s*\d{3})\b", full_text)
        if m_rtrw:
            rt_rw = m_rtrw.group(1).replace(" ", "")
    kode_pos_raw = spatial_vals.get("kode_pos") or _grab(r"Kode\s*Pos\s*[:\-]?\s*(\d{5})")
    kode_pos = None
    if kode_pos_raw:
        m_kp = re.search(r"\b(\d{5})\b", kode_pos_raw)
        kode_pos = m_kp.group(1) if m_kp else kode_pos_raw
    desa_kel = spatial_vals.get("desa_kelurahan") or _grab(r"(?:Desa\s*/\s*K[eo][a-z]+|Kelurahan\s*/\s*Desa)\s*[:\-]?\s*([^\n]+)")
    kecamatan = spatial_vals.get("kecamatan") or _grab(r"\b(?:Kecamatan|Keatn)\s*[:\-]?\s*([^\n]+)")
    kab_kota = spatial_vals.get("kabupaten_kota") or _grab(r"(?:Kabupaten\s*/\s*Kota)\s*[:\-]?\s*([^\n]+)")
    provinsi = spatial_vals.get("provinsi") or _grab(r"\b(?:Provin[sc]i|Provinal)\s*[:\-]?\s*([^\n]+)")
    if provinsi:
        provinsi = " ".join(split_glued_word(w) for w in provinsi.split())
    tgl_keluar = _grab(
        r"(?:Dikeluarkan\s*T[ae]ng[gu][ae]l|Tanggal\s*Dikeluarkan)\s*[:\-]?\s*(\d{1,2}[\s/\-\.](?:[A-Za-z]+|\d{1,2})[\s/\-\.](?:19|20)\d{2})"
    )

    # Extract member NIKs (all unique 16-digit numbers excluding no_kk and NIP lines)
    member_niks: List[str] = []
    for ln in lines:
        if re.search(r"\bNIP\b", ln, re.IGNORECASE):
            continue
        for nik in re.findall(r"(?<!\d)(\d{16})(?!\d)", ln):
            if nik != no_kk and nik not in member_niks:
                member_niks.append(nik)

    # Extract member names & structured member table rows (line_items) from rows containing a member NIK
    member_names: List[str] = []
    member_rows: List[Dict[str, Any]] = []
    seen_niks = set()
    for ln in lines:
        for nik in member_niks:
            if nik in ln and nik not in seen_niks:
                seen_niks.add(nik)
                parts_nik = ln.split(nik, 1)
                before = re.sub(r"^\d+[\.\)\s]+", "", parts_nik[0].strip()).strip(" :-|")
                after = parts_nik[1].strip() if len(parts_nik) > 1 else ""
                if before and len(before) >= 3 and before not in member_names:
                    member_names.append(before)
                jk = ""
                m_jk = re.search(r"\b(LAKI[\s\-]*LAKI|PEREMPUAN)\b", after, re.IGNORECASE)
                if m_jk:
                    jk = "LAKI-LAKI" if m_jk.group(1).upper().startswith("L") else "PEREMPUAN"
                tgl_lhr = ""
                m_dob = re.search(r"\b(\d{2}[\-/]\d{2}[\-/]\d{4})\b", after)
                if m_dob:
                    tgl_lhr = m_dob.group(1)
                agama = ""
                m_ag = re.search(r"\b(ISLAM|KRISTEN|KATOLIK|HINDU|BUDDHA|KONGHUCU)\b", after, re.IGNORECASE)
                if m_ag:
                    agama = m_ag.group(1).upper()
                tmp_lhr = ""
                if m_jk and m_dob:
                    mid = after[m_jk.end():m_dob.start()].strip(" :-|,")
                    tmp_lhr = re.sub(r"\s+", " ", mid)
                pekerjaan = ""
                if m_ag:
                    tail = after[m_ag.end():].strip(" :-|,")
                    pekerjaan = re.sub(r"\s+", " ", tail)[:60]
                member_rows.append(
                    {
                        "no": str(len(member_rows) + 1),
                        "nama": before or "",
                        "nik": nik,
                        "jenis_kelamin": jk,
                        "tempat_lahir": tmp_lhr,
                        "tanggal_lahir": tgl_lhr,
                        "agama": agama,
                        "pekerjaan": pekerjaan,
                    }
                )

    # On Indonesian KK, Row #1 of the family table is always the Kepala Keluarga
    if not nama_kepala and member_names:
        nama_kepala = member_names[0]

    kadis = None
    for idx, ln in enumerate(lines):
        if re.search(r"KEPALA\s*DINAS", ln, re.IGNORECASE):
            for nxt in lines[idx + 1: min(idx + 5, len(lines))]:
                clean = nxt.strip()
                if clean and not re.search(r"\b(NIP|KEPENDUDUKAN|CATATAN|SIPIL|TANDA)\b", clean, re.IGNORECASE):
                    kadis = clean
                    break
            break

    fields = {
        "no_kk": no_kk,
        "nama_kepala_keluarga": nama_kepala,
        "alamat": alamat,
        "rt_rw": rt_rw,
        "kode_pos": kode_pos,
        "desa_kelurahan": desa_kel,
        "kecamatan": kecamatan,
        "kabupaten_kota": kab_kota,
        "provinsi": provinsi,
        "tanggal_dikeluarkan": tgl_keluar,
        "jumlah_anggota": str(len(member_niks)) if member_niks else None,
        "daftar_nik_anggota": ", ".join(member_niks) if member_niks else None,
        "daftar_nama_anggota": ", ".join(member_names) if member_names else None,
        "kepala_dinas_dukcapil": kadis,
    }
    return {
        "document_type": "kk",
        "fields": fields,
        "line_items": member_rows,
        "detected_fields_count": sum(1 for v in fields.values() if v),
    }


# ---------------------------------------------------------------------------
# Paspor Parser (Visual Bio Page + ICAO TD3 MRZ Decoder)
# ---------------------------------------------------------------------------


def _format_mrz_date(yymmdd: str, is_expiry: bool = False) -> str | None:
    if not re.fullmatch(r"\d{6}", yymmdd or ""):
        return None
    yy = int(yymmdd[0:2])
    mm = yymmdd[2:4]
    dd = yymmdd[4:6]
    year = (2000 + yy) if (is_expiry or yy <= 30) else (1900 + yy)
    return f"{dd}-{mm}-{year}"


def parse_paspor(blocks: List[Dict[str, Any]]) -> Dict[str, Any]:
    lines = [line["text"] for line in _normalize_lines(blocks)]
    full_text = "\n".join(lines)

    # Detect MRZ TD3 lines (2 lines of ~44 uppercase alphanumeric + '<')
    mrz_line_1 = None
    mrz_line_2 = None
    mrz_candidates = [
        re.sub(r"\s+", "", ln).upper()
        for ln in lines
        if ln.count("<") >= 4 and len(re.sub(r"\s+", "", ln)) >= 30
    ]
    for cand in mrz_candidates:
        if cand.startswith("P<") and not mrz_line_1:
            mrz_line_1 = cand
        elif mrz_line_1 and not mrz_line_2:
            mrz_line_2 = cand

    jenis_paspor = "P" if mrz_line_1 and mrz_line_1.startswith("P") else None
    kode_negara = None
    no_paspor = None
    nama_lengkap = None
    kewarganegaraan = None
    tanggal_lahir = None
    tempat_lahir = None
    jenis_kelamin = None
    tanggal_pengeluaran = None
    tanggal_habis_berlaku = None
    no_reg = None
    kantor_imigrasi = None

    # Decode MRZ Line 1: P<IDNSURNAME<<GIVEN<NAMES<<<<<
    if mrz_line_1 and len(mrz_line_1) >= 10:
        kode_negara = mrz_line_1[2:5].replace("<", "") or None
        raw_name = mrz_line_1[5:].strip("<")
        parts = [p.replace("<", " ").strip() for p in raw_name.split("<<") if p.strip("<")]
        if len(parts) >= 2:
            nama_lengkap = f"{parts[1]} {parts[0]}".strip()
        elif parts:
            nama_lengkap = parts[0]

    # Decode MRZ Line 2: <passportNo:9><chk:1><nat:3><dob:6><chk:1><sex:1><exp:6>
    if mrz_line_2 and len(mrz_line_2) >= 27:
        no_paspor = mrz_line_2[0:9].replace("<", "") or None
        nat_code = mrz_line_2[10:13].replace("<", "")
        if nat_code:
            kewarganegaraan = "INDONESIA" if nat_code == "IDN" else nat_code
        tanggal_lahir = _format_mrz_date(mrz_line_2[13:19], is_expiry=False)
        sex_ch = mrz_line_2[20:21]
        if sex_ch == "M":
            jenis_kelamin = "LAKI-LAKI (M)"
        elif sex_ch == "F":
            jenis_kelamin = "PEREMPUAN (F)"
        tanggal_habis_berlaku = _format_mrz_date(mrz_line_2[21:27], is_expiry=True)

    # Visual label extraction (fills missing or enriches MRZ fields)
    def _vgrab(pat: str) -> str | None:
        m = re.search(pat, full_text, re.IGNORECASE)
        return m.group(1).splitlines()[0].strip(" :-") if m else None

    if not jenis_paspor:
        jenis_paspor = _vgrab(r"(?:JENIS\s*/\s*TYPE|TYPE)\s*[:\-]?\s*([A-Z])")
    if not kode_negara:
        kode_negara = _vgrab(r"(?:KODE\s*NEGARA|COUNTRY\s*CODE)\s*[:\-]?\s*([A-Z]{3})")
    if not no_paspor:
        no_paspor = _vgrab(r"(?:NO\.?\s*PASPOR|PASSPORT\s*NO\.?)\s*[:\-]?\s*([A-Z]{1,2}\s*\d{6,8})")
        if no_paspor:
            no_paspor = no_paspor.replace(" ", "")
    if not nama_lengkap:
        nama_lengkap = _vgrab(r"(?:NAMA\s*LENGKAP|FULL\s*NAME)\s*[:\-]?\s*([^\n]+)")
    if not kewarganegaraan:
        kewarganegaraan = _vgrab(r"(?:KEWARGANEGARAAN|NATIONALITY)\s*[:\-]?\s*([A-Z\s]+)")
    if not tempat_lahir:
        tempat_lahir = _vgrab(r"(?:TEMPAT\s*LAHIR|PLACE\s*OF\s*BIRTH)\s*[:\-]?\s*([^\n]+)")
    if not tanggal_lahir:
        tanggal_lahir = _vgrab(r"(?:TGL\.?\s*LAHIR|DATE\s*OF\s*BIRTH)\s*[:\-]?\s*([0-9A-Za-z\s/\-\.]{6,20})")
    if not jenis_kelamin:
        jk = _vgrab(r"(?:KELAMIN|SEX)\s*[:\-]?\s*([A-Za-z/\-]+)")
        if jk:
            jenis_kelamin = jk
    tanggal_pengeluaran = _vgrab(
        r"(?:TGL\.?\s*PENGELUARAN|DATE\s*OF\s*ISSUE)\s*[:\-]?\s*(\d{1,2}[\s/\-\.](?:[A-Za-z]+|\d{1,2})[\s/\-\.](?:19|20)\d{2})"
    )
    if not tanggal_habis_berlaku:
        tanggal_habis_berlaku = _vgrab(
            r"(?:TGL\.?\s*HABIS\s*BERLAKU|DATE\s*OF\s*EXPIRY)\s*[:\-]?\s*(\d{1,2}[\s/\-\.](?:[A-Za-z]+|\d{1,2})[\s/\-\.](?:19|20)\d{2})"
        )
    no_reg = _vgrab(r"(?:NO\.?\s*REG\.?|REG\.?\s*NO\.?)\s*[:\-]?\s*([A-Z0-9\-\/]+)")
    kantor_imigrasi = _vgrab(r"(?:KANTOR\s*YANG\s*MENGELUARKAN|ISSUING\s*OFFICE)\s*[:\-]?\s*([^\n]+)")
    if not kantor_imigrasi:
        m_im = re.search(r"\b(KANTOR\s*IMIGRASI[^\n]*|KANIM[^\n]*)", full_text, re.IGNORECASE)
        if m_im:
            kantor_imigrasi = m_im.group(1).strip()

    fields = {
        "jenis_paspor": jenis_paspor,
        "kode_negara": kode_negara,
        "no_paspor": no_paspor,
        "nama_lengkap": nama_lengkap,
        "kewarganegaraan": kewarganegaraan,
        "tanggal_lahir": tanggal_lahir,
        "tempat_lahir": tempat_lahir,
        "jenis_kelamin": jenis_kelamin,
        "tanggal_pengeluaran": tanggal_pengeluaran,
        "tanggal_habis_berlaku": tanggal_habis_berlaku,
        "no_reg": no_reg,
        "kantor_imigrasi": kantor_imigrasi,
        "mrz_line_1": mrz_line_1,
        "mrz_line_2": mrz_line_2,
    }
    return {
        "document_type": "paspor",
        "fields": fields,
        "detected_fields_count": sum(1 for v in fields.values() if v),
    }


# ---------------------------------------------------------------------------
# Kwitansi / Tanda Terima Pembayaran Parser
# ---------------------------------------------------------------------------


def parse_kwitansi(blocks: List[Dict[str, Any]]) -> Dict[str, Any]:
    lines = [line["text"] for line in _normalize_lines(blocks)]
    full_text = "\n".join(lines)

    def _kgrab(pat: str) -> str | None:
        m = re.search(pat, full_text, re.IGNORECASE)
        return m.group(1).splitlines()[0].strip(" :-") if m else None

    no_kwitansi = _kgrab(r"(?:No\.?\s*(?:Kwitansi|Kuitansi)?|Nomor)\s*[:#\-]\s*([A-Z0-9][A-Z0-9\-\/\.]+)")
    telah_terima = _kgrab(r"(?:Telah\s*Terima\s*Dari|Sudah\s*Terima\s*Dari|Diterima\s*Dari)\s*[:\-]\s*([^\n]+)")
    terbilang = None
    for idx, ln in enumerate(lines):
        m_tb = re.search(r"(?:Uang\s*Sejumlah|Banyaknya\s*Uang|Terbilang)\s*[:\-]\s*(.+)", ln, re.IGNORECASE)
        if m_tb:
            tb_val = m_tb.group(1).strip(" :-")
            # Support 2-line terbilang when line 1 doesn't finish with RUPIAH
            if "rupiah" not in tb_val.lower() and idx + 1 < len(lines):
                nxt = lines[idx + 1].strip()
                if nxt and not re.search(r"^(?:Untuk\s*Pembayaran|Guna\s*Pembayaran|Jumlah|Rp\.?)", nxt, re.IGNORECASE):
                    tb_val = f"{tb_val} {nxt}".strip()
            terbilang = tb_val
            break
    untuk_pembayaran = _kgrab(r"(?:Untuk\s*Pembayaran|Guna\s*Pembayaran|Keterangan)\s*[:\-]\s*([^\n]+)")

    nominal = None
    money_m = re.search(
        r"(?:Jumlah\s*Rp\.?|Rp\.?|IDR|Jumlah)\s*[:\-]?\s*(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{2})?)",
        full_text,
        re.IGNORECASE,
    )
    if money_m:
        nominal = money_m.group(1)

    mata_uang = "USD" if ("USD" in full_text.upper() or "$" in full_text) else "IDR"

    kota_tempat = None
    tanggal = None
    m_ktgl = re.search(
        r"\b([A-Za-z\.\s]{3,28}),\s*(\d{1,2}[\s/\-\.](?:[A-Za-z]+|\d{1,2})[\s/\-\.](?:19|20)\d{2})\b",
        full_text,
    )
    if m_ktgl:
        kota_tempat = m_ktgl.group(1).strip()
        tanggal = m_ktgl.group(2).strip()
    else:
        tanggal = _kgrab(
            r"(?:Tanggal|Tgl\.?)\s*[:\-]\s*(\d{1,2}[\s/\-\.](?:[A-Za-z]+|\d{1,2})[\s/\-\.](?:19|20)\d{2})"
        )

    metode = None
    low_all = full_text.lower()
    if "transfer" in low_all or "bca" in low_all or "mandiri" in low_all or "bni" in low_all or "bri" in low_all:
        metode = "Transfer Bank"
    elif "giro" in low_all:
        metode = "Giro"
    elif "cek" in low_all:
        metode = "Cek"
    elif "tunai" in low_all or "cash" in low_all:
        metode = "Tunai"

    penerima = _kgrab(r"(?:Penerima|Yang\s*Menerima)\s*[:\-]\s*([^\n]+)")
    if not penerima:
        for idx, ln in enumerate(lines):
            if re.search(r"\b(?:Penerima|Yang\s*Menerima|Hormat\s*Kami)\b", ln, re.IGNORECASE):
                for nxt in lines[idx + 1: min(idx + 4, len(lines))]:
                    clean = nxt.strip(" ()")
                    if clean and len(clean) >= 3 and not re.search(r"\b(Rp|Materai|Kwitansi)\b", clean, re.IGNORECASE):
                        penerima = clean
                        break
                break
    if not penerima:
        # Fallback: signer name directly above title like "Finance Dept. Head" / "Manager" / "Direktur"
        for idx, ln in enumerate(lines):
            if re.search(r"\b(?:Finance\s*Dept|Manager|Direktur|Head|Supervisor|Kasir)\b", ln, re.IGNORECASE) and idx > 0:
                prev = lines[idx - 1].strip(" ()")
                if prev and len(prev) >= 3 and not re.search(r"\b(Rp|Materai|Meterai|Kwitansi|Jakarta|10000)\b", prev, re.IGNORECASE) and not re.search(r"\d{4,}", prev):
                    penerima = prev
                    break

    fields = {
        "no_kwitansi": no_kwitansi,
        "tanggal": tanggal,
        "kota_tempat": kota_tempat,
        "telah_terima_dari": telah_terima,
        "uang_sejumlah_terbilang": terbilang,
        "nominal": nominal,
        "mata_uang": mata_uang,
        "untuk_pembayaran": untuk_pembayaran,
        "penerima": penerima,
        "metode_pembayaran": metode,
    }
    return {
        "document_type": "kwitansi",
        "fields": fields,
        "detected_fields_count": sum(1 for v in fields.values() if v),
    }


# ---------------------------------------------------------------------------
# Faktur Pajak (e-Faktur DJP) Parser
# ---------------------------------------------------------------------------


def parse_faktur_pajak(blocks: List[Dict[str, Any]]) -> Dict[str, Any]:
    lines = [line["text"] for line in _normalize_lines(blocks)]
    full_text = "\n".join(lines)

    kode_seri = None
    m_seri = re.search(r"\b(\d{3}\.\d{3}-\d{2}\.\d{8})\b", full_text)
    if m_seri:
        kode_seri = m_seri.group(1)
    else:
        # Coretax DJP 2025/2026 uses 17-digit continuous NSFP (e.g. 04002500012345678)
        m_coretax = re.search(
            r"Kode\s*dan\s*Nomor\s*Seri\s*Faktur\s*Pajak\s*[:\-]?\s*([0-9][0-9\.\-]{12,22})",
            full_text,
            re.IGNORECASE,
        )
        if m_coretax:
            kode_seri = m_coretax.group(1).strip()
        else:
            m_ct17 = re.search(r"\b(0[1-9]00\d{13})\b", full_text)
            if m_ct17:
                kode_seri = m_ct17.group(1)

    # Split into PKP Penjual section vs Pembeli BKP section so identical labels (Nama/Alamat/NPWP) stay cleanly separated
    pkp_start = re.search(r"Pengusaha\s*Kena\s*Pajak", full_text, re.IGNORECASE)
    buyer_start = re.search(r"Pembeli\s*Barang\s*Kena\s*Pajak|Penerima\s*Jasa\s*Kena\s*Pajak", full_text, re.IGNORECASE)
    table_start = re.search(r"No\.?\s+Nama\s*Barang\s*Kena\s*Pajak|Harga\s*Jual\s*/\s*Penggantian", full_text, re.IGNORECASE)

    pkp_block = ""
    buyer_block = ""
    if pkp_start:
        end_pkp = buyer_start.start() if (buyer_start and buyer_start.start() > pkp_start.end()) else len(full_text)
        pkp_block = full_text[pkp_start.end():end_pkp]
    if buyer_start:
        end_buyer = table_start.start() if (table_start and table_start.start() > buyer_start.end()) else len(full_text)
        buyer_block = full_text[buyer_start.end():end_buyer]

    def _sec_grab(block: str, label: str, multiline_until: str | None = None) -> str | None:
        if multiline_until:
            m = re.search(
                rf"(?:^|\n)\s*{label}\s*[:\-]\s*([\s\S]+?)(?=\n\s*{multiline_until}\s*[:\-]|$)",
                block,
                re.IGNORECASE,
            )
            return re.sub(r"\s+", " ", m.group(1)).strip(" :-") if m else None
        m = re.search(rf"(?:^|\n)\s*{label}\s*[:\-]\s*([^\n]+)", block, re.IGNORECASE)
        return m.group(1).strip(" :-") if m else None

    nama_pkp = _sec_grab(pkp_block, "Nama")
    alamat_pkp = _sec_grab(pkp_block, "Alamat", multiline_until="NPWP")
    npwp_pkp = _sec_grab(pkp_block, "NPWP")

    nama_pembeli = _sec_grab(buyer_block, "Nama")
    alamat_pembeli = _sec_grab(buyer_block, "Alamat", multiline_until="NPWP")
    npwp_pembeli = _sec_grab(buyer_block, "NPWP")

    # Fallback NPWP ordering (supports legacy 15-digit dotted NPWP AND Coretax 16-digit NPWP/NIK)
    all_npwps = re.findall(r"\b(\d{2}\.\d{3}\.\d{3}\.\d-\d{3}\.\d{3}|\d{16})\b", full_text)
    if not npwp_pkp and len(all_npwps) >= 1:
        npwp_pkp = all_npwps[0]
    if not npwp_pembeli and len(all_npwps) >= 2:
        npwp_pembeli = all_npwps[1]

    money_pat = r"(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{2})?|\d+[.,]\d{2})"

    def _amt_by_label(label_pat: str) -> str | None:
        for ln in lines:
            if re.search(label_pat, ln, re.IGNORECASE):
                amts = re.findall(money_pat, ln)
                if amts:
                    return amts[-1]
        return None

    harga_jual = _amt_by_label(r"Harga\s*Jual\s*/\s*Penggantian(?!.*Kode)")
    potongan = _amt_by_label(r"Dikurangi\s*Potongan\s*Harga")
    uang_muka = _amt_by_label(r"Dikurangi\s*Uang\s*Muka")
    dpp = _amt_by_label(r"^(?!\s*(?:Jumlah\s*)?PPN).*(?:Dasar\s*Pengenaan\s*Pajak|DPP\s*Nilai\s*Lain)")
    total_ppn = _amt_by_label(r"(?:Total|Jumlah)\s*PPN(?!BM)|PPN\s*(?:=|\s)\s*1[12]%")
    total_ppnbm = _amt_by_label(r"(?:Total|Jumlah)\s*PPnBM")

    tanggal_faktur = None
    m_tf = re.search(
        r"\b[A-Z\.\s]{3,32},\s*(\d{1,2}\s+(?:Januari|Februari|Maret|April|Mei|Juni|Juli|Agustus|September|Oktober|November|Desember)\s+(?:19|20)\d{2})\b",
        full_text,
        re.IGNORECASE,
    )
    if m_tf:
        tanggal_faktur = m_tf.group(1).strip()

    referensi = None
    m_ref = re.search(r"Referensi\s*[:\-]\s*([^\n\)]+)", full_text, re.IGNORECASE)
    if m_ref:
        referensi = m_ref.group(1).strip(" :-")
    else:
        m_ref2 = re.search(r"\b(FP\d{6,}|REF[\-\w]{4,})\b", full_text)
        if m_ref2:
            referensi = m_ref2.group(1).strip()

    penandatangan = None
    if m_tf:
        after_date = full_text[m_tf.end():]
        for ln in after_date.splitlines():
            clean = ln.strip()
            if clean and not re.search(r"(?:Pemberitahuan|Referensi|ditandatangani|elektronik|DJP|SESUAI)", clean, re.IGNORECASE):
                penandatangan = clean
                break

    fields = {
        "kode_nomor_seri": kode_seri,
        "tanggal_faktur": tanggal_faktur,
        "nama_pkp_penjual": nama_pkp,
        "alamat_pkp_penjual": alamat_pkp,
        "npwp_pkp_penjual": npwp_pkp,
        "nama_pembeli": nama_pembeli,
        "alamat_pembeli": alamat_pembeli,
        "npwp_pembeli": npwp_pembeli,
        "harga_jual_penggantian": harga_jual,
        "dikurangi_potongan_harga": potongan,
        "dikurangi_uang_muka": uang_muka,
        "dasar_pengenaan_pajak": dpp,
        "total_ppn": total_ppn,
        "total_ppnbm": total_ppnbm,
        "referensi": referensi,
        "penandatangan": penandatangan,
    }
    return {
        "document_type": "faktur_pajak",
        "fields": fields,
        "detected_fields_count": sum(1 for v in fields.values() if v),
    }


# ---------------------------------------------------------------------------
# STNK & Pajak Kendaraan (SKPD) Parser
# ---------------------------------------------------------------------------


def parse_stnk(blocks: List[Dict[str, Any]]) -> Dict[str, Any]:
    lines = [line["text"] for line in _normalize_lines(blocks)]
    full_text = "\n".join(lines)

    def _sgrab(pat: str) -> str | None:
        m = re.search(pat, full_text, re.IGNORECASE)
        if not m:
            return None
        val = m.group(1).splitlines()[0].strip(" :-")
        # Stop at right-column STNK labels on the same visual line
        val = re.split(
            r"\b(?:WARNA|BAHAN\s*BAKAR|WARNA\s*TNKB|TAHUN\s*REGISTRASI|NOMOR\s*BPKB|KODE\s*LOKASI|BERLAKU\s*SAMPAI|PERPANJANGAN)\b",
            val,
            maxsplit=1,
            flags=re.IGNORECASE,
        )[0].strip(" :-")
        return val or None

    no_registrasi = _sgrab(r"(?:NOMOR\s*REGISTRASI|NOMOR\s*POLISI|NO\.?\s*POL)\s*[:\-]?\s*([A-Z]{1,2}\s*\d{1,4}\s*[A-Z]{0,3})")
    if not no_registrasi:
        m_plat = re.search(r"\b([A-Z]{1,2}\s+\d{3,4}\s+[A-Z]{1,3})\b", full_text)
        if m_plat:
            no_registrasi = m_plat.group(1).strip()

    nama_pemilik = _sgrab(r"NAMA\s*PEMILIK\s*[:\-]?\s*([^\n]+)")
    alamat = _sgrab(r"ALAMAT\s*[:\-]?\s*([^\n]+)")
    merk = _sgrab(r"\bMERK\s*[:\-]?\s*([^\n]+)")
    tipe = _sgrab(r"\bTYPE\s*[:\-]?\s*([^\n]+)")
    jenis = _sgrab(r"\bJENIS\s*[:\-]?\s*([^\n]+)")
    model = _sgrab(r"\bMODEL\s*[:\-]?\s*([^\n]+)")
    tahun_pembuatan = _sgrab(r"TAHUN\s*PEMBUATAN\s*[:\-]?\s*(\d{4})")
    isi_silinder = _sgrab(r"ISI\s*SILINDER\s*[:\-]?\s*(\d{3,5})")
    nomor_rangka = _sgrab(r"(?:NOMOR\s*RANGKA(?:/NIK/VIN)?|NO\.?\s*RANGKA)\s*[:\-]?\s*([A-Z0-9]{8,20})")
    if not nomor_rangka:
        # Standard 17-char Indonesian/ISO vehicle VIN (e.g. MHF..., MH1..., MK2...)
        m_vin = re.search(r"\b(M[A-Z0-9]{16})\b", full_text)
        if m_vin:
            nomor_rangka = m_vin.group(1)
    nomor_mesin = _sgrab(r"(?:NOMOR\s*MESIN|NO\.?\s*MESIN)\s*[:\-]?\s*([A-Z0-9\-]{5,20})")
    warna = _sgrab(r"\bWARNA(?!\s*TNKB)\s*[:\-]?\s*([^\n]+)")
    bahan_bakar = _sgrab(r"BAHAN\s*BAKAR\s*[:\-]?\s*([^\n]+)")
    warna_tnkb = _sgrab(r"WARNA\s*TNKB\s*[:\-]?\s*([^\n]+)")
    tahun_registrasi = _sgrab(r"TAHUN\s*REGISTRASI\s*[:\-]?\s*(\d{4})")
    nomor_bpkb = _sgrab(r"(?:NOMOR\s*BPKB|NO\.?\s*BPKB)\s*[:\-]?\s*([A-Z0-9\-]{5,20})")
    berlaku_sampai = _sgrab(r"BERLAKU\s*SAMPAI\s*[:\-]?\s*(\d{1,2}[\-/]\d{1,2}[\-/](?:19|20)\d{2})")

    # Optional SKPD tax total (explicit JUMLAH/TOTAL row first, then last multi-amount row)
    total_pajak = None
    for ln in reversed(lines):
        if re.search(r"\b(?:JUMLAH|TOTAL)\b", ln, re.IGNORECASE):
            amts = re.findall(r"\b(\d{1,3}(?:[.,]\d{3})+)\b", ln)
            if amts:
                total_pajak = amts[-1]
                break
    if not total_pajak:
        for ln in reversed(lines):
            amts = re.findall(r"\b(\d{1,3}(?:[.,]\d{3})+)\b", ln)
            if len(amts) >= 2 and not re.search(r"NOMOR|BPKB|RANGKA|MESIN|SILINDER", ln, re.IGNORECASE):
                total_pajak = amts[-1]
                break

    fields = {
        "no_registrasi": no_registrasi,
        "nama_pemilik": nama_pemilik,
        "alamat": alamat,
        "merk": merk,
        "type": tipe,
        "jenis": jenis,
        "model": model,
        "tahun_pembuatan": tahun_pembuatan,
        "isi_silinder": isi_silinder,
        "nomor_rangka": nomor_rangka,
        "nomor_mesin": nomor_mesin,
        "warna": warna,
        "bahan_bakar": bahan_bakar,
        "warna_tnkb": warna_tnkb,
        "tahun_registrasi": tahun_registrasi,
        "nomor_bpkb": nomor_bpkb,
        "berlaku_sampai": berlaku_sampai,
        "total_pajak_skpd": total_pajak,
    }
    return {
        "document_type": "stnk",
        "fields": fields,
        "detected_fields_count": sum(1 for v in fields.values() if v),
    }


# ---------------------------------------------------------------------------
# Slip Gaji Karyawan (Payslip) Parser
# ---------------------------------------------------------------------------


def parse_slip_gaji(blocks: List[Dict[str, Any]]) -> Dict[str, Any]:
    lines = [line["text"] for line in _normalize_lines(blocks)]
    full_text = "\n".join(lines)

    def _pgrab(pat: str) -> str | None:
        m = re.search(pat, full_text, re.IGNORECASE)
        return m.group(1).splitlines()[0].strip(" :-=") if m else None

    nama_perusahaan = None
    for ln in lines[:5]:
        if re.match(r"^(?:PT\.?|CV\.?|UD\.?|YAYASAN|KOPERASI)\s+", ln.strip(), re.IGNORECASE):
            nama_perusahaan = ln.strip()
            break

    periode = _pgrab(r"Periode\s*[:\-]?\s*([^\n]+)")
    nik_karyawan = _pgrab(r"(?:NIK|NIP|ID\s*Karyawan|No\.?\s*Pegawai)\s*[:\-]\s*([A-Z0-9\-\/\.]+)")
    nama_karyawan = _pgrab(r"(?:^|\n)\s*Nama(?:\s*Karyawan)?\s*[:\-]\s*([^\n]+)")
    jabatan = _pgrab(r"(?:Jabatan|Posisi|Position)\s*[:\-]\s*([^\n]+)")
    status_karyawan = _pgrab(r"Status(?:\s*Karyawan)?\s*[:\-]\s*([^\n]+)")

    money_pat = r"(?:Rp\.?\s*|IDR\s*)?(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{2})?)"
    gaji_pokok = _pgrab(rf"Gaji\s*Pokok\s*[:=\-]?\s*{money_pat}")
    total_penghasilan = _pgrab(rf"(?:Total\s*\(A\)|Total\s*Penghasilan|Jumlah\s*Penghasilan)\s*[:=\-]?\s*{money_pat}")
    pph21 = _pgrab(rf"PPh\s*21\s*[:=\-]?\s*{money_pat}")
    total_potongan = _pgrab(rf"(?:Total\s*\(B\)|Total\s*Potongan|Jumlah\s*Potongan)\s*[:=\-]?\s*{money_pat}")
    penerimaan_bersih = _pgrab(
        rf"(?:Penerimaan\s*Bersih(?:\s*\(A\-B\))?|Take\s*Home\s*Pay|Gaji\s*Bersih|Net\s*Salary)\s*[:=\-]?\s*{money_pat}"
    )
    terbilang = _pgrab(r"Terbilang\s*[:\-]\s*([^\n]+)")

    tanggal = None
    m_tgl = re.search(
        r"\b[A-Za-z\.\s]{3,28},\s*(\d{1,2}\s+(?:Januari|Februari|Maret|April|Mei|Juni|Juli|Agustus|September|Oktober|November|Desember)\s+(?:19|20)\d{2})\b",
        full_text,
        re.IGNORECASE,
    )
    if m_tgl:
        tanggal = m_tgl.group(1).strip()

    fields = {
        "nama_perusahaan": nama_perusahaan,
        "periode": periode,
        "nik_karyawan": nik_karyawan,
        "nama_karyawan": nama_karyawan,
        "jabatan": jabatan,
        "status_karyawan": status_karyawan,
        "gaji_pokok": gaji_pokok,
        "total_penghasilan": total_penghasilan,
        "pph21": pph21,
        "total_potongan": total_potongan,
        "penerimaan_bersih": penerimaan_bersih,
        "terbilang": terbilang,
        "tanggal": tanggal,
    }
    return {
        "document_type": "slip_gaji",
        "fields": fields,
        "detected_fields_count": sum(1 for v in fields.values() if v),
    }


# ---------------------------------------------------------------------------
# SIM (Surat Izin Mengemudi) Parser
# ---------------------------------------------------------------------------


def parse_sim(blocks: List[Dict[str, Any]]) -> Dict[str, Any]:
    lines = [line["text"] for line in _normalize_lines(blocks)]
    full_text = "\n".join(lines)

    def _sgrab(pat: str) -> str | None:
        m = re.search(pat, full_text, re.IGNORECASE)
        return m.group(1).splitlines()[0].strip(" :-") if m else None

    golongan_sim = None
    m_gol = re.search(r"\b(?:SIM\s+)?(B\s*II\s*UMUM|B\s*I\s*UMUM|B\s*II|B\s*I|BI|BII|A\s*UMUM|C\s*I|C\s*II|A|C|D)\b", full_text)
    if m_gol:
        # Prefer top-right badge (BI / B I / A / C) appearing in upper half of card
        top_text = "\n".join(lines[:6])
        m_top = re.search(r"\b(B\s*II\s*UMUM|B\s*I\s*UMUM|B\s*II|B\s*I|BI|BII|A\s*UMUM|C\s*I|C\s*II|[ACD])\b", top_text)
        golongan_sim = (m_top.group(1) if m_top else m_gol.group(1)).strip()

    no_sim = _sgrab(r"(?:No\.?\s*SIM|SIM\s*No\.?)\s*[:\-]?\s*(\d{10,16})")
    if not no_sim:
        m_num = re.search(r"\b(\d{12,15})\b", full_text)
        if m_num:
            no_sim = m_num.group(1)

    nama = _sgrab(r"\bNama\s*[:\-]\s*([^\n]+)")

    # Support both single-line "Tempat/Tgl Lahir : ..." and 2-line "Tempat & : BATURAJA \n Tgl Lahir : 03-02-1991"
    ttl = _sgrab(r"Tempat\s*/\s*Tgl\.?\s*Lahir\s*[:\-]\s*([^\n]+)")
    if not ttl:
        tmp = _sgrab(r"Tempat\s*&?\s*[:\-]\s*([^\n]+)")
        tgl = _sgrab(r"Tgl\.?\s*Lahir\s*[:\-]\s*(\d{2}[-/]\d{2}[-/]\d{4})")
        if tmp and tgl:
            ttl = f"{tmp}, {tgl}"
        elif tgl:
            ttl = tgl
        elif tmp:
            ttl = tmp

    gol_darah = _sgrab(r"Gol\.?\s*Darah\s*[:\-]\s*(AB|A|B|O|-)")

    jenis_kelamin = None
    if re.search(r"\b(?:PRIA|LAKI[\s\-]*LAKI)\b", full_text, re.IGNORECASE):
        jenis_kelamin = "PRIA"
    elif re.search(r"\b(?:WANITA|PEREMPUAN)\b", full_text, re.IGNORECASE):
        jenis_kelamin = "WANITA"

    # Multi-line Alamat until Tempat / Tgl Lahir / Tinggi / Pekerjaan
    alamat = None
    m_alm = re.search(
        r"\bAlamat\s*[:\-]\s*([\s\S]+?)(?=\n\s*(?:Tempat|Tgl\.?\s*Lahir|Tinggi|Pekerjaan|No\.?\s*SIM)\b|$)",
        full_text,
        re.IGNORECASE,
    )
    if m_alm:
        alamat = ", ".join(ln.strip(" :-") for ln in m_alm.group(1).splitlines() if ln.strip(" :-"))

    pekerjaan = _sgrab(r"\bPekerjaan\s*[:\-]\s*([^\n]+)")
    berlaku_hingga = _sgrab(r"Berlaku\s*(?:s/?d|Hingga|Sampai)\.?\s*[:\-]?\s*(\d{2}[-/]\d{2}[-/]\d{4})")

    polda_penerbit = None
    for ln in lines[:8]:
        m_p = re.search(r"\b(METRO\s+JAYA|SUMSEL|SUMUT|SUMBAR|JABAR|JATENG|JATIM|BALI|SULSEL|KALTIM|POLDA\s+[A-Z\s]+)\b", ln, re.IGNORECASE)
        if m_p:
            polda_penerbit = m_p.group(1).strip()
            break

    fields = {
        "golongan_sim": golongan_sim,
        "no_sim": no_sim,
        "nama": nama,
        "tempat_tgl_lahir": ttl,
        "gol_darah": gol_darah,
        "jenis_kelamin": jenis_kelamin,
        "alamat": alamat,
        "pekerjaan": pekerjaan,
        "polda_penerbit": polda_penerbit,
        "berlaku_hingga": berlaku_hingga,
    }
    return {
        "document_type": "sim",
        "fields": fields,
        "detected_fields_count": sum(1 for v in fields.values() if v),
    }


# ---------------------------------------------------------------------------
# Smart Specialized Extractors for Remaining 8 Business/Legal/Medical Classes
# (surat_jalan, akta, struk_belanja, bond, rekening_koran, resep_obat, hasil_lab, manual_teknis)
# ---------------------------------------------------------------------------


def parse_specialized_business_doc(dtype: str, lines: List[str]) -> Dict[str, Any]:
    """Extract structured metadata for surat_jalan, akta, struk_belanja, bond, rekening_koran,
    resep_obat, hasil_lab, and manual_teknis using domain-specific regexes (even without ':' colons!).
    """
    full_text = "\n".join(lines)

    def _grab(pat: str) -> str | None:
        m = re.search(pat, full_text, re.IGNORECASE)
        return m.group(1).splitlines()[0].strip(" :-|") if m else None

    date_pat = r"(\d{1,2}[\s/\-\.](?:Jan|Feb|Mar|Apr|Mei|May|Jun|Jul|Agu|Aug|Sep|Okt|Oct|Nov|Des|Dec|\d{1,2})[a-z]*[\s/\-\.](?:(?:19|20)\d{2}|\d{2}))"
    money_pat = r"(?:Rp\.?\s*|IDR\s*|USD\s*|\$\s*)?(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{2})?)"
    fields: Dict[str, Any] = {}

    if dtype == "surat_jalan":
        fields = {
            "no_surat_jalan": _grab(r"(?:No\.?\s*(?:Surat\s*Jalan|SJ|D\.?O\.?)|Delivery\s*Order\s*No\.?)\s*[:#\-]?\s*([A-Z0-9][A-Z0-9\-\/\.]{3,})"),
            "tanggal": _grab(rf"(?:Tanggal|Tgl\.?|Date)\s*[:\-]?\s*{date_pat}") or _grab(date_pat),
            "no_po": _grab(r"(?:No\.?\s*P\.?O\.?|P\.?O\.?\s*No\.?)\s*[:#\-]?\s*([A-Z0-9][A-Z0-9\-\/\.]{2,})"),
            "pengirim": _grab(r"(?:Pengirim|Dari|From)\s*[:\-]\s*([^\n]+)") or _grab(r"^((?:PT\.?|CV\.?|UD\.?)\s*[^\n]+)"),
            "penerima": _grab(r"(?:Penerima|Kepada(?:\s*Yth\.?)?|To|Ship\s*To)\s*[:\-]\s*([^\n]+)"),
        }
    elif dtype == "struk_belanja":
        top_store = next((ln.strip() for ln in lines[:3] if len(ln.strip()) >= 3 and not re.search(r"^\d+$", ln.strip())), None)
        if top_store:
            top_store = re.sub(r"\bFERTAMINA\b", "PERTAMINA", top_store, flags=re.IGNORECASE)
        metode = "Tunai" if re.search(r"\b(TUNAI|CASH)\b", full_text, re.IGNORECASE) else (
            "QRIS / Non-Tunai" if re.search(r"\b(QRIS|DEBIT|KREDIT|BCA|MANDIRI|OVO|GOPAY|DANA|EDC|VISA|MASTERCARD)\b", full_text, re.IGNORECASE) else None
        )
        # Strict date extraction (Indonesian & numeric, bounded so nota numbers like 2.2.008919 are NEVER matched)
        _id_month_date = _grab(
            r"(?<!\d)(\d{1,2}\s+(?:Jan(?:uari)?|Feb(?:ruari)?|Mar(?:et)?|Apr(?:il)?|Mei|May|Jun(?:i)?|Jul(?:i)?|Agu(?:stus)?|Aug(?:ust)?|Sep(?:tember)?|Okt(?:ober)?|Oct(?:ober)?|Nov(?:ember)?|Des(?:ember)?|Dec(?:ember)?)\s+(?:19|20)\d{2}(?:\s+\d{1,2}[:.]\d{2}(?:[:.]\d{2})?)?)(?!\d)"
        )
        _num_date = None
        for m_dt in re.finditer(
            r"(?<!\d)(\d{1,2})[/\-](\d{1,2})[/\-]((?:19|20)\d{2}|\d{2})(?:\s+(\d{1,2}:\d{2}(?::\d{2})?))?(?!\d)",
            full_text,
        ):
            d_i, mo_i = int(m_dt.group(1)), int(m_dt.group(2))
            if 1 <= d_i <= 31 and 1 <= mo_i <= 12:
                _num_date = m_dt.group(0).strip()
                break
        if not _num_date:
            m_iso = re.search(r"(?<!\d)((?:19|20)\d{2}[/\-]\d{2}[/\-]\d{2}(?:\s+\d{2}:\d{2}(?::\d{2})?)?)(?!\d)", full_text)
            if m_iso:
                _num_date = m_iso.group(1).strip()

        # Cross-line Total capture (handles "Total\nRp. 220.000" or "Total : Rp. 220.000")
        _total_bayar = _grab(
            rf"(?:Grand\s*Total|Total\s*Bayar|Total\s*Belanja|Total\s*Tagihan|Jumlah\s*Bayar|Total)\s*[:\-]?\s*(?:\n\s*)?{money_pat}"
        )
        # Smart arithmetic fallback for fuel/unit receipts (e.g., Liter 22,00 x Harga/liter Rp. 10.000 = 220.000)
        if not _total_bayar:
            m_qty = re.search(r"(?:Liter|Volume|Qty|Jumlah)\s*[:\-]?\s*(\d+(?:[.,]\d{1,3})?)", full_text, re.IGNORECASE)
            m_price = re.search(r"(?:Harga\s*/\s*(?:liter|ltr|unit|pcs)|Price)\s*[:\-]?\s*(?:Rp\.?\s*)?(\d{1,3}(?:[.,]\d{3})+|\d{3,})", full_text, re.IGNORECASE)
            if m_qty and m_price:
                try:
                    qty_f = float(m_qty.group(1).replace(",", "."))
                    price_i = int(re.sub(r"[^\d]", "", m_price.group(1)))
                    calc_total = int(round(qty_f * price_i))
                    if 100 <= calc_total <= 500_000_000:
                        _total_bayar = f"Rp {calc_total:,}".replace(",", ".")
                except Exception:
                    pass
        # Final fallback: largest currency-formatted value in the bottom half of the receipt
        if not _total_bayar:
            bot_text = "\n".join(lines[len(lines) // 2 :])
            cands = re.findall(r"(?:Rp\.?\s*)?(\d{1,3}(?:[.,]\d{3})+)(?!\d)", bot_text, re.IGNORECASE)
            best_val, best_str = 0, None
            for c_num in cands:
                try:
                    v_i = int(re.sub(r"[^\d]", "", c_num))
                    if 500 <= v_i <= 500_000_000 and v_i > best_val:
                        best_val = v_i
                        best_str = f"Rp {v_i:,}".replace(",", ".")
                except Exception:
                    pass
            _total_bayar = best_str

        fields = {
            "nama_toko": top_store,
            "alamat_toko": next((ln.strip() for ln in lines[1:6] if re.search(r"\b(SPBU|JL\.?|JALAN|RUKO|MALL|JAKARTA|BEKASI|BANDUNG|SURABAYA|SOLO|MANAHAN|SEMARANG|MEDAN|MAKASSAR|DENPASAR|YOGYAKARTA|MALANG|TANGERANG|DEPOK|BOGOR)\b", ln, re.IGNORECASE)), None),
            "tanggal_waktu": _id_month_date or _num_date,
            "no_struk": _grab(r"(?:Nomor\s*Nota|No\.?\s*(?:Nota|Struk|Bon|Trx|Transaksi|Ref)|Receipt\s*#?)\s*[:#\-]?\s*([A-Z0-9\-\/\.]{3,})"),
            "kasir": _grab(r"(?:Kasir|Cashier|Operator)\s*[:\-]\s*([^\n]+)"),
            "subtotal": _grab(rf"(?:Sub\s*Total|Subtotal)\s*[:\-]?\s*(?:\n\s*)?{money_pat}"),
            "diskon": _grab(rf"(?:Diskon|Discount|Potongan)\s*[:\-]?\s*(?:\n\s*)?{money_pat}"),
            "ppn": _grab(rf"(?:PPN|Tax|VAT)\s*[:\-]?\s*(?:\n\s*)?{money_pat}"),
            "total_bayar": _total_bayar,
            "metode_pembayaran": metode,
            "kembalian": _grab(rf"(?:Kembalian|Kembali|Change)\s*[:\-]?\s*(?:\n\s*)?{money_pat}"),
        }
    elif dtype == "rekening_koran":
        bank_m = re.search(r"\b(BANK\s+[A-Z]+|BCA|MANDIRI|BNI|BRI|CIMB\s*NIAGA|PERMATA|DANAMON|OCBC|BSI|BTN)\b", full_text, re.IGNORECASE)
        def _rk_summary_amt(label_pat: str) -> str | None:
            for ln in lines:
                if re.search(label_pat, ln, re.IGNORECASE):
                    # BCA format often puts tx-count before amount: "MUTASI CR : 12  150,000,000.00" -> take last money amount!
                    amts = re.findall(r"(?<!\d)(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{2})?)(?!\d)", ln)
                    if amts:
                        return amts[-1]
            return None

        bank_name_val = bank_m.group(1).upper() if bank_m else None
        if not bank_name_val:
            bm2 = re.search(r"\b(BCA|BANK\s*CENTRAL\s*ASIA|BANK\s*MANDIRI|MANDIRI|BANK\s*BRI|BRI|BANK\s*BNI|BNI|BANK\s*BSI|CIMB\s*NIAGA|BANK\s*DANAMON|BANK\s*PERMATA)\b", full_text, re.IGNORECASE)
            if bm2:
                bank_name_val = bm2.group(1).upper()

        fields = {
            "nama_bank": bank_name_val,
            "no_rekening": _grab(r"(?:No\.?\s*Rekening|Account\s*No\.?|Account\s*Number|No\.?\s*Rek|A/C\s*No\.?)\s*[:\-]?\s*([0-9\-]{8,20})"),
            "nama_pemilik": _grab(r"(?:Nama(?:\s*Nasabah|\s*Pemilik)?|Account\s*Name)\s*[:\-]\s*([^\n]+)") or _grab(r"^((?:PT\.?|CV\.?)\s*[^\n]+)"),
            "periode_mutasi": _grab(r"(?:Periode(?:\s*Mutasi)?|Statement\s*Period)\s*[:\-]?\s*([^\n]+)"),
            "mata_uang": "USD" if re.search(r"\bUSD\b", full_text.upper()) else ("SGD" if re.search(r"\bSGD\b", full_text.upper()) else "IDR"),
            "saldo_awal": _rk_summary_amt(r"Saldo\s*Awal|Opening\s*Balance|Beginning\s*Balance") or _grab(rf"(?:Saldo\s*Awal|Opening\s*Balance)\s*[:\-]?\s*{money_pat}"),
            "total_kredit": _rk_summary_amt(r"Total\s*Kredit|Mutasi\s*(?:Kredit|CR)|Total\s*Credit") or _grab(rf"(?:Total\s*Kredit|Mutasi\s*(?:Kredit|CR)|Total\s*Credit)\s*[:\-]?\s*{money_pat}"),
            "total_debet": _rk_summary_amt(r"Total\s*Deb[ei]t|Mutasi\s*(?:Deb[ei]t|DB)") or _grab(rf"(?:Total\s*Deb[ei]t|Mutasi\s*(?:Deb[ei]t|DB))\s*[:\-]?\s*{money_pat}"),
            "saldo_akhir": _rk_summary_amt(r"Saldo\s*Akhir|Closing\s*Balance|Ending\s*Balance") or _grab(rf"(?:Saldo\s*Akhir|Closing\s*Balance|Ending\s*Balance)\s*[:\-]?\s*{money_pat}"),
            "cabang_bank": _grab(r"(?:Cabang|KCU|KCP|Branch)\s*[:\-]?\s*([^\n]+)"),
        }
        rk_items: List[Dict[str, Any]] = []
        tx_money_re = re.compile(r"(?<!\d)(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{2})?)(?!\d)")
        for ln in lines:
            m_tx_dt = re.match(r"^\s*(\d{1,2}[/\-\.]\d{1,2}(?:[/\-\.]\d{2,4})?)\s+(.+)$", ln)
            if not m_tx_dt:
                continue
            tx_date = m_tx_dt.group(1)
            rest = m_tx_dt.group(2).strip()
            nums = tx_money_re.findall(rest)
            if not nums:
                continue
            saldo = nums[-1] if len(nums) >= 2 else ""
            mut_amt = nums[-2] if len(nums) >= 2 else nums[0]
            is_db = bool(re.search(r"\b(DB|DR|DEBIT|DEBET|TARIKAN|BIAYA|ADM)\b", rest, re.IGNORECASE))
            is_cr = bool(re.search(r"\b(CR|KREDIT|CREDIT|SETORAN|MASUK)\b", rest, re.IGNORECASE))
            debit = mut_amt if (is_db and not is_cr) else ""
            kredit = mut_amt if (is_cr or not is_db) else ""
            ket = rest
            for n_tok in nums:
                ket = ket.replace(n_tok, "")
            ket = re.sub(r"\b(DB|CR|DR)\b", "", ket, flags=re.IGNORECASE)
            ket = re.sub(r"\s+", " ", ket).strip(" -|:")
            rk_items.append(
                {
                    "tanggal": tx_date,
                    "keterangan": ket or rest[:60],
                    "debit": debit,
                    "kredit": kredit,
                    "saldo": saldo,
                }
            )
        return {"document_type": "rekening_koran", "fields": fields, "line_items": rk_items}
    elif dtype == "bond":
        j_m = re.search(
            r"\b(BANK\s*GARANS[I1]|GARANS[I1]\s*BANK|SURETY\s*BOND|PERFORMANCE\s*BOND|BID\s*BOND|ADVANCE\s*PAYMENT\s*BOND|MAINTENANCE\s*BOND|CUSTOMS\s*BOND|JAMINAN\s*(?:PELAKSANAAN|PENAWARAN|UANG\s*MUKA|PEMELIHARAAN)|OBLIGASI)\b",
            full_text,
            re.IGNORECASE,
        )
        _bond_date_pat = r"(\d{1,2}\s+(?:Jan(?:uari)?|Feb(?:ruari)?|Mar(?:et)?|Apr(?:il)?|Mei|May|Jun(?:i)?|Jul(?:i)?|Agu(?:stus)?|Aug(?:ust)?|Sep(?:tember)?|Okt(?:ober)?|Oct(?:ober)?|Nov(?:ember)?|Des(?:ember)?|Dec(?:ember)?)\s+(?:19|20)\d{2}|\d{1,2}[/\-\.]\d{1,2}[/\-\.](?:19|20)\d{2})"
        _bond_val = _grab(
            rf"(?:Nilai\s*Jaminan|Jumlah\s*Jaminan|Sebesar|Sejumlah|Maximum\s*Amount|Sum\s*Insured|Amount)\s*[:\-]?\s*(?:\n\s*)?{money_pat}"
        )
        if not _bond_val:
            # Fallback: largest Rp/IDR/USD amount on the bond document
            _b_cands = re.findall(r"(?:Rp\.?|IDR|USD)\s*(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{2})?)", full_text, re.IGNORECASE)
            if _b_cands:
                _b_cands.sort(key=lambda s: int(re.sub(r"[^\d]", "", s.split(",")[0]) or 0), reverse=True)
                _bond_val = f"Rp {_b_cands[0]}"
        fields = {
            "jenis_bond": re.sub(r"1", "I", j_m.group(1).upper()) if j_m else None,
            "no_bond": _grab(r"(?:No\.?\s*(?:Bond|Jaminan|Garansi|Sertifikat|Polis)|BG\s*No\.?|Ref\.?\s*No\.?|Nomor)\s*[:#\-]?\s*(?:\n\s*)?([A-Z0-9][A-Z0-9\-\/\.]{3,})"),
            "penerbit_bank_asuransi": _grab(r"(?:Penerbit|Penjamin|Surety|Bank\s*Penerbit|Bank)\s*[:\-]\s*(?:\n\s*)?([^\n]+)") or _grab(r"^((?:PT\.?\s*ASURANSI|PT\.?\s*BANK|BANK)\s+[^\n]+)"),
            "principal_terjamin": _grab(r"(?:Terjamin|Principal|Atas\s*Permintaan)\s*[:\-]?\s*(?:\n\s*)?([^\n]+)"),
            "beneficiary_penerima": _grab(r"(?:Penerima\s*Jaminan|Beneficiary|Obligee|Kepada\s*Yth\.?)\s*[:\-]?\s*(?:\n\s*)?([^\n]+)"),
            "nilai_jaminan": _bond_val,
            "mata_uang": "USD" if "USD" in full_text.upper() else "IDR",
            "tanggal_terbit": _grab(rf"(?:Tanggal\s*Terbit|Dikeluarkan(?:\s*tanggal)?|Mulai\s*Berlaku|Date\s*of\s*Issue)\s*[:\-]?\s*{_bond_date_pat}") or _grab(_bond_date_pat),
            "tanggal_jatuh_tempo": _grab(rf"(?:Berlaku\s*Sampai(?:\s*Dengan)?|Sampai\s*Dengan|s/?d|Jatuh\s*Tempo|Expiry\s*Date|Valid\s*Until)\s*[:\-]?\s*{_bond_date_pat}"),
            "proyek_kontrak_ref": _grab(r"(?:Proyek|Pekerjaan|No\.?\s*Kontrak|No\.?\s*SPK|Contract\s*No\.?)\s*[:\-]?\s*(?:\n\s*)?([^\n]+)"),
        }
    elif dtype == "akta":
        ja_m = re.search(r"\b(AKTA\s+(?:KELAHIRAN|PENDIRIAN|NOTARIS|PERUBAHAN|JUAL\s*BELI|NIKAH|KEMATIAN))\b", full_text, re.IGNORECASE)
        fields = {
            "jenis_akta": ja_m.group(1).upper() if ja_m else None,
            "no_akta": _grab(r"(?:Nomor\s*Akta|No\.?\s*Akta|Nomor)\s*[:#\-]?\s*([A-Z0-9][A-Z0-9\-\/\.]{2,})"),
            "tanggal_akta": _grab(rf"(?:Tanggal|Tgl\.?)\s*[:\-]?\s*{date_pat}") or _grab(date_pat),
            "nama_notaris_pejabat": _grab(r"(?:Notaris|Pejabat)\s*[:\-]?\s*([^\n]+)"),
            "nama_subjek_pihak": _grab(r"(?:Nama|Menghadap|Pihak)\s*[:\-]\s*([^\n]+)"),
            "tempat_terbit": _grab(r"(?:Dikeluarkan\s*di|Di\s*Kota|Kabupaten)\s*[:\-]?\s*([A-Za-z\s]{3,30})"),
            "nik_atau_identitas": _grab(r"\b(\d{16})\b"),
            "uraian_ringkas": lines[0][:140] if lines else None,
        }
    elif dtype == "resep_obat":
        rx_lines = [ln.strip() for ln in lines if re.match(r"^\s*R\s*/", ln, re.IGNORECASE)]
        fields = {
            "nama_faskes_klinik": next((ln.strip() for ln in lines[:4] if re.search(r"\b(KLINIK|RS\.?|RSUD|RUMAH\s*SAKIT|APOTEK|PUSKESMAS)\b", ln, re.IGNORECASE)), None),
            "nama_dokter": _grab(r"\b(dr\.?\s+[A-Za-z\.\s,]{3,40})"),
            "no_sip_dokter": _grab(r"(?:No\.?\s*SIP|SIP)\s*[:\-]?\s*([A-Z0-9\-\/\.]{4,})"),
            "tanggal_resep": _grab(rf"(?:Tanggal|Tgl\.?)\s*[:\-]?\s*{date_pat}") or _grab(date_pat),
            "nama_pasien": _grab(r"(?:Pro|Nama\s*Pasien|Pasien)\s*[:\-]\s*([^\n]+)"),
            "umur_tgl_lahir": _grab(r"(?:Umur|Usia|Tgl\.?\s*Lahir)\s*[:\-]\s*([^\n]+)"),
            "daftar_obat_dosis": " ; ".join(rx_lines) if rx_lines else None,
            "aturan_pakai": _grab(r"(?:Aturan\s*Pakai|Signa|S\.)\s*[:\-]?\s*([^\n]+)") or _grab(r"\b([1-3]\s*x\s*[1-3]\s*(?:sehari|tablet|kapsul|sendok)[^\n]*)"),
            "catatan_dokter": _grab(r"(?:Catatan|Ket\.?)\s*[:\-]\s*([^\n]+)"),
        }
    elif dtype == "hasil_lab":
        fields = {
            "nama_lab_rs": next((ln.strip() for ln in lines[:4] if re.search(r"\b(LABORATORIUM|LAB\.?|PRODIA|RS\.?|RSUD|KLINIK|RUMAH\s*SAKIT)\b", ln, re.IGNORECASE)), None),
            "no_lab_rm": _grab(r"(?:No\.?\s*(?:Lab|RM|Rekam\s*Medis|Reg))\s*[:#\-]?\s*([A-Z0-9\-\/\.]{3,})"),
            "tanggal_periksa": _grab(rf"(?:Tanggal(?:\s*Periksa)?|Tgl\.?)\s*[:\-]?\s*{date_pat}") or _grab(date_pat),
            "nama_pasien": _grab(r"(?:Nama\s*Pasien|Pasien|Nama)\s*[:\-]\s*([^\n]+)"),
            "jenis_kelamin_umur": _grab(r"(?:Jenis\s*Kelamin|Umur|Sex/Age)\s*[:\-]\s*([^\n]+)"),
            "dokter_pengirim": _grab(r"(?:Dokter\s*Pengirim|Dokter)\s*[:\-]\s*([^\n]+)"),
            "jenis_pemeriksaan": _grab(r"(?:Pemeriksaan|Panel)\s*[:\-]\s*([^\n]+)"),
            "hasil_abnormal_catatan": "; ".join(ln.strip() for ln in lines if re.search(r"\b(HEMOGLOBIN|LEUKOSIT|TROMBOSIT|GLUKOSA|KOLESTEROL|ASAM\s*URAT|HBA1C)\b", ln, re.IGNORECASE))[:240] or None,
            "kesimpulan_dokter": _grab(r"(?:Kesimpulan|Kesan|Catatan)\s*[:\-]\s*([^\n]+)"),
        }
    elif dtype == "manual_teknis":
        fields = {
            "judul_dokumen": lines[0][:120] if lines else None,
            "kode_dokumen": _grab(r"(?:Doc(?:ument)?\s*No\.?|Kode\s*Dokumen|No\.?\s*SOP)\s*[:#\-]?\s*([A-Z0-9\-\/\.]{3,})"),
            "versi_revisi": _grab(r"(?:Revisi|Rev\.?|Versi|Version)\s*[:\-]?\s*([A-Z0-9\.]{1,12})"),
            "tanggal_efektif": _grab(rf"(?:Tanggal\s*Efektif|Effective\s*Date|Tanggal)\s*[:\-]?\s*{date_pat}") or _grab(date_pat),
            "model_perangkat": _grab(r"(?:Model|Tipe|Type|Part\s*No)\s*[:\-]\s*([^\n]+)"),
            "pabrikan_pembuat": _grab(r"(?:Pabrikan|Manufacturer|Dibuat\s*Oleh)\s*[:\-]\s*([^\n]+)"),
            "spesifikasi_utama": _grab(r"(?:Spesifikasi|Specification)\s*[:\-]?\s*([^\n]+)"),
            "peringatan_keselamatan": _grab(r"(?:Peringatan|Warning|Caution)\s*[:\-]?\s*([^\n]+)"),
            "ringkasan": " ".join(lines[:3])[:220] if lines else None,
        }

    return {
        "document_type": dtype,
        "fields": fields,
        "detected_fields_count": sum(1 for v in fields.values() if v),
    }


def parse_document(doc_type: str, blocks: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Dispatch OCR blocks to the appropriate structured or unstructured parser."""
    dtype = (doc_type or "general").lower()
    from app.fixed_layout_engine import apply_fixed_layout_fallback

    if dtype == "ktp":
        return apply_fixed_layout_fallback("ktp", blocks, parse_ktp(blocks))
    if dtype == "npwp":
        return apply_fixed_layout_fallback("npwp", blocks, parse_npwp(blocks))
    if dtype == "kk":
        return apply_fixed_layout_fallback("kk", blocks, parse_kk(blocks))
    if dtype == "paspor":
        return apply_fixed_layout_fallback("paspor", blocks, parse_paspor(blocks))
    if dtype == "sim":
        return apply_fixed_layout_fallback("sim", blocks, parse_sim(blocks))
    if dtype == "kartu_indonesia_sehat":
        return apply_fixed_layout_fallback("kartu_indonesia_sehat", blocks, {"document_type": "kartu_indonesia_sehat", "fields": {}})
    if dtype == "invoice":
        return parse_invoice(blocks)
    if dtype == "kwitansi":
        return parse_kwitansi(blocks)
    if dtype == "faktur_pajak":
        return parse_faktur_pajak(blocks)
    if dtype == "stnk":
        return apply_fixed_layout_fallback("stnk", blocks, parse_stnk(blocks))
    if dtype == "slip_gaji":
        return parse_slip_gaji(blocks)
    if dtype == "table":
        return parse_table(blocks)
    lines = [line["text"] for line in _normalize_lines(blocks)]
    if dtype == "kontrak":
        return parse_kontrak(lines)
    if dtype == "surat_resmi":
        return parse_surat_resmi(lines)
    if dtype in ("surat_jalan", "akta", "struk_belanja", "bond", "rekening_koran", "resep_obat", "hasil_lab", "manual_teknis"):
        return parse_specialized_business_doc(dtype, lines)
    if dtype not in ("general", "handwriting"):
        return {"document_type": dtype, "fields": {}, "detected_fields_count": 0}
    return parse_general_unstructured(lines, len(blocks))
