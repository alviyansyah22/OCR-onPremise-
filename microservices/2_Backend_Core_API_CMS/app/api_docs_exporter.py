"""Global REST API OpenAPI Enricher & Postman Collection v2.1 Exporter (100% Offline).

Enriches FastAPI's OpenAPI schema with:
- Global semantic API categories (tags)
- Global Security Schemes (X-API-Key + Bearer JWT)
- Realistic JSON Response Examples for 200/202/400/401/402/403/422 status codes
- One-click export to Postman Collection v2.1 (compatible with Postman, Insomnia, Bruno, Hoppscotch, Apidog, Thunder Client)
"""

from __future__ import annotations

import copy
from typing import Any, Dict, List, Tuple

CATEGORY_RULES: List[Tuple[str, Tuple[str, ...]]] = [
    ("1. System & Health", ("/api/health", "/api/docs")),
    ("2. Auth & API Keys", ("/api/auth", "/api/keys")),
    ("3. OCR Extraction & Async Queue", ("/api/ocr",)),
    ("4. Dynamic Workflow & Verification", ("/api/workflow", "/api/admin/workflow", "/api/admin/verification")),
    ("5. History, Batch & Export", ("/api/history", "/api/batches", "/api/export")),
    (
        "6. IDP Config (Class, Template, Learning, Kamus)",
        (
            "/api/classes",
            "/api/admin/classes",
            "/api/templates",
            "/api/admin/templates",
            "/api/learning",
            "/api/admin/learning",
            "/api/vocabulary",
            "/api/admin/vocabulary",
            "/api/admin/ml",
        ),
    ),
    (
        "7. Enterprise Hub (Delivery, IMAP, LDAP, Lisensi, Packs)",
        (
            "/api/admin/export-deliveries",
            "/api/admin/imap",
            "/api/admin/ldap",
            "/api/admin/license",
            "/api/admin/packs",
            "/api/admin/webhooks",
            "/api/admin/hotfolder",
        ),
    ),
    (
        "8. Admin Users, Settings & ISO Audit",
        (
            "/api/admin/users",
            "/api/admin/settings",
            "/api/admin/audit",
            "/api/admin/compliance",
            "/api/admin/dashboard",
            "/api/admin/config",
        ),
    ),
]

RESPONSE_EXAMPLES: Dict[str, Dict[str, Any]] = {
    "GET /api/health": {
        "status": "ok",
        "engine": "PaddleOCR (RapidOCR ONNX CPU)",
        "mode": "cpu-only / offline-ready",
        "database": {"connected": True, "info": "PostgreSQL 16 (OCR_Onpremises_db)"},
        "auth_required": True,
        "max_file_size_mb": 100,
        "default_ocr_engine": "paddleocr",
    },
    "POST /api/auth/login": {
        "access_token": "ocrs_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
        "token_type": "bearer",
        "expires_at": "2026-12-17T13:00:00+07:00",
        "user": {
            "id": 1,
            "username": "admin",
            "full_name": "Administrator",
            "role": "admin",
            "department": "ALL",
            "must_change_password": False,
        },
    },
    "POST /api/ocr": {
        "document_id": "5264bfcf-0701-45af-b498-bd16f6d9859e",
        "external_ref_id": "PORTAL-ORD-2026-889",
        "filename": "invoice_001.pdf",
        "doc_type": "invoice",
        "engine_key": "paddleocr",
        "processed_pages": 1,
        "elapsed_seconds": 1.84,
        "verification_status": "approved",
        "validation_issues": [],
        "auto_export_results": [
            {"name": "DB ERP Finance", "type": "sql", "ok": True, "detail": "Tersimpan ke PostgreSQL 'erp_invoices' (7 kolom)."}
        ],
        "pages": [
            {
                "page": 1,
                "avg_confidence": 0.974,
                "full_text": "INVOICE NO: INV-2026-009 ...",
                "structured": {
                    "document_type": "invoice",
                    "fields": {
                        "invoice_number": "INV-2026-009",
                        "merchant_or_header": "PT Maju Jaya",
                        "grand_total": "1500000",
                    },
                },
            }
        ],
    },
    "POST /api/ocr/async": {
        "status": "queued",
        "job_id": "8793fcf0-8e1a-4b11-9c2d-0f11c5f9b001",
        "external_ref_id": "PORTAL-ORD-2026-889",
        "poll_url": "/api/ocr/jobs/8793fcf0-8e1a-4b11-9c2d-0f11c5f9b001",
    },
    "GET /api/ocr/jobs/{job_id}": {
        "id": "8793fcf0-8e1a-4b11-9c2d-0f11c5f9b001",
        "status": "completed",
        "filename": "invoice_001.pdf",
        "doc_type": "invoice",
        "external_ref_id": "PORTAL-ORD-2026-889",
        "document_id": "5264bfcf-0701-45af-b498-bd16f6d9859e",
        "result_summary": {
            "doc_type": "invoice",
            "verification_status": "approved",
            "structured": {"fields": {"invoice_number": "INV-2026-009", "grand_total": "1500000"}},
            "auto_export_results": [{"name": "DB ERP Finance", "type": "sql", "ok": True}],
        },
    },
    "POST /api/ocr/batch": {
        "batch_id": "b7c21011-3d21-41e0-88a4-1a2b3c4d5e6f",
        "total_files": 2,
        "completed": 2,
        "failed": 0,
        "items": [
            {"status": "ok", "document_id": "5264bfcf-...", "filename": "inv_1.pdf", "doc_type": "invoice", "avg_confidence": 0.96}
        ],
    },
    "POST /api/workflow/{doc_id}/transition": {
        "status": "finalized",
        "verification_status": "approved",
        "can_export": True,
        "dispatch_results": [
            {"name": "DB ERP Finance", "type": "sql", "ok": True, "detail": "Tersimpan ke PostgreSQL (7 kolom)."}
        ],
    },
    "GET /api/admin/license/status": {
        "valid": True,
        "mode": "licensed",
        "algorithm": "Ed25519 Asymmetric (Public Key)",
        "machine_id": "OCR-E0A5-6734-58DA-D6C1",
        "company": "PT Finance Maju",
        "tier": "Enterprise",
        "expires_at": "2028-12-31",
        "max_workers": 16,
        "max_users": 0,
        "licensed_packs": ["*"],
    },
    "GET /api/admin/export-deliveries": {
        "stats": {"total": 24, "success_cnt": 23, "failed_cnt": 1, "retryable_cnt": 1},
        "items": [
            {
                "id": 12,
                "document_id": "5264bfcf-...",
                "external_ref_id": "PORTAL-ORD-2026-889",
                "destination_name": "DB ERP Finance",
                "destination_type": "sql",
                "status": "success",
                "attempts": 1,
                "max_attempts": 3,
                "detail": "Tersimpan ke PostgreSQL (7 kolom).",
            }
        ],
    },
}

COMMON_ERROR_RESPONSES: Dict[str, Dict[str, Any]] = {
    "400": {
        "description": "Bad Request — Parameter atau payload tidak valid.",
        "content": {"application/json": {"example": {"detail": "Parameter tidak valid atau file kosong."}}},
    },
    "401": {
        "description": "Unauthorized — Header X-API-Key atau Bearer Token belum dikirim / kedaluwarsa.",
        "content": {"application/json": {"example": {"detail": "Autentikasi diperlukan. Sertakan X-API-Key atau Bearer Token."}}},
    },
    "402": {
        "description": "Payment Required — Hard Enforcement Lisensi aktif (lisensi expired / kuota bulanan tercapai / Pack terkunci).",
        "content": {"application/json": {"example": {"detail": "Kuota lisensi bulanan tercapai atau Pack dokumen terkunci."}}},
    },
    "403": {
        "description": "Forbidden — Role / Departemen / Permission akun tidak memiliki akses ke endpoint ini.",
        "content": {"application/json": {"example": {"detail": "Akses ditolak: izin tidak mencukupi."}}},
    },
}


def _classify_tag(path: str) -> str:
    low = str(path or "").lower()
    for tag, prefixes in CATEGORY_RULES:
        if any(low.startswith(p) for p in prefixes):
            return tag
    return "9. Lainnya"


def _resolve_ref(schema: Dict[str, Any], root: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(schema, dict):
        return {}
    if "$ref" in schema:
        ref_path = str(schema["$ref"]).lstrip("#/").split("/")
        cur: Any = root
        for part in ref_path:
            cur = cur.get(part, {}) if isinstance(cur, dict) else {}
        return cur if isinstance(cur, dict) else {}
    return schema


def synthesize_example_from_schema(schema: Dict[str, Any], root: Dict[str, Any], depth: int = 0) -> Any:
    """Recursively build a realistic JSON sample payload from an OpenAPI schema object."""
    if depth > 4:
        return {}
    s = _resolve_ref(schema, root)
    if "example" in s:
        return s["example"]
    if "default" in s and s["default"] is not None:
        return s["default"]
    if "anyOf" in s and isinstance(s["anyOf"], list):
        for opt in s["anyOf"]:
            ro = _resolve_ref(opt, root)
            if ro.get("type") != "null":
                return synthesize_example_from_schema(ro, root, depth + 1)
    t = s.get("type")
    if t == "object" or "properties" in s:
        props = s.get("properties") or {}
        out: Dict[str, Any] = {}
        for k, v in props.items():
            out[k] = synthesize_example_from_schema(v, root, depth + 1)
        return out
    if t == "array":
        item_s = s.get("items") or {"type": "string"}
        return [synthesize_example_from_schema(item_s, root, depth + 1)]
    if t == "integer":
        return 1
    if t == "number":
        return 0.95
    if t == "boolean":
        return True
    return "string"


def enrich_openapi_schema(raw_schema: Dict[str, Any], base_url: str = "http://localhost:8000") -> Dict[str, Any]:
    """Return an enriched OpenAPI 3.1 document with global tags, auth schemes, and response examples."""
    doc = copy.deepcopy(raw_schema)
    doc["servers"] = [{"url": base_url.rstrip("/"), "description": "On-Premise OCR Server (Active)"}]
    comps = doc.setdefault("components", {})
    comps["securitySchemes"] = {
        "ApiKeyAuth": {
            "type": "apiKey",
            "in": "header",
            "name": "X-API-Key",
            "description": "API Key dari Admin CMS → menu API Keys (direkomendasikan untuk integrasi server-to-server / portal klien).",
        },
        "BearerAuth": {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "Session Token",
            "description": "Token sesi yang didapat dari POST /api/auth/login.",
        },
    }
    doc["security"] = [{"ApiKeyAuth": []}, {"BearerAuth": []}]

    used_tags: set[str] = set()
    for path, methods in (doc.get("paths") or {}).items():
        if not isinstance(methods, dict):
            continue
        tag = _classify_tag(path)
        used_tags.add(tag)
        for m_name, op in methods.items():
            if m_name.lower() not in ("get", "post", "put", "patch", "delete") or not isinstance(op, dict):
                continue
            op["tags"] = [tag]
            key = f"{m_name.upper()} {path}"
            resps = op.setdefault("responses", {})

            # Attach realistic 200 / 202 response example
            ok_code = "202" if "202" in resps else "200"
            if ok_code in resps:
                ex = RESPONSE_EXAMPLES.get(key)
                if ex is None:
                    ex = {"status": "ok", "endpoint": path, "message": "Permintaan berhasil diproses."}
                content = resps[ok_code].setdefault("content", {})
                app_json = content.setdefault("application/json", {})
                if "example" not in app_json:
                    app_json["example"] = ex

            # Attach standard error responses
            if path not in ("/api/health", "/api/auth/login"):
                resps.setdefault("401", COMMON_ERROR_RESPONSES["401"])
                if path.startswith("/api/admin"):
                    resps.setdefault("403", COMMON_ERROR_RESPONSES["403"])
            if path in ("/api/ocr", "/api/ocr/batch", "/api/ocr/async"):
                resps.setdefault("402", COMMON_ERROR_RESPONSES["402"])
            if m_name.lower() in ("post", "put", "patch"):
                resps.setdefault("400", COMMON_ERROR_RESPONSES["400"])

    doc["tags"] = [{"name": t} for t in sorted(used_tags)]
    return doc


def build_postman_collection_v21(enriched_openapi: Dict[str, Any], base_url: str = "http://localhost:8000") -> Dict[str, Any]:
    """Convert enriched OpenAPI 3.1 schema into a ready-to-import Postman Collection v2.1 JSON."""
    folders: Dict[str, List[Dict[str, Any]]] = {}

    for path, methods in (enriched_openapi.get("paths") or {}).items():
        if not isinstance(methods, dict):
            continue
        for m_name, op in methods.items():
            method = m_name.upper()
            if method not in ("GET", "POST", "PUT", "PATCH", "DELETE") or not isinstance(op, dict):
                continue
            tag = (op.get("tags") or [_classify_tag(path)])[0]

            # Build Postman URL parts
            raw_path = path.lstrip("/")
            pm_path = [seg.replace("{", ":").replace("}", "") for seg in raw_path.split("/") if seg]
            path_vars = []
            query_params = []
            headers: List[Dict[str, Any]] = []

            for p in (op.get("parameters") or []):
                pin = p.get("in")
                pname = p.get("name", "")
                if not pname or pname.lower() in ("authorization", "x-api-key"):
                    continue
                if pin == "path":
                    path_vars.append({"key": pname, "value": f"<{pname}>", "description": p.get("description", "")})
                elif pin == "query":
                    qdef = (p.get("schema") or {}).get("default", "")
                    query_params.append({"key": pname, "value": str(qdef) if qdef is not None else "", "disabled": not p.get("required", False)})

            req_obj: Dict[str, Any] = {
                "method": method,
                "header": headers,
                "url": {
                    "raw": "{{base_url}}" + path,
                    "host": ["{{base_url}}"],
                    "path": pm_path,
                    **({"query": query_params} if query_params else {}),
                    **({"variable": path_vars} if path_vars else {}),
                },
                "description": op.get("description") or op.get("summary") or "",
            }

            # Request body (JSON or Multipart Form-Data)
            rb = op.get("requestBody") or {}
            rb_content = rb.get("content") or {}
            if "application/json" in rb_content:
                headers.append({"key": "Content-Type", "value": "application/json"})
                sample_obj = synthesize_example_from_schema(rb_content["application/json"].get("schema") or {}, enriched_openapi)
                import json as _json

                req_obj["body"] = {
                    "mode": "raw",
                    "raw": _json.dumps(sample_obj, indent=2, ensure_ascii=False),
                    "options": {"raw": {"language": "json"}},
                }
            elif "multipart/form-data" in rb_content:
                m_schema = _resolve_ref(rb_content["multipart/form-data"].get("schema") or {}, enriched_openapi)
                formdata = []
                for fk, fv in (m_schema.get("properties") or {}).items():
                    rv = _resolve_ref(fv, enriched_openapi)
                    is_file = rv.get("format") == "binary" or (
                        rv.get("type") == "array" and _resolve_ref(rv.get("items") or {}, enriched_openapi).get("format") == "binary"
                    )
                    if is_file:
                        formdata.append({"key": fk, "type": "file", "src": []})
                    else:
                        dval = rv.get("default")
                        formdata.append({"key": fk, "type": "text", "value": "" if dval is None else str(dval)})
                req_obj["body"] = {"mode": "formdata", "formdata": formdata}

            # Attach saved example response inside Postman
            pm_responses = []
            for code, rspec in (op.get("responses") or {}).items():
                app_j = (rspec.get("content") or {}).get("application/json") or {}
                if "example" in app_j:
                    import json as _json

                    pm_responses.append(
                        {
                            "name": f"HTTP {code}",
                            "status": str(rspec.get("description") or f"HTTP {code}")[:60],
                            "code": int(code) if str(code).isdigit() else 200,
                            "_postman_previewlanguage": "json",
                            "header": [{"key": "Content-Type", "value": "application/json"}],
                            "body": _json.dumps(app_j["example"], indent=2, ensure_ascii=False),
                        }
                    )

            folders.setdefault(tag, []).append(
                {
                    "name": f"{op.get('summary') or path}",
                    "request": req_obj,
                    "response": pm_responses,
                }
            )

    return {
        "info": {
            "name": f"{(enriched_openapi.get('info') or {}).get('title', 'OCR On-Premise API')} (Enterprise Global)",
            "description": (enriched_openapi.get("info") or {}).get("description", ""),
            "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
        },
        "auth": {
            "type": "apikey",
            "apikey": [
                {"key": "key", "value": "X-API-Key", "type": "string"},
                {"key": "value", "value": "{{api_key}}", "type": "string"},
                {"key": "in", "value": "header", "type": "string"},
            ],
        },
        "variable": [
            {"key": "base_url", "value": base_url.rstrip("/"), "type": "string"},
            {"key": "api_key", "value": "YOUR_API_KEY_HERE", "type": "string"},
            {"key": "bearer_token", "value": "", "type": "string"},
        ],
        "item": [{"name": fname, "item": items} for fname, items in sorted(folders.items())],
    }
