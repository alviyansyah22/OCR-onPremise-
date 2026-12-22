"""100% Offline Unstructured Document Intelligence Engine (Kontrak, Surat Resmi & Dokumen Bebas).

Extracts structured metadata, entities (organizations, dates, monetary values, reference numbers,
emails, phone numbers), headings/clauses (Pasal), and extractive summary directly on CPU in < 50ms
with zero training and zero external network calls.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional


_DATE_ID_RE = re.compile(
    r"\b("
    r"\d{1,2}\s+(?:Januari|Februari|Maret|April|Mei|Juni|Juli|Agustus|September|Oktober|November|Desember|"
    r"Jan|Feb|Mar|Apr|May|Jun|Jul|Agu|Aug|Sep|Okt|Oct|Nov|Des|Dec)[a-z]*\s+(?:19|20)\d{2}"
    r"|\d{1,2}[\/\-\.]\d{1,2}[\/\-\.](?:19|20)\d{2}"
    r"|(?:19|20)\d{2}[\/\-\.]\d{1,2}[\/\-\.]\d{1,2}"
    r")\b",
    re.IGNORECASE,
)

_MONEY_ID_RE = re.compile(
    r"(?:Rp\.?\s*|IDR\s*|\$\s*|USD\s*)(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{2})?)",
    re.IGNORECASE,
)

_ORG_RE = re.compile(
    r"\b((?:PT\.?|CV\.?|UD\.?|Yayasan|Koperasi|Universitas|Bank|Kementerian|Dinas|Pemerintah)\s+"
    r"[A-Z][A-Za-z0-9&.'\-]*(?:\s+(?:[A-Z][A-Za-z0-9&.'\-]*|&|dan|of)){0,6})",
)

_EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})\b")
_PHONE_RE = re.compile(r"(?<!\d)((?:\+62|62|0)\s*[\d\-\(\)\s]{8,15})(?!\d)")


def _dedup_preserve(seq: List[str], limit: int = 8) -> List[str]:
    seen = set()
    out: List[str] = []
    for item in seq:
        clean = re.sub(r"\s+", " ", item).strip(" ,;:-.")
        key = clean.lower()
        if clean and key not in seen:
            seen.add(key)
            out.append(clean)
            if len(out) >= limit:
                break
    return out


def _make_summary(lines: List[str], max_chars: int = 280) -> Optional[str]:
    informative = [
        ln.strip()
        for ln in lines
        if len(ln.strip()) >= 25
        and not re.match(r"^(?:Nomor|No\.|Lampiran|Hal|Perihal|Tanggal|Tgl\.|Kepada)\s*[:\-]", ln.strip(), re.IGNORECASE)
    ]
    if not informative:
        return None
    joined = " ".join(informative[:3])
    return (joined[:max_chars].rstrip() + "...") if len(joined) > max_chars else joined


def extract_unstructured_entities(full_text: str) -> Dict[str, Any]:
    """Zero-shot entity extraction for any arbitrary unstructured document."""
    text = full_text or ""
    orgs = _dedup_preserve([m.group(1) for m in _ORG_RE.finditer(text)], limit=10)
    dates = _dedup_preserve([m.group(1) for m in _DATE_ID_RE.finditer(text)], limit=8)
    amounts = _dedup_preserve([m.group(0).strip() for m in _MONEY_ID_RE.finditer(text)], limit=8)
    emails = _dedup_preserve([m.group(1) for m in _EMAIL_RE.finditer(text)], limit=5)
    phones = _dedup_preserve([m.group(1) for m in _PHONE_RE.finditer(text)], limit=5)
    refs = _dedup_preserve(
        [
            m.group(1)
            for m in re.finditer(
                r"\b(?:No\.?|Nomor|Ref\.?)\s*[:#\-]?\s*([A-Z0-9][A-Z0-9\-\/\.]{3,35})",
                text,
                re.IGNORECASE,
            )
            if re.search(r"\d", m.group(1))
        ],
        limit=6,
    )
    return {
        "organisasi": orgs,
        "tanggal": dates,
        "nominal": amounts,
        "nomor_referensi": refs,
        "email": emails,
        "telepon": phones,
    }


def parse_kontrak(lines: List[str]) -> Dict[str, Any]:
    """Extract metadata & clauses from Indonesian/English contracts and agreements (Kontrak / PKS / MoU)."""
    full_text = "\n".join(lines)
    entities = extract_unstructured_entities(full_text)

    # Contract title (usually uppercase header containing PERJANJIAN / KONTRAK / MOU / ADDENDUM)
    judul = None
    for ln in lines[:8]:
        if re.search(r"\b(?:PERJANJIAN|KONTRAK|MEMORANDUM|MOU|ADDENDUM|AGREEMENT|SURAT\s*KUASA|BERITA\s*ACARA)\b", ln, re.IGNORECASE):
            judul = ln.strip()
            break
    if not judul and lines:
        judul = lines[0].strip()

    no_kontrak = None
    m_no = re.search(
        r"(?:Nomor\s*(?:Kontrak|Perjanjian|PKS|SPK|MoU)?|No\.?\s*(?:Kontrak|Perjanjian|PKS|SPK|MoU)?)\s*[:#\-]?\s*([A-Z0-9][A-Z0-9\-\/\.]{3,45})",
        full_text,
        re.IGNORECASE,
    )
    if m_no and re.search(r"\d", m_no.group(1)):
        no_kontrak = m_no.group(1).strip(" :-.")

    tanggal = entities["tanggal"][0] if entities["tanggal"] else None
    if not tanggal:
        m_tgl_id = re.search(
            r"tanggal\s+(\d{1,2}\s+(?:Januari|Februari|Maret|April|Mei|Juni|Juli|Agustus|September|Oktober|November|Desember)\s+(?:19|20)\d{2})",
            full_text,
            re.IGNORECASE,
        )
        if m_tgl_id:
            tanggal = m_tgl_id.group(1).strip()

    # Parties (Pihak Pertama & Pihak Kedua — supports both "PIHAK PERTAMA: PT ..." and "I. PT ... selanjutnya disebut PIHAK PERTAMA")
    pihak_pertama = None
    pihak_kedua = None
    m_p1_rev = re.search(
        r"((?:PT\.?|CV\.?|UD\.?|BANK)\s+[A-Za-z0-9\s\.,&\-\(\)]{3,60}?)(?:,|\s+yang|\s+berkedudukan|\s+selanjutnya)[^\n]{0,120}?PIHAK\s*(?:PERTAMA|KESATU|I\b)",
        full_text,
        re.IGNORECASE,
    )
    m_p2_rev = re.search(
        r"((?:PT\.?|CV\.?|UD\.?|BANK)\s+[A-Za-z0-9\s\.,&\-\(\)]{3,60}?)(?:,|\s+yang|\s+berkedudukan|\s+selanjutnya)[^\n]{0,120}?PIHAK\s*(?:KEDUA|II\b)",
        full_text,
        re.IGNORECASE,
    )
    m_p1 = re.search(
        r"(?:PIHAK\s*(?:PERTAMA|I|KESATU)[^\n]{0,80}?[:\-]?\s*|1\.\s*)((?:PT\.?|CV\.?|UD\.?|[A-Z][A-Za-z\s.,]{3,50}))",
        full_text,
        re.IGNORECASE,
    )
    m_p2 = re.search(
        r"(?:PIHAK\s*(?:KEDUA|II)[^\n]{0,80}?[:\-]?\s*|2\.\s*)((?:PT\.?|CV\.?|UD\.?|[A-Z][A-Za-z\s.,]{3,50}))",
        full_text,
        re.IGNORECASE,
    )
    if m_p1_rev:
        pihak_pertama = re.sub(r"\s+", " ", m_p1_rev.group(1)).strip(" ,:-.")
    elif len(entities["organisasi"]) >= 1:
        pihak_pertama = entities["organisasi"][0]
    elif m_p1:
        pihak_pertama = m_p1.group(1).strip(" ,:-.")

    if m_p2_rev:
        pihak_kedua = re.sub(r"\s+", " ", m_p2_rev.group(1)).strip(" ,:-.")
    elif len(entities["organisasi"]) >= 2:
        pihak_kedua = entities["organisasi"][1]
    elif m_p2:
        pihak_kedua = m_p2.group(1).strip(" ,:-.")

    # Contract value
    nilai_kontrak = None
    m_val = re.search(
        r"(?:Nilai\s*(?:Kontrak|Perjanjian|Pekerjaan|Proyek)|Total\s*Biaya|Harga\s*Pekerjaan)[^\n]{0,40}?"
        r"(?:Rp\.?\s*|IDR\s*|\$\s*)(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{2})?)",
        full_text,
        re.IGNORECASE,
    )
    if m_val:
        nilai_kontrak = m_val.group(1)
    elif entities["nominal"]:
        nilai_kontrak = entities["nominal"][0]

    # Validity period / jangka waktu
    masa_berlaku = None
    m_dur = re.search(
        r"(?:Jangka\s*Waktu|Masa\s*Berlaku|Berlaku\s*(?:selama|sejak|mulai))\s*[:\-]?\s*([^\n\.]{4,90})",
        full_text,
        re.IGNORECASE,
    )
    if m_dur:
        masa_berlaku = m_dur.group(1).strip(" :-.")

    # Clauses (Pasal 1, Pasal 2, ...)
    clauses = _dedup_preserve(
        [
            ln.strip()
            for ln in lines
            if re.match(r"^(?:PASAL|ARTICLE|BAB)\s+[0-9IVX]+", ln.strip(), re.IGNORECASE)
        ],
        limit=15,
    )

    lokasi = None
    m_loc = re.search(
        r"(?:ditandatangani\s+di|bertempat\s+di|dibuat\s+di)\s+([A-Za-z\s]{3,30})",
        full_text,
        re.IGNORECASE,
    )
    if m_loc:
        lokasi = m_loc.group(1).strip(" ,.")

    fields = {
        "no_kontrak": no_kontrak,
        "judul_perjanjian": judul,
        "tanggal_perjanjian": tanggal,
        "pihak_pertama": pihak_pertama,
        "pihak_kedua": pihak_kedua,
        "nilai_kontrak": nilai_kontrak,
        "masa_berlaku": masa_berlaku,
        "lokasi_penandatanganan": lokasi,
        "daftar_pasal": "; ".join(clauses) if clauses else None,
        "ringkasan": _make_summary(lines),
    }
    return {
        "document_type": "kontrak",
        "fields": fields,
        "entities": entities,
        "clauses": clauses,
        "detected_fields_count": sum(1 for v in fields.values() if v),
    }


def parse_surat_resmi(lines: List[str]) -> Dict[str, Any]:
    """Extract metadata from Indonesian official letters, memos, and notices (Surat Resmi / Memo)."""
    full_text = "\n".join(lines)
    entities = extract_unstructured_entities(full_text)

    def _sgrab(pat: str) -> Optional[str]:
        m = re.search(pat, full_text, re.IGNORECASE)
        return m.group(1).splitlines()[0].strip(" :-") if m else None

    no_surat = _sgrab(r"(?:^|\n)\s*(?:Nomor|No\.?\s*Surat|No\.?)\s*[:\-]\s*([^\n]+)")
    lampiran = _sgrab(r"(?:^|\n)\s*Lampiran\s*[:\-]\s*([^\n]+)")
    perihal = _sgrab(r"(?:^|\n)\s*(?:Perihal|Hal|Subject)\s*[:\-]\s*([^\n]+)")
    tanggal_surat = entities["tanggal"][0] if entities["tanggal"] else None

    pengirim = entities["organisasi"][0] if entities["organisasi"] else (lines[0].strip() if lines else None)

    penerima = None
    m_to = re.search(
        r"(?:Kepada(?:\s*Yth\.?)?|Yth\.?)\s*[:\-]?\s*([^\n]+(?:\n[^\n]{3,60})?)",
        full_text,
        re.IGNORECASE,
    )
    if m_to:
        penerima = re.sub(r"\s+", " ", m_to.group(1)).strip(" :-")

    tembusan = _sgrab(r"(?:^|\n)\s*Tembusan\s*[:\-]?\s*([^\n]+)")

    penandatangan = None
    for idx, ln in enumerate(lines):
        if re.search(r"\b(?:Hormat\s*Kami|Mengetahui|Direktur|Kepala|Manager|Ketua)\b", ln, re.IGNORECASE):
            for nxt in lines[idx + 1: min(idx + 5, len(lines))]:
                clean = nxt.strip(" ()")
                if clean and len(clean) >= 3 and not re.search(r"\b(NIP|Tembusan|PT\.|CV\.)\b", clean, re.IGNORECASE):
                    penandatangan = clean
                    break
            if penandatangan:
                break

    fields = {
        "no_surat": no_surat,
        "tanggal_surat": tanggal_surat,
        "lampiran": lampiran,
        "perihal": perihal,
        "pengirim_instansi": pengirim,
        "penerima_tujuan": penerima,
        "tembusan": tembusan,
        "penandatangan": penandatangan,
        "nominal_terkait": entities["nominal"][0] if entities["nominal"] else None,
        "ringkasan": _make_summary(lines),
    }
    return {
        "document_type": "surat_resmi",
        "fields": fields,
        "entities": entities,
        "detected_fields_count": sum(1 for v in fields.values() if v),
    }


def parse_general_unstructured(lines: List[str], block_count: int) -> Dict[str, Any]:
    """Enrich general/unstructured documents with automatic zero-shot entity & summary extraction."""
    full_text = "\n".join(lines)
    entities = extract_unstructured_entities(full_text)
    fields = {
        "ringkasan": _make_summary(lines),
        "organisasi_terdeteksi": ", ".join(entities["organisasi"]) or None,
        "tanggal_terdeteksi": ", ".join(entities["tanggal"]) or None,
        "nominal_terdeteksi": ", ".join(entities["nominal"]) or None,
        "nomor_referensi": ", ".join(entities["nomor_referensi"]) or None,
        "kontak_email_telp": ", ".join(entities["email"] + entities["telepon"]) or None,
    }
    return {
        "document_type": "general",
        "line_count": len(lines),
        "block_count": block_count,
        "fields": fields,
        "entities": entities,
    }
