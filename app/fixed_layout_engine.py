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

    # 3) Collect value column blocks, excluding right-side photo/issue-city area (rx > 0.66 & ry > 0.50)
    val_blocks = [
        b for b in pblocks
        if not _KTP_LABEL_WORDS.match(b["text"])
        and not (b["rx"] > 0.66 and b["ry"] > 0.50)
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
            if y_lo < b["ry"] < y_hi:
                raw_t = b["text"].strip()
                # If block starts on left side (rx < 0.16), only accept merged "LabelTypo : Value" lines
                if b["rx"] < 0.16:
                    if ":" in raw_t:
                        raw_t = raw_t.split(":", 1)[1].strip()
                    else:
                        continue
                txt = _clean_val(raw_t)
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

    # Alamat: strictly between Jenis Kelamin and RT/RW (even if label 'Alamat' is severely typoed like 'Kiamat : KRAJANI')
    _KTP_NON_ADDR_RE = re.compile(
        r"\b(KARYAWAN\s*SWASTA|KARYAWANSWASTA|WIRASWASTA|PELAJAR|MAHASISWA|MENGURUS\s*RUMAH\s*TANGGA|"
        r"BELUM\s*/?\s*TIDAK\s*BEKERJA|PEGAWAI\s*NEGERI|PNS|TNI|POLRI|PETANI|BURUH|ISLAM|KRISTEN|KATOLIK|"
        r"HINDU|BUDDHA|BELUM\s*KAWIN|KAWIN|CERAI|WNI|WNA|SEUMUR\s*HIDUP|LAKI[\s\-]*LAKI|PEREMPUAN)\b",
        re.IGNORECASE,
    )
    if not _is_empty(fields.get("alamat")) and _KTP_NON_ADDR_RE.search(str(fields["alamat"])):
        fields["alamat"] = None

    if _is_empty(fields.get("alamat")):
        y_addr_hi = (ry_rtrw - 0.008) if ry_rtrw is not None else (ry_jk + 0.12)
        cand = _pick_between(ry_jk + 0.010, y_addr_hi, r"\b(LAKI|PEREMPUAN|GOL\.?\s*DARAH|RT\s*/?\s*RW)\b")
        if not cand:
            # Fallback line-order extraction from full_text: line strictly between Jenis Kelamin and RT/RW
            raw_lines = [ln.strip() for ln in full_text.splitlines() if ln.strip()]
            idx_jk = next((i for i, ln in enumerate(raw_lines) if re.search(r"\b(LAKI[\s\-]*LAKI|PEREMPUAN)\b", ln, re.IGNORECASE)), -1)
            idx_rt = next((i for i, ln in enumerate(raw_lines) if re.search(r"\b\d{3}\s*/\s*\d{3}\b", ln)), -1)
            if idx_jk >= 0 and idx_rt > idx_jk + 1:
                mid_ln = raw_lines[idx_jk + 1]
                cand = mid_ln.split(":", 1)[1].strip() if ":" in mid_ln else mid_ln
        if not cand:
            # Direct Indonesian street/village prefix anywhere in middle band
            for b in val_blocks:
                if ry_ttl < b["ry"] < (ry_agama or 0.78) and re.search(r"\b(JL\.?|JLN\.?|JALAN|DS\.?|DESA|DSN\.?|DUSUN|KP\.?|KAMPUNG|KOMP\.?|PERUM|BLOK|GG\.?|GANG|LK\.?|KRAJAN)\b", b["text"], re.IGNORECASE):
                    cand = b["text"].split(":", 1)[1].strip() if ":" in b["text"] else b["text"]
                    break
        if cand:
            cand = _strip_known_label_prefix(cand, r"^[A-Za-z]{3,8}\s*[:;\-]+\s*")
            if cand and not _KTP_NON_ADDR_RE.search(cand):
                _set_if_empty(fields, "alamat", cand.upper())

    # Kel/Desa & Kecamatan: strictly between RT/RW and Agama
    if ry_rtrw is not None and ry_agama is not None:
        mid_cands = []
        for b in val_blocks:
            if (ry_rtrw + 0.010) < b["ry"] < (ry_agama - 0.010):
                t = b["text"].strip()
                if b["rx"] < 0.16:
                    if ":" in t:
                        t = t.split(":", 1)[1].strip()
                    else:
                        continue
                c = _strip_known_label_prefix(t, r"^(?:Kel\s*/?\s*Desa|Kecamatan)\s*[:;\-]*\s*")
                if len(c) >= 3 and not re.search(r"^\d{3}/\d{3}$", c):
                    mid_cands.append(c)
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
        cand = _pick_between(ry_status + 0.010, y_pek_hi, r"\b(KAWIN|WNI|WNA)\b")
        if cand:
            cand = _strip_known_label_prefix(cand, r"^Pekerjaan\s*[:;\-]*\s*")
            _set_if_empty(fields, "pekerjaan", cand.upper())

    # Clean Pekerjaan: strip trailing issue-city name (below photo, same Y-band) & normalize standard Dukcapil job spacing
    if not _is_empty(fields.get("pekerjaan")):
        pek = str(fields["pekerjaan"]).strip().upper()
        kab_raw = str(fields.get("kabupaten_kota") or "").strip().upper()
        kab_clean = re.sub(r"^(?:KABUPATEN|KOTA|KAB\.?)\s+", "", kab_raw).strip()
        for city_tok in {kab_clean, kab_clean.replace(" ", "")}:
            if city_tok and len(city_tok) >= 4:
                # Strip exact or space-split city name at end of pekerjaan (e.g. "KARYAWAN SWASTA TEM ANGGUNG")
                pat = r"\s+" + r"\s*".join(re.escape(ch) for ch in city_tok.replace(" ", "")) + r"\s*$"
                pek = re.sub(pat, "", pek, flags=re.IGNORECASE).strip()
        pek = re.sub(r"\s+\d{2}[\-\/]\d{2}[\-\/]\d{4}\s*$", "", pek).strip()
        _JOB_SPACE_FIX = {
            "KARYAWANSWASTA": "KARYAWAN SWASTA",
            "MENGURUSRUMAHTANGGA": "MENGURUS RUMAH TANGGA",
            "PELAJARMAHASISWA": "PELAJAR/MAHASISWA",
            "BELUMTIDAKBEKERJA": "BELUM/TIDAK BEKERJA",
            "PEGAWAINEGERISIPIL": "PEGAWAI NEGERI SIPIL",
            "BURUHHARIANLEPAS": "BURUH HARIAN LEPAS",
            "KARYAWANBUMN": "KARYAWAN BUMN",
            "KARYAWANBUMD": "KARYAWAN BUMD",
            "KARYAWANHONORER": "KARYAWAN HONORER",
        }
        pek_compact = re.sub(r"[^A-Z]", "", pek)
        if pek_compact in _JOB_SPACE_FIX:
            pek = _JOB_SPACE_FIX[pek_compact]
        fields["pekerjaan"] = pek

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
    from app.parsers import is_npwp_watermark_noise

    clean_blocks = [b for b in pblocks if not is_npwp_watermark_noise(b["text"])]
    clean_text = "\n".join(b["text"] for b in clean_blocks)

    if _is_empty(fields.get("no_npwp")):
        m = re.search(r"(?<!\d)(\d{2}\.\d{3}\.\d{3}\.\d-\d{3}\.\d{3})(?!\d)", clean_text)
        if m:
            fields["no_npwp"] = m.group(1)
    if _is_empty(fields.get("nik_npwp16")):
        m16 = re.search(r"\b(\d{4}\s?\d{4}\s?\d{4}\s?\d{4})\b", clean_text)
        if m16:
            fields["nik_npwp16"] = re.sub(r"\s+", "", m16.group(1))

    ry_npwp = next((b["ry"] for b in clean_blocks if re.search(r"\d{2}\.\d{3}\.\d{3}", b["text"])), 0.25)
    ry_nik = next((b["ry"] for b in clean_blocks if re.search(r"\bNIK\b|\d{16}", b["text"], re.IGNORECASE)), None)
    ry_kpp = next((b["ry"] for b in clean_blocks if re.search(r"\bKPP\b", b["text"], re.IGNORECASE)), 0.92)

    _addr_cue = re.compile(r"\b(?:JL\.?|JLN\.?|JALAN|KP\.?|KEL\.?|KEC\.?|RT|RW|NO\.\s*\d|BLOK|JAKARTA|BANDUNG|SURABAYA|KAB\.?|KOTA)\b", re.IGNORECASE)

    # Nama Wajib Pajak sits strictly between NPWP line and NIK line (or address cue)
    y_name_hi = (ry_nik - 0.01) if (ry_nik is not None and ry_nik > ry_npwp) else (ry_kpp - 0.01)
    name_cands = [
        _clean_val(b["text"])
        for b in clean_blocks
        if (ry_npwp + 0.015) < b["ry"] < y_name_hi
        and not re.search(r"^(?:NPWP|NPWP16|NIK|DIREKTORAT|KEMENTERIAN|TERDAFTAR)", b["text"], re.IGNORECASE)
        and not _addr_cue.search(b["text"])
    ]
    if name_cands:
        _set_if_empty(fields, "nama_wajib_pajak", name_cands[0].upper())

    # Alamat sits after NIK (or after Nama) and before KPP
    y_addr_lo = (ry_nik + 0.015) if (ry_nik is not None and ry_nik > ry_npwp) else (ry_npwp + 0.08)
    addr_cands = [
        _clean_val(b["text"])
        for b in clean_blocks
        if y_addr_lo < b["ry"] < (ry_kpp - 0.005)
        and not re.search(r"^(?:NPWP|NPWP16|NIK|KPP|TERDAFTAR)", b["text"], re.IGNORECASE)
        and not re.search(r"\d{16}", b["text"])
    ]
    if addr_cands:
        _set_if_empty(fields, "alamat", ", ".join(addr_cands[:4]).upper())

    if _is_empty(fields.get("kpp")):
        m_kpp = re.search(r"(KPP\s+[A-Z0-9\s\.\-]{3,40})", clean_text, re.IGNORECASE)
        if m_kpp:
            fields["kpp"] = m_kpp.group(1).strip().upper()
    if _is_empty(fields.get("tanggal_terdaftar")):
        m_dt = re.search(r"\b(\d{2}[\-\/]\d{2}[\-\/](?:19|20)\d{2})\b", clean_text)
        if m_dt:
            fields["tanggal_terdaftar"] = m_dt.group(1)


# ---------------------------------------------------------------------------
# 3. Kartu Keluarga (KK) Positional Slot Engine (Old & New KK + 38 Provinces)
# ---------------------------------------------------------------------------
_ID_PROVINCES_38 = (
    "ACEH", "SUMATERA UTARA", "SUMATERA BARAT", "RIAU", "KEPULAUAN RIAU", "JAMBI",
    "SUMATERA SELATAN", "KEPULAUAN BANGKA BELITUNG", "BENGKULU", "LAMPUNG",
    "DKI JAKARTA", "BANTEN", "JAWA BARAT", "JAWA TENGAH", "DI YOGYAKARTA", "JAWA TIMUR",
    "BALI", "NUSA TENGGARA BARAT", "NUSA TENGGARA TIMUR",
    "KALIMANTAN BARAT", "KALIMANTAN TENGAH", "KALIMANTAN SELATAN", "KALIMANTAN TIMUR", "KALIMANTAN UTARA",
    "SULAWESI UTARA", "GORONTALO", "SULAWESI TENGAH", "SULAWESI BARAT", "SULAWESI SELATAN", "SULAWESI TENGGARA",
    "MALUKU", "MALUKU UTARA",
    "PAPUA", "PAPUA BARAT", "PAPUA SELATAN", "PAPUA TENGAH", "PAPUA PEGUNUNGAN", "PAPUA BARAT DAYA",
)
_KK_LABEL_GARBAGE_RE = re.compile(
    r"^(?:KODE\s*P[EO]S|SATER\s*/\s*KOTA|KABUPATEN\s*/\s*KOTA|KAB\.?\s*/\s*KOTA|DESA\s*/\s*KELURA\w*|"
    r"NAMA\s*KEP[AE]LA\w*|RT\s*/\s*RW|PROVIN[SC]I|KECAMATAN|ALAMAT|JASIS|JENIS\s*KELAMIN|"
    r"HAMA\s*LANGLAP|NAMA\s*LENGKAP|TEMP[AI]T\s*LA[BH]IR|JENILA\s*PATUGAN)$",
    re.IGNORECASE,
)


def _is_kk_garbage(val: Any) -> bool:
    s = _clean_val(str(val or ""))
    if not s:
        return True
    if _KK_LABEL_GARBAGE_RE.match(s):
        return True
    if re.fullmatch(r"\d{1,4}", s):
        return True
    return False


def _match_province_38(txt: str) -> Optional[str]:
    norm = re.sub(r"[^A-Z\s]", " ", _clean_val(txt).upper())
    norm = re.sub(r"\s+", " ", norm).strip()
    for prov in _ID_PROVINCES_38:
        if prov in norm:
            return prov
    return None


def _clean_kk_region_val(txt: str) -> str:
    s = _clean_val(txt)
    # Strip stray single-letter OCR colon/bullet prefix like "E LUWU TIHUR" or ": SULAWESI SELATAN"
    s = re.sub(r"^[EILF:\-]\s+(?=[A-Z]{3,})", "", s).strip()
    s = re.sub(r"\bTIHUR\b", "TIMUR", s, flags=re.IGNORECASE)
    s = re.sub(r"\bBAR4T\b", "BARAT", s, flags=re.IGNORECASE)
    s = re.sub(r"\bSELAT4N\b", "SELATAN", s, flags=re.IGNORECASE)
    s = re.sub(r"\bUTAR4\b", "UTARA", s, flags=re.IGNORECASE)
    return s.upper()


def _fill_kk_positional(pblocks: List[Dict[str, Any]], fields: Dict[str, Any], full_text: str) -> None:
    # 0) Sanitize blatantly invalid / label-garbage values produced by primary parser on noisy scans
    if not _is_empty(fields.get("rt_rw")) and not re.fullmatch(r"\d{1,3}\s*/\s*\d{1,3}", str(fields["rt_rw"]).strip()):
        fields["rt_rw"] = None
    if not _is_empty(fields.get("kode_pos")) and not re.fullmatch(r"[1-9]\d{4}", str(fields["kode_pos"]).strip()):
        fields["kode_pos"] = None
    for fk in ("provinsi", "kabupaten_kota", "kecamatan", "desa_kelurahan", "alamat"):
        if not _is_empty(fields.get(fk)) and _is_kk_garbage(fields.get(fk)):
            fields[fk] = None

    if _is_empty(fields.get("no_kk")):
        m_kk = re.search(r"(?<!\d)(\d{16})(?!\d)", full_text)
        if m_kk:
            fields["no_kk"] = m_kk.group(1)

    # Strict table header stop boundary (including typoed table headers like "Hama Langlap", "Tempit Labir")
    ry_tbl = next(
        (
            b["ry"]
            for b in pblocks
            if b["ry"] > 0.14
            and re.search(
                r"(?:NAMA|HAMA)\s+L[AE]NG[KL]AP|JENIS\s+KELAMIN|TEMP[AEI]T\s+LA[BH]IR|JENILA\s+PATUGAN",
                b["text"],
                re.IGNORECASE,
            )
        ),
        0.26,
    )
    ry_kk = next((b["ry"] for b in pblocks if re.search(r"\d{16}", b["text"]) and b["ry"] < 0.22), 0.10)

    hdr_blocks = [b for b in pblocks if (ry_kk + 0.01) < b["ry"] < (ry_tbl - 0.008)]

    # 1) Match 38 Indonesian Provinces directly from header blocks
    for b in hdr_blocks:
        prov = _match_province_38(b["text"])
        if prov:
            fields["provinsi"] = prov
            break

    # 2) Detect Old KK layout (Desa/Kelurahan on left OR Kode Pos on right) vs New KK layout
    is_old_kk = any(
        (re.search(r"DESA\s*/\s*KELURA", b["text"], re.IGNORECASE) and b["rx"] < 0.45)
        or (re.search(r"KODE\s*P[EO]S", b["text"], re.IGNORECASE) and b["rx"] > 0.55)
        for b in hdr_blocks
    )

    # 3) Right-side value column (strictly right of right-column labels: rx >= 0.72)
    right_vals = []
    for b in sorted(hdr_blocks, key=lambda x: x["ry"]):
        if b["rx"] < 0.72:
            continue
        cleaned = _clean_kk_region_val(
            _strip_known_label_prefix(
                b["text"],
                r"^(?:Desa\s*/?\s*Kelurahan|Kecamatan|Kabupaten\s*/?\s*Kota|Kode\s*P[eo]s|Provinsi)\s*[:;\-]*\s*",
            )
        )
        if not cleaned or _is_kk_garbage(cleaned):
            continue
        if _match_province_38(cleaned):
            fields["provinsi"] = _match_province_38(cleaned)
            continue
        if re.fullmatch(r"[1-9]\d{4}", cleaned):
            _set_if_empty(fields, "kode_pos", cleaned)
            continue
        right_vals.append(cleaned)

    if is_old_kk:
        # Old KK right column: Row 1 = Kecamatan, Row 2 = Kabupaten/Kota, Row 3 = Kode Pos, Row 4 = Provinsi
        if len(right_vals) >= 1:
            _set_if_empty(fields, "kecamatan", right_vals[0])
        if len(right_vals) >= 2:
            _set_if_empty(fields, "kabupaten_kota", right_vals[1])
    else:
        # New KK right column: Desa/Kelurahan, Kecamatan, Kabupaten/Kota, Provinsi
        for idx, key in enumerate(("desa_kelurahan", "kecamatan", "kabupaten_kota")):
            if idx < len(right_vals):
                _set_if_empty(fields, key, right_vals[idx])

    # 4) Left-side value column (strictly right of left labels: 0.16 <= rx < 0.50)
    left_vals = []
    for b in sorted(hdr_blocks, key=lambda x: x["ry"]):
        if not (0.16 <= b["rx"] < 0.50):
            continue
        cleaned = _clean_val(
            _strip_known_label_prefix(
                b["text"],
                r"^(?:Nama\s*Kep[ae]la\s*Keluarga|Alamat|RT\s*/?\s*RW|Desa\s*/?\s*Kelurahan|Kode\s*Pos)\s*[:;\-]*\s*",
            )
        )
        if not cleaned or _is_kk_garbage(cleaned):
            continue
        if re.fullmatch(r"\d{1,3}\s*/\s*\d{1,3}", cleaned):
            _set_if_empty(fields, "rt_rw", cleaned.replace(" ", ""))
            continue
        if re.fullmatch(r"[1-9]\d{4}", cleaned):
            _set_if_empty(fields, "kode_pos", cleaned)
            continue
        left_vals.append((b["ry"], cleaned.upper()))

    # Assign left_vals smartly: if ry is closer to Nama Kepala Keluarga row vs Alamat row
    ry_nkk_lbl = next((b["ry"] for b in hdr_blocks if re.search(r"KEP[AE]LA\s*KELUARGA", b["text"], re.IGNORECASE)), ry_kk + 0.03)
    for ry_v, val_v in left_vals:
        if abs(ry_v - ry_nkk_lbl) <= 0.010 and _is_empty(fields.get("nama_kepala_keluarga")):
            fields["nama_kepala_keluarga"] = val_v
        elif _is_empty(fields.get("alamat")):
            fields["alamat"] = val_v
        elif is_old_kk and _is_empty(fields.get("desa_kelurahan")):
            fields["desa_kelurahan"] = val_v

    # 5) Strict pattern fallback for RT/RW & Kode Pos in header only
    hdr_text = "\n".join(b["text"] for b in hdr_blocks)
    if _is_empty(fields.get("rt_rw")):
        m_rt = re.search(r"\b(\d{3}\s*/\s*\d{3})\b", hdr_text)
        if m_rt:
            fields["rt_rw"] = m_rt.group(1).replace(" ", "")
    if _is_empty(fields.get("kode_pos")):
        m_kp = re.search(r"(?<!\d)([1-9]\d{4})(?!\d)", hdr_text)
        if m_kp:
            fields["kode_pos"] = m_kp.group(1)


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
# 7. Paspor MRZ Mathematical Decoder + Visual Biodata Grid (Anchor-Tolerant!)
# ---------------------------------------------------------------------------
_PASPOR_DATE_RE = re.compile(
    r"\b(\d{1,2}\s*(?:JAN|FEB|MAR|APR|MEI|MAY|JUN|JUL|AGU|AUG|SEP|OKT|OCT|NOV|DES|DEC)\s*(?:19|20)\d{2})\b",
    re.IGNORECASE,
)


def _format_paspor_date(raw: str) -> str:
    m = re.match(r"^\s*(\d{1,2})\s*([A-Za-z]{3})\s*((?:19|20)\d{2})\s*$", raw.strip())
    if not m:
        return raw.strip().upper()
    return f"{int(m.group(1)):02d} {m.group(2).upper()} {m.group(3)}"


def _fill_paspor_positional(pblocks: List[Dict[str, Any]], fields: Dict[str, Any], full_text: str) -> None:
    # 0) Clean bogus label-bleed values from primary parser before MRZ & positional extraction
    if not _is_empty(fields.get("no_reg")) and not re.search(r"\d", str(fields["no_reg"])):
        fields["no_reg"] = None
    if not _is_empty(fields.get("jenis_kelamin")):
        jk_up = str(fields["jenis_kelamin"]).strip().upper()
        if jk_up not in ("LAKI-LAKI", "PEREMPUAN", "L", "P", "M", "F", "L/M", "P/F"):
            fields["jenis_kelamin"] = None
    if not _is_empty(fields.get("tempat_lahir")):
        if re.search(r"\b(?:PLACE|BIRTH|TEMPAT|LAHIR|KELAMIN|KALAMIN|SEX|DATE|ISSUE|EXPIR|BERLAKU)\b", str(fields["tempat_lahir"]), re.IGNORECASE):
            fields["tempat_lahir"] = None
    if not _is_empty(fields.get("kantor_imigrasi")):
        if re.search(r"\b(?:KANTOR|ISSUING|OFFICE|MENGELUARKAN|BERLAKU|EXPIR)\b", str(fields["kantor_imigrasi"]), re.IGNORECASE):
            fields["kantor_imigrasi"] = None

    lines = [ln.strip().replace(" ", "") for ln in full_text.splitlines() if ln.strip()]

    # 1) MRZ Line 1 & Line 2 (supports ALL RI passport types: P=Biasa/e-Paspor, D=Dinas/Diplomatik, S=SPLP)
    mrz1 = next((ln for ln in lines if re.match(r"^[PDS][<A-Z0-9]", ln) and ln.count("<") >= 5 and len(ln) >= 26), None)
    mrz2 = next(
        (
            ln
            for ln in lines
            if len(ln) >= 26
            and re.match(r"^[A-Z0-9<]{9}[0-9O<][A-Z0-9]{3}[0-9O]{6}[0-9O][MF<][0-9O]{6}[0-9O]", ln)
        ),
        None,
    )

    # Priority #1 Authoritative ICAO MRZ (directly overwrites noisy regex parser values!)
    if mrz1:
        fields["mrz_line_1"] = mrz1
        fields["jenis_paspor"] = mrz1[0] if mrz1[0] in ("P", "D", "S") else "P"
        cc = mrz1[2:5].replace("<", "").replace("1", "I").replace("0", "O")
        fields["kode_negara"] = "IDN" if cc in ("IDN", "ODN", "IDM") else cc
        raw_name = mrz1[5:].replace("<<", " ").replace("<", " ")
        raw_name = re.sub(r"\s+", " ", raw_name).strip()
        if raw_name:
            fields["nama_lengkap"] = raw_name

    if mrz2:
        fields["mrz_line_2"] = mrz2
        pno = mrz2[0:9].replace("<", "")
        nat = mrz2[10:13].replace("<", "").replace("1", "I").replace("0", "O")
        if nat in ("ODN", "IDM"):
            nat = "IDN"
        dob_raw = mrz2[13:19].replace("O", "0")
        dob_yy, dob_mm, dob_dd = dob_raw[0:2], dob_raw[2:4], dob_raw[4:6]
        sex = "PEREMPUAN" if mrz2[20] == "F" else ("LAKI-LAKI" if mrz2[20] == "M" else "")
        exp_raw = mrz2[21:27].replace("O", "0")
        exp_yy, exp_mm, exp_dd = exp_raw[0:2], exp_raw[2:4], exp_raw[4:6]
        if pno:
            fields["no_paspor"] = pno
        if nat:
            fields["kode_negara"] = nat
            fields["kewarganegaraan"] = "INDONESIA" if nat == "IDN" else nat
        if dob_yy.isdigit() and dob_mm.isdigit() and dob_dd.isdigit():
            yr = (2000 + int(dob_yy)) if int(dob_yy) <= 26 else (1900 + int(dob_yy))
            fields["tanggal_lahir"] = f"{dob_dd}-{dob_mm}-{yr:04d}"
        if sex:
            fields["jenis_kelamin"] = sex
        if exp_yy.isdigit() and exp_mm.isdigit() and exp_dd.isdigit():
            fields["tanggal_habis_berlaku"] = f"{exp_dd}-{exp_mm}-20{exp_yy}"

    # 1b) Combined single-row biodata line parser: e.g. "29 APR 1997 P/F NUSA WUNGU" or "20 SEP 2002 L/M TEKALONG"
    # Stop tempat_lahir strictly at newline so next-line labels like 'GELUARAN /DATE OF ISSUE' never bleed in!
    m_comb = re.search(
        r"(\d{1,2}\s+(?:JAN|FEB|MAR|APR|MEI|MAY|JUN|JUL|AGS|AUG|SEP|OKT|OCT|NOV|DES|DEC)\s+\d{4})\s+(P\s*/\s*F|L\s*/\s*M)\s+([A-Z][A-Z \t\.\-]{2,28})",
        full_text.upper(),
    )
    if m_comb:
        _set_if_empty(fields, "tanggal_lahir", _format_paspor_date(m_comb.group(1)))
        sex_tok = m_comb.group(2).replace(" ", "")
        _set_if_empty(fields, "jenis_kelamin", "PEREMPUAN" if sex_tok == "P/F" else "LAKI-LAKI")
        tp_val = re.sub(r"\s+", " ", m_comb.group(3)).strip(" .,-")
        if tp_val and not re.search(r"TEMPAT|PLACE|BIRTH|DATE|ISSUE|EXPIR", tp_val):
            _set_if_empty(fields, "tempat_lahir", tp_val)

    # Also detect standalone P/F or L/M anywhere in biodata if jenis_kelamin still empty
    if _is_empty(fields.get("jenis_kelamin")):
        if re.search(r"\bP\s*/\s*F\b", full_text.upper()):
            fields["jenis_kelamin"] = "PEREMPUAN"
        elif re.search(r"\bL\s*/\s*M\b", full_text.upper()):
            fields["jenis_kelamin"] = "LAKI-LAKI"

    # 2) Visual Biodata Grid Fallback (fills Tempat Lahir, Tgl Pengeluaran, No Reg, Kantor Imigrasi, Nama, etc.)
    if not pblocks:
        return

    # Jenis Paspor & Kode Negara & No Paspor
    if _is_empty(fields.get("jenis_paspor")) and any(b["text"].strip().upper() == "P" and b["ry"] < 0.35 for b in pblocks):
        fields["jenis_paspor"] = "P"
    if _is_empty(fields.get("kode_negara")) and re.search(r"\b(?:IDN|1DN|INDONESIA)\b", full_text, re.IGNORECASE):
        fields["kode_negara"] = "IDN"
    if _is_empty(fields.get("no_paspor")):
        m_pno = re.search(r"\b([A-Z]{1,2}\d{6,8})\b", full_text)
        if m_pno:
            fields["no_paspor"] = m_pno.group(1).upper()
    if _is_empty(fields.get("kewarganegaraan")) and re.search(r"\bINDONESIA\b", full_text, re.IGNORECASE):
        fields["kewarganegaraan"] = "INDONESIA"

    # Nama Lengkap: block right below "NAMA LENGKAP" (even typoed "NAMALENGI") or above "KEWARGANEGARAAN"
    if _is_empty(fields.get("nama_lengkap")):
        ry_nl = next((b["ry"] for b in pblocks if re.search(r"NAMA\s*LENG|FULL\s*NAME", b["text"], re.IGNORECASE)), None)
        ry_kw = next((b["ry"] for b in pblocks if re.search(r"KEWARGANEGAR|INDONESIA", b["text"], re.IGNORECASE) and b["ry"] > 0.25), None)
        if ry_nl is not None:
            cands = [
                b for b in pblocks
                if (ry_nl + 0.005) < b["ry"] < ((ry_kw - 0.005) if ry_kw else (ry_nl + 0.12))
                and 0.20 <= b["rx"] <= 0.72
                and not re.search(r"^(?:NAMA|FULL|KEWARGANEGAR|INDONESIA)", b["text"], re.IGNORECASE)
            ]
            if cands:
                cands.sort(key=lambda x: x["ry"])
                _set_if_empty(fields, "nama_lengkap", cands[0]["text"].strip(' "\'').upper())

    # Dates on biodata grid:
    #   Row A (middle-left): Tanggal Lahir (e.g. "20 SEP 2002") | Same row right (rx >= 0.65): Tempat Lahir ("TEKALONG")
    #   Row B (lower-left):  Tanggal Pengeluaran ("27 JUL 2022") | Same row right (rx >= 0.65): Tanggal Habis Berlaku ("27 JUL 2027")
    date_blocks = []
    for b in pblocks:
        if b["ry"] > 0.80:
            continue
        m_d = _PASPOR_DATE_RE.search(b["text"])
        if m_d:
            date_blocks.append((b["ry"], b["rx"], _format_paspor_date(m_d.group(1)), b))
    date_blocks.sort(key=lambda x: (x[0], x[1]))

    left_dates = [d for d in date_blocks if d[1] < 0.58]
    right_dates = [d for d in date_blocks if d[1] >= 0.58]

    if left_dates:
        _set_if_empty(fields, "tanggal_lahir", left_dates[0][2])
        ry_dob = left_dates[0][0]
        # Tempat Lahir sits on the RIGHT side of the Tanggal Lahir row!
        if _is_empty(fields.get("tempat_lahir")):
            tp_cands = [
                b for b in pblocks
                if abs(b["ry"] - ry_dob) <= 0.065 and b["rx"] >= 0.55
                and not _PASPOR_DATE_RE.search(b["text"])
                and not re.fullmatch(r"(?:P\s*/\s*F|L\s*/\s*M|P|L|M|F)", b["text"].strip().upper())
                and not re.search(r"TEMPAT\s*LAHIR|PLACE\s*OF\s*BIRTH|KELAMIN|SEX", b["text"], re.IGNORECASE)
            ]
            if tp_cands:
                tp_cands.sort(key=lambda x: abs(x["ry"] - ry_dob))
                _set_if_empty(fields, "tempat_lahir", tp_cands[0]["text"].strip(' "\'.,').upper())
    if len(left_dates) >= 2:
        _set_if_empty(fields, "tanggal_pengeluaran", left_dates[1][2])
    if right_dates:
        _set_if_empty(fields, "tanggal_habis_berlaku", right_dates[-1][2])

    # No. Reg (alphanumeric 10-18 chars like 1A11KB6868AWNW on left) & Kantor Imigrasi (same row on right, e.g. KALIANDA / SINGKAWANG)
    ry_reg = None
    if _is_empty(fields.get("no_reg")):
        for b in pblocks:
            if 0.52 <= b["ry"] <= 0.88 and b["rx"] < 0.65:
                tok = re.sub(r"[^A-Z0-9]", "", b["text"].upper())
                if 10 <= len(tok) <= 18 and re.search(r"[A-Z]", tok) and re.search(r"\d", tok) and "<" not in b["text"]:
                    fields["no_reg"] = tok
                    ry_reg = b["ry"]
                    break
    else:
        existing_reg = re.sub(r"[^A-Z0-9]", "", str(fields["no_reg"]).upper())
        ry_reg = next(
            (b["ry"] for b in pblocks if existing_reg and existing_reg in re.sub(r"[^A-Z0-9]", "", b["text"].upper())),
            None,
        )
    if ry_reg is None:
        ry_reg = next((b["ry"] for b in pblocks if re.search(r"NO\.?\s*REG|KANTOR\s*YANG|ISSUING", b["text"], re.IGNORECASE)), None)

    if _is_empty(fields.get("kantor_imigrasi")) and ry_reg is not None:
        ki_cands = [
            b for b in pblocks
            if abs(b["ry"] - ry_reg) <= 0.075 and b["rx"] >= 0.55
            and "<" not in b["text"]
            and not re.search(r"KANTOR|ISSUING|OFFICE|KANRANANY|MENGELUARKAN", b["text"], re.IGNORECASE)
            and not re.search(r"\d{4}", b["text"])
        ]
        if ki_cands:
            ki_cands.sort(key=lambda x: abs(x["ry"] - ry_reg))
            _set_if_empty(fields, "kantor_imigrasi", ki_cands[0]["text"].strip(' "\'.,').upper())


def _purge_invalid_primary_fields(dtype: str, fields: Dict[str, Any]) -> None:
    """Priority #1 Format & Anti-Label-Bleed Gate for all 7 fixed-structure RI documents.

    Clears any malformed or label-bleed value from the legacy regex parser BEFORE the
    Fixed-Structure Positional & MRZ Engine runs, so structured rules ALWAYS win as Priority #1.
    """
    from app.fuzzy_extractor import is_label_bleed_value

    _SAFE_KTP_ENUMS = {
        "KAWIN", "BELUM KAWIN", "CERAI HIDUP", "CERAI MATI",
        "ISLAM", "KRISTEN", "KATOLIK", "KATHOLIK", "HINDU", "BUDDHA", "KONGHUCU",
        "LAKI-LAKI", "PEREMPUAN", "WNI", "WNA", "SEUMUR HIDUP",
    }
    for k in list(fields.keys()):
        v = fields.get(k)
        if _is_empty(v):
            continue
        vs = str(v).strip()
        if dtype == "ktp" and vs.upper() in _SAFE_KTP_ENUMS:
            continue
        # Universal label-bleed purge (never let a label fragment block positional extraction!)
        if k not in ("mrz_line_1", "mrz_line_2") and (
            _GENERIC_LABEL_BLEED_RE.match(vs) or is_label_bleed_value(vs, [k.replace("_", " ")])
        ):
            fields[k] = None
            continue

    if dtype == "ktp":
        if not _is_empty(fields.get("nik")) and not re.fullmatch(r"\d{16}", re.sub(r"\D", "", str(fields["nik"]))):
            fields["nik"] = None
        if not _is_empty(fields.get("rt_rw")) and not re.search(r"\d{1,3}\s*/\s*\d{1,3}", str(fields["rt_rw"])):
            fields["rt_rw"] = None
        if not _is_empty(fields.get("jenis_kelamin")) and str(fields["jenis_kelamin"]).strip().upper() not in ("LAKI-LAKI", "PEREMPUAN"):
            fields["jenis_kelamin"] = None
        if not _is_empty(fields.get("kewarganegaraan")) and str(fields["kewarganegaraan"]).strip().upper() not in ("WNI", "WNA"):
            fields["kewarganegaraan"] = None
        if not _is_empty(fields.get("gol_darah")) and str(fields["gol_darah"]).strip().upper() not in ("A", "B", "AB", "O", "-"):
            fields["gol_darah"] = None
    elif dtype == "npwp":
        if not _is_empty(fields.get("no_npwp")) and len(re.sub(r"\D", "", str(fields["no_npwp"]))) not in (15, 16):
            fields["no_npwp"] = None
        if not _is_empty(fields.get("nik_npwp16")) and len(re.sub(r"\D", "", str(fields["nik_npwp16"]))) != 16:
            fields["nik_npwp16"] = None
        for k in ("nama_wajib_pajak", "alamat"):
            if not _is_empty(fields.get(k)) and re.search(r"DIREKTORAT\s*JENDERAL|KEMENTERIAN\s*KEUANGAN|PAJAK\s*DIREKTORAT", str(fields[k]), re.IGNORECASE):
                fields[k] = None
    elif dtype == "kk":
        if not _is_empty(fields.get("no_kk")) and len(re.sub(r"\D", "", str(fields["no_kk"]))) != 16:
            fields["no_kk"] = None
        if not _is_empty(fields.get("kode_pos")) and not re.fullmatch(r"\d{5}", str(fields["kode_pos"]).strip()):
            fields["kode_pos"] = None
        if not _is_empty(fields.get("rt_rw")) and not re.search(r"\d{1,3}\s*/\s*\d{1,3}", str(fields["rt_rw"])):
            fields["rt_rw"] = None
    elif dtype == "sim":
        if not _is_empty(fields.get("no_sim")) and len(re.sub(r"\D", "", str(fields["no_sim"]))) < 10:
            fields["no_sim"] = None
    elif dtype == "kartu_indonesia_sehat":
        if not _is_empty(fields.get("nomor_kartu")) and len(re.sub(r"\D", "", str(fields["nomor_kartu"]))) != 13:
            fields["nomor_kartu"] = None
        if not _is_empty(fields.get("nik")) and len(re.sub(r"\D", "", str(fields["nik"]))) != 16:
            fields["nik"] = None
    elif dtype == "stnk":
        if not _is_empty(fields.get("tahun_pembuatan")) and not re.fullmatch(r"(?:19|20)\d{2}", str(fields["tahun_pembuatan"]).strip()):
            fields["tahun_pembuatan"] = None


# ---------------------------------------------------------------------------
# Unified Entry Point (Priority #1 for 7 Fixed-Structure RI Document Classes)
# ---------------------------------------------------------------------------
def apply_fixed_layout_fallback(
    doc_type: str,
    blocks: List[Dict[str, Any]],
    parsed_result: Dict[str, Any],
) -> Dict[str, Any]:
    """Authoritative Priority #1 Fixed-Structure & MRZ Engine for 7 standard RI documents."""
    dtype = (doc_type or "").strip().lower()
    if dtype not in FIXED_LAYOUT_DOC_TYPES or not isinstance(parsed_result, dict):
        return parsed_result

    fields = parsed_result.setdefault("fields", {})
    if not isinstance(fields, dict):
        return parsed_result

    # Priority #1 Gate: purge invalid/label-bleed values from legacy regex before positional/MRZ extraction
    _purge_invalid_primary_fields(dtype, fields)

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


# ---------------------------------------------------------------------------
# Universal Cross-Class Field Sanitizer (Applies to ALL 21+ Document Classes)
# ---------------------------------------------------------------------------
_GENERIC_LABEL_BLEED_RE = re.compile(
    r"^(?:NAMA(?:\s+(?:LENGKAP|WAJIB\s+PAJAK|KEPALA\s+KELUARGA|TOKO|PEMILIK|PASIEN|DOKTER|KARYAWAN|PERUSAHAAN))?|"
    r"ALAMAT|RT\s*/\s*RW|KODE\s*P[EO]S|DESA\s*/\s*KELURA\w*|KECAMATAN|KABUPATEN\s*/\s*KOTA|SATER\s*/\s*KOTA|"
    r"PROVIN[SC]I|TANGGAL(?:\s+(?:LAHIR|TERDAFTAR|TERBIT|FAKTUR|SURAT|RESEP|PERIKSA|DIKELUARKAN))?|"
    r"NO\.?\s*(?:INVOICE|PO|KK|NPWP|SIM|PASPOR|BOND|AKTA|SURAT|STRUK|KWITANSI|REKENING|REGISTRASI)|"
    r"SUBTOTAL|GRAND\s*TOTAL|TOTAL\s*BAYAR|DISKON|PPN|DPP|NOMINAL|TERBILANG|"
    r"JENIS\s*KELAMIN|GOL\.?\s*DARAH|AGAMA|PEKERJAAN|STATUS\s*PERKAWINAN|KEWARGANEGARAAN|"
    r"FASKES\s*TINGKAT\s*I|KELAS\s*RAWAT|JABATAN|PERIODE|GAJI\s*POKOK|TAKE\s*HOME\s*PAY|"
    r"PENGIRIM|PENERIMA|PERIHAL|LAMPIRAN|TEMBUSAN|PIHAK\s*PERTAMA|PIHAK\s*KEDUA|"
    r"MERK|TYPE|JENIS|MODEL|WARNA|BAHAN\s*BAKAR|ISI\s*SILINDER|NOMOR\s*(?:RANGKA|MESIN|BPKB))$",
    re.IGNORECASE,
)

_REGION_FIELD_KEYS = {
    "provinsi", "kabupaten_kota", "kecamatan", "kel_desa", "desa_kelurahan", "kota_tempat",
}

_COMMON_OCR_WORD_FIXES = (
    (re.compile(r"\bJI\.\s*", re.IGNORECASE), "Jl. "),
    (re.compile(r"\bPT,\s*", re.IGNORECASE), "PT. "),
    (re.compile(r"\bCV,\s*", re.IGNORECASE), "CV. "),
    (re.compile(r"\bFERTAMINA\b", re.IGNORECASE), "PERTAMINA"),
    (re.compile(r"\bPERTAM1NA\b", re.IGNORECASE), "PERTAMINA"),
    (re.compile(r"\b1NDOMARET\b", re.IGNORECASE), "INDOMARET"),
    (re.compile(r"\bALF4MART\b", re.IGNORECASE), "ALFAMART"),
    (re.compile(r"\bSEUMUR\s*H[I1L]DUP\b", re.IGNORECASE), "SEUMUR HIDUP"),
    (re.compile(r"\bWN1\b", re.IGNORECASE), "WNI"),
    (re.compile(r"\bBENS1N\b", re.IGNORECASE), "BENSIN"),
    (re.compile(r"\bS0LAR\b", re.IGNORECASE), "SOLAR"),
    (re.compile(r"\bKPP\s+PRAT4MA\b", re.IGNORECASE), "KPP PRATAMA"),
    (re.compile(r"\bPUSKESM4S\b", re.IGNORECASE), "PUSKESMAS"),
    (re.compile(r"\bGARANS1\b", re.IGNORECASE), "GARANSI"),
    (re.compile(r"\bTIHUR\b", re.IGNORECASE), "TIMUR"),
    (re.compile(r"\bSULAWES1\b", re.IGNORECASE), "SULAWESI"),
    (re.compile(r"\bKALIMANT4N\b", re.IGNORECASE), "KALIMANTAN"),
    (re.compile(r"\bSUMATER4\b", re.IGNORECASE), "SUMATERA"),
    (re.compile(r"\bDK1\s+JAKARTA\b", re.IGNORECASE), "DKI JAKARTA"),
)


def sanitize_all_class_fields(doc_type: str, fields: Dict[str, Any]) -> Dict[str, Any]:
    """Universal post-extraction sanitizer across ALL 21+ Indonesian document classes.

    Prevents label-bleed, wrong-type swaps, and common Indonesian OCR confusions.
    """
    if not isinstance(fields, dict):
        return {}
    dtype = (doc_type or "").strip().lower()
    cleaned: Dict[str, Any] = dict(fields)

    for k, raw_v in list(cleaned.items()):
        if raw_v is None:
            continue
        val = _clean_val(str(raw_v))
        if not val:
            cleaned[k] = None
            continue

        kl = str(k).strip().lower()

        # 1. Reject raw label-bleed captured as value
        if _GENERIC_LABEL_BLEED_RE.match(val):
            cleaned[k] = None
            continue

        # 2. Strict type guards for structured fields
        if kl == "rt_rw":
            m = re.search(r"\b(\d{1,3}\s*/\s*\d{1,3})\b", val)
            cleaned[k] = m.group(1).replace(" ", "") if m else None
            continue
        if kl == "kode_pos":
            m = re.search(r"(?<!\d)([1-9]\d{4})(?!\d)", val)
            cleaned[k] = m.group(1) if m else None
            continue
        if kl in ("mata_uang", "currency"):
            up = val.upper()
            if up in ("1DR", "RP", "RP.", "RUPIAH"):
                cleaned[k] = "IDR"
            elif up == "U5D":
                cleaned[k] = "USD"
            continue
        if kl in _REGION_FIELD_KEYS:
            if re.fullmatch(r"\d{1,5}", val):
                cleaned[k] = None
                continue
            val = _clean_kk_region_val(val)
            if kl == "provinsi":
                prov = _match_province_38(val)
                if prov:
                    val = prov
        if kl == "no_npwp":
            m = re.search(r"(?<!\d)(\d{2}\.\d{3}\.\d{3}\.\d-\d{3}\.\d{3})(?!\d)", val)
            if m:
                val = m.group(1)
        if kl == "nomor_kartu" and dtype == "kartu_indonesia_sehat":
            m = re.search(r"(?<!\d)(\d{13})(?!\d)", re.sub(r"\s+", "", val))
            if m:
                val = m.group(1)

        # 3. Safe common Indonesian OCR word normalizations
        for pat, repl in _COMMON_OCR_WORD_FIXES:
            val = pat.sub(repl, val)
        cleaned[k] = re.sub(r"\s+", " ", val).strip()

    return cleaned

