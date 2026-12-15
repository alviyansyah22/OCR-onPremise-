"""Offline Indonesian reference datasets & word segmentation for OCR normalization.

Fixes glued words (e.g., PROVINSIJAWA -> PROVINSI JAWA, AMBARLESTARI -> AMBAR LESTARI),
address punctuation spacing (JL.RAYA -> JL. RAYA), and official e-KTP enums
(e.g., PELAJARA/MAHASISWA -> PELAJAR/MAHASISWA).
"""

from __future__ import annotations

import difflib
import re
import threading
from pathlib import Path
from typing import Dict, List, Optional, Set

from Sastrawi.Stemmer.StemmerFactory import StemmerFactory

from app.config import DATABASE_DIR

# 38 Official Indonesian Provinces
INDONESIA_PROVINCES: List[str] = [
    "ACEH", "SUMATERA UTARA", "SUMATERA BARAT", "RIAU", "JAMBI",
    "SUMATERA SELATAN", "BENGKULU", "LAMPUNG", "KEPULAUAN BANGKA BELITUNG",
    "KEPULAUAN RIAU", "DKI JAKARTA", "JAWA BARAT", "JAWA TENGAH",
    "DI YOGYAKARTA", "JAWA TIMUR", "BANTEN", "BALI",
    "NUSA TENGGARA BARAT", "NUSA TENGGARA TIMUR", "KALIMANTAN BARAT",
    "KALIMANTAN TENGAH", "KALIMANTAN SELATAN", "KALIMANTAN TIMUR",
    "KALIMANTAN UTARA", "SULAWESI UTARA", "SULAWESI TENGAH",
    "SULAWESI SELATAN", "SULAWESI TENGGARA", "GORONTALO", "SULAWESI BARAT",
    "MALUKU", "MALUKU UTARA", "PAPUA", "PAPUA BARAT", "PAPUA SELATAN",
    "PAPUA TENGAH", "PAPUA PEGUNUNGAN", "PAPUA BARAT DAYA",
]

# Official Dukcapil e-KTP Occupations
KTP_OCCUPATIONS: List[str] = [
    "BELUM/TIDAK BEKERJA", "MENGURUS RUMAH TANGGA", "PELAJAR/MAHASISWA",
    "PENSIUNAN", "PEGAWAI NEGERI SIPIL", "TENTARA NASIONAL INDONESIA",
    "KEPOLISIAN RI", "PERDAGANGAN", "PETANI/PEKEBUN", "PETERNAK",
    "NELAYAN/PERIKANAN", "INDUSTRI", "KONSTRUKSI", "TRANSPORTASI",
    "KARYAWAN SWASTA", "KARYAWAN BUMN", "KARYAWAN BUMD", "KARYAWAN HONORER",
    "BURUH HARIAN LEPAS", "BURUH TANI/PERKEBUNAN", "BURUH NELAYAN/PERIKANAN",
    "BURUH PETERNAKAN", "PEMBANTU RUMAH TANGGA", "TUKANG CUKUR",
    "TUKANG LISTRIK", "TUKANG BATU", "TUKANG KAYU", "TUKANG LAS/PANDAI BESI",
    "TUKANG JAHIT", "PENATA RAMBUT", "PENATA RIAS", "MEKANIK", "SENIMAN",
    "WARTAWAN", "USTADZ/MUBALIGH", "JURU MASAK", "DOSEN", "GURU", "PILOT",
    "PENGACARA", "NOTARIS", "ARSITEK", "AKUNTAN", "KONSULTAN", "DOKTER",
    "BIDAN", "PERAWAT", "APOTEKER", "PSIKIATER/PSIKOLOG", "PELAUT", "PENELITI",
    "SOPIR", "PEDAGANG", "PERANGKAT DESA", "KEPALA DESA", "WIRASWASTA",
    "ANGGOTA DPR-RI", "ANGGOTA DPD", "ANGGOTA DPRD PROVINSI", "ANGGOTA DPRD KABUPATEN/KOTA",
    "PENDETA", "PASTOR", "BIARAWATI", "PENTERJEMAH", "PENYIAR TELEVISI", "PENYIAR RADIO",
]

KTP_RELIGIONS: List[str] = [
    "ISLAM", "KRISTEN", "KATOLIK", "HINDU", "BUDDHA", "KONGHUCU",
]

KTP_MARITAL_STATUSES: List[str] = [
    "BELUM KAWIN", "KAWIN", "CERAI HIDUP", "CERAI MATI",
]

# Common Indonesian first/middle/last name components (offline dataset)
INDONESIA_COMMON_NAMES: Set[str] = {
    "ABDUL", "ADE", "ADI", "ADITYA", "AGUNG", "AGUS", "AHMAD", "AISYAH", "AJI", "AKBAR",
    "ALDI", "ALEX", "ALI", "ALIF", "AMALIA", "AMBAR", "AMELIA", "AMIN", "AMIR", "ANANDA",
    "ANDI", "ANDIKA", "ANDRE", "ANDRI", "ANGGA", "ANGGI", "ANGGRAINI", "ANI", "ANISA",
    "ANITA", "ANTON", "ANWAR", "APRILIA", "ARDIANSYAH", "ARI", "ARIEF", "ARIF", "ARIFIN",
    "ARIS", "ARMAN", "ASEP", "ASTRI", "ATIKA", "AULIA", "AYU", "AZIS", "AZIZ", "BAGAS",
    "BAGUS", "BAMBANG", "BAYU", "BELLA", "BIMA", "BUDI", "CAHYA", "CAHYADI", "CAHYO",
    "CANDRA", "CHANDRA", "CINTA", "CITRA", "DADANG", "DANI", "DANU", "DARMA", "DARMAWAN",
    "DAVID", "DEA", "DEDE", "DEDI", "DEDY", "DENI", "DENNY", "DESI", "DEVI", "DEWI",
    "DIAN", "DIANA", "DICKY", "DIDIK", "DIKA", "DIMAS", "DINA", "DINDA", "DINI", "DODI",
    "DONI", "DONNY", "DWI", "EDI", "EDWIN", "EDY", "EKA", "EKO", "ELSA", "ENDANG", "ERIK",
    "ERNA", "EVA", "FADIL", "FADLI", "FAHMI", "FAISAL", "FAJAR", "FARHAN", "FARIDA",
    "FATIMAH", "FAUZAN", "FAUZI", "FEBRI", "FEBRIAN", "FERDI", "FERI", "FERRY", "FIKRI",
    "FIRMAN", "FITRI", "FITRIA", "FITRIANI", "GALIH", "GERRY", "GILANG", "GITA", "GUNAWAN",
    "GUSTI", "HADI", "HAFIZ", "HAKIM", "HALIM", "HAMZAH", "HANA", "HANDAYANI", "HANDOKO",
    "HANI", "HANIF", "HARDI", "HARI", "HARIYANTO", "HARJONO", "HARTATI", "HARTONO", "HARTOYO",
    "HASAN", "HASANAH", "HENDRA", "HENDRI", "HENDRO", "HENI", "HERI", "HERLINA", "HERMAN",
    "HERMAWAN", "HERU", "HIDAYAT", "HUSEN", "IBNU", "IBRAHIM", "IDA", "IHSAN", "IKA",
    "IKHSAN", "ILHAM", "IMAM", "IMRAN", "INDAH", "INDRA", "INDRI", "INTAN", "IQBAL",
    "IRA", "IRAWAN", "IRFAN", "IRMA", "IRWAN", "ISKANDAR", "ISMAIL", "ISTIQOMAH", "IVAN",
    "IWAN", "JAKA", "JAMAL", "JAYA", "JOKO", "JULI", "JULIA", "KARTIKA", "KARTINI", "KEVIN",
    "KHAIRUL", "KHUSNUL", "KOMANG", "KRISNA", "KURNIA", "KURNIAWAN", "KUSUMA", "LAILA",
    "LARAS", "LESTARI", "LIA", "LILIS", "LINA", "LINDA", "LISA", "LUKMAN", "LULU", "LUTFI",
    "LUTHFI", "MADE", "MAHARANI", "MAHMUD", "MAMAN", "MARIA", "MARINA", "MARLINA", "MARYAM",
    "MAULANA", "MAWAR", "MAYA", "MEGA", "MEI", "MELATI", "MELI", "MELISA", "MERRY", "MIA",
    "MIFTAH", "MIRA", "MISBAH", "MOCHAMAD", "MOHAMAD", "MOHAMMAD", "MUHAMAD", "MUHAMMAD",
    "MUJIONO", "MULYADI", "MULYANI", "MULYONO", "MUNA", "MUNIR", "MURNI", "MUSTOFA",
    "MUTIA", "NABILA", "NADA", "NADIA", "NADYA", "NAJWA", "NANA", "NANANG", "NANDA",
    "NANI", "NANIK", "NASIR", "NATALIA", "NAUFAL", "NENENG", "NENG", "NIA", "NIKEN",
    "NILA", "NINA", "NINGSIH", "NISA", "NITA", "NOVA", "NOVI", "NOVIA", "NOVITA", "NUGRAHA",
    "NUGROHO", "NUNUNG", "NUR", "NURAINI", "NURHALIZA", "NURHAYATI", "NURJANAH", "NURLAILA",
    "NURUL", "NYOMAN", "OKTA", "OKTAVIA", "OKTAVIANI", "OLIVIA", "PANJI", "PERDANA",
    "PERMANA", "PERMATA", "PRABOWO", "PRADANA", "PRAMONO", "PRAMUDYA", "PRANATA", "PRANOTO",
    "PRASETIO", "PRASETYA", "PRASETYO", "PRATAMA", "PRATIWI", "PRAYOGA", "PRAYOGO",
    "PRIHATIN", "PRIMA", "PUJI", "PUJIASTUTI", "PURNAMA", "PURNOMO", "PURWANTI", "PURWANTO",
    "PUSPA", "PUSPITA", "PUTRA", "PUTRI", "PUTU", "QORY", "RACHMAN", "RACHMAT", "RADITYA",
    "RAFI", "RAFLI", "RAHMA", "RAHMAN", "RAHMAT", "RAHMAWATI", "RAHMI", "RAJA", "RAKA",
    "RAMA", "RAMADHAN", "RAMADHANI", "RAMLI", "RANDI", "RANGGA", "RANI", "RANTI", "RATIH",
    "RATNA", "RATNASARI", "RAYA", "REGA", "REGINA", "RENDI", "RENDRA", "RENDY", "RENI",
    "RESKI", "RESTI", "RESTU", "RETNO", "REZA", "RIA", "RIAN", "RIANA", "RIANTO", "RICKY",
    "RIDHO", "RIDWAN", "RIFA", "RIFAI", "RIFKI", "RIFQI", "RIKA", "RIKI", "RIKO", "RINA",
    "RINI", "RIO", "RIRIN", "RISA", "RISKA", "RISKI", "RISMA", "RITA", "RIYAN", "RIYANTO",
    "RIZA", "RIZAL", "RIZKA", "RIZKI", "RIZKY", "ROBI", "ROBY", "ROCHMAN", "ROHIM",
    "ROHMAH", "ROHMAN", "ROHMAT", "ROMI", "RONI", "ROSA", "ROSI", "ROSITA", "ROSLINA",
    "ROY", "RUDI", "RUDY", "RUKMANA", "RUSDI", "RUSLI", "RUSMAN", "RYAN", "SABRINA",
    "SAEFUL", "SAEPUL", "SAFITRI", "SAHRUL", "SAID", "SAIFUL", "SALIM", "SALMA", "SALMAN",
    "SALSABILA", "SAMSUL", "SANDI", "SANDRA", "SANDY", "SANTI", "SANTOSA", "SANTOSO",
    "SAPUTRA", "SAPUTRI", "SARAH", "SARI", "SARIP", "SARTIKA", "SATRIA", "SATRIO", "SEKAR",
    "SELA", "SELVI", "SELVIA", "SEPTI", "SEPTIAN", "SEPTIANA", "SEPTIANI", "SETIA",
    "SETIADI", "SETIANINGSIH", "SETIAWAN", "SETIAWATI", "SETYO", "SHINTA", "SHOLEH",
    "SIDIK", "SIGIT", "SILVI", "SILVIA", "SINTA", "SISKA", "SISWANTO", "SITI", "SLAMET",
    "SOFIA", "SOLEH", "SONI", "SONY", "SRI", "SUBAGIO", "SUBAGYO", "SUBANDI", "SUBEKTI",
    "SUBIANTO", "SUCI", "SUDARMAN", "SUDARMONO", "SUDARSO", "SUDARSONO", "SUDARYANTO",
    "SUDRAJAT", "SUGENG", "SUGIANTO", "SUGIARTO", "SUGIHARTO", "SUGIONO", "SUHARDI",
    "SUHARNO", "SUHARTO", "SUHARTONO", "SUHENDRA", "SUHENDRI", "SUHERMAN", "SUJATMIKO",
    "SUKARMAN", "SUKARNO", "SUKMA", "SUKRI", "SULAEMAN", "SULAIMAN", "SULISTIO", "SULISTYO",
    "SUMADI", "SUMANTO", "SUMARNI", "SUMARNO", "SUMARTI", "SUMIATI", "SUNARDI", "SUNARNO",
    "SUNARTO", "SUNARYO", "SUPARDI", "SUPARJO", "SUPARMAN", "SUPARNO", "SUPRAYOGI",
    "SUPRIADI", "SUPRIATNA", "SUPRIHATIN", "SUPRIYADI", "SUPRIYANTI", "SUPRIYANTO",
    "SUPRIYONO", "SURATMAN", "SURYA", "SURYADI", "SURYANA", "SURYANI", "SURYANINGSIH",
    "SURYANTO", "SURYO", "SUSANTI", "SUSANTO", "SUSI", "SUSILAWATI", "SUSILO", "SUTANTO",
    "SUTARMAN", "SUTARNO", "SUTISNA", "SUTOMO", "SUTRISNA", "SUTRISNO", "SUWANDI",
    "SUWARNO", "SUWARTO", "SUYANTI", "SUYANTO", "SUYONO", "SYAFA", "SYAFII", "SYAFRI",
    "SYAH", "SYAHPUTRA", "SYAHPUTRI", "SYAHRUL", "SYAIFUL", "SYAMSUDIN", "SYAMSUL",
    "SYARIF", "SYARIFUDIN", "SYIFA", "TANTI", "TARI", "TASYA", "TATANG", "TATI", "TAUFIK",
    "TAUFIQ", "TEDDY", "TEDI", "TEGUH", "TIA", "TIARA", "TIKA", "TINA", "TINI", "TIO",
    "TITIK", "TITIN", "TOMI", "TOMMY", "TONI", "TONO", "TONY", "TRI", "TRIANA", "TRIANTO",
    "TRIONO", "TRISNA", "TRIYONO", "TUKIMIN", "TUKIRIN", "TUTI", "TUTIK", "UJANG", "ULFA",
    "ULFAH", "UMAR", "UMI", "USMAN", "UTAMA", "UTAMI", "UTOMO", "VINA", "VIVI", "WAHID",
    "WAHYU", "WAHYUDI", "WAHYUNI", "WAHYUNINGSIH", "WAHYONO", "WANDI", "WARDANA", "WARDANI",
    "WARDHANA", "WARNO", "WARSITO", "WATI", "WATI", "WAWAN", "WAYAN", "WIBISONO", "WIBOWO",
    "WIDIA", "WIDIANTO", "WIDIARTI", "WIDIASTUTI", "WIDODO", "WIDYA", "WIDYASTUTI",
    "WIJAYA", "WIJAYANTI", "WIJAYANTO", "WILDA", "WINARNI", "WINARNO", "WINARTI", "WINARTO",
    "WINDA", "WINDI", "WIRA", "WIRAWAN", "WISNU", "WIWIN", "WULAN", "WULANDARI", "YAHYA",
    "YANA", "YANI", "YANTI", "YANTO", "YANUAR", "YASIN", "YATI", "YAYAN", "YAYUK", "YENI",
    "YENNI", "YENNY", "YOGA", "YOGI", "YOHANA", "YOHANES", "YOKI", "YOLANDA", "YOSEF",
    "YOSEP", "YOSI", "YUANITA", "YUDHA", "YUDHI", "YUDI", "YUDISTIRA", "YULI", "YULIA",
    "YULIANA", "YULIANI", "YULIANTI", "YULIANTO", "YULIAWATI", "YULITA", "YULIUS",
    "YUNI", "YUNIA", "YUNIAR", "YUNIARTI", "YUNITA", "YUNUS", "YUSUF", "ZAHRA", "ZAINAL",
    "ZAINUDIN", "ZAKI", "ZAKIA", "ZULFA", "ZULFIKAR", "ZULKARNAIN", "ZULKIFLI",
}

_SEGMENT_VOCAB: Optional[Set[str]] = None
_VOCAB_LOCK = threading.Lock()


def _get_segment_vocab() -> Set[str]:
    """Load combined uppercase vocabulary (Indonesian names + Sastrawi words + custom_names.txt)."""
    global _SEGMENT_VOCAB
    if _SEGMENT_VOCAB is not None:
        return _SEGMENT_VOCAB

    with _VOCAB_LOCK:
        if _SEGMENT_VOCAB is None:
            vocab: Set[str] = set(INDONESIA_COMMON_NAMES)
            # Add province words & administrative terms
            for prov in INDONESIA_PROVINCES:
                vocab.update(prov.split())
            vocab.update(
                {
                    "PROVINSI", "KABUPATEN", "KOTA", "KECAMATAN", "KELURAHAN", "DESA",
                    "JALAN", "RAYA", "DUSUN", "KAMPUNG", "PERUMAHAN", "KOMPLEK", "BLOK",
                    "BARAT", "TIMUR", "UTARA", "SELATAN", "TENGAH", "PUSAT", "INDAH",
                    "JAYA", "MAKMUR", "SEJAHTERA", "MERDEKA", "SUDIRMAN", "THAMRIN",
                    "DIPONEGORO", "HASANUDDIN", "AHMAD", "YANI", "PERINTIS", "KEMERDEKAAN",
                    "DINAS", "KEPENDUDUKAN", "CATATAN", "SIPIL", "KEPALA", "TANDA", "TANGAN",
                    "SEUMUR", "HIDUP", "BELUM", "KAWIN", "PELAJAR", "MAHASISWA", "SWASTA",
                    "KARYAWAN", "PEGAWAI", "NEGERI", "WIRASWASTA", "RUMAH", "TANGGA",
                }
            )
            try:
                factory = StemmerFactory()
                for w in factory.get_words_from_file():
                    if len(w) >= 3:
                        vocab.add(w.upper())
            except Exception:
                pass

            # Optional user-editable custom dataset file
            custom_file = DATABASE_DIR / "custom_names.txt"
            if custom_file.is_file():
                for line in custom_file.read_text(encoding="utf-8").splitlines():
                    w = line.strip().upper()
                    if w and not w.startswith("#"):
                        vocab.add(w)

            # Sync custom_vocabulary table from PostgreSQL
            try:
                from app.db import list_vocabulary

                for row in list_vocabulary(limit=5000):
                    w = (row.get("word") or "").strip().upper()
                    if w:
                        vocab.add(w)
            except Exception:
                pass

            _SEGMENT_VOCAB = vocab
    return _SEGMENT_VOCAB


def invalidate_vocab_cache() -> None:
    """Clear in-memory vocabulary cache so CMS Dictionary edits apply immediately."""
    global _SEGMENT_VOCAB
    with _VOCAB_LOCK:
        _SEGMENT_VOCAB = None


def split_glued_word(token: str, prefer_names: bool = False) -> str:
    """Split a glued ALL-CAPS token like 'AMBARLESTARI' -> 'AMBAR LESTARI' via DP segmentation."""
    clean = token.strip()
    if len(clean) < 7 or not clean.isalpha() or not clean.isupper():
        return clean

    up = clean.upper()
    vocab = _get_segment_vocab()
    # If the whole token is already a known word, don't split it!
    if up in vocab:
        return clean

    n = len(up)
    # dp[i] = (best_score, list_of_words) for prefix up[:i]
    dp: List[Optional[tuple]] = [None] * (n + 1)
    dp[0] = (0.0, [])

    for i in range(n):
        if dp[i] is None:
            continue
        cur_score, cur_words = dp[i]
        for j in range(i + 3, min(n, i + 16) + 1):
            piece = up[i:j]
            if piece in vocab:
                bonus = 2.0 if (prefer_names and piece in INDONESIA_COMMON_NAMES) else 1.0
                # Favor longer valid words over many tiny fragments
                piece_score = cur_score + (len(piece) ** 1.35) * bonus
                if dp[j] is None or piece_score > dp[j][0]:
                    dp[j] = (piece_score, cur_words + [piece])

    if dp[n] is not None and len(dp[n][1]) >= 2:
        joined = " ".join(dp[n][1])
        return joined if clean.isupper() else joined.title()

    return clean


def normalize_spacing_text(text: str) -> str:
    """Fix common glued prefixes & address punctuation across full OCR text."""
    if not text:
        return text

    out = text
    # 1. Insert missing space after administrative prefixes (PROVINSIJAWA -> PROVINSI JAWA)
    out = re.sub(
        r"\b(PROVINSI|KABUPATEN|KOTA|KECAMATAN|KELURAHAN|DESA)(?=[A-Z])",
        r"\1 ",
        out,
        flags=re.IGNORECASE,
    )
    # 2. Insert space after address abbreviations (JL.RAYA -> JL. RAYA, NO.20 -> NO. 20)
    out = re.sub(
        r"\b(JL|JLN|GG|NO|DSN|DS|KP|KEL|KEC|KAB|PERUM|KOMP)\.(?=[A-Z0-9])",
        r"\1. ",
        out,
        flags=re.IGNORECASE,
    )
    # 3. Clean up glued colon spacing (Nama :AMBAR -> Nama : AMBAR)
    out = re.sub(r"\s*:\s*", " : ", out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    return out


def _fuzzy_pick(value: str, choices: List[str], cutoff: float = 0.78) -> Optional[str]:
    up = re.sub(r"\s+", " ", value.strip().upper())
    if up in choices:
        return up
    # Also try comparing without spaces (e.g., JAWATIMUR -> JAWA TIMUR)
    no_space_map = {c.replace(" ", ""): c for c in choices}
    if up.replace(" ", "") in no_space_map:
        return no_space_map[up.replace(" ", "")]
    matches = difflib.get_close_matches(up, choices, n=1, cutoff=cutoff)
    return matches[0] if matches else None


def normalize_ktp_fields(fields: Dict[str, Optional[str]]) -> Dict[str, Optional[str]]:
    """Apply Indonesian reference datasets & word segmentation to extracted KTP fields."""
    out = dict(fields)

    if out.get("provinsi"):
        fixed = _fuzzy_pick(out["provinsi"], INDONESIA_PROVINCES, cutoff=0.75)
        out["provinsi"] = fixed or normalize_spacing_text(out["provinsi"])

    if out.get("kabupaten_kota"):
        val = normalize_spacing_text(out["kabupaten_kota"])
        # Split glued city/regency names if needed
        tokens = [split_glued_word(t) for t in val.split()]
        out["kabupaten_kota"] = " ".join(tokens)

    if out.get("nama"):
        tokens = [split_glued_word(t, prefer_names=True) for t in out["nama"].split()]
        out["nama"] = " ".join(tokens)

    if out.get("alamat"):
        val = normalize_spacing_text(out["alamat"])
        tokens = [split_glued_word(t) for t in val.split()]
        out["alamat"] = " ".join(tokens)

    if out.get("kel_desa"):
        tokens = [split_glued_word(t) for t in out["kel_desa"].split()]
        out["kel_desa"] = " ".join(tokens)

    if out.get("kecamatan"):
        tokens = [split_glued_word(t) for t in out["kecamatan"].split()]
        out["kecamatan"] = " ".join(tokens)

    if out.get("agama"):
        fixed = _fuzzy_pick(out["agama"], KTP_RELIGIONS, cutoff=0.72)
        if fixed:
            out["agama"] = fixed

    if out.get("status_perkawinan"):
        fixed = _fuzzy_pick(out["status_perkawinan"], KTP_MARITAL_STATUSES, cutoff=0.72)
        if fixed:
            out["status_perkawinan"] = fixed

    if out.get("pekerjaan"):
        fixed = _fuzzy_pick(out["pekerjaan"], KTP_OCCUPATIONS, cutoff=0.76)
        if fixed:
            out["pekerjaan"] = fixed

    return out
