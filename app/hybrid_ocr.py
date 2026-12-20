"""Hybrid Ensemble OCR (PaddleOCR + Tesseract) with per-field crop OCR for fixed layouts."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
import re
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
import pytesseract
from pytesseract import Output

from app.id_datasets import normalize_ktp_fields
from app.ocr_engine import PaddleOCREngine, TesseractOCREngine, get_ocr_engine
from app.parsers import _clean_ktp_value, build_reading_order_text, parse_document

# Normalized fixed-layout ROI fallback for standard Indonesian e-KTP card (x1, y1, x2, y2 in 0..1)
KTP_FIXED_ROIS: Dict[str, Tuple[float, float, float, float]] = {
    "nik": (0.23, 0.16, 0.72, 0.27),
    "nama": (0.24, 0.25, 0.72, 0.34),
    "tempat_tgl_lahir": (0.24, 0.32, 0.72, 0.40),
    "jenis_kelamin": (0.24, 0.38, 0.55, 0.46),
    "gol_darah": (0.58, 0.38, 0.74, 0.46),
    "alamat": (0.24, 0.44, 0.72, 0.53),
    "rt_rw": (0.24, 0.51, 0.56, 0.59),
    "kel_desa": (0.24, 0.57, 0.70, 0.65),
    "kecamatan": (0.24, 0.63, 0.70, 0.71),
    "agama": (0.24, 0.69, 0.52, 0.77),
    "status_perkawinan": (0.24, 0.74, 0.68, 0.82),
    "pekerjaan": (0.24, 0.80, 0.68, 0.88),
    "kewarganegaraan": (0.24, 0.86, 0.56, 0.94),
    "berlaku_hingga": (0.24, 0.91, 0.66, 0.98),
}

# Label anchor regexes to locate exact field rows dynamically before falling back to fixed ROIs
KTP_ANCHOR_PATTERNS: Dict[str, str] = {
    "nik": r"\bNIK\b",
    "nama": r"\bNama\b",
    "tempat_tgl_lahir": r"Tempat\s*[/.,]?\s*T[gqil1][l1i]",
    "jenis_kelamin": r"Jenis\s*Kelamin",
    "gol_darah": r"Gol\.?\s*Darah",
    "alamat": r"\bAlamat\b",
    "rt_rw": r"RT\s*/?\s*RW",
    "kel_desa": r"(?:Kel\s*/?\s*Desa|Desa\s*/?\s*Kel)",
    "kecamatan": r"\bKecamatan\b",
    "agama": r"\bAgama\b",
    "status_perkawinan": r"Status\s*(?:Perkawinan|Kawin)",
    "pekerjaan": r"\bPekerjaan\b",
    "kewarganegaraan": r"\bKewarganegaraan\b",
    "berlaku_hingga": r"Berlaku\s*Hingga",
}

TESSERACT_FIELD_CONFIGS: Dict[str, str] = {
    "nik": "--oem 3 --psm 7 -c tessedit_char_whitelist=0123456789",
    "rt_rw": "--oem 3 --psm 7 -c tessedit_char_whitelist=0123456789/",
    "gol_darah": "--oem 3 --psm 7 -c tessedit_char_whitelist=ABO-",
}

_VALID_AGAMA = {"ISLAM", "KRISTEN", "KATOLIK", "HINDU", "BUDDHA", "BUDHA", "KONGHUCU", "KHONGHUCU"}
_VALID_STATUS = {"BELUM KAWIN", "KAWIN", "CERAI HIDUP", "CERAI MATI"}


def _prepare_crop(image: np.ndarray, x1: int, y1: int, x2: int, y2: int) -> Optional[np.ndarray]:
    h, w = image.shape[:2]
    x1 = max(0, min(w - 1, x1))
    y1 = max(0, min(h - 1, y1))
    x2 = max(x1 + 1, min(w, x2))
    y2 = max(y1 + 1, min(h, y2))
    crop = image[y1:y2, x1:x2]
    if crop.size == 0 or crop.shape[0] < 8 or crop.shape[1] < 12:
        return None
    # Upscale 2x for sharper per-field OCR on CPU
    return cv2.resize(crop, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)


def _find_anchor_crop(
    image: np.ndarray, blocks: List[Dict[str, Any]], field: str
) -> Optional[np.ndarray]:
    """Find label bounding box in PaddleOCR blocks and crop the value region to its right."""
    pat = KTP_ANCHOR_PATTERNS.get(field)
    if not pat:
        return None
    h, w = image.shape[:2]

    for b in blocks:
        if re.search(pat, b["text"], re.IGNORECASE):
            xs = [p[0] for p in b["box"]]
            ys = [p[1] for p in b["box"]]
            bx1, bx2 = int(min(xs)), int(max(xs))
            by1, by2 = int(min(ys)), int(max(ys))
            bh = max(14, by2 - by1)
            pad_y = max(4, int(bh * 0.25))
            # If the block contains only the label, crop immediately to its right;
            # if it already spans label + value, crop the whole block width.
            if (bx2 - bx1) < w * 0.24:
                cx1 = max(0, bx2 - 4)
                cx2 = min(w, int(bx2 + w * 0.42))
            else:
                cx1 = max(0, bx1)
                cx2 = min(w, bx2 + 12)
            return _prepare_crop(image, cx1, by1 - pad_y, cx2, by2 + pad_y)
    return None


def _fixed_roi_crop(image: np.ndarray, field: str) -> Optional[np.ndarray]:
    roi = KTP_FIXED_ROIS.get(field)
    if not roi:
        return None
    h, w = image.shape[:2]
    return _prepare_crop(
        image,
        int(roi[0] * w),
        int(roi[1] * h),
        int(roi[2] * w),
        int(roi[3] * h),
    )


def _ocr_crop_paddle(paddle: PaddleOCREngine, crop: np.ndarray) -> Tuple[Optional[str], float]:
    blocks = paddle.predict(crop)
    if not blocks:
        return None, 0.0
    text = " ".join(b["text"].strip() for b in blocks if b["text"].strip())
    conf = sum(b["confidence"] for b in blocks) / len(blocks)
    return (text or None), round(float(conf), 4)


def _ocr_crop_tesseract(
    tess: TesseractOCREngine, crop: np.ndarray, field: str
) -> Tuple[Optional[str], float]:
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    cfg = TESSERACT_FIELD_CONFIGS.get(field, "--oem 3 --psm 7")
    with tess._lock:
        pytesseract.pytesseract.tesseract_cmd = tess.cmd_path
        if tess.tessdata_dir:
            os.environ["TESSDATA_PREFIX"] = tess.tessdata_dir
        data = pytesseract.image_to_data(
            bw, lang=tess.active_lang, config=cfg, output_type=Output.DICT
        )
    words = []
    confs = []
    for txt, conf_raw in zip(data.get("text", []), data.get("conf", [])):
        t = (txt or "").strip()
        if not t:
            continue
        try:
            c = float(conf_raw)
        except (TypeError, ValueError):
            c = -1.0
        if c >= 0:
            words.append(t)
            confs.append(c / 100.0)
    if not words:
        return None, 0.0
    return " ".join(words), round(sum(confs) / len(confs), 4)


def _strip_leading_label(field: str, text: str) -> str:
    pat = KTP_ANCHOR_PATTERNS.get(field)
    if not pat:
        return text
    return re.sub(pat + r"\s*[:\-]?\s*", "", text, count=1, flags=re.IGNORECASE).strip()


def _is_valid_crop_candidate(field: str, value: str, confidence: float, used_fixed_roi: bool) -> bool:
    """Reject noisy crop false positives, especially when falling back to fixed ROIs."""
    val = (value or "").strip()
    if not val:
        return False
    if used_fixed_roi and confidence < 0.65:
        return False
    up = val.upper()
    if field == "kewarganegaraan":
        return up in ("WNI", "WNA")
    if field == "berlaku_hingga":
        return up == "SEUMUR HIDUP" or bool(re.fullmatch(r"\d{2}-\d{2}-\d{4}", up))
    if field == "gol_darah":
        return up in ("A", "B", "AB", "O", "-")
    if field == "jenis_kelamin":
        return up in ("LAKI-LAKI", "PEREMPUAN")
    if field == "rt_rw":
        return bool(re.fullmatch(r"\d{1,3}/\d{1,3}", up))
    if field == "nik":
        return bool(re.fullmatch(r"\d{16}", up))
    # Reject crop bleed from adjacent labels
    if any(lbl in up for lbl in ("STATUS KAWIN", "JENIS KELAMIN", "TEMPAT/TGL", "GOL DARAH", "BERLAKU HINGGA")):
        return False
    return len(val) >= 3


def _score_field_candidate(doc_type: str, field: str, value: str, confidence: float, source: str) -> float:
    """Compute a composite quality score (format validity + OCR confidence + source weight)."""
    if not value or not value.strip():
        return -1.0
    val = value.strip()
    score = float(confidence)

    # Slight base preference for full-page PaddleOCR on clean multi-word fields,
    # while crop candidates can beat it when format validity or confidence is stronger.
    if source == "paddle_full":
        score += 0.12
    elif source == "paddle_crop":
        score += 0.10
    elif source == "tesseract_crop":
        score += 0.08
    elif source == "tesseract_full":
        score += 0.05

    if doc_type == "ktp":
        up = val.upper()
        if field == "nik":
            if re.fullmatch(r"\d{16}", val):
                score += 1.2
            elif re.search(r"\d{16}", val):
                score += 0.6
            else:
                score -= 0.5
        elif field == "rt_rw":
            if re.fullmatch(r"\d{1,3}/\d{1,3}", val):
                score += 0.9
        elif field == "jenis_kelamin":
            if up in ("LAKI-LAKI", "PEREMPUAN"):
                score += 0.9
        elif field == "gol_darah":
            if up in ("A", "B", "AB", "O", "-"):
                score += 0.9
        elif field == "kewarganegaraan":
            if up in ("WNI", "WNA"):
                score += 0.9
        elif field == "agama":
            if up in _VALID_AGAMA:
                score += 0.9
        elif field == "status_perkawinan":
            if up in _VALID_STATUS:
                score += 0.9
        elif field == "tempat_tgl_lahir":
            if re.search(r"\d{2}-\d{2}-\d{4}", val):
                score += 0.8
        elif field == "berlaku_hingga":
            if up == "SEUMUR HIDUP" or re.fullmatch(r"\d{2}-\d{2}-\d{4}", val):
                score += 0.9
        elif len(val) >= 3 and re.search(r"[A-Za-z]", val):
            score += 0.25

    elif doc_type == "invoice":
        if field in ("subtotal", "tax", "discount", "total"):
            if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{2})?|\d+[.,]\d{2}", val):
                score += 0.8
        elif field in ("date", "due_date"):
            if re.search(r"\d{1,2}[\/\-\.]\d{1,2}[\/\-\.]\d{2,4}", val):
                score += 0.8
        elif field == "invoice_number" and len(val) >= 3:
            score += 0.5

    # Penalize gibberish (high ratio of non-alphanumeric noise)
    alnum = sum(ch.isalnum() for ch in val)
    if len(val) > 0 and (alnum / len(val)) < 0.5:
        score -= 0.4

    return round(score, 4)


def _pick_best_field(
    doc_type: str, field: str, candidates: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """Select the best candidate per field using format validation + confidence + consensus."""
    valid = [c for c in candidates if c.get("value")]
    if not valid:
        return {"value": None, "source": None, "score": 0.0, "candidates": []}

    # Count space-insensitive agreement across candidates (so AMBARLESTARI + AMBAR LESTARI agree!)
    compact_counts: Dict[str, int] = {}
    for c in valid:
        compact = re.sub(r"\s+", "", str(c["value"]).strip().upper())
        compact_counts[compact] = compact_counts.get(compact, 0) + 1

    scored = []
    for c in valid:
        val = str(c["value"]).strip()
        compact = re.sub(r"\s+", "", val.upper())
        s = _score_field_candidate(doc_type, field, val, c["confidence"], c["source"])
        # Consensus bonus when 2+ engines/crops agree on the same characters
        if compact_counts[compact] >= 2:
            s += 0.45 * (compact_counts[compact] - 1)
            # Prefer the candidate that preserves natural word spaces (e.g., AMBAR LESTARI > AMBARLESTARI)
            if " " in val and field in ("nama", "alamat", "provinsi", "kabupaten_kota", "kel_desa", "kecamatan", "pekerjaan", "status_perkawinan"):
                s += 0.25
        scored.append({**c, "score": round(s, 4), "consensus_count": compact_counts[compact]})

    scored.sort(key=lambda x: x["score"], reverse=True)
    best = scored[0]
    source_label = (
        f"consensus ({best['source']})" if best["consensus_count"] >= 2 else best["source"]
    )
    return {
        "value": best["value"],
        "source": source_label,
        "score": best["score"],
        "candidates": scored,
    }


def run_hybrid_page_ocr(
    image: np.ndarray, doc_type: str
) -> Dict[str, Any]:
    """Run PaddleOCR + Tesseract + per-field crop OCR and pick the best result per field."""
    paddle: PaddleOCREngine = get_ocr_engine("paddleocr")
    tess: TesseractOCREngine = get_ocr_engine("tesseract")

    # Run PaddleOCR (ONNX Runtime) and Tesseract (subprocess) concurrently on multi-core CPU
    with ThreadPoolExecutor(max_workers=2) as pool:
        fut_paddle = pool.submit(paddle.predict, image)
        fut_tess = pool.submit(tess.predict, image)
        paddle_blocks = fut_paddle.result()
        tess_blocks = fut_tess.result()

    paddle_conf = (
        sum(b["confidence"] for b in paddle_blocks) / len(paddle_blocks)
        if paddle_blocks
        else 0.0
    )
    tess_conf = (
        sum(b["confidence"] for b in tess_blocks) / len(tess_blocks)
        if tess_blocks
        else 0.0
    )

    paddle_parsed = parse_document(doc_type, paddle_blocks)
    tess_parsed = parse_document(doc_type, tess_blocks)

    # Pick primary full-page blocks (prefer PaddleOCR unless Tesseract clearly found more text)
    if len(paddle_blocks) == 0 and len(tess_blocks) > 0:
        primary_blocks = tess_blocks
        primary_conf = tess_conf
    else:
        primary_blocks = paddle_blocks
        primary_conf = paddle_conf

    full_text = build_reading_order_text(primary_blocks)

    # Ensemble field selection for structured document types (KTP, Invoice)
    p_fields = paddle_parsed.get("fields")
    t_fields = tess_parsed.get("fields")

    if isinstance(p_fields, dict) and isinstance(t_fields, dict):
        merged_fields: Dict[str, Any] = {}
        field_meta: Dict[str, Any] = {}
        all_keys = list(dict.fromkeys([*p_fields.keys(), *t_fields.keys()]))

        for key in all_keys:
            candidates: List[Dict[str, Any]] = []
            if p_fields.get(key):
                candidates.append(
                    {
                        "source": "paddle_full",
                        "value": p_fields[key],
                        "confidence": round(paddle_conf, 4),
                    }
                )
            if t_fields.get(key):
                candidates.append(
                    {
                        "source": "tesseract_full",
                        "value": t_fields[key],
                        "confidence": round(tess_conf, 4),
                    }
                )

            # Per-field crop OCR for critical KTP fields ONLY when missing or invalid format
            # (saves 10-15s on CPU by skipping unnecessary tesseract.exe subprocess spawns)
            if doc_type.lower() == "ktp" and key in ("nik", "rt_rw", "tempat_tgl_lahir"):
                p_val = (p_fields.get(key) or "").strip().upper()
                p_format_ok = (
                    (key == "nik" and bool(re.fullmatch(r"\d{16}", p_val)))
                    or (key == "rt_rw" and bool(re.fullmatch(r"\d{1,3}/\d{1,3}", p_val)))
                    or (key == "tempat_tgl_lahir" and bool(re.search(r"\d{2}-\d{2}-\d{4}", p_val)))
                )
                needs_crop = (not p_val) or (not p_format_ok)
                if needs_crop:
                    crop = _find_anchor_crop(image, paddle_blocks, key)
                    used_fixed_roi = False
                    if crop is None:
                        crop = _fixed_roi_crop(image, key)
                        used_fixed_roi = True
                    if crop is not None:
                        p_txt, p_c = _ocr_crop_paddle(paddle, crop)
                        paddle_crop_valid = False
                        if p_txt:
                            cleaned_p = _clean_ktp_value(key, _strip_leading_label(key, p_txt))
                            if cleaned_p and _is_valid_crop_candidate(key, cleaned_p, p_c, used_fixed_roi):
                                candidates.append(
                                    {
                                        "source": "paddle_crop",
                                        "value": cleaned_p,
                                        "confidence": p_c,
                                    }
                                )
                                if p_c >= 0.88:
                                    paddle_crop_valid = True
                        # Skip spawning tesseract.exe subprocess if Paddle crop already succeeded cleanly
                        if not paddle_crop_valid:
                            t_txt, t_c = _ocr_crop_tesseract(tess, crop, key)
                            if t_txt:
                                cleaned_t = _clean_ktp_value(key, _strip_leading_label(key, t_txt))
                                if cleaned_t and _is_valid_crop_candidate(key, cleaned_t, t_c, used_fixed_roi):
                                    candidates.append(
                                        {
                                            "source": "tesseract_crop",
                                            "value": cleaned_t,
                                            "confidence": t_c,
                                        }
                                    )

            picked = _pick_best_field(doc_type.lower(), key, candidates)
            merged_fields[key] = picked["value"]
            field_meta[key] = {
                "winner_source": picked["source"],
                "score": picked["score"],
                "candidates_count": len(picked["candidates"]),
            }

        if doc_type.lower() == "ktp":
            merged_fields = normalize_ktp_fields(merged_fields)

        # Smart 3-Way DocTR (ONNX) Rescue: ONLY triggered when genuinely needed!
        # (Missing CRITICAL field, detected character anomaly, or low overall OCR confidence <0.78)
        # Prevents wasting 6-10s running DocTR on clean documents where only optional fields are empty.
        doctr_used = False
        doctr_conf = 0.0
        doctr_rescued: List[str] = []
        try:
            import importlib.util
            from app.enterprise import detect_field_character_anomalies

            anomalies = detect_field_character_anomalies(merged_fields)
            _CRITICAL_BY_DOC: Dict[str, Tuple[str, ...]] = {
                "ktp": ("nik", "nama", "tempat_tgl_lahir", "alamat"),
                "kk": ("no_kk", "nama_kepala_keluarga"),
                "npwp": ("no_npwp", "nama_wajib_pajak"),
                "paspor": ("no_paspor", "nama_lengkap"),
                "invoice": ("invoice_number", "total"),
                "faktur_pajak": ("no_faktur", "total_harga"),
                "struk_belanja": ("total",),
            }
            dt_low = doc_type.lower()
            crit_keys = _CRITICAL_BY_DOC.get(dt_low, ())
            missing_critical = [k for k in crit_keys if k in all_keys and not merged_fields.get(k)]
            trouble_keys = [
                k for k in all_keys
                if not merged_fields.get(k)
                or k in anomalies
                or (
                    field_meta.get(k, {}).get("score", 1.0) < 0.78
                    and not str(field_meta.get(k, {}).get("winner_source") or "").startswith("consensus")
                )
            ]
            import os as _os
            doctr_rescue_enabled = _os.getenv("HYBRID_DOCTR_RESCUE", "false").strip().lower() in ("1", "true", "yes")
            need_doctr_rescue = doctr_rescue_enabled and bool(missing_critical or anomalies or primary_conf < 0.78)
            if need_doctr_rescue and trouble_keys and importlib.util.find_spec("onnxtr") is not None:
                doctr = get_ocr_engine("doctr")
                doctr_blocks = doctr.predict(image)
                doctr_conf = (
                    sum(b["confidence"] for b in doctr_blocks) / len(doctr_blocks)
                    if doctr_blocks
                    else 0.0
                )
                doctr_parsed = parse_document(doc_type, doctr_blocks)
                d_fields = doctr_parsed.get("fields") if isinstance(doctr_parsed, dict) else None
                if isinstance(d_fields, dict):
                    doctr_used = True
                    d_anoms = detect_field_character_anomalies(d_fields)
                    for k in trouble_keys:
                        d_val = d_fields.get(k)
                        if not d_val or k in d_anoms:
                            continue
                        prev_val = merged_fields.get(k)
                        # If previous value was empty or had a character anomaly, DocTR rescues directly
                        if not prev_val or k in anomalies:
                            merged_fields[k] = d_val
                            field_meta[k] = {
                                "winner_source": "doctr_rescue",
                                "score": round(doctr_conf, 4),
                                "candidates_count": field_meta.get(k, {}).get("candidates_count", 0) + 1,
                            }
                            doctr_rescued.append(k)
                        else:
                            # 3-Way Majority Voting (PaddleOCR + Tesseract + DocTR)
                            cands3: List[Dict[str, Any]] = []
                            if p_fields.get(k):
                                cands3.append({"source": "paddle_full", "value": p_fields[k], "confidence": round(paddle_conf, 4)})
                            if t_fields.get(k):
                                cands3.append({"source": "tesseract_full", "value": t_fields[k], "confidence": round(tess_conf, 4)})
                            cands3.append({"source": "doctr_rescue", "value": d_val, "confidence": round(doctr_conf, 4)})
                            picked3 = _pick_best_field(doc_type.lower(), k, cands3)
                            if picked3["value"] and picked3["value"] != prev_val:
                                merged_fields[k] = picked3["value"]
                                field_meta[k] = {
                                    "winner_source": picked3["source"],
                                    "score": picked3["score"],
                                    "candidates_count": len(picked3["candidates"]),
                                }
                                doctr_rescued.append(k)
                    if doc_type.lower() == "ktp" and doctr_rescued:
                        merged_fields = normalize_ktp_fields(merged_fields)
        except Exception:
            pass

        structured: Dict[str, Any] = {
            **paddle_parsed,
            "fields": merged_fields,
            "ensemble": {
                "mode": "paddleocr+tesseract+smart_doctr_rescue" if doctr_used else "paddleocr+tesseract+per_field_crop",
                "paddle_avg_confidence": round(paddle_conf, 4),
                "tesseract_avg_confidence": round(tess_conf, 4),
                "doctr_rescue_used": doctr_used,
                "doctr_avg_confidence": round(doctr_conf, 4) if doctr_used else None,
                "doctr_rescued_fields": doctr_rescued,
                "field_winners": field_meta,
            },
        }
        if doc_type.lower() == "ktp":
            structured["detected_fields_count"] = sum(
                1 for v in merged_fields.values() if v
            )
    else:
        # For handwriting: also run a high-contrast adaptive-threshold PaddleOCR pass to rescue faint pencil / ballpoint strokes!
        best_blocks = paddle_blocks
        best_conf = paddle_conf
        best_parsed = paddle_parsed
        best_score = paddle_conf * (1.0 + min(len(paddle_blocks), 50) * 0.01)
        winner = "paddleocr"

        if (doc_type or "").lower() == "handwriting":
            try:
                gray_hw = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
                bw_hw = cv2.adaptiveThreshold(
                    gray_hw, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 15
                )
                bw_bgr = cv2.cvtColor(bw_hw, cv2.COLOR_GRAY2BGR)
                hw_blocks = paddle.predict(bw_bgr)
                hw_conf = (
                    sum(b["confidence"] for b in hw_blocks) / len(hw_blocks)
                    if hw_blocks
                    else 0.0
                )
                hw_score = hw_conf * (1.0 + min(len(hw_blocks), 50) * 0.012)
                if hw_score > best_score:
                    best_blocks = hw_blocks
                    best_conf = hw_conf
                    best_parsed = parse_document(doc_type, hw_blocks)
                    best_score = hw_score
                    winner = "paddleocr_handwriting_bw"
            except Exception:
                pass

        t_score = tess_conf * (1.0 + min(len(tess_blocks), 50) * 0.01)
        if t_score > best_score:
            winner = "tesseract"
            primary_blocks = tess_blocks
            primary_conf = tess_conf
            full_text = build_reading_order_text(tess_blocks)
            structured = {**tess_parsed}
        else:
            primary_blocks = best_blocks
            primary_conf = best_conf
            full_text = build_reading_order_text(best_blocks)
            structured = {**best_parsed}

        structured["ensemble"] = {
            "mode": "paddleocr+handwriting_bw+tesseract" if (doc_type or "").lower() == "handwriting" else "paddleocr+tesseract",
            "winner": winner,
            "paddle_avg_confidence": round(paddle_conf, 4),
            "tesseract_avg_confidence": round(tess_conf, 4),
        }

    return {
        "blocks": primary_blocks,
        "full_text": full_text,
        "avg_confidence": round(primary_conf, 4),
        "structured": structured,
        "engine_name": f"Hybrid ({paddle.engine_name} + {tess.engine_name})",
    }
