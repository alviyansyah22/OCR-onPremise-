"""Optional Gemini Vision AI OCR Engine (Opt-In Cloud Mode, Disabled by Default).

When disabled (default), the application remains 100% air-gapped / offline.
When explicitly enabled by Admin in CMS Settings with a valid Gemini API Key,
users can select 'gemini' alongside PaddleOCR, Tesseract, and Hybrid for
handwritten, damaged, or complex documents.
"""

from __future__ import annotations

import base64
import json
import re
import time
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
import requests

from app.db import get_document_class_by_code, get_system_settings, list_document_classes

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
ALLOWED_GEMINI_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.5-pro",
    "gemini-2.5-flash",
    "gemini-2.5-pro",
)


def _mask_key(key: str) -> str:
    k = str(key or "").strip()
    if not k:
        return ""
    if len(k) <= 10:
        return "*" * len(k)
    return f"{k[:6]}{'*' * 8}{k[-4:]}"


def get_gemini_config(include_secret: bool = False) -> Dict[str, Any]:
    s = get_system_settings()
    enabled = str(s.get("gemini_enabled", "false")).strip().lower() in ("true", "1", "yes")
    api_key = str(s.get("gemini_api_key") or "").strip()
    model = str(s.get("gemini_model") or "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
    timeout = max(10, min(180, int(s.get("gemini_timeout_seconds") or 60)))
    out: Dict[str, Any] = {
        "enabled": enabled,
        "ready": bool(enabled and api_key),
        "model": model,
        "has_api_key": bool(api_key),
        "api_key_masked": _mask_key(api_key),
        "timeout_seconds": timeout,
        "available_models": list(ALLOWED_GEMINI_MODELS),
    }
    if include_secret:
        out["api_key"] = api_key
    return out


def test_gemini_connection(api_key: Optional[str] = None, model: Optional[str] = None) -> Dict[str, Any]:
    cfg = get_gemini_config(include_secret=True)
    eff_key = (api_key or "").strip() or cfg.get("api_key", "")
    eff_model = (model or "").strip() or cfg.get("model", "gemini-3.5-flash-lite")
    if not eff_key:
        return {"ok": False, "detail": "Gemini API Key belum diisi."}
    url = f"{GEMINI_API_BASE}/{eff_model}:generateContent"
    try:
        resp = requests.post(
            url,
            params={"key": eff_key},
            json={"contents": [{"parts": [{"text": "Balas singkat: OK"}]}]},
            timeout=15,
        )
        if resp.status_code == 200:
            return {
                "ok": True,
                "model": eff_model,
                "detail": f"Koneksi Gemini API ({eff_model}) berhasil & siap digunakan!",
            }
        try:
            err_msg = (resp.json().get("error") or {}).get("message") or resp.text[:160]
        except Exception:
            err_msg = resp.text[:160]
        return {"ok": False, "model": eff_model, "detail": f"HTTP {resp.status_code}: {err_msg}"}
    except Exception as exc:
        return {"ok": False, "model": eff_model, "detail": f"Gagal terhubung ke Gemini API: {exc}"}


def _encode_image_for_gemini(image_bgr: np.ndarray, max_side: int = 2048) -> str:
    h, w = image_bgr.shape[:2]
    img = image_bgr
    if max(h, w) > max_side:
        scale = max_side / float(max(h, w))
        img = cv2.resize(image_bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    if not ok:
        raise ValueError("Gagal mengonversi gambar untuk Gemini Vision.")
    return base64.b64encode(buf.tobytes()).decode("ascii")


def _extract_json_block(text: str) -> Dict[str, Any]:
    raw = str(text or "").strip()
    # Strip markdown ```json ... ``` fences if present
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, flags=re.DOTALL)
    if m:
        raw = m.group(1).strip()
    else:
        start = raw.find("{")
        end = raw.rfind("}")
        if start != -1 and end != -1 and end > start:
            raw = raw[start : end + 1]
    return json.loads(raw)


def run_gemini_page_ocr(
    image_bgr: np.ndarray,
    doc_type: str = "general",
) -> Dict[str, Any]:
    """Run multimodal OCR + structured field extraction on a single page via Gemini Vision API."""
    cfg = get_gemini_config(include_secret=True)
    if not cfg["enabled"]:
        raise ValueError("Engine Gemini AI belum diaktifkan oleh Admin (Pengaturan → Gemini Vision AI).")
    api_key = cfg.get("api_key", "")
    if not api_key:
        raise ValueError("Gemini API Key belum dikonfigurasi oleh Admin.")

    model = cfg["model"]
    timeout = cfg["timeout_seconds"]
    img_b64 = _encode_image_for_gemini(image_bgr)

    # Build target schema guidance from active Document Classes so Gemini extracts exact field keys directly
    schema_hint = ""
    dt = (doc_type or "general").strip().lower()
    if dt == "auto":
        all_cls = list_document_classes(active_only=True)
        cls_summary = []
        for c in all_cls[:25]:
            code = str(c.get("code") or "").strip().lower()
            fkeys = [str(f.get("name") or "") for f in (c.get("metadata_schema") or []) if f.get("name")]
            if code:
                cls_summary.append(f"- {code}: {', '.join(fkeys[:18])}")
        if cls_summary:
            schema_hint = (
                "\nPilih 'detected_doc_type' paling tepat dari daftar Class berikut dan ekstrak field-nya ke 'fields' "
                "(gunakan key persis seperti di daftar, kosong '' jika tidak ada):\n" + "\n".join(cls_summary)
            )
    elif dt != "general":
        cls = get_document_class_by_code(dt)
        if cls and cls.get("metadata_schema"):
            fnames = [f"{f.get('name')} ({f.get('label', f.get('name'))})" for f in cls["metadata_schema"] if f.get("name")]
            if fnames:
                schema_hint = f"\nEkstrak field berikut ke dalam objek 'fields' (gunakan nama key persis, string kosong '' jika tidak ada): {', '.join(fnames)}."

    prompt = (
        "Anda adalah mesin OCR & ekstraksi metadata dokumen enterprise Indonesia & Inggris berakurasi sangat tinggi. "
        "Baca SELURUH teks pada gambar dokumen ini secara presisi (termasuk tulisan tangan, angka, tabel, dan stempel). "
        f"Jenis dokumen yang diminta: {dt}.{schema_hint}\n"
        "Jika dokumen memiliki tabel daftar barang/jasa (Invoice/PO/Kwitansi), ekstrak juga barisnya ke 'items' "
        "(array objek {description, qty, unit_price, total}).\n"
        "Untuk setiap baris di 'lines', sertakan juga koordinat 'box_2d': [ymin, xmin, ymax, xmax] dalam skala 0 sampai 1000 "
        "sesuai posisi teks asli di gambar.\n"
        "Kembalikan HANYA JSON valid tanpa penjelasan tambahan dengan format persis:\n"
        '{\n'
        '  "detected_doc_type": "kode_class_lowercase",\n'
        '  "full_text": "seluruh teks dokumen baris per baris sesuai urutan baca",\n'
        '  "fields": { "nama_field_snake_case": "nilai" },\n'
        '  "items": [],\n'
        '  "lines": [ { "text": "baris teks", "confidence": 0.98, "box_2d": [100, 50, 130, 400] } ]\n'
        '}'
    )

    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": "image/jpeg", "data": img_b64}},
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.0,
            "responseMimeType": "application/json",
        },
    }

    # Try primary model with retry on transient 503/429, then fallback Gemini model, then local PaddleOCR fallback
    fallback_models = [model]
    for alt in ("gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash"):
        if alt not in fallback_models:
            fallback_models.append(alt)

    resp = None
    used_model = model
    last_err = ""
    for m_idx, cand_model in enumerate(fallback_models[:2]):
        url = f"{GEMINI_API_BASE}/{cand_model}:generateContent"
        attempts = 2 if m_idx == 0 else 1
        for attempt in range(attempts):
            try:
                r = requests.post(url, params={"key": api_key}, json=payload, timeout=timeout)
                if r.status_code == 200:
                    resp = r
                    used_model = cand_model
                    break
                try:
                    last_err = (r.json().get("error") or {}).get("message") or r.text[:200]
                except Exception:
                    last_err = r.text[:200]
                if r.status_code in (429, 500, 502, 503, 504):
                    if attempt + 1 < attempts:
                        time.sleep(1.5 * (attempt + 1))
                        continue
                    break  # move to next fallback model
                raise ValueError(f"Gemini API error (HTTP {r.status_code}): {last_err}")
            except requests.RequestException as exc:
                last_err = str(exc)
                if attempt + 1 < attempts:
                    time.sleep(1.5)
                    continue
                break
        if resp is not None:
            break

    if resp is None:
        raise ValueError(
            f"Server Gemini API sedang sibuk/tidak merespon setelah auto-retry ({last_err or 'HTTP 503'}). "
            "Silakan coba lagi sebentar atau pilih engine On-Premise (PaddleOCR / Hybrid)."
        )

    model = used_model

    body = resp.json()
    cand_text = ""
    try:
        cand_text = body["candidates"][0]["content"]["parts"][0]["text"]
    except Exception as exc:
        raise ValueError(f"Respon Gemini API kosong atau diblokir filter: {exc}") from exc

    parsed: Dict[str, Any] = {}
    try:
        parsed = _extract_json_block(cand_text)
    except Exception:
        parsed = {"full_text": cand_text.strip(), "fields": {}, "lines": []}

    full_text = str(parsed.get("full_text") or "").strip()
    raw_lines = parsed.get("lines") if isinstance(parsed.get("lines"), list) else []
    if not full_text and raw_lines:
        full_text = "\n".join(str(x.get("text") or "").strip() for x in raw_lines if isinstance(x, dict) and x.get("text"))

    h, w = image_bgr.shape[:2]
    blocks: List[Dict[str, Any]] = []
    confs: List[float] = []
    line_items = raw_lines if raw_lines else [{"text": ln, "confidence": 0.96} for ln in full_text.splitlines() if ln.strip()]
    step_y = max(18.0, (h * 0.85) / max(1, len(line_items)))
    for i, item in enumerate(line_items):
        b2d = None
        if isinstance(item, dict):
            txt = str(item.get("text") or "").strip()
            conf = float(item.get("confidence") or 0.96)
            raw_b2d = item.get("box_2d")
            if isinstance(raw_b2d, list) and len(raw_b2d) == 4:
                try:
                    ymin, xmin, ymax, xmax = [float(v) for v in raw_b2d]
                    if 0 <= ymin < ymax <= 1000 and 0 <= xmin < xmax <= 1000:
                        b2d = (
                            round((xmin / 1000.0) * w, 1),
                            round((ymin / 1000.0) * h, 1),
                            round((xmax / 1000.0) * w, 1),
                            round((ymax / 1000.0) * h, 1),
                        )
                except (TypeError, ValueError):
                    b2d = None
        else:
            txt = str(item).strip()
            conf = 0.96
        if not txt:
            continue
        conf = max(0.0, min(1.0, conf))
        confs.append(conf)
        if b2d is not None:
            x1, y1, x2, y2 = b2d
            has_real_box = True
        else:
            x1, x2 = 20.0, float(w - 20)
            y1 = min(float(h - 10), 20.0 + i * step_y)
            y2 = min(float(h - 2), y1 + max(14.0, step_y * 0.78))
            has_real_box = False
        blocks.append(
            {
                "text": txt,
                "confidence": round(conf, 4),
                "box": [[x1, y1], [x2, y1], [x2, y2], [x1, y2]],
                "hide_box": True,
                "has_real_box": has_real_box,
            }
        )

    avg_conf = round(sum(confs) / len(confs), 4) if confs else 0.96
    raw_fields = parsed.get("fields") if isinstance(parsed.get("fields"), dict) else {}
    clean_fields = {str(k).strip().lower(): str(v).strip() for k, v in raw_fields.items() if str(k).strip() and v is not None}
    det_type = str(parsed.get("detected_doc_type") or "").strip().lower()
    raw_items = parsed.get("items") if isinstance(parsed.get("items"), list) else []

    return {
        "engine_name": f"Gemini Vision AI ({model})",
        "detected_doc_type": det_type,
        "full_text": full_text,
        "avg_confidence": avg_conf,
        "blocks": blocks,
        "fields": clean_fields,
        "items": raw_items,
    }
