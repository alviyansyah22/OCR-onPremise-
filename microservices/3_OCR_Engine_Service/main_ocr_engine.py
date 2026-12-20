"""TIER 3 — Stateless OCR & Vision Compute Engine Service.

Khusus menjalankan beban komputasi berat:
- Preprocessing gambar & PDF (Auto-Orient, Deskew, CLAHE, Shadow Removal)
- PaddleOCR (RapidOCR ONNX CPU), Tesseract (ind+eng), Hybrid Ensemble
- Visual Detector (Tanda Tangan, Materai, QR Code)
- Gemini Vision AI (opsional saat diaktifkan di CMS)

Stateless & dapat di-scale horizontal ke Server 3, 4, 5, dst.
"""

from __future__ import annotations

import asyncio
import base64
import hmac
import os
import platform
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import cv2
from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile

TIER3_DIR = Path(__file__).resolve().parent
if str(TIER3_DIR) not in sys.path:
    sys.path.insert(0, str(TIER3_DIR))

from app.gemini_ocr import get_gemini_config, run_gemini_page_ocr  # noqa: E402
from app.hybrid_ocr import run_hybrid_page_ocr  # noqa: E402
from app.postprocessor import correct_indonesian_text  # noqa: E402
from app.ocr_engine import get_ocr_engine, list_available_engines  # noqa: E402
from app.parsers import build_reading_order_text, parse_document  # noqa: E402
from app.preprocessor import (  # noqa: E402
    PreprocessOptions,
    load_image_from_bytes,
    preprocess_image,
    preset_options_for_doc_type,
    render_pdf_to_images,
)
from app.visual_detector import detect_visual_elements  # noqa: E402

INTERNAL_OCR_TOKEN = os.getenv("INTERNAL_OCR_TOKEN", "ocr-internal-3tier-secret-2026").strip()

app = FastAPI(title="OCR Tier 3 — OCR Engine Service", docs_url=None, redoc_url=None, openapi_url=None)


def _check_internal_token(x_internal_token: Optional[str]) -> None:
    if not INTERNAL_OCR_TOKEN:
        return
    if not x_internal_token or not hmac.compare_digest(x_internal_token.strip(), INTERNAL_OCR_TOKEN):
        raise HTTPException(status_code=403, detail="X-Internal-Token tidak valid.")


def _encode_preview_jpeg(image_bgr, max_side: int = 1280) -> str:
    h, w = image_bgr.shape[:2]
    img = image_bgr
    if max(h, w) > max_side:
        sc = max_side / float(max(h, w))
        img = cv2.resize(image_bgr, (int(w * sc), int(h * sc)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 84])
    if not ok:
        return ""
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("ascii")


@app.get("/internal/health")
def internal_health(x_internal_token: Optional[str] = Header(default=None, alias="X-Internal-Token")):
    _check_internal_token(x_internal_token)
    engines = list_available_engines()
    gem = get_gemini_config()
    return {
        "service": "3_OCR_Engine_Service",
        "node": platform.node(),
        "status": "ok",
        "default_engine": os.getenv("OCR_DEFAULT_ENGINE", "hybrid"),
        "engines": [e["key"] for e in engines if e.get("available")] + (["gemini"] if gem.get("ready") else []),
    }


def _compute_ocr_sync(
    filename: str,
    raw_bytes: bytes,
    doc_type: str,
    engine_key: str,
    include_preview: bool,
    spellcheck_id: bool,
    page_range: str,
    opt_overrides: Dict[str, Optional[bool]],
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    if Path(filename).suffix.lower() == ".pdf":
        images, _total_pg = render_pdf_to_images(raw_bytes, max_pages=100, dpi=200, page_range=page_range)
    else:
        images = [load_image_from_bytes(raw_bytes)]
    if not images:
        raise ValueError("Tidak ada halaman gambar yang dapat dibaca dari file.")

    base_opts = preset_options_for_doc_type(doc_type)
    opts = PreprocessOptions(
        auto_orient=base_opts.auto_orient if opt_overrides.get("auto_orient") is None else bool(opt_overrides["auto_orient"]),
        auto_crop=base_opts.auto_crop if opt_overrides.get("auto_crop") is None else bool(opt_overrides["auto_crop"]),
        remove_shadow=base_opts.remove_shadow if opt_overrides.get("remove_shadow") is None else bool(opt_overrides["remove_shadow"]),
        denoise=base_opts.denoise if opt_overrides.get("denoise") is None else bool(opt_overrides["denoise"]),
        enhance_contrast=base_opts.enhance_contrast if opt_overrides.get("enhance_contrast") is None else bool(opt_overrides["enhance_contrast"]),
        sharpen=base_opts.sharpen if opt_overrides.get("sharpen") is None else bool(opt_overrides["sharpen"]),
        deskew=base_opts.deskew if opt_overrides.get("deskew") is None else bool(opt_overrides["deskew"]),
        binarize=base_opts.binarize if opt_overrides.get("binarize") is None else bool(opt_overrides["binarize"]),
        grayscale=base_opts.grayscale if opt_overrides.get("grayscale") is None else bool(opt_overrides["grayscale"]),
        remove_lines=base_opts.remove_lines if opt_overrides.get("remove_lines") is None else bool(opt_overrides["remove_lines"]),
        handwriting_mode=base_opts.handwriting_mode,
        max_side=base_opts.max_side,
        min_side=base_opts.min_side,
    )

    norm_eng = (engine_key or os.getenv("OCR_DEFAULT_ENGINE", "hybrid")).strip().lower()
    pages_out: List[Dict[str, Any]] = []
    used_engine_name = ""
    used_engine_key = norm_eng

    if norm_eng == "gemini":
        gem_opts = PreprocessOptions(
            auto_orient=bool(opt_overrides["auto_orient"]) if opt_overrides.get("auto_orient") is not None else False,
            enhance_contrast=opts.enhance_contrast,
            deskew=False,
            max_side=opts.max_side,
            min_side=opts.min_side,
        )
        for idx, raw_img in enumerate(images, start=1):
            p_img, pre_meta = preprocess_image(raw_img, gem_opts)
            gem = run_gemini_page_ocr(p_img, doc_type=doc_type)
            used_engine_name = gem["engine_name"]
            eff_type = (
                gem.get("detected_doc_type")
                if (doc_type or "").lower() == "auto" and gem.get("detected_doc_type")
                else (doc_type or "general").lower()
            )
            structured = {
                "document_type": eff_type,
                "fields": dict(gem.get("fields") or {}),
                "items": list(gem.get("items") or []),
                "source": "gemini_vision_full",
            }
            vis = detect_visual_elements(p_img, gem["blocks"], doc_type=eff_type)
            entry = {
                "page": idx,
                "width": int(p_img.shape[1]),
                "height": int(p_img.shape[0]),
                "preprocessing": pre_meta,
                "full_text": gem["full_text"],
                "avg_confidence": gem["avg_confidence"],
                "blocks": gem["blocks"],
                "structured": structured,
                "visual_elements": vis,
                "applied_learning": [],
                "spell_corrections": [],
            }
            if include_preview:
                entry["preview_base64"] = _encode_preview_jpeg(p_img)
            pages_out.append(entry)
    elif norm_eng == "hybrid":
        for idx, raw_img in enumerate(images, start=1):
            p_img, pre_meta = preprocess_image(raw_img, opts)
            hyb = run_hybrid_page_ocr(p_img, doc_type)
            used_engine_name = hyb["engine_name"]
            ft = hyb["full_text"]
            sc = []
            if spellcheck_id:
                ft, sc = correct_indonesian_text(ft)
            vis = detect_visual_elements(p_img, hyb["blocks"], doc_type=doc_type)
            entry = {
                "page": idx,
                "width": int(p_img.shape[1]),
                "height": int(p_img.shape[0]),
                "preprocessing": pre_meta,
                "full_text": ft,
                "avg_confidence": hyb["avg_confidence"],
                "blocks": hyb["blocks"],
                "structured": hyb["structured"],
                "visual_elements": vis,
                "applied_learning": [],
                "spell_corrections": sc,
            }
            if include_preview:
                entry["preview_base64"] = _encode_preview_jpeg(p_img)
            pages_out.append(entry)
    else:
        eng = get_ocr_engine(norm_eng)
        used_engine_key = eng.engine_key
        used_engine_name = eng.engine_name
        for idx, raw_img in enumerate(images, start=1):
            p_img, pre_meta = preprocess_image(raw_img, opts)
            blks = eng.predict(p_img)
            ft = build_reading_order_text(blks)
            avg_c = round(sum(b["confidence"] for b in blks) / len(blks), 4) if blks else 0.0
            structured = parse_document(doc_type, blks)
            sc = []
            if spellcheck_id:
                ft, sc = correct_indonesian_text(ft)
            vis = detect_visual_elements(p_img, blks, doc_type=doc_type)
            entry = {
                "page": idx,
                "width": int(p_img.shape[1]),
                "height": int(p_img.shape[0]),
                "preprocessing": pre_meta,
                "full_text": ft,
                "avg_confidence": avg_c,
                "blocks": blks,
                "structured": structured,
                "visual_elements": vis,
                "applied_learning": [],
                "spell_corrections": sc,
            }
            if include_preview:
                entry["preview_base64"] = _encode_preview_jpeg(p_img)
            pages_out.append(entry)

    resolved_type = (
        pages_out[0]["structured"].get("document_type") or doc_type
        if pages_out and isinstance(pages_out[0].get("structured"), dict)
        else doc_type
    )
    return {
        "filename": filename,
        "doc_type": resolved_type,
        "requested_doc_type": doc_type,
        "engine_key": used_engine_key,
        "engine": used_engine_name,
        "total_pages": len(images),
        "processed_pages": len(pages_out),
        "elapsed_seconds": round(time.perf_counter() - t0, 3),
        "verification_status": "approved",
        "validation_issues": [],
        "pages": pages_out,
        "ocr_worker_node": platform.node(),
    }


@app.post("/internal/ocr/process")
async def internal_ocr_process(
    file: UploadFile = File(...),
    doc_type: str = Form("general"),
    engine: str = Form("paddleocr"),
    include_preview: bool = Form(True),
    spellcheck_id: bool = Form(False),
    page_range: str = Form(""),
    enhance_contrast: Optional[bool] = Form(None),
    deskew: Optional[bool] = Form(None),
    denoise: Optional[bool] = Form(None),
    grayscale: Optional[bool] = Form(None),
    auto_orient: Optional[bool] = Form(None),
    auto_crop: Optional[bool] = Form(None),
    remove_shadow: Optional[bool] = Form(None),
    sharpen: Optional[bool] = Form(None),
    binarize: Optional[bool] = Form(None),
    remove_lines: Optional[bool] = Form(None),
    x_internal_token: Optional[str] = Header(default=None, alias="X-Internal-Token"),
):
    _check_internal_token(x_internal_token)
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="File kosong.")
    overrides = {
        "enhance_contrast": enhance_contrast,
        "deskew": deskew,
        "denoise": denoise,
        "grayscale": grayscale,
        "auto_orient": auto_orient,
        "auto_crop": auto_crop,
        "remove_shadow": remove_shadow,
        "sharpen": sharpen,
        "binarize": binarize,
        "remove_lines": remove_lines,
    }
    try:
        return await asyncio.to_thread(
            _compute_ocr_sync,
            file.filename or "document.png",
            raw,
            doc_type,
            engine,
            include_preview,
            spellcheck_id,
            page_range,
            overrides,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"OCR Engine error: {exc}") from exc
