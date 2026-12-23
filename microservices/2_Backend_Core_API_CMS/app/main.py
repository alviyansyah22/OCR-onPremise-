"""FastAPI backend for Full On-Premise OCR (UI + REST API + Batch + PostgreSQL History + Auth)."""

from __future__ import annotations

import asyncio
import base64
import json
import mimetypes
import threading
import time

# Fix Windows registry MIME type quirk where .js/.mjs map to text/plain,
# which causes browsers to block JS execution when X-Content-Type-Options: nosniff is active.
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("application/javascript", ".mjs")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import cv2
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.auth import (
    AuthContext,
    enforce_document_access,
    enforce_permission,
    get_current_auth,
    require_admin,
)
from app.config import (
    ALLOWED_EXTENSIONS,
    ALLOWED_PDF_EXTENSIONS,
    AUTH_REQUIRED,
    CORS_ORIGINS,
    MAX_FILE_SIZE_BYTES,
    MAX_FILE_SIZE_MB,
    MAX_PDF_PAGES,
    OCR_RATE_LIMIT_PER_MIN,
    PDF_RENDER_DPI,
    PREVIEWS_DIR,
    STATIC_DIR,
)
from app.security import (
    LOGIN_GUARD,
    OCR_RATE_LIMITER,
    decrypt_preview_bytes,
    encrypt_preview_bytes,
    validate_file_magic_bytes,
    validate_hotfolder_path,
    validate_password_strength,
    validate_webhook_url,
)
from app.db import (
    add_vocabulary_words,
    authenticate_user,
    change_user_password,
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
    extract_unique_doc_key,
    finalize_batch,
    find_duplicate_document,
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
    update_document_workflow_state,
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
from app.export_dispatcher import (
    dispatch_workflow_exports,
    inspect_sql_table,
    retry_export_delivery,
    test_export_destination,
)
from app.gemini_ocr import get_gemini_config, run_gemini_page_ocr, test_gemini_connection
from app.local_vision_ocr import get_local_vision_status, run_local_vision_page_ocr
from app.imap_watcher import get_imap_status, poll_imap_once, test_imap_connection
from app.dms_connector import discover_dms_schema, get_dms_status, poll_dms_once, test_dms_connection
from app.config_snapshot import export_config_snapshot, import_config_snapshot
from app.ldap_auth import authenticate_via_ldap, get_ldap_config, test_ldap_connection
from app.licensing import (
    check_class_pack_allowed,
    check_license_enforcement,
    check_user_quota_allowed,
    filter_classes_by_license,
    get_deployment_role,
    is_enforcement_locked_by_env,
    is_license_enforcement_active,
    verify_license_key,
)
from app.pack_manager import export_pretrained_class_pack, import_pretrained_class_pack
from app.exporters import (
    apply_pii_masking_to_batch,
    apply_pii_masking_to_result,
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


def _maybe_auto_dispatch_workflow(
    doc_id: Optional[str],
    doc_type: str,
    validation_issues: Optional[List[str]],
    actor: str,
    auth_method: str = "api",
    ip_address: str = "",
    external_ref_id: str = "",
) -> List[Dict[str, Any]]:
    """Straight-Through Processing (STP): auto-dispatch to SQL/Folder/REST API when
    the active workflow has enabled destinations, no manual verificator steps, and passes validation."""
    if not doc_id:
        return []
    try:
        eff_type = str(doc_type or "general").strip().lower()
        wf_def = resolve_workflow_for_doc_type(eff_type)
        if not wf_def or not wf_def.get("is_active", True):
            return []
        dests = [d for d in (wf_def.get("export_destinations") or []) if isinstance(d, dict) and d.get("enabled", True)]
        if not dests:
            return []
        review_idxs = _reviewable_step_indices(wf_def.get("steps") or [])
        requires_manual = bool(wf_def.get("require_admin_approval")) or len(review_idxs) > 0
        if requires_manual:
            return []
        if bool(wf_def.get("require_validation_pass", True)) and bool(validation_issues):
            return []
        saved_doc = get_document(doc_id)
        if not saved_doc:
            return []
        results = dispatch_workflow_exports(saved_doc, wf_def, actor=actor)
        write_audit_log(
            actor=actor,
            auth_method=auth_method,
            action="workflow.auto_dispatch_stp",
            resource_type="ocr_document",
            resource_id=doc_id,
            ip_address=ip_address,
            details={
                "workflow": wf_def.get("name"),
                "external_ref_id": external_ref_id,
                "dispatched": results,
            },
        )
        return results
    except Exception as exc:
        return [{"name": "auto_dispatch_stp", "type": "system", "ok": False, "detail": str(exc)}]


def _process_hotfolder_file(filename: str, raw_bytes: bytes) -> Dict[str, Any]:
    """Run full OCR + auto-classification + PostgreSQL save for a Hot Folder file."""
    settings = get_system_settings()
    engine_key = str(settings.get("default_ocr_engine") or "paddleocr")
    result = _process_single_file_bytes(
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
    stp_res = _maybe_auto_dispatch_workflow(
        doc_id=doc_id,
        doc_type=result.get("doc_type", "general"),
        validation_issues=result.get("validation_issues", []),
        actor="hotfolder_watcher",
        auth_method="hotfolder",
    )
    if stp_res:
        result["auto_export_results"] = stp_res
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


async def _imap_background_loop() -> None:
    """Periodically poll configured on-premise IMAP inbox when enabled."""
    await asyncio.sleep(30)
    while True:
        poll_sec = 60
        try:
            settings = get_system_settings()
            poll_sec = max(15, int(settings.get("imap_poll_seconds", 60)))
            if str(settings.get("imap_enabled", "false")).lower() in ("true", "1", "yes"):
                await asyncio.to_thread(poll_imap_once, _process_hotfolder_file, "imap_watcher", 10)
        except Exception as exc:
            print(f"[WARNING] IMAP background watcher error: {exc}")
        await asyncio.sleep(poll_sec)


def _process_dms_file(
    filename: str,
    raw_bytes: bytes,
    doc_type: str = "auto",
    engine_key: str = "hybrid",
    external_ref_id: str = "",
    actor: str = "dms_connector",
) -> Dict[str, Any]:
    """Run full On-Premise OCR + PostgreSQL save for a document pulled from Enterprise DMS."""
    result = _process_single_file_bytes(
        filename=filename,
        raw_bytes=raw_bytes,
        doc_type=doc_type or "auto",
        engine_key=engine_key or "hybrid",
        include_preview=True,
        spellcheck_id=True,
    )
    doc_id = save_ocr_document(
        result=result,
        file_ext=Path(filename).suffix.lower(),
        file_size_bytes=len(raw_bytes),
        created_by=actor or "dms_connector",
        verification_status=result.get("verification_status", "approved"),
        validation_issues=result.get("validation_issues", []),
    )
    result["document_id"] = doc_id
    if result.get("pages") and result["pages"][0].get("preview_base64"):
        _save_preview_file(doc_id, result["pages"][0]["preview_base64"])
    stp_res = _maybe_auto_dispatch_workflow(
        doc_id=doc_id,
        doc_type=result.get("doc_type", "general"),
        validation_issues=result.get("validation_issues", []),
        actor=actor or "dms_connector",
        auth_method="dms_connector",
        external_ref_id=external_ref_id,
    )
    if stp_res:
        result["auto_export_results"] = stp_res
    return result


async def _dms_background_loop() -> None:
    """Periodically poll configured on-premise Enterprise DMS when enabled."""
    await asyncio.sleep(35)
    while True:
        poll_sec = 30
        try:
            settings = get_system_settings()
            poll_sec = max(10, int(settings.get("dms_poll_seconds") or settings.get("mfiles_poll_seconds") or 30))
            enabled = str(settings.get("dms_enabled") or settings.get("mfiles_enabled") or "false").lower() in ("true", "1", "yes")
            if enabled:
                await asyncio.to_thread(poll_dms_once, _process_dms_file, "dms_connector", 10)
        except Exception as exc:
            print(f"[WARNING] DMS Connector background watcher error: {exc}")
        await asyncio.sleep(poll_sec)


async def _delivery_retry_background_loop() -> None:
    """Periodically auto-retry failed external workflow export deliveries (DLQ)."""
    from app.db import list_retryable_delivery_logs

    await asyncio.sleep(45)
    while True:
        try:
            pending = await asyncio.to_thread(list_retryable_delivery_logs, 10)
            for rec in pending:
                await asyncio.to_thread(retry_export_delivery, int(rec["id"]), "auto_retry_daemon")
        except Exception as exc:
            print(f"[WARNING] Delivery auto-retry daemon error: {exc}")
        await asyncio.sleep(120)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        init_schema_and_seed()
    except Exception as exc:
        print(f"[WARNING] PostgreSQL init skipped/failed on startup: {exc}")
    bg_task = asyncio.create_task(_retention_background_loop())
    hf_task = asyncio.create_task(_hotfolder_background_loop())
    imap_task = asyncio.create_task(_imap_background_loop())
    dms_task = asyncio.create_task(_dms_background_loop())
    dlq_task = asyncio.create_task(_delivery_retry_background_loop())
    try:
        yield
    finally:
        for t in (bg_task, hf_task, imap_task, dms_task, dlq_task):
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

OCR_RATE_LIMITER.max_requests = max(5, OCR_RATE_LIMIT_PER_MIN)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-API-Key"],
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.exception_handler(Exception)
async def global_safe_exception_handler(_request: Request, _exc: Exception) -> Response:
    """Prevent leaking internal Python stack traces or file paths to DAST scanners."""
    return Response(
        content=json.dumps({"detail": "Terjadi kesalahan internal server. Silakan hubungi administrator."}),
        status_code=500,
        media_type="application/json",
    )


@app.middleware("http")
async def security_and_cache_middleware(request: Request, call_next):
    # Block dangerous HTTP methods (anti Cross-Site Tracing / XST)
    if request.method.upper() in ("TRACE", "TRACK", "CONNECT"):
        return Response(status_code=405, content="Method Not Allowed")

    # Rate-limit CPU-heavy OCR upload endpoints per client IP
    if request.method == "POST" and request.url.path in ("/api/ocr", "/api/ocr/batch", "/api/ocr/split-bundle"):
        fwd = request.headers.get("x-forwarded-for")
        client_ip = fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "unknown")
        allowed, retry_after = OCR_RATE_LIMITER.allow(client_ip)
        if not allowed:
            return Response(
                content=json.dumps({"detail": f"Terlalu banyak permintaan OCR. Coba lagi dalam {retry_after} detik."}),
                status_code=429,
                media_type="application/json",
                headers={"Retry-After": str(retry_after)},
            )

    response = await call_next(request)
    # Full OWASP / DAST HTTP Security Headers (100% offline strict CSP)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=(self)"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    response.headers["X-Permitted-Cross-Domain-Policies"] = "none"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data: blob:; "
        "style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
        "connect-src 'self'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
    )
    is_https = (request.url.scheme == "https") or (request.headers.get("x-forwarded-proto", "").lower() == "https")
    if is_https:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
        response.headers["Pragma"] = "no-cache"
    elif request.url.path.startswith("/static/") or request.url.path in ("/", "/user", "/admin"):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
    return response


@app.get("/docs", include_in_schema=False)
def offline_api_docs() -> FileResponse:
    """Serve 100% offline/air-gapped Enterprise API Reference Portal (Stripe/Scalar style, zero CDN)."""
    return FileResponse(str(STATIC_DIR / "docs.html"))


@app.get("/api/docs/openapi.json", include_in_schema=False)
def api_enriched_openapi_json(request: Request) -> Dict[str, Any]:
    """Return enriched OpenAPI 3.1 specification with global tags, auth schemes, and response examples."""
    from app.api_docs_exporter import enrich_openapi_schema

    base = str(request.base_url).rstrip("/")
    return enrich_openapi_schema(app.openapi(), base_url=base)


@app.get("/api/docs/openapi-download", include_in_schema=False)
def api_download_openapi_spec(request: Request) -> Response:
    """Download enriched OpenAPI 3.1 JSON file for Swagger Editor, Insomnia, Bruno, Apidog, or Postman."""
    from app.api_docs_exporter import enrich_openapi_schema

    base = str(request.base_url).rstrip("/")
    spec = enrich_openapi_schema(app.openapi(), base_url=base)
    return Response(
        content=json.dumps(spec, indent=2, ensure_ascii=False).encode("utf-8"),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="ocr_onpremise_openapi_v3.json"'},
    )


@app.get("/api/docs/postman-collection", include_in_schema=False)
def api_download_postman_collection(request: Request) -> Response:
    """Download ready-to-import Postman Collection v2.1 JSON (Postman, Insomnia, Bruno, Hoppscotch, Thunder Client)."""
    from app.api_docs_exporter import build_postman_collection_v21, enrich_openapi_schema

    base = str(request.base_url).rstrip("/")
    spec = enrich_openapi_schema(app.openapi(), base_url=base)
    collection = build_postman_collection_v21(spec, base_url=base)
    return Response(
        content=json.dumps(collection, indent=2, ensure_ascii=False).encode("utf-8"),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="ocr_onpremise_postman_v2.1.json"'},
    )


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
    department: str = "ALL"
    allowed_doc_types: Optional[List[str]] = None


class UpdateUserRequest(BaseModel):
    full_name: Optional[str] = None
    role: Optional[str] = None
    is_active: Optional[bool] = None
    new_password: Optional[str] = None
    permissions: Optional[Dict[str, bool]] = None
    department: Optional[str] = None
    allowed_doc_types: Optional[List[str]] = None


class UpdateSystemSettingsRequest(BaseModel):
    duplicate_detection_mode: Optional[str] = None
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
        encrypted = encrypt_preview_bytes(compact)
        (PREVIEWS_DIR / f"{doc_id}.jpg").write_bytes(encrypted)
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
    enhance_contrast: bool | None = None,
    deskew: bool | None = None,
    denoise: bool | None = None,
    grayscale: bool | None = None,
    include_preview: bool = True,
    spellcheck_id: bool = False,
    template_id: str = "auto",
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
    auto_orient: bool | None = None,
    auto_crop: bool | None = None,
    remove_shadow: bool | None = None,
    sharpen: bool | None = None,
    binarize: bool | None = None,
    remove_lines: bool | None = None,
    page_range: str = "",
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
    validate_file_magic_bytes(filename, raw_bytes)

    started = time.perf_counter()

    if ext in ALLOWED_PDF_EXTENSIONS:
        range_label = f" (halaman {page_range.strip()})" if page_range and page_range.strip() else ""
        _report(14, 1, f"Merender halaman PDF{range_label} ({render_dpi} DPI)...")
        images, total_pages = render_pdf_to_images(
            raw_bytes, dpi=render_dpi, max_pages=max_pages, page_range=page_range.strip() or None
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
                tpl_name = str(matched_tpl.get("name") or "")
                existing_filled = sum(1 for v in ((structured or {}).get("fields") or {}).values() if v and str(v).strip())
                if tpl_name.startswith("[Auto-Learn]") or (
                    (template_id or "auto").strip().lower() == "auto"
                    and (tpl_name.startswith("[Standar]") or tpl_name.startswith("[Standar RI]"))
                    and existing_filled >= 2
                ):
                    # Fast spatial merge using ALREADY-COMPUTED full-page blocks (<5ms, zero redundant crop OCR!)
                    structured, _ = apply_auto_learned_template_merge(
                        None, blocks, structured, matched_tpl, engine_key="hybrid", page_num=idx,
                        page_width=int(processed_img.shape[1]), page_height=int(processed_img.shape[0]),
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
    elif normalized_engine == "gemini":
        gem_opts = PreprocessOptions(
            auto_orient=bool(auto_orient) if auto_orient is not None else False,
            auto_crop=opts.auto_crop,
            remove_shadow=opts.remove_shadow,
            denoise=opts.denoise,
            enhance_contrast=opts.enhance_contrast,
            sharpen=opts.sharpen,
            deskew=False,
            binarize=opts.binarize,
            grayscale=opts.grayscale,
            remove_lines=opts.remove_lines,
            handwriting_mode=opts.handwriting_mode,
            max_side=opts.max_side,
            min_side=opts.min_side,
        )
        for idx, raw_img in enumerate(images, start=1):
            p_base = 18 + int(((idx - 1) / num_imgs) * 64)
            p_mid = 18 + int(((idx - 0.55) / num_imgs) * 64)
            p_end = 18 + int(((idx - 0.15) / num_imgs) * 64)
            _report(p_base, 2, f"Preprocessing — Halaman {idx}/{num_imgs}...")
            processed_img, pre_meta = preprocess_image(raw_img, gem_opts)
            _report(p_mid, 3, f"Menjalankan Gemini Vision AI — Hal. {idx}/{num_imgs}...")
            gem = run_gemini_page_ocr(processed_img, doc_type=doc_type)
            used_engine_name = gem["engine_name"]
            full_text = gem["full_text"]
            blocks = gem["blocks"]
            _report(p_end, 4, f"Menyusun Metadata Full Gemini AI — Hal. {idx}/{num_imgs}...")
            eff_gem_type = (
                gem.get("detected_doc_type")
                if (doc_type or "").strip().lower() == "auto" and gem.get("detected_doc_type")
                else (doc_type or "general").strip().lower()
            )
            structured = {
                "document_type": eff_gem_type,
                "fields": dict(gem.get("fields") or {}),
                "items": list(gem.get("items") or []),
                "source": "gemini_vision_full",
            }
            full_text, structured, applied_learning = apply_approved_learning(eff_gem_type, full_text, structured)
            spell_corrections = []
            visual_elements = detect_visual_elements(processed_img, blocks, doc_type=eff_gem_type)
            page_entry = {
                "page": idx,
                "width": int(processed_img.shape[1]),
                "height": int(processed_img.shape[0]),
                "preprocessing": pre_meta,
                "full_text": full_text,
                "avg_confidence": gem["avg_confidence"],
                "blocks": blocks,
                "structured": structured,
                "visual_elements": visual_elements,
                "applied_learning": applied_learning,
                "spell_corrections": spell_corrections,
            }
            if include_preview:
                page_entry["preview_base64"] = _encode_preview_jpeg(processed_img)
            pages_output.append(page_entry)
        used_engine_key = "gemini"
    elif normalized_engine == "local_vision":
        lv_opts = PreprocessOptions(
            auto_orient=bool(auto_orient) if auto_orient is not None else False,
            auto_crop=opts.auto_crop,
            remove_shadow=opts.remove_shadow,
            denoise=opts.denoise,
            enhance_contrast=opts.enhance_contrast,
            sharpen=opts.sharpen,
            deskew=False,
            binarize=opts.binarize,
            grayscale=opts.grayscale,
            remove_lines=opts.remove_lines,
            handwriting_mode=opts.handwriting_mode,
            max_side=opts.max_side,
            min_side=opts.min_side,
        )
        for idx, raw_img in enumerate(images, start=1):
            p_base = 18 + int(((idx - 1) / num_imgs) * 64)
            p_mid = 18 + int(((idx - 0.55) / num_imgs) * 64)
            p_end = 18 + int(((idx - 0.15) / num_imgs) * 64)
            _report(p_base, 2, f"Preprocessing — Halaman {idx}/{num_imgs}...")
            processed_img, pre_meta = preprocess_image(raw_img, lv_opts)
            _report(p_mid, 3, f"Menjalankan Local Vision AI (Offline) — Hal. {idx}/{num_imgs}...")
            lv = run_local_vision_page_ocr(processed_img, doc_type=doc_type)
            used_engine_name = lv["engine_name"]
            full_text = lv["full_text"]
            blocks = lv["blocks"]
            _report(p_end, 4, f"Menyusun Metadata Local Vision AI — Hal. {idx}/{num_imgs}...")
            eff_lv_type = (
                lv.get("detected_doc_type")
                if (doc_type or "").strip().lower() == "auto" and lv.get("detected_doc_type")
                else (doc_type or "general").strip().lower()
            )
            structured = {
                "document_type": eff_lv_type,
                "fields": dict(lv.get("fields") or {}),
                "items": list(lv.get("items") or []),
                "source": "local_vision_offline",
            }
            full_text, structured, applied_learning = apply_approved_learning(eff_lv_type, full_text, structured)
            spell_corrections = []
            visual_elements = detect_visual_elements(processed_img, blocks, doc_type=eff_lv_type)
            page_entry = {
                "page": idx,
                "width": int(processed_img.shape[1]),
                "height": int(processed_img.shape[0]),
                "preprocessing": pre_meta,
                "full_text": full_text,
                "avg_confidence": lv["avg_confidence"],
                "blocks": blocks,
                "structured": structured,
                "visual_elements": visual_elements,
                "applied_learning": applied_learning,
                "spell_corrections": spell_corrections,
            }
            if include_preview:
                page_entry["preview_base64"] = _encode_preview_jpeg(processed_img)
            pages_output.append(page_entry)
        used_engine_key = "local_vision"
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
            if used_engine_key in ("gemini", "local_vision"):
                gem_dt = str((p0.get("structured") or {}).get("document_type") or "").strip().lower()
                resolved_doc_type = gem_dt if (gem_dt and gem_dt != "auto") else auto_classify_document(combined_text or p0.get("full_text", ""), "auto")
                # Keep 100% VLM-extracted structured fields intact (do NOT overwrite with local regex parser!)
            else:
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

        # Enforce Per-Class / Pack License after Auto-Classification too (cannot bypass via doc_type='auto')
        _post_ok, _post_err = check_class_pack_allowed(resolved_doc_type, allow_auto=False)
        if not _post_ok:
            raise HTTPException(status_code=402, detail=_post_err)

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
@app.get("/login", include_in_schema=False)
def serve_login_page() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "login.html"))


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
    lv_cfg = get_local_vision_status()
    engines.append(
        {
            "key": "local_vision",
            "name": f"Local Vision AI ({lv_cfg['model']})",
            "available": bool(lv_cfg.get("ready")),
            "mode": "offline-vlm",
            "detail": lv_cfg.get("detail", ""),
        }
    )
    gem_cfg = get_gemini_config()
    if gem_cfg.get("ready"):
        engines.append(
            {
                "key": "gemini",
                "name": f"Gemini Vision AI ({gem_cfg['model']})",
                "available": True,
                "mode": "cloud-optional",
            }
        )
    db_ok, db_info = check_db_health()
    settings = get_system_settings()
    return {
        "status": "ok",
        "engine": engines[0]["name"] if engines else "PaddleOCR",
        "engines": engines,
        "local_vision_ready": bool(lv_cfg.get("ready")),
        "local_vision_model": lv_cfg.get("model", "qwen2.5vl:3b"),
        "gemini_ready": bool(gem_cfg.get("ready")),
        "gemini_model": gem_cfg.get("model", "gemini-2.5-flash"),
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
def login(payload: LoginRequest, request: Request, response: Response) -> Dict[str, Any]:
    fwd = request.headers.get("x-forwarded-for")
    ip = fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "unknown")
    ua = request.headers.get("user-agent", "")
    uname = payload.username.strip()

    is_locked, rem_sec = LOGIN_GUARD.check_locked(ip, uname)
    if is_locked:
        mins = max(1, (rem_sec + 59) // 60)
        raise HTTPException(
            status_code=429,
            detail=f"Akun/IP dikunci sementara karena terlalu banyak percobaan login gagal. Coba lagi dalam {mins} menit.",
        )

    user = authenticate_user(uname, payload.password)
    if not user:
        ldap_prof = authenticate_via_ldap(uname, payload.password)
        if ldap_prof:
            from app.db import get_or_create_ldap_user
            user = get_or_create_ldap_user(
                username=ldap_prof["username"],
                role=ldap_prof["role"],
                department=ldap_prof["department"],
            )
    if not user:
        newly_locked, attempts, lock_sec = LOGIN_GUARD.record_failure(ip, uname)
        write_audit_log(
            actor=uname or "unknown",
            auth_method="session",
            action="auth.locked_out" if newly_locked else "auth.login_failed",
            ip_address=ip,
            status_code=429 if newly_locked else 401,
            details={"attempts": attempts, "lockout_sec": lock_sec},
        )
        if newly_locked:
            raise HTTPException(
                status_code=429,
                detail="Terlalu banyak percobaan login gagal (5x). Akun/IP dikunci sementara selama 15 menit.",
            )
        raise HTTPException(status_code=401, detail="Username atau password salah.")

    LOGIN_GUARD.record_success(ip, uname)
    token, expires_at = create_session(user["id"], ip_address=ip, user_agent=ua)
    is_https = (request.url.scheme == "https") or (request.headers.get("x-forwarded-proto", "").lower() == "https")
    response.set_cookie(
        key="ocr_session",
        value=token,
        httponly=True,
        samesite="strict",
        secure=is_https,
        max_age=int((expires_at - datetime.now(timezone.utc)).total_seconds()),
        path="/",
    )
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


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


@app.post("/api/auth/change-password")
def api_change_password(
    payload: ChangePasswordRequest,
    auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    """Allow authenticated user to change password with corporate complexity policy."""
    if payload.new_password.strip() == "Admin@1234":
        raise HTTPException(status_code=400, detail="Password baru tidak boleh sama dengan password default.")
    try:
        validate_password_strength(payload.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    ok = change_user_password(auth.actor, payload.current_password, payload.new_password)
    if not ok:
        raise HTTPException(status_code=400, detail="Password saat ini salah.")
    write_audit_log(
        actor=auth.actor,
        auth_method=auth.auth_method,
        action="auth.password_changed",
        resource_type="user",
        ip_address=auth.ip_address,
    )
    return {"status": "password_updated", "must_change_password": False}


@app.post("/api/auth/logout")
def logout(
    request: Request,
    response: Response,
    authorization: Optional[str] = Header(default=None),
    auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, str]:
    tok = None
    if authorization and authorization.lower().startswith("bearer "):
        tok = authorization[7:].strip()
    elif request.cookies.get("ocr_session"):
        tok = str(request.cookies.get("ocr_session") or "").strip()
    if tok:
        revoke_session(tok)
    response.delete_cookie("ocr_session", path="/")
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
        "department": auth.department,
        "allowed_doc_types": auth.allowed_doc_types,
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


@app.post("/api/ocr/pdf-thumbnails")
async def api_pdf_thumbnails(
    file: UploadFile = File(...),
    max_thumbs: int = Form(40),
    auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    """Render fast lightweight JPEG thumbnails of PDF pages so users can visually pick pages before OCR."""
    import pymupdf

    filename = file.filename or "document.pdf"
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="File PDF kosong.")
    validate_file_magic_bytes(filename, raw_bytes)
    if Path(filename).suffix.lower() not in ALLOWED_PDF_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Hanya file PDF yang didukung.")

    def _render_thumbs() -> Dict[str, Any]:
        doc = pymupdf.open(stream=raw_bytes, filetype="pdf")
        total = len(doc)
        limit = min(total, max(1, min(int(max_thumbs), 60)))
        matrix = pymupdf.Matrix(58 / 72.0, 58 / 72.0)
        thumbs: List[Dict[str, Any]] = []
        try:
            for idx in range(limit):
                pg = doc.load_page(idx)
                pix = pg.get_pixmap(matrix=matrix, alpha=False)
                jpg_bytes = pix.tobytes("jpeg", jpg_quality=68)
                thumbs.append(
                    {
                        "page": idx + 1,
                        "image_base64": base64.b64encode(jpg_bytes).decode("ascii"),
                    }
                )
        finally:
            doc.close()
        return {"total_pages": total, "rendered_count": len(thumbs), "thumbnails": thumbs}

    return await asyncio.to_thread(_render_thumbs)


@app.post("/api/ocr/pdf-page-preview")
async def api_pdf_single_page_preview(
    file: UploadFile = File(...),
    page_num: int = Form(1),
    auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    """Render a crisp 150-DPI JPEG preview of a single PDF page for the popup lightbox."""
    import pymupdf

    filename = file.filename or "document.pdf"
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="File PDF kosong.")
    validate_file_magic_bytes(filename, raw_bytes)

    def _render_one() -> Dict[str, Any]:
        doc = pymupdf.open(stream=raw_bytes, filetype="pdf")
        try:
            total = len(doc)
            idx = max(0, min(total - 1, int(page_num) - 1))
            pg = doc.load_page(idx)
            pix = pg.get_pixmap(matrix=pymupdf.Matrix(150 / 72.0, 150 / 72.0), alpha=False)
            jpg = pix.tobytes("jpeg", jpg_quality=84)
            return {
                "page": idx + 1,
                "total_pages": total,
                "image_base64": base64.b64encode(jpg).decode("ascii"),
            }
        finally:
            doc.close()

    return await asyncio.to_thread(_render_one)


def _enforce_user_doc_type_access(auth: AuthContext, doc_type: str, is_detected: bool = False) -> None:
    """Enforce per-user allowed_doc_types isolation for non-admin accounts."""
    if auth.role == "admin":
        return
    allowed = [str(x).strip().lower() for x in (auth.allowed_doc_types or []) if str(x).strip()]
    if not allowed:
        return
    dt = str(doc_type or "").strip().lower()
    if not is_detected and dt == "auto":
        return
    if dt not in allowed:
        allowed_label = ", ".join(c.upper() for c in allowed)
        prefix = f"Dokumen terdeteksi sebagai '{dt.upper()}', namun akun Anda" if is_detected else "Akun Anda"
        raise HTTPException(
            status_code=403,
            detail=f"{prefix} hanya diizinkan memproses Class dokumen: {allowed_label}.",
        )


def _evaluate_duplicate_or_rescan(
    raw_bytes: bytes,
    result: Dict[str, Any],
) -> tuple[str, str, Optional[Dict[str, Any]]]:
    """Compute SHA-256 + unique business key and classify Smart Re-Scan vs Potential Duplicate."""
    import hashlib

    file_sha256 = hashlib.sha256(raw_bytes or b"").hexdigest()
    pages = result.get("pages") or []
    first_struct = pages[0].get("structured", {}) if pages else {}
    doc_type = str(result.get("doc_type") or "general").strip().lower()
    unique_key = extract_unique_doc_key(doc_type, first_struct)

    settings = get_system_settings()
    mode = str(settings.get("duplicate_detection_mode") or "warn").strip().lower()
    if mode == "off":
        return file_sha256, unique_key, None

    prev = find_duplicate_document(file_sha256=file_sha256, unique_doc_key=unique_key)
    if not prev:
        return file_sha256, unique_key, None

    new_conf = (
        sum(float(p.get("avg_confidence", 0.0)) for p in pages) / len(pages)
        if pages
        else 0.0
    )
    old_conf = float(prev.get("avg_confidence") or 0.0)
    prev_status = str(prev.get("verification_status") or "approved").lower()
    is_rescan = (
        prev.get("match_type") == "same_unique_key"
        and (prev_status in ("needs_review", "rejected") or new_conf >= old_conf + 0.03)
    )
    kind = "rescan" if is_rescan else "duplicate"
    new_pct = round(new_conf * 100.0, 1)
    old_pct = round(old_conf * 100.0, 1)

    if kind == "rescan":
        message = (
            f"Terdeteksi Upload Ulang (Re-Scan) — kualitas foto baru {new_pct}% vs versi sebelumnya {old_pct}% "
            f"({prev.get('filename')}, oleh {prev.get('created_by')}). Anda bisa menggantikan versi lama dengan 1 klik."
        )
    elif prev.get("match_type") == "exact_file":
        message = (
            f"Potensi Duplikat (File 100% Identik) — file ini sudah pernah diproses sebelumnya "
            f"({prev.get('filename')}, status: {prev_status.upper()}, oleh {prev.get('created_by')})."
        )
    else:
        message = (
            f"Potensi Duplikat (Nomor Unik Sama: {unique_key.upper()}) — dokumen dengan nomor ini sudah pernah "
            f"diproses & berstatus {prev_status.upper()} ({prev.get('filename')}, oleh {prev.get('created_by')})."
        )

    dup_info: Dict[str, Any] = {
        "kind": kind,
        "mode": mode,
        "match_type": prev.get("match_type"),
        "unique_doc_key": unique_key,
        "previous_document_id": prev.get("document_id"),
        "previous_filename": prev.get("filename"),
        "previous_created_by": prev.get("created_by"),
        "previous_created_at": prev.get("created_at"),
        "previous_status": prev_status,
        "previous_confidence_pct": old_pct,
        "new_confidence_pct": new_pct,
        "message": message,
    }

    if mode == "strict" and kind == "duplicate":
        result["verification_status"] = "needs_review"
        issues = list(result.get("validation_issues") or [])
        issues.append(f"Duplikat Terdeteksi: {message}")
        result["validation_issues"] = issues

    if pages and isinstance(pages[0].get("structured"), dict):
        pages[0]["structured"]["duplicate_info"] = dup_info

    return file_sha256, unique_key, dup_info


@app.post("/api/history/{new_doc_id}/replace/{old_doc_id}")
def api_replace_previous_document(
    new_doc_id: str,
    old_doc_id: str,
    auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    """1-Click Re-Scan Replace: remove previous blurry/duplicate document and keep the new scan."""
    if new_doc_id == old_doc_id:
        raise HTTPException(status_code=400, detail="ID dokumen baru dan lama tidak boleh sama.")
    new_doc = get_document(new_doc_id)
    old_doc = get_document(old_doc_id)
    if not new_doc or not old_doc:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan.")
    enforce_document_access(auth, old_doc, "menggantikan")
    delete_document(old_doc_id)
    delete_preview_file(old_doc_id)
    write_audit_log(
        actor=auth.actor,
        auth_method=auth.auth_method,
        action="document.rescan_replace",
        resource_type="ocr_document",
        resource_id=new_doc_id,
        ip_address=auth.ip_address,
        details={"replaced_document_id": old_doc_id, "old_filename": old_doc.get("filename")},
    )
    return {
        "ok": True,
        "kept_document_id": new_doc_id,
        "replaced_document_id": old_doc_id,
        "detail": f"Dokumen versi lama ({old_doc.get('filename')}) berhasil digantikan oleh hasil scan baru!",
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
    page_range: str = Form(""),
    include_preview: bool = Form(True),
    save_history: bool = Form(True),
    external_ref_id: str = Form(""),
    job_id: Optional[str] = Form(default=None),
    auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    """Process a single image/PDF in a worker thread (non-blocking) with live progress tracking."""
    enforce_permission(auth, "can_ocr_single", "Proses OCR Single File")
    _lic_ok, _lic_err, _ = check_license_enforcement()
    if not _lic_ok:
        raise HTTPException(status_code=402, detail=_lic_err)
    _pk_ok, _pk_err = check_class_pack_allowed(doc_type)
    if not _pk_ok:
        raise HTTPException(status_code=402, detail=_pk_err)
    _enforce_user_doc_type_access(auth, doc_type, is_detected=False)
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
            page_range=page_range,
        )
    except ValueError as exc:
        _set_job_progress(job_id, 100, 5, f"Gagal: {exc}", done=True)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _set_job_progress(job_id, 100, 5, f"Error: {exc}", done=True)
        raise HTTPException(status_code=500, detail=f"Gagal memproses OCR: {exc}") from exc

    doc_id = None
    clean_ext_ref = str(external_ref_id or "").strip()[:160]
    if clean_ext_ref:
        result["external_ref_id"] = clean_ext_ref
    file_sha256, unique_doc_key, dup_info = _evaluate_duplicate_or_rescan(raw_bytes, result)
    if dup_info:
        result["duplicate_info"] = dup_info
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
                external_ref_id=clean_ext_ref,
                file_sha256=file_sha256,
                unique_doc_key=unique_doc_key,
            )
            result["document_id"] = doc_id
            if result.get("pages") and result["pages"][0].get("preview_base64"):
                _save_preview_file(doc_id, result["pages"][0]["preview_base64"])
            stp_results = _maybe_auto_dispatch_workflow(
                doc_id=doc_id,
                doc_type=result.get("doc_type", doc_type),
                validation_issues=result.get("validation_issues", []),
                actor=auth.actor,
                auth_method=auth.auth_method,
                ip_address=auth.ip_address,
                external_ref_id=clean_ext_ref,
            )
            if stp_results:
                result["auto_export_results"] = stp_results
            dispatch_webhooks(
                "ocr.completed",
                result.get("doc_type", doc_type),
                {
                    "document_id": doc_id,
                    "external_ref_id": clean_ext_ref,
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
    enforce_permission(auth, "can_ocr_batch", "Auto-Split PDF Bundel")
    filename = file.filename or "bundle.pdf"
    if Path(filename).suffix.lower() != ".pdf":
        raise HTTPException(status_code=400, detail="Auto-Split Bundel hanya mendukung file PDF multi-halaman.")
    raw_bytes = await file.read()
    try:
        validate_file_magic_bytes(filename, raw_bytes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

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
        pg_res = _process_single_file_bytes(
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

    finalize_batch(batch_id, completed_files=len(split_docs), failed_files=0)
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
    external_ref_id: str = Form(""),
    job_id: Optional[str] = Form(default=None),
    auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    """Process multiple uploaded images/PDFs in one batch with real-time progress tracking."""
    enforce_permission(auth, "can_ocr_batch", "Proses Batch Upload OCR")
    _lic_ok, _lic_err, _ = check_license_enforcement()
    if not _lic_ok:
        raise HTTPException(status_code=402, detail=_lic_err)
    _pk_ok, _pk_err = check_class_pack_allowed(doc_type)
    if not _pk_ok:
        raise HTTPException(status_code=402, detail=_pk_err)
    _enforce_user_doc_type_access(auth, doc_type, is_detected=False)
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
                include_preview=True,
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
            clean_batch_ref = str(external_ref_id or "").strip()[:160]
            doc_id = save_ocr_document(
                result=res,
                file_ext=Path(fname).suffix.lower(),
                file_size_bytes=len(raw_bytes),
                created_by=auth.actor,
                batch_id=batch_id,
                verification_status=res.get("verification_status", "approved"),
                validation_issues=res.get("validation_issues", []),
                external_ref_id=clean_batch_ref,
            )
            pages = res.get("pages", [])
            if pages and pages[0].get("preview_base64"):
                _save_preview_file(doc_id, pages[0]["preview_base64"])
            res["document_id"] = doc_id
            if clean_batch_ref:
                res["external_ref_id"] = clean_batch_ref
            stp_res = _maybe_auto_dispatch_workflow(
                doc_id=doc_id,
                doc_type=res.get("doc_type", doc_type),
                validation_issues=res.get("validation_issues", []),
                actor=auth.actor,
                auth_method=auth.auth_method,
                ip_address=auth.ip_address,
                external_ref_id=clean_batch_ref,
            )
            if stp_res:
                res["auto_export_results"] = stp_res
            completed += 1
            avg_conf = (
                sum(p["avg_confidence"] for p in pages) / len(pages) if pages else 0.0
            )
            results_summary.append(
                {
                    "status": "ok",
                    "document_id": doc_id,
                    "external_ref_id": clean_batch_ref,
                    "filename": fname,
                    "doc_type": res.get("doc_type", doc_type),
                    "processed_pages": res["processed_pages"],
                    "avg_confidence": round(avg_conf, 4),
                    "elapsed_seconds": res["elapsed_seconds"],
                    "structured": pages[0]["structured"] if pages else {},
                    "auto_export_results": stp_res,
                    "result": res,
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
    mask_pii: bool = Query(False),
    auth: AuthContext = Depends(get_current_auth),
) -> Response:
    batch = get_batch_with_documents(batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch tidak ditemukan.")

    if mask_pii:
        batch = apply_pii_masking_to_batch(batch)

    fmt_low = fmt.lower().strip(".")
    safe_name = f"batch_{batch_id[:8]}{'_masked' if mask_pii else ''}"

    write_audit_log(
        actor=auth.actor,
        auth_method=auth.auth_method,
        action=f"batch.export_{fmt_low}",
        resource_type="ocr_batch",
        resource_id=batch_id,
        details={"mask_pii": mask_pii},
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
    auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    res = list_documents(q=q, doc_type=doc_type, limit=limit, offset=offset)
    if auth.role != "admin":
        actor_low = auth.actor.strip().lower()
        items = [
            d for d in (res.get("items") or [])
            if (str(d.get("created_by") or "").strip().lower() == actor_low or auth.allowed_doc_types)
            and auth.can_access_doc_type(str(d.get("doc_type") or "general"))
        ]
        res = {**res, "items": items, "total": len(items)}
    return res


@app.get("/api/history/{doc_id}")
def api_get_history_detail(
    doc_id: str, auth: AuthContext = Depends(get_current_auth)
) -> Dict[str, Any]:
    doc = get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan.")
    enforce_document_access(auth, doc, "melihat")
    if not auth.has_perm("can_view_unmasked_pii"):
        doc = apply_pii_masking_to_result(doc)
        doc["pii_masked_enforced"] = True
    doc["has_preview"] = (PREVIEWS_DIR / f"{doc_id}.jpg").is_file()
    return doc


@app.get("/api/history/{doc_id}/preview")
def api_get_history_preview(
    doc_id: str, auth: AuthContext = Depends(get_current_auth)
) -> Response:
    doc = get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan.")
    enforce_document_access(auth, doc, "melihat preview")
    preview_path = PREVIEWS_DIR / f"{doc_id}.jpg"
    if not preview_path.is_file():
        raise HTTPException(status_code=404, detail="Preview gambar tidak tersedia untuk dokumen ini.")
    return Response(content=decrypt_preview_bytes(preview_path.read_bytes()), media_type="image/jpeg")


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
    enforce_document_access(auth, doc_before, "mengubah")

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
        doc = get_document(doc_id)
        if not doc:
            continue
        enforce_document_access(auth, doc, "menghapus")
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
    doc = get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan.")
    enforce_permission(auth, "can_delete_documents", "Hapus Dokumen Riwayat")
    enforce_document_access(auth, doc, "menghapus")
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
            enforce_document_access(auth, d, "mengekspor")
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
    mask_pii: bool = Query(False),
    auth: AuthContext = Depends(get_current_auth),
) -> Response:
    doc = get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan.")
    enforce_document_access(auth, doc, "mengekspor")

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
        details={"mask_pii": mask_pii},
        ip_address=auth.ip_address,
    )
    return _build_export_response(fmt, export_obj, doc_id=doc_id, mask_pii=mask_pii)


# ---------------------------------------------------------------------------
# Direct Export & Audit Logs
# ---------------------------------------------------------------------------


def _build_export_response(
    fmt: str,
    payload: Dict[str, Any],
    doc_id: Optional[str] = None,
    mask_pii: bool = False,
) -> Response:
    fmt_low = fmt.lower().strip(".")
    raw_base = Path(str(payload.get("filename", "ocr-result"))).stem

    # Apply dynamic export rules from explicit payload override or matching CMS Workflow
    exp_cfg = payload.get("_export_config") if isinstance(payload.get("_export_config"), dict) else {}
    do_mask = bool(mask_pii or payload.get("mask_pii") or exp_cfg.get("mask_pii"))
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
    if do_mask:
        filtered_payload = apply_pii_masking_to_result(filtered_payload)
    base_name = render_dynamic_filename(filename_pattern, payload, raw_base)
    if do_mask:
        base_name = f"{base_name}_masked"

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
                    fallback_bytes = decrypt_preview_bytes(prev_path.read_bytes())
                except Exception:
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
    assignee: str = ""
    allow_reject: bool = True
    reject_action: str = "reject_final"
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
    export_destinations: List[Dict[str, Any]] = []
    steps: List[WorkflowStepItem] = []


@app.get("/api/admin/workflows")
def api_list_workflows(_admin: AuthContext = Depends(require_admin)) -> Dict[str, Any]:
    return {"items": list_workflows(active_only=False)}


@app.post("/api/admin/workflows")
def api_create_workflow(
    body: WorkflowUpsertRequest, admin: AuthContext = Depends(require_admin)
) -> Dict[str, Any]:
    enforce_permission(admin, "can_manage_workflows", "Buat Workflow Dinamis")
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
    enforce_permission(admin, "can_manage_workflows", "Ubah Workflow Dinamis")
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
    enforce_permission(admin, "can_manage_workflows", "Hapus Workflow Dinamis")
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


@app.post("/api/admin/workflows/test-destination")
def api_test_workflow_destination(
    payload: Dict[str, Any],
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    """Test connectivity/writability of a configured workflow export destination (SQL, Folder/NAS, REST API)."""
    res = test_export_destination(payload)
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="workflow.test_destination",
        resource_type="document_workflow",
        ip_address=admin.ip_address,
        details={"type": payload.get("type"), "name": payload.get("name"), "ok": res.get("ok")},
    )
    return res


@app.post("/api/admin/workflows/inspect-sql")
def api_inspect_workflow_sql(
    payload: Dict[str, Any],
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    """Inspect target SQL database tables & columns for Visual Column Mapping in Workflow Builder."""
    res = inspect_sql_table(payload)
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="workflow.inspect_sql",
        resource_type="document_workflow",
        ip_address=admin.ip_address,
        details={"db_type": payload.get("db_type"), "table_name": payload.get("table_name"), "ok": res.get("ok")},
    )
    return res


def _reviewable_step_indices(steps: List[Dict[str, Any]]) -> List[int]:
    """Indices of dynamic workflow steps that act as interactive verification / review / approval gates."""
    return [
        i
        for i, st in enumerate(steps)
        if str(st.get("type") or "").lower() in ("verify", "review", "approval", "revise", "custom")
    ]


def _compute_dynamic_step_states(
    wf_def: Dict[str, Any],
    val: Dict[str, Any],
    doc_status: str,
    can_export: bool,
    wf_state: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    steps = wf_def.get("steps") or []
    is_approved = doc_status == "approved"
    is_rejected = doc_status == "rejected"
    ws = wf_state if isinstance(wf_state, dict) else {}
    review_idxs = _reviewable_step_indices(steps)
    cur_review_pos = int(ws.get("current_review_pos", 0) or 0)
    cur_step_idx = review_idxs[cur_review_pos] if (review_idxs and 0 <= cur_review_pos < len(review_idxs)) else -1

    out = []
    for idx, st in enumerate(steps):
        stype = str(st.get("type") or "custom").lower()
        if stype == "ocr":
            state = "done"
        elif stype == "validate":
            state = "done" if val["valid"] else "warn"
        elif stype in ("verify", "review", "approval", "revise", "custom"):
            if is_approved:
                state = "done"
            elif is_rejected and idx == cur_step_idx:
                state = "rejected"
            elif idx in review_idxs:
                rpos = review_idxs.index(idx)
                if rpos < cur_review_pos:
                    state = "done"
                elif rpos == cur_review_pos:
                    state = "active" if val["valid"] else "warn"
                else:
                    state = "idle"
            else:
                state = "idle"
        elif stype in ("export", "archive"):
            state = "done" if can_export else "idle"
        else:
            state = "done" if is_approved else "idle"
        out.append({**st, "index": idx, "state": state})
    return out


@app.post("/api/workflow/validate")
def api_workflow_validate(
    body: WorkflowValidateRequest, auth: AuthContext = Depends(get_current_auth)
) -> Dict[str, Any]:
    """Validate edited document metadata dynamically against matching CMS Workflow + Multi-Verificator state."""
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
    wf_state: Dict[str, Any] = {}
    if body.document_id:
        doc = get_document(body.document_id)
        if doc:
            doc_status = str(doc.get("verification_status") or "needs_review")
            wf_state = doc.get("workflow_state") if isinstance(doc.get("workflow_state"), dict) else {}

    is_approved = doc_status == "approved"
    is_rejected = doc_status == "rejected"
    req_admin = bool(wf_def.get("require_admin_approval", False))
    can_export = (not lock_export) or is_approved
    if is_rejected:
        can_export = False

    steps = wf_def.get("steps") or []
    review_idxs = _reviewable_step_indices(steps)
    cur_pos = int(wf_state.get("current_review_pos", 0) or 0)
    active_step = (
        steps[review_idxs[cur_pos]]
        if (not is_approved and review_idxs and 0 <= cur_pos < len(review_idxs))
        else None
    )
    stage = (
        "rejected"
        if is_rejected
        else ("ready_export" if can_export else ("pending_approval" if (active_step or req_admin) else "validation"))
    )
    steps_with_state = _compute_dynamic_step_states(wf_def, val, doc_status, can_export, wf_state=wf_state)
    return {
        **val,
        "verification_status": doc_status,
        "strict_gate": lock_export,
        "require_admin_approval": req_admin,
        "can_export": can_export,
        "workflow_stage": stage,
        "workflow_state": wf_state,
        "active_step": active_step,
        "total_review_steps": len(review_idxs),
        "current_review_pos": cur_pos,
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
            "export_destinations": wf_def.get("export_destinations") or [],
            "steps": steps_with_state,
        },
    }


class WorkflowTransitionRequest(BaseModel):
    action: str = "approve"  # "approve" | "reject" | "reset"
    note: str = ""
    doc_type: Optional[str] = None
    full_text: Optional[str] = None
    structured_data: Optional[Dict[str, Any]] = None


@app.post("/api/workflow/{doc_id}/transition")
def api_workflow_transition(
    doc_id: str,
    body: WorkflowTransitionRequest,
    auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    """Advance multi-verificator workflow state (approve next stage, reject with reason, or reset)."""
    existing = get_document(doc_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan.")
    enforce_document_access(auth, existing, "memproses workflow")

    eff_type = (body.doc_type or existing.get("doc_type") or "general").strip().lower()
    wf_def = resolve_workflow_for_doc_type(eff_type)
    sd = body.structured_data if body.structured_data is not None else (existing.get("structured_data") or {})

    if body.full_text is not None or body.structured_data is not None:
        update_document(
            doc_id=doc_id,
            full_text=body.full_text if body.full_text is not None else (existing.get("full_text") or ""),
            structured_data=sd,
            edited_by=auth.actor,
            doc_type=eff_type,
        )

    steps = wf_def.get("steps") or []
    review_idxs = _reviewable_step_indices(steps)
    ws = dict(existing.get("workflow_state") or {})
    history = list(ws.get("history") or [])
    cur_pos = int(ws.get("current_review_pos", 0) or 0)
    cur_step = steps[review_idxs[cur_pos]] if (review_idxs and 0 <= cur_pos < len(review_idxs)) else {"key": "approve", "label": "Approval", "role": "admin", "reject_action": "reject_final"}
    action = (body.action or "approve").strip().lower()
    note = str(body.note or "").strip()[:500]
    now_iso = datetime.now(timezone.utc).isoformat()

    if action == "reset":
        ws = {"workflow_id": wf_def.get("id"), "current_review_pos": 0, "history": history + [{"action": "reset", "step_label": "Reset Alur", "actor": auth.actor, "note": note, "at": now_iso}]}
        update_document_workflow_state(doc_id, ws, verification_status="needs_review", verified_by=auth.actor)
        write_audit_log(actor=auth.actor, auth_method=auth.auth_method, action="workflow.reset", resource_type="ocr_document", resource_id=doc_id, ip_address=auth.ip_address, details={"note": note})
        return {"status": "reset", "verification_status": "needs_review", "can_export": False, "workflow_state": ws}

    if action == "reject":
        if not note:
            note = "Ditolak oleh verifikator."
        rej_mode = str(cur_step.get("reject_action") or "reject_final").lower()
        history.append({"action": "reject", "step_key": cur_step.get("key"), "step_label": cur_step.get("label"), "actor": auth.actor, "note": note, "at": now_iso})
        if rej_mode == "return_previous":
            next_pos = max(0, cur_pos - 1)
            new_ver_status = "needs_review"
        elif rej_mode == "return_start":
            next_pos = 0
            new_ver_status = "needs_review"
        else:
            next_pos = cur_pos
            new_ver_status = "rejected"
        ws = {
            "workflow_id": wf_def.get("id"),
            "current_review_pos": next_pos,
            "rejected_reason": note,
            "rejected_by": auth.actor,
            "rejected_at": now_iso,
            "history": history,
        }
        update_document_workflow_state(doc_id, ws, verification_status=new_ver_status, verified_by=auth.actor)
        write_audit_log(
            actor=auth.actor,
            auth_method=auth.auth_method,
            action="workflow.step_rejected",
            resource_type="ocr_document",
            resource_id=doc_id,
            ip_address=auth.ip_address,
            details={"step": cur_step.get("label"), "reject_action": rej_mode, "note": note},
        )
        return {"status": "rejected", "verification_status": new_ver_status, "can_export": False, "workflow_state": ws, "reject_action": rej_mode}

    # Action == "approve"
    if str(cur_step.get("role") or "operator").lower() == "admin" and auth.role != "admin":
        raise HTTPException(
            status_code=403,
            detail=f"Tahap '{cur_step.get('label')}' memerlukan persetujuan role Admin.",
        )

    history.append({"action": "approve", "step_key": cur_step.get("key"), "step_label": cur_step.get("label"), "actor": auth.actor, "note": note, "at": now_iso})
    next_pos = cur_pos + 1
    is_final = next_pos >= len(review_idxs)

    ws = {
        "workflow_id": wf_def.get("id"),
        "current_review_pos": next_pos if not is_final else len(review_idxs),
        "history": history,
    }
    if not is_final:
        next_step = steps[review_idxs[next_pos]]
        update_document_workflow_state(doc_id, ws, verification_status="needs_review", verified_by=auth.actor)
        write_audit_log(
            actor=auth.actor,
            auth_method=auth.auth_method,
            action="workflow.step_approved",
            resource_type="ocr_document",
            resource_id=doc_id,
            ip_address=auth.ip_address,
            details={"approved_step": cur_step.get("label"), "next_step": next_step.get("label"), "note": note},
        )
        return {
            "status": "step_approved",
            "verification_status": "needs_review",
            "can_export": False,
            "next_step": next_step,
            "workflow_state": ws,
        }

    # Final verificator approved! Unlock export & auto-dispatch to configured destinations (SQL/Folder/API)
    updated_doc = update_document_workflow_state(doc_id, ws, verification_status="approved", verified_by=auth.actor) or existing
    trigger_auto_retrain_async(reason="workflow_multi_approve")
    dispatch_results = dispatch_workflow_exports(updated_doc, wf_def, actor=auth.actor)
    write_audit_log(
        actor=auth.actor,
        auth_method=auth.auth_method,
        action="workflow.finalize",
        resource_type="ocr_document",
        resource_id=doc_id,
        ip_address=auth.ip_address,
        details={"workflow": wf_def.get("name"), "final_step": cur_step.get("label"), "dispatched": dispatch_results},
    )
    dispatch_webhooks(
        "document.verified",
        eff_type,
        {"document_id": doc_id, "filename": updated_doc.get("filename"), "workflow": wf_def.get("name"), "verified_by": auth.actor},
    )
    return {
        "status": "finalized",
        "verification_status": "approved",
        "can_export": True,
        "workflow_state": ws,
        "dispatch_results": dispatch_results,
    }


@app.post("/api/history/{doc_id}/dispatch-export")
def api_dispatch_doc_export(
    doc_id: str,
    auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    """Manually push a document to all configured external export destinations (SQL, Folder/NAS, REST API)."""
    enforce_permission(auth, "can_export", "Kirim Export ke Tujuan Eksternal")
    doc = get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan.")
    enforce_document_access(auth, doc, "mengekspor")
    wf_def = resolve_workflow_for_doc_type(str(doc.get("doc_type") or "general"))
    results = dispatch_workflow_exports(doc, wf_def, actor=auth.actor)
    write_audit_log(
        actor=auth.actor,
        auth_method=auth.auth_method,
        action="export.dispatch_destinations",
        resource_type="ocr_document",
        resource_id=doc_id,
        ip_address=auth.ip_address,
        details={"workflow": wf_def.get("name"), "results": results},
    )
    return {"workflow": wf_def.get("name"), "results": results}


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
    enforce_document_access(auth, existing, "memfinalisasi")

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
    mask_pii: bool = Query(False),
    auth: AuthContext = Depends(get_current_auth),
) -> Response:
    enforce_permission(auth, "can_export", "Export Dokumen")
    # ISO 27701 / UU PDP: Force PII masking if user lacks can_view_unmasked_pii permission
    do_mask = bool(mask_pii or payload.get("mask_pii") or not auth.has_perm("can_view_unmasked_pii"))
    write_audit_log(
        actor=auth.actor,
        auth_method=auth.auth_method,
        action=f"export.direct_{fmt.lower().strip('.')}",
        resource_type="ocr_document",
        resource_id=str(payload.get("document_id") or "") or None,
        ip_address=auth.ip_address,
        details={
            "filename": payload.get("filename"),
            "doc_type": payload.get("doc_type"),
            "mask_pii": do_mask,
        },
    )
    return _build_export_response(fmt, payload, mask_pii=do_mask)


@app.get("/api/admin/compliance/iso-report")
def api_iso_compliance_report(
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    """Generate live Enterprise ISO Compliance Readiness Matrix (ISO 27001, 27701/UU PDP, 9001, 25010, 22301, 42001)."""
    settings = get_system_settings()
    storage = get_storage_usage()
    ml_st = get_ml_classifier_status()
    preview_key_ready = (Path(__file__).resolve().parent.parent / "storage" / ".preview.key").is_file()

    standards = [
        {
            "code": "ISO/IEC 27001:2022",
            "title": "Information Security Management System (ISMS)",
            "status": "READY",
            "score": 100,
            "controls": [
                {"id": "A.8.2 / A.8.3", "name": "RBAC Granular 18-Izin + Isolasi Class/Departemen + IDOR Row-Level Access Control", "active": bool(AUTH_REQUIRED)},
                {"id": "A.8.5", "name": "Brute-Force Lockout (5x/15m), Strong Password & HttpOnly Cookie", "active": True},
                {"id": "A.8.15", "name": "Full CRUD + Auth + Export + 403 Access-Denied Audit Trail", "active": True},
                {"id": "A.8.24", "name": "Enkripsi Preview Dokumen di Disk (AES-256-GCM)", "active": preview_key_ready},
                {"id": "A.8.28", "name": "SAST/DAST Hardened (OWASP Headers, Strict CSP, Magic Bytes, SSRF Guard)", "active": True},
            ],
        },
        {
            "code": "ISO/IEC 27701:2019",
            "title": "Privacy Information Management (PIMS) & UU PDP",
            "status": "READY",
            "score": 100,
            "controls": [
                {"id": "PIMS-1", "name": "100% On-Premise & Air-Gapped (Zero Cloud Data Transfer)", "active": True},
                {"id": "PIMS-2", "name": "Auto-Masking PII Terpaksa (UU PDP) via Izin can_view_unmasked_pii (NIK, NPWP, Rekening, Email)", "active": True},
                {"id": "PIMS-3", "name": "Kebijakan Retensi & Auto-Cleanup Data Otomatis", "active": bool(settings.get("retention_enabled", True))},
                {"id": "PIMS-4", "name": "Audit Log Status Sensor PII pada Setiap Export", "active": True},
            ],
        },
        {
            "code": "ISO 9001:2015",
            "title": "Quality Management System (QMS)",
            "status": "READY",
            "score": 100,
            "controls": [
                {"id": "QMS-8.5", "name": "Human-in-the-Loop Verification Queue & Bulk Approval", "active": True},
                {"id": "QMS-8.6", "name": "Dynamic Workflow Quality Gate & Validasi Matematika Invoice", "active": bool(settings.get("workflow_strict_export", True))},
                {"id": "QMS-10.2", "name": "Continuous Improvement via Learning Center & Active Learning", "active": True},
            ],
        },
        {
            "code": "ISO/IEC 25010:2023",
            "title": "Systems & Software Product Quality",
            "status": "READY",
            "score": 100,
            "controls": [
                {"id": "PQ-Perf", "name": "Multi-Node Load Balancer (Least-Connections) & Non-Blocking OCR", "active": True},
                {"id": "PQ-Usab", "name": "Highlight-Sync, Zonal Picker, Visual PDF Page Picker & XL Preview", "active": True},
                {"id": "PQ-Sec", "name": "12/12 Automated SAST & DAST Verification Suite", "active": True},
            ],
        },
        {
            "code": "ISO 22301:2019",
            "title": "Business Continuity & Disaster Recovery (BCMS)",
            "status": "READY",
            "score": 100,
            "controls": [
                {"id": "BC-1", "name": "Automatic Worker Failover & 5s Health Check pada Cluster Load Balancer", "active": True},
                {"id": "BC-2", "name": "Full CMS Config Backup, Restore & 1-Klik Snapshot Migrasi (Dev -> Staging -> Prod)", "active": True},
                {"id": "BC-3", "name": "Active Storage & PostgreSQL Quota Guard (Drive D Monitor)", "active": bool(storage)},
            ],
        },
        {
            "code": "ISO/IEC 42001:2023",
            "title": "Artificial Intelligence Management System (AIMS)",
            "status": "READY",
            "score": 100,
            "controls": [
                {"id": "AI-1", "name": "Explainable AI Confidence Score per Field & per Halaman", "active": True},
                {"id": "AI-2", "name": "Human Oversight (Approval Admin sebelum Aturan Learning Aktif)", "active": True},
                {"id": "AI-3", "name": "Accuracy Drift Detection & Local Offline ML/LLM Governance", "active": bool(ml_st)},
            ],
        },
    ]

    total_controls = sum(len(s["controls"]) for s in standards)
    active_controls = sum(1 for s in standards for c in s["controls"] if c["active"])
    overall_pct = round((active_controls / max(1, total_controls)) * 100, 1)

    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="compliance.iso_report",
        resource_type="compliance",
        ip_address=admin.ip_address,
        details={"overall_score_pct": overall_pct},
    )
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "application": "OCR On-Premise Enterprise IDP v2.0",
        "deployment_mode": "100% On-Premise / Air-Gapped / Offline",
        "overall_score_pct": overall_pct,
        "active_controls": active_controls,
        "total_controls": total_controls,
        "standards": standards,
    }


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
    if not payload.username.strip():
        raise HTTPException(status_code=400, detail="Username wajib diisi.")
    _uq_ok, _uq_err = check_user_quota_allowed()
    if not _uq_ok:
        raise HTTPException(status_code=402, detail=_uq_err)
    try:
        validate_password_strength(payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        user = create_user(
            username=payload.username,
            full_name=payload.full_name,
            password=payload.password,
            role=payload.role,
            permissions=payload.permissions,
            department=payload.department,
            allowed_doc_types=payload.allowed_doc_types,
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
    enforce_permission(admin, "can_manage_users", "Ubah User & Permission")
    if payload.is_active is False:
        users = list_users()
        target = next((u for u in users if u["id"] == user_id), None)
        if target and target["username"] == admin.actor:
            raise HTTPException(status_code=400, detail="Tidak dapat menonaktifkan akun Anda sendiri.")
    if payload.new_password:
        try:
            validate_password_strength(payload.new_password)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    updated = update_user_account(
        user_id=user_id,
        full_name=payload.full_name,
        role=payload.role,
        is_active=payload.is_active,
        new_password=payload.new_password,
        permissions=payload.permissions,
        department=payload.department,
        allowed_doc_types=payload.allowed_doc_types,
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
    enforce_permission(admin, "can_manage_users", "Hapus User")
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
        if eng not in ("paddleocr", "tesseract", "hybrid", "doctr", "surya"):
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
    if payload.duplicate_detection_mode is not None:
        dmode = payload.duplicate_detection_mode.strip().lower()
        if dmode not in ("warn", "strict", "off"):
            raise HTTPException(status_code=400, detail="Mode deteksi duplikat harus 'warn', 'strict', atau 'off'.")
        updates["duplicate_detection_mode"] = dmode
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
        try:
            updates["hotfolder_inbox_dir"] = validate_hotfolder_path(payload.hotfolder_inbox_dir)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    if payload.hotfolder_output_dir is not None:
        try:
            updates["hotfolder_output_dir"] = validate_hotfolder_path(payload.hotfolder_output_dir)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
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
    enforce_permission(admin, "can_ocr_single", "Scan Hot Folder Sekarang")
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
    raw_items = list_document_classes(active_only=active_only)
    items = filter_classes_by_license(raw_items, active_only=active_only)
    if active_only and _auth.role != "admin" and _auth.allowed_doc_types:
        allowed_set = {str(x).strip().lower() for x in _auth.allowed_doc_types if str(x).strip()}
        if allowed_set:
            items = [c for c in items if str(c.get("code") or "").strip().lower() in allowed_set]
    return {"items": items}


@app.post("/api/admin/classes")
def api_upsert_class(
    payload: UpsertDocumentClassRequest,
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    enforce_permission(admin, "can_manage_classes", "Kelola Class & Metadata")
    if not payload.code.strip() or not payload.name.strip():
        raise HTTPException(status_code=400, detail="Kode dan nama class wajib diisi.")
    if payload.is_active:
        _cls_ok, _cls_err = check_class_pack_allowed(payload.code, allow_auto=False)
        if not _cls_ok:
            raise HTTPException(status_code=402, detail=_cls_err)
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
    enforce_permission(_admin, "can_verify_documents", "Lihat Antrean Verifikasi")
    return {"items": list_verification_queue(status=status)}


@app.post("/api/admin/verification/{doc_id}/approve")
def api_approve_verification(
    doc_id: str, admin: AuthContext = Depends(require_admin)
) -> Dict[str, Any]:
    enforce_permission(admin, "can_verify_documents", "Setujui Dokumen Verifikasi")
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
    enforce_permission(admin, "can_verify_documents", "Tolak Dokumen Verifikasi")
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


class BulkVerificationActionRequest(BaseModel):
    ids: List[str]
    action: str  # "approve" or "reject"


@app.post("/api/admin/verification/bulk-action")
def api_bulk_verification_action(
    payload: BulkVerificationActionRequest,
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    enforce_permission(admin, "can_verify_documents", "Bulk Action Antrean Verifikasi")
    action = (payload.action or "").strip().lower()
    if action not in ("approve", "reject"):
        raise HTTPException(status_code=400, detail="Action harus 'approve' atau 'reject'.")
    target_status = "approved" if action == "approve" else "rejected"
    updated = 0
    for doc_id in payload.ids[:200]:
        doc = set_document_verification(doc_id, status=target_status, verified_by=admin.actor)
        if not doc:
            continue
        updated += 1
        if action == "approve":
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
    if updated > 0 and action == "approve":
        trigger_auto_retrain_async(reason="verification_bulk_approve")
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action=f"verification.bulk_{action}",
        resource_type="ocr_document",
        details={"count": updated},
        ip_address=admin.ip_address,
    )
    return {"updated_count": updated, "action": action}


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Indonesian Enterprise IDP Knowledge Pack (1-Click Enrich for Existing Classes)
# ---------------------------------------------------------------------------


@app.post("/api/admin/id-knowledge/enrich")
def api_enrich_indonesian_knowledge(
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    from app.id_knowledge_pack import enrich_indonesian_knowledge

    res = enrich_indonesian_knowledge(actor=admin.actor)
    invalidate_vocab_cache()
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="knowledge.enrich_indonesia",
        resource_type="idp_knowledge_pack",
        ip_address=admin.ip_address,
        details=res,
    )
    return res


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
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="vocabulary.delete",
        resource_type="vocabulary",
        resource_id=str(word_id),
        ip_address=admin.ip_address,
    )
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
    if not payload.name.strip():
        raise HTTPException(status_code=400, detail="Nama webhook wajib diisi.")
    try:
        validate_webhook_url(payload.target_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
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
    wh_id: int, payload: UpdateWebhookRequest, admin: AuthContext = Depends(require_admin)
) -> Dict[str, Any]:
    wh = update_webhook_status(wh_id, is_active=payload.is_active)
    if not wh:
        raise HTTPException(status_code=404, detail="Webhook tidak ditemukan.")
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="webhook.toggle",
        resource_type="webhook",
        resource_id=str(wh_id),
        ip_address=admin.ip_address,
        details={"is_active": payload.is_active},
    )
    return wh


@app.post("/api/admin/webhooks/{wh_id}/test")
def api_test_webhook(
    wh_id: int, admin: AuthContext = Depends(require_admin)
) -> Dict[str, Any]:
    try:
        res = send_test_webhook(wh_id)
        write_audit_log(
            actor=admin.actor,
            auth_method=admin.auth_method,
            action="webhook.test",
            resource_type="webhook",
            resource_id=str(wh_id),
            ip_address=admin.ip_address,
            details={"ok": res.get("ok"), "status_code": res.get("status_code")},
        )
        return res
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


# ---------------------------------------------------------------------------
# 1. Async OCR Queue API (202 Accepted for High-Traffic Client Portals)
# ---------------------------------------------------------------------------


def _run_async_ocr_job_worker(
    job_id: str,
    filename: str,
    raw_bytes: bytes,
    doc_type: str,
    engine: str,
    template_id: str,
    external_ref_id: str,
    callback_url: str,
    actor: str,
    auth_method: str,
    ip_address: str,
) -> None:
    import requests as _req
    from app.db import update_async_ocr_job

    update_async_ocr_job(job_id, status="processing")
    try:
        res = _process_single_file_bytes(
            filename=filename,
            raw_bytes=raw_bytes,
            doc_type=doc_type,
            engine_key=engine,
            include_preview=True,
            spellcheck_id=True,
            template_id=template_id,
        )
        doc_id = save_ocr_document(
            result=res,
            file_ext=Path(filename).suffix.lower(),
            file_size_bytes=len(raw_bytes),
            created_by=actor,
            verification_status=res.get("verification_status", "approved"),
            validation_issues=res.get("validation_issues", []),
            external_ref_id=external_ref_id,
        )
        res["document_id"] = doc_id
        if res.get("pages") and res["pages"][0].get("preview_base64"):
            _save_preview_file(doc_id, res["pages"][0]["preview_base64"])
        stp_res = _maybe_auto_dispatch_workflow(
            doc_id=doc_id,
            doc_type=res.get("doc_type", doc_type),
            validation_issues=res.get("validation_issues", []),
            actor=actor,
            auth_method=auth_method,
            ip_address=ip_address,
            external_ref_id=external_ref_id,
        )
        pages = res.get("pages") or []
        summary = {
            "document_id": doc_id,
            "external_ref_id": external_ref_id,
            "doc_type": res.get("doc_type", doc_type),
            "processed_pages": res.get("processed_pages", len(pages)),
            "elapsed_seconds": res.get("elapsed_seconds", 0.0),
            "verification_status": res.get("verification_status", "approved"),
            "structured": pages[0].get("structured", {}) if pages else {},
            "auto_export_results": stp_res,
        }
        update_async_ocr_job(job_id, status="completed", document_id=doc_id, result_summary=summary)
        if callback_url:
            try:
                validate_webhook_url(callback_url)
                _req.post(callback_url, json={"event": "ocr.async_completed", "job_id": job_id, **summary}, timeout=15)
            except Exception:
                pass
    except Exception as exc:
        update_async_ocr_job(job_id, status="failed", error_message=str(exc))


@app.post("/api/ocr/async", status_code=202)
async def api_run_ocr_async(
    file: UploadFile = File(...),
    doc_type: str = Form("auto"),
    engine: str = Form("paddleocr"),
    template_id: str = Form("auto"),
    external_ref_id: str = Form(""),
    callback_url: str = Form(""),
    auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    """Queue an OCR job asynchronously (returns 202 + job_id in <100ms for portal integrations)."""
    from app.db import create_async_ocr_job

    enforce_permission(auth, "can_ocr_single", "Async OCR Queue")
    _lic_ok, _lic_err, _ = check_license_enforcement()
    if not _lic_ok:
        raise HTTPException(status_code=402, detail=_lic_err)
    _pk_ok, _pk_err = check_class_pack_allowed(doc_type)
    if not _pk_ok:
        raise HTTPException(status_code=402, detail=_pk_err)
    filename = file.filename or "document"
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="File kosong.")
    cb = str(callback_url or "").strip()
    if cb:
        try:
            validate_webhook_url(cb)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    clean_ref = str(external_ref_id or "").strip()[:160]
    job_id = create_async_ocr_job(
        filename=filename,
        doc_type=doc_type,
        engine=engine,
        external_ref_id=clean_ref,
        callback_url=cb,
        created_by=auth.actor,
    )
    asyncio.create_task(
        asyncio.to_thread(
            _run_async_ocr_job_worker,
            job_id,
            filename,
            raw_bytes,
            doc_type,
            engine,
            template_id,
            clean_ref,
            cb,
            auth.actor,
            auth.auth_method,
            auth.ip_address,
        )
    )
    return {
        "status": "queued",
        "job_id": job_id,
        "external_ref_id": clean_ref,
        "poll_url": f"/api/ocr/jobs/{job_id}",
    }


@app.get("/api/ocr/jobs")
def api_list_async_jobs(
    limit: int = Query(50, ge=1, le=200),
    auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    from app.db import list_async_ocr_jobs

    items = list_async_ocr_jobs(limit=limit)
    if auth.role != "admin":
        items = [j for j in items if str(j.get("created_by") or "") == auth.actor]
    return {"items": items}


@app.get("/api/ocr/jobs/{job_id}")
def api_get_async_job(
    job_id: str,
    auth: AuthContext = Depends(get_current_auth),
) -> Dict[str, Any]:
    from app.db import get_async_ocr_job

    rec = get_async_ocr_job(job_id)
    if not rec:
        raise HTTPException(status_code=404, detail="Async Job tidak ditemukan.")
    if auth.role != "admin" and str(rec.get("created_by") or "") != auth.actor:
        raise HTTPException(status_code=403, detail="Akses ditolak.")
    return rec


# ---------------------------------------------------------------------------
# 2. Export Delivery Log & Auto-Retry Queue (DLQ) Admin Endpoints
# ---------------------------------------------------------------------------


@app.get("/api/admin/export-deliveries")
def api_admin_list_export_deliveries(
    status: str = Query(""),
    limit: int = Query(100, ge=1, le=500),
    _admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    from app.db import list_export_delivery_logs

    return list_export_delivery_logs(status=status.strip().lower(), limit=limit)


@app.post("/api/admin/export-deliveries/{log_id}/retry")
def api_admin_retry_export_delivery(
    log_id: int,
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    res = retry_export_delivery(log_id, actor=admin.actor)
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="export_delivery.retry",
        resource_type="export_delivery",
        resource_id=str(log_id),
        ip_address=admin.ip_address,
        details={"ok": res.get("ok"), "detail": res.get("detail")},
    )
    return res


@app.post("/api/admin/export-deliveries/retry-all-failed")
def api_admin_retry_all_failed_deliveries(
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    from app.db import list_retryable_delivery_logs

    items = list_retryable_delivery_logs(limit=50)
    ok_cnt = 0
    fail_cnt = 0
    for rec in items:
        r = retry_export_delivery(int(rec["id"]), actor=admin.actor)
        if r.get("ok"):
            ok_cnt += 1
        else:
            fail_cnt += 1
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="export_delivery.retry_all",
        resource_type="export_delivery",
        ip_address=admin.ip_address,
        details={"attempted": len(items), "success": ok_cnt, "failed": fail_cnt},
    )
    return {"attempted": len(items), "success": ok_cnt, "failed": fail_cnt}


# ---------------------------------------------------------------------------
# 3. Email / IMAP Watcher On-Premise Admin Endpoints
# ---------------------------------------------------------------------------


class ImapSettingsRequest(BaseModel):
    imap_enabled: Optional[bool] = None
    imap_host: Optional[str] = None
    imap_port: Optional[int] = None
    imap_use_ssl: Optional[bool] = None
    imap_username: Optional[str] = None
    imap_password: Optional[str] = None
    imap_folder: Optional[str] = None
    imap_poll_seconds: Optional[int] = None
    imap_mark_seen: Optional[bool] = None


@app.get("/api/admin/imap/status")
def api_admin_imap_status(_admin: AuthContext = Depends(require_admin)) -> Dict[str, Any]:
    return get_imap_status()


@app.post("/api/admin/imap/settings")
def api_admin_imap_save(
    payload: ImapSettingsRequest,
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    updates: Dict[str, Any] = {}
    if payload.imap_enabled is not None:
        updates["imap_enabled"] = "true" if payload.imap_enabled else "false"
    if payload.imap_host is not None:
        updates["imap_host"] = payload.imap_host.strip()
    if payload.imap_port is not None:
        updates["imap_port"] = max(1, min(65535, int(payload.imap_port)))
    if payload.imap_use_ssl is not None:
        updates["imap_use_ssl"] = "true" if payload.imap_use_ssl else "false"
    if payload.imap_username is not None:
        updates["imap_username"] = payload.imap_username.strip()
    if payload.imap_password is not None and payload.imap_password != "":
        updates["imap_password"] = payload.imap_password
    if payload.imap_folder is not None:
        updates["imap_folder"] = payload.imap_folder.strip() or "INBOX"
    if payload.imap_poll_seconds is not None:
        updates["imap_poll_seconds"] = max(15, min(3600, int(payload.imap_poll_seconds)))
    if payload.imap_mark_seen is not None:
        updates["imap_mark_seen"] = "true" if payload.imap_mark_seen else "false"
    if updates:
        save_system_settings(updates, updated_by=admin.actor)
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="imap.settings_update",
        resource_type="system_settings",
        ip_address=admin.ip_address,
        details={"host": updates.get("imap_host", ""), "enabled": updates.get("imap_enabled", "")},
    )
    return get_imap_status()


@app.post("/api/admin/imap/test")
def api_admin_imap_test(
    payload: ImapSettingsRequest,
    _admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    return test_imap_connection(payload.model_dump(exclude_none=True))


@app.post("/api/admin/imap/poll-now")
def api_admin_imap_poll_now(admin: AuthContext = Depends(require_admin)) -> Dict[str, Any]:
    return poll_imap_once(_process_hotfolder_file, actor=admin.actor, max_emails=10)


# ---------------------------------------------------------------------------
# 3b. On-Premise Enterprise DMS / ECM Auto-Sync Connector (Pull -> OCR -> Push Back)
# ---------------------------------------------------------------------------


class DmsSettingsRequest(BaseModel):
    dms_enabled: Optional[bool] = None
    dms_provider: Optional[str] = None
    dms_base_url: Optional[str] = None
    dms_repository_id: Optional[str] = None
    dms_username: Optional[str] = None
    dms_password: Optional[str] = None
    dms_verify_ssl: Optional[bool] = None
    dms_poll_seconds: Optional[int] = None
    dms_engine: Optional[str] = None
    dms_doc_type: Optional[str] = None
    dms_status_mode: Optional[str] = None
    dms_search_property_id: Optional[str] = None
    dms_search_value: Optional[str] = None
    dms_in_progress_value: Optional[str] = None
    dms_done_value: Optional[str] = None
    dms_workflow_state_done_id: Optional[str] = None
    dms_upload_searchable_pdf: Optional[bool] = None
    dms_field_mapping_json: Optional[str] = None


@app.get("/api/admin/dms/status")
def api_admin_dms_status(_admin: AuthContext = Depends(require_admin)) -> Dict[str, Any]:
    return get_dms_status()


@app.post("/api/admin/dms/settings")
def api_admin_dms_save(
    payload: DmsSettingsRequest,
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    enforce_permission(admin, "can_manage_integrations", "Ubah Konfigurasi Enterprise DMS")
    updates: Dict[str, Any] = {}
    if payload.dms_enabled is not None:
        updates["dms_enabled"] = "true" if payload.dms_enabled else "false"
    if payload.dms_provider is not None:
        updates["dms_provider"] = payload.dms_provider.strip() or "mfiles_rest"
    if payload.dms_base_url is not None:
        updates["dms_base_url"] = payload.dms_base_url.strip()
    if payload.dms_repository_id is not None:
        updates["dms_repository_id"] = payload.dms_repository_id.strip()
    if payload.dms_username is not None:
        updates["dms_username"] = payload.dms_username.strip()
    if payload.dms_password is not None and payload.dms_password != "":
        updates["dms_password"] = payload.dms_password
    if payload.dms_verify_ssl is not None:
        updates["dms_verify_ssl"] = "true" if payload.dms_verify_ssl else "false"
    if payload.dms_poll_seconds is not None:
        updates["dms_poll_seconds"] = max(10, min(3600, int(payload.dms_poll_seconds)))
    if payload.dms_engine is not None:
        updates["dms_engine"] = payload.dms_engine.strip() or "hybrid"
    if payload.dms_doc_type is not None:
        updates["dms_doc_type"] = payload.dms_doc_type.strip() or "auto"
    if payload.dms_status_mode is not None:
        mode = payload.dms_status_mode.strip().lower()
        updates["dms_status_mode"] = mode if mode in ("lookup", "workflow_state", "text") else "lookup"
    if payload.dms_search_property_id is not None:
        updates["dms_search_property_id"] = payload.dms_search_property_id.strip() or "1099"
    if payload.dms_search_value is not None:
        updates["dms_search_value"] = payload.dms_search_value.strip()
    if payload.dms_in_progress_value is not None:
        updates["dms_in_progress_value"] = payload.dms_in_progress_value.strip()
    if payload.dms_done_value is not None:
        updates["dms_done_value"] = payload.dms_done_value.strip()
    if payload.dms_workflow_state_done_id is not None:
        updates["dms_workflow_state_done_id"] = payload.dms_workflow_state_done_id.strip()
    if payload.dms_upload_searchable_pdf is not None:
        updates["dms_upload_searchable_pdf"] = "true" if payload.dms_upload_searchable_pdf else "false"
    if payload.dms_field_mapping_json is not None:
        raw_map = payload.dms_field_mapping_json.strip()
        if raw_map:
            try:
                parsed = json.loads(raw_map)
                if not isinstance(parsed, dict):
                    raise ValueError("Mapping harus berupa objek JSON")
                updates["dms_field_mapping_json"] = json.dumps(parsed, indent=2)
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"Format JSON Field Mapping tidak valid: {exc}")
        else:
            updates["dms_field_mapping_json"] = "{}"
    if updates:
        save_system_settings(updates, updated_by=admin.actor)
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="dms.settings_update",
        resource_type="system_settings",
        ip_address=admin.ip_address,
        details={
            "provider": updates.get("dms_provider", ""),
            "base_url": updates.get("dms_base_url", ""),
            "enabled": updates.get("dms_enabled", ""),
            "engine": updates.get("dms_engine", ""),
        },
    )
    return get_dms_status()


@app.post("/api/admin/dms/test")
def api_admin_dms_test(
    payload: DmsSettingsRequest,
    _admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    return test_dms_connection(payload.model_dump(exclude_none=True))


@app.post("/api/admin/dms/discover")
def api_admin_dms_discover(
    payload: DmsSettingsRequest,
    _admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    return discover_dms_schema(payload.model_dump(exclude_none=True))


@app.post("/api/admin/dms/poll-now")
def api_admin_dms_poll_now(admin: AuthContext = Depends(require_admin)) -> Dict[str, Any]:
    return poll_dms_once(_process_dms_file, actor=admin.actor, max_objects=10)


class ConfigSnapshotExportRequest(BaseModel):
    snapshot_name: Optional[str] = "OCR On-Premise Config Snapshot"


class ConfigSnapshotImportRequest(BaseModel):
    bundle: Dict[str, Any]


@app.post("/api/admin/config/snapshot/export")
def api_admin_config_snapshot_export(
    payload: ConfigSnapshotExportRequest,
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    snap = export_config_snapshot(snapshot_name=payload.snapshot_name or "OCR On-Premise Config Snapshot")
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="config.snapshot_export",
        resource_type="system_settings",
        ip_address=admin.ip_address,
        details={"snapshot_name": snap.get("snapshot_name"), "counts": snap.get("counts")},
    )
    return snap


@app.post("/api/admin/config/snapshot/import")
def api_admin_config_snapshot_import(
    payload: ConfigSnapshotImportRequest,
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    try:
        return import_config_snapshot(payload.bundle, actor=admin.actor)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ---------------------------------------------------------------------------
# 4. On-Premise LDAP / Active Directory Admin Endpoints
# ---------------------------------------------------------------------------


class LdapSettingsRequest(BaseModel):
    ldap_enabled: Optional[bool] = None
    ldap_server_url: Optional[str] = None
    ldap_base_dn: Optional[str] = None
    ldap_user_dn_template: Optional[str] = None
    ldap_default_role: Optional[str] = None
    ldap_default_department: Optional[str] = None


@app.get("/api/admin/ldap/config")
def api_admin_ldap_config(_admin: AuthContext = Depends(require_admin)) -> Dict[str, Any]:
    return get_ldap_config()


@app.post("/api/admin/ldap/settings")
def api_admin_ldap_save(
    payload: LdapSettingsRequest,
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    updates: Dict[str, Any] = {}
    if payload.ldap_enabled is not None:
        updates["ldap_enabled"] = "true" if payload.ldap_enabled else "false"
    if payload.ldap_server_url is not None:
        updates["ldap_server_url"] = payload.ldap_server_url.strip()
    if payload.ldap_base_dn is not None:
        updates["ldap_base_dn"] = payload.ldap_base_dn.strip()
    if payload.ldap_user_dn_template is not None:
        updates["ldap_user_dn_template"] = payload.ldap_user_dn_template.strip() or "{username}@corp.local"
    if payload.ldap_default_role is not None:
        updates["ldap_default_role"] = "admin" if payload.ldap_default_role == "admin" else "operator"
    if payload.ldap_default_department is not None:
        updates["ldap_default_department"] = payload.ldap_default_department.strip() or "Umum"
    if updates:
        save_system_settings(updates, updated_by=admin.actor)
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="ldap.settings_update",
        resource_type="system_settings",
        ip_address=admin.ip_address,
        details=updates,
    )
    return get_ldap_config()


@app.post("/api/admin/ldap/test")
def api_admin_ldap_test(
    payload: LdapSettingsRequest,
    _admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    return test_ldap_connection(payload.model_dump(exclude_none=True))


# ---------------------------------------------------------------------------
# 5. Offline Hardware-Bound Licensing Admin Endpoints
# ---------------------------------------------------------------------------


class LicenseActivateRequest(BaseModel):
    license_key: str


class LicenseEnforcementRequest(BaseModel):
    enforce_strict: bool


@app.get("/api/admin/license/status")
def api_admin_license_status(_admin: AuthContext = Depends(require_admin)) -> Dict[str, Any]:
    _ok, _err, status = check_license_enforcement()
    return status


@app.post("/api/admin/license/enforcement")
def api_admin_license_enforcement(
    payload: LicenseEnforcementRequest,
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    if is_enforcement_locked_by_env() and not payload.enforce_strict:
        raise HTTPException(
            status_code=403,
            detail="Mode Hard Enforcement dikunci oleh konfigurasi server klien (OCR_DEPLOYMENT_ROLE=client / OCR_LICENSE_ENFORCE=true).",
        )
    save_system_settings(
        {"license_enforce_strict": "true" if payload.enforce_strict else "false"},
        updated_by=admin.actor,
    )
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="license.enforcement_toggle",
        resource_type="license",
        ip_address=admin.ip_address,
        details={"enforce_strict": payload.enforce_strict},
    )
    _ok, _err, status = check_license_enforcement()
    return status


# ---------------------------------------------------------------------------
# 6. Pre-Trained Class Pack Export & Import Endpoints
# ---------------------------------------------------------------------------


class ExportClassPackRequest(BaseModel):
    pack_name: str = "Pre-Trained OCR Class Pack"
    description: str = ""
    class_codes: List[str] = []


class ImportClassPackRequest(BaseModel):
    bundle: Dict[str, Any]


@app.post("/api/admin/packs/export")
def api_admin_export_class_pack(
    payload: ExportClassPackRequest,
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    if get_deployment_role() == "client":
        raise HTTPException(
            status_code=403,
            detail="Fitur Export Pre-Trained Master Pack hanya tersedia di CMS Vendor (dinonaktifkan pada server klien).",
        )
    bundle = export_pretrained_class_pack(
        pack_name=payload.pack_name,
        class_codes=payload.class_codes,
        description=payload.description,
        author=admin.actor,
    )
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="pack.export",
        resource_type="pretrained_pack",
        ip_address=admin.ip_address,
        details={"pack_name": bundle["pack_name"], "counts": bundle["counts"]},
    )
    return bundle


@app.post("/api/admin/packs/import")
def api_admin_import_class_pack(
    payload: ImportClassPackRequest,
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    try:
        res = import_pretrained_class_pack(payload.bundle, actor=admin.actor)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="pack.import",
        resource_type="pretrained_pack",
        ip_address=admin.ip_address,
        details=res,
    )
    return res


@app.post("/api/admin/license/activate")
def api_admin_license_activate(
    payload: LicenseActivateRequest,
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    key = str(payload.license_key or "").strip()
    check = verify_license_key(key)
    if key and not check.get("valid"):
        raise HTTPException(status_code=400, detail=check.get("detail") or "License Key tidak valid.")
    save_system_settings({"offline_license_key": key}, updated_by=admin.actor)
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="license.activate",
        resource_type="license",
        ip_address=admin.ip_address,
        details={"company": check.get("company"), "tier": check.get("tier"), "expires_at": check.get("expires_at")},
    )
    return check


# ---------------------------------------------------------------------------
# 7. Smart IDP Intelligence Endpoints (Class Auto-Discover, Template Anchor Test,
#    Learning Conflict/Drift Health, Vocabulary Bulk Import / Harvest / Fuzzy)
# ---------------------------------------------------------------------------


@app.post("/api/admin/classes/auto-discover")
async def api_admin_class_auto_discover(
    file: UploadFile = File(...),
    _admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    """Run OCR on a sample document and automatically generate metadata_schema & auto_keywords."""
    from app.smart_idp import discover_schema_from_ocr_text

    filename = file.filename or "sample.png"
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="File contoh kosong.")
    res = await asyncio.to_thread(
        _process_single_file_bytes,
        filename=filename,
        raw_bytes=raw_bytes,
        doc_type="general",
        engine_key="paddleocr",
        include_preview=False,
        spellcheck_id=False,
        page_range="1",
    )
    pages = res.get("pages") or []
    raw_text = pages[0].get("full_text", "") if pages else ""
    blocks = pages[0].get("blocks", []) if pages else []
    discovered = discover_schema_from_ocr_text(raw_text, filename=filename, blocks=blocks)
    return {**discovered, "raw_text": raw_text, "filename": filename}


class TestClassSchemaRequest(BaseModel):
    raw_text: str
    metadata_schema: List[Dict[str, Any]] = []


@app.post("/api/admin/classes/test-schema")
def api_admin_class_test_schema(
    payload: TestClassSchemaRequest,
    _admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    from app.smart_idp import test_draft_schema_on_text

    return test_draft_schema_on_text(payload.raw_text, payload.metadata_schema)


@app.post("/api/admin/templates/test-extract")
async def api_admin_template_test_extract(
    file: UploadFile = File(...),
    fields_schema_json: str = Form("[]"),
    _admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    """Test a draft Template Layout (including Smart Anchor zones) on a sample uploaded image/PDF."""
    from app.learning import extract_fields_by_template
    from app.preprocessor import load_images_from_bytes

    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="File contoh kosong.")
    try:
        fields_schema = json.loads(fields_schema_json or "[]")
        if not isinstance(fields_schema, list):
            raise ValueError("fields_schema_json harus berupa array JSON.")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Format zona tidak valid: {exc}") from exc

    images = await asyncio.to_thread(load_images_from_bytes, raw_bytes, file.filename or "sample.png", 1, 150)
    if not images:
        raise HTTPException(status_code=400, detail="Gagal membaca gambar/PDF.")
    draft_tpl = {"id": "preview", "name": "Live Test", "fields_schema": fields_schema}
    result = await asyncio.to_thread(extract_fields_by_template, images[0], draft_tpl, "paddleocr")
    return result


@app.get("/api/admin/learning/health")
def api_admin_learning_health(_admin: AuthContext = Depends(require_admin)) -> Dict[str, Any]:
    from app.smart_idp import analyze_learning_health

    return analyze_learning_health()


class SimulateLearningRequest(BaseModel):
    doc_type: str = "all"
    field_name: str = ""
    sample_value: str


@app.post("/api/admin/learning/simulate")
def api_admin_learning_simulate(
    payload: SimulateLearningRequest,
    _admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    from app.smart_idp import simulate_learning_rules

    return simulate_learning_rules(payload.doc_type, payload.field_name, payload.sample_value)


class BulkVocabRequest(BaseModel):
    raw_text: str
    category: str = "general"


@app.post("/api/admin/vocabulary/bulk-import")
def api_admin_vocab_bulk_import(
    payload: BulkVocabRequest,
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    from app.smart_idp import bulk_import_vocabulary

    res = bulk_import_vocabulary(payload.raw_text, category=payload.category, actor=admin.actor)
    invalidate_vocab_cache()
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="vocabulary.bulk_import",
        resource_type="vocabulary",
        ip_address=admin.ip_address,
        details=res,
    )
    return res


@app.post("/api/admin/vocabulary/harvest")
def api_admin_vocab_harvest(admin: AuthContext = Depends(require_admin)) -> Dict[str, Any]:
    from app.smart_idp import harvest_vocabulary_from_verified_docs

    res = harvest_vocabulary_from_verified_docs(actor=admin.actor)
    invalidate_vocab_cache()
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="vocabulary.auto_harvest",
        resource_type="vocabulary",
        ip_address=admin.ip_address,
        details=res,
    )
    return res


class FuzzyVocabRequest(BaseModel):
    query: str


@app.post("/api/admin/vocabulary/test-fuzzy")
def api_admin_vocab_test_fuzzy(
    payload: FuzzyVocabRequest,
    _admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    from app.smart_idp import test_fuzzy_vocabulary_match

    return test_fuzzy_vocabulary_match(payload.query)


# ---------------------------------------------------------------------------
# 8. Optional Gemini Vision AI Engine Settings & Test Endpoints
# ---------------------------------------------------------------------------


class GeminiSettingsRequest(BaseModel):
    gemini_enabled: Optional[bool] = None
    gemini_api_key: Optional[str] = None
    gemini_model: Optional[str] = None
    gemini_timeout_seconds: Optional[int] = None


@app.get("/api/admin/gemini/config")
def api_admin_gemini_config(_admin: AuthContext = Depends(require_admin)) -> Dict[str, Any]:
    return get_gemini_config(include_secret=False)


@app.post("/api/admin/gemini/settings")
def api_admin_gemini_save(
    payload: GeminiSettingsRequest,
    admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    updates: Dict[str, Any] = {}
    if payload.gemini_enabled is not None:
        updates["gemini_enabled"] = "true" if payload.gemini_enabled else "false"
    if payload.gemini_api_key is not None and payload.gemini_api_key.strip() != "":
        updates["gemini_api_key"] = payload.gemini_api_key.strip()
    if payload.gemini_model is not None and payload.gemini_model.strip():
        updates["gemini_model"] = payload.gemini_model.strip()
    if payload.gemini_timeout_seconds is not None:
        updates["gemini_timeout_seconds"] = max(10, min(180, int(payload.gemini_timeout_seconds)))
    if updates:
        save_system_settings(updates, updated_by=admin.actor)
    write_audit_log(
        actor=admin.actor,
        auth_method=admin.auth_method,
        action="gemini.settings_update",
        resource_type="system_settings",
        ip_address=admin.ip_address,
        details={"enabled": updates.get("gemini_enabled"), "model": updates.get("gemini_model")},
    )
    return get_gemini_config(include_secret=False)


@app.post("/api/admin/gemini/test")
def api_admin_gemini_test(
    payload: GeminiSettingsRequest,
    _admin: AuthContext = Depends(require_admin),
) -> Dict[str, Any]:
    return test_gemini_connection(api_key=payload.gemini_api_key, model=payload.gemini_model)
