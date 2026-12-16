"""Internal HTTP Client + Round-Robin Failover Load Balancer to Tier 3 (3_OCR_Engine_Service).

Allows Tier 2 (Backend Core API & CMS) to stay lightweight (zero ONNX/PaddleOCR in RAM)
and distribute heavy OCR compute across 1, 2, 3, or N separate OCR Engine servers.
"""

from __future__ import annotations

import itertools
import os
import threading
from typing import Any, Callable, Dict, List, Optional

import requests

INTERNAL_OCR_TOKEN = os.getenv("INTERNAL_OCR_TOKEN", "ocr-internal-3tier-secret-2026").strip()
_RAW_URLS = os.getenv("OCR_ENGINE_URLS", "http://127.0.0.1:8012")
OCR_ENGINE_NODES: List[str] = [u.strip().rstrip("/") for u in _RAW_URLS.split(",") if u.strip()]

_rr_lock = threading.Lock()
_rr_cycle = itertools.cycle(OCR_ENGINE_NODES or ["http://127.0.0.1:8012"])


def update_ocr_engine_nodes(urls: List[str], internal_token: Optional[str] = None) -> List[str]:
    """Hot-reload Tier 3 OCR Engine URLs & internal token at runtime without restarting Tier 2."""
    global OCR_ENGINE_NODES, INTERNAL_OCR_TOKEN, _rr_cycle
    clean = [str(u).strip().rstrip("/") for u in (urls or []) if str(u).strip().startswith(("http://", "https://"))]
    with _rr_lock:
        OCR_ENGINE_NODES = clean or ["http://127.0.0.1:8012"]
        _rr_cycle = itertools.cycle(OCR_ENGINE_NODES)
        if internal_token is not None and str(internal_token).strip():
            INTERNAL_OCR_TOKEN = str(internal_token).strip()
    return list(OCR_ENGINE_NODES)


def _next_nodes_ordered() -> List[str]:
    nodes = list(OCR_ENGINE_NODES) if OCR_ENGINE_NODES else ["http://127.0.0.1:8012"]
    with _rr_lock:
        first = next(_rr_cycle)
    if first in nodes:
        idx = nodes.index(first)
        return nodes[idx:] + nodes[:idx]
    return nodes


def check_ocr_engines_health() -> List[Dict[str, Any]]:
    statuses: List[Dict[str, Any]] = []
    for base in OCR_ENGINE_NODES:
        try:
            r = requests.get(
                f"{base}/internal/health",
                headers={"X-Internal-Token": INTERNAL_OCR_TOKEN},
                timeout=3,
            )
            if r.status_code == 200:
                statuses.append({"url": base, "online": True, "info": r.json()})
            else:
                statuses.append({"url": base, "online": False, "detail": f"HTTP {r.status_code}"})
        except Exception as exc:
            statuses.append({"url": base, "online": False, "detail": str(exc)})
    return statuses


def remote_process_ocr_bytes(
    filename: str,
    raw_bytes: bytes,
    doc_type: str = "general",
    engine_key: str = "paddleocr",
    enhance_contrast: Optional[bool] = None,
    deskew: Optional[bool] = None,
    denoise: Optional[bool] = None,
    grayscale: Optional[bool] = None,
    include_preview: bool = True,
    spellcheck_id: bool = False,
    template_id: str = "auto",
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
    auto_orient: Optional[bool] = None,
    auto_crop: Optional[bool] = None,
    remove_shadow: Optional[bool] = None,
    sharpen: Optional[bool] = None,
    binarize: Optional[bool] = None,
    remove_lines: Optional[bool] = None,
    page_range: str = "",
) -> Dict[str, Any]:
    """Send document bytes to Tier 3 (OCR Engine Service) via internal REST with failover."""
    if progress_cb:
        progress_cb(20, 2, "Mengirim dokumen ke Tier 3 (OCR Engine Service)...")

    form_data: Dict[str, str] = {
        "doc_type": str(doc_type or "general"),
        "engine": str(engine_key or "paddleocr"),
        "include_preview": "true" if include_preview else "false",
        "spellcheck_id": "true" if spellcheck_id else "false",
        "template_id": str(template_id or "auto"),
        "page_range": str(page_range or ""),
    }
    opt_bools = {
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
    for k, v in opt_bools.items():
        if v is not None:
            form_data[k] = "true" if v else "false"

    last_err = ""
    for node_url in _next_nodes_ordered():
        try:
            if progress_cb:
                progress_cb(45, 3, f"Diproses oleh OCR Engine ({node_url})...")
            resp = requests.post(
                f"{node_url}/internal/ocr/process",
                headers={"X-Internal-Token": INTERNAL_OCR_TOKEN},
                files={"file": (filename or "document.png", raw_bytes)},
                data=form_data,
                timeout=180,
            )
            if resp.status_code == 200:
                payload = resp.json()
                payload["_ocr_engine_node"] = node_url
                # Post-process on Tier 2 (where PostgreSQL Classes, ML Classifier & Learning Rules live)
                pages_out = payload.get("pages") or []
                if pages_out:
                    from app.enterprise import apply_class_schema_and_validate, auto_classify_document
                    from app.learning import apply_approved_learning
                    from app.parsers import parse_document

                    p0 = pages_out[0]
                    combined_text = "\n\n".join(p.get("full_text", "") for p in pages_out if p.get("full_text"))
                    used_eng = str(payload.get("engine_key") or engine_key).lower()
                    resolved_dt = str(payload.get("doc_type") or doc_type or "general").strip().lower()
                    if (doc_type or "").strip().lower() == "auto":
                        if used_eng == "gemini":
                            gem_dt = str((p0.get("structured") or {}).get("document_type") or "").strip().lower()
                            resolved_dt = gem_dt if (gem_dt and gem_dt != "auto") else auto_classify_document(combined_text, "auto")
                        else:
                            resolved_dt = auto_classify_document(combined_text, "auto")
                            if resolved_dt != "general":
                                for p in pages_out:
                                    p["structured"] = parse_document(resolved_dt, p.get("blocks", []))
                    for p in pages_out:
                        p["full_text"], p["structured"], p["applied_learning"] = apply_approved_learning(
                            resolved_dt, p.get("full_text", ""), p.get("structured") or {}
                        )
                    avg_c = sum(float(p.get("avg_confidence", 0.0)) for p in pages_out) / len(pages_out)
                    p0["structured"], v_status, v_issues = apply_class_schema_and_validate(
                        resolved_dt, p0.get("structured") or {}, avg_c, p0.get("full_text", "")
                    )
                    payload["doc_type"] = resolved_dt
                    payload["verification_status"] = v_status
                    payload["validation_issues"] = v_issues
                if progress_cb:
                    progress_cb(85, 4, "Hasil OCR & klasifikasi selesai diproses.")
                return payload
            try:
                detail = resp.json().get("detail") or resp.text[:200]
            except Exception:
                detail = resp.text[:200]
            if resp.status_code < 500:
                raise ValueError(str(detail))
            last_err = f"{node_url} -> HTTP {resp.status_code}: {detail}"
        except ValueError:
            raise
        except Exception as exc:
            last_err = f"{node_url} -> {exc}"

    raise RuntimeError(f"Seluruh node Tier 3 OCR Engine Service tidak merespon: {last_err}")
