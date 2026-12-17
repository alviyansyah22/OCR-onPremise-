"""Fixed-Structure Positional Slot Engine for Standardized Indonesian Documents.

Handles 7 fixed-layout Indonesian government/official documents whose spatial
field order never changes nationally:
  1. e-KTP (`ktp`)
  2. NPWP (`npwp`)
  3. Kartu Keluarga (`kk`)
  4. SIM (`sim`)
  5. Kartu Indonesia Sehat / BPJS (`kartu_indonesia_sehat`)
  6. STNK (`stnk`)
  7. Paspor (`paspor`)

3-Layer Extraction Strategy (runs as non-destructive fallback when anchor/label
regexes miss fields due to typos, skew, or merged lines):
  Layer 1 — Relative Card Frame Normalization (ignores wide table/paper margins)
  Layer 2 — Anchor-Less Positional Slot Ordering (top-to-bottom value column)
  Layer 3 — Value-Pattern & Cross-Validation (e.g. NIK DDMMYY decoder, Passport MRZ)
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple


FIXED_LAYOUT_DOC_TYPES = {
    "ktp",
    "npwp",
    "kk",
    "sim",
    "kartu_indonesia_sehat",
    "stnk",
    "paspor",
}


def _clean_val(txt: str) -> str:
    s = re.sub(r"^[\s:;=\-|]+", "", str(txt or "").strip())
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _is_empty(val: Any) -> bool:
    return val is None or str(val).strip() == ""


def _set_if_empty(fields: Dict[str, Any], key: str, value: Optional[str]) -> None:
    if value is None:
        return
    clean = _clean_val(value)
    if clean and _is_empty(fields.get(key)):
        fields[key] = clean


def _extract_positioned_blocks(blocks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Compute card-relative normalized coordinates (rx, ry in 0..1) ignoring outer margins."""
    raw: List[Dict[str, Any]] = []
    for b in blocks or []:
        txt = str(b.get("text") or "").strip()
        box = b.get("box")
        if not txt or not box or len(box) < 4:
            continue
        try:
            xs = [float(p[0]) for p in box]
            ys = [float(p[1]) for p in box]
        except (TypeError, ValueError, IndexError):
            continue
        x1, x2 = min(xs), max(xs)
        y1, y2 = min(ys), max(ys)
        raw.append(
            {
                "text": txt,
                "x1": x1,
                "y1": y1,
                "x2": x2,
                "y2": y2,
                "cx": (x1 + x2) / 2.0,
                "cy": (y1 + y2) / 2.0,
                "h": max(1.0, y2 - y1),
            }
        )
    if not raw:
        return []

    min_x = min(r["x1"] for r in raw)
    max_x = max(r["x2"] for r in raw)
    min_y = min(r["y1"] for r in raw)
    max_y = max(r["y2"] for r in raw)
    span_x = max(1.0, max_x - min_x)
    span_y = max(1.0, max_y - min_y)

    for r in raw:
        r["rx"] = (r["x1"] - min_x) / span_x
        r["rcx"] = (r["cx"] - min_x) / span_x
        r["ry"] = (r["cy"] - min_y) / span_y
    raw.sort(key=lambda r: (round(r["ry"], 3), r["rx"]))
    return raw


def _strip_known_label_prefix(txt: str, label_re: str) -> str:
    cleaned = re.sub(label_re, "", txt, flags=re.IGNORECASE).strip()
    return _clean_val(cleaned)


# ---------------------------------------------------------------------------
# 1. e-KTP Positional Slot Engine + NIK Decoder
# ---------------------------------------------------------------------------
_KTP_LABEL_WORDS = re.compile(
    r"^(?:PROVINSI|KABUPATEN|KOTA|NIK|NAMA|TEMPAT\s*/?\s*TGL\.?\s*LAHIR|TEMPAT\s*LAHIR|"
    r"JENIS\s*KELAMIN|GOL\.?\s*DARAH|ALAMAT|RT\s*/?\s*RW|KEL\s*/?\s*DESA|KECAMATAN|"
    r"AGAMA|STATUS\s*PERKAWINAN|PEKERJAAN|KEWARGANEGARAAN|BERLAKU\s*HINGGA)\s*[:;\-]*$",
    re.IGNORECASE,
)


def _decode_nik_birth_gender(nik: str) -> Tuple[Optional[str], Optional[str]]:
    digits = re.sub(r"\D", "", str(nik or ""))
    if len(digits) != 16:
        return None, None
    try:
        dd = int(digits[6:8])
        mm = int(digits[8:10])
        yy = int(digits[10:12])
        gender = "PEREMPUAN" if dd > 40 else "LAKI-LAKI"
        if dd > 40:
            dd -= 40
        if not (1 <= dd <= 31 and 1 <= mm <= 12):
            return None, None
        year = (2000 + yy) if yy <= 26 else (1900 + yy)
        return f"{dd:02d}-{mm:02d}-{year:04d}", gender
    except Exception:
        return None, None


def _fill_ktp_positional(pblocks: List[Dict[str, Any]], fields: Dict[str, Any], full_text: str) -> None:
    # 1) Ensure NIK is found
    if _is_empty(fields.get("nik")):
        m_nik = re.search(r"\b(\d{16})\b", full_text)
        if m_nik:
            fields["nik"] = m_nik.group(1)

    nik_dob, nik_gender = _decode_nik_birth_gender(fields.get("nik") or "")

    # Clean merged gender/blood-type suffix from tempat_tgl_lahir if primary parser captured a merged tilted line
    if not _is_empty(fields.get("tempat_tgl_lahir")):
        ttl_clean = re.sub(r"\s+(?:LAKI[\s\-]*LAKI|PEREMPUAN|GOL\.?\s*DARAH).*$", "", str(fields["tempat_tgl_lahir"]), flags=re.IGNORECASE).strip(" ,;-")
        if ttl_clean:
            fields["tempat_tgl_lahir"] = ttl_clean

    # 2) Extract Tempat & Tanggal Lahir even from merged/skewed lines like:
    #    "Jenis kelamin Tempat/Tgl Lahir : TANJUNGBALAI, 30-12-1968 LAKI-LAKI Gol. Darah :-"
    if _is_empty(fields.get("tempat_lahir")) or _is_empty(fields.get("tanggal_lahir")) or _is_empty(fields.get("tempat_tgl_lahir")):
        for b in pblocks:
            t = b["text"]
            m_ttl = re.search(
                r"([A-Z][A-Z\s\.\-]{2,28})[,\s]+(\d{2}[\-\/]\d{2}[\-\/](?:19|20)\d{2})",
                t,
                re.IGNORECASE,
            )
            if m_ttl:
                cand_place = m_ttl.group(1).strip()
                # Strip any merged label prefix before the city name
                cand_place = re.sub(
                    r"^.*?(?:LAHIR|TGL|TEMPAT|KELAMIN|NAMA)\s*[:;\-\.]*\s*",
                    "",
                    cand_place,
                    flags=re.IGNORECASE,
                ).strip(" :;,-.")
                cand_date = m_ttl.group(2).replace("/", "-")
                # Avoid matching the card issue date at bottom-right (ry > 0.72)
                if b["ry"] < 0.70 and len(cand_place) >= 3:
                    _set_if_empty(fields, "tempat_lahir", cand_place.upper())
                    _set_if_empty(fields, "tanggal_lahir", cand_date)
                    _set_if_empty(fields, "tempat_tgl_lahir", f"{cand_place.upper()}, {cand_date}")
                    break

    # Cross-check / fill tanggal_lahir & jenis_kelamin from NIK if still empty
    if nik_dob:
        _set_if_empty(fields, "tanggal_lahir", nik_dob)
        if not _is_empty(fields.get("tempat_lahir")) and _is_empty(fields.get("tempat_tgl_lahir")):
            fields["tempat_tgl_lahir"] = f"{fields['tempat_lahir']}, {fields['tanggal_lahir']}"
    if nik_gender:
        _set_if_empty(fields, "jenis_kelamin", nik_gender)

    # 3) Collect right-side value column blocks (rx >= 0.18, excluding photo-area date at rx > 0.72 & ry > 0.65)
    val_blocks = [
        b for b in pblocks
        if not _KTP_LABEL_WORDS.match(b["text"])
        and not (b["rx"] > 0.72 and b["ry"] > 0.65)
    ]

    # Locate key vertical anchors by value patterns (even if labels are missing/typoed!)
    ry_nik = next((b["ry"] for b in pblocks if re.search(r"\d{16}", b["text"])), 0.22)
    ry_ttl = next(
        (b["ry"] for b in pblocks if b["ry"] < 0.70 and re.search(r"\d{2}[\-\/]\d{2}[\-\/](?:19|20)\d{2}", b["text"])),
        ry_nik + 0.12,
    )
    ry_jk = next(
        (b["ry"] for b in pblocks if re.search(r"\b(LAKI[\s\-]*LAKI|PEREMPUAN)\b", b["text"], re.IGNORECASE)),
        ry_ttl + 0.06,
    )
    ry_rtrw = next(
        (b["ry"] for b in pblocks if re.search(r"\b\d{3}\s*/\s*\d{3}\b", b["text"])),
        None,
    )
    ry_agama = next(
        (b["ry"] for b in pblocks if re.search(r"\b(ISLAM|KRISTEN|KATOLIK|KATHOLIK|HINDU|BUDDHA|KONGHUCU)\b", b["text"], re.IGNORECASE)),
        None,
    )
    ry_status = next(
        (b["ry"] for b in pblocks if re.search(r"\b(BELUM\s*KAWIN|KAWIN|CERAI\s*HIDUP|CERAI\s*MATI)\b", b["text"], re.IGNORECASE)),
        None,
    )
    ry_wni = next(
        (b["ry"] for b in pblocks if re.search(r"\b(WNI|WNA)\b", b["text"], re.IGNORECASE)),
        None,
    )

    def _pick_between(y_lo: float, y_hi: float, exclude_re: str = "") -> Optional[str]:
        cands = []
        for b in val_blocks:
            if y_lo < b["ry"] < y_hi and b["rx"] >= 0.16:
                txt = _clean_val(b["text"])
                if not txt or (exclude_re and re.search(exclude_re, txt, re.IGNORECASE)):
                    continue
                cands.append((b["ry"], b["rx"], txt))
        if not cands:
            return None
        cands.sort(key=lambda x: (x[0], x[1]))
        return cands[0][2]

    # Nama: strictly between NIK and Tempat/Tgl Lahir
    if _is_empty(fields.get("nama")):
        cand = _pick_between(ry_nik + 0.015, ry_ttl - 0.01, r"^(?:Nama|NIK|Tempat)")
        if cand:
            cand = _strip_known_label_prefix(cand, r"^Nama\s*[:;\-]*\s*")
            _set_if_empty(fields, "nama", cand.upper())

    # RT/RW: direct pattern match
    if _is_empty(fields.get("rt_rw")):
        m_rt = re.search(r"\b(\d{3}\s*/\s*\d{3})\b", full_text)
        if m_rt:
            fields["rt_rw"] = m_rt.group(1).replace(" ", "")

    # Alamat: strictly between Jenis Kelamin (or TTL) and RT/RW (or +0.12 below JK)
    if _is_empty(fields.get("alamat")):
        y_addr_hi = (ry_rtrw - 0.008) if ry_rtrw is not None else (ry_jk + 0.12)
        cand = _pick_between(ry_jk + 0.012, y_addr_hi, r"\b(LAKI|PEREMPUAN|GOL\.?\s*DARAH|RT\s*/?\s*RW)\b")
        if not cand:
            # Also look for direct Indonesian street prefix anywhere in middle band
            for b in val_blocks:
                if ry_ttl < b["ry"] < (ry_agama or 0.78) and re.search(r"\b(JL\.?|JLN\.?|JALAN|DS\.?|DESA|DSN\.?|DUSUN|KP\.?|KAMPUNG|KOMP\.?|PERUM|BLOK|GG\.?|GANG|LK\.?)\b", b["text"], re.IGNORECASE):
                    cand = b["text"]
                    break
        if cand:
            cand = _strip_known_label_prefix(cand, r"^A[l1i]amat\s*[:;\-]*\s*")
            _set_if_empty(fields, "alamat", cand.upper())

    # Kel/Desa & Kecamatan: strictly between RT/RW and Agama
    if ry_rtrw is not None and ry_agama is not None:
        mid_cands = [
            _strip_known_label_prefix(b["text"], r"^(?:Kel\s*/?\s*Desa|Kecamatan)\s*[:;\-]*\s*")
            for b in val_blocks
            if (ry_rtrw + 0.012) < b["ry"] < (ry_agama - 0.012) and b["rx"] >= 0.16
        ]
        mid_cands = [c for c in mid_cands if len(c) >= 3 and not re.search(r"^\d{3}/\d{3}$", c)]
        if len(mid_cands) >= 1:
            _set_if_empty(fields, "kel_desa", mid_cands[0].upper())
        if len(mid_cands) >= 2:
            _set_if_empty(fields, "kecamatan", mid_cands[1].upper())

    # Agama, Status Perkawinan, Pekerjaan, Kewarganegaraan, Berlaku Hingga
    if _is_empty(fields.get("agama")):
        m = re.search(r"\b(ISLAM|KRISTEN|KATOLIK|KATHOLIK|HINDU|BUDDHA|KONGHUCU)\b", full_text, re.IGNORECASE)
        if m:
            fields["agama"] = m.group(1).upper()
    if _is_empty(fields.get("status_perkawinan")):
        m = re.search(r"\b(BELUM\s*KAWIN|CERAI\s*HIDUP|CERAI\s*MATI|KAWIN)\b", full_text, re.IGNORECASE)
        if m:
            fields["status_perkawinan"] = re.sub(r"\s+", " ", m.group(1).upper())
    if _is_empty(fields.get("pekerjaan")) and ry_status is not None:
        y_pek_hi = (ry_wni - 0.01) if ry_wni is not None else (ry_status + 0.10)
        cand = _pick_between(ry_status + 0.012, y_pek_hi, r"\b(KAWIN|WNI|WNA)\b")
        if cand:
            cand = _strip_known_label_prefix(cand, r"^Pekerjaan\s*[:;\-]*\s*")
            _set_if_empty(fields, "pekerjaan", cand.upper())
    if _is_empty(fields.get("kewarganegaraan")):
        m = re.search(r"\b(WNI|WNA)\b", full_text, re.IGNORECASE)
        if m:
            fields["kewarganegaraan"] = m.group(1).upper()
    if _is_empty(fields.get("berlaku_hingga")) and re.search(r"SEUMUR\s*H[I1L]DUP", full_text, re.IGNORECASE):
        fields["berlaku_hingga"] = "SEUMUR HIDUP"


# ---------------------------------------------------------------------------
# 2. NPWP Positional Slot Engine
# ---------------------------------------------------------------------------
def _fill_npwp_positional(pblocks: List[Dict[str, Any]], fields: Dict[str, Any], full_text: str) -> None:
    if _is_empty(fields.get("no_npwp")):
        m = re.search(r"\b(\d{2}\.\d{3}\.\d{3}\.\d-\d{3}\.\d{3})\b", full_text)
        if m:
            fields["no_npwp"] = m.group(1)
    if _is_empty(fields.get("nik_npwp16")):
        m16 = re.search(r"\b(\d{4}\s?\d{4}\s?\d{4}\s?\d{4})\b", full_text)
        if m16:
            fields["nik_npwp16"] = re.sub(r"\s+", "", m16.group(1))

    ry_num = next((b["ry"] for b in pblocks if re.search(r"\d{2}\.\d{3}\.\d{3}|\d{15,16}", b["text"])), 0.25)
    ry_kpp = next((b["ry"] for b in pblocks if re.search(r"\bKPP\b", b["text"], re.IGNORECASE)), 0.82)

    below = [
        _clean_val(b["text"])
        for b in pblocks
        if (ry_num + 0.02) < b["ry"] < (ry_kpp - 0.01)
        and not re.search(r"^(?:NPWP|NPWP16|DIREKTORAT|KEMENTERIAN|TERDAFTAR)", b["text"], re.IGNORECASE)
    ]
    if below:
        _set_if_empty(fields, "nama_wajib_pajak", below[0].upper())
    if len(below) >= 2:
        _set_if_empty(fields, "alamat", ", ".join(below[1:4]).upper())
    if _is_empty(fields.get("kpp")):
        m_kpp = re.search(r"(KPP\s+[A-Z0-9\s\.\-]{3,40})", full_text, re.IGNORECASE)
        if m_kpp:
            fields["kpp"] = m_kpp.group(1).strip().upper()
    if _is_empty(fields.get("tanggal_terdaftar")):
        m_dt = re.search(r"\b(\d{2}[\-\/]\d{2}[\-\/](?:19|20)\d{2})\b", full_text)
        if m_dt:
            fields["tanggal_terdaftar"] = m_dt.group(1)


# ---------------------------------------------------------------------------
# 3. Kartu Keluarga (KK) Positional Slot Engine (Left & Right Metadata Columns)
# ---------------------------------------------------------------------------
def _fill_kk_positional(pblocks: List[Dict[str, Any]], fields: Dict[str, Any], full_text: str) -> None:
    if _is_empty(fields.get("no_kk")):
        m_kk = re.search(r"\b(\d{16})\b", full_text)
        if m_kk:
            fields["no_kk"] = m_kk.group(1)

    # Upper header block (between No. KK and table header "Nama Lengkap / NIK")
    ry_tbl = next((b["ry"] for b in pblocks if re.search(r"NAMA\s+LENGKAP|JENIS\s+KELAMIN", b["text"], re.IGNORECASE) and b["ry"] > 0.20), 0.42)
    ry_kk = next((b["ry"] for b in pblocks if re.search(r"\d{16}", b["text"]) and b["ry"] < 0.25), 0.10)

    left_vals = [
        _strip_known_label_prefix(b["text"], r"^(?:Nama\s*Kepala\s*Keluarga|Alamat|RT\s*/?\s*RW|Kode\s*Pos)\s*[:;\-]*\s*")
        for b in pblocks
        if (ry_kk + 0.02) < b["ry"] < (ry_tbl - 0.01) and 0.14 <= b["rx"] < 0.50
    ]
    left_vals = [v for v in left_vals if len(v) >= 2]
    if len(left_vals) >= 1:
        _set_if_empty(fields, "nama_kepala_keluarga", left_vals[0].upper())
    if len(left_vals) >= 2:
        _set_if_empty(fields, "alamat", left_vals[1].upper())
    if _is_empty(fields.get("rt_rw")):
        m_rt = re.search(r"\b(\d{3}\s*/\s*\d{3})\b", full_text)
        if m_rt:
            fields["rt_rw"] = m_rt.group(1).replace(" ", "")
    if _is_empty(fields.get("kode_pos")):
        m_kp = re.search(r"\b([1-9]\d{4})\b", full_text)
        if m_kp:
            fields["kode_pos"] = m_kp.group(1)

    right_vals = [
        _strip_known_label_prefix(b["text"], r"^(?:Desa\s*/?\s*Kelurahan|Kecamatan|Kabupaten\s*/?\s*Kota|Provinsi)\s*[:;\-]*\s*")
        for b in pblocks
        if (ry_kk + 0.02) < b["ry"] < (ry_tbl - 0.01) and b["rx"] >= 0.62
    ]
    right_vals = [v for v in right_vals if len(v) >= 3]
    for idx, key in enumerate(("desa_kelurahan", "kecamatan", "kabupaten_kota", "provinsi")):
        if idx < len(right_vals):
            _set_if_empty(fields, key, right_vals[idx].upper())


# ---------------------------------------------------------------------------
# 4. SIM Positional Slot Engine
# ---------------------------------------------------------------------------
def _fill_sim_positional(pblocks: List[Dict[str, Any]], fields: Dict[str, Any], full_text: str) -> None:
    if _is_empty(fields.get("no_sim")):
        m = re.search(r"\b(\d{4}[\-\s]?\d{4}[\-\s]?\d{6}|\d{12,16})\b", full_text)
        if m:
            fields["no_sim"] = m.group(1)
    if _is_empty(fields.get("golongan_sim")):
        m = re.search(r"\bSIM\s*(A|B\s*I{1,2}|C|D)\b", full_text, re.IGNORECASE)
        if m:
            fields["golongan_sim"] = f"SIM {m.group(1).upper().replace(' ', '')}"
    if _is_empty(fields.get("tempat_tgl_lahir")):
        m = re.search(r"([A-Z][A-Z\s]{2,25}),\s*(\d{2}[\-\/]\d{2}[\-\/](?:19|20)\d{2})", full_text, re.IGNORECASE)
        if m:
            fields["tempat_tgl_lahir"] = f"{m.group(1).strip().upper()}, {m.group(2)}"
    if _is_empty(fields.get("jenis_kelamin")):
        m = re.search(r"\b(PRIA|WANITA|LAKI[\s\-]*LAKI|PEREMPUAN)\b", full_text, re.IGNORECASE)
        if m:
            fields["jenis_kelamin"] = m.group(1).upper()
    if _is_empty(fields.get("berlaku_hingga")):
        dates = re.findall(r"\b(\d{2}[\-\/]\d{2}[\-\/](?:20\d{2}))\b", full_text)
        if dates:
            fields["berlaku_hingga"] = dates[-1]


# ---------------------------------------------------------------------------
# 5. Kartu Indonesia Sehat / BPJS Kesehatan Positional Slot Engine
# ---------------------------------------------------------------------------
def _fill_kis_positional(pblocks: List[Dict[str, Any]], fields: Dict[str, Any], full_text: str) -> None:
    if _is_empty(fields.get("nomor_kartu")):
        m = re.search(r"\b(\d{13})\b", full_text)
        if m:
            fields["nomor_kartu"] = m.group(1)
    if _is_empty(fields.get("nik")):
        m = re.search(r"\b(\d{16})\b", full_text)
        if m:
            fields["nik"] = m.group(1)
    if _is_empty(fields.get("tanggal_lahir")):
        m = re.search(r"\b(\d{2}[\-\/]\d{2}[\-\/](?:19|20)\d{2})\b", full_text)
        if m:
            fields["tanggal_lahir"] = m.group(1)
    if _is_empty(fields.get("kelas_rawat")):
        m = re.search(r"\b(KELAS\s*(?:I{1,3}|[123])|PBI\s*(?:APBN|APBD)?)\b", full_text, re.IGNORECASE)
        if m:
            fields["kelas_rawat"] = m.group(1).upper()

    ry_card = next((b["ry"] for b in pblocks if re.search(r"\d{13}", b["text"])), 0.25)
    ry_dob = next((b["ry"] for b in pblocks if re.search(r"\d{2}[\-\/]\d{2}[\-\/](?:19|20)\d{2}", b["text"])), 0.60)
    ry_nik = next((b["ry"] for b in pblocks if re.search(r"\d{16}", b["text"])), 0.68)

    mid = [
        _strip_known_label_prefix(b["text"], r"^(?:Nama|Alamat)\s*[:;\-]*\s*")
        for b in pblocks
        if (ry_card + 0.02) < b["ry"] < (ry_dob - 0.01) and b["rx"] >= 0.22
    ]
    mid = [v for v in mid if len(v) >= 3 and not re.search(r"^(?:Nomor\s*Kartu|Tanggal\s*Lahir)", v, re.IGNORECASE)]
    if len(mid) >= 1:
        _set_if_empty(fields, "nama", mid[0].upper())
    if len(mid) >= 2:
        _set_if_empty(fields, "alamat", ", ".join(mid[1:3]).upper())

    faskes_cands = [
        _strip_known_label_prefix(b["text"], r"^Faskes\s*Tingkat\s*[I1]\s*[:;\-]*\s*")
        for b in pblocks
        if b["ry"] > (ry_nik + 0.01) and b["rx"] >= 0.22
        and not re.search(r"^(?:KELAS|PBI|BPJS|KARTU)", b["text"], re.IGNORECASE)
    ]
    if faskes_cands:
        _set_if_empty(fields, "faskes_tingkat_i", faskes_cands[0].upper())


# ---------------------------------------------------------------------------
# 6. STNK Positional Slot Engine
# ---------------------------------------------------------------------------
def _fill_stnk_positional(pblocks: List[Dict[str, Any]], fields: Dict[str, Any], full_text: str) -> None:
    if _is_empty(fields.get("no_registrasi")):
        m = re.search(r"\b([A-Z]{1,2}\s?\d{1,4}\s?[A-Z]{1,3})\b", full_text)
        if m:
            fields["no_registrasi"] = re.sub(r"\s+", " ", m.group(1).upper())
    if _is_empty(fields.get("no_rangka")):
        m = re.search(r"\b([A-HJ-NPR-Z0-9]{17})\b", full_text)
        if m:
            fields["no_rangka"] = m.group(1).upper()
    if _is_empty(fields.get("merk")):
        m = re.search(r"\b(HONDA|TOYOTA|DAIHATSU|MITSUBISHI|SUZUKI|YAMAHA|KAWASAKI|HINO|ISUZU|NISSAN|HYUNDAI|WULING|MAZDA|MERCEDES[\-\s]?BENZ|BMW)\b", full_text, re.IGNORECASE)
        if m:
            fields["merk"] = m.group(1).upper()
    if _is_empty(fields.get("bahan_bakar")):
        m = re.search(r"\b(BENS[I1]N|S[O0]LAR|LISTRIK|HYBRID)\b", full_text, re.IGNORECASE)
        if m:
            fields["bahan_bakar"] = m.group(1).upper().replace("1", "I").replace("0", "O")
    if _is_empty(fields.get("warna_tnkb")):
        m = re.search(r"\b(H[I1]TAM|PUT[I1]H|KUN[I1]NG|MER[A4]H)\b", full_text, re.IGNORECASE)
        if m:
            fields["warna_tnkb"] = m.group(1).upper().replace("1", "I").replace("4", "A")
    if _is_empty(fields.get("isi_silinder")):
        m = re.search(r"\b(\d{2,4}\s*CC)\b", full_text, re.IGNORECASE)
        if m:
            fields["isi_silinder"] = m.group(1).upper()
    if _is_empty(fields.get("tahun_pembuatan")):
        m = re.search(r"\b((?:199|20[012])\d)\b", full_text)
        if m:
            fields["tahun_pembuatan"] = m.group(1)


# ---------------------------------------------------------------------------
# 7. Paspor MRZ Mathematical Decoder (Anchor-Free!)
# ---------------------------------------------------------------------------
def _fill_paspor_positional(pblocks: List[Dict[str, Any]], fields: Dict[str, Any], full_text: str) -> None:
    lines = [ln.strip().replace(" ", "") for ln in full_text.splitlines() if ln.strip()]
    mrz1 = next((ln for ln in lines if ln.startswith("P<") and len(ln) >= 28), None)
    mrz2 = next((ln for ln in lines if re.match(r"^[A-Z0-9<]{9}\d[A-Z]{3}\d{6}\d[MF<]\d{6}\d", ln)), None)

    if mrz1:
        _set_if_empty(fields, "jenis_paspor", "P")
        _set_if_empty(fields, "kode_negara", mrz1[2:5].replace("<", ""))
        raw_name = mrz1[5:].replace("<<", " ").replace("<", " ")
        raw_name = re.sub(r"\s+", " ", raw_name).strip()
        if raw_name:
            _set_if_empty(fields, "nama_lengkap", raw_name)

    if mrz2:
        pno = mrz2[0:9].replace("<", "")
        nat = mrz2[10:13].replace("<", "")
        dob_yy, dob_mm, dob_dd = mrz2[13:15], mrz2[15:17], mrz2[17:19]
        sex = "PEREMPUAN" if mrz2[20] == "F" else ("LAKI-LAKI" if mrz2[20] == "M" else "")
        exp_yy, exp_mm, exp_dd = mrz2[21:23], mrz2[23:25], mrz2[25:27]
        _set_if_empty(fields, "no_paspor", pno)
        _set_if_empty(fields, "kewarganegaraan", "INDONESIA" if nat == "IDN" else nat)
        if dob_yy.isdigit() and dob_mm.isdigit() and dob_dd.isdigit():
            yr = (2000 + int(dob_yy)) if int(dob_yy) <= 26 else (1900 + int(dob_yy))
            _set_if_empty(fields, "tanggal_lahir", f"{dob_dd}-{dob_mm}-{yr:04d}")
        if sex:
            _set_if_empty(fields, "jenis_kelamin", sex)
        if exp_yy.isdigit() and exp_mm.isdigit() and exp_dd.isdigit():
            _set_if_empty(fields, "tanggal_habis_berlaku", f"{exp_dd}-{exp_mm}-20{exp_yy}")


# ---------------------------------------------------------------------------
# Unified Entry Point
# ---------------------------------------------------------------------------
def apply_fixed_layout_fallback(
    doc_type: str,
    blocks: List[Dict[str, Any]],
    parsed_result: Dict[str, Any],
) -> Dict[str, Any]:
    """Non-destructively fill any missing fields on fixed-structure Indonesian documents."""
    dtype = (doc_type or "").strip().lower()
    if dtype not in FIXED_LAYOUT_DOC_TYPES or not isinstance(parsed_result, dict):
        return parsed_result

    fields = parsed_result.setdefault("fields", {})
    if not isinstance(fields, dict):
        return parsed_result

    pblocks = _extract_positioned_blocks(blocks)
    full_text = "\n".join(str(b.get("text") or "").strip() for b in (blocks or []) if b.get("text"))

    if dtype == "ktp":
        _fill_ktp_positional(pblocks, fields, full_text)
    elif dtype == "npwp":
        _fill_npwp_positional(pblocks, fields, full_text)
    elif dtype == "kk":
        _fill_kk_positional(pblocks, fields, full_text)
    elif dtype == "sim":
        _fill_sim_positional(pblocks, fields, full_text)
    elif dtype == "kartu_indonesia_sehat":
        _fill_kis_positional(pblocks, fields, full_text)
    elif dtype == "stnk":
        _fill_stnk_positional(pblocks, fields, full_text)
    elif dtype == "paspor":
        _fill_paspor_positional(pblocks, fields, full_text)

    parsed_result["detected_fields_count"] = sum(1 for v in fields.values() if not _is_empty(v))
    return parsed_result
