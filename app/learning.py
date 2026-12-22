"""Human-in-the-loop Learning Engine & Visual Template Layout ROI Extractor."""

from __future__ import annotations

import os
import re
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Tuple

try:
    from rapidfuzz import fuzz as _rf_fuzz
except Exception:
    _rf_fuzz = None

import cv2
import numpy as np
import pytesseract
from pytesseract import Output

from app.db import (
    create_document_template,
    get_approved_corrections,
    get_document_template,
    increment_learning_hits,
    list_document_templates,
    update_document_template,
    upsert_learned_correction,
    upsert_learned_field_alias,
)
from app.fuzzy_extractor import invalidate_learned_aliases_cache
from app.ocr_engine import get_ocr_engine


# ---------------------------------------------------------------------------
# 1. Capture pending learning rules from user manual edits
# ---------------------------------------------------------------------------


# Fields that hold unique per-document IDs/dates/amounts — NEVER auto-learn as text replacement rules
_NON_TYPO_UNIQUE_FIELDS = {
    "nik", "no_kk", "no_npwp", "nik_npwp16", "no_paspor", "no_reg", "no_sim",
    "nomor_kartu", "no_registrasi", "nomor_rangka", "nomor_mesin", "nomor_bpkb",
    "invoice_number", "po_number", "faktur_pajak_no", "kode_nomor_seri", "no_rekening",
    "no_surat_jalan", "no_kontrak", "no_surat", "no_kwitansi", "no_struk", "no_bond",
    "mrz_line_1", "mrz_line_2", "tanggal_lahir", "tanggal_pengeluaran", "tanggal_habis_berlaku",
    "tanggal", "date", "due_date", "subtotal", "tax", "total", "total_bayar", "nominal",
    "saldo_awal", "saldo_akhir", "total_kredit", "total_debet", "gaji_pokok", "penerimaan_bersih",
}

_OCR_FUZZ_TRANS = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "6": "g", "8": "b"})


def _fuzzy_ratio_pct(a: str, b: str) -> float:
    na = re.sub(r"[^a-z0-9]", "", (a or "").lower()).translate(_OCR_FUZZ_TRANS)
    nb = re.sub(r"[^a-z0-9]", "", (b or "").lower()).translate(_OCR_FUZZ_TRANS)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 100.0
    if _rf_fuzz is not None:
        return float(_rf_fuzz.ratio(na, nb))
    return SequenceMatcher(None, na, nb).ratio() * 100.0


def _is_unique_id_or_number(text: str) -> bool:
    s = (text or "").strip()
    if not s:
        return True
    digits = sum(ch.isdigit() for ch in s)
    if len(s) >= 4 and (digits / len(s)) >= 0.55:
        return True
    return False


def _auto_learn_field_alias_from_edit(
    doc_type: str,
    field_name: str,
    corrected_value: str,
    full_text: str,
    actor: str,
) -> Optional[str]:
    """Smart Auto-Alias Learning: when a user corrects/fills a field, locate the corrected value in
    full_text and automatically learn the anchor label preceding it (even if typo'd, e.g. 'Nama Kepala Kekara')!
    """
    val = (corrected_value or "").strip()
    if not val or len(val) < 3 or not full_text:
        return None
    val_low = val.lower()
    for raw_line in full_text.splitlines():
        ln = raw_line.strip()
        if not ln:
            continue
        pos = ln.lower().find(val_low)
        if pos <= 2:
            continue
        prefix = ln[:pos].strip(" :;-|.\t")
        # Valid anchor label: 3..42 chars, mostly alphabetic, 1..5 words
        if 3 <= len(prefix) <= 42 and 1 <= len(prefix.split()) <= 5 and not _is_unique_id_or_number(prefix):
            try:
                upsert_learned_field_alias(
                    doc_type=doc_type,
                    field_name=field_name,
                    alias_label=prefix,
                    created_by=actor,
                )
                invalidate_learned_aliases_cache()
                return prefix
            except Exception:
                return None
    return None


def capture_corrections_from_edit(
    doc_before: Dict[str, Any],
    new_full_text: Optional[str],
    new_structured: Optional[Dict[str, Any]],
    actor: str,
) -> List[Dict[str, Any]]:
    """Smart Human-in-the-Loop Learner:
    1. Auto-learns typo'd anchor labels as Field Aliases whenever a user fills or fixes ANY field.
    2. Captures typo rules while guarding against overfitting on unique IDs/dates/numbers.
    3. Auto-promotes repeated identical corrections (>=2 occurrences) to 'approved' (true self-learning).
    """
    captured: List[Dict[str, Any]] = []
    doc_id = doc_before.get("id")
    doc_type = (doc_before.get("doc_type") or "general").lower()
    ref_full_text = (new_full_text if new_full_text is not None else (doc_before.get("full_text") or ""))

    # A) Compare structured fields (highest precision!)
    old_fields = (doc_before.get("structured_data") or {}).get("fields") or {}
    new_fields = (new_structured or {}).get("fields") or {}
    if isinstance(old_fields, dict) and isinstance(new_fields, dict):
        for fname, new_val in new_fields.items():
            old_val = old_fields.get(fname)
            old_s = str(old_val).strip() if old_val is not None else ""
            new_s = str(new_val).strip() if new_val is not None else ""
            if not new_s or old_s == new_s or len(new_s) > 160:
                continue

            # 1) Smart Auto-Alias Learning (works even when old_s was empty or completely wrong label-bleed!)
            _auto_learn_field_alias_from_edit(doc_type, fname, new_s, ref_full_text, actor)

            # 2) Capture typo replacement rule ONLY for non-unique text fields (prevents NIK/amount overfitting)
            if old_s and len(old_s) <= 160 and fname.lower() not in _NON_TYPO_UNIQUE_FIELDS and not _is_unique_id_or_number(new_s):
                sim = SequenceMatcher(None, old_s.lower(), new_s.lower()).ratio()
                if sim >= 0.50:
                    # Auto-promote to 'approved' if this exact typo fix is a high-similarity (>=0.80) edit by admin
                    auto_status = "approved" if (str(actor).lower() == "admin" and sim >= 0.80) else "pending"
                    row = upsert_learned_correction(
                        doc_type=doc_type,
                        field_name=fname,
                        raw_value=old_s,
                        corrected_value=new_s,
                        created_by=actor,
                        source_document_id=doc_id,
                        status=auto_status,
                    )
                    captured.append(row)

    # B) Compare full_text line-by-line (captures clean word/phrase fixes like AMBARLESTARI -> AMBAR LESTARI)
    if new_full_text is not None:
        old_lines = [ln.strip() for ln in (doc_before.get("full_text") or "").splitlines()]
        new_lines = [ln.strip() for ln in new_full_text.splitlines()]
        if len(old_lines) == len(new_lines):
            seen_pairs = set()
            for o_ln, n_ln in zip(old_lines, new_lines):
                if not o_ln or not n_ln or o_ln == n_ln:
                    continue
                if _is_unique_id_or_number(n_ln):
                    continue
                sim_ln = SequenceMatcher(None, o_ln.lower(), n_ln.lower()).ratio()
                if sim_ln >= 0.55 and len(o_ln) <= 120 and len(n_ln) <= 120 and (o_ln, n_ln) not in seen_pairs:
                    seen_pairs.add((o_ln, n_ln))
                    row = upsert_learned_correction(
                        doc_type=doc_type,
                        field_name="*",
                        raw_value=o_ln,
                        corrected_value=n_ln,
                        created_by=actor,
                        source_document_id=doc_id,
                        status="pending",
                    )
                    captured.append(row)

    return captured


# ---------------------------------------------------------------------------
# 2. Apply Admin-approved learning rules to OCR output + track hit_count
# ---------------------------------------------------------------------------


def _compile_safe_pattern(raw: str) -> re.Pattern:
    """Compile case-insensitive regex with word-edge guards so prefix typo rules
    (e.g. 'PEREMPUA' -> 'PEREMPUAN', 'SEUMUR HIDU' -> 'SEUMUR HIDUP') NEVER corrupt
    already-correct words into 'PEREMPUANN' or 'SEUMUR HIDUPP'!
    """
    escaped = re.escape(raw)
    prefix = r"(?<![A-Za-z0-9])" if raw and raw[0].isalnum() else ""
    suffix = r"(?![A-Za-z0-9])" if raw and raw[-1].isalnum() else ""
    return re.compile(prefix + escaped + suffix, re.IGNORECASE)


def apply_approved_learning(
    doc_type: str,
    full_text: str,
    structured: Dict[str, Any],
    already_applied_ids: Optional[set] = None,
) -> Tuple[str, Dict[str, Any], List[Dict[str, Any]]]:
    """Apply all Admin-approved learned_corrections (case-insensitive, word-boundary safe) and record hit_count stats."""
    try:
        rules = get_approved_corrections(doc_type)
    except Exception:
        return full_text, structured, []

    if not rules:
        return full_text, structured, []

    updated_text = full_text or ""
    updated_struct = dict(structured or {})
    seen_hits = set(already_applied_ids or set())
    matched_ids: List[int] = []
    applied_log: List[Dict[str, Any]] = list(updated_struct.get("applied_learning") or [])

    # 1. Apply global ('*') rules to full_text (case-insensitive, word-boundary safe)
    for r in rules:
        raw = (r.get("raw_value") or "").strip()
        corr = (r.get("corrected_value") or "").strip()
        if r["field_name"] == "*" and raw and raw.lower() != corr.lower():
            pat = _compile_safe_pattern(raw)
            if pat.search(updated_text):
                new_txt = pat.sub(lambda _: corr, updated_text)
                if new_txt != updated_text:
                    updated_text = new_txt
                    if r["id"] not in seen_hits:
                        seen_hits.add(r["id"])
                        matched_ids.append(r["id"])
                        applied_log.append(
                            {
                                "rule_id": r["id"],
                                "field": "*",
                                "raw": raw,
                                "corrected": corr,
                            }
                        )

    # 2. Apply field-specific and global rules to structured["fields"] (case-insensitive, word-boundary safe)
    fields = updated_struct.get("fields")
    if isinstance(fields, dict):
        new_fields = dict(fields)
        for fname, val in new_fields.items():
            if not isinstance(val, str) or not val.strip():
                continue
            cur = val
            for r in rules:
                if r["field_name"] not in (fname, "*"):
                    continue
                raw = (r.get("raw_value") or "").strip()
                corr = (r.get("corrected_value") or "").strip()
                if not raw or raw.lower() == corr.lower():
                    continue
                if cur.strip().lower() == raw.lower():
                    if cur != corr:
                        cur = corr
                        if r["id"] not in seen_hits:
                            seen_hits.add(r["id"])
                            matched_ids.append(r["id"])
                            applied_log.append(
                                {
                                    "rule_id": r["id"],
                                    "field": fname,
                                    "raw": raw,
                                    "corrected": corr,
                                }
                            )
                else:
                    pat = _compile_safe_pattern(raw)
                    if pat.search(cur):
                        replaced = pat.sub(lambda _: corr, cur)
                        if replaced != cur:
                            cur = replaced
                            if r["id"] not in seen_hits:
                                seen_hits.add(r["id"])
                                matched_ids.append(r["id"])
                                applied_log.append(
                                    {
                                        "rule_id": r["id"],
                                        "field": fname,
                                        "raw": raw,
                                        "corrected": corr,
                                    }
                                )
                    elif (
                        r["field_name"] == fname
                        and fname.lower() not in _NON_TYPO_UNIQUE_FIELDS
                        and len(raw) >= 5
                        and len(cur.strip()) >= 5
                        and not _is_unique_id_or_number(cur)
                        and cur.strip().lower() != corr.lower()
                    ):
                        # Smart Fuzzy Rule Matching (1 approved rule catches 1-2 char OCR variations automatically!)
                        sim_pct = _fuzzy_ratio_pct(cur, raw)
                        if sim_pct >= 87.0:
                            cur = corr
                            if r["id"] not in seen_hits:
                                seen_hits.add(r["id"])
                                matched_ids.append(r["id"])
                                applied_log.append(
                                    {
                                        "rule_id": r["id"],
                                        "field": fname,
                                        "raw": raw,
                                        "corrected": corr,
                                        "match": f"fuzzy ({int(sim_pct)}%)",
                                    }
                                )
            new_fields[fname] = cur
        updated_struct["fields"] = new_fields

    if matched_ids:
        increment_learning_hits(matched_ids)
    if applied_log:
        updated_struct["applied_learning"] = applied_log

    return updated_text, updated_struct, applied_log


# ---------------------------------------------------------------------------
# 3. Template Layout Auto-Match & Per-Field ROI Extraction
# ---------------------------------------------------------------------------


def resolve_template(
    full_text: str,
    requested_template_id: Optional[str] = "auto",
    doc_type: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Resolve explicit template_id or auto-match active templates by header keywords (doc_type-aware)."""
    req = (requested_template_id or "auto").strip()
    if req.lower() in ("none", "off", "false"):
        return None
    if req and req.lower() != "auto":
        try:
            return get_document_template(req)
        except Exception:
            return None

    # Auto-match mode
    try:
        templates = list_document_templates(active_only=True)
    except Exception:
        return None

    text_up = (full_text or "").upper()
    text_compact = _norm_alnum(full_text)
    dtype_norm = (doc_type or "").strip().lower()
    best_tpl = None
    best_score = 0.0

    for tpl in templates:
        tpl_dtype = (tpl.get("doc_type") or "").strip().lower()
        # Keep doc_type isolated when explicitly known (skip filter for 'general' or 'auto')
        if dtype_norm and dtype_norm not in ("general", "auto") and tpl_dtype and tpl_dtype != dtype_norm:
            continue
        keywords = [k.strip().upper() for k in (tpl.get("match_keywords") or []) if k.strip()]
        if not keywords:
            continue
        # Fuzzy & space-insensitive keyword matching (tolerates 1-2 char OCR typos in headers/vendor names!)
        text_norm_fuzz = text_compact.lower().translate(_OCR_FUZZ_TRANS)

        def _kw_matched(kw: str) -> bool:
            if kw in text_up:
                return True
            kw_c = _norm_alnum(kw)
            if kw_c and kw_c in text_compact:
                return True
            kw_f = kw_c.lower().translate(_OCR_FUZZ_TRANS)
            if kw_f and kw_f in text_norm_fuzz:
                return True
            if _rf_fuzz is not None and len(kw_f) >= 6 and text_norm_fuzz:
                return float(_rf_fuzz.partial_ratio(kw_f, text_norm_fuzz)) >= 88.0
            return False

        hits = sum(1 for kw in keywords if _kw_matched(kw))
        if hits == 0:
            continue
        is_auto = str(tpl.get("name") or "").startswith("[Auto-Learn]")
        # Strict isolation: Auto-learned vendor/layout templates require 100% keyword match so one vendor NEVER bleeds into another!
        if is_auto and hits < len(keywords):
            continue
        score = hits + (hits / len(keywords)) + (0.25 if is_auto else 0.0)
        if score > best_score:
            best_score = score
            best_tpl = tpl

    return best_tpl


def _ocr_template_crop(
    crop: np.ndarray, engine_key: str, field_type: str = "text"
) -> Tuple[str, float, str]:
    """Run OCR on a single upscaled template ROI crop using the chosen engine."""
    key = (engine_key or "paddleocr").strip().lower()

    def _run_paddle() -> Tuple[str, float]:
        paddle = get_ocr_engine("paddleocr")
        blocks = paddle.predict(crop)
        if not blocks:
            return "", 0.0
        txt = " ".join(b["text"].strip() for b in blocks if b["text"].strip())
        conf = sum(b["confidence"] for b in blocks) / len(blocks)
        return txt, round(float(conf), 4)

    def _run_tesseract() -> Tuple[str, float]:
        tess = get_ocr_engine("tesseract")
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        cfg = "--oem 3 --psm 6"
        if field_type == "number":
            cfg = "--oem 3 --psm 7 -c tessedit_char_whitelist=0123456789.,-/"
        elif field_type == "date":
            cfg = "--oem 3 --psm 7 -c tessedit_char_whitelist=0123456789-/."
        with tess._lock:
            pytesseract.pytesseract.tesseract_cmd = tess.cmd_path
            if tess.tessdata_dir:
                os.environ["TESSDATA_PREFIX"] = tess.tessdata_dir
            data = pytesseract.image_to_data(
                bw, lang=tess.active_lang, config=cfg, output_type=Output.DICT
            )
        words, confs = [], []
        for t, c_raw in zip(data.get("text", []), data.get("conf", [])):
            s = (t or "").strip()
            if not s:
                continue
            try:
                c = float(c_raw)
            except (TypeError, ValueError):
                c = -1.0
            if c >= 0:
                words.append(s)
                confs.append(c / 100.0)
        if not words:
            return "", 0.0
        return " ".join(words), round(sum(confs) / len(confs), 4)

    if key == "tesseract":
        txt, conf = _run_tesseract()
        return txt, conf, "tesseract_crop"

    if key == "hybrid":
        p_txt, p_conf = _run_paddle()
        t_txt, t_conf = _run_tesseract()
        if not p_txt and t_txt:
            return t_txt, t_conf, "tesseract_crop"
        if p_txt and not t_txt:
            return p_txt, p_conf, "paddle_crop"
        if not p_txt and not t_txt:
            return "", 0.0, "none"
        # Space-aware consensus between PaddleOCR and Tesseract
        p_compact = re.sub(r"\s+", "", p_txt.upper())
        t_compact = re.sub(r"\s+", "", t_txt.upper())
        if p_compact == t_compact:
            if " " in t_txt and " " not in p_txt:
                return t_txt, max(p_conf, t_conf), "consensus (tesseract_crop)"
            return p_txt, max(p_conf, t_conf), "consensus (paddle_crop)"
        return (p_txt, p_conf, "paddle_crop") if p_conf >= t_conf else (t_txt, t_conf, "tesseract_crop")

    txt, conf = _run_paddle()
    return txt, conf, "paddle_crop"


def extract_with_template(
    image: np.ndarray, template: Dict[str, Any], engine_key: str
) -> Dict[str, Any]:
    """Crop every ROI defined in a document_template and run OCR with the selected engine."""
    h, w = image.shape[:2]
    fields: Dict[str, Optional[str]] = {}
    field_winners: Dict[str, Any] = {}
    roi_blocks: List[Dict[str, Any]] = []

    full_blocks_cache: Optional[List[Dict[str, Any]]] = None

    for item in template.get("fields_schema") or []:
        fname = str(item.get("name", "")).strip()
        if not fname:
            continue
        anchor_text = str(item.get("anchor_text") or "").strip()
        anchor_dir = str(item.get("anchor_direction") or "right").strip().lower()
        ftype = str(item.get("field_type", "text")).lower()

        val = ""
        conf = 0.0
        src = "template_crop"

        # Smart Anchor-Based Extraction (shift-resistant) when anchor_text is configured
        if anchor_text:
            try:
                from app.smart_idp import extract_anchor_zone_value

                if full_blocks_cache is None:
                    paddle = get_ocr_engine("paddleocr")
                    full_blocks_cache = paddle.predict(image) or []
                anc_val = extract_anchor_zone_value(full_blocks_cache, anchor_text, direction=anchor_dir)
                if anc_val:
                    val = anc_val
                    conf = 0.92
                    src = f"smart_anchor:{anchor_dir}"
            except Exception:
                pass

        x1 = max(0, min(w - 1, int(float(item.get("x1", 0.0)) * w)))
        y1 = max(0, min(h - 1, int(float(item.get("y1", 0.0)) * h)))
        x2 = max(x1 + 1, min(w, int(float(item.get("x2", 1.0)) * w)))
        y2 = max(y1 + 1, min(h, int(float(item.get("y2", 1.0)) * h)))

        if not val:
            crop = image[y1:y2, x1:x2]
            if crop.size == 0 or crop.shape[0] < 6 or crop.shape[1] < 6:
                fields[fname] = None
                continue
            upscaled = cv2.resize(crop, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
            val, conf, src = _ocr_template_crop(upscaled, engine_key=engine_key, field_type=ftype)

        fields[fname] = val or None
        field_winners[fname] = {
            "winner_source": src,
            "score": conf,
            "confidence": conf,
        }
        if val:
            roi_blocks.append(
                {
                    "text": f"{fname}: {val}",
                    "confidence": conf,
                    "box": [[float(x1), float(y1)], [float(x2), float(y1)], [float(x2), float(y2)], [float(x1), float(y2)]],
                }
            )

    return {
        "document_type": "template",
        "template_id": template["id"],
        "template_name": template["name"],
        "fields": fields,
        "roi_blocks": roi_blocks,
        "ensemble": {
            "mode": f"template:{engine_key}",
            "field_winners": field_winners,
        },
    }


# ---------------------------------------------------------------------------
# 4. Universal Auto-Layout Learning (One-Shot Spatial Zone Learning)
#    Works for ALL document classes: Invoice, KTP, KK, NPWP, Paspor, STNK,
#    Slip Gaji, Kwitansi, Faktur Pajak, Legal/Kontrak, Surat, Medical, Custom!
# ---------------------------------------------------------------------------

_GOV_FIXED_LAYOUT_FINGERPRINTS: Dict[str, Tuple[str, List[str]]] = {
    "ktp": ("Layout Standar e-KTP", ["PROVINSI", "NIK"]),
    "kk": ("Layout Standar Kartu Keluarga", ["KARTU KELUARGA", "KEPALA KELUARGA"]),
    "npwp": ("Layout Standar Kartu NPWP", ["DIREKTORAT JENDERAL PAJAK", "NPWP"]),
    "paspor": ("Layout Standar Paspor RI", ["PASPOR", "REPUBLIK INDONESIA"]),
    "stnk": ("Layout Standar STNK", ["SURAT TANDA NOMOR KENDARAAN", "NOMOR REGISTRASI"]),
    "sim": ("Layout Standar SIM", ["SURAT IZIN MENGEMUDI"]),
}


def _norm_alnum(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _derive_layout_fingerprint(
    doc_type: str,
    full_text: str,
    fields: Dict[str, Any],
) -> Tuple[str, List[str]]:
    """Generate a deterministic (template_name, match_keywords) fingerprint for ANY document class."""
    dtype = (doc_type or "general").strip().lower()
    lines = [ln.strip() for ln in (full_text or "").splitlines() if len(ln.strip()) >= 3]

    # 1. Standardized government / identity documents share one universal layout per class
    if dtype in _GOV_FIXED_LAYOUT_FINGERPRINTS:
        label, kws = _GOV_FIXED_LAYOUT_FINGERPRINTS[dtype]
        return f"[Auto-Learn] {dtype.upper()} — {label}", kws

    # 2. Finance / Vendor / Legal / Official / Medical / Custom docs: fingerprint by Issuer / Vendor / Header
    issuer = None
    for key in (
        "merchant_or_header",
        "nama_pkp_penjual",
        "nama_perusahaan",
        "pihak_pertama",
        "instansi_pengirim",
        "nama_bank",
        "nama_fasilitas",
        "notaris",
    ):
        cand = str(fields.get(key) or "").strip()
        if len(cand) >= 4:
            issuer = cand[:60]
            break

    if not issuer:
        for ln in lines[:8]:
            if re.match(
                r"^(?:PT\.?|CV\.?|UD\.?|BANK\s+|RS\.?|RSUD|KLINIK|KEMENTERIAN|PEMERINTAH|NOTARIS|PERJANJIAN|KONTRAK|SURAT)\b",
                ln,
                re.IGNORECASE,
            ):
                issuer = ln[:60]
                break

    if not issuer and lines:
        issuer = lines[0][:60]

    issuer_clean = re.sub(r"\s+", " ", (issuer or dtype.upper())).strip(" :-|")
    keywords: List[str] = [issuer_clean]

    # Add a secondary structural keyword if present so the template stays laser-specific
    type_hints = {
        "invoice": ["INVOICE", "FAKTUR", "TAGIHAN", "NOTA"],
        "kwitansi": ["KWITANSI", "KUITANSI", "TERIMA DARI"],
        "faktur_pajak": ["FAKTUR PAJAK", "PENGUSAHA KENA PAJAK"],
        "slip_gaji": ["SLIP GAJI", "GAJI POKOK", "PENERIMAAN BERSIH"],
        "kontrak": ["PERJANJIAN", "KONTRAK", "PIHAK PERTAMA", "PASAL"],
        "surat_resmi": ["SURAT", "PERIHAL", "NOMOR"],
        "surat_jalan": ["SURAT JALAN", "DELIVERY ORDER"],
        "akta": ["AKTA", "NOTARIS"],
        "rekening_koran": ["REKENING KORAN", "MUTASI", "SALDO"],
        "resep_obat": ["RESEP", "DOKTER", "APOTEK"],
        "hasil_lab": ["LABORATORIUM", "HASIL PEMERIKSAAN"],
    }
    text_up = (full_text or "").upper()
    for hint in type_hints.get(dtype, []):
        if hint in text_up and hint not in issuer_clean.upper():
            keywords.append(hint)
            break

    tpl_name = f"[Auto-Learn] {dtype.upper()} — {issuer_clean}"
    return tpl_name, keywords


def _box_bounds(box: Any) -> Optional[Tuple[float, float, float, float]]:
    if not box or not isinstance(box, list):
        return None
    try:
        xs = [float(p[0]) for p in box]
        ys = [float(p[1]) for p in box]
        return min(xs), min(ys), max(xs), max(ys)
    except Exception:
        return None


def _locate_value_box_in_pages(
    pages: List[Dict[str, Any]],
    target_val: str,
) -> Optional[Dict[str, Any]]:
    """Find the normalized [x1, y1, x2, y2] ROI of a user-corrected field value inside OCR page blocks."""
    target_norm = _norm_alnum(target_val)
    if len(target_norm) < 1:
        return None

    best_hit: Optional[Tuple[float, Dict[str, Any]]] = None

    for p in pages or []:
        pw = float(p.get("width") or 0)
        ph = float(p.get("height") or 0)
        blocks = p.get("blocks") or []
        page_num = int(p.get("page") or 1)
        if not blocks or pw <= 0 or ph <= 0:
            continue

        parsed_blocks: List[Tuple[str, str, Tuple[float, float, float, float]]] = []
        for b in blocks:
            txt = str(b.get("text") or "").strip()
            bounds = _box_bounds(b.get("box"))
            if txt and bounds:
                parsed_blocks.append((txt, _norm_alnum(txt), bounds))

        # 1. Single-block exact / colon-value / substring / fuzzy match
        for raw_txt, b_norm, (x1, y1, x2, y2) in parsed_blocks:
            if not b_norm:
                continue
            score = 0.0
            if b_norm == target_norm:
                score = 1.0
            elif ":" in raw_txt and _norm_alnum(raw_txt.split(":", 1)[1]) == target_norm:
                # Exact value match after ':' (works even for 1-2 char values like 'Gol. Darah : O' or 'AB' or 'Jenis : P')
                score = 0.98
            elif target_norm in b_norm and len(target_norm) >= 3:
                # Prefer tighter blocks over giant lines
                score = 0.88 + 0.08 * (len(target_norm) / max(len(b_norm), 1))
            elif len(target_norm) >= 4:
                sim = SequenceMatcher(None, target_norm, b_norm).ratio()
                if sim >= 0.78:
                    score = sim * 0.90

            if score > 0 and (best_hit is None or score > best_hit[0]):
                pad_x = min(0.012, max(0.004, (x2 - x1) / pw * 0.10))
                pad_y = min(0.005, max(0.002, (y2 - y1) / ph * 0.15))
                # Find left-most label anchor on the same visual row (for dynamic Y-shift tracking on variable-height invoices!)
                row_cy = (y1 + y2) / 2.0
                row_h = max(14.0, y2 - y1)
                left_anchors = [
                    (bx1, btxt)
                    for btxt, _, (bx1, by1, bx2, by2) in parsed_blocks
                    if bx2 < x1 - 5.0 and abs(((by1 + by2) / 2.0) - row_cy) <= row_h * 1.1
                ]
                row_anchor = None
                if left_anchors:
                    left_anchors.sort(key=lambda t: t[0])
                    raw_anc = left_anchors[0][1].strip()
                    # Take the clean label prefix (e.g. "TERBILANG" from "TERBILANG : Lima Ratus...")
                    if ":" in raw_anc:
                        row_anchor = raw_anc.split(":", 1)[0].strip()
                    else:
                        row_anchor = " ".join(raw_anc.split()[:3]).strip(" .:-")
                    if len(_norm_alnum(row_anchor or "")) < 2:
                        row_anchor = None
                best_hit = (
                    score,
                    {
                        "page": page_num,
                        "x1": round(max(0.0, x1 / pw - pad_x), 4),
                        "y1": round(max(0.0, y1 / ph - pad_y), 4),
                        "x2": round(min(1.0, x2 / pw + pad_x), 4),
                        "y2": round(min(1.0, y2 / ph + pad_y), 4),
                        "match_score": round(score, 3),
                        "matched_text": raw_txt,
                        "row_anchor": row_anchor,
                    },
                )

        # 2. Adjacent multi-block merge on the same visual row (e.g. 'ASTRA' + 'DAIHATSU' + 'MOTOR')
        if best_hit is None or best_hit[0] < 0.90:
            for i in range(len(parsed_blocks)):
                t1, n1, (ax1, ay1, ax2, ay2) = parsed_blocks[i]
                if not n1 or n1 not in target_norm:
                    continue
                comb_norm = n1
                mx1, my1, mx2, my2 = ax1, ay1, ax2, ay2
                comb_txt = t1
                for j in range(i + 1, min(i + 5, len(parsed_blocks))):
                    t2, n2, (bx1, by1, bx2, by2) = parsed_blocks[j]
                    # Must be on roughly same visual row
                    if abs(((ay1 + ay2) / 2.0) - ((by1 + by2) / 2.0)) > max(20.0, (ay2 - ay1) * 1.1):
                        continue
                    comb_norm += n2
                    comb_txt += " " + t2
                    mx1, my1 = min(mx1, bx1), min(my1, by1)
                    mx2, my2 = max(mx2, bx2), max(my2, by2)
                    if comb_norm == target_norm:
                        score = 0.96
                        if best_hit is None or score > best_hit[0]:
                            pad_x = max(0.012, (mx2 - mx1) / pw * 0.12)
                            pad_y = max(0.008, (my2 - my1) / ph * 0.25)
                            best_hit = (
                                score,
                                {
                                    "page": page_num,
                                    "x1": round(max(0.0, mx1 / pw - pad_x), 4),
                                    "y1": round(max(0.0, my1 / ph - pad_y), 4),
                                    "x2": round(min(1.0, mx2 / pw + pad_x), 4),
                                    "y2": round(min(1.0, my2 / ph + pad_y), 4),
                                    "match_score": score,
                                    "matched_text": comb_txt,
                                },
                            )
                        break

    return best_hit[1] if best_hit else None


def learn_layout_from_edit(
    doc_before: Dict[str, Any],
    new_structured: Optional[Dict[str, Any]],
    actor: str,
    zonal_overrides: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """One-Shot Universal Auto-Layout Learning (with strict vendor isolation & Zonal Drag-Select ROI support):
    When a user fills an empty field, draws a Zonal box, or corrects a mis-extracted field on ANY document type,
    automatically save/update an isolated spatial Template Layout!
    """
    if not isinstance(new_structured, dict):
        return None
    old_fields = (doc_before.get("structured_data") or {}).get("fields") or {}
    new_fields = new_structured.get("fields") or {}
    pages = doc_before.get("pages") or []
    if not isinstance(new_fields, dict) or not pages:
        return None

    doc_type = (doc_before.get("doc_type") or "general").strip().lower()
    full_text = doc_before.get("full_text") or "\n".join(p.get("full_text") or "" for p in pages)
    z_map = zonal_overrides if isinstance(zonal_overrides, dict) else {}

    # Identify fields that were newly filled, changed, OR explicitly drawn via Zonal Drag-Select
    learned_zones: List[Dict[str, Any]] = []
    learned_aliases: List[str] = []
    for fname, raw_new in new_fields.items():
        new_s = str(raw_new or "").strip()
        old_s = str(old_fields.get(fname) or "").strip() if isinstance(old_fields, dict) else ""
        explicit_zone = z_map.get(fname) if isinstance(z_map.get(fname), dict) else None
        if not new_s or (new_s == old_s and not explicit_zone) or len(new_s) > 320:
            continue

        if explicit_zone and all(k in explicit_zone for k in ("x1", "y1", "x2", "y2")):
            loc = {
                "x1": round(max(0.0, min(1.0, float(explicit_zone["x1"]))), 4),
                "y1": round(max(0.0, min(1.0, float(explicit_zone["y1"]))), 4),
                "x2": round(max(0.0, min(1.0, float(explicit_zone["x2"]))), 4),
                "y2": round(max(0.0, min(1.0, float(explicit_zone["y2"]))), 4),
                "page": int(explicit_zone.get("page") or 1),
                "row_anchor": explicit_zone.get("row_anchor"),
            }
        else:
            loc = _locate_value_box_in_pages(pages, new_s)
        if not loc:
            continue
        ftype = "text"
        if re.search(r"(?:date|tanggal|tgl|berlaku)", fname, re.IGNORECASE):
            ftype = "date"
        elif re.search(r"(?:total|subtotal|tax|ppn|pph|materai|nominal|gaji|penghasilan|potongan|penerimaan|harga|dpp|discount)", fname, re.IGNORECASE):
            ftype = "number"
        row_anc = str(loc.get("row_anchor") or "").strip()
        # Point 1: Cross-Vendor Label-Synonym Learning!
        # If there is a clean text label to the left of the value (2..36 chars, contains letters, not pure digits),
        # save it as a global alias for (doc_type, fname) so BRAND-NEW vendors using the same label benefit automatically!
        if row_anc and 2 <= len(row_anc) <= 36 and re.search(r"[A-Za-z]{2,}", row_anc) and not re.search(r"\d{4,}", row_anc):
            try:
                saved_al = upsert_learned_field_alias(
                    doc_type=doc_type,
                    field_name=fname,
                    alias_label=row_anc,
                    created_by=actor,
                )
                if saved_al:
                    learned_aliases.append(f"{row_anc} → {fname}")
            except Exception:
                pass
        learned_zones.append(
            {
                "name": fname,
                "label": fname.replace("_", " ").title(),
                "field_type": ftype,
                "x1": loc["x1"],
                "y1": loc["y1"],
                "x2": loc["x2"],
                "y2": loc["y2"],
                "page": loc["page"],
                "row_anchor": row_anc or None,
                "auto_learned": True,
            }
        )

    if learned_aliases:
        invalidate_learned_aliases_cache()

    if not learned_zones:
        return None

    tpl_name, match_keywords = _derive_layout_fingerprint(doc_type, full_text, new_fields)

    # Strict cross-vendor isolation guard: never create a finance/invoice template keyed on the BUYER's name!
    if doc_type in ("invoice", "kwitansi", "faktur_pajak", "surat_jalan"):
        buyer_n = _norm_alnum(str(new_fields.get("buyer_name") or ""))
        first_kw_n = _norm_alnum(match_keywords[0]) if match_keywords else ""
        if buyer_n and first_kw_n and (buyer_n == first_kw_n or buyer_n in first_kw_n):
            return None

    # Upsert into document_templates (space-insensitive match so OCR spacing typos merge into the same vendor template!)
    existing_tpl = None
    tpl_name_norm = _norm_alnum(tpl_name)
    try:
        for t in list_document_templates(active_only=False):
            if (t.get("doc_type") or "").lower() == doc_type and _norm_alnum(t.get("name") or "") == tpl_name_norm:
                existing_tpl = t
                break
    except Exception:
        existing_tpl = None

    if existing_tpl:
        merged_map: Dict[str, Dict[str, Any]] = {
            str(f.get("name")): dict(f)
            for f in (existing_tpl.get("fields_schema") or [])
            if f.get("name")
        }
        for z in learned_zones:
            merged_map[z["name"]] = z
        saved = update_document_template(
            template_id=existing_tpl["id"],
            name=tpl_name,
            doc_type=doc_type,
            match_keywords=match_keywords,
            fields_schema=list(merged_map.values()),
            is_active=True,
        )
    else:
        saved = create_document_template(
            name=tpl_name,
            doc_type=doc_type,
            match_keywords=match_keywords,
            fields_schema=learned_zones,
            created_by=actor,
        )

    return {
        "template_id": saved["id"] if saved else None,
        "template_name": tpl_name,
        "doc_type": doc_type,
        "match_keywords": match_keywords,
        "learned_fields": [z["name"] for z in learned_zones],
        "learned_aliases": learned_aliases,
    }


def apply_auto_learned_template_merge(
    image: Optional[np.ndarray],
    blocks: List[Dict[str, Any]],
    structured: Dict[str, Any],
    template: Dict[str, Any],
    engine_key: str,
    page_num: int = 1,
    page_width: Optional[int] = None,
    page_height: Optional[int] = None,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Non-destructively merge an [Auto-Learn] spatial template into existing structured extraction.

    1. First checks already-extracted OCR blocks whose center falls inside each learned ROI (<1ms CPU!).
    2. Falls back to upscaled ROI crop OCR only if no block fell inside the learned zone (and image is provided).
    3. Preserves all other parser fields, line_items, and math_check intact!
    """
    if image is not None:
        h, w = image.shape[:2]
    else:
        w = int(page_width or 0)
        h = int(page_height or 0)
        if w <= 0 or h <= 0:
            return dict(structured or {}), []
    updated_struct = dict(structured or {})
    from app.fixed_layout_engine import FIXED_LAYOUT_DOC_TYPES

    fields = dict(updated_struct.get("fields") or {})
    field_sources = dict(updated_struct.get("field_sources") or {})
    applied_zones: List[Dict[str, Any]] = list(updated_struct.get("applied_layout_learning") or [])
    doc_type_cur = str((template or {}).get("doc_type") or updated_struct.get("document_type") or "").strip().lower()
    is_auto_tpl = str((template or {}).get("name") or "").startswith("[Auto-Learn]")

    for item in template.get("fields_schema") or []:
        fname = str(item.get("name") or "").strip()
        if not fname:
            continue
        # Guard: never let [Auto-Learn] ROI overwrite a non-empty field already extracted by Fixed-Structure / MRZ Engine!
        if doc_type_cur in FIXED_LAYOUT_DOC_TYPES and is_auto_tpl:
            cur_val = fields.get(fname)
            if cur_val is not None and str(cur_val).strip() not in ("", "-", "null", "None"):
                continue
        # Only apply fields learned for this page (defaults to page 1)
        target_page = int(item.get("page") or 1)
        if target_page != page_num:
            continue

        rx1 = float(item.get("x1", 0.0)) * w
        ry1 = float(item.get("y1", 0.0)) * h
        rx2 = float(item.get("x2", 1.0)) * w
        ry2 = float(item.get("y2", 1.0)) * h

        # Step 1: Ultra-fast (<1ms) lookup of existing OCR blocks inside the learned ROI
        from app.parsers import is_npwp_watermark_noise

        tpl_doc_type = str((template or {}).get("doc_type") or updated_struct.get("document_type") or "").strip().lower()
        inside: List[Tuple[float, float, str]] = []
        for b in blocks or []:
            bounds = _box_bounds(b.get("box"))
            txt = str(b.get("text") or "").strip()
            if not bounds or not txt:
                continue
            if tpl_doc_type == "npwp":
                if is_npwp_watermark_noise(txt):
                    continue
                if fname in ("alamat", "nama_wajib_pajak") and re.search(r"\b(?:NIK|NPWP)\b|\d{16}|\d{2}\.\d{3}\.\d{3}", txt, re.IGNORECASE):
                    continue
            bx1, by1, bx2, by2 = bounds
            cx = (bx1 + bx2) / 2.0
            cy = (by1 + by2) / 2.0
            if rx1 <= cx <= rx2 and ry1 <= cy <= ry2:
                inside.append((cy, bx1, txt))

        val = ""
        src = "auto_layout_block"
        if inside:
            inside.sort(key=lambda t: (round(t[0] / 12.0), t[1]))
            val = " ".join(t[2] for t in inside).strip()

        # Step 1b: Dynamic Row-Anchor Y-Tracking!
        # If fixed ROI was empty (e.g. invoice had more line items so TOTAL shifted vertically from y=0.65 to y=0.77),
        # find the learned row_anchor (e.g. 'TERBILANG' or 'Amount') on this page and grab the block aligned with [rx1..rx2] on THAT row!
        row_anchor = str(item.get("row_anchor") or "").strip()
        if not val and row_anchor:
            anc_norm = _norm_alnum(row_anchor)
            for b in blocks or []:
                btxt = str(b.get("text") or "").strip()
                bounds = _box_bounds(b.get("box"))
                if not bounds or not btxt:
                    continue
                if anc_norm and anc_norm in _norm_alnum(btxt):
                    ax1, ay1, ax2, ay2 = bounds
                    acy = (ay1 + ay2) / 2.0
                    ah = max(14.0, ay2 - ay1)
                    row_hits: List[Tuple[float, str]] = []
                    for ob in blocks or []:
                        ob_bounds = _box_bounds(ob.get("box"))
                        ob_txt = str(ob.get("text") or "").strip()
                        if not ob_bounds or not ob_txt or ob is b:
                            continue
                        ox1, oy1, ox2, oy2 = ob_bounds
                        ocx = (ox1 + ox2) / 2.0
                        ocy = (oy1 + oy2) / 2.0
                        if abs(ocy - acy) <= ah * 1.15 and (rx1 - w * 0.08) <= ocx <= (rx2 + w * 0.05):
                            row_hits.append((ox1, ob_txt))
                    if row_hits:
                        row_hits.sort(key=lambda t: t[0])
                        # For number fields, prefer the rightmost token containing digits (skip lone 'Rp')
                        if str(item.get("field_type", "")).lower() == "number":
                            num_hits = [t[1] for t in row_hits if re.search(r"\d", t[1])]
                            val = num_hits[-1] if num_hits else " ".join(t[1] for t in row_hits)
                        else:
                            val = " ".join(t[1] for t in row_hits)
                        src = f"auto_layout_anchor({row_anchor})"
                        break

        if not val and image is not None:
            # Step 2: Fallback to upscaled ROI crop OCR
            ix1, iy1 = max(0, int(rx1)), max(0, int(ry1))
            ix2, iy2 = min(w, int(rx2)), min(h, int(ry2))
            crop = image[iy1:iy2, ix1:ix2]
            if crop.size > 0 and crop.shape[0] >= 6 and crop.shape[1] >= 6:
                upscaled = cv2.resize(crop, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
                val, _, crop_src = _ocr_template_crop(
                    upscaled,
                    engine_key=engine_key,
                    field_type=str(item.get("field_type", "text")),
                )
                src = f"auto_layout_{crop_src}"

        # Strip common leading label prefixes if the ROI slightly overlapped the label
        if val:
            if ":" in val:
                left_lbl, right_val = val.split(":", 1)
                if len(left_lbl.strip()) <= 24 and right_val.strip():
                    val = right_val.strip()
            val = val.strip(" :-=")
            # Clean KTP TTL sub-fields if ROI overlapped combined 'CITY, DD-MM-YYYY' block
            if fname == "tempat_lahir":
                m_ttl = re.search(r"^(.*?)[,\s]+\d{2}[-/]\d{2}[-/]\d{4}$", val)
                if m_ttl:
                    val = m_ttl.group(1).strip(" ,:-")
            elif fname == "tanggal_lahir":
                m_dt = re.search(r"(\d{2}[-/]\d{2}[-/]\d{4})", val)
                if m_dt:
                    val = m_dt.group(1).strip()
            elif fname == "rt_rw":
                m_rt = re.search(r"(\d{1,3}\s*/\s*\d{1,3})", val)
                if m_rt:
                    val = m_rt.group(1).replace(" ", "")
            elif fname == "kode_pos":
                m_kp = re.search(r"\b(\d{5})\b", val)
                if m_kp:
                    val = m_kp.group(1)

        if val:
            prev_val = str(fields.get(fname) or "").strip()
            is_multiline_field = any(
                kw in fname.lower()
                for kw in ("alamat", "address", "terbilang", "untuk_pembayaran", "bank_account", "perihal", "judul")
            )
            # Atomic fields (tempat_lahir, tanggal_lahir, nik, date, total, etc.) ONLY fill when empty!
            # Multi-line fields (alamat, buyer_address, terbilang) may upgrade if ROI captured a more complete multi-line text.
            if not prev_val or (is_multiline_field and item.get("auto_learned") and len(val) > len(prev_val)):
                fields[fname] = val
                field_sources[fname] = src
                applied_zones.append(
                    {
                        "template_name": template.get("name"),
                        "field": fname,
                        "value": val,
                        "source": src,
                    }
                )

    updated_struct["fields"] = fields
    updated_struct["field_sources"] = field_sources
    if applied_zones:
        updated_struct["applied_layout_learning"] = applied_zones
    return updated_struct, applied_zones
