"""Enterprise IDP services: Auto-Classification, Class Metadata Validation, Webhooks, & Config Backup/Restore."""

from __future__ import annotations

import re
import threading
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Tuple

import requests

from app.db import (
    add_vocabulary_words,
    create_document_template,
    get_document_class_by_code,
    get_system_settings,
    list_document_classes,
    list_document_templates,
    list_learned_corrections,
    list_vocabulary,
    list_webhooks,
    record_webhook_delivery,
    save_system_settings,
    upsert_document_class,
    upsert_learned_correction,
)
from app.fuzzy_extractor import rescue_missing_fields_fuzzy
from app.id_datasets import invalidate_vocab_cache
from app.local_llm import extract_fields_with_local_llm


def _kw_matches_text(kw_upper: str, text_upper: str) -> bool:
    """Word-boundary-safe keyword match so short keywords like 'NIK' NEVER match inside 'TEKNIK', 'KLINIK', or 'MEKANIK'."""
    kw = (kw_upper or "").strip()
    if not kw:
        return False
    # Allow flexible whitespace inside multi-word keywords while guarding word edges
    parts = [re.escape(p) for p in kw.split()]
    pat = r"(?<![A-Z0-9])" + r"\s+".join(parts) + r"(?![A-Z0-9])"
    return bool(re.search(pat, text_upper))


def _structural_class_signals(text_up: str) -> Dict[str, float]:
    """Infer document class from unmistakable structural patterns even when titles are cropped or typo'd."""
    boosts: Dict[str, float] = {}
    tlen = len(text_up)
    # 1. Passport MRZ TD3 ('P<IDN' or '<<<')
    if "P<IDN" in text_up or text_up.count("<<<") >= 2:
        boosts["paspor"] = boosts.get("paspor", 0.0) + 6.0
    # 2. e-Faktur DJP 16-digit serial + PKP
    if re.search(r"\b\d{3}\.\d{3}-\d{2}\.\d{8}\b", text_up) and ("PENGUSAHA KENA PAJAK" in text_up or "PEMBELI BARANG" in text_up):
        boosts["faktur_pajak"] = boosts.get("faktur_pajak", 0.0) + 5.0
    # 3. Standalone NPWP card (15-digit NPWP format, short text, not an invoice/faktur)
    if re.search(r"\b\d{2}\.\d{3}\.\d{3}\.\d-\d{3}\.\d{3}\b", text_up) and tlen < 420 and "INVOICE" not in text_up and "FAKTUR PAJAK" not in text_up:
        boosts["npwp"] = boosts.get("npwp", 0.0) + 4.5
    # 4. KK: 3+ distinct 16-digit NIKs on one page (even if 'KARTU KELUARGA' title is cropped!)
    uniq16 = set(re.findall(r"(?<!\d)\d{16}(?!\d)", text_up))
    if len(uniq16) >= 3:
        boosts["kk"] = boosts.get("kk", 0.0) + 5.5
    # 5. KTP: 1-2 16-digit NIK + RT/RW + WNI on compact card
    elif len(uniq16) >= 1 and re.search(r"\b\d{3}\s*/\s*\d{3}\b", text_up) and "WNI" in text_up and tlen < 750:
        boosts["ktp"] = boosts.get("ktp", 0.0) + 4.5
    # 6. STNK: license plate + VIN/rangka/mesin
    if re.search(r"\b[A-Z]{1,2}\s+\d{3,4}\s+[A-Z]{1,3}\b", text_up) and ("RANGKA" in text_up or "MESIN" in text_up or "BPKB" in text_up):
        boosts["stnk"] = boosts.get("stnk", 0.0) + 4.5
    # 7. Invoice structural math cues (Rp/IDR + PPN/VAT + Subtotal/DPP/Grand Total) even without word 'INVOICE'
    if (re.search(r"\b(?:RP\.?|IDR)\b", text_up) and re.search(r"\b(?:PPN|VAT)\b", text_up)
            and re.search(r"\b(?:SUBTOTAL|SUB\s*TOTAL|GRAND\s*TOTAL|DPP)\b", text_up)
            and "KODE DAN NOMOR SERI FAKTUR PAJAK" not in text_up):
        boosts["invoice"] = boosts.get("invoice", 0.0) + 3.5
    # 8. Resep Obat: R/ + dosage units (mg/ml/tab/kap/3x1)
    if re.search(r"\bR/\s*", text_up) and re.search(r"\b(?:\d+\s*(?:MG|ML|TAB|KAP)|[1-3]X[1-3])\b", text_up):
        boosts["resep_obat"] = boosts.get("resep_obat", 0.0) + 4.5
    # 9. Fuzzy title rescue on top 6 lines (handles OCR typos like 'SURAT IZIN NENGEMUDI', 'KARTU KELUARCA', 'SLIP GAJl')
    top_lines = [re.sub(r"[^A-Z\s]", "", ln).strip() for ln in text_up.splitlines()[:6] if len(ln.strip()) >= 6]
    fuzzy_titles = [
        ("sim", "SURAT IZIN MENGEMUDI"),
        ("kk", "KARTU KELUARGA"),
        ("stnk", "SURAT TANDA NOMOR KENDARAAN"),
        ("faktur_pajak", "KODE DAN NOMOR SERI FAKTUR PAJAK"),
        ("slip_gaji", "SLIP GAJI KARYAWAN"),
        ("rekening_koran", "REKENING KORAN"),
        ("surat_jalan", "SURAT JALAN"),
        ("bond", "BANK GARANSI"),
        ("kontrak", "PERJANJIAN KERJASAMA"),
        ("akta", "KUTIPAN AKTA KELAHIRAN"),
    ]
    for ln in top_lines:
        for code, title in fuzzy_titles:
            if abs(len(ln) - len(title)) <= 6 and SequenceMatcher(None, ln, title).ratio() >= 0.80:
                boosts[code] = boosts.get(code, 0.0) + 4.5
    return boosts


def auto_classify_document(full_text: str, requested_doc_type: str) -> str:
    """When doc_type='auto', classify document using active document_classes auto_keywords.

    - Uses word-boundary-safe matching so 'NIK' never falsely triggers on 'PT. PUTRA WIJAYA TEKNIK'.
    - Specific business/identity classes ALWAYS take priority over generic fallback classes
      like 'table', 'handwriting', or 'general'.
    """
    req = (requested_doc_type or "general").strip().lower()
    if req != "auto":
        return req

    try:
        classes = list_document_classes(active_only=True)
    except Exception:
        return "general"

    text_up = (full_text or "").upper()
    generic_codes = {"general", "table", "handwriting"}

    best_specific_code = None
    best_specific_score = 0.0
    best_generic_code = "general"
    best_generic_score = 0.0

    # Point 2: Hybrid Offline TF-IDF ML Classifier + Structural Pattern Signals (<5ms CPU)
    ml_cls, ml_conf, ml_top = (None, 0.0, {})
    try:
        from app.ml_classifier import predict_doc_class_ml

        ml_cls, ml_conf, ml_top = predict_doc_class_ml(full_text)
    except Exception:
        pass
    struct_boosts = _structural_class_signals(text_up)

    for cls in classes:
        code = (cls.get("code") or "").strip().lower()
        kws = [k.strip().upper() for k in (cls.get("auto_keywords") or []) if k and k.strip()]
        hits = sum(1 for kw in kws if _kw_matches_text(kw, text_up)) if kws else 0
        ml_cls_score = float(ml_top.get(code, 0.0)) if code not in generic_codes else 0.0
        s_boost = float(struct_boosts.get(code, 0.0))

        if hits <= 0 and ml_cls_score < 0.35 and s_boost <= 0.0:
            continue

        # Bonus weight for longer, highly specific phrases (e.g. learned vendor names like 'PT. PUTRA WIJAYA TEKNIK')
        long_hits = sum(1 for kw in kws if len(kw) >= 12 and _kw_matches_text(kw, text_up)) if kws else 0
        kw_score = (hits + (hits / len(kws)) + (long_hits * 1.5)) if (kws and hits > 0) else 0.0
        ml_boost = (ml_cls_score * 3.5) if ml_cls_score >= 0.25 else 0.0
        score = kw_score + ml_boost + s_boost

        # Strong title boost for explicit primary document titles across ALL 20 specific classes
        _TITLE_BOOSTS = {
            "faktur_pajak": [("KODE DAN NOMOR SERI FAKTUR PAJAK", 4.5), ("PENGUSAHA KENA PAJAK", 2.5)],
            "invoice": [("INVOICE", 2.5), ("INV NO", 2.5), ("TAGIHAN", 2.0), ("NOMOR NOTA", 2.0)],
            "kwitansi": [("KWITANSI", 3.5), ("KUITANSI", 3.5), ("OFFICIAL RECEIPT", 4.0), ("PAYMENT RECEIPT", 4.0), ("TELAH TERIMA DARI", 2.5), ("SUDAH TERIMA DARI", 2.5), ("RECEIVED FROM", 3.0)],
            "sim": [("SURAT IZIN MENGEMUDI", 5.0), ("DRIVING LICENSE", 4.5), ("NO. SIM", 3.5), ("NO SIM", 3.5)],
            "stnk": [("SURAT TANDA NOMOR KENDARAAN", 5.0), ("SURAT KETETAPAN PAJAK DAERAH", 4.0), ("NOMOR RANGKA", 2.5)],
            "ktp": [("PROVINSI", 1.5), ("NIK", 1.5), ("BERLAKU HINGGA", 2.5), ("KEWARGANEGARAAN", 2.0)],
            "kk": [("KARTU KELUARGA", 5.0), ("NAMA KEPALA KELUARGA", 3.5)],
            "npwp": [("NOMOR POKOK WAJIB PAJAK", 3.5), ("KPP PRATAMA", 3.0), ("DIREKTORAT JENDERAL PAJAK", 2.0)],
            "paspor": [("PASPOR", 4.0), ("PASSPORT", 4.0), ("P<IDN", 5.0), ("KANTOR IMIGRASI", 3.0)],
            "slip_gaji": [("SLIP GAJI", 5.0), ("PENERIMAAN BERSIH", 3.5), ("GAJI POKOK", 2.5), ("PAYSLIP", 4.0)],
            "surat_jalan": [("SURAT JALAN", 4.5), ("DELIVERY ORDER", 3.0)],
            "kontrak": [("PERJANJIAN KERJASAMA", 4.0), ("SURAT PERJANJIAN", 4.0), ("PIHAK PERTAMA", 2.5), ("MEMORANDUM OF UNDERSTANDING", 4.0)],
            "surat_resmi": [("SURAT EDARAN", 3.5), ("SURAT KETERANGAN", 3.0), ("MEMO INTERNAL", 3.5), ("PERIHAL", 1.5)],
            "akta": [("KUTIPAN AKTA", 4.5), ("AKTA KELAHIRAN", 4.5), ("AKTA PENDIRIAN", 4.5), ("AKTA NOTARIS", 4.5)],
            "struk_belanja": [("SALES RECEIPT", 4.0), ("RECEIPT", 3.0), ("SPBU", 5.0), ("PERTAMINA", 4.5), ("JENIS BBM", 5.0), ("HARGA/LITER", 4.5), ("INDOMARET", 4.5), ("ALFAMART", 4.5), ("KEMBALIAN", 2.5), ("CHANGE", 2.0), ("PPN INCLUDED", 3.0), ("STRUK", 3.0)],
            "bond": [("BANK GARANSI", 4.5), ("SURETY BOND", 4.5), ("PERFORMANCE BOND", 4.5), ("BID BOND", 4.5)],
            "rekening_koran": [("REKENING KORAN", 5.0), ("ACCOUNT STATEMENT", 4.5), ("MUTASI REKENING", 4.0)],
            "resep_obat": [("RESEP", 3.5), ("APOTEK", 2.5), ("ATURAN PAKAI", 3.0)],
            "hasil_lab": [("HASIL PEMERIKSAAN", 3.5), ("NILAI RUJUKAN", 4.0), ("LABORATORIUM", 3.5), ("HEMOGLOBIN", 3.5)],
            "manual_teknis": [("STANDARD OPERATING PROCEDURE", 4.0), ("DATASHEET", 3.5), ("MANUAL TEKNIS", 4.5)],
        }
        for title_kw, boost in _TITLE_BOOSTS.get(code, []):
            if _kw_matches_text(title_kw, text_up):
                score += boost

        # Negative disambiguation guards (prevent look-alike collisions!)
        if code == "npwp" and (_kw_matches_text("INVOICE", text_up) or _kw_matches_text("FAKTUR PAJAK", text_up)):
            score = max(0.0, score - 5.0)
        if code == "ktp" and (_kw_matches_text("KARTU KELUARGA", text_up) or _kw_matches_text("SURAT IZIN MENGEMUDI", text_up) or _kw_matches_text("SLIP GAJI", text_up)):
            score = max(0.0, score - 6.0)
        if code == "paspor" and (_kw_matches_text("SURAT IZIN MENGEMUDI", text_up) or _kw_matches_text("NPWP", text_up)):
            score = max(0.0, score - 4.0)
        if code == "surat_jalan" and _kw_matches_text("INVOICE", text_up):
            score = max(0.0, score - 3.5)

        if code in generic_codes:
            if score > best_generic_score:
                best_generic_score = score
                best_generic_code = code
        else:
            if score > best_specific_score:
                best_specific_score = score
                best_specific_code = code

    if best_specific_code:
        return best_specific_code
    if ml_cls and ml_conf >= 0.35 and ml_cls not in generic_codes:
        return ml_cls
    return best_generic_code


def learn_classification_from_reclassify(
    target_doc_type: str,
    full_text: str,
    fields: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Learn a document's distinctive issuer/header keyword into the target class's auto_keywords
    so future uploads of the same document/vendor are automatically classified into target_doc_type!
    """
    code = (target_doc_type or "general").strip().lower()
    cls = get_document_class_by_code(code)
    if not cls:
        return {"learned": False, "added_keywords": [], "class_code": code}

    lines = [ln.strip() for ln in (full_text or "").splitlines() if len(ln.strip()) >= 4]
    candidates: List[str] = []

    # 1. Prefer explicit company / issuer name from parsed fields or top lines
    fdict = fields or {}
    for k in ("merchant_or_header", "nama_pkp_penjual", "nama_perusahaan", "pihak_pertama", "instansi_pengirim"):
        v = str(fdict.get(k) or "").strip()
        if 4 <= len(v) <= 64:
            candidates.append(v.upper())
            break

    if not candidates:
        for ln in lines[:6]:
            if re.match(
                r"^(?:PT\.?|CV\.?|UD\.?|BANK\s+|RS\.?|RSUD|KLINIK|KEMENTERIAN|PEMERINTAH|NOTARIS|PERJANJIAN|KONTRAK|SURAT)\b",
                ln,
                re.IGNORECASE,
            ):
                candidates.append(re.sub(r"\s+", " ", ln[:60]).strip(" :-|").upper())
                break

    if not candidates and lines:
        # Use top non-numeric header line
        for ln in lines[:4]:
            if re.search(r"[A-Za-z]{4,}", ln) and not re.search(r"\d{8,}", ln):
                candidates.append(re.sub(r"\s+", " ", ln[:55]).strip(" :-|").upper())
                break

    existing_kws = [str(k).strip() for k in (cls.get("auto_keywords") or []) if str(k).strip()]
    existing_up = {k.upper() for k in existing_kws}
    added: List[str] = []

    for c in candidates:
        if c and c not in existing_up:
            existing_kws.append(c)
            existing_up.add(c)
            added.append(c)

    if added:
        from app.db import upsert_document_class

        upsert_document_class(
            code=cls["code"],
            name=cls["name"],
            icon=cls.get("icon") or "📄",
            description=cls.get("description") or "",
            auto_keywords=existing_kws,
            metadata_schema=cls.get("metadata_schema") or [],
            retention_days=cls.get("retention_days"),
            min_confidence=float(cls.get("min_confidence") or 0.8),
            is_active=bool(cls.get("is_active", True)),
        )

    return {
        "learned": len(added) > 0,
        "added_keywords": added,
        "class_code": code,
        "class_name": cls.get("name") or code,
    }


_PURE_TEXT_FIELD_KEYS = {
    "nama", "nama_wajib_pajak", "nama_lengkap", "nama_kepala_keluarga",
    "nama_karyawan", "nama_pasien", "nama_pemilik", "nama_dokter",
    "nama_notaris_pejabat", "nama_penandatangan", "tempat_lahir",
    "provinsi", "kabupaten_kota", "kecamatan", "kel_desa", "desa_kelurahan",
    "kota_tempat", "agama", "pekerjaan", "status_perkawinan",
    "kewarganegaraan", "jenis_kelamin", "golongan_darah",
    "bahan_bakar", "warna", "warna_tnkb", "jabatan", "kasir",
}
_PURE_DIGIT_ID_KEYS = {
    "nik", "no_kk", "nik_npwp16", "nomor_kartu", "kode_pos",
    "tahun_pembuatan", "tahun_registrasi",
}
_NUMERIC_CURRENCY_KEYS = {
    "no_npwp", "rt_rw", "subtotal", "grand_total", "total_bayar",
    "dpp", "ppn", "tax_amount", "nominal", "gaji_pokok", "take_home_pay",
    "total_pendapatan", "total_potongan", "pph_21", "diskon", "kembalian",
    "saldo_awal", "saldo_akhir", "total_kredit", "total_debet", "nilai_jaminan",
}
_OCR_GARBAGE_CHARS_RE = re.compile(r"[!?|~^{}\[\]<>©®™§€£¥]")
_NAME_BAD_SYMBOL_RE = re.compile(r"[!?@#$%^*_=+~|{}\[\]<>;\\]")
_EMBEDDED_DIGIT_WORD_RE = re.compile(r"\b(?:[A-Za-z]{2,}[01458][A-Za-z]+|[A-Za-z]+[01458][A-Za-z]{2,}|[01458][A-Za-z]{3,})\b")


def detect_field_character_anomalies(
    fields: Dict[str, Any],
    schema: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, str]:
    """Detect suspicious OCR character anomalies across ALL fields (e.g. 'HENDR!', 'BUD1', 'WN1', '3204O9...').

    Returns a dict mapping field_name -> concise Indonesian warning message.
    """
    anomalies: Dict[str, str] = {}
    schema_types: Dict[str, str] = {}
    for item in (schema or []):
        if isinstance(item, dict) and item.get("name"):
            schema_types[str(item["name"]).strip().lower()] = str(item.get("type") or item.get("field_type") or "").strip().lower()

    for raw_k, raw_v in (fields or {}).items():
        if raw_v is None:
            continue
        val = str(raw_v).strip()
        if not val or val == "-":
            continue
        k = str(raw_k).strip().lower()
        ftype = schema_types.get(k, "")
        reasons: List[str] = []

        # 0. ICAO MRZ lines legitimately use '<' as filler characters — only flag non-MRZ chars
        if k in ("mrz_line_1", "mrz_line_2"):
            bad_mrz = sorted(set(re.findall(r"[^A-Z0-9<]", val.upper())))
            if bad_mrz:
                reasons.append(f'karakter MRZ tidak valid "{"".join(bad_mrz[:4])}"')
            if reasons:
                anomalies[raw_k] = f'Anomali karakter: {"; ".join(reasons)} — harap periksa!'
            continue

        # 1. Pure digit ID fields (NIK, No KK, Kode Pos, Tahun)
        if k in _PURE_DIGIT_ID_KEYS:
            bad = sorted(set(re.findall(r"[^\d\s\-\.]", val)))
            if bad:
                reasons.append(f'mengandung karakter non-angka "{"".join(bad[:4])}"')

        # 2. Numeric / Currency / NPWP / RT-RW fields
        elif k in _NUMERIC_CURRENCY_KEYS or ftype in ("currency", "number"):
            stripped = re.sub(r"\b(?:Rp\.?|IDR|USD|SGD|EUR|MYR)\b", "", val, flags=re.IGNORECASE).strip()
            bad = sorted(set(re.findall(r"[^\d\s\.,/\-]", stripped)))
            if bad:
                reasons.append(f'mengandung karakter tidak wajar "{"".join(bad[:4])}" pada angka/nominal')

        # 3. Pure person / location / identity text fields (e.g. HENDR!, BUD1, J4KARTA)
        elif k in _PURE_TEXT_FIELD_KEYS:
            sym = sorted(set(_NAME_BAD_SYMBOL_RE.findall(val)))
            if sym:
                hint = ' (kemungkinan "I"/"L")' if "!" in sym else ""
                reasons.append(f'karakter simbol "{"".join(sym[:4])}" tidak wajar{hint}')
            dig_words = re.findall(r"\b[A-Za-z]*\d+[A-Za-z]*\b", val)
            if dig_words and k not in ("golongan_darah",):
                reasons.append(f'mengandung angka di dalam teks ("{dig_words[0]}")')

        # 4. All other general fields (address, company, KPP, invoice, etc.)
        else:
            if k not in ("email", "url", "website", "ringkasan_isi", "uraian_ringkas", "daftar_obat", "ruang_lingkup"):
                sym = sorted(set(_OCR_GARBAGE_CHARS_RE.findall(val)))
                if sym:
                    hint = ' (kemungkinan "I"/"L")' if "!" in sym else ""
                    reasons.append(f'karakter anomali "{"".join(sym[:4])}"{hint}')
                emb = _EMBEDDED_DIGIT_WORD_RE.findall(val)
                # Exclude legitimate codes containing hyphens/slashes or short tokens
                emb = [w for w in emb if len(w) >= 4]
                if emb:
                    reasons.append(f'kemungkinan salah baca angka/huruf pada "{emb[0]}"')

        if reasons:
            anomalies[raw_k] = f'Anomali karakter: {"; ".join(reasons)} — harap periksa!'

    return anomalies


def apply_class_schema_and_validate(
    doc_type: str,
    structured: Dict[str, Any],
    avg_confidence: float,
    full_text: str = "",
) -> Tuple[Dict[str, Any], str, List[str]]:
    """Merge document_class metadata_schema fields and validate required/regex/confidence rules.

    Returns (updated_structured, verification_status, validation_issues).
    """
    updated = dict(structured or {})
    issues: List[str] = []

    try:
        cls = get_document_class_by_code(doc_type)
    except Exception:
        cls = None

    if not cls:
        status = "needs_review" if avg_confidence < 0.75 else "approved"
        if status == "needs_review":
            issues.append(f"Akurasi OCR rendah ({avg_confidence * 100:.1f}% < 75%)")
        return updated, status, issues

    min_conf = float(cls.get("min_confidence") or 0.85)
    if avg_confidence < min_conf:
        issues.append(
            f"Akurasi OCR ({avg_confidence * 100:.1f}%) di bawah ambang batas class '{cls['name']}' ({min_conf * 100:.0f}%)"
        )

    schema = cls.get("metadata_schema") or []
    if schema:
        fields = dict(updated.get("fields") or {})
        field_sources = dict(updated.get("field_sources") or {})
        for field_def in schema:
            fname = str(field_def.get("name", "")).strip()
            if not fname:
                continue
            label = field_def.get("label") or fname
            # Ensure defined class metadata field always appears in structured["fields"]
            if fname not in fields:
                m = re.search(
                    rf"(?:{re.escape(label)}|{re.escape(fname.replace('_', ' '))})\s*[:\-]\s*([^\n]+)",
                    full_text or "",
                    re.IGNORECASE,
                )
                fields[fname] = m.group(1).strip() if m else None

        # Universal Typo-Tolerant Fuzzy Label Rescue (<5ms CPU — rescues fields missed due to OCR label typos across ALL doc types!)
        rescue_missing_fields_fuzzy(
            doc_type=cls["code"],
            schema=schema,
            fields=fields,
            field_sources=field_sources,
            full_text=full_text or "",
        )

        # Stage 3: Optional 100% Offline Local LLM Fallback (Ollama / llama.cpp on localhost/LAN)
        # Never double-run when already extracted by Gemini Vision or Local Vision AI!
        already_llm_source = str(updated.get("source") or "") in ("gemini_vision_full", "local_vision_offline")
        try:
            sys_cfg = get_system_settings()
        except Exception:
            sys_cfg = {}

        if sys_cfg.get("llm_fallback_enabled") and not already_llm_source:
            missing_req_count = sum(
                1 for f in schema
                if f.get("required") and not str(fields.get(f.get("name", "")) or "").strip()
            )
            math_bad = bool((updated.get("math_check") or {}).get("checked")) and not bool(
                (updated.get("math_check") or {}).get("verified", True)
            )
            trigger_mode = sys_cfg.get("llm_trigger_mode", "fallback")
            # In fallback mode, only invoke CPU LLM if >= 2 required fields are missing or invoice math failed
            if trigger_mode == "always" or missing_req_count >= 2 or math_bad:
                llm_updates, llm_meta = extract_fields_with_local_llm(
                    full_text=full_text,
                    doc_type=cls["code"],
                    metadata_schema=schema,
                    existing_fields=fields,
                    endpoint_url=sys_cfg.get("llm_endpoint_url", "http://127.0.0.1:11434"),
                    model_name=sys_cfg.get("llm_model_name", "qwen2.5:3b"),
                    timeout_sec=min(12, int(sys_cfg.get("llm_timeout_seconds", 12))),
                )
                for k, v in llm_updates.items():
                    if not str(fields.get(k) or "").strip() or trigger_mode == "always":
                        fields[k] = v
                        field_sources[k] = f"local_llm ({llm_meta.get('model', 'local')})"
                updated["local_llm_fallback"] = llm_meta

        # Universal Cross-Class Field Sanitizer (anti-label bleed & Indonesian OCR normalizations across ALL 21+ classes)
        from app.fixed_layout_engine import sanitize_all_class_fields

        fields = sanitize_all_class_fields(cls["code"], fields)

        # Validate required fields & regex rules after Stage 1/2/3 extraction
        for field_def in schema:
            fname = str(field_def.get("name", "")).strip()
            if not fname:
                continue
            label = field_def.get("label") or fname
            val = fields.get(fname)
            val_str = str(val).strip() if val is not None else ""

            if field_def.get("required") and not val_str:
                issues.append(f"Field wajib kosong: {label}")
            elif val_str and field_def.get("regex"):
                try:
                    if not re.search(field_def["regex"], val_str):
                        issues.append(f"Format tidak sesuai pada '{label}': '{val_str}'")
                except re.error:
                    pass

        # Universal Character Anomaly Detection across ALL fields (e.g. 'HENDR!', 'BUD1', '3204O9...')
        label_map = {str(f.get("name", "")): (f.get("label") or f.get("name")) for f in schema if isinstance(f, dict)}
        field_anomalies = detect_field_character_anomalies(fields, schema=schema)
        if field_anomalies:
            updated["field_anomalies"] = field_anomalies
            for fk, warn_msg in field_anomalies.items():
                flbl = label_map.get(fk, fk.replace("_", " ").title())
                issues.append(f"Periksa '{flbl}' (\"{fields.get(fk)}\"): {warn_msg}")

        # Invoice mathematical reconciliation check
        math_check = updated.get("math_check") or {}
        if math_check.get("checked") and not math_check.get("verified", True):
            issues.append(
                f"Selisih perhitungan total Invoice: hasil rumus {math_check.get('expected_total')} "
                f"vs Grand Total terbaca {math_check.get('extracted_total')} (selisih {math_check.get('difference')})"
            )

        updated["fields"] = fields
        if field_sources:
            updated["field_sources"] = field_sources
        updated["class_name"] = cls["name"]
        updated["class_code"] = cls["code"]

    status = "needs_review" if issues else "approved"
    return updated, status, issues


def evaluate_workflow_validation(
    doc_type: str,
    fields: Dict[str, Any],
    avg_confidence: float = 1.0,
    math_check: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Evaluate structured per-rule workflow validation checks for Guided Export Gate."""
    checks: List[Dict[str, Any]] = []
    cls = None
    try:
        cls = get_document_class_by_code(doc_type)
    except Exception:
        cls = None

    min_conf = float((cls or {}).get("min_confidence") or 0.80)
    conf_ok = float(avg_confidence or 0.0) >= min_conf
    checks.append(
        {
            "id": "ocr_confidence",
            "type": "confidence",
            "field": None,
            "label": "Ambang Akurasi OCR",
            "passed": conf_ok,
            "message": (
                f"Akurasi OCR {(avg_confidence * 100):.1f}% memenuhi batas minimal ({min_conf * 100:.0f}%)"
                if conf_ok
                else f"Akurasi OCR {(avg_confidence * 100):.1f}% di bawah batas class ({min_conf * 100:.0f}%)"
            ),
        }
    )

    schema = (cls or {}).get("metadata_schema") or []
    for fdef in schema:
        fname = str(fdef.get("name") or "").strip()
        if not fname:
            continue
        label = str(fdef.get("label") or fname.replace("_", " ").title())
        val = str((fields or {}).get(fname) or "").strip()
        if fdef.get("required"):
            ok_req = bool(val)
            checks.append(
                {
                    "id": f"req_{fname}",
                    "type": "required",
                    "field": fname,
                    "label": label,
                    "passed": ok_req,
                    "message": (
                        f"Field wajib '{label}' terisi"
                        if ok_req
                        else f"Field wajib '{label}' masih kosong — klik untuk mengisi"
                    ),
                }
            )
        rx = str(fdef.get("regex") or "").strip()
        if rx and val:
            try:
                ok_rx = bool(re.search(rx, val))
            except re.error:
                ok_rx = True
            checks.append(
                {
                    "id": f"fmt_{fname}",
                    "type": "format",
                    "field": fname,
                    "label": label,
                    "passed": ok_rx,
                    "message": (
                        f"Format '{label}' valid"
                        if ok_rx
                        else f"Format '{label}' tidak sesuai pola ('{val}')"
                    ),
                }
            )

    if math_check and math_check.get("checked"):
        m_ok = bool(math_check.get("verified", True))
        checks.append(
            {
                "id": "invoice_math",
                "type": "math",
                "field": "grand_total",
                "label": "Validasi Matematika Invoice",
                "passed": m_ok,
                "message": (
                    "Perhitungan Subtotal + Pajak cocok dengan Grand Total"
                    if m_ok
                    else f"Selisih perhitungan Invoice ({math_check.get('difference', '')}) — periksa Subtotal / PPN / Grand Total"
                ),
            }
        )

    passed_count = sum(1 for c in checks if c["passed"])
    failed_checks = [c for c in checks if not c["passed"]]
    # Required & format checks are blocking; low confidence alone can be finalized once user verifies fields
    blocking_fails = [c for c in failed_checks if c["type"] in ("required", "format", "math")]
    return {
        "valid": len(blocking_fails) == 0,
        "all_passed": len(failed_checks) == 0,
        "passed_count": passed_count,
        "total_checks": len(checks),
        "blocking_count": len(blocking_fails),
        "checks": checks,
        "issues": [c["message"] for c in failed_checks],
    }


def _send_webhook_request(wh: Dict[str, Any], event_name: str, payload: Dict[str, Any]) -> Tuple[Optional[int], str]:
    from app.security import validate_webhook_url

    try:
        validate_webhook_url(str(wh.get("target_url") or ""))
    except ValueError as exc:
        record_webhook_delivery(wh["id"], 0, str(exc)[:300])
        return None, str(exc)
    headers = {
        "Content-Type": "application/json",
        "X-OCR-Event": event_name,
    }
    if wh.get("secret_header"):
        headers["X-Webhook-Secret"] = wh["secret_header"]
    try:
        res = requests.post(wh["target_url"], json=payload, headers=headers, timeout=10)
        record_webhook_delivery(wh["id"], res.status_code, "" if res.ok else res.text[:300])
        return res.status_code, "" if res.ok else res.text[:300]
    except Exception as exc:
        record_webhook_delivery(wh["id"], None, str(exc))
        return None, str(exc)


def dispatch_webhooks(event_name: str, doc_type: str, payload: Dict[str, Any]) -> None:
    """Fire matching active webhooks asynchronously without blocking OCR responses."""
    try:
        hooks = list_webhooks(active_only=True)
    except Exception:
        return

    dtype_low = (doc_type or "general").lower()
    matching = []
    for wh in hooks:
        events = wh.get("events") or []
        dtypes = [d.lower() for d in (wh.get("doc_types") or []) if d]
        if event_name not in events:
            continue
        if dtypes and dtype_low not in dtypes:
            continue
        matching.append(wh)

    if not matching:
        return

    envelope = {
        "event": event_name,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": payload,
    }

    def _worker() -> None:
        for wh in matching:
            _send_webhook_request(wh, event_name, envelope)

    threading.Thread(target=_worker, daemon=True).start()


def send_test_webhook(webhook_id: int) -> Dict[str, Any]:
    hooks = list_webhooks(active_only=False)
    wh = next((h for h in hooks if h["id"] == webhook_id), None)
    if not wh:
        raise ValueError("Webhook tidak ditemukan.")
    payload = {
        "event": "webhook.test",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": {
            "message": "Ping test dari OCR On-Premise CMS",
            "webhook_name": wh["name"],
        },
    }
    code, err = _send_webhook_request(wh, "webhook.test", payload)
    return {"webhook_id": webhook_id, "status_code": code, "error": err, "ok": bool(code and 200 <= code < 300)}


def export_cms_config_bundle() -> Dict[str, Any]:
    """Export all CMS configurations (Classes, Templates, Approved Learning, Vocabulary, Settings)."""
    return {
        "bundle_version": "1.0",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "system_settings": get_system_settings(),
        "document_classes": list_document_classes(active_only=False),
        "document_templates": list_document_templates(active_only=False),
        "learned_corrections": list_learned_corrections(status="approved", limit=2000),
        "custom_vocabulary": list_vocabulary(limit=5000),
    }


def import_cms_config_bundle(bundle: Dict[str, Any], actor: str) -> Dict[str, int]:
    """Restore/import a CMS configuration JSON bundle (idempotent upsert)."""
    counts = {
        "settings": 0,
        "classes": 0,
        "templates": 0,
        "learning_rules": 0,
        "vocabulary_words": 0,
    }

    if isinstance(bundle.get("system_settings"), dict):
        save_system_settings(bundle["system_settings"], updated_by=actor)
        counts["settings"] = len(bundle["system_settings"])

    for cls in bundle.get("document_classes") or []:
        if not cls.get("code") or not cls.get("name"):
            continue
        upsert_document_class(
            code=cls["code"],
            name=cls["name"],
            icon=cls.get("icon", "📄"),
            description=cls.get("description", ""),
            auto_keywords=cls.get("auto_keywords") or [],
            metadata_schema=cls.get("metadata_schema") or [],
            retention_days=cls.get("retention_days"),
            min_confidence=float(cls.get("min_confidence") or 0.85),
            is_active=bool(cls.get("is_active", True)),
        )
        counts["classes"] += 1

    existing_tpl_names = {t["name"] for t in list_document_templates(active_only=False)}
    for tpl in bundle.get("document_templates") or []:
        tname = (tpl.get("name") or "").strip()
        if not tname or tname in existing_tpl_names:
            continue
        create_document_template(
            name=tname,
            doc_type=tpl.get("doc_type", "custom"),
            match_keywords=tpl.get("match_keywords") or [],
            fields_schema=tpl.get("fields_schema") or [],
            created_by=actor,
        )
        counts["templates"] += 1

    for rule in bundle.get("learned_corrections") or []:
        if not rule.get("raw_value") or not rule.get("corrected_value"):
            continue
        upsert_learned_correction(
            doc_type=rule.get("doc_type", "all"),
            field_name=rule.get("field_name", "*"),
            raw_value=rule["raw_value"],
            corrected_value=rule["corrected_value"],
            created_by=actor,
            status="approved",
            approved_by=actor,
        )
        counts["learning_rules"] += 1

    vocab_by_cat: Dict[str, List[str]] = {}
    for item in bundle.get("custom_vocabulary") or []:
        w = (item.get("word") or "").strip()
        if w:
            cat = item.get("category", "general")
            vocab_by_cat.setdefault(cat, []).append(w)
    for cat, words in vocab_by_cat.items():
        counts["vocabulary_words"] += add_vocabulary_words(words, category=cat, created_by=actor)

    invalidate_vocab_cache()
    return counts
