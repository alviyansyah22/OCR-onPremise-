"""On-Premise Enterprise DMS / ECM Auto-Sync Connector (Pull -> OCR -> Push Back).

Vendor-neutral, white-label connector supporting multiple on-premise DMS REST protocols:
- `mfiles_rest`  : MFWS-compatible REST API (Token Auth -> Search Objects -> Download -> Check-Out -> Update Properties -> Check-In)
- `generic_rest` : Standard Enterprise DMS / Custom ECM REST API (Bearer/Basic Auth -> Search -> Download -> PATCH Metadata)

Flow:
1. User uploads a scanned image/PDF into the Enterprise DMS Repository (status = Pending).
2. This connector polls the DMS REST API on LAN at configurable intervals.
3. Downloads the file, runs our full On-Premise OCR pipeline (Hybrid 3-Way / PaddleOCR /
   Priority #1 Fixed-Structure & MRZ / 3-Layer Fuzzy Anchor / Smart Learning).
4. Writes extracted metadata fields (+ optional Searchable PDF) back to the DMS object
   according to `dms_field_mapping_json`, marks it as Done / moves Workflow State so it
   is never re-processed.

100% On-Premise / Air-Gapped LAN compatible.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import requests

from app.db import get_system_settings, write_audit_log
from app.exporters import export_to_searchable_pdf

ALLOWED_EXTS = {".pdf", ".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp"}

DEFAULT_FIELD_MAPPING: Dict[str, Dict[str, Any]] = {
    "ktp": {"nik": 1025, "nama": 1026, "alamat": 1027},
    "npwp": {"no_npwp": 1030, "nama_wajib_pajak": 1031},
    "kk": {"no_kk": 1035, "nama_kepala_keluarga": 1036},
    "paspor": {"no_paspor": 1040, "nama_lengkap": 1041},
    "invoice": {"invoice_number": 1050, "merchant_or_header": 1051, "total": 1052},
}

_DMS_STATE: Dict[str, Any] = {
    "last_poll_at": None,
    "last_error": "",
    "total_objects_processed": 0,
    "total_objects_failed": 0,
    "recent_synced": [],
}


def _cfg_get(s: Dict[str, Any], key: str, legacy_key: str = "", default: Any = "") -> Any:
    val = s.get(key)
    if val is not None and str(val) != "":
        return val
    if legacy_key:
        lval = s.get(legacy_key)
        if lval is not None and str(lval) != "":
            return lval
    return default


def _norm_base_url(url: str, provider: str = "mfiles_rest") -> str:
    u = str(url or "").strip().rstrip("/")
    if not u:
        return ""
    if provider == "mfiles_rest" and not u.lower().endswith("/rest"):
        u = f"{u}/REST"
    return u


def _parse_mapping(raw: Any) -> Dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    s = str(raw or "").strip()
    if not s:
        return {}
    try:
        parsed = json.loads(s)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def get_dms_status() -> Dict[str, Any]:
    s = get_system_settings()
    mapping_raw = str(_cfg_get(s, "dms_field_mapping_json", "mfiles_field_mapping_json", "")).strip()
    if not mapping_raw:
        mapping_raw = json.dumps(DEFAULT_FIELD_MAPPING, indent=2)
    return {
        "enabled": str(_cfg_get(s, "dms_enabled", "mfiles_enabled", "false")).lower() in ("true", "1", "yes"),
        "provider": str(_cfg_get(s, "dms_provider", "", "mfiles_rest")),
        "base_url": str(_cfg_get(s, "dms_base_url", "mfiles_base_url", "")),
        "repository_id": str(_cfg_get(s, "dms_repository_id", "mfiles_vault_guid", "")),
        "username": str(_cfg_get(s, "dms_username", "mfiles_username", "")),
        "has_password": bool(_cfg_get(s, "dms_password", "mfiles_password", "")),
        "verify_ssl": str(_cfg_get(s, "dms_verify_ssl", "mfiles_verify_ssl", "false")).lower() in ("true", "1", "yes"),
        "poll_seconds": int(_cfg_get(s, "dms_poll_seconds", "mfiles_poll_seconds", 30) or 30),
        "engine": str(_cfg_get(s, "dms_engine", "mfiles_engine", "hybrid")),
        "doc_type": str(_cfg_get(s, "dms_doc_type", "mfiles_doc_type", "auto")),
        "status_mode": str(_cfg_get(s, "dms_status_mode", "", "lookup")),
        "search_property_id": str(_cfg_get(s, "dms_search_property_id", "mfiles_search_property_id", "1099")),
        "search_value": str(_cfg_get(s, "dms_search_value", "mfiles_search_value", "2")),
        "in_progress_value": str(_cfg_get(s, "dms_in_progress_value", "", "")),
        "done_value": str(_cfg_get(s, "dms_done_value", "mfiles_done_value", "1")),
        "workflow_state_done_id": str(_cfg_get(s, "dms_workflow_state_done_id", "mfiles_workflow_state_done_id", "")),
        "upload_searchable_pdf": str(_cfg_get(s, "dms_upload_searchable_pdf", "mfiles_upload_searchable_pdf", "false")).lower() in ("true", "1", "yes"),
        "field_mapping_json": mapping_raw,
        **_DMS_STATE,
    }


def _friendly_http_error(status_code: int, raw_text: str, url: str = "") -> str:
    """Strip raw HTML error pages (e.g. IIS 404/500) and return a clear Indonesian hint."""
    clean = re.sub(r"<[^>]+>", " ", str(raw_text or ""))
    clean = re.sub(r"\s+", " ", clean).strip()[:160]
    if status_code == 404:
        return (
            f"Endpoint REST API tidak ditemukan (HTTP 404) di {url}. "
            "Pastikan layanan Web/REST API DMS sudah aktif di IIS/Web Server dan URL benar "
            "(contoh: http://192.168.x.x/REST atau https://server-dms/REST)."
        )
    if status_code in (401, 403):
        return (
            f"Autentikasi ditolak (HTTP {status_code}). "
            "Periksa kembali Username, Password / API Token, dan Repository / Vault ID."
        )
    if status_code >= 500:
        return f"Server DMS mengalami error internal (HTTP {status_code}). Detail: {clean or 'Internal Server Error'}"
    return f"Server DMS merespons HTTP {status_code}: {clean or 'Permintaan gagal'}"


def _authenticate_dms(cfg: Dict[str, Any]) -> tuple[str, str, Dict[str, str], bool]:
    provider = str(_cfg_get(cfg, "dms_provider", "", "mfiles_rest")).strip() or "mfiles_rest"
    base_url = _norm_base_url(str(_cfg_get(cfg, "dms_base_url", "mfiles_base_url", "")), provider=provider)
    repo_id = str(_cfg_get(cfg, "dms_repository_id", "mfiles_vault_guid", "")).strip()
    username = str(_cfg_get(cfg, "dms_username", "mfiles_username", "")).strip()
    password = str(_cfg_get(cfg, "dms_password", "mfiles_password", ""))
    verify_ssl = str(_cfg_get(cfg, "dms_verify_ssl", "mfiles_verify_ssl", "false")).lower() in ("true", "1", "yes")

    if not base_url or not username:
        raise ValueError("URL Server DMS REST API dan Username wajib diisi.")

    if provider == "generic_rest":
        # Generic DMS REST: login to /auth/token or use Bearer/Basic token directly
        try:
            resp = requests.post(
                f"{base_url}/auth/token",
                json={"username": username, "password": password, "repository_id": repo_id},
                timeout=15,
                verify=verify_ssl,
            )
            if resp.status_code == 200:
                body = resp.json()
                tok = str(body.get("access_token") or body.get("token") or body.get("Value") or "").strip()
                if tok:
                    return provider, base_url, {"Authorization": f"Bearer {tok}"}, verify_ssl
        except Exception:
            pass
        # Fallback to HTTP Basic / API Key header when password is a static API token
        import base64
        b64 = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
        return provider, base_url, {"Authorization": f"Basic {b64}"}, verify_ssl

    # Default: MFWS / Standard Enterprise DMS Token Auth (auto-try with and without .aspx for IIS compatibility)
    payload: Dict[str, Any] = {
        "Username": username,
        "Password": password,
    }
    if repo_id:
        payload["VaultGuid"] = repo_id

    auth_url = f"{base_url}/server/authenticationtokens"
    resp = requests.post(auth_url, json=payload, timeout=15, verify=verify_ssl)
    if resp.status_code == 404:
        alt_url = f"{base_url}/server/authenticationtokens.aspx"
        resp_alt = requests.post(alt_url, json=payload, timeout=15, verify=verify_ssl)
        if resp_alt.status_code != 404:
            resp = resp_alt
            auth_url = alt_url

    if resp.status_code != 200:
        raise RuntimeError(_friendly_http_error(resp.status_code, resp.text, auth_url))

    try:
        body = resp.json()
    except Exception:
        raise RuntimeError("Server DMS tidak mengembalikan format JSON yang valid. Pastikan URL mengarah ke endpoint REST API.")
    token = str(body.get("Value") or body.get("token") or "").strip()
    if not token:
        raise RuntimeError("Server DMS tidak mengembalikan token autentikasi (Value kosong).")
    return provider, base_url, {"X-Authentication": token}, verify_ssl


def test_dms_connection(override: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Authenticate against the configured DMS REST API and inspect available Classes / Properties."""
    cfg = dict(get_system_settings())
    if override:
        for k, v in override.items():
            if v is not None and v != "":
                cfg[k] = v
    try:
        provider, base_url, headers, verify_ssl = _authenticate_dms(cfg)
        classes_sample: List[Dict[str, Any]] = []
        props_sample: List[Dict[str, Any]] = []

        if provider == "generic_rest":
            try:
                rh = requests.get(f"{base_url}/health", headers=headers, timeout=10, verify=verify_ssl)
                if rh.status_code >= 400:
                    raise RuntimeError(f"Endpoint DMS mengembalikan HTTP {rh.status_code}")
            except Exception as exc:
                return {"ok": False, "detail": f"Koneksi Generic DMS REST gagal: {exc}"}
            return {
                "ok": True,
                "provider": provider,
                "base_url": base_url,
                "classes_sample": [],
                "properties_sample": [],
                "detail": "Koneksi Generic DMS REST berhasil terverifikasi!",
            }

        try:
            rc = requests.get(f"{base_url}/structure/classes.aspx", headers=headers, timeout=10, verify=verify_ssl)
            if rc.status_code == 200 and isinstance(rc.json(), list):
                classes_sample = [
                    {"id": c.get("ID"), "name": c.get("Name")}
                    for c in rc.json()[:15]
                    if isinstance(c, dict)
                ]
        except Exception:
            pass

        try:
            rp = requests.get(f"{base_url}/structure/properties.aspx", headers=headers, timeout=10, verify=verify_ssl)
            if rp.status_code == 200 and isinstance(rp.json(), list):
                all_props = [
                    {"id": p.get("ID"), "name": p.get("Name"), "data_type": p.get("DataType")}
                    for p in rp.json()
                    if isinstance(p, dict) and p.get("ID") is not None
                ]
                # Prioritize status/workflow/custom properties (ID >= 1000) so user immediately sees their real Status Property ID
                all_props.sort(
                    key=lambda p: (
                        0 if any(k in str(p.get("name", "")).lower() for k in ("status", "ocr", "workflow", "state")) else 1,
                        0 if int(p.get("id") or 0) >= 1000 else 1,
                        int(p.get("id") or 0),
                    )
                )
                props_sample = all_props[:35]
        except Exception:
            pass

        return {
            "ok": True,
            "provider": provider,
            "base_url": base_url,
            "classes_sample": classes_sample,
            "properties_sample": props_sample,
            "detail": (
                f"Koneksi DMS Repository berhasil! Ditemukan {len(classes_sample)} Class & "
                f"{len(props_sample)} Property sample siap dipetakan."
            ),
        }
    except Exception as exc:
        return {"ok": False, "detail": f"Koneksi DMS gagal: {exc}"}


def _extract_numeric_id(val: Any) -> str:
    """Extract leading integer ID from inputs like '2', '2 = Waiting', or '105 - Done'."""
    s = str(val or "").strip()
    m = re.match(r"^(\d+)", s)
    return m.group(1) if m else s


def _make_mfws_status_prop(
    status_mode: str,
    search_prop_id: str,
    status_value: str,
    workflow_state_done_id: str = "",
) -> Optional[Dict[str, Any]]:
    """Build MFWS TypedValue for Text (DataType 1), Dropdown/ValueList Lookup (DataType 9), or Workflow State (Prop 39)."""
    mode = str(status_mode or "text").strip().lower()
    raw_val = str(status_value or "").strip()
    val = _extract_numeric_id(raw_val) if mode in ("lookup", "workflow_state") else raw_val
    wf_done = _extract_numeric_id(workflow_state_done_id) if str(workflow_state_done_id or "").strip() else ""

    if mode == "workflow_state":
        target_state = wf_done if wf_done.isdigit() else (val if val.isdigit() else "")
        if target_state:
            return {
                "PropertyDef": 39,
                "TypedValue": {"DataType": 9, "Lookup": {"Item": int(target_state)}},
            }
        return None

    if wf_done.isdigit():
        return {
            "PropertyDef": 39,
            "TypedValue": {"DataType": 9, "Lookup": {"Item": int(wf_done)}},
        }

    pid_str = _extract_numeric_id(search_prop_id)
    if not pid_str.isdigit() or not val:
        return None

    pid = int(pid_str)
    if mode == "lookup" and val.isdigit():
        return {
            "PropertyDef": pid,
            "TypedValue": {"DataType": 9, "Lookup": {"Item": int(val)}},
        }
    return {
        "PropertyDef": pid,
        "TypedValue": {"DataType": 1, "Value": raw_val},
    }


def _parse_iso_date_dms(val: Any) -> Optional[str]:
    """Convert common Indonesian/OCR dates (DD-MM-YYYY, DD MMM YYYY, YYYY-MM-DD) to YYYY-MM-DD for DMS Date properties."""
    s = str(val or "").strip()
    if not s:
        return None
    m_iso = re.match(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", s)
    if m_iso:
        return f"{int(m_iso.group(1)):04d}-{int(m_iso.group(2)):02d}-{int(m_iso.group(3)):02d}"
    m_dmy = re.match(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})", s)
    if m_dmy:
        d, mo, y = int(m_dmy.group(1)), int(m_dmy.group(2)), int(m_dmy.group(3))
        if y < 100:
            y += 2000 if y < 50 else 1900
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"
    months = {
        "jan": 1, "januari": 1, "feb": 2, "februari": 2, "mar": 3, "maret": 3,
        "apr": 4, "april": 4, "mei": 5, "may": 5, "jun": 6, "juni": 6,
        "jul": 7, "juli": 7, "agu": 8, "ags": 8, "agustus": 8, "aug": 8,
        "sep": 9, "september": 9, "okt": 10, "oktober": 10, "oct": 10,
        "nov": 11, "november": 11, "des": 12, "desember": 12, "dec": 12,
    }
    m_txt = re.match(r"^(\d{1,2})\s+([A-Za-z]+)\s+(\d{2,4})", s)
    if m_txt:
        d, mo_s, y = int(m_txt.group(1)), m_txt.group(2).lower(), int(m_txt.group(3))
        mo = months.get(mo_s) or months.get(mo_s[:3])
        if y < 100:
            y += 2000 if y < 50 else 1900
        if mo and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"
    return None


def _fetch_mfws_prop_types(base_url: str, headers: Dict[str, str], verify_ssl: bool) -> Dict[int, int]:
    """Fetch PropertyDef ID -> DataType map from DMS so Date/Number/Multi-line properties are typed accurately."""
    out: Dict[int, int] = {}
    try:
        rp = requests.get(f"{base_url}/structure/properties.aspx", headers=headers, timeout=10, verify=verify_ssl)
        if rp.status_code == 200 and isinstance(rp.json(), list):
            for p in rp.json():
                if isinstance(p, dict) and p.get("ID") is not None and p.get("DataType") is not None:
                    out[int(p["ID"])] = int(p["DataType"])
    except Exception:
        pass
    return out


def _build_mfws_property_updates(
    doc_type: str,
    extracted_fields: Dict[str, Any],
    mapping: Dict[str, Any],
    search_prop_id: str,
    done_value: str,
    workflow_state_done_id: str,
    status_mode: str = "text",
    prop_types: Optional[Dict[int, int]] = None,
) -> List[Dict[str, Any]]:
    updates: List[Dict[str, Any]] = []
    ptypes = prop_types or {}
    dt_map = mapping.get(doc_type) or mapping.get("*") or mapping.get("default") or {}
    if isinstance(dt_map, dict):
        for ocr_field, prop_id in dt_map.items():
            val = extracted_fields.get(ocr_field)
            if val is None or str(val).strip() == "":
                continue
            try:
                pid = int(prop_id)
            except (TypeError, ValueError):
                continue
            raw_str = str(val).strip()[:4000]
            dtype = ptypes.get(pid, 1)
            if dtype == 5:  # MFDatatypeDate
                iso_d = _parse_iso_date_dms(raw_str)
                if not iso_d:
                    continue  # Skip unparseable date instead of failing entire DMS push
                typed_val: Dict[str, Any] = {"DataType": 5, "Value": iso_d}
            elif dtype == 2:  # MFDatatypeInteger
                digits = re.sub(r"[^\d\-]", "", raw_str)
                if not digits or digits == "-":
                    continue
                typed_val = {"DataType": 2, "Value": int(digits)}
            elif dtype == 3:  # MFDatatypeFloating
                cleaned = re.sub(r"[^0-9.,\-]", "", raw_str).replace(".", "").replace(",", ".")
                try:
                    typed_val = {"DataType": 3, "Value": float(cleaned)}
                except ValueError:
                    continue
            elif dtype == 13:  # MFDatatypeMultiLineText
                typed_val = {"DataType": 13, "Value": raw_str}
            else:
                typed_val = {"DataType": 1, "Value": raw_str}
            updates.append({"PropertyDef": pid, "TypedValue": typed_val})

    st_prop = _make_mfws_status_prop(
        status_mode=status_mode,
        search_prop_id=search_prop_id,
        status_value=done_value,
        workflow_state_done_id=workflow_state_done_id,
    )
    if st_prop:
        updates.append(st_prop)
    return updates


def poll_dms_once(
    process_ocr_fn: Callable[..., Dict[str, Any]],
    actor: str = "dms_connector",
    max_objects: int = 10,
) -> Dict[str, Any]:
    """Pull pending documents from the Enterprise DMS, run OCR, and push metadata back."""
    s = get_system_settings()
    _DMS_STATE["last_poll_at"] = datetime.now(timezone.utc).isoformat()

    try:
        provider, base_url, headers, verify_ssl = _authenticate_dms(s)
    except Exception as exc:
        _DMS_STATE["last_error"] = str(exc)
        return {"ok": False, "processed": 0, "failed": 0, "detail": str(exc)}

    engine_key = str(_cfg_get(s, "dms_engine", "mfiles_engine", "hybrid")).strip() or "hybrid"
    doc_type_cfg = str(_cfg_get(s, "dms_doc_type", "mfiles_doc_type", "auto")).strip() or "auto"
    status_mode = str(_cfg_get(s, "dms_status_mode", "", "text")).strip().lower() or "text"
    search_prop_id = str(_cfg_get(s, "dms_search_property_id", "mfiles_search_property_id", "1099")).strip()
    search_value = str(_cfg_get(s, "dms_search_value", "mfiles_search_value", "Pending")).strip()
    in_progress_value = str(_cfg_get(s, "dms_in_progress_value", "", "")).strip()
    done_value = str(_cfg_get(s, "dms_done_value", "mfiles_done_value", "Done")).strip()
    wf_state_done = str(_cfg_get(s, "dms_workflow_state_done_id", "mfiles_workflow_state_done_id", "")).strip()
    upload_pdf = str(_cfg_get(s, "dms_upload_searchable_pdf", "mfiles_upload_searchable_pdf", "false")).lower() in ("true", "1", "yes")
    mapping = _parse_mapping(_cfg_get(s, "dms_field_mapping_json", "mfiles_field_mapping_json", ""))

    # 1. Search pending documents in DMS
    params: Dict[str, Any] = {"limit": max(1, min(50, int(max_objects)))}
    clean_prop_id = _extract_numeric_id(search_prop_id)
    clean_search_val = _extract_numeric_id(search_value) if status_mode in ("lookup", "workflow_state") else search_value
    if provider == "generic_rest":
        params["status_field"] = search_prop_id
        params["status"] = search_value
        search_url = f"{base_url}/documents"
    else:
        params["o"] = 0  # Document object type
        if status_mode == "workflow_state" and clean_search_val.isdigit():
            params["p39"] = clean_search_val  # PropertyDef 39 = Workflow State
        elif clean_prop_id.isdigit() and clean_search_val:
            params[f"p{clean_prop_id}"] = clean_search_val
        search_url = f"{base_url}/objects.aspx"

    try:
        r_search = requests.get(search_url, headers=headers, params=params, timeout=20, verify=verify_ssl)
        if r_search.status_code != 200:
            q_hint = "&".join(f"{k}={v}" for k, v in params.items())
            msg = (
                f"Pencarian dokumen DMS gagal (HTTP {r_search.status_code}) pada filter ?{q_hint}. "
                f"Pastikan Property ID Status ({clean_prop_id or '39'}) benar ada di Vault DMS dan nilainya ({clean_search_val}) valid."
            )
            _DMS_STATE["last_error"] = msg
            return {"ok": False, "processed": 0, "failed": 0, "detail": msg}
        search_json = r_search.json()
        items = search_json.get("Items") or search_json.get("items") or (search_json if isinstance(search_json, list) else [])
    except Exception as exc:
        _DMS_STATE["last_error"] = str(exc)
        return {"ok": False, "processed": 0, "failed": 0, "detail": f"Gagal mencari dokumen DMS: {exc}"}

    processed = 0
    failed = 0
    synced_log: List[Dict[str, Any]] = []
    prop_types = _fetch_mfws_prop_types(base_url, headers, verify_ssl) if provider != "generic_rest" and items else {}

    for item in items[:max_objects]:
        if provider == "generic_rest":
            obj_id = item.get("id") or item.get("document_id")
            filename = str(item.get("filename") or f"dms_{obj_id}.pdf")
            ext = Path(filename).suffix.lower() or ".pdf"
            if ext not in ALLOWED_EXTS:
                continue
            dl_url = item.get("download_url") or f"{base_url}/documents/{obj_id}/content"
            try:
                r_dl = requests.get(dl_url, headers=headers, timeout=30, verify=verify_ssl)
                if r_dl.status_code != 200 or not r_dl.content:
                    raise RuntimeError(f"Download file DMS gagal (HTTP {r_dl.status_code})")
                ocr_result = process_ocr_fn(
                    filename=filename,
                    raw_bytes=r_dl.content,
                    doc_type=doc_type_cfg,
                    engine_key=engine_key,
                    external_ref_id=f"dms:{obj_id}",
                    actor=actor,
                )
                resolved_dt = str(ocr_result.get("doc_type") or doc_type_cfg or "general").lower()
                p0 = (ocr_result.get("pages") or [{}])[0]
                extracted_fields = dict((p0.get("structured") or {}).get("fields") or {})
                dt_map = mapping.get(resolved_dt) or mapping.get("*") or {}
                meta_payload: Dict[str, Any] = {}
                if isinstance(dt_map, dict) and dt_map:
                    for ocr_f, target_f in dt_map.items():
                        if extracted_fields.get(ocr_f) not in (None, ""):
                            meta_payload[str(target_f)] = str(extracted_fields[ocr_f]).strip()
                else:
                    meta_payload = extracted_fields
                if search_prop_id and done_value:
                    meta_payload[search_prop_id] = done_value
                r_up = requests.patch(
                    f"{base_url}/documents/{obj_id}/metadata",
                    headers=headers,
                    json={"doc_type": resolved_dt, "metadata": meta_payload, "status": done_value},
                    timeout=20,
                    verify=verify_ssl,
                )
                if r_up.status_code not in (200, 201, 204):
                    raise RuntimeError(f"Update metadata DMS gagal (HTTP {r_up.status_code})")
                processed += 1
                _DMS_STATE["total_objects_processed"] += 1
                rec = {
                    "dms_obj_id": obj_id,
                    "filename": filename,
                    "doc_type": resolved_dt,
                    "ocr_document_id": ocr_result.get("document_id"),
                    "properties_pushed": len(meta_payload),
                    "synced_at": datetime.now(timezone.utc).isoformat(),
                }
                synced_log.append(rec)
                _DMS_STATE["recent_synced"] = ([rec] + list(_DMS_STATE["recent_synced"]))[:15]
            except Exception as exc:
                failed += 1
                _DMS_STATE["total_objects_failed"] += 1
                _DMS_STATE["last_error"] = f"Doc #{obj_id} ({filename}): {exc}"
            continue

        # MFWS / Standard Enterprise DMS Object Sync Flow
        obj_ver = item.get("ObjVer") or {}
        obj_type = obj_ver.get("Type", 0)
        obj_id = obj_ver.get("ID")
        ver = obj_ver.get("Version", "latest")
        files = item.get("Files") or []
        if obj_id is None or not files:
            continue

        f0 = files[0]
        file_id = f0.get("ID")
        ext_raw = str(f0.get("Extension") or "").strip().lstrip(".")
        ext = f".{ext_raw.lower()}" if ext_raw else ""
        base_name = str(f0.get("Name") or f"dms_obj_{obj_id}").strip()
        filename = base_name if base_name.lower().endswith(ext) else f"{base_name}{ext}"
        if ext not in ALLOWED_EXTS:
            continue

        try:
            # 2. Download binary file from DMS
            r_dl = requests.get(
                f"{base_url}/objects/{obj_type}/{obj_id}/{ver}/files/{file_id}/content",
                headers=headers,
                timeout=30,
                verify=verify_ssl,
            )
            if r_dl.status_code != 200 or not r_dl.content:
                raise RuntimeError(f"Download file DMS gagal (HTTP {r_dl.status_code})")

            # 2b. Optional: mark object as In Progress (e.g. Lookup ID 5) before running OCR
            if in_progress_value:
                try:
                    ip_prop = _make_mfws_status_prop(
                        status_mode=status_mode,
                        search_prop_id=search_prop_id,
                        status_value=in_progress_value,
                    )
                    if ip_prop:
                        requests.put(
                            f"{base_url}/objects/{obj_type}/{obj_id}/latest/checkedout",
                            headers=headers,
                            json={"Value": 2},
                            timeout=10,
                            verify=verify_ssl,
                        )
                        requests.post(
                            f"{base_url}/objects/{obj_type}/{obj_id}/latest/properties.aspx",
                            headers=headers,
                            json=[ip_prop],
                            timeout=15,
                            verify=verify_ssl,
                        )
                except Exception:
                    pass

            # 3. Run full On-Premise OCR pipeline
            ocr_result = process_ocr_fn(
                filename=filename,
                raw_bytes=r_dl.content,
                doc_type=doc_type_cfg,
                engine_key=engine_key,
                external_ref_id=f"dms:{obj_id}:v{ver}",
                actor=actor,
            )
            resolved_dt = str(ocr_result.get("doc_type") or doc_type_cfg or "general").lower()
            p0 = (ocr_result.get("pages") or [{}])[0]
            extracted_fields = dict((p0.get("structured") or {}).get("fields") or {})

            # 4. Check-Out DMS object (Value: 2 = CheckedOutToMe)
            requests.put(
                f"{base_url}/objects/{obj_type}/{obj_id}/latest/checkedout",
                headers=headers,
                json={"Value": 2},
                timeout=15,
                verify=verify_ssl,
            )

            # 5. Push extracted metadata + status Done back to DMS
            prop_updates = _build_mfws_property_updates(
                doc_type=resolved_dt,
                extracted_fields=extracted_fields,
                mapping=mapping,
                search_prop_id=search_prop_id,
                done_value=done_value,
                workflow_state_done_id=wf_state_done,
                status_mode=status_mode,
                prop_types=prop_types,
            )
            if prop_updates:
                r_prop = requests.post(
                    f"{base_url}/objects/{obj_type}/{obj_id}/latest/properties.aspx",
                    headers=headers,
                    json=prop_updates,
                    timeout=20,
                    verify=verify_ssl,
                )
                if r_prop.status_code not in (200, 201, 204):
                    raise RuntimeError(f"Update metadata DMS gagal (HTTP {r_prop.status_code}): {r_prop.text[:140]}")

            # 6. Optional: Upload Searchable PDF back into DMS object
            if upload_pdf:
                try:
                    pdf_bytes = export_to_searchable_pdf(ocr_result)
                    if pdf_bytes:
                        requests.put(
                            f"{base_url}/objects/{obj_type}/{obj_id}/latest/files/{file_id}/content",
                            headers={**headers, "Content-Type": "application/pdf"},
                            data=pdf_bytes,
                            timeout=30,
                            verify=verify_ssl,
                        )
                except Exception:
                    pass

            # 7. Check-In DMS object (Value: 0 = CheckedIn)
            requests.put(
                f"{base_url}/objects/{obj_type}/{obj_id}/latest/checkedout",
                headers=headers,
                json={"Value": 0},
                timeout=15,
                verify=verify_ssl,
            )

            processed += 1
            _DMS_STATE["total_objects_processed"] += 1
            rec = {
                "dms_obj_id": obj_id,
                "filename": filename,
                "doc_type": resolved_dt,
                "ocr_document_id": ocr_result.get("document_id"),
                "properties_pushed": len(prop_updates),
                "synced_at": datetime.now(timezone.utc).isoformat(),
            }
            synced_log.append(rec)
            _DMS_STATE["recent_synced"] = ([rec] + list(_DMS_STATE["recent_synced"]))[:15]

            write_audit_log(
                actor=actor,
                auth_method="dms_connector",
                action="dms.sync_completed",
                resource_type="document",
                resource_id=str(ocr_result.get("document_id") or obj_id),
                details=rec,
            )
        except Exception as exc:
            failed += 1
            _DMS_STATE["total_objects_failed"] += 1
            _DMS_STATE["last_error"] = f"Obj #{obj_id} ({filename}): {exc}"

    if failed == 0:
        _DMS_STATE["last_error"] = ""

    return {
        "ok": failed == 0,
        "found": len(items),
        "processed": processed,
        "failed": failed,
        "synced": synced_log,
        "detail": f"DMS Auto-Sync selesai: {processed} dokumen berhasil di-OCR & dikirim kembali ke DMS ({failed} gagal).",
    }


def push_document_to_dms(doc: Dict[str, Any], dest_cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Push a finalized/approved OCR document back to the configured Enterprise DMS (called by Workflow Dispatcher)."""
    s = get_system_settings()
    dest = dest_cfg or {}
    provider, base_url, headers, verify_ssl = _authenticate_dms(s)

    ref = str(doc.get("external_ref_id") or "").strip()
    m = re.match(r"^(?:dms|mfiles):(\d+)", ref, re.IGNORECASE)
    if not m:
        return {
            "ok": False,
            "detail": (
                "Dokumen ini tidak memiliki Referensi Objek DMS (external_ref_id='dms:<ID>'). "
                "Push balik otomatis hanya berlaku untuk dokumen yang ditarik dari DMS."
            ),
        }
    obj_id = int(m.group(1))
    resolved_dt = str(doc.get("doc_type") or "general").lower()
    structured = doc.get("structured_data") or {}
    extracted_fields = dict(structured.get("fields") if isinstance(structured.get("fields"), dict) else structured)

    status_mode = str(_cfg_get(s, "dms_status_mode", "", "text")).strip().lower() or "text"
    search_prop_id = str(_cfg_get(s, "dms_search_property_id", "mfiles_search_property_id", "1099")).strip()
    done_value = str(dest.get("done_value") or _cfg_get(s, "dms_done_value", "mfiles_done_value", "Done")).strip()
    wf_state_done = str(_cfg_get(s, "dms_workflow_state_done_id", "mfiles_workflow_state_done_id", "")).strip()
    mapping = _parse_mapping(_cfg_get(s, "dms_field_mapping_json", "mfiles_field_mapping_json", ""))

    if provider == "generic_rest":
        dt_map = mapping.get(resolved_dt) or mapping.get("*") or {}
        meta_payload: Dict[str, Any] = {}
        if isinstance(dt_map, dict) and dt_map:
            for ocr_f, target_f in dt_map.items():
                if extracted_fields.get(ocr_f) not in (None, ""):
                    meta_payload[str(target_f)] = str(extracted_fields[ocr_f]).strip()
        else:
            meta_payload = extracted_fields
        if search_prop_id and done_value:
            meta_payload[search_prop_id] = done_value
        r_up = requests.patch(
            f"{base_url}/documents/{obj_id}/metadata",
            headers=headers,
            json={"doc_type": resolved_dt, "metadata": meta_payload, "status": done_value},
            timeout=20,
            verify=verify_ssl,
        )
        if r_up.status_code not in (200, 201, 204):
            raise RuntimeError(_friendly_http_error(r_up.status_code, r_up.text, r_up.url))
        return {"ok": True, "detail": f"Berhasil kirim {len(meta_payload)} field ke DMS (Doc #{obj_id}) & status '{done_value}'."}

    # Standard Enterprise DMS (MFWS): Check-Out -> Update Properties -> Check-In
    requests.put(
        f"{base_url}/objects/0/{obj_id}/latest/checkedout",
        headers=headers,
        json={"Value": 2},
        timeout=15,
        verify=verify_ssl,
    )
    prop_types = _fetch_mfws_prop_types(base_url, headers, verify_ssl)
    prop_updates = _build_mfws_property_updates(
        doc_type=resolved_dt,
        extracted_fields=extracted_fields,
        mapping=mapping,
        search_prop_id=search_prop_id,
        done_value=done_value,
        workflow_state_done_id=wf_state_done,
        status_mode=status_mode,
        prop_types=prop_types,
    )
    if prop_updates:
        r_prop = requests.post(
            f"{base_url}/objects/0/{obj_id}/latest/properties.aspx",
            headers=headers,
            json=prop_updates,
            timeout=20,
            verify=verify_ssl,
        )
        if r_prop.status_code not in (200, 201, 204):
            raise RuntimeError(_friendly_http_error(r_prop.status_code, r_prop.text, r_prop.url))
    requests.put(
        f"{base_url}/objects/0/{obj_id}/latest/checkedout",
        headers=headers,
        json={"Value": 0},
        timeout=15,
        verify=verify_ssl,
    )
    return {
        "ok": True,
        "detail": f"Berhasil push {len(prop_updates)} property ke DMS (Obj #{obj_id}), status '{done_value}', & Check-In.",
    }


def discover_dms_schema(override: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Auto-discover full DMS Properties, Status Value List items, and Workflow States for 1-Click Auto-Map."""
    cfg = dict(get_system_settings())
    if override:
        for k, v in override.items():
            if v is not None and v != "":
                cfg[k] = v
    try:
        provider, base_url, headers, verify_ssl = _authenticate_dms(cfg)
    except Exception as exc:
        return {"ok": False, "detail": f"Gagal terhubung ke DMS: {exc}"}

    if provider == "generic_rest":
        return {
            "ok": True,
            "provider": provider,
            "properties": [],
            "status_value_lists": [],
            "workflows": [],
            "detail": "Mode Generic DMS REST aktif — gunakan pemetaan nama field JSON secara langsung.",
        }

    properties: List[Dict[str, Any]] = []
    status_value_lists: List[Dict[str, Any]] = []
    workflows: List[Dict[str, Any]] = []

    # 1. Fetch all Property Definitions
    try:
        rp = requests.get(f"{base_url}/structure/properties.aspx", headers=headers, timeout=15, verify=verify_ssl)
        if rp.status_code == 200 and isinstance(rp.json(), list):
            for p in rp.json():
                if not isinstance(p, dict) or p.get("ID") is None:
                    continue
                properties.append(
                    {
                        "id": int(p["ID"]),
                        "name": str(p.get("Name") or ""),
                        "data_type": int(p.get("DataType") or 1),
                        "value_list_id": p.get("ValueList"),
                    }
                )
    except Exception:
        pass

    # 2. Fetch Value List items for lookup properties related to Status / OCR (or configured search_property_id)
    sel_pid = _extract_numeric_id(_cfg_get(cfg, "dms_search_property_id", "mfiles_search_property_id", ""))
    seen_vls = set()
    for p in properties:
        vl_id = p.get("value_list_id")
        if not vl_id or p.get("data_type") not in (9, 10):
            continue
        is_status_prop = (
            (sel_pid.isdigit() and p["id"] == int(sel_pid))
            or any(k in p["name"].lower() for k in ("status", "ocr", "state"))
        )
        if not is_status_prop or vl_id in seen_vls or len(status_value_lists) >= 6:
            continue
        seen_vls.add(vl_id)
        try:
            rv = requests.get(f"{base_url}/valuelists/{vl_id}/items", headers=headers, timeout=10, verify=verify_ssl)
            if rv.status_code == 200:
                vdata = rv.json()
                raw_items = vdata.get("Items") if isinstance(vdata, dict) else vdata
                if isinstance(raw_items, list):
                    items_clean = [
                        {"id": it.get("ID"), "name": str(it.get("Name") or "")}
                        for it in raw_items[:40]
                        if isinstance(it, dict) and it.get("ID") is not None
                    ]
                    if items_clean:
                        status_value_lists.append(
                            {
                                "property_id": p["id"],
                                "property_name": p["name"],
                                "value_list_id": vl_id,
                                "items": items_clean,
                            }
                        )
        except Exception:
            pass

    # 3. Fetch Workflows & States (for Workflow State trigger mode)
    try:
        rw = requests.get(f"{base_url}/structure/workflows.aspx", headers=headers, timeout=10, verify=verify_ssl)
        if rw.status_code == 200 and isinstance(rw.json(), list):
            for wf in rw.json()[:10]:
                if not isinstance(wf, dict) or wf.get("ID") is None:
                    continue
                wf_id = wf["ID"]
                wf_states: List[Dict[str, Any]] = []
                try:
                    rs = requests.get(
                        f"{base_url}/structure/workflows/{wf_id}/states.aspx",
                        headers=headers,
                        timeout=8,
                        verify=verify_ssl,
                    )
                    if rs.status_code == 200 and isinstance(rs.json(), list):
                        wf_states = [
                            {"id": st.get("ID"), "name": str(st.get("Name") or "")}
                            for st in rs.json()[:30]
                            if isinstance(st, dict) and st.get("ID") is not None
                        ]
                except Exception:
                    pass
                workflows.append(
                    {
                        "id": wf_id,
                        "name": str(wf.get("Name") or ""),
                        "states": wf_states,
                    }
                )
    except Exception:
        pass

    return {
        "ok": True,
        "provider": provider,
        "properties": properties,
        "status_value_lists": status_value_lists,
        "workflows": workflows,
        "detail": (
            f"Auto-Discovery DMS berhasil! Ditemukan {len(properties)} Property, "
            f"{len(status_value_lists)} Value List Status, dan {len(workflows)} Workflow siap dipakai."
        ),
    }
