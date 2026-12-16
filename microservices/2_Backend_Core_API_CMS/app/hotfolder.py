"""Zero-click Hot Folder / Auto-Watch Folder ingestion pipeline (100% On-Premise, Drive D).

Monitors a configured local/LAN folder for new PDF or image scans, runs the full OCR +
auto-classification + PostgreSQL save pipeline, exports requested formats (JSON, XLSX,
Searchable PDF) to the output folder, and moves the source file to processed/ or error/.
"""

from __future__ import annotations

import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List

from app.config import ALLOWED_EXTENSIONS, BASE_DIR
from app.db import get_system_settings, write_audit_log
from app.exporters import export_to_json, export_to_searchable_pdf, export_to_xlsx

DEFAULT_HOTFOLDER_ROOT = BASE_DIR / "storage" / "hotfolder"
DEFAULT_INBOX_DIR = DEFAULT_HOTFOLDER_ROOT / "inbox"
DEFAULT_OUTPUT_DIR = DEFAULT_HOTFOLDER_ROOT / "output"
DEFAULT_PROCESSED_DIR = DEFAULT_HOTFOLDER_ROOT / "processed"
DEFAULT_ERROR_DIR = DEFAULT_HOTFOLDER_ROOT / "error"

_LAST_RUN_STATE: Dict[str, Any] = {
    "last_scan_at": None,
    "last_processed_count": 0,
    "last_error_count": 0,
    "recent_files": [],
}


def ensure_hotfolder_dirs(
    inbox_dir: Path | None = None,
    output_dir: Path | None = None,
) -> Dict[str, Path]:
    """Ensure inbox, output, processed, and error directories exist on Drive D."""
    inbox = Path(inbox_dir) if inbox_dir else DEFAULT_INBOX_DIR
    output = Path(output_dir) if output_dir else DEFAULT_OUTPUT_DIR
    root = inbox.parent
    processed = root / "processed"
    error = root / "error"
    for d in (inbox, output, processed, error):
        d.mkdir(parents=True, exist_ok=True)
    return {
        "inbox": inbox,
        "output": output,
        "processed": processed,
        "error": error,
    }


def _count_files(directory: Path) -> int:
    if not directory.is_dir():
        return 0
    return sum(1 for p in directory.iterdir() if p.is_file() and not p.name.startswith("."))


def get_hotfolder_status() -> Dict[str, Any]:
    """Return current Hot Folder configuration, queue counts, and last run telemetry."""
    settings = get_system_settings()
    enabled = str(settings.get("hotfolder_enabled", "false")).lower() == "true"
    inbox_str = str(settings.get("hotfolder_inbox_dir") or DEFAULT_INBOX_DIR)
    output_str = str(settings.get("hotfolder_output_dir") or DEFAULT_OUTPUT_DIR)
    poll_sec = max(5, int(settings.get("hotfolder_poll_seconds", 15)))
    formats = str(settings.get("hotfolder_export_formats") or "json,xlsx,pdf")

    dirs = ensure_hotfolder_dirs(Path(inbox_str), Path(output_str))
    return {
        "enabled": enabled,
        "inbox_dir": str(dirs["inbox"]),
        "output_dir": str(dirs["output"]),
        "processed_dir": str(dirs["processed"]),
        "error_dir": str(dirs["error"]),
        "poll_seconds": poll_sec,
        "export_formats": formats,
        "counts": {
            "inbox_pending": _count_files(dirs["inbox"]),
            "processed": _count_files(dirs["processed"]),
            "output": _count_files(dirs["output"]),
            "error": _count_files(dirs["error"]),
        },
        **_LAST_RUN_STATE,
    }


def _safe_move(src: Path, dst_dir: Path) -> Path:
    dst_dir.mkdir(parents=True, exist_ok=True)
    target = dst_dir / src.name
    if target.exists():
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        target = dst_dir / f"{src.stem}_{stamp}{src.suffix}"
    shutil.move(str(src), str(target))
    return target


def scan_hotfolder_once(
    process_file_fn: Callable[[str, bytes], Dict[str, Any]],
    actor: str = "hotfolder_watcher",
    max_files_per_cycle: int = 10,
) -> Dict[str, Any]:
    """Scan inbox once, process ready files via process_file_fn, and export outputs."""
    settings = get_system_settings()
    inbox_str = str(settings.get("hotfolder_inbox_dir") or DEFAULT_INBOX_DIR)
    output_str = str(settings.get("hotfolder_output_dir") or DEFAULT_OUTPUT_DIR)
    formats_raw = str(settings.get("hotfolder_export_formats") or "json,xlsx,pdf")
    formats = {f.strip().lower() for f in formats_raw.split(",") if f.strip()}

    dirs = ensure_hotfolder_dirs(Path(inbox_str), Path(output_str))
    now_ts = time.time()

    candidates: List[Path] = []
    for p in sorted(dirs["inbox"].iterdir(), key=lambda x: x.stat().st_mtime if x.is_file() else 0):
        if not p.is_file():
            continue
        if p.name.startswith((".", "~")) or p.suffix.lower() in (".tmp", ".part", ".crdownload"):
            continue
        if p.suffix.lower() not in ALLOWED_EXTENSIONS:
            continue
        try:
            st = p.stat()
            # Wait at least 2 seconds after last write so scanner finishes flushing file
            if st.st_size <= 0 or (now_ts - st.st_mtime) < 1.5:
                continue
        except OSError:
            continue
        candidates.append(p)
        if len(candidates) >= max_files_per_cycle:
            break

    processed_items: List[Dict[str, Any]] = []
    error_items: List[Dict[str, Any]] = []

    for fpath in candidates:
        try:
            raw_bytes = fpath.read_bytes()
            result = process_file_fn(fpath.name, raw_bytes)

            stem = fpath.stem
            doc_id = result.get("document_id") or ""
            short_id = doc_id[:8] if doc_id else datetime.now().strftime("%H%M%S")
            out_prefix = dirs["output"] / f"{stem}_{short_id}"

            written_outputs: List[str] = []
            if "json" in formats:
                out_json = Path(f"{out_prefix}.json")
                # Strip heavy base64 preview before saving JSON to keep Drive D lean
                lean_result = dict(result)
                lean_pages = []
                for pg in result.get("pages", []):
                    pg_copy = {k: v for k, v in pg.items() if k != "preview_base64"}
                    lean_pages.append(pg_copy)
                lean_result["pages"] = lean_pages
                out_json.write_bytes(export_to_json(lean_result))
                written_outputs.append(out_json.name)

            if "xlsx" in formats:
                out_xlsx = Path(f"{out_prefix}.xlsx")
                out_xlsx.write_bytes(export_to_xlsx(result))
                written_outputs.append(out_xlsx.name)

            if "pdf" in formats:
                out_pdf = Path(f"{out_prefix}_searchable.pdf")
                out_pdf.write_bytes(export_to_searchable_pdf(result))
                written_outputs.append(out_pdf.name)

            _safe_move(fpath, dirs["processed"])
            item_info = {
                "filename": fpath.name,
                "doc_type": result.get("doc_type", "general"),
                "document_id": doc_id,
                "outputs": written_outputs,
                "status": "ok",
                "processed_at": datetime.now(timezone.utc).isoformat(),
            }
            processed_items.append(item_info)
        except Exception as exc:
            try:
                _safe_move(fpath, dirs["error"])
            except Exception:
                pass
            error_items.append({"filename": fpath.name, "error": str(exc)})

    _LAST_RUN_STATE["last_scan_at"] = datetime.now(timezone.utc).isoformat()
    _LAST_RUN_STATE["last_processed_count"] = len(processed_items)
    _LAST_RUN_STATE["last_error_count"] = len(error_items)
    if processed_items:
        _LAST_RUN_STATE["recent_files"] = (processed_items + _LAST_RUN_STATE["recent_files"])[:20]
        write_audit_log(
            actor=actor,
            auth_method="system",
            action="hotfolder.process",
            resource_type="hotfolder",
            details={
                "processed": len(processed_items),
                "errors": len(error_items),
                "files": [x["filename"] for x in processed_items],
            },
        )

    return {
        "scanned": len(candidates),
        "processed": len(processed_items),
        "errors": len(error_items),
        "items": processed_items,
        "error_items": error_items,
    }
