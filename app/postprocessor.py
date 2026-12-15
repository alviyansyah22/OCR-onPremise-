"""Offline Indonesian OCR post-processing & spell correction using PySastrawi dictionary."""

from __future__ import annotations

import re
import threading
from typing import Any, Dict, List, Set, Tuple

from Sastrawi.Dictionary.ArrayDictionary import ArrayDictionary
from Sastrawi.Stemmer.StemmerFactory import StemmerFactory

# Extra Indonesian administrative, legal, finance & everyday words beyond root dictionary
_EXTRA_ID_WORDS = {
    "kecamatan", "kelurahan", "kabupaten", "provinsi", "kewarganegaraan",
    "perkawinan", "pekerjaan", "berlaku", "hingga", "tanggal", "nomor",
    "alamat", "perjanjian", "faktur", "tagihan", "pembayaran", "keterangan",
    "jumlah", "harga", "satuan", "diskon", "subtotal", "pajak", "total",
    "dokumen", "lampiran", "perihal", "kepada", "hormat", "terima", "kasih",
    "dengan", "yang", "untuk", "dalam", "pada", "dari", "oleh", "adalah",
    "sebagai", "tersebut", "berdasarkan", "mengetahui", "menyetujui",
    "ditandatangani", "dikeluarkan", "bertanggung", "jawab", "bersama",
    "perusahaan", "karyawan", "direktur", "manajer", "pelanggan", "pemasok",
    "rekening", "transfer", "kwitansi", "pengiriman", "penerimaan", "laporan",
    "keuangan", "anggaran", "realisasi", "persetujuan", "permohonan",
    "surat", "keputusan", "keterangan", "pengantar", "kuasa", "tugas",
    "seumur", "hidup", "belum", "kawin", "cerai", "islam", "kristen",
    "katolik", "hindu", "buddha", "konghucu", "wiraswasta", "pegawai",
    "swasta", "negeri", "pelajar", "mahasiswa", "mengurus", "rumah", "tangga",
    "keluarga", "lengkap", "kelamin", "tempat", "lahir", "pendidikan",
    "bekerja", "sederajat", "tamat", "sekolah", "hubungan", "imigrasi",
    "paspor", "orang", "ayah", "istri", "anak", "kepala", "dinas",
    "kependudukan", "catatan", "sipil", "lembar", "kota", "desa", "dusun",
    "sulawesi", "selatan", "utara", "tengah", "barat", "timur", "jawa",
    "sumatera", "kalimantan", "papua", "nusa", "tenggara", "maluku",
}

# High-precision regex phrase fixes for frequent Indonesian OCR distortions on KTP, KK, Invoice, Legal docs
_OCR_PHRASE_FIXES: List[Tuple[re.Pattern, str]] = [
    # Administrative Labels
    (re.compile(r"\bKabupat[eo]n\s*/\s*Kot[a-z]\b", re.IGNORECASE), "Kabupaten/Kota"),
    (re.compile(r"\bDesa\s*/\s*K(?:okirshan|elurahen|olurahan)\b", re.IGNORECASE), "Desa/Kelurahan"),
    (re.compile(r"\bDikeluarkan\s+T[ae]ng[gu][ae]l\b", re.IGNORECASE), "Dikeluarkan Tanggal"),
    (re.compile(r"\bProvin(?:al|sl|cl)\b", re.IGNORECASE), "Provinsi"),
    (re.compile(r"\b(?:Aamal|Aamat|Alarnat)\b", re.IGNORECASE), "Alamat"),
    (re.compile(r"\bNama\s+Lengkep\b", re.IGNORECASE), "Nama Lengkap"),
    (re.compile(r"\bStatus\s+Perkawina[nm]\b", re.IGNORECASE), "Status Perkawinan"),
    (re.compile(r"\bJonis\s+[Kk]olamin\b", re.IGNORECASE), "Jenis Kelamin"),
    # Standard KTP / KK Values
    (re.compile(r"\b(?:LAKILAIO|LAKH[\-\s]?LAKI|LARHLAD|LAKILAKI)\b", re.IGNORECASE), "LAKI-LAKI"),
    (re.compile(r"\b(?:PEN\s+EMPUAN|PEREMPUA(?!N))\b", re.IGNORECASE), "PEREMPUAN"),
    (re.compile(r"\b(?:IBLAM|BLAM|ULAM|ISCAM)\b", re.IGNORECASE), "ISLAM"),
    (re.compile(r"\b(?:BELUMKAWN|BELUM\s+KAWN|HLUM\s+KAWN|BELLA\s+KAWIN)\b", re.IGNORECASE), "BELUM KAWIN"),
    (re.compile(r"\bKAWN\b", re.IGNORECASE), "KAWIN"),
    (re.compile(r"\bKEPALA\s+(?:KELIOIGA|KELLMRGA|KELUARCA)\b", re.IGNORECASE), "KEPALA KELUARGA"),
    (re.compile(r"\bSLTP\s*[/\\]?\s*SEDERA[IJ]AT\b", re.IGNORECASE), "SLTP/SEDERAJAT"),
    (re.compile(r"\b(?:SLTA|SILTA|BLTA|SLTAV)\s*[/\\]?\s*(?:SEDERA[IJY]AT|GEDERAJAT)\b", re.IGNORECASE), "SLTA/SEDERAJAT"),
    (re.compile(r"\b(?:PELAAR|PELUAA|PELAJAR)\s*[/\\]?\s*(?:MAHUSOWA|MAHSISWA|MAHASISWA)\b", re.IGNORECASE), "PELAJAR/MAHASISWA"),
    (re.compile(r"\b(?:MENGURUNS\s+HLAIATANGOA|MEIGURUSRLMAHTANGGA|MENGURUS\s+RUMAHTANGGA)\b", re.IGNORECASE), "MENGURUS RUMAH TANGGA"),
    (re.compile(r"\b(?:BELUMA/TIDAK\s+BEKERJIA|BELUATIDAK\s+BEXERUA|BELLMIY\s+DAK\s+BEXERX|BELUM/TIDAK\s+BEKERJIA)\b", re.IGNORECASE), "BELUM/TIDAK BEKERJA"),
    (re.compile(r"\bKARYAWANSWASTA\b", re.IGNORECASE), "KARYAWAN SWASTA"),
    # Glued Indonesian Provinces
    (re.compile(r"\bSULAWESISELATAN\b", re.IGNORECASE), "SULAWESI SELATAN"),
    (re.compile(r"\bSULAWESIUTARA\b", re.IGNORECASE), "SULAWESI UTARA"),
    (re.compile(r"\bSULAWESITENGAH\b", re.IGNORECASE), "SULAWESI TENGAH"),
    (re.compile(r"\bJAWATENGAH\b", re.IGNORECASE), "JAWA TENGAH"),
    (re.compile(r"\bJAWABARAT\b", re.IGNORECASE), "JAWA BARAT"),
    (re.compile(r"\bJAWATIMUR\b", re.IGNORECASE), "JAWA TIMUR"),
    (re.compile(r"\bDKIJAKARTA\b", re.IGNORECASE), "DKI JAKARTA"),
    (re.compile(r"\bSUMATERASELATAN\b", re.IGNORECASE), "SUMATERA SELATAN"),
    (re.compile(r"\bSUMATERAUTARA\b", re.IGNORECASE), "SUMATERA UTARA"),
    (re.compile(r"\bSUMATERABARAT\b", re.IGNORECASE), "SUMATERA BARAT"),
    (re.compile(r"\bNUSATENGGARABARAT\b", re.IGNORECASE), "NUSA TENGGARA BARAT"),
    (re.compile(r"\bNUSATENGGARATIMUR\b", re.IGNORECASE), "NUSA TENGGARA TIMUR"),
]

# Common OCR visual confusions in Indonesian text
_OCR_SUB_RULES: List[Tuple[str, str]] = [
    ("rn", "m"),
    ("vv", "w"),
    ("cl", "d"),
    ("ii", "u"),
    ("0", "o"),
    ("1", "i"),
    ("5", "s"),
]

_DICT_WORDS: Set[str] | None = None
_STEMMER = None
_INIT_LOCK = threading.Lock()


def _init_indonesian_resources() -> Tuple[Set[str], Any]:
    global _DICT_WORDS, _STEMMER
    if _DICT_WORDS is not None and _STEMMER is not None:
        return _DICT_WORDS, _STEMMER

    with _INIT_LOCK:
        if _DICT_WORDS is None:
            factory = StemmerFactory()
            words = set(factory.get_words_from_file())
            words.update(_EXTRA_ID_WORDS)
            _DICT_WORDS = words
            _STEMMER = factory.create_stemmer()
    return _DICT_WORDS, _STEMMER


def _preserve_case(original: str, replacement: str) -> str:
    if original.isupper():
        return replacement.upper()
    if original[0].isupper() and original[1:].islower():
        return replacement.capitalize()
    return replacement


def _is_known_indonesian_word(word_lower: str, dictionary: Set[str], stemmer: Any) -> bool:
    if word_lower in dictionary:
        return True
    if len(word_lower) >= 5:
        stemmed = stemmer.stem(word_lower)
        if stemmed != word_lower and stemmed in dictionary:
            return True
    return False


def _find_best_indonesian_fix(
    token: str, dictionary: Set[str], stemmer: Any
) -> str | None:
    """Try lightweight OCR visual-confusion fixes & edit-distance-1 dictionary lookup."""
    low = token.lower()
    if len(low) < 4:
        return None

    # 1. Visual OCR confusion replacements (e.g., kecarnatan -> kecamatan, n0mor -> nomor)
    for bad, good in _OCR_SUB_RULES:
        if bad in low:
            cand = low.replace(bad, good)
            if cand.isalpha() and _is_known_indonesian_word(cand, dictionary, stemmer):
                return _preserve_case(token, cand)

    # Only run edit-distance-1 on purely alphabetic tokens >= 5 chars
    if not low.isalpha() or len(low) < 5:
        return None

    # 2. Adjacent character transposition (e.g., kecamtaan -> kecamatan)
    for i in range(len(low) - 1):
        cand = low[:i] + low[i + 1] + low[i] + low[i + 2 :]
        if cand in dictionary:
            return _preserve_case(token, cand)

    # 3. Single-character deletion (accidental extra OCR glyph)
    for i in range(len(low)):
        cand = low[:i] + low[i + 1 :]
        if len(cand) >= 4 and cand in dictionary:
            return _preserve_case(token, cand)

    # 4. Single-character substitution with common OCR-confused letters
    for i, ch in enumerate(low):
        for rep in "aeiounmrlstkdpgbh":
            if rep == ch:
                continue
            cand = low[:i] + rep + low[i + 1 :]
            if cand in dictionary:
                return _preserve_case(token, cand)

    return None


def correct_indonesian_text(text: str) -> Tuple[str, List[Dict[str, str]]]:
    """Apply offline Indonesian OCR phrase & typo correction.

    1. Fixes high-frequency OCR phrase distortions (KTP/KK/Invoice labels, standard values, glued provinces).
    2. Applies conservative PySastrawi dictionary edit-distance-1 correction on word tokens.
    Preserves numbers, dates, NIK, codes, emails, URLs, and short acronyms.
    Returns (corrected_text, list_of_corrections).
    """
    if not text or not text.strip():
        return text, []

    dictionary, stemmer = _init_indonesian_resources()
    corrections: List[Dict[str, str]] = []
    working = text

    # Stage 1: Curated high-precision OCR phrase fixes
    for pat, repl in _OCR_PHRASE_FIXES:
        def _phrase_sub(m: re.Match, target: str = repl) -> str:
            orig = m.group(0)
            if orig.lower() != target.lower():
                corrections.append({"original": orig, "corrected": target})
            return target
        working = pat.sub(_phrase_sub, working)

    # Stage 2: Dictionary word-level typo correction
    def _replace_match(match: re.Match) -> str:
        tok = match.group(0)
        # Skip pure digits, mixed alphanumeric codes with 2+ digits, or ALL-CAPS short acronyms
        digit_count = sum(c.isdigit() for c in tok)
        if digit_count >= 2 or (tok.isupper() and len(tok) <= 5):
            return tok
        low = tok.lower()
        if low.isalpha() and _is_known_indonesian_word(low, dictionary, stemmer):
            return tok
        fixed = _find_best_indonesian_fix(tok, dictionary, stemmer)
        if fixed and fixed != tok:
            corrections.append({"original": tok, "corrected": fixed})
            return fixed
        return tok

    # Match word-like tokens that aren't part of emails/URLs
    corrected = re.sub(r"(?<![@/\w])[A-Za-z0-9]{4,}(?![@/\w])", _replace_match, working)
    return corrected, corrections
