"""On-Premise Email / IMAP Inbox Watcher (100% Stdlib, Air-Gapped LAN Mail Server).

Connects to internal Exchange / Zimbra / Dovecot / IMAP servers over LAN, pulls unseen
emails with PDF/Image attachments, feeds them into the OCR + STP Workflow pipeline,
and marks processed emails as seen.
"""

from __future__ import annotations

import email
import imaplib
from datetime import datetime, timezone
from email.header import decode_header
from pathlib import Path
from typing import Any, Callable, Dict, List

from app.db import get_system_settings, write_audit_log

ALLOWED_EXTS = {".pdf", ".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp"}

_IMAP_STATE: Dict[str, Any] = {
    "last_poll_at": None,
    "last_error": "",
    "total_emails_processed": 0,
    "total_attachments_processed": 0,
}


def _decode_mime_str(raw_val: Any) -> str:
    if not raw_val:
        return ""
    parts = decode_header(str(raw_val))
    out: List[str] = []
    for text, enc in parts:
        if isinstance(text, bytes):
            out.append(text.decode(enc or "utf-8", errors="replace"))
        else:
            out.append(str(text))
    return "".join(out).strip()


def _connect_imap(cfg: Dict[str, Any]) -> imaplib.IMAP4:
    host = str(cfg.get("imap_host") or "").strip()
    port = int(cfg.get("imap_port") or 993)
    use_ssl = str(cfg.get("imap_use_ssl", "true")).lower() in ("true", "1", "yes")
    user = str(cfg.get("imap_username") or "").strip()
    pwd = str(cfg.get("imap_password") or "")
    if not host or not user:
        raise ValueError("Host IMAP dan Username Email wajib diisi.")
    conn: imaplib.IMAP4
    if use_ssl:
        conn = imaplib.IMAP4_SSL(host, port, timeout=15)
    else:
        conn = imaplib.IMAP4(host, port, timeout=15)
    conn.login(user, pwd)
    return conn


def get_imap_status() -> Dict[str, Any]:
    s = get_system_settings()
    return {
        "enabled": str(s.get("imap_enabled", "false")).lower() in ("true", "1", "yes"),
        "host": str(s.get("imap_host") or ""),
        "port": int(s.get("imap_port") or 993),
        "use_ssl": str(s.get("imap_use_ssl", "true")).lower() in ("true", "1", "yes"),
        "username": str(s.get("imap_username") or ""),
        "has_password": bool(s.get("imap_password")),
        "folder": str(s.get("imap_folder") or "INBOX"),
        "poll_seconds": int(s.get("imap_poll_seconds") or 60),
        "mark_seen": str(s.get("imap_mark_seen", "true")).lower() in ("true", "1", "yes"),
        **_IMAP_STATE,
    }


def test_imap_connection(override: Dict[str, Any] | None = None) -> Dict[str, Any]:
    cfg = dict(get_system_settings())
    if override:
        for k, v in override.items():
            if v is not None and v != "":
                cfg[k] = v
    folder = str(cfg.get("imap_folder") or "INBOX").strip() or "INBOX"
    try:
        conn = _connect_imap(cfg)
        try:
            typ, data = conn.select(folder, readonly=True)
            if typ != "OK":
                return {"ok": False, "detail": f"Login berhasil, tetapi folder '{folder}' tidak ditemukan."}
            msg_count = int(data[0].decode("utf-8", errors="ignore") or 0) if data and data[0] else 0
            _, unseen_data = conn.search(None, "UNSEEN")
            unseen_count = len(unseen_data[0].split()) if unseen_data and unseen_data[0] else 0
            return {
                "ok": True,
                "detail": f"Terkoneksi ke {cfg.get('imap_host')}:{cfg.get('imap_port')} ({folder}: {msg_count} email, {unseen_count} belum dibaca).",
            }
        finally:
            try:
                conn.logout()
            except Exception:
                pass
    except Exception as exc:
        return {"ok": False, "detail": str(exc)}


def poll_imap_once(
    process_fn: Callable[[str, bytes], Dict[str, Any]],
    actor: str = "imap_watcher",
    max_emails: int = 10,
) -> Dict[str, Any]:
    """Pull unseen emails with valid document attachments and pass them to `process_fn`."""
    cfg = get_system_settings()
    folder = str(cfg.get("imap_folder") or "INBOX").strip() or "INBOX"
    mark_seen = str(cfg.get("imap_mark_seen", "true")).lower() in ("true", "1", "yes")
    _IMAP_STATE["last_poll_at"] = datetime.now(timezone.utc).isoformat()

    processed_emails = 0
    processed_files: List[Dict[str, Any]] = []
    errors: List[str] = []

    try:
        conn = _connect_imap(cfg)
    except Exception as exc:
        _IMAP_STATE["last_error"] = str(exc)
        return {"ok": False, "detail": str(exc), "processed_emails": 0, "processed_files": []}

    try:
        typ, _ = conn.select(folder, readonly=not mark_seen)
        if typ != "OK":
            raise ValueError(f"Gagal membuka folder IMAP '{folder}'.")
        typ, data = conn.search(None, "UNSEEN")
        if typ != "OK" or not data or not data[0]:
            _IMAP_STATE["last_error"] = ""
            return {"ok": True, "detail": "Tidak ada email baru (UNSEEN).", "processed_emails": 0, "processed_files": []}

        msg_ids = data[0].split()[:max_emails]
        for mid in msg_ids:
            try:
                ftyp, mdata = conn.fetch(mid, "(RFC822)")
                if ftyp != "OK" or not mdata or not isinstance(mdata[0], tuple):
                    continue
                msg = email.message_from_bytes(mdata[0][1])
                subj = _decode_mime_str(msg.get("Subject"))
                sender = _decode_mime_str(msg.get("From"))
                found_att = 0

                for part in msg.walk():
                    if part.get_content_maintype() == "multipart":
                        continue
                    fname = _decode_mime_str(part.get_filename())
                    if not fname:
                        continue
                    ext = Path(fname).suffix.lower()
                    if ext not in ALLOWED_EXTS:
                        continue
                    payload = part.get_payload(decode=True)
                    if not payload:
                        continue
                    found_att += 1
                    res = process_fn(fname, payload)
                    processed_files.append(
                        {
                            "filename": fname,
                            "subject": subj[:100],
                            "sender": sender[:100],
                            "document_id": res.get("document_id"),
                            "doc_type": res.get("doc_type"),
                        }
                    )
                    _IMAP_STATE["total_attachments_processed"] += 1

                if found_att > 0:
                    processed_emails += 1
                    _IMAP_STATE["total_emails_processed"] += 1
                    if mark_seen:
                        conn.store(mid, "+FLAGS", "\\Seen")
            except Exception as exc:
                errors.append(str(exc))

        _IMAP_STATE["last_error"] = "; ".join(errors[:3]) if errors else ""
        if processed_files:
            write_audit_log(
                actor=actor,
                auth_method="imap",
                action="imap.poll_processed",
                resource_type="imap_watcher",
                details={"emails": processed_emails, "attachments": len(processed_files), "errors": len(errors)},
            )
        return {
            "ok": True,
            "processed_emails": processed_emails,
            "processed_files": processed_files,
            "errors": errors,
            "detail": f"Memproses {len(processed_files)} lampiran dari {processed_emails} email.",
        }
    finally:
        try:
            conn.logout()
        except Exception:
            pass
