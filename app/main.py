"""FastAPI backend for Full On-Premise OCR (UI + REST API + Batch + PostgreSQL History + Auth)."""

from __future__ import annotations

import asyncio
import base64
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import cv2
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.auth import AuthContext, enforce_permission, get_current_auth, require_admin
from app.config import (
    ALLOWED_EXTENSIONS,
    ALLOWED_PDF_EXTENSIONS,
    AUTH_REQUIRED,
    MAX_FILE_SIZE_BYTES,
    MAX_FILE_SIZE_MB,
    MAX_PDF_PAGES,
    PDF_RENDER_DPI,
    PREVIEWS_DIR,
    STATIC_DIR,
)
from app.db import (
    add_vocabulary_words,
    authenticate_user,
    check_db_health,
    create_api_key,
    create_batch,
    create_document_template,
    create_session,
    create_user,
    create_webhook,
    delete_document,
    delete_document_class,
    delete_document_template,
    delete_learned_correction,
    delete_user_account,
    delete_vocabulary_word,
    delete_webhook,
    delete_workflow,
    finalize_batch,
    get_batch_with_documents,
    get_dashboard_stats,
    get_document,
    get_document_template,
    get_system_settings,
    get_workflow,
    init_schema_and_seed,
    list_api_keys,
    list_audit_logs,
    list_batches,
    list_document_classes,
    list_document_templates,
    list_documents,
    list_learned_corrections,
    list_users,
    list_verification_queue,
    list_vocabulary,
    list_webhooks,
    list_workflows,
    resolve_workflow_for_doc_type,
    revoke_api_key,
    revoke_session,
    save_ocr_document,
    save_system_settings,
    save_workflow,
    set_document_verification,
    set_learned_correction_status,
    update_document,
    update_document_template,
    update_user_account,
    update_webhook_status,
    upsert_document_class,
    upsert_learned_correction,
    write_audit_log,
)
from app.enterprise import (
    apply_class_schema_and_validate,
    auto_classify_document,
    dispatch_webhooks,
    evaluate_workflow_validation,
    export_cms_config_bundle,
    import_cms_config_bundle,
    learn_classification_from_reclassify,
    send_test_webhook,
)
from app.exporters import (
    export_batch_to_xlsx,
    export_documents_rekap_xlsx,
    export_to_csv,
    export_to_json,
    export_to_searchable_pdf,
    export_to_txt,
    export_to_xlsx,
    filter_result_fields,
    render_dynamic_filename,
)
from app.hotfolder import get_hotfolder_status, scan_hotfolder_once
from app.hybrid_ocr import run_hybrid_page_ocr
from app.id_datasets import invalidate_vocab_cache
from app.invoice_engine import _MONEY_RE, _reconcile_invoice_math
from app.local_llm import (
    cleanup_handwriting_with_local_llm,
    is_local_or_private_url,
    test_local_llm_connection,
)
from app.ml_classifier import (
    get_ml_classifier_status,
    invalidate_ml_classifier_cache,
    retrain_ml_classifier,
    trigger_auto_retrain_async,
)
from app.learning import (
    apply_approved_learning,
    apply_auto_learned_template_merge,
    capture_corrections_from_edit,
    extract_with_template,
    learn_layout_from_edit,
    resolve_template,
)
from app.ocr_engine import get_ocr_engine, list_available_engines
from app.parsers import build_reading_order_text, parse_document
from app.postprocessor import correct_indonesian_text
from app.retention import (
    delete_preview_file,
    get_storage_usage,
    optimize_preview_bytes,
    run_retention_cleanup,
)
from app.visual_detector import detect_visual_elements
from app.preprocessor import (
    PreprocessOptions,
    load_image_from_bytes,
    preprocess_image,
    preset_options_for_doc_type,
    render_pdf_to_images,
)


async def _retention_background_loop() -> None:
    """Periodically run document & preview retention cleanup based on system_settings."""
    await asyncio.sleep(15)
    while True:
        interval_hours = 6
        try:
            settings = get_system_settings()
            interval_hours = max(1, int(settings.get("retention_cleanup_interval_hours", 6)))
            if settings.get("retention_enabled", True):
                await asyncio.to_thread(
                    run_retention_cleanup, "auto_retention", "system", "127.0.0.1", False
                )
        except Exception as exc:
            print(f"[WARNING] Retention background cleanup error: {exc}")
        await asyncio.sleep(interval_hours * 3600)


def _process_hotfolder_file(filename: str, raw_bytes: bytes) -> Dict[str, Any]:
    """Run full OCR + auto-classification + PostgreSQL save for a Hot Folder file."""
    settings = get_system_settings()
    engine_key = str(settings.get("default_ocr_engine") or "paddleocr")
    result = _run_ocr_on_bytes(
        filename=filename,
        raw_bytes=raw_bytes,
        doc_type="auto",
        engine_key=engine_key,
        include_preview=True,
        spellcheck_id=True,
    )
    doc_id = save_ocr_document(
        result=result,
        file_ext=Path(filename).suffix.lower(),
        file_size_bytes=len(raw_bytes),
        created_by="hotfolder_watcher",
        verification_status=result.get("verification_status", "approved"),
        validation_issues=result.get("validation_issues", []),
    )
    result["document_id"] = doc_id
    if result.get("pages") and result["pages"][0].get("preview_base64"):
        _save_preview_file(doc_id, result["pages"][0]["preview_base64"])
    return result


async def _hotfolder_background_loop() -> None:
    """Periodically scan configured Hot Folder inbox on Drive D when enabled."""
    await asyncio.sleep(20)
    while True:
        poll_sec = 15
        try:
            settings = get_system_settings()
            poll_sec = max(5, int(settings.get("hotfolder_poll_seconds", 15)))
            if settings.get("hotfolder_enabled", False):
                await asyncio.to_thread(
                    scan_hotfolder_once, _process_hotfolder_file, "hotfolder_watcher", 5
                )
        except Exception as exc:
            print(f"[WARNING] Hot Folder background watcher error: {exc}")
        await asyncio.sleep(poll_sec)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        init_schema_and_seed()
    except Exception as exc:
        print(f"[WARNING] PostgreSQL init skipped/failed on startup: {exc}")
    bg_task = asyncio.create_task(_retention_background_loop())
    hf_task = asyncio.create_task(_hotfolder_background_loop())
    try:
        yield
    finally:
        for t in (bg_task, hf_task):
            t.cancel()
            try:
                await t
            except asyncio.CancelledError:
                pass


app = FastAPI(
    title="OCR On-Premise API",
    description=(
        "Full On-Premise & 100% Offline OCR Web App + Enterprise CMS REST API menggunakan "
        "PaddleOCR (ONNX Runtime CPU), Tesseract (ind+eng), PostgreSQL History, Batch Upload, API Key, dan Audit Logging."
    ),
    version="2.0.0",
    docs_url=None,
    redoc_url=None,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.middleware("http")
async def no_cache_static_assets(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/static/") or request.url.path in ("/", "/user", "/admin"):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
    return response


@app.get("/docs", include_in_schema=False)
def offline_api_docs() -> FileResponse:
    """Serve 100% offline/air-gapped API Docs page (zero CDN dependencies)."""
    return FileResponse(str(STATIC_DIR / "docs.html"))


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------


class LoginRequest(BaseModel):
    username: str
    password: str


class CreateApiKeyRequest(BaseModel):
    name: str


class UpdateDocumentRequest(BaseModel):
    full_text: Optional[str] = None
    structured_data: Optional[Dict[str, Any]] = None
    doc_type: Optional[str] = None
    zonal_overrides: Optional[Dict[str, Any]] = None


class CreateLearningRuleRequest(BaseModel):
    doc_type: str = "all"
    field_name: str = "*"
    raw_value: str
    corrected_value: str
    auto_approve: bool = True


class TemplateFieldItem(BaseModel):
    name: str
    x1: float
    y1: float
    x2: float
    y2: float
    field_type: str = "text"


class CreateTemplateRequest(BaseModel):
    name: str
    doc_type: str = "custom"
    match_keywords: List[str] = []
    fields_schema: List[TemplateFieldItem]


class UpdateTemplateRequest(BaseModel):
    name: Optional[str] = None
    doc_type: Optional[str] = None
    match_keywords: Optional[List[str]] = None
    fields_schema: Optional[List[TemplateFieldItem]] = None
    is_active: Optional[bool] = None


class CreateUserRequest(BaseModel):
    username: str
    full_name: str = ""
    password: str
    role: str = "operator"
    permissions: Optional[Dict[str, bool]] = None


class UpdateUserRequest(BaseModel):
    full_name: Optional[str] = None
    role: Optional[str] = None
    is_active: Optional[bool] = None
    new_password: Optional[str] = None
    permissions: Optional[Dict[str, bool]] = None


class UpdateSystemSettingsRequest(BaseModel):
    max_file_size_mb: Optional[int] = None
    max_pdf_pages: Optional[int] = None
    pdf_render_dpi: Optional[int] = None
    default_ocr_engine: Optional[str] = None
    allowed_extensions: Optional[List[str]] = None
    retention_enabled: Optional[bool] = None
    retention_doc_days: Optional[int] = None
    retention_preview_days: Optional[int] = None
    retention_audit_days: Optional[int] = None
    retention_cleanup_interval_hours: Optional[int] = None
    retention_hotfolder_days: Optional[int] = None
    retention_max_storage_mb: Optional[int] = None
    retention_max_db_documents: Optional[int] = None
    hotfolder_enabled: Optional[bool] = None
    hotfolder_inbox_dir: Optional[str] = None
    hotfolder_output_dir: Optional[str] = None
    hotfolder_poll_seconds: Optional[int] = None
    hotfolder_export_formats: Optional[str] = None
    workflow_strict_export: Optional[bool] = None
    llm_fallback_enabled: Optional[bool] = None
    llm_endpoint_url: Optional[str] = None
    llm_model_name: Optional[str] = None
    llm_trigger_mode: Optional[str] = None
    llm_timeout_seconds: Optional[int] = None


class TestLocalLlmRequest(BaseModel):
    endpoint_url: str = "http://127.0.0.1:11434"


class ClassFieldSchemaItem(BaseModel):
    name: str
    label: str = ""
    field_type: str = "text"
    required: bool = False
    regex: str = ""


class UpsertDocumentClassRequest(BaseModel):
    code: str
    name: str
    icon: str = "📄"
    description: str = ""
    auto_keywords: List[str] = []
    metadata_schema: List[ClassFieldSchemaItem] = []
    retention_days: Optional[int] = None
    min_confidence: float = 0.85
    is_active: bool = True


class AddVocabularyRequest(BaseModel):
    words: List[str]
    category: str = "general"


class CreateWebhookRequest(BaseModel):
    name: str
    target_url: str
    secret_header: str = ""
    events: List[str] = ["ocr.completed"]
    doc_types: List[str] = []


class UpdateWebhookRequest(BaseModel):
    is_active: bool


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _encode_preview_jpeg(image, quality: int = 82) -> str:
    ok, buf = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        return ""
    return base64.b64encode(buf.tobytes()).decode("ascii")


def _save_preview_file(doc_id: str, preview_b64: str) -> None:
    if not doc_id or not preview_b64:
        return
    try:
        PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)
        raw = base64.b64decode(preview_b64)
        compact = optimize_preview_bytes(raw, max_dim=1400, quality=72)
        (PREVIEWS_DIR / f"{doc_id}.jpg").write_bytes(compact)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Real-Time OCR Progress Tracker (Thread-Safe In-Memory Store)
# ---------------------------------------------------------------------------

_OCR_JOBS: Dict[str, Dict[str, Any]] = {}
_OCR_JOBS_LOCK = threading.Lock()


def _set_job_progress(
    job_id: Optional[str],
    percent: int,
    step: int,
    message: str,
    done: bool = False,
) -> None:
    if not job_id:
        return
    now = time.time()
    with _OCR_JOBS_LOCK:
        prev = _OCR_JOBS.get(job_id) or {}
        started_at = prev.get("started_at", now)
        _OCR_JOBS[job_id] = {
            "job_id": job_id,
            "percent": max(0, min(100, int(percent))),
            "step": step,
            "message": message,
            "done": done,
            "started_at": started_at,
            "updated_at": now,
            "elapsed_seconds": round(now - started_at, 1),
        }
        # Prune stale jobs older than 10 minutes
        if len(_OCR_JOBS) > 120:
            cutoff = now - 600.0
            for k in [k for k, v in _OCR_JOBS.items() if v.get("updated_at", 0) < cutoff]:
                _OCR_JOBS.pop(k, None)


def _process_single_file_bytes(
    filename: str,
    raw_bytes: bytes,
    doc_type: str,
    engine_key: str,
    enhance_contrast: bool | None,
    deskew: bool | None,
    denoise: bool | None,
    grayscale: bool | None,
    include_preview: bool,
    spellcheck_id: bool = False,
    template_id: str = "auto",
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
    auto_orient: bool | None = None,
    auto_crop: bool | None = None,
    remove_shadow: bool | None = None,
    sharpen: bool | None = None,
    binarize: bool | None = None,
    remove_lines: bool | None = None,
) -> Dict[str, Any]:
    def _report(pct: int, step: int, msg: str) -> None:
        if progress_cb:
            progress_cb(pct, step, msg)

    _report(6, 1, "Memvalidasi file & memuat pengaturan sistem...")
    settings = get_system_settings()
    allowed_exts = set(settings["allowed_extensions"])
    max_mb = int(settings["max_file_size_mb"])
    max_bytes = max_mb * 1024 * 1024
    max_pages = int(settings["max_pdf_pages"])
    render_dpi = int(settings["pdf_render_dpi"])

    ext = Path(filename).suffix.lower()
    if ext not in allowed_exts:
        raise ValueError(
            f"Format file '{ext}' tidak diizinkan. Format aktif: {', '.join(sorted(allowed_exts))}"
        )
    if not raw_bytes:
        raise ValueError("File kosong.")
    if len(raw_bytes) > max_bytes:
        raise ValueError(f"Ukuran file melebihi batas {max_mb} MB.")

    started = time.perf_counter()

    if ext in ALLOWED_PDF_EXTENSIONS:
        _report(14, 1, f"Merender halaman PDF ({render_dpi} DPI)...")
        images, total_pages = render_pdf_to_images(
            raw_bytes, dpi=render_dpi, max_pages=max_pages
        )
    else:
        _report(14, 1, "Memuat gambar & membaca orientasi EXIF...")
        images = [load_image_from_bytes(raw_bytes)]
        total_pages = 1

    if not images:
        raise ValueError("Tidak ada halaman yang dapat diproses.")

    base_opts = preset_options_for_doc_type(doc_type)
    opts = PreprocessOptions(
        auto_orient=base_opts.auto_orient if auto_orient is None else auto_orient,
        auto_crop=base_opts.auto_crop if auto_crop is None else auto_crop,
        remove_shadow=base_opts.remove_shadow if remove_shadow is None else remove_shadow,
        denoise=base_opts.denoise if denoise is None else denoise,
        enhance_contrast=(
            base_opts.enhance_contrast if enhance_contrast is None else enhance_contrast
        ),
        sharpen=base_opts.sharpen if sharpen is None else sharpen,
        deskew=base_opts.deskew if deskew is None else deskew,
        binarize=base_opts.binarize if binarize is None else binarize,
        grayscale=base_opts.grayscale if grayscale is None else grayscale,
        remove_lines=base_opts.remove_lines if remove_lines is None else remove_lines,
        handwriting_mode=base_opts.handwriting_mode,
        max_side=base_opts.max_side,
        min_side=base_opts.min_side,
    )

    normalized_engine = (engine_key or "paddleocr").strip().lower()
    pages_output: List[Dict[str, Any]] = []
    used_engine_name = ""
    num_imgs = max(1, len(images))

    if normalized_engine == "hybrid":
        for idx, raw_img in enumerate(images, start=1):
            p_base = 18 + int(((idx - 1) / num_imgs) * 64)
            p_mid = 18 + int(((idx - 0.65) / num_imgs) * 64)
            p_end = 18 + int(((idx - 0.15) / num_imgs) * 64)
            _report(p_base, 2, f"Auto-Orientasi & Preprocessing — Halaman {idx}/{num_imgs}...")
            processed_img, pre_meta = preprocess_image(raw_img, opts)
            _report(p_mid, 3, f"Menjalankan Hybrid OCR (PaddleOCR + Tesseract paralel) — Hal. {idx}/{num_imgs}...")
            hyb = run_hybrid_page_ocr(processed_img, doc_type)
            used_engine_name = hyb["engine_name"]
            full_text = hyb["full_text"]
            structured = hyb["structured"]
            blocks = hyb["blocks"]

            _report(p_end, 4, f"Ekstraksi Metadata, TTD, Materai & QR Code — Hal. {idx}/{num_imgs}...")
            matched_tpl = (
                resolve_template(full_text, template_id, doc_type=doc_type)
                if (doc_type or "").strip().lower() != "auto"
                else None
            )
            if matched_tpl:
                if str(matched_tpl.get("name") or "").startswith("[Auto-Learn]"):
                    structured, _ = apply_auto_learned_template_merge(
                        processed_img, blocks, structured, matched_tpl, engine_key="hybrid", page_num=idx
                    )
                else:
                    tpl_res = extract_with_template(processed_img, matched_tpl, engine_key="hybrid")
                    structured = {k: v for k, v in tpl_res.items() if k != "roi_blocks"}
                    if tpl_res.get("roi_blocks"):
                        blocks = tpl_res["roi_blocks"]

            full_text, structured, applied_learning = apply_approved_learning(
                doc_type, full_text, structured
            )

            spell_corrections = []
            if spellcheck_id:
                full_text, spell_corrections = correct_indonesian_text(full_text)
            visual_elements = detect_visual_elements(processed_img, blocks, doc_type=doc_type)
            page_entry: Dict[str, Any] = {
                "page": idx,
                "width": int(processed_img.shape[1]),
                "height": int(processed_img.shape[0]),
                "preprocessing": pre_meta,
                "full_text": full_text,
                "avg_confidence": hyb["avg_confidence"],
                "blocks": blocks,
                "structured": structured,
                "visual_elements": visual_elements,
                "applied_learning": applied_learning,
                "spell_corrections": spell_corrections,
            }
            if include_preview:
                page_entry["preview_base64"] = _encode_preview_jpeg(processed_img)
            pages_output.append(page_entry)
        used_engine_key = "hybrid"
    else:
        engine = get_ocr_engine(normalized_engine)
        used_engine_key = engine.engine_key
        used_engine_name = engine.engine_name
        for idx, raw_img in enumerate(images, start=1):
            p_base = 18 + int(((idx - 1) / num_imgs) * 64)
            p_mid = 18 + int(((idx - 0.65) / num_imgs) * 64)
            p_end = 18 + int(((idx - 0.15) / num_imgs) * 64)
            _report(p_base, 2, f"Auto-Orientasi & Preprocessing — Halaman {idx}/{num_imgs}...")
            processed_img, pre_meta = preprocess_image(raw_img, opts)
            _report(p_mid, 3, f"Membaca teks dengan {used_engine_name} — Hal. {idx}/{num_imgs}...")
            blocks = engine.predict(processed_img)
            full_text = build_reading_order_text(blocks)
            avg_conf = (
                sum(b["confidence"] for b in blocks) / len(blocks) if blocks else 0.0
            )
            _report(p_end, 4, f"Ekstraksi Metadata, TTD, Materai & QR Code — Hal. {idx}/{num_imgs}...")
            structured = parse_document(doc_type, blocks)

            matched_tpl = (
                resolve_template(full_text, template_id, doc_type=doc_type)
                if (doc_type or "").strip().lower() != "auto"
                else None
            )
            if matched_tpl:
                if str(matched_tpl.get("name") or "").startswith("[Auto-Learn]"):
                    structured, _ = apply_auto_learned_template_merge(
                        processed_img, blocks, structured, matched_tpl, engine_key=used_engine_key, page_num=idx
                    )
                else:
                    tpl_res = extract_with_template(
                        processed_img, matched_tpl, engine_key=used_engine_key
                    )
                    structured = {k: v for k, v in tpl_res.items() if k != "roi_blocks"}
                    if tpl_res.get("roi_blocks"):
                        blocks = tpl_res["roi_blocks"]

            full_text, structured, applied_learning = apply_approved_learning(
                doc_type, full_text, structured
            )

            spell_corrections = []
            if spellcheck_id:
                full_text, spell_corrections = correct_indonesian_text(full_text)
            visual_elements = detect_visual_elements(processed_img, blocks, doc_type=doc_type)

            page_entry = {
                "page": idx,
                "width": int(processed_img.shape[1]),
                "height": int(processed_img.shape[0]),
                "preprocessing": pre_meta,
                "full_text": full_text,
                "avg_confidence": round(avg_conf, 4),
                "blocks": blocks,
                "structured": structured,
                "visual_elements": visual_elements,
                "applied_learning": applied_learning,
                "spell_corrections": spell_corrections,
            }
            if include_preview:
                page_entry["preview_base64"] = _encode_preview_jpeg(processed_img)
            pages_output.append(page_entry)

    # Auto-classify if doc_type == 'auto', merge multi-page structured fields, and validate against Document Class schema
    _report(86, 5, "Validasi skema metadata, rekonsiliasi total & klasifikasi...")
    resolved_doc_type = doc_type
    verification_status = "approved"
    validation_issues: List[str] = []

    if pages_output:
        p0 = pages_output[0]
        combined_text = "\n\n".join(p.get("full_text", "") for p in pages_output if p.get("full_text"))

        if (doc_type or "").strip().lower() == "auto":
            resolved_doc_type = auto_classify_document(combined_text or p0.get("full_text", ""), "auto")
            if resolved_doc_type != "general" and not p0.get("structured", {}).get("template_name"):
                for p in pages_output:
                    p["structured"] = parse_document(resolved_doc_type, p.get("blocks", []))
                    # Re-apply [Auto-Learn] Zonal/Spatial templates now that resolved_doc_type is known!
                    auto_tpl = resolve_template(
                        p.get("full_text", ""), template_id, doc_type=resolved_doc_type
                    )
                    if auto_tpl and str(auto_tpl.get("name") or "").startswith("[Auto-Learn]"):
                        p["structured"], _ = apply_auto_learned_template_merge(
                            None,
                            p.get("blocks", []),
                            p["structured"],
                            auto_tpl,
                            engine_key=used_engine_key,
                            page_num=int(p.get("page") or 1),
                            page_width=p.get("width"),
                            page_height=p.get("height"),
                        )
                    p["full_text"], p["structured"], p["applied_learning"] = apply_approved_learning(
                        resolved_doc_type, p["full_text"], p["structured"]
                    )

        # Multi-page document merge (e.g. 2-page Invoice where Header is on Page 1 and Subtotal/PPN/Grand Total are on Page 2!)
        if len(pages_output) > 1 and isinstance((p0.get("structured") or {}).get("fields"), dict):
            merged_fields = dict(p0["structured"]["fields"])
            merged_items = list(p0["structured"].get("line_items") or [])
            # Financial summary fields prefer later pages (where final totals live); header fields prefer Page 1
            prefer_later = {"subtotal", "discount", "tax", "pph", "materai", "total", "terbilang", "bank_account", "due_date", "po_number"}
            for p_extra in pages_output[1:]:
                extra_s = p_extra.get("structured") or {}
                extra_f = extra_s.get("fields") or {}
                for k, v in extra_f.items():
                    if v is None or not str(v).strip():
                        continue
                    cur_empty = not str(merged_fields.get(k) or "").strip()
                    if cur_empty or k in prefer_later:
                        merged_fields[k] = v
                if extra_s.get("line_items"):
                    merged_items.extend(extra_s["line_items"])

            p0["structured"]["fields"] = merged_fields
            if merged_items:
                p0["structured"]["line_items"] = merged_items
            if resolved_doc_type == "invoice":
                all_amts = _MONEY_RE.findall(combined_text)
                p0["structured"]["math_check"] = _reconcile_invoice_math(merged_fields, all_amts)
            # Keep merged document-level structured fields synced across all pages so navigating Page 1 -> Page 2
            # always shows the complete merged invoice/document metadata instead of an empty page-2 form!
            for p_extra in pages_output[1:]:
                if isinstance(p_extra.get("structured"), dict):
                    p_extra["structured"]["fields"] = dict(p0["structured"]["fields"])
                    if p0["structured"].get("math_check"):
                        p_extra["structured"]["math_check"] = p0["structured"]["math_check"]
                    if merged_items:
                        p_extra["structured"]["line_items"] = merged_items

        avg_doc_conf = sum(float(p.get("avg_confidence", 0.0)) for p in pages_output) / len(pages_output)
        p0["structured"], verification_status, validation_issues = apply_class_schema_and_validate(
            resolved_doc_type,
            p0.get("structured") or {},
            avg_doc_conf,
            combined_text or p0.get("full_text", ""),
        )

        # Re-apply Admin-approved Learning rules AFTER Multi-Page Merge, Fuzzy Rescue & Local LLM
        # (deduplicating already-counted rule IDs so hit_count stays exact!)
        already_ids = {item.get("rule_id") for item in (p0.get("applied_learning") or []) if item.get("rule_id")}
        p0["full_text"], p0["structured"], p0["applied_learning"] = apply_approved_learning(
            resolved_doc_type,
            p0.get("full_text", ""),
            p0.get("structured") or {},
            already_applied_ids=already_ids,
        )

        # Dedicated Handwriting Local Offline LLM cleanup (when doc_type == 'handwriting' & Local LLM is enabled)
        if resolved_doc_type == "handwriting" and p0.get("full_text"):
            try:
                sys_cfg = get_system_settings()
                if sys_cfg.get("local_llm_enabled") and sys_cfg.get("local_llm_url") and sys_cfg.get("local_llm_model"):
                    cleaned_hw, hw_llm_meta = cleanup_handwriting_with_local_llm(
                        p0["full_text"],
                        endpoint_url=str(sys_cfg["local_llm_url"]),
                        model_name=str(sys_cfg["local_llm_model"]),
                    )
                    if hw_llm_meta.get("used"):
                        p0["full_text"] = cleaned_hw
                        p0["structured"]["handwriting_llm_cleanup"] = hw_llm_meta
            except Exception:
                pass

    elapsed = round(time.perf_counter() - started, 3)

    return {
        "filename": filename,
        "doc_type": resolved_doc_type,
        "requested_doc_type": doc_type,
        "engine_key": used_engine_key,
        "engine": used_engine_name,
        "total_pages": total_pages,
        "processed_pages": len(pages_output),
        "elapsed_seconds": elapsed,
        "verification_status": verification_status,
        "validation_issues": validation_issues,
        "pages": pages_output,
    }


# ---------------------------------------------------------------------------
# UI & Health
# ---------------------------------------------------------------------------


@app.get("/", include_in_schema=False)
@app.get("/user", include_in_schema=False)
@app.get("/user/{subpath:path}", include_in_schema=False)
def serve_user_portal(subpath: str = "") -> FileResponse:
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/admin", include_in_schema=False)
@app.get("/admin/{subpath:path}", include_in_schema=False)
def serve_admin_cms(subpath: str = "") -> FileResponse:
    return FileResponse(str(STATIC_DIR / "admin.html"))


@app.get("/api/health")
def health_check() -> Dict[str, Any]:
    engines = list_available_engines()
    db_ok, db_info = check_db_health()
    settings = get_system_settings()
    return {
        "status": "ok",
        "engine": engines[0]["name"] if engines else "PaddleOCR",
        "engines": engines,
        "mode": "cpu-only / offline-ready",
        "database": {"connected": db_ok, "info": db_info},
        "auth_required": AUTH_REQUIRED,
        "max_file_size_mb": settings["max_file_size_mb"],
        "max_pdf_pages": settings["max_pdf_pages"],
        "pdf_render_dpi": settings["pdf_render_dpi"],
        "default_ocr_engine": settings["default_ocr_engine"],
        "allowed_extensions": settings["allowed_extensions"],
    }


# ---------------------------------------------------------------------------
# Authentication & API Keys
# ---------------------------------------------------------------------------


@app.post("/api/auth/login")
def login(payload: LoginRequest, request: Request) -> Dict[str, Any]:
    ip = request.client.host if request.client else "unknown"
    ua = request.headers.get("user-agent", "")
    user = authenticate_user(payload.username.strip(), payload.password)
    if not user:
        write_audit_log(
            actor=payload.username.strip() or "unknown",
            auth_method="session",
            action="auth.login_failed",
            ip_address=ip,
            status_code=401,
        )
        raise HTTPException(status_code=401, detail="Username atau password salah.")

    token, expires_at = create_session(user["id"], ip_address=ip, user_agent=ua)
    write_audit_log(
        actor=user["username"],
        auth_method="session",
        action="auth.login",
        resource_type="user",
        resource_id=str(user["id"]),
        ip_address=ip,
        status_code=200,
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_at": expires_at.isoformat(),
        "user": user,
    }


@app.post("/api/auth/logout")
def logout(
    authorization: Optional[str] = Header(default=None),
    auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, str]:
    if authorization and authorization.lower().startswith("bearer "):
        revoke_session(authorization[7:].strip())
    write_audit_log(
        actor=auth.actor,
        auth_method=auth.auth_method,
        action="auth.logout",
        ip_address=auth.ip_address,
    )
    return {"status": "logged_out"}


@app.get("/api/auth/me")
def get_me(auth: AuthContext = Depends(get_current_auth)) -> Dict[str, Any]:
    return {
        "actor": auth.actor,
        "role": auth.role,
        "auth_method": auth.auth_method,
        "auth_required": AUTH_REQUIRED,
        "permissions": auth.permissions,
    }


@app.get("/api/keys")
def api_list_keys(_admin: AuthContext = Depends(require_admin)) -> Dict[str, Any]:
    return {"items": list_api_keys()}


@app.post("/api/keys")
def api_create_key(
    payload: CreateApiKeyRequest, admin: AuthContext = Depends(require_admin)
) -> Dict[str, Any]:
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Nama API Key wajib diisi.")
    created = create_api_key(name=name, created_by=admin.actor)
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="api_key.create",
        resource_type="api_key",
        resource_id=str(created["id"]),
        ip_address=admin.ip_address,
        details={"name": name, "prefix": created["key_prefix"]},
    )
    return created


@app.delete("/api/keys/{key_id}")
def api_revoke_key(
    key_id: int, admin: AuthContext = Depends(require_admin)
) -> Dict[str, Any]:
    ok = revoke_api_key(key_id)
    if not ok:
        raise HTTPException(status_code=404, detail="API Key tidak ditemukan.")
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="api_key.revoke",
        resource_type="api_key",
        resource_id=str(key_id),
        ip_address=admin.ip_address,
    )
    return {"status": "revoked", "id": key_id}


# ---------------------------------------------------------------------------
# Single & Batch OCR
# ---------------------------------------------------------------------------


@app.get("/api/ocr/progress/{job_id}")
def get_ocr_progress(
    job_id: str,
    _auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    """Return live real-time percentage & stage of an in-flight OCR job."""
    with _OCR_JOBS_LOCK:
        info = _OCR_JOBS.get(job_id)
    if not info:
        return {
            "job_id": job_id,
            "percent": 4,
            "step": 1,
            "message": "Menyiapkan antrean pemrosesan OCR...",
            "done": False,
            "elapsed_seconds": 0.0,
        }
    now = time.time()
    return {
        **info,
        "elapsed_seconds": round(now - info.get("started_at", now), 1)
        if not info.get("done")
        else info.get("elapsed_seconds", 0.0),
    }


@app.post("/api/ocr")
async def run_ocr(
    file: UploadFile = File(...),
    doc_type: str = Form("general"),
    engine: str = Form("paddleocr"),
    template_id: str = Form("auto"),
    enhance_contrast: bool | None = Form(None),
    deskew: bool | None = Form(None),
    denoise: bool | None = Form(None),
    grayscale: bool | None = Form(None),
    auto_orient: bool | None = Form(None),
    auto_crop: bool | None = Form(None),
    remove_shadow: bool | None = Form(None),
    sharpen: bool | None = Form(None),
    binarize: bool | None = Form(None),
    remove_lines: bool | None = Form(None),
    spellcheck_id: bool = Form(False),
    include_preview: bool = Form(True),
    save_history: bool = Form(True),
    job_id: Optional[str] = Form(default=None),
    auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    """Process a single image/PDF in a worker thread (non-blocking) with live progress tracking."""
    enforce_permission(auth, "can_ocr_single", "Proses OCR Single File")
    if engine.strip().lower() == "hybrid":
        enforce_permission(auth, "can_use_hybrid", "Menggunakan Engine Hybrid")
    filename = file.filename or "document"
    _set_job_progress(job_id, 4, 1, f"Mengunggah file '{filename}'...")
    raw_bytes = await file.read()

    def _on_progress(pct: int, step: int, msg: str) -> None:
        _set_job_progress(job_id, pct, step, msg, done=False)

    try:
        result = await asyncio.to_thread(
            _process_single_file_bytes,
            filename=filename,
            raw_bytes=raw_bytes,
            doc_type=doc_type,
            engine_key=engine,
            enhance_contrast=enhance_contrast,
            deskew=deskew,
            denoise=denoise,
            grayscale=grayscale,
            include_preview=include_preview,
            spellcheck_id=spellcheck_id,
            template_id=template_id,
            progress_cb=_on_progress,
            auto_orient=auto_orient,
            auto_crop=auto_crop,
            remove_shadow=remove_shadow,
            sharpen=sharpen,
            binarize=binarize,
            remove_lines=remove_lines,
        )
    except ValueError as exc:
        _set_job_progress(job_id, 100, 5, f"Gagal: {exc}", done=True)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _set_job_progress(job_id, 100, 5, f"Error: {exc}", done=True)
        raise HTTPException(status_code=500, detail=f"Gagal memproses OCR: {exc}") from exc

    doc_id = None
    if save_history:
        _set_job_progress(job_id, 95, 5, "Menyimpan hasil & preview ke PostgreSQL...")
        try:
            doc_id = save_ocr_document(
                result=result,
                file_ext=Path(filename).suffix.lower(),
                file_size_bytes=len(raw_bytes),
                created_by=auth.actor,
                verification_status=result.get("verification_status", "approved"),
                validation_issues=result.get("validation_issues", []),
            )
            result["document_id"] = doc_id
            if result.get("pages") and result["pages"][0].get("preview_base64"):
                _save_preview_file(doc_id, result["pages"][0]["preview_base64"])
            dispatch_webhooks(
                "ocr.completed",
                result.get("doc_type", doc_type),
                {
                    "document_id": doc_id,
                    "filename": filename,
                    "doc_type": result.get("doc_type", doc_type),
                    "verification_status": result.get("verification_status", "approved"),
                    "validation_issues": result.get("validation_issues", []),
                    "structured": result["pages"][0]["structured"] if result.get("pages") else {},
                    "full_text": result["pages"][0]["full_text"] if result.get("pages") else "",
                },
            )
        except Exception as exc:
            result["db_warning"] = f"Gagal menyimpan ke PostgreSQL: {exc}"

    write_audit_log(
        actor=auth.actor,
        auth_method=auth.auth_method,
        action="ocr.process_single",
        resource_type="ocr_document",
        resource_id=doc_id or "",
        ip_address=auth.ip_address,
        details={
            "filename": filename,
            "doc_type": doc_type,
            "engine": result.get("engine_key", engine),
            "pages": result["processed_pages"],
            "elapsed_seconds": result["elapsed_seconds"],
        },
    )
    _set_job_progress(job_id, 100, 5, "Selesai! Menampilkan hasil OCR...", done=True)
    return result


@app.post("/api/ocr/split-bundle")
async def ocr_split_pdf_bundle(
    file: UploadFile = File(...),
    engine: str = Form("paddleocr"),
    spellcheck_id: bool = Form(True),
    auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    """Auto-Split PDF Bundel: detect document boundaries per page and split into separate documents."""
    enforce_permission(auth, "can_ocr", "Auto-Split PDF Bundel")
    filename = file.filename or "bundle.pdf"
    if Path(filename).suffix.lower() != ".pdf":
        raise HTTPException(status_code=400, detail="Auto-Split Bundel hanya mendukung file PDF multi-halaman.")
    raw_bytes = await file.read()
    _validate_upload_bytes(filename, raw_bytes)

    settings = get_system_settings()
    max_pages = int(settings.get("max_pdf_pages", MAX_PDF_PAGES))
    dpi = int(settings.get("pdf_render_dpi", PDF_RENDER_DPI))
    t0 = time.perf_counter()

    try:
        page_images, total_pages = render_pdf_to_images(raw_bytes, max_pages=max_pages, dpi=dpi)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Gagal merender PDF: {exc}") from exc

    if not page_images:
        raise HTTPException(status_code=400, detail="PDF tidak memiliki halaman yang dapat dibaca.")

    # Step 1: OCR + classify each page independently
    per_page_info: List[Dict[str, Any]] = []
    for p_idx, img in enumerate(page_images, start=1):
        ok_enc, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
        if not ok_enc:
            continue
        pg_bytes = buf.tobytes()
        pg_res = _run_ocr_on_bytes(
            filename=f"{Path(filename).stem}_p{p_idx}.jpg",
            raw_bytes=pg_bytes,
            doc_type="auto",
            engine_key=engine,
            include_preview=True,
            spellcheck_id=spellcheck_id,
        )
        p0 = (pg_res.get("pages") or [{}])[0]
        p0["page"] = p_idx
        cls_code = str(pg_res.get("doc_type") or "general").lower()
        cls_conf = float((pg_res.get("classification") or {}).get("confidence") or 0.0)
        fields = (p0.get("structured") or {}).get("fields") or {}
        # Extract unique document identifier to detect consecutive docs of the SAME class (e.g. 2 invoices)
        uniq_id = (
            fields.get("invoice_number")
            or fields.get("no_kwitansi")
            or fields.get("faktur_pajak_no")
            or fields.get("nik")
            or fields.get("no_kk")
            or fields.get("no_npwp")
            or fields.get("no_sim")
            or fields.get("no_paspor")
            or ""
        )
        per_page_info.append(
            {
                "page_num": p_idx,
                "doc_type": cls_code,
                "cls_conf": cls_conf,
                "uniq_id": str(uniq_id).strip(),
                "page_obj": p0,
                "res": pg_res,
                "bytes_len": len(pg_bytes),
            }
        )

    # Step 2: Group pages into logical documents
    groups: List[List[Dict[str, Any]]] = []
    for info in per_page_info:
        if not groups:
            groups.append([info])
            continue
        cur_group = groups[-1]
        cur_type = cur_group[0]["doc_type"]
        cur_uid = next((g["uniq_id"] for g in cur_group if g["uniq_id"]), "")

        # Continuation heuristic: 'general' / low-confidence signature page stays attached to previous doc
        is_continuation = (
            info["doc_type"] == "general" and info["cls_conf"] < 0.55 and not info["uniq_id"]
        )
        same_class_same_doc = (
            info["doc_type"] == cur_type
            and (not info["uniq_id"] or not cur_uid or info["uniq_id"] == cur_uid)
        )
        if is_continuation or same_class_same_doc:
            cur_group.append(info)
        else:
            groups.append([info])

    # Step 3: Save each split document into PostgreSQL under one batch
    batch_id = create_batch(
        name=f"Auto-Split: {filename}",
        doc_type="auto",
        engine=engine,
        total_files=len(groups),
        created_by=auth.actor,
    )
    split_docs: List[Dict[str, Any]] = []
    stem = Path(filename).stem
    for idx, grp in enumerate(groups, start=1):
        grp_type = grp[0]["doc_type"]
        p_start = grp[0]["page_num"]
        p_end = grp[-1]["page_num"]
        p_range = f"Hal {p_start}" if p_start == p_end else f"Hal {p_start}-{p_end}"
        split_name = f"{stem}_part{idx}_{grp_type}({p_range}).pdf"

        pages_list = [g["page_obj"] for g in grp]
        # Re-number local pages 1..k while keeping source_page metadata
        for local_i, po in enumerate(pages_list, start=1):
            po["source_page"] = po.get("page", local_i)
            po["page"] = local_i

        # Merge non-empty structured fields across pages of this split doc
        merged_fields: Dict[str, Any] = {}
        for po in pages_list:
            flds = (po.get("structured") or {}).get("fields") or {}
            for k, v in flds.items():
                if v not in (None, "") and not merged_fields.get(k):
                    merged_fields[k] = v
        if merged_fields and pages_list:
            for po in pages_list:
                if isinstance(po.get("structured"), dict):
                    po["structured"].setdefault("fields", {}).update(merged_fields)

        avg_conf = sum(float(po.get("avg_confidence") or 0.0) for po in pages_list) / max(1, len(pages_list))
        combined_res = {
            "filename": split_name,
            "doc_type": grp_type,
            "engine": grp[0]["res"].get("engine", engine),
            "engine_key": grp[0]["res"].get("engine_key", engine),
            "total_pages": len(pages_list),
            "processed_pages": len(pages_list),
            "avg_confidence": round(avg_conf, 4),
            "elapsed_seconds": round(sum(float(g["res"].get("elapsed_seconds") or 0.0) for g in grp), 2),
            "pages": pages_list,
            "verification_status": grp[0]["res"].get("verification_status", "approved"),
            "validation_issues": grp[0]["res"].get("validation_issues", []),
        }
        doc_id = save_ocr_document(
            result=combined_res,
            file_ext=".pdf",
            file_size_bytes=sum(g["bytes_len"] for g in grp),
            created_by=auth.actor,
            batch_id=batch_id,
            verification_status=combined_res["verification_status"],
            validation_issues=combined_res["validation_issues"],
        )
        if pages_list and pages_list[0].get("preview_base64"):
            _save_preview_file(doc_id, pages_list[0]["preview_base64"])

        split_docs.append(
            {
                "part": idx,
                "document_id": doc_id,
                "filename": split_name,
                "doc_type": grp_type,
                "pages_range": p_range,
                "page_count": len(pages_list),
                "avg_confidence": round(avg_conf, 4),
                "verification_status": combined_res["verification_status"],
                "fields": merged_fields,
            }
        )

    update_batch_progress(batch_id, processed_files=len(split_docs), failed_files=0, status="completed")
    write_audit_log(
        actor=auth.actor,
        auth_method=auth.auth_method,
        action="ocr.split_bundle",
        resource_type="ocr_batch",
        resource_id=batch_id,
        ip_address=auth.ip_address,
        details={"filename": filename, "total_pages": total_pages, "split_count": len(split_docs)},
    )
    return {
        "bundle_id": batch_id,
        "filename": filename,
        "total_pages": total_pages,
        "processed_pages": len(per_page_info),
        "split_count": len(split_docs),
        "elapsed_seconds": round(time.perf_counter() - t0, 2),
        "documents": split_docs,
    }


@app.post("/api/ocr/batch")
async def run_batch_ocr(
    files: List[UploadFile] = File(...),
    doc_type: str = Form("general"),
    engine: str = Form("paddleocr"),
    template_id: str = Form("auto"),
    batch_name: str = Form(""),
    enhance_contrast: bool | None = Form(None),
    deskew: bool | None = Form(None),
    denoise: bool | None = Form(None),
    grayscale: bool | None = Form(None),
    auto_orient: bool | None = Form(None),
    auto_crop: bool | None = Form(None),
    remove_shadow: bool | None = Form(None),
    sharpen: bool | None = Form(None),
    binarize: bool | None = Form(None),
    remove_lines: bool | None = Form(None),
    spellcheck_id: bool = Form(False),
    job_id: Optional[str] = Form(default=None),
    auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    """Process multiple uploaded images/PDFs in one batch with real-time progress tracking."""
    enforce_permission(auth, "can_ocr_batch", "Proses Batch Upload OCR")
    if engine.strip().lower() == "hybrid":
        enforce_permission(auth, "can_use_hybrid", "Menggunakan Engine Hybrid")
    if not files:
        raise HTTPException(status_code=400, detail="Minimal unggah 1 file untuk batch OCR.")

    label = batch_name.strip() or f"Batch {doc_type.upper()} ({len(files)} file)"
    batch_id = create_batch(
        name=label, doc_type=doc_type, total_files=len(files), created_by=auth.actor
    )

    completed = 0
    failed = 0
    results_summary: List[Dict[str, Any]] = []
    total_files = max(1, len(files))
    _set_job_progress(job_id, 5, 1, f"Memulai batch {total_files} dokumen...")

    for f_idx, f in enumerate(files, start=1):
        fname = f.filename or "document"
        raw_bytes = await f.read()
        file_start = int(((f_idx - 1) / total_files) * 90) + 5
        file_span = max(5, int(90 / total_files))

        def _batch_cb(pct: int, step: int, msg: str, _s=file_start, _sp=file_span, _i=f_idx, _n=fname) -> None:
            mapped = min(96, _s + int((pct / 100.0) * _sp))
            _set_job_progress(job_id, mapped, step, f"[{_i}/{total_files}] {_n} — {msg}")

        try:
            res = await asyncio.to_thread(
                _process_single_file_bytes,
                filename=fname,
                raw_bytes=raw_bytes,
                doc_type=doc_type,
                engine_key=engine,
                enhance_contrast=enhance_contrast,
                deskew=deskew,
                denoise=denoise,
                grayscale=grayscale,
                include_preview=False,
                spellcheck_id=spellcheck_id,
                template_id=template_id,
                progress_cb=_batch_cb,
                auto_orient=auto_orient,
                auto_crop=auto_crop,
                remove_shadow=remove_shadow,
                sharpen=sharpen,
                binarize=binarize,
                remove_lines=remove_lines,
            )
            doc_id = save_ocr_document(
                result=res,
                file_ext=Path(fname).suffix.lower(),
                file_size_bytes=len(raw_bytes),
                created_by=auth.actor,
                batch_id=batch_id,
                verification_status=res.get("verification_status", "approved"),
                validation_issues=res.get("validation_issues", []),
            )
            completed += 1
            pages = res.get("pages", [])
            avg_conf = (
                sum(p["avg_confidence"] for p in pages) / len(pages) if pages else 0.0
            )
            results_summary.append(
                {
                    "status": "ok",
                    "document_id": doc_id,
                    "filename": fname,
                    "processed_pages": res["processed_pages"],
                    "avg_confidence": round(avg_conf, 4),
                    "elapsed_seconds": res["elapsed_seconds"],
                    "structured": pages[0]["structured"] if pages else {},
                }
            )
        except Exception as exc:
            failed += 1
            results_summary.append(
                {"status": "error", "filename": fname, "error": str(exc)}
            )

    batch_info = finalize_batch(batch_id, completed_files=completed, failed_files=failed)
    _set_job_progress(job_id, 100, 5, f"Batch selesai ({completed} berhasil, {failed} gagal).", done=True)
    write_audit_log(
        actor=auth.actor,
        auth_method=auth.auth_method,
        action="ocr.process_batch",
        resource_type="ocr_batch",
        resource_id=batch_id,
        ip_address=auth.ip_address,
        details={
            "total": len(files),
            "completed": completed,
            "failed": failed,
            "doc_type": doc_type,
        },
    )
    return {"batch": batch_info, "items": results_summary}


@app.get("/api/batches")
def api_list_batches(
    limit: int = Query(30, ge=1, le=200),
    _auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    return {"items": list_batches(limit=limit)}


@app.get("/api/batches/{batch_id}")
def api_get_batch(
    batch_id: str, _auth: AuthContext = Depends(get_current_auth)
) -> Dict[str, Any]:
    batch = get_batch_with_documents(batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch tidak ditemukan.")
    return batch


@app.get("/api/batches/{batch_id}/export/{fmt}")
def api_export_batch(
    batch_id: str,
    fmt: str,
    auth: AuthContext = Depends(get_current_auth),
) -> Response:
    batch = get_batch_with_documents(batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch tidak ditemukan.")

    fmt_low = fmt.lower().strip(".")
    safe_name = f"batch_{batch_id[:8]}"

    write_audit_log(
        actor=auth.actor,
        auth_method=auth.auth_method,
        action=f"batch.export_{fmt_low}",
        resource_type="ocr_batch",
        resource_id=batch_id,
        ip_address=auth.ip_address,
    )

    if fmt_low == "xlsx":
        data = export_batch_to_xlsx(batch)
        return Response(
            content=data,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}.xlsx"'},
        )
    if fmt_low == "json":
        data = export_to_json(batch)
        return Response(
            content=data,
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}.json"'},
        )
    raise HTTPException(status_code=400, detail="Format export batch: xlsx atau json.")


# ---------------------------------------------------------------------------
# History & Manual Edit (PostgreSQL)
# ---------------------------------------------------------------------------


@app.get("/api/history")
def api_list_history(
    q: str = Query("", description="Kata kunci pencarian nama file atau isi teks"),
    doc_type: str = Query("", description="Filter jenis dokumen"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    return list_documents(q=q, doc_type=doc_type, limit=limit, offset=offset)


@app.get("/api/history/{doc_id}")
def api_get_history_detail(
    doc_id: str, _auth: AuthContext = Depends(get_current_auth)
) -> Dict[str, Any]:
    doc = get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan.")
    doc["has_preview"] = (PREVIEWS_DIR / f"{doc_id}.jpg").is_file()
    return doc


@app.get("/api/history/{doc_id}/preview")
def api_get_history_preview(
    doc_id: str, _auth: AuthContext = Depends(get_current_auth)
) -> Response:
    preview_path = PREVIEWS_DIR / f"{doc_id}.jpg"
    if not preview_path.is_file():
        raise HTTPException(status_code=404, detail="Preview gambar tidak tersedia untuk dokumen ini.")
    return Response(content=preview_path.read_bytes(), media_type="image/jpeg")


@app.put("/api/history/{doc_id}")
def api_update_history(
    doc_id: str,
    payload: UpdateDocumentRequest,
    auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    enforce_permission(auth, "can_edit_result", "Edit Hasil & Simpan Koreksi")
    doc_before = get_document(doc_id)
    if not doc_before:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan.")

    old_doc_type = (doc_before.get("doc_type") or "general").strip().lower()
    req_doc_type = (payload.doc_type or "").strip().lower() or None
    reclassified = bool(req_doc_type and req_doc_type != old_doc_type)

    effective_doc_type = req_doc_type if reclassified else old_doc_type
    effective_full_text = payload.full_text if payload.full_text is not None else doc_before.get("full_text", "")
    effective_structured = payload.structured_data
    classification_learning = None
    captured_rules: List[Dict[str, Any]] = []
    layout_learning = None
    v_status = None
    v_issues: List[str] = []

    if reclassified:
        # Instant Re-Parse (<20ms) using already-extracted OCR blocks under the corrected doc_type!
        pages = doc_before.get("pages") or []
        all_blocks: List[Dict[str, Any]] = []
        merged_fields: Dict[str, Any] = {}
        merged_items: List[Dict[str, Any]] = []
        reparsed_first: Dict[str, Any] = {}

        for p_idx, pg in enumerate(pages):
            p_blocks = pg.get("blocks") or []
            p_struct = parse_document(effective_doc_type, p_blocks)
            if p_idx == 0:
                reparsed_first = dict(p_struct)
            for fk, fv in (p_struct.get("fields") or {}).items():
                if fv is not None and str(fv).strip():
                    if fk in ("subtotal", "tax", "total", "discount", "pph", "materai", "terbilang", "bank_account") or not str(merged_fields.get(fk) or "").strip():
                        merged_fields[fk] = fv
            if p_struct.get("line_items"):
                merged_items.extend(p_struct["line_items"])
            all_blocks.extend(p_blocks)

        if not reparsed_first:
            reparsed_first = parse_document(effective_doc_type, all_blocks)
            merged_fields = dict(reparsed_first.get("fields") or {})

        if merged_fields:
            reparsed_first["fields"] = merged_fields
        if merged_items:
            reparsed_first["line_items"] = merged_items
        if effective_doc_type == "invoice" and isinstance(reparsed_first.get("fields"), dict):
            reparsed_first["math_check"] = _reconcile_invoice_math(
                reparsed_first["fields"], _MONEY_RE.findall(effective_full_text or "")
            )

        effective_full_text, reparsed_first, _ = apply_approved_learning(
            effective_doc_type, effective_full_text, reparsed_first
        )
        reparsed_first, v_status, v_issues = apply_class_schema_and_validate(
            effective_doc_type,
            reparsed_first,
            float(doc_before.get("avg_confidence") or 0.9),
            full_text=effective_full_text,
        )
        effective_structured = reparsed_first

        # Learn the document's issuer/header keyword into the target class's auto_keywords!
        classification_learning = learn_classification_from_reclassify(
            target_doc_type=effective_doc_type,
            full_text=effective_full_text,
            fields=reparsed_first.get("fields") if isinstance(reparsed_first, dict) else None,
        )
    else:
        captured_rules = capture_corrections_from_edit(
            doc_before=doc_before,
            new_full_text=payload.full_text,
            new_structured=payload.structured_data,
            actor=auth.actor,
        )
        layout_learning = learn_layout_from_edit(
            doc_before=doc_before,
            new_structured=payload.structured_data,
            actor=auth.actor,
            zonal_overrides=payload.zonal_overrides,
        )

    updated = update_document(
        doc_id=doc_id,
        full_text=effective_full_text,
        structured_data=effective_structured,
        edited_by=auth.actor,
        doc_type=effective_doc_type,
    )
    trigger_auto_retrain_async(reason="user_correction")
    write_audit_log(
        actor=auth.actor,
        auth_method=auth.auth_method,
        action="history.reclassify" if reclassified else "history.edit",
        resource_type="ocr_document",
        resource_id=doc_id,
        ip_address=auth.ip_address,
        details={
            "old_doc_type": old_doc_type,
            "new_doc_type": effective_doc_type,
            "reclassified": reclassified,
            "classification_learning": classification_learning,
            "captured_learning_rules": len(captured_rules),
            "auto_layout_learned_fields": (layout_learning or {}).get("learned_fields", []),
            "auto_layout_template": (layout_learning or {}).get("template_name"),
        },
    )
    return {
        **updated,
        "reclassified": reclassified,
        "classification_learning": classification_learning,
        "verification_status": v_status or (updated.get("verification_status") if updated else None),
        "validation_issues": v_issues,
        "captured_learning_count": len(captured_rules),
        "layout_learning": layout_learning,
    }


class BulkDeleteRequest(BaseModel):
    ids: List[str]


@app.post("/api/history/bulk-delete")
def api_bulk_delete_history(
    body: BulkDeleteRequest, auth: AuthContext = Depends(get_current_auth)
) -> Dict[str, Any]:
    deleted_ids: List[str] = []
    for raw_id in body.ids:
        doc_id = str(raw_id or "").strip()
        if not doc_id:
            continue
        if delete_document(doc_id):
            delete_preview_file(doc_id)
            deleted_ids.append(doc_id)
    write_audit_log(
        actor=auth.actor,
        auth_method=auth.auth_method,
        action="history.bulk_delete",
        resource_type="ocr_document",
        resource_id=f"{len(deleted_ids)} docs",
        details={"deleted_count": len(deleted_ids), "ids_sample": deleted_ids[:20]},
        ip_address=auth.ip_address,
    )
    return {
        "status": "deleted",
        "deleted_count": len(deleted_ids),
        "deleted_ids": deleted_ids,
    }


@app.delete("/api/history/{doc_id}")
def api_delete_history(
    doc_id: str, auth: AuthContext = Depends(get_current_auth)
) -> Dict[str, Any]:
    ok = delete_document(doc_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan.")
    delete_preview_file(doc_id)
    write_audit_log(
        actor=auth.actor,
        auth_method=auth.auth_method,
        action="history.delete",
        resource_type="ocr_document",
        resource_id=doc_id,
        ip_address=auth.ip_address,
    )
    return {"status": "deleted", "id": doc_id}


@app.post("/api/history/bulk-export-xlsx")
def api_bulk_export_history_xlsx(
    body: BulkDeleteRequest, auth: AuthContext = Depends(get_current_auth)
) -> Response:
    """Export multiple selected documents into a consolidated ERP/Finance-ready Excel (.xlsx)."""
    enforce_permission(auth, "can_export", "Bulk Export Rekap Excel")
    docs: List[Dict[str, Any]] = []
    for raw_id in body.ids:
        doc_id = str(raw_id or "").strip()
        if not doc_id:
            continue
        d = get_document(doc_id)
        if d:
            docs.append(d)
    if not docs:
        raise HTTPException(status_code=404, detail="Tidak ada dokumen yang ditemukan untuk diekspor.")
    data = export_documents_rekap_xlsx(docs)
    write_audit_log(
        actor=auth.actor,
        auth_method=auth.auth_method,
        action="history.bulk_export_xlsx",
        resource_type="ocr_document",
        resource_id=f"{len(docs)} docs",
        ip_address=auth.ip_address,
        details={"exported_count": len(docs)},
    )
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="Rekap_OCR_{stamp}.xlsx"'},
    )


@app.get("/api/history/{doc_id}/export/{fmt}")
def api_export_history_doc(
    doc_id: str,
    fmt: str,
    auth: AuthContext = Depends(get_current_auth),
) -> Response:
    doc = get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan.")

    export_obj = {
        "filename": doc["filename"],
        "doc_type": doc["doc_type"],
        "engine": doc["engine"],
        "total_pages": doc["total_pages"],
        "processed_pages": doc["processed_pages"],
        "avg_confidence": doc["avg_confidence"],
        "full_text": doc["full_text"],
        "structured_data": doc["structured_data"],
        "pages": doc["pages"],
    }
    write_audit_log(
        actor=auth.actor,
        auth_method=auth.auth_method,
        action=f"history.export_{fmt.lower()}",
        resource_type="ocr_document",
        resource_id=doc_id,
        ip_address=auth.ip_address,
    )
    return _build_export_response(fmt, export_obj, doc_id=doc_id)


# ---------------------------------------------------------------------------
# Direct Export & Audit Logs
# ---------------------------------------------------------------------------


def _build_export_response(
    fmt: str, payload: Dict[str, Any], doc_id: Optional[str] = None
) -> Response:
    fmt_low = fmt.lower().strip(".")
    raw_base = Path(str(payload.get("filename", "ocr-result"))).stem

    # Apply dynamic export rules from explicit payload override or matching CMS Workflow
    exp_cfg = payload.get("_export_config") if isinstance(payload.get("_export_config"), dict) else {}
    wf_def = {}
    try:
        wf_def = resolve_workflow_for_doc_type(str(payload.get("doc_type") or "general"))
    except Exception:
        wf_def = {}

    selected_fields = exp_cfg.get("fields")
    if selected_fields is None:
        selected_fields = wf_def.get("export_fields") or []
    filename_pattern = exp_cfg.get("filename_pattern")
    if filename_pattern is None:
        filename_pattern = wf_def.get("export_filename_pattern") or ""

    filtered_payload = filter_result_fields(payload, selected_fields)
    base_name = render_dynamic_filename(filename_pattern, payload, raw_base)

    if fmt_low == "txt":
        data = export_to_txt(filtered_payload)
        return Response(
            content=data,
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{base_name}.txt"'},
        )
    if fmt_low == "csv":
        data = export_to_csv(filtered_payload, selected_fields=selected_fields)
        return Response(
            content=data,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{base_name}.csv"'},
        )
    if fmt_low == "json":
        data = export_to_json(filtered_payload)
        return Response(
            content=data,
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{base_name}.json"'},
        )
    if fmt_low == "xlsx":
        data = export_to_xlsx(filtered_payload)
        return Response(
            content=data,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{base_name}.xlsx"'},
        )
    if fmt_low == "pdf":
        fallback_bytes = None
        target_id = doc_id or payload.get("document_id")
        if target_id:
            prev_path = PREVIEWS_DIR / f"{target_id}.jpg"
            if prev_path.is_file():
                try:
                    fallback_bytes = prev_path.read_bytes()
                except OSError:
                    pass
        data = export_to_searchable_pdf(filtered_payload, preview_fallback_bytes=fallback_bytes)
        return Response(
            content=data,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{base_name}_searchable.pdf"'},
        )
    raise HTTPException(
        status_code=400,
        detail="Format export tidak didukung. Pilih: txt, csv, json, xlsx, atau pdf.",
    )


class WorkflowValidateRequest(BaseModel):
    doc_type: str = "general"
    fields: Dict[str, Any] = {}
    avg_confidence: float = 1.0
    math_check: Optional[Dict[str, Any]] = None
    document_id: Optional[str] = None


class WorkflowFinalizeRequest(BaseModel):
    action: str = "finalize"  # "finalize" | "submit_approval"
    doc_type: Optional[str] = None
    full_text: str = ""
    structured_data: Optional[Dict[str, Any]] = None


class WorkflowStepItem(BaseModel):
    key: str = ""
    label: str
    type: str = "validate"
    role: str = "operator"
    required: bool = True


class WorkflowUpsertRequest(BaseModel):
    name: str
    description: str = ""
    doc_types: List[str] = ["*"]
    priority: int = 10
    is_active: bool = True
    require_validation_pass: bool = True
    require_admin_approval: bool = False
    auto_approve_threshold: float = 0.88
    lock_export_until_done: bool = True
    auto_export_formats: List[str] = ["txt", "json", "xlsx", "pdf", "csv"]
    export_fields: List[str] = []
    export_filename_pattern: str = ""
    steps: List[WorkflowStepItem] = []


@app.get("/api/admin/workflows")
def api_list_workflows(_admin: AuthContext = Depends(require_admin)) -> Dict[str, Any]:
    return {"items": list_workflows(active_only=False)}


@app.post("/api/admin/workflows")
def api_create_workflow(
    body: WorkflowUpsertRequest, admin: AuthContext = Depends(require_admin)
) -> Dict[str, Any]:
    enforce_permission(admin, "can_manage_settings", "Buat Workflow Dinamis")
    row = save_workflow(body.model_dump(), actor=admin.actor)
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="workflow.create",
        resource_type="document_workflow",
        resource_id=str(row["id"]),
        ip_address=admin.ip_address,
        details={"name": row["name"], "doc_types": row["doc_types"]},
    )
    return row


@app.put("/api/admin/workflows/{wf_id}")
def api_update_workflow(
    wf_id: int, body: WorkflowUpsertRequest, admin: AuthContext = Depends(require_admin)
) -> Dict[str, Any]:
    enforce_permission(admin, "can_manage_settings", "Ubah Workflow Dinamis")
    if not get_workflow(wf_id):
        raise HTTPException(status_code=404, detail="Workflow tidak ditemukan.")
    row = save_workflow(body.model_dump(), actor=admin.actor, wf_id=wf_id)
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="workflow.update",
        resource_type="document_workflow",
        resource_id=str(wf_id),
        ip_address=admin.ip_address,
        details={"name": row["name"], "doc_types": row["doc_types"]},
    )
    return row


@app.delete("/api/admin/workflows/{wf_id}")
def api_delete_workflow(
    wf_id: int, admin: AuthContext = Depends(require_admin)
) -> Dict[str, Any]:
    enforce_permission(admin, "can_manage_settings", "Hapus Workflow Dinamis")
    if not delete_workflow(wf_id):
        raise HTTPException(status_code=404, detail="Workflow tidak ditemukan.")
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="workflow.delete",
        resource_type="document_workflow",
        resource_id=str(wf_id),
        ip_address=admin.ip_address,
    )
    return {"status": "deleted", "id": wf_id}


def _compute_dynamic_step_states(
    wf_def: Dict[str, Any],
    val: Dict[str, Any],
    doc_status: str,
    can_export: bool,
) -> List[Dict[str, Any]]:
    is_approved = doc_status == "approved"
    is_pending = doc_status == "needs_review"
    out = []
    for st in (wf_def.get("steps") or []):
        stype = str(st.get("type") or "custom").lower()
        if stype == "ocr":
            state = "done"
        elif stype == "validate":
            state = "done" if val["valid"] else "warn"
        elif stype == "approval":
            if is_approved:
                state = "done"
            elif wf_def.get("require_admin_approval") or (is_pending and not val["valid"]):
                state = "warn"
            else:
                state = "active" if val["valid"] else "idle"
        elif stype == "export":
            state = "done" if can_export else "idle"
        else:
            state = "done" if is_approved else ("active" if val["valid"] else "idle")
        out.append({**st, "state": state})
    return out


@app.post("/api/workflow/validate")
def api_workflow_validate(
    body: WorkflowValidateRequest, auth: AuthContext = Depends(get_current_auth)
) -> Dict[str, Any]:
    """Validate edited document metadata dynamically against matching CMS Workflow + Class schema."""
    val = evaluate_workflow_validation(
        doc_type=body.doc_type,
        fields=body.fields or {},
        avg_confidence=body.avg_confidence,
        math_check=body.math_check,
    )
    wf_def = resolve_workflow_for_doc_type(body.doc_type)
    settings = get_system_settings()
    global_strict = bool(settings.get("workflow_strict_export", True))
    lock_export = global_strict and bool(wf_def.get("lock_export_until_done", True))

    doc_status = "needs_review"
    if body.document_id:
        doc = get_document(body.document_id)
        if doc:
            doc_status = str(doc.get("verification_status") or "needs_review")

    is_approved = doc_status == "approved"
    req_admin = bool(wf_def.get("require_admin_approval", False))
    can_export = (not lock_export) or is_approved
    stage = (
        "ready_export"
        if can_export
        else ("pending_approval" if (req_admin or (doc_status == "needs_review" and not val["valid"])) else "validation")
    )
    steps_with_state = _compute_dynamic_step_states(wf_def, val, doc_status, can_export)
    return {
        **val,
        "verification_status": doc_status,
        "strict_gate": lock_export,
        "require_admin_approval": req_admin,
        "can_export": can_export,
        "workflow_stage": stage,
        "workflow": {
            "id": wf_def.get("id"),
            "name": wf_def.get("name"),
            "description": wf_def.get("description", ""),
            "doc_types": wf_def.get("doc_types", ["*"]),
            "require_validation_pass": bool(wf_def.get("require_validation_pass", True)),
            "require_admin_approval": req_admin,
            "lock_export_until_done": lock_export,
            "auto_export_formats": wf_def.get("auto_export_formats", ["txt", "json", "xlsx", "pdf", "csv"]),
            "export_fields": wf_def.get("export_fields") or [],
            "export_filename_pattern": wf_def.get("export_filename_pattern") or "",
            "steps": steps_with_state,
        },
    }


@app.post("/api/workflow/{doc_id}/finalize")
def api_workflow_finalize(
    doc_id: str,
    body: WorkflowFinalizeRequest,
    auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    """Finalize & unlock export (respecting dynamic CMS Workflow rules) or submit to Admin Approval."""
    existing = get_document(doc_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan.")

    eff_type = (body.doc_type or existing.get("doc_type") or "general").strip().lower()
    wf_def = resolve_workflow_for_doc_type(eff_type)
    sd = body.structured_data if body.structured_data is not None else (existing.get("structured_data") or {})
    fields = (sd.get("fields") or {}) if isinstance(sd, dict) else {}
    math_check = sd.get("math_check") if isinstance(sd, dict) else None

    val = evaluate_workflow_validation(
        doc_type=eff_type,
        fields=fields,
        avg_confidence=float(existing.get("avg_confidence") or 1.0),
        math_check=math_check,
    )

    if body.full_text or body.structured_data is not None:
        update_document(
            doc_id=doc_id,
            full_text=body.full_text or existing.get("full_text") or "",
            structured_data=sd,
            editor=auth.actor,
            doc_type=eff_type,
        )

    action = (body.action or "finalize").strip().lower()
    req_admin = bool(wf_def.get("require_admin_approval", False))
    if action == "submit_approval" or (req_admin and auth.role != "admin"):
        set_document_verification(doc_id, status="needs_review", verified_by=auth.actor)
        write_audit_log(
            actor=auth.actor,
            auth_method=auth.auth_method,
            action="workflow.submit_approval",
            resource_type="ocr_document",
            resource_id=doc_id,
            ip_address=auth.ip_address,
            details={"workflow": wf_def.get("name"), "issues": val["issues"]},
        )
        return {
            "status": "submitted_for_approval",
            "verification_status": "needs_review",
            "can_export": False,
            "workflow_stage": "pending_approval",
            "workflow_name": wf_def.get("name"),
            "validation": val,
        }

    if bool(wf_def.get("require_validation_pass", True)) and not val["valid"] and auth.role != "admin":
        raise HTTPException(
            status_code=400,
            detail=f"Workflow '{wf_def.get('name')}' mensyaratkan seluruh validasi wajib lolos ({val['blocking_count']} belum lolos).",
        )

    set_document_verification(doc_id, status="approved", verified_by=auth.actor)
    trigger_auto_retrain_async(reason="workflow_finalize")
    write_audit_log(
        actor=auth.actor,
        auth_method=auth.auth_method,
        action="workflow.finalize",
        resource_type="ocr_document",
        resource_id=doc_id,
        ip_address=auth.ip_address,
        details={"workflow": wf_def.get("name"), "doc_type": eff_type, "passed": val["passed_count"], "total": val["total_checks"]},
    )
    dispatch_webhooks(
        "document.verified",
        eff_type,
        {"document_id": doc_id, "filename": existing.get("filename"), "workflow": wf_def.get("name"), "verified_by": auth.actor},
    )
    return {
        "status": "finalized",
        "verification_status": "approved",
        "can_export": True,
        "workflow_stage": "ready_export",
        "workflow_name": wf_def.get("name"),
        "validation": val,
    }


@app.post("/api/export/{fmt}")
def export_result(
    fmt: str,
    payload: Dict[str, Any],
    auth: AuthContext = Depends(get_current_auth),
) -> Response:
    enforce_permission(auth, "can_export", "Export Dokumen")
    return _build_export_response(fmt, payload)


@app.get("/api/audit-logs")
def api_audit_logs(
    limit: int = Query(100, ge=1, le=500),
    _admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    return {"items": list_audit_logs(limit=limit)}


# ---------------------------------------------------------------------------
# Admin CMS Dashboard & User Management APIs
# ---------------------------------------------------------------------------


@app.get("/api/admin/dashboard")
def api_admin_dashboard(
    days: int = Query(14, ge=7, le=90),
    _admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    stats = get_dashboard_stats(days=days)
    stats["ml_status"] = get_ml_classifier_status()
    return stats


@app.get("/api/admin/users")
def api_admin_list_users(
    _admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    return {"items": list_users()}


@app.post("/api/admin/users")
def api_admin_create_user(
    payload: CreateUserRequest,
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    if not payload.username.strip() or len(payload.password) < 6:
        raise HTTPException(
            status_code=400, detail="Username wajib diisi dan password minimal 6 karakter."
        )
    try:
        user = create_user(
            username=payload.username,
            full_name=payload.full_name,
            password=payload.password,
            role=payload.role,
            permissions=payload.permissions,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Gagal membuat user: {exc}") from exc

    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="user.create",
        resource_type="user",
        resource_id=str(user["id"]),
        ip_address=admin.ip_address,
        details={"username": user["username"], "role": user["role"]},
    )
    return user


@app.patch("/api/admin/users/{user_id}")
def api_admin_update_user(
    user_id: int,
    payload: UpdateUserRequest,
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    updated = update_user_account(
        user_id=user_id,
        full_name=payload.full_name,
        role=payload.role,
        is_active=payload.is_active,
        new_password=payload.new_password,
        permissions=payload.permissions,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="User tidak ditemukan.")
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="user.update",
        resource_type="user",
        resource_id=str(user_id),
        ip_address=admin.ip_address,
    )
    return updated


@app.delete("/api/admin/users/{user_id}")
def api_admin_delete_user(
    user_id: int,
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    users = list_users()
    target = next((u for u in users if u["id"] == user_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="User tidak ditemukan.")
    if target["username"] == admin.actor:
        raise HTTPException(status_code=400, detail="Tidak dapat menghapus akun sendiri.")
    delete_user_account(user_id)
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="user.delete",
        resource_type="user",
        resource_id=str(user_id),
        ip_address=admin.ip_address,
        details={"username": target["username"]},
    )
    return {"status": "deleted", "id": user_id}


@app.get("/api/admin/settings")
def api_admin_get_settings(
    _admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    return get_system_settings()


@app.put("/api/admin/settings")
def api_admin_update_settings(
    payload: UpdateSystemSettingsRequest,
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    enforce_permission(admin, "can_manage_settings", "Ubah Pengaturan Sistem")
    updates: Dict[str, Any] = {}
    if payload.max_file_size_mb is not None:
        if not (1 <= payload.max_file_size_mb <= 500):
            raise HTTPException(status_code=400, detail="Ukuran file harus antara 1 sampai 500 MB.")
        updates["max_file_size_mb"] = payload.max_file_size_mb
    if payload.max_pdf_pages is not None:
        if not (1 <= payload.max_pdf_pages <= 500):
            raise HTTPException(status_code=400, detail="Maksimal halaman PDF harus antara 1 sampai 500.")
        updates["max_pdf_pages"] = payload.max_pdf_pages
    if payload.pdf_render_dpi is not None:
        if not (100 <= payload.pdf_render_dpi <= 300):
            raise HTTPException(status_code=400, detail="Resolusi DPI harus antara 100 sampai 300.")
        updates["pdf_render_dpi"] = payload.pdf_render_dpi
    if payload.default_ocr_engine is not None:
        eng = payload.default_ocr_engine.strip().lower()
        if eng not in ("paddleocr", "tesseract", "hybrid"):
            raise HTTPException(status_code=400, detail="Engine default tidak valid.")
        updates["default_ocr_engine"] = eng
    if payload.allowed_extensions is not None:
        clean_exts = [e.strip().lower() for e in payload.allowed_extensions if e.strip().startswith(".")]
        if not clean_exts:
            raise HTTPException(status_code=400, detail="Minimal 1 format file harus dipilih.")
        updates["allowed_extensions"] = clean_exts
    if payload.retention_enabled is not None:
        updates["retention_enabled"] = "true" if payload.retention_enabled else "false"
    if payload.retention_doc_days is not None:
        if not (0 <= payload.retention_doc_days <= 3650):
            raise HTTPException(status_code=400, detail="Retensi dokumen harus 0 sampai 3650 hari (0 = simpan selamanya).")
        updates["retention_doc_days"] = payload.retention_doc_days
    if payload.retention_preview_days is not None:
        if not (0 <= payload.retention_preview_days <= 3650):
            raise HTTPException(status_code=400, detail="Retensi preview harus 0 sampai 3650 hari (0 = simpan selamanya).")
        updates["retention_preview_days"] = payload.retention_preview_days
    if payload.retention_audit_days is not None:
        if not (0 <= payload.retention_audit_days <= 3650):
            raise HTTPException(status_code=400, detail="Retensi audit log harus 0 sampai 3650 hari (0 = simpan selamanya).")
        updates["retention_audit_days"] = payload.retention_audit_days
    if payload.retention_cleanup_interval_hours is not None:
        if not (1 <= payload.retention_cleanup_interval_hours <= 168):
            raise HTTPException(status_code=400, detail="Interval auto-cleanup harus 1 sampai 168 jam.")
        updates["retention_cleanup_interval_hours"] = payload.retention_cleanup_interval_hours
    if payload.retention_hotfolder_days is not None:
        if not (0 <= payload.retention_hotfolder_days <= 365):
            raise HTTPException(status_code=400, detail="Retensi Hot Folder harus 0 sampai 365 hari.")
        updates["retention_hotfolder_days"] = payload.retention_hotfolder_days
    if payload.retention_max_storage_mb is not None:
        if not (0 <= payload.retention_max_storage_mb <= 102400):
            raise HTTPException(status_code=400, detail="Batas kuota storage harus 0 sampai 102400 MB (0 = tanpa batas).")
        updates["retention_max_storage_mb"] = payload.retention_max_storage_mb
    if payload.retention_max_db_documents is not None:
        if not (0 <= payload.retention_max_db_documents <= 500000):
            raise HTTPException(status_code=400, detail="Batas maksimal dokumen DB harus 0 sampai 500000 (0 = tanpa batas).")
        updates["retention_max_db_documents"] = payload.retention_max_db_documents
    if payload.hotfolder_enabled is not None:
        updates["hotfolder_enabled"] = "true" if payload.hotfolder_enabled else "false"
    if payload.hotfolder_inbox_dir is not None:
        updates["hotfolder_inbox_dir"] = payload.hotfolder_inbox_dir.strip()
    if payload.hotfolder_output_dir is not None:
        updates["hotfolder_output_dir"] = payload.hotfolder_output_dir.strip()
    if payload.hotfolder_poll_seconds is not None:
        if not (5 <= payload.hotfolder_poll_seconds <= 3600):
            raise HTTPException(status_code=400, detail="Interval scan Hot Folder harus 5 sampai 3600 detik.")
        updates["hotfolder_poll_seconds"] = payload.hotfolder_poll_seconds
    if payload.hotfolder_export_formats is not None:
        updates["hotfolder_export_formats"] = payload.hotfolder_export_formats.strip() or "json,xlsx,pdf"
    if payload.workflow_strict_export is not None:
        updates["workflow_strict_export"] = "true" if payload.workflow_strict_export else "false"
    if payload.llm_fallback_enabled is not None:
        updates["llm_fallback_enabled"] = "true" if payload.llm_fallback_enabled else "false"
    if payload.llm_endpoint_url is not None:
        ok_loc, loc_msg = is_local_or_private_url(payload.llm_endpoint_url)
        if not ok_loc:
            raise HTTPException(status_code=400, detail=loc_msg)
        updates["llm_endpoint_url"] = payload.llm_endpoint_url.strip()
    if payload.llm_model_name is not None:
        updates["llm_model_name"] = payload.llm_model_name.strip() or "qwen2.5:3b"
    if payload.llm_trigger_mode is not None:
        tm = payload.llm_trigger_mode.strip().lower()
        if tm not in ("fallback", "always"):
            raise HTTPException(status_code=400, detail="Mode trigger LLM harus 'fallback' atau 'always'.")
        updates["llm_trigger_mode"] = tm
    if payload.llm_timeout_seconds is not None:
        if not (5 <= payload.llm_timeout_seconds <= 120):
            raise HTTPException(status_code=400, detail="Timeout Local LLM harus 5 sampai 120 detik.")
        updates["llm_timeout_seconds"] = payload.llm_timeout_seconds

    saved = save_system_settings(updates, updated_by=admin.actor)
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="settings.update",
        resource_type="system_settings",
        ip_address=admin.ip_address,
        details=updates,
    )
    return saved


@app.post("/api/admin/llm/test")
def api_admin_test_local_llm(
    payload: TestLocalLlmRequest,
    _admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    """Ping local/LAN Ollama or llama.cpp server (strictly offline/private network only)."""
    return test_local_llm_connection(payload.endpoint_url)


@app.get("/api/admin/storage")
def api_admin_storage_usage(
    _admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    return {
        "storage": get_storage_usage(),
        "settings": get_system_settings(),
    }


@app.post("/api/admin/retention/cleanup")
def api_admin_run_retention(
    dry_run: bool = Query(False),
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    enforce_permission(admin, "can_manage_settings", "Jalankan Pembersihan Retensi Storage")
    return run_retention_cleanup(
        actor=admin.actor,
        auth_method=admin.auth_method,
        ip_address=admin.ip_address,
        dry_run=dry_run,
    )


@app.get("/api/admin/hotfolder/status")
def api_admin_hotfolder_status(
    _admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    return get_hotfolder_status()


@app.post("/api/admin/hotfolder/scan-now")
def api_admin_hotfolder_scan_now(
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    enforce_permission(admin, "can_ocr", "Scan Hot Folder Sekarang")
    res = scan_hotfolder_once(_process_hotfolder_file, actor=admin.actor, max_files_per_cycle=20)
    return {"scan": res, "status": get_hotfolder_status()}


# ---------------------------------------------------------------------------
# Document Classes & Metadata Schema API
# ---------------------------------------------------------------------------


@app.get("/api/classes")
def api_list_classes(
    active_only: bool = Query(True),
    _auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    return {"items": list_document_classes(active_only=active_only)}


@app.post("/api/admin/classes")
def api_upsert_class(
    payload: UpsertDocumentClassRequest,
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    if not payload.code.strip() or not payload.name.strip():
        raise HTTPException(status_code=400, detail="Kode dan nama class wajib diisi.")
    row = upsert_document_class(
        code=payload.code,
        name=payload.name,
        icon=payload.icon,
        description=payload.description,
        auto_keywords=payload.auto_keywords,
        metadata_schema=[f.model_dump() for f in payload.metadata_schema],
        retention_days=payload.retention_days,
        min_confidence=payload.min_confidence,
        is_active=payload.is_active,
    )
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="class.upsert",
        resource_type="document_class",
        resource_id=row["code"],
        ip_address=admin.ip_address,
        details={"name": row["name"], "fields": len(payload.metadata_schema)},
    )
    return row


@app.delete("/api/admin/classes/{class_id}")
def api_delete_class(
    class_id: int, admin: AuthContext = Depends(require_admin)
) -> Dict[str, Any]:
    ok = delete_document_class(class_id)
    if not ok:
        raise HTTPException(status_code=400, detail="Class sistem bawaan tidak dapat dihapus atau tidak ditemukan.")
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="class.delete",
        resource_type="document_class",
        resource_id=str(class_id),
        ip_address=admin.ip_address,
    )
    return {"status": "deleted", "id": class_id}


# ---------------------------------------------------------------------------
# Verification Queue (Human-in-the-Loop Approval)
# ---------------------------------------------------------------------------


@app.get("/api/admin/verification")
def api_list_verification(
    status: str = Query("needs_review"),
    _admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    return {"items": list_verification_queue(status=status)}


@app.post("/api/admin/verification/{doc_id}/approve")
def api_approve_verification(
    doc_id: str, admin: AuthContext = Depends(require_admin)
) -> Dict[str, Any]:
    doc = set_document_verification(doc_id, status="approved", verified_by=admin.actor)
    if not doc:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan.")
    trigger_auto_retrain_async(reason="verification_approve")
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="verification.approve",
        resource_type="ocr_document",
        resource_id=doc_id,
        ip_address=admin.ip_address,
    )
    dispatch_webhooks(
        "document.verified",
        doc.get("doc_type", "general"),
        {
            "document_id": doc_id,
            "filename": doc["filename"],
            "doc_type": doc["doc_type"],
            "verified_by": admin.actor,
            "structured": doc.get("structured_data") or {},
            "full_text": doc.get("full_text") or "",
        },
    )
    return doc


@app.post("/api/admin/verification/{doc_id}/reject")
def api_reject_verification(
    doc_id: str, admin: AuthContext = Depends(require_admin)
) -> Dict[str, Any]:
    doc = set_document_verification(doc_id, status="rejected", verified_by=admin.actor)
    if not doc:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan.")
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="verification.reject",
        resource_type="ocr_document",
        resource_id=doc_id,
        ip_address=admin.ip_address,
    )
    return doc


# ---------------------------------------------------------------------------
# Custom Vocabulary / Dictionary Manager
# ---------------------------------------------------------------------------


@app.get("/api/admin/vocabulary")
def api_list_vocabulary(
    _admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    return {"items": list_vocabulary()}


@app.post("/api/admin/vocabulary")
def api_add_vocabulary(
    payload: AddVocabularyRequest, admin: AuthContext = Depends(require_admin)
) -> Dict[str, Any]:
    count = add_vocabulary_words(payload.words, category=payload.category, created_by=admin.actor)
    invalidate_vocab_cache()
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="vocabulary.add",
        resource_type="custom_vocabulary",
        ip_address=admin.ip_address,
        details={"count": count, "category": payload.category},
    )
    return {"added": count}


@app.delete("/api/admin/vocabulary/{word_id}")
def api_delete_vocabulary(
    word_id: int, admin: AuthContext = Depends(require_admin)
) -> Dict[str, Any]:
    ok = delete_vocabulary_word(word_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Kata tidak ditemukan.")
    invalidate_vocab_cache()
    return {"status": "deleted", "id": word_id}


# ---------------------------------------------------------------------------
# Webhooks Manager
# ---------------------------------------------------------------------------


@app.get("/api/admin/webhooks")
def api_list_webhooks(_admin: AuthContext = Depends(require_admin)) -> Dict[str, Any]:
    return {"items": list_webhooks(active_only=False)}


@app.post("/api/admin/webhooks")
def api_create_webhook(
    payload: CreateWebhookRequest, admin: AuthContext = Depends(require_admin)
) -> Dict[str, Any]:
    if not payload.name.strip() or not payload.target_url.strip().startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="Nama dan URL (http/https) webhook wajib diisi.")
    wh = create_webhook(
        name=payload.name,
        target_url=payload.target_url,
        secret_header=payload.secret_header,
        events=payload.events,
        doc_types=payload.doc_types,
        created_by=admin.actor,
    )
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="webhook.create",
        resource_type="webhook",
        resource_id=str(wh["id"]),
        ip_address=admin.ip_address,
        details={"name": wh["name"], "url": wh["target_url"]},
    )
    return wh


@app.patch("/api/admin/webhooks/{wh_id}")
def api_update_webhook(
    wh_id: int, payload: UpdateWebhookRequest, _admin: AuthContext = Depends(require_admin)
) -> Dict[str, Any]:
    wh = update_webhook_status(wh_id, is_active=payload.is_active)
    if not wh:
        raise HTTPException(status_code=404, detail="Webhook tidak ditemukan.")
    return wh


@app.post("/api/admin/webhooks/{wh_id}/test")
def api_test_webhook(
    wh_id: int, _admin: AuthContext = Depends(require_admin)
) -> Dict[str, Any]:
    try:
        return send_test_webhook(wh_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.delete("/api/admin/webhooks/{wh_id}")
def api_delete_webhook(
    wh_id: int, admin: AuthContext = Depends(require_admin)
) -> Dict[str, Any]:
    ok = delete_webhook(wh_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Webhook tidak ditemukan.")
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="webhook.delete",
        resource_type="webhook",
        resource_id=str(wh_id),
        ip_address=admin.ip_address,
    )
    return {"status": "deleted", "id": wh_id}


# ---------------------------------------------------------------------------
# Backup & Restore CMS Configuration Bundle (Air-Gapped Friendly)
# ---------------------------------------------------------------------------


@app.get("/api/admin/config/export")
def api_export_cms_config(admin: AuthContext = Depends(require_admin)) -> Response:
    bundle = export_cms_config_bundle()
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="config.export",
        resource_type="cms_config",
        ip_address=admin.ip_address,
    )
    return Response(
        content=export_to_json(bundle),
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="ocr_cms_config_backup.json"'},
    )


@app.post("/api/admin/config/import")
def api_import_cms_config(
    bundle: Dict[str, Any], admin: AuthContext = Depends(require_admin)
) -> Dict[str, Any]:
    enforce_permission(admin, "can_manage_settings", "Import Backup Konfigurasi CMS")
    counts = import_cms_config_bundle(bundle, actor=admin.actor)
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="config.import",
        resource_type="cms_config",
        ip_address=admin.ip_address,
        details=counts,
    )
    return {"status": "imported", "counts": counts}


# ---------------------------------------------------------------------------
# Learning Center API (Human-in-the-Loop Approval Workflow)
# ---------------------------------------------------------------------------


@app.get("/api/learning")
def api_list_learning(
    status: str = Query("all"),
    doc_type: str = Query("all"),
    _auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    return {"items": list_learned_corrections(status=status, doc_type=doc_type)}


@app.post("/api/learning")
def api_create_learning(
    payload: CreateLearningRuleRequest,
    auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    if not payload.raw_value.strip() or not payload.corrected_value.strip():
        raise HTTPException(status_code=400, detail="Nilai awal dan nilai koreksi wajib diisi.")
    status = "approved" if (payload.auto_approve and auth.role == "admin") else "pending"
    row = upsert_learned_correction(
        doc_type=payload.doc_type,
        field_name=payload.field_name,
        raw_value=payload.raw_value,
        corrected_value=payload.corrected_value,
        created_by=auth.actor,
        status=status,
        approved_by=auth.actor if status == "approved" else None,
    )
    write_audit_log(
        actor=auth.actor,
        auth_method=auth.auth_method,
        action="learning.create",
        resource_type="learned_correction",
        resource_id=str(row["id"]),
        ip_address=auth.ip_address,
        details={"status": status, "raw": payload.raw_value, "corrected": payload.corrected_value},
    )
    return row


@app.post("/api/learning/{rule_id}/approve")
def api_approve_learning(
    rule_id: int, admin: AuthContext = Depends(require_admin)
) -> Dict[str, Any]:
    row = set_learned_correction_status(rule_id, status="approved", reviewer=admin.actor)
    if not row:
        raise HTTPException(status_code=404, detail="Aturan learning tidak ditemukan.")
    trigger_auto_retrain_async(reason="learning_approve")
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="learning.approve",
        resource_type="learned_correction",
        resource_id=str(rule_id),
        ip_address=admin.ip_address,
    )
    return row


@app.post("/api/learning/{rule_id}/reject")
def api_reject_learning(
    rule_id: int, admin: AuthContext = Depends(require_admin)
) -> Dict[str, Any]:
    row = set_learned_correction_status(rule_id, status="rejected", reviewer=admin.actor)
    if not row:
        raise HTTPException(status_code=404, detail="Aturan learning tidak ditemukan.")
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="learning.reject",
        resource_type="learned_correction",
        resource_id=str(rule_id),
        ip_address=admin.ip_address,
    )
    return row


@app.delete("/api/learning/{rule_id}")
def api_delete_learning(
    rule_id: int, admin: AuthContext = Depends(require_admin)
) -> Dict[str, Any]:
    ok = delete_learned_correction(rule_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Aturan learning tidak ditemukan.")
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="learning.delete",
        resource_type="learned_correction",
        resource_id=str(rule_id),
        ip_address=admin.ip_address,
    )
    return {"status": "deleted", "id": rule_id}


# ---------------------------------------------------------------------------
# Visual Template Layout API
# ---------------------------------------------------------------------------


@app.get("/api/templates")
def api_list_templates(
    _auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    return {"items": list_document_templates(active_only=False)}


@app.post("/api/templates/render-sample")
async def api_render_template_sample(
    file: UploadFile = File(...),
    _auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    """Render page 1 of a PDF or image upload into a JPEG preview for the Template Layout canvas."""
    filename = file.filename or "sample"
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Format '{ext}' tidak didukung.")
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="File kosong.")
    try:
        if ext in ALLOWED_PDF_EXTENSIONS:
            imgs, _ = render_pdf_to_images(raw, dpi=PDF_RENDER_DPI, max_pages=1)
            img = imgs[0]
        else:
            img = load_image_from_bytes(raw)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Gagal merender contoh dokumen: {exc}") from exc

    return {
        "width": int(img.shape[1]),
        "height": int(img.shape[0]),
        "preview_base64": _encode_preview_jpeg(img, quality=88),
    }


@app.post("/api/templates/preview-crop")
async def api_preview_template_crop(
    file: UploadFile = File(...),
    x1: float = Form(...),
    y1: float = Form(...),
    x2: float = Form(...),
    y2: float = Form(...),
    field_type: str = Form("text"),
    _auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    """Run instant OCR on a single drawn ROI box so users can immediately verify their template."""
    filename = file.filename or "sample"
    ext = Path(filename).suffix.lower()
    raw = await file.read()
    if ext in ALLOWED_PDF_EXTENSIONS:
        imgs, _ = render_pdf_to_images(raw, dpi=PDF_RENDER_DPI, max_pages=1)
        img = imgs[0]
    else:
        img = load_image_from_bytes(raw)

    fake_tpl = {
        "id": "preview",
        "name": "preview",
        "fields_schema": [
            {"name": "preview_field", "x1": x1, "y1": y1, "x2": x2, "y2": y2, "field_type": field_type}
        ],
    }
    res = extract_with_template(img, fake_tpl, engine_key="paddleocr")
    val = (res.get("fields") or {}).get("preview_field") or ""
    return {"text": val}


@app.post("/api/templates")
def api_create_template(
    payload: CreateTemplateRequest,
    auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    if not payload.name.strip():
        raise HTTPException(status_code=400, detail="Nama template wajib diisi.")
    if not payload.fields_schema:
        raise HTTPException(status_code=400, detail="Minimal tandai 1 kotak field pada template.")
    try:
        tpl = create_document_template(
            name=payload.name,
            doc_type=payload.doc_type,
            match_keywords=payload.match_keywords,
            fields_schema=[f.model_dump() for f in payload.fields_schema],
            created_by=auth.actor,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Gagal menyimpan template: {exc}") from exc

    write_audit_log(
        actor=auth.actor,
        auth_method=auth.auth_method,
        action="template.create",
        resource_type="document_template",
        resource_id=tpl["id"],
        ip_address=auth.ip_address,
        details={"name": tpl["name"], "fields_count": len(payload.fields_schema)},
    )
    return tpl


@app.put("/api/templates/{template_id}")
def api_update_template(
    template_id: str,
    payload: UpdateTemplateRequest,
    auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    updated = update_document_template(
        template_id=template_id,
        name=payload.name,
        doc_type=payload.doc_type,
        match_keywords=payload.match_keywords,
        fields_schema=(
            [f.model_dump() for f in payload.fields_schema]
            if payload.fields_schema is not None
            else None
        ),
        is_active=payload.is_active,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Template tidak ditemukan.")
    write_audit_log(
        actor=auth.actor,
        auth_method=auth.auth_method,
        action="template.update",
        resource_type="document_template",
        resource_id=template_id,
        ip_address=auth.ip_address,
    )
    return updated


@app.delete("/api/templates/{template_id}")
def api_delete_template(
    template_id: str,
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    ok = delete_document_template(template_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Template tidak ditemukan.")
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="template.delete",
        resource_type="document_template",
        resource_id=template_id,
        ip_address=admin.ip_address,
    )
    return {"status": "deleted", "id": template_id}


# ---------------------------------------------------------------------------
# Offline ML Classifier & Learned Field Aliases Admin Endpoints
# ---------------------------------------------------------------------------


@app.get("/api/admin/ml/status")
def api_admin_ml_status(admin: AuthContext = Depends(require_admin)) -> Dict[str, Any]:
    from app.db import list_learned_field_aliases

    status = get_ml_classifier_status()
    aliases = list_learned_field_aliases()
    return {
        **status,
        "learned_aliases_count": len(aliases),
        "recent_aliases": aliases[:25],
    }


@app.post("/api/admin/ml/retrain")
def api_admin_ml_retrain(admin: AuthContext = Depends(require_admin)) -> Dict[str, Any]:
    info = retrain_ml_classifier()
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="ml.retrain",
        resource_type="ml_classifier",
        resource_id="tfidf_centroid",
        ip_address=admin.ip_address,
        details=info,
    )
    return {"status": "retrained", **info}
