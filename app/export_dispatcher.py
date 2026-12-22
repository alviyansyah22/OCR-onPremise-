"""Universal Dynamic Export Destination Dispatcher (100% On-Premise / Offline).

Supports dispatching OCR documents from any Workflow to:
1. SQL Databases (PostgreSQL / SQLite) — Full Visual Column Mapping, Auto-Inspect Table Schema,
   Auto-Type Transformation (Number / Integer / ISO SQL Date / JSON / Boolean), Insert or Upsert,
   strict identifier validation + 100% parameterized queries (zero SQL Injection).
2. Local / Shared Network Folders (Drive D / SMB / NAS) — path traversal protected.
3. External REST API / Webhook (Odoo / SAP / ERP / Laravel / n8n) — SSRF protected.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import psycopg
import requests

from app.exporters import (
    apply_pii_masking_to_result,
    export_to_csv,
    export_to_json,
    export_to_searchable_pdf,
    export_to_txt,
    export_to_xlsx,
    filter_result_fields,
    render_dynamic_filename,
)
from app.security import validate_hotfolder_path, validate_webhook_url

_SQL_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")

_MONTH_ID_MAP = {
    "jan": 1, "januari": 1, "january": 1,
    "feb": 2, "februari": 2, "february": 2, "peb": 2,
    "mar": 3, "maret": 3, "march": 3,
    "apr": 4, "april": 4,
    "mei": 5, "may": 5,
    "jun": 6, "juni": 6, "june": 6,
    "jul": 7, "juli": 7, "july": 7,
    "agu": 8, "ags": 8, "agustus": 8, "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "okt": 10, "oktober": 10, "oct": 10, "october": 10,
    "nov": 11, "november": 11, "nop": 11,
    "des": 12, "desember": 12, "dec": 12, "december": 12,
}


def _safe_sql_ident(name: str, default: str = "ocr_exported_documents") -> str:
    clean = str(name or "").strip() or default
    if not _SQL_IDENT_RE.match(clean):
        raise ValueError(
            f"Identifier SQL '{clean}' tidak valid. Gunakan huruf, angka, dan underscore saja (diawali huruf)."
        )
    return clean


def _parse_number_clean(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = re.sub(r"[^0-9.,\-]", "", str(val).strip())
    if not s or s in ("-", ".", ","):
        return None
    # Handle Indonesian format "1.500.000,50" vs US "1,500,000.50"
    if "." in s and "," in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif s.count(".") >= 2:
        s = s.replace(".", "")
    elif s.count(",") >= 2:
        s = s.replace(",", "")
    elif "." in s and len(s.split(".")[-1]) == 3:
        s = s.replace(".", "")
    elif "," in s:
        s = s.replace(",", ".") if len(s.split(",")[-1]) <= 2 else s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


def _parse_iso_date(val: Any) -> Optional[str]:
    if val is None:
        return None
    s = str(val).strip()
    if not s:
        return None
    # Already YYYY-MM-DD
    m_iso = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})", s)
    if m_iso:
        y, mo, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"
    # DD-MM-YYYY or DD/MM/YYYY
    m_dmy = re.match(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})", s)
    if m_dmy:
        d, mo, y = int(m_dmy.group(1)), int(m_dmy.group(2)), int(m_dmy.group(3))
        if y < 100:
            y += 2000 if y < 70 else 1900
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"
    # DD-Mon-YY or DD Month YYYY (e.g. "31-Mar-22", "31 Maret 2022")
    m_txt = re.match(r"^(\d{1,2})[\s\-/]+([A-Za-z]+)[\s\-/,]+(\d{2,4})", s)
    if m_txt:
        d = int(m_txt.group(1))
        mo = _MONTH_ID_MAP.get(m_txt.group(2).lower())
        y = int(m_txt.group(3))
        if y < 100:
            y += 2000 if y < 70 else 1900
        if mo and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"
    return s


def _transform_sql_value(val: Any, transform: str, default_value: str = "") -> Any:
    t = str(transform or "text").strip().lower()
    if val is None or (isinstance(val, str) and not val.strip()):
        val = default_value if default_value != "" else None
    if val is None:
        return None
    if t == "number":
        return _parse_number_clean(val)
    if t == "integer":
        num = _parse_number_clean(val)
        return int(round(num)) if num is not None else None
    if t == "date":
        return _parse_iso_date(val)
    if t == "boolean":
        low = str(val).strip().lower()
        return low in ("1", "true", "yes", "ya", "ok", "approved")
    if t == "json":
        if isinstance(val, str):
            return val
        return json.dumps(val, ensure_ascii=False, default=str)
    return str(val)


def _extract_source_value(doc: Dict[str, Any], source_field: str) -> Any:
    sf = str(source_field or "").strip()
    if not sf:
        return None
    low = sf.lower()
    if low == "_document_id":
        return str(doc.get("id") or doc.get("document_id") or "")
    if low == "_external_ref_id":
        return str(doc.get("external_ref_id") or "")
    if low == "_filename":
        return str(doc.get("filename") or "")
    if low == "_doc_type":
        return str(doc.get("doc_type") or "general")
    if low == "_avg_confidence":
        return float(doc.get("avg_confidence") or 0.0)
    if low == "_full_text":
        return str(doc.get("full_text") or "")
    if low == "_structured_json":
        return doc.get("structured_data") or {}
    if low == "_exported_by":
        return str(doc.get("_exported_by") or "system")
    if low == "_exported_at":
        return datetime.now(timezone.utc).isoformat()
    if low == "_verification_status":
        return str(doc.get("verification_status") or "")

    # Gather OCR structured fields from structured_data & page 0
    fields: Dict[str, Any] = {}
    if isinstance(doc.get("structured_data"), dict):
        f1 = doc["structured_data"].get("fields")
        if isinstance(f1, dict):
            fields.update(f1)
    for pg in doc.get("pages") or []:
        if isinstance(pg, dict) and isinstance(pg.get("structured"), dict):
            f2 = pg["structured"].get("fields")
            if isinstance(f2, dict):
                for k, v in f2.items():
                    if k not in fields or fields[k] in (None, ""):
                        fields[k] = v

    if sf in fields:
        return fields[sf]
    for k, v in fields.items():
        if str(k).lower() == low:
            return v
    return None


def inspect_sql_table(dest: Dict[str, Any]) -> Dict[str, Any]:
    """Connect to target PostgreSQL/SQLite DB and list tables + exact columns of target table."""
    db_type = str(dest.get("db_type") or "postgresql").strip().lower()
    dsn = str(dest.get("dsn") or "").strip()
    schema_name = _safe_sql_ident(str(dest.get("schema_name") or "public"), default="public")
    raw_table = str(dest.get("table_name") or "").strip()
    table = _safe_sql_ident(raw_table) if raw_table else ""

    if not dsn:
        return {"ok": False, "detail": "Connection String / DSN SQL wajib diisi."}

    try:
        if db_type == "sqlite":
            db_path = Path(validate_hotfolder_path(str(Path(dsn).parent))) / Path(dsn).name
            if not db_path.is_file():
                return {
                    "ok": True,
                    "tables": [],
                    "columns": [],
                    "detail": f"File SQLite '{db_path.name}' belum ada (akan dibuat otomatis saat export).",
                }
            conn = sqlite3.connect(str(db_path), timeout=8)
            try:
                cur = conn.cursor()
                tables = [
                    r[0]
                    for r in cur.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                    ).fetchall()
                ]
                cols: List[Dict[str, Any]] = []
                if table and table in tables:
                    for row in cur.execute(f"PRAGMA table_info({table})").fetchall():
                        cols.append(
                            {
                                "name": row[1],
                                "data_type": row[2] or "TEXT",
                                "nullable": not bool(row[3]),
                                "is_pk": bool(row[5]),
                            }
                        )
                return {
                    "ok": True,
                    "tables": tables,
                    "columns": cols,
                    "detail": (
                        f"Ditemukan {len(cols)} kolom di tabel '{table}'."
                        if cols
                        else f"Terkoneksi! {len(tables)} tabel ditemukan di SQLite."
                    ),
                }
            finally:
                conn.close()

        if db_type in ("postgresql", "postgres"):
            with psycopg.connect(dsn, connect_timeout=8) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT table_name FROM information_schema.tables
                        WHERE table_schema = %s AND table_type = 'BASE TABLE'
                        ORDER BY table_name
                        """,
                        (schema_name,),
                    )
                    tables = [r[0] for r in cur.fetchall()]
                    cols = []
                    if table:
                        cur.execute(
                            """
                            SELECT column_name, data_type, is_nullable
                            FROM information_schema.columns
                            WHERE table_schema = %s AND table_name = %s
                            ORDER BY ordinal_position
                            """,
                            (schema_name, table),
                        )
                        for r in cur.fetchall():
                            cols.append(
                                {
                                    "name": r[0],
                                    "data_type": r[1],
                                    "nullable": r[2] == "YES",
                                    "is_pk": False,
                                }
                            )
            return {
                "ok": True,
                "tables": tables,
                "columns": cols,
                "detail": (
                    f"Ditemukan {len(cols)} kolom di tabel '{schema_name}.{table}'."
                    if cols
                    else f"Terkoneksi ke PostgreSQL! {len(tables)} tabel ditemukan di schema '{schema_name}'."
                ),
            }

        return {"ok": False, "detail": f"Tipe database '{db_type}' tidak didukung."}
    except Exception as exc:
        return {"ok": False, "detail": str(exc)}


def _dispatch_to_sql(dest: Dict[str, Any], doc: Dict[str, Any], dry_test: bool = False) -> Dict[str, Any]:
    db_type = str(dest.get("db_type") or "postgresql").strip().lower()
    dsn = str(dest.get("dsn") or "").strip()
    schema_name = _safe_sql_ident(str(dest.get("schema_name") or "public"), default="public")
    table = _safe_sql_ident(str(dest.get("table_name") or "ocr_exported_documents"))
    auto_create = bool(dest.get("auto_create_table", True))
    write_mode = str(dest.get("write_mode") or "upsert").strip().lower()
    conflict_col_raw = str(dest.get("conflict_column") or "").strip()
    conflict_col = _safe_sql_ident(conflict_col_raw) if conflict_col_raw else ""
    raw_mapping = dest.get("column_mapping") or []

    if not dsn:
        raise ValueError("Connection String / DSN SQL wajib diisi.")

    # Build mapped columns & values if user configured explicit column_mapping
    mapped_cols: List[str] = []
    mapped_vals: List[Any] = []
    mapped_types: List[str] = []
    if isinstance(raw_mapping, list):
        for m in raw_mapping:
            if not isinstance(m, dict):
                continue
            tcol_raw = str(m.get("target_column") or "").strip()
            sfield = str(m.get("source_field") or "").strip()
            if not tcol_raw or not sfield:
                continue
            tcol = _safe_sql_ident(tcol_raw)
            tr = str(m.get("transform") or "text").strip().lower()
            dval = str(m.get("default_value") or "")
            raw_v = _extract_source_value(doc, sfield)
            mapped_cols.append(tcol)
            mapped_vals.append(_transform_sql_value(raw_v, tr, dval))
            mapped_types.append(tr)

    use_custom_map = len(mapped_cols) > 0

    if db_type == "sqlite":
        db_path = Path(validate_hotfolder_path(str(Path(dsn).parent))) / Path(dsn).name
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), timeout=10)
        try:
            cur = conn.cursor()
            if dry_test:
                cur.execute("SELECT 1")
                return {"ok": True, "detail": f"Koneksi SQLite berhasil ({db_path.name})."}
            if use_custom_map:
                if auto_create:
                    col_defs = []
                    for c, t in zip(mapped_cols, mapped_types):
                        sql_t = "REAL" if t == "number" else ("INTEGER" if t == "integer" else "TEXT")
                        pk_s = " PRIMARY KEY" if (conflict_col and c == conflict_col) else ""
                        col_defs.append(f"{c} {sql_t}{pk_s}")
                    cur.execute(f"CREATE TABLE IF NOT EXISTS {table} ({', '.join(col_defs)})")
                verb = "INSERT OR REPLACE" if write_mode == "upsert" else "INSERT"
                placeholders = ", ".join(["?"] * len(mapped_cols))
                cur.execute(
                    f"{verb} INTO {table} ({', '.join(mapped_cols)}) VALUES ({placeholders})",
                    tuple(mapped_vals),
                )
            else:
                doc_id = str(doc.get("id") or doc.get("document_id") or "")
                if auto_create:
                    cur.execute(
                        f"""
                        CREATE TABLE IF NOT EXISTS {table} (
                            document_id TEXT PRIMARY KEY, filename TEXT, doc_type TEXT,
                            avg_confidence REAL, exported_by TEXT, exported_at TEXT,
                            structured_json TEXT, full_text TEXT
                        )
                        """
                    )
                cur.execute(
                    f"""
                    INSERT OR REPLACE INTO {table} (
                        document_id, filename, doc_type, avg_confidence,
                        exported_by, exported_at, structured_json, full_text
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        doc_id,
                        str(doc.get("filename") or "document"),
                        str(doc.get("doc_type") or "general"),
                        float(doc.get("avg_confidence") or 0.0),
                        str(doc.get("_exported_by") or "system"),
                        datetime.now(timezone.utc).isoformat(),
                        json.dumps(doc.get("structured_data") or {}, ensure_ascii=False, default=str),
                        str(doc.get("full_text") or ""),
                    ),
                )
            conn.commit()
            return {
                "ok": True,
                "detail": f"Tersimpan ke SQLite '{table}' ({len(mapped_cols) if use_custom_map else 8} kolom terpetakan).",
            }
        finally:
            conn.close()

    if db_type in ("postgresql", "postgres"):
        fq_table = f"{schema_name}.{table}"
        with psycopg.connect(dsn, connect_timeout=8) as conn:
            with conn.cursor() as cur:
                if dry_test:
                    cur.execute("SELECT 1")
                    return {"ok": True, "detail": f"Koneksi PostgreSQL berhasil (target: {fq_table})."}
                if use_custom_map:
                    if auto_create:
                        col_defs = []
                        for c, t in zip(mapped_cols, mapped_types):
                            sql_t = (
                                "DOUBLE PRECISION" if t == "number"
                                else "INTEGER" if t == "integer"
                                else "DATE" if t == "date"
                                else "BOOLEAN" if t == "boolean"
                                else "JSONB" if t == "json"
                                else "TEXT"
                            )
                            pk_s = " PRIMARY KEY" if (conflict_col and c == conflict_col) else ""
                            col_defs.append(f"{c} {sql_t}{pk_s}")
                        cur.execute(f"CREATE TABLE IF NOT EXISTS {fq_table} ({', '.join(col_defs)})")
                    placeholders = ", ".join(
                        ["%s::jsonb" if t == "json" else "%s" for t in mapped_types]
                    )
                    sql = f"INSERT INTO {fq_table} ({', '.join(mapped_cols)}) VALUES ({placeholders})"
                    if write_mode == "upsert" and conflict_col and conflict_col in mapped_cols:
                        updates = [f"{c} = EXCLUDED.{c}" for c in mapped_cols if c != conflict_col]
                        if updates:
                            sql += f" ON CONFLICT ({conflict_col}) DO UPDATE SET {', '.join(updates)}"
                        else:
                            sql += f" ON CONFLICT ({conflict_col}) DO NOTHING"
                    cur.execute(sql, tuple(mapped_vals))
                else:
                    if auto_create:
                        cur.execute(
                            f"""
                            CREATE TABLE IF NOT EXISTS {fq_table} (
                                document_id VARCHAR(80) PRIMARY KEY, filename TEXT, doc_type VARCHAR(80),
                                avg_confidence DOUBLE PRECISION, exported_by VARCHAR(80),
                                exported_at TIMESTAMPTZ DEFAULT NOW(), structured_json JSONB, full_text TEXT
                            )
                            """
                        )
                    cur.execute(
                        f"""
                        INSERT INTO {fq_table} (
                            document_id, filename, doc_type, avg_confidence,
                            exported_by, exported_at, structured_json, full_text
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s)
                        ON CONFLICT (document_id) DO UPDATE SET
                            filename = EXCLUDED.filename, doc_type = EXCLUDED.doc_type,
                            avg_confidence = EXCLUDED.avg_confidence, exported_by = EXCLUDED.exported_by,
                            exported_at = EXCLUDED.exported_at, structured_json = EXCLUDED.structured_json,
                            full_text = EXCLUDED.full_text
                        """,
                        (
                            str(doc.get("id") or doc.get("document_id") or ""),
                            str(doc.get("filename") or "document"),
                            str(doc.get("doc_type") or "general"),
                            float(doc.get("avg_confidence") or 0.0),
                            str(doc.get("_exported_by") or "system"),
                            datetime.now(timezone.utc).isoformat(),
                            json.dumps(doc.get("structured_data") or {}, ensure_ascii=False, default=str),
                            str(doc.get("full_text") or ""),
                        ),
                    )
            conn.commit()
        return {
            "ok": True,
            "detail": f"Berhasil {write_mode} ke PostgreSQL '{fq_table}' ({len(mapped_cols) if use_custom_map else 8} kolom).",
        }

    raise ValueError(f"Tipe database SQL '{db_type}' tidak didukung. Pilih 'postgresql' atau 'sqlite'.")


def _render_safe_subfolder(pattern: str, doc: Dict[str, Any]) -> Path:
    """Render dynamic subfolder pattern like '{doc_type}/{year}/{month}' safely (no '..' traversal)."""
    pat = str(pattern or "").strip()
    if not pat:
        return Path()
    now = datetime.now(timezone.utc)
    tokens = {
        "doc_type": re.sub(r"[^A-Za-z0-9_\-]", "_", str(doc.get("doc_type") or "general").lower()),
        "year": f"{now.year:04d}",
        "month": f"{now.month:02d}",
        "day": f"{now.day:02d}",
        "exported_by": re.sub(r"[^A-Za-z0-9_\-]", "_", str(doc.get("_exported_by") or "system").lower()),
    }
    rendered = pat
    for k, v in tokens.items():
        rendered = rendered.replace("{" + k + "}", v)
    # Strip any traversal or invalid characters per path segment
    parts = []
    for seg in re.split(r"[\\/]+", rendered):
        clean_seg = re.sub(r"[^A-Za-z0-9_\-\. ]", "_", seg).strip(" .")
        if clean_seg and clean_seg not in (".", ".."):
            parts.append(clean_seg)
    return Path(*parts) if parts else Path()


def _dispatch_to_folder(
    dest: Dict[str, Any],
    doc: Dict[str, Any],
    filename_pattern: str = "",
    dry_test: bool = False,
) -> Dict[str, Any]:
    raw_dir = str(dest.get("folder_path") or "").strip()
    if not raw_dir:
        raise ValueError("Path folder tujuan wajib diisi.")
    base_dir = Path(validate_hotfolder_path(raw_dir))
    base_dir.mkdir(parents=True, exist_ok=True)
    if dry_test:
        return {"ok": True, "detail": f"Folder tujuan siap & dapat ditulis: {base_dir}"}

    sub_rel = _render_safe_subfolder(str(dest.get("subfolder_pattern") or ""), doc)
    target_dir = (base_dir / sub_rel) if str(sub_rel) not in ("", ".") else base_dir
    target_dir.mkdir(parents=True, exist_ok=True)

    # Support multi-format list (`formats`) with fallback to single `format`
    raw_fmts = dest.get("formats")
    if isinstance(raw_fmts, list) and raw_fmts:
        fmts = [str(f).strip().lower().lstrip(".") for f in raw_fmts if str(f).strip()]
    else:
        fmts = [str(dest.get("format") or "json").strip().lower().lstrip(".")]
    fmts = list(dict.fromkeys(f for f in fmts if f in ("json", "xlsx", "csv", "txt", "pdf"))) or ["json"]

    eff_pattern = str(dest.get("filename_pattern") or "").strip() or filename_pattern
    raw_stem = Path(str(doc.get("filename") or "document")).stem
    base = render_dynamic_filename(eff_pattern, doc, raw_stem)
    if bool(dest.get("mask_pii")):
        base = f"{base}_masked"

    conflict_policy = str(dest.get("conflict_policy") or "overwrite").strip().lower()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    written_files: List[str] = []
    skipped_files: List[str] = []
    for fmt in fmts:
        suffix = "_searchable.pdf" if fmt == "pdf" else f".{fmt}"
        out_file = target_dir / f"{base}{suffix}"
        if out_file.exists():
            if conflict_policy == "skip":
                skipped_files.append(out_file.name)
                continue
            if conflict_policy == "timestamp":
                out_file = target_dir / f"{base}_{stamp}{suffix}"

        if fmt == "xlsx":
            data = export_to_xlsx(doc)
        elif fmt == "csv":
            data = export_to_csv(doc)
        elif fmt == "txt":
            data = export_to_txt(doc)
        elif fmt == "pdf":
            data = export_to_searchable_pdf(doc)
        else:
            data = export_to_json(doc)
        out_file.write_bytes(data)
        written_files.append(out_file.name)

    rel_display = f"{sub_rel.as_posix()}/" if str(sub_rel) not in ("", ".") else ""
    parts_msg = []
    if written_files:
        parts_msg.append(f"Tersimpan {len(written_files)} file ({', '.join(written_files)}) di {rel_display or base_dir.name}")
    if skipped_files:
        parts_msg.append(f"{len(skipped_files)} dilewati (duplikat)")
    return {"ok": True, "files": written_files, "detail": " • ".join(parts_msg) or "Selesai."}


def _render_custom_json_payload(template_str: str, doc: Dict[str, Any]) -> Any:
    """Render custom JSON template replacing '{{field_name}}' placeholders safely."""
    def _repl(match: re.Match) -> str:
        key = match.group(1).strip()
        val = _extract_source_value(doc, key)
        if val is None:
            return ""
        if isinstance(val, (dict, list)):
            return json.dumps(val, ensure_ascii=False, default=str)
        # Escape string for JSON safety inside quotes
        return str(val).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "")

    rendered = re.sub(r"\{\{\s*([A-Za-z0-9_\-]+)\s*\}\}", _repl, template_str)
    return json.loads(rendered)


def _dispatch_to_webhook(dest: Dict[str, Any], doc: Dict[str, Any], dry_test: bool = False) -> Dict[str, Any]:
    url = str(dest.get("url") or "").strip()
    if not url:
        raise ValueError("URL REST API / Webhook wajib diisi.")
    validate_webhook_url(url)

    method = str(dest.get("method") or "POST").strip().upper()
    if method not in ("POST", "PUT", "PATCH"):
        method = "POST"
    timeout_sec = max(3, min(120, int(dest.get("timeout_seconds") or 15)))
    retries = 0 if dry_test else max(0, min(3, int(dest.get("retry_count") or 0)))

    headers: Dict[str, str] = {"Content-Type": "application/json"}
    # Parse optional extra custom headers JSON
    extra_hdr_raw = str(dest.get("custom_headers_json") or "").strip()
    if extra_hdr_raw:
        try:
            extra_hdrs = json.loads(extra_hdr_raw)
            if isinstance(extra_hdrs, dict):
                for hk, hv in extra_hdrs.items():
                    if str(hk).strip():
                        headers[str(hk).strip()] = str(hv)
        except Exception as exc:
            raise ValueError(f"Format Custom Headers JSON tidak valid: {exc}") from exc

    auth_tuple = None
    auth_type = str(dest.get("auth_type") or "api_key").strip().lower()
    if auth_type == "bearer":
        tok = str(dest.get("auth_header_value") or "").strip()
        if tok:
            headers["Authorization"] = tok if tok.lower().startswith("bearer ") else f"Bearer {tok}"
    elif auth_type == "basic":
        b_user = str(dest.get("auth_username") or "").strip()
        b_pass = str(dest.get("auth_password") or "")
        if b_user:
            auth_tuple = (b_user, b_pass)
    elif auth_type == "api_key":
        hdr_name = str(dest.get("auth_header_name") or "").strip()
        hdr_val = str(dest.get("auth_header_value") or "").strip()
        if hdr_name and hdr_val:
            headers[hdr_name] = hdr_val

    custom_tpl = str(dest.get("payload_template") or "").strip()
    if dry_test:
        payload: Any = {"event": "workflow.export_test", "timestamp": datetime.now(timezone.utc).isoformat()}
    elif custom_tpl:
        try:
            payload = _render_custom_json_payload(custom_tpl, doc)
        except Exception as exc:
            raise ValueError(f"Custom JSON Payload Template tidak valid: {exc}") from exc
    else:
        payload = {
            "event": "workflow.export",
            "document_id": doc.get("id") or doc.get("document_id"),
            "external_ref_id": doc.get("external_ref_id") or "",
            "filename": doc.get("filename"),
            "doc_type": doc.get("doc_type"),
            "avg_confidence": doc.get("avg_confidence"),
            "structured_data": doc.get("structured_data") or {},
            "full_text": doc.get("full_text") or "",
            "exported_at": datetime.now(timezone.utc).isoformat(),
        }

    last_err = ""
    for attempt in range(retries + 1):
        try:
            resp = requests.request(
                method,
                url,
                json=payload,
                headers=headers,
                auth=auth_tuple,
                timeout=timeout_sec,
            )
            ok = 200 <= resp.status_code < 300
            if ok or resp.status_code < 500 or attempt == retries:
                return {
                    "ok": ok,
                    "status_code": resp.status_code,
                    "attempts": attempt + 1,
                    "detail": f"{method} HTTP {resp.status_code}" + ("" if ok else f": {resp.text[:120]}"),
                }
            last_err = f"HTTP {resp.status_code}"
        except Exception as exc:
            last_err = str(exc)
            if attempt == retries:
                return {"ok": False, "attempts": attempt + 1, "detail": last_err}
    return {"ok": False, "detail": last_err or "Gagal mengirim request."}


def test_export_destination(dest: Dict[str, Any]) -> Dict[str, Any]:
    """Verify connectivity/writability of a configured export destination without writing real OCR data."""
    dtype = str(dest.get("type") or "").strip().lower()
    try:
        if dtype == "sql":
            return _dispatch_to_sql(dest, {}, dry_test=True)
        if dtype == "folder":
            return _dispatch_to_folder(dest, {}, dry_test=True)
        if dtype == "webhook":
            return _dispatch_to_webhook(dest, {}, dry_test=True)
        if dtype == "dms":
            from app.dms_connector import test_dms_connection
            return test_dms_connection()
        return {"ok": False, "detail": f"Tipe tujuan '{dtype}' tidak dikenali."}
    except Exception as exc:
        return {"ok": False, "detail": str(exc)}


def dispatch_single_destination(
    dest: Dict[str, Any],
    doc: Dict[str, Any],
    actor: str = "system",
    exp_fields: Optional[List[str]] = None,
    fn_pattern: str = "",
) -> Dict[str, Any]:
    dtype = str(dest.get("type") or "").strip().lower()
    dname = str(dest.get("name") or dtype.upper())
    prepared = filter_result_fields(doc, exp_fields or [])
    if bool(dest.get("mask_pii")):
        prepared = apply_pii_masking_to_result(prepared)
    prepared["_exported_by"] = actor
    try:
        if dtype == "sql":
            r = _dispatch_to_sql(dest, prepared, dry_test=False)
        elif dtype == "folder":
            r = _dispatch_to_folder(dest, prepared, filename_pattern=fn_pattern, dry_test=False)
        elif dtype == "webhook":
            r = _dispatch_to_webhook(dest, prepared, dry_test=False)
        elif dtype == "dms":
            from app.dms_connector import push_document_to_dms
            r = push_document_to_dms(prepared, dest_cfg=dest)
        else:
            r = {"ok": False, "detail": f"Tipe '{dtype}' tidak didukung."}
        return {"name": dname, "type": dtype, **r}
    except Exception as exc:
        return {"name": dname, "type": dtype, "ok": False, "detail": str(exc)}


def dispatch_workflow_exports(
    doc: Dict[str, Any],
    wf_def: Dict[str, Any],
    actor: str = "system",
) -> List[Dict[str, Any]]:
    """Push a finalized document to all enabled export_destinations and persist every attempt to Export Delivery Log."""
    from app.db import create_export_delivery_log

    dests = wf_def.get("export_destinations") or []
    if not dests:
        return []
    exp_fields = wf_def.get("export_fields") or []
    fn_pattern = str(wf_def.get("export_filename_pattern") or "")
    doc_id = str(doc.get("id") or doc.get("document_id") or "")
    ext_ref = str(doc.get("external_ref_id") or "")
    wf_id = wf_def.get("id")
    wf_name = str(wf_def.get("name") or "")

    results: List[Dict[str, Any]] = []
    for dest in dests:
        if not isinstance(dest, dict) or not dest.get("enabled", True):
            continue
        res = dispatch_single_destination(dest, doc, actor=actor, exp_fields=exp_fields, fn_pattern=fn_pattern)
        try:
            lid = create_export_delivery_log(
                document_id=doc_id or None,
                external_ref_id=ext_ref,
                workflow_id=int(wf_id) if wf_id is not None else None,
                workflow_name=wf_name,
                destination_name=res["name"],
                destination_type=res["type"],
                destination_config=dest,
                ok=bool(res.get("ok")),
                detail=str(res.get("detail") or ""),
                actor=actor,
            )
            res["delivery_log_id"] = lid
        except Exception:
            pass
        results.append(res)
    return results


def retry_export_delivery(log_id: int, actor: str = "system") -> Dict[str, Any]:
    """Retry a failed Export Delivery Log item using its saved destination config and current document data."""
    from app.db import get_document, get_export_delivery_log, resolve_workflow_for_doc_type, update_export_delivery_log

    rec = get_export_delivery_log(log_id)
    if not rec:
        return {"ok": False, "detail": "Log pengiriman tidak ditemukan."}
    doc_id = rec.get("document_id")
    if not doc_id:
        return {"ok": False, "detail": "ID dokumen tidak tersedia untuk pengiriman ulang."}
    doc = get_document(doc_id)
    if not doc:
        return {"ok": False, "detail": "Dokumen asal sudah dihapus dari database."}
    wf_def = resolve_workflow_for_doc_type(doc.get("doc_type") or "general")
    dest = dict(rec.get("destination_config") or {})
    if not dest.get("type"):
        dest["type"] = rec.get("destination_type")
    if not dest.get("name"):
        dest["name"] = rec.get("destination_name")

    res = dispatch_single_destination(
        dest,
        doc,
        actor=actor,
        exp_fields=wf_def.get("export_fields") or [],
        fn_pattern=str(wf_def.get("export_filename_pattern") or ""),
    )
    updated = update_export_delivery_log(log_id, ok=bool(res.get("ok")), detail=str(res.get("detail") or ""), actor=actor)
    return {"ok": bool(res.get("ok")), "detail": res.get("detail", ""), "record": updated}
