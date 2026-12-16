"""Document & preview storage retention engine + PostgreSQL/disk usage monitor."""

from __future__ import annotations

import io
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from PIL import Image

from app.config import BASE_DIR, PREVIEWS_DIR
from app.db import get_conn, get_system_settings, write_audit_log

STORAGE_ROOT = BASE_DIR / "storage"
TMP_DIR = STORAGE_ROOT / "tmp"
HOTFOLDER_DIR = STORAGE_ROOT / "hotfolder"


def _dir_size_bytes(directory: Path) -> tuple[int, int]:
    """Return (file_count, total_bytes) recursively for a directory."""
    if not directory.is_dir():
        return 0, 0
    cnt = 0
    total = 0
    for p in directory.rglob("*"):
        if p.is_file():
            cnt += 1
            try:
                total += p.stat().st_size
            except OSError:
                pass
    return cnt, total


def optimize_preview_bytes(raw_bytes: bytes, max_dim: int = 1400, quality: int = 72) -> bytes:
    """Re-compress preview JPEG cleanly so Drive D storage stays compact (~60-120 KB/doc)."""
    try:
        with Image.open(io.BytesIO(raw_bytes)) as im:
            im = im.convert("RGB")
            w, h = im.size
            if max(w, h) > max_dim:
                scale = max_dim / float(max(w, h))
                im = im.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=quality, optimize=True)
            return buf.getvalue()
    except Exception:
        return raw_bytes


def get_storage_usage() -> Dict[str, Any]:
    """Return live disk storage, Drive D free space, and PostgreSQL database/table sizes."""
    preview_files, preview_bytes = _dir_size_bytes(PREVIEWS_DIR)
    hotfolder_files, hotfolder_bytes = _dir_size_bytes(HOTFOLDER_DIR)
    tmp_files, tmp_bytes = _dir_size_bytes(TMP_DIR)
    total_storage_bytes = preview_bytes + hotfolder_bytes + tmp_bytes

    disk_total_gb = 0.0
    disk_free_gb = 0.0
    disk_used_pct = 0.0
    try:
        du = shutil.disk_usage(BASE_DIR)
        disk_total_gb = round(du.total / (1024 ** 3), 1)
        disk_free_gb = round(du.free / (1024 ** 3), 1)
        disk_used_pct = round((du.used / max(1, du.total)) * 100.0, 1)
    except OSError:
        pass

    settings = {}
    try:
        settings = get_system_settings()
    except Exception:
        pass
    max_storage_mb = int(settings.get("retention_max_storage_mb", 1024))
    max_db_docs = int(settings.get("retention_max_db_documents", 5000))
    hotfolder_days = int(settings.get("retention_hotfolder_days", 7))

    db_size_bytes = 0
    doc_count = 0
    page_count = 0
    audit_count = 0
    oldest_doc_at = None

    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_database_size(current_database()) AS sz")
                db_size_bytes = int(cur.fetchone()["sz"] or 0)
                cur.execute(
                    "SELECT COUNT(*) AS cnt, MIN(created_at) AS oldest FROM ocr_documents"
                )
                r = cur.fetchone()
                doc_count = int(r["cnt"] or 0)
                oldest_doc_at = r["oldest"].isoformat() if r["oldest"] else None
                cur.execute("SELECT COUNT(*) AS cnt FROM ocr_pages")
                page_count = int(cur.fetchone()["cnt"] or 0)
                cur.execute("SELECT COUNT(*) AS cnt FROM audit_logs")
                audit_count = int(cur.fetchone()["cnt"] or 0)
    except Exception:
        pass

    total_storage_mb = round(total_storage_bytes / (1024 * 1024), 2)
    storage_pct = round((total_storage_mb / max_storage_mb) * 100.0, 1) if max_storage_mb > 0 else 0.0
    docs_pct = round((doc_count / max_db_docs) * 100.0, 1) if max_db_docs > 0 else 0.0

    health_status = "Aman"
    if (max_storage_mb > 0 and storage_pct >= 95) or (max_db_docs > 0 and docs_pct >= 95) or disk_used_pct >= 92:
        health_status = "Kritis (Auto-Prune Aktif)"
    elif (max_storage_mb > 0 and storage_pct >= 75) or (max_db_docs > 0 and docs_pct >= 75) or disk_used_pct >= 85:
        health_status = "Peringatan"

    return {
        "preview_files_count": preview_files,
        "preview_size_bytes": preview_bytes,
        "preview_size_mb": round(preview_bytes / (1024 * 1024), 2),
        "hotfolder_files_count": hotfolder_files,
        "hotfolder_size_mb": round(hotfolder_bytes / (1024 * 1024), 2),
        "tmp_files_count": tmp_files,
        "tmp_size_mb": round(tmp_bytes / (1024 * 1024), 2),
        "total_storage_mb": total_storage_mb,
        "db_size_bytes": db_size_bytes,
        "db_size_mb": round(db_size_bytes / (1024 * 1024), 2),
        "documents_count": doc_count,
        "pages_count": page_count,
        "audit_logs_count": audit_count,
        "oldest_document_at": oldest_doc_at,
        "disk_total_gb": disk_total_gb,
        "disk_free_gb": disk_free_gb,
        "disk_used_pct": disk_used_pct,
        "quotas": {
            "max_storage_mb": max_storage_mb,
            "max_db_documents": max_db_docs,
            "hotfolder_retention_days": hotfolder_days,
            "storage_used_pct": storage_pct,
            "docs_used_pct": docs_pct,
        },
        "health_status": health_status,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


def delete_preview_file(doc_id: str) -> int:
    """Delete a single document preview file from disk. Returns bytes freed."""
    path = PREVIEWS_DIR / f"{doc_id}.jpg"
    if not path.is_file():
        return 0
    try:
        sz = path.stat().st_size
        path.unlink()
        return sz
    except OSError:
        return 0


def run_retention_cleanup(
    actor: str = "scheduler",
    auth_method: str = "system",
    ip_address: str = "127.0.0.1",
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Purge expired documents, batches, audit logs, and preview images per system_settings."""
    settings = get_system_settings()
    doc_days = int(settings.get("retention_doc_days", 90))
    preview_days = int(settings.get("retention_preview_days", 30))
    audit_days = int(settings.get("retention_audit_days", 180))
    hotfolder_days = int(settings.get("retention_hotfolder_days", 7))
    max_storage_mb = int(settings.get("retention_max_storage_mb", 1024))
    max_db_docs = int(settings.get("retention_max_db_documents", 5000))

    expired_doc_ids: List[str] = []
    deleted_docs = 0
    quota_pruned_docs = 0
    deleted_batches = 0
    deleted_audits = 0
    deleted_previews = 0
    deleted_tmp_files = 0
    deleted_hotfolder_files = 0
    freed_bytes = 0

    with get_conn() as conn:
        with conn.cursor() as cur:
            # 1. Expired OCR documents — respects per-class retention_days override first, then global retention_doc_days!
            cur.execute("SELECT code, retention_days FROM document_classes")
            class_ret_map = {r["code"]: r["retention_days"] for r in cur.fetchall()}

            cur.execute("SELECT id::text AS id, doc_type, created_at FROM ocr_documents")
            now_utc = datetime.now(timezone.utc)
            for row in cur.fetchall():
                c_days = class_ret_map.get(row["doc_type"])
                effective_days = doc_days if c_days is None else int(c_days)
                if effective_days > 0:
                    age_days = (now_utc - row["created_at"]).total_seconds() / 86400.0
                    if age_days > effective_days:
                        expired_doc_ids.append(row["id"])

            deleted_docs = len(expired_doc_ids)
            if not dry_run and expired_doc_ids:
                cur.execute(
                    "DELETE FROM ocr_documents WHERE id = ANY(%s::uuid[])",
                    (expired_doc_ids,),
                )

            if doc_days > 0:
                cur.execute(
                    """
                    SELECT COUNT(*) AS cnt
                    FROM ocr_batches b
                    WHERE b.created_at < NOW() - (%s || ' days')::interval
                      AND NOT EXISTS (SELECT 1 FROM ocr_documents d WHERE d.batch_id = b.id)
                    """,
                    (str(doc_days),),
                )
                deleted_batches = int(cur.fetchone()["cnt"] or 0)
                if not dry_run and deleted_batches > 0:
                    cur.execute(
                        """
                        DELETE FROM ocr_batches b
                        WHERE b.created_at < NOW() - (%s || ' days')::interval
                          AND NOT EXISTS (SELECT 1 FROM ocr_documents d WHERE d.batch_id = b.id)
                        """,
                        (str(doc_days),),
                    )

            # 2. Expired audit logs
            if audit_days > 0:
                cur.execute(
                    """
                    SELECT COUNT(*) AS cnt
                    FROM audit_logs
                    WHERE created_at < NOW() - (%s || ' days')::interval
                    """,
                    (str(audit_days),),
                )
                deleted_audits = int(cur.fetchone()["cnt"] or 0)
                if not dry_run and deleted_audits > 0:
                    cur.execute(
                        """
                        DELETE FROM audit_logs
                        WHERE created_at < NOW() - (%s || ' days')::interval
                        """,
                        (str(audit_days),),
                    )

            # 2b. Hard DB Row Quota Guard (keeps edited/verified learning docs safest, trims oldest non-golden first)
            if max_db_docs > 0:
                cur.execute("SELECT COUNT(*) AS cnt FROM ocr_documents")
                rem_cnt = int(cur.fetchone()["cnt"] or 0)
                if rem_cnt > max_db_docs:
                    excess = rem_cnt - max_db_docs
                    cur.execute(
                        """
                        SELECT id::text AS id
                        FROM ocr_documents
                        ORDER BY
                            CASE WHEN is_edited = TRUE THEN 1 ELSE 0 END ASC,
                            created_at ASC
                        LIMIT %s
                        """,
                        (excess,),
                    )
                    quota_ids = [r["id"] for r in cur.fetchall()]
                    quota_pruned_docs = len(quota_ids)
                    expired_doc_ids.extend(quota_ids)
                    if not dry_run and quota_ids:
                        cur.execute(
                            "DELETE FROM ocr_documents WHERE id = ANY(%s::uuid[])",
                            (quota_ids,),
                        )

            # 2c. Hard Audit Log Row Cap (never exceed 50,000 rows so PostgreSQL never bloats)
            cur.execute("SELECT COUNT(*) AS cnt FROM audit_logs")
            rem_audits = int(cur.fetchone()["cnt"] or 0)
            if rem_audits > 50000:
                audit_excess = rem_audits - 50000
                deleted_audits += audit_excess
                if not dry_run:
                    cur.execute(
                        """
                        DELETE FROM audit_logs
                        WHERE id IN (
                            SELECT id FROM audit_logs ORDER BY created_at ASC LIMIT %s
                        )
                        """,
                        (audit_excess,),
                    )

            # Fetch remaining valid document IDs to detect orphaned preview files
            cur.execute("SELECT id::text AS id FROM ocr_documents")
            valid_doc_ids = {r["id"] for r in cur.fetchall()}

        if not dry_run:
            conn.commit()

    # 3. Preview image files on disk (expired by preview_days OR linked to deleted/orphan docs)
    now_ts = time.time()
    cutoff_ts = now_ts - (preview_days * 86400) if preview_days > 0 else 0.0
    expired_set = set(expired_doc_ids)

    if PREVIEWS_DIR.is_dir():
        for p in PREVIEWS_DIR.glob("*.jpg"):
            if not p.is_file():
                continue
            stem = p.stem
            try:
                st = p.stat()
            except OSError:
                continue
            is_expired_by_age = preview_days > 0 and st.st_mtime < cutoff_ts
            is_orphan = (stem in expired_set) or (stem not in valid_doc_ids)
            if is_expired_by_age or is_orphan:
                deleted_previews += 1
                freed_bytes += st.st_size
                if not dry_run:
                    try:
                        p.unlink()
                    except OSError:
                        pass

    # 4. Auto-clean stale temp files in storage/tmp (> 1 hour old)
    tmp_cutoff = now_ts - 3600.0
    if TMP_DIR.is_dir():
        for p in TMP_DIR.rglob("*"):
            if not p.is_file():
                continue
            try:
                st = p.stat()
                if st.st_mtime < tmp_cutoff:
                    deleted_tmp_files += 1
                    freed_bytes += st.st_size
                    if not dry_run:
                        p.unlink()
            except OSError:
                pass

    # 5. Auto-clean Hot Folder processed/output/error files older than hotfolder_days
    if hotfolder_days > 0 and HOTFOLDER_DIR.is_dir():
        hf_cutoff = now_ts - (hotfolder_days * 86400.0)
        for sub in ("processed", "output", "error"):
            sub_dir = HOTFOLDER_DIR / sub
            if not sub_dir.is_dir():
                continue
            for p in sub_dir.iterdir():
                if not p.is_file():
                    continue
                try:
                    st = p.stat()
                    if st.st_mtime < hf_cutoff:
                        deleted_hotfolder_files += 1
                        freed_bytes += st.st_size
                        if not dry_run:
                            p.unlink()
                except OSError:
                    pass

    # 6. Hard Disk Storage Quota Guard (if previews + hotfolder > max_storage_mb, trim oldest previews down to 85%)
    if max_storage_mb > 0 and PREVIEWS_DIR.is_dir():
        _, cur_prev_b = _dir_size_bytes(PREVIEWS_DIR)
        _, cur_hf_b = _dir_size_bytes(HOTFOLDER_DIR)
        max_b = max_storage_mb * 1024 * 1024
        target_b = int(max_b * 0.85)
        if (cur_prev_b + cur_hf_b) > max_b:
            need_free = (cur_prev_b + cur_hf_b) - target_b
            prev_files = []
            for p in PREVIEWS_DIR.glob("*.jpg"):
                if p.is_file():
                    try:
                        st = p.stat()
                        prev_files.append((st.st_mtime, st.st_size, p))
                    except OSError:
                        pass
            prev_files.sort(key=lambda x: x[0])  # oldest first
            for _, sz, p in prev_files:
                if need_free <= 0:
                    break
                deleted_previews += 1
                freed_bytes += sz
                need_free -= sz
                if not dry_run:
                    try:
                        p.unlink()
                    except OSError:
                        pass

    summary = {
        "dry_run": dry_run,
        "policy": {
            "retention_enabled": settings.get("retention_enabled", True),
            "retention_doc_days": doc_days,
            "retention_preview_days": preview_days,
            "retention_audit_days": audit_days,
            "retention_hotfolder_days": hotfolder_days,
            "retention_max_storage_mb": max_storage_mb,
            "retention_max_db_documents": max_db_docs,
        },
        "deleted_documents": deleted_docs + quota_pruned_docs,
        "quota_pruned_documents": quota_pruned_docs,
        "deleted_batches": deleted_batches,
        "deleted_audit_logs": deleted_audits,
        "deleted_preview_files": deleted_previews,
        "deleted_tmp_files": deleted_tmp_files,
        "deleted_hotfolder_files": deleted_hotfolder_files,
        "freed_preview_mb": round(freed_bytes / (1024 * 1024), 3),
        "storage_after": get_storage_usage() if not dry_run else None,
        "executed_at": datetime.now(timezone.utc).isoformat(),
    }

    if not dry_run:
        write_audit_log(
            actor=actor,
            auth_method=auth_method,
            action="retention.cleanup",
            resource_type="storage",
            ip_address=ip_address,
            details={
                "deleted_documents": deleted_docs,
                "deleted_preview_files": deleted_previews,
                "deleted_audit_logs": deleted_audits,
                "freed_preview_mb": summary["freed_preview_mb"],
            },
        )

    return summary
