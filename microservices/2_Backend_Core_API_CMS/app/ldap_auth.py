"""On-Premise LDAP / Active Directory Authentication Helper (100% Air-Gapped LAN).

Supports optional `ldap3` package when installed, and graceful TCP reachability check
plus clear diagnostics when testing connectivity against corporate Active Directory.
"""

from __future__ import annotations

import socket
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from app.db import get_system_settings


def get_ldap_config(override: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    s = get_system_settings()
    cfg = {
        "ldap_enabled": str(s.get("ldap_enabled", "false")).lower() in ("true", "1", "yes"),
        "ldap_server_url": str(s.get("ldap_server_url") or "").strip(),
        "ldap_base_dn": str(s.get("ldap_base_dn") or "").strip(),
        "ldap_user_dn_template": str(s.get("ldap_user_dn_template") or "{username}@corp.local").strip(),
        "ldap_default_role": str(s.get("ldap_default_role") or "operator").strip().lower(),
        "ldap_default_department": str(s.get("ldap_default_department") or "Umum").strip(),
    }
    if override:
        for k, v in override.items():
            if v is not None:
                cfg[k] = v
    return cfg


def _parse_ldap_host_port(server_url: str) -> tuple[str, int, bool]:
    raw = str(server_url or "").strip()
    if not raw:
        raise ValueError("Server URL LDAP wajib diisi (mis. ldap://192.168.1.10:389).")
    if "://" not in raw:
        raw = f"ldap://{raw}"
    parsed = urlparse(raw)
    use_ssl = parsed.scheme.lower() == "ldaps"
    host = parsed.hostname or ""
    port = parsed.port or (636 if use_ssl else 389)
    if not host:
        raise ValueError("Host LDAP tidak valid.")
    return host, port, use_ssl


def test_ldap_connection(override: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cfg = get_ldap_config(override)
    try:
        host, port, use_ssl = _parse_ldap_host_port(cfg["ldap_server_url"])
    except ValueError as exc:
        return {"ok": False, "detail": str(exc)}

    try:
        with socket.create_connection((host, port), timeout=5):
            pass
    except Exception as exc:
        return {"ok": False, "detail": f"Gagal terhubung TCP ke {host}:{port} — {exc}"}

    try:
        import ldap3  # type: ignore

        srv = ldap3.Server(host, port=port, use_ssl=use_ssl, connect_timeout=5)
        conn = ldap3.Connection(srv, auto_bind=False)
        conn.open()
        conn.unbind()
        return {"ok": True, "detail": f"Koneksi LDAP/AD berhasil ke {host}:{port} (ldap3 aktif)."}
    except ImportError:
        return {
            "ok": True,
            "detail": f"Port LDAP {host}:{port} dapat dijangkau. (Install paket offline 'ldap3' untuk bind autentikasi penuh).",
        }
    except Exception as exc:
        return {"ok": False, "detail": f"Handshake LDAP gagal: {exc}"}


def authenticate_via_ldap(username: str, password: str) -> Optional[Dict[str, Any]]:
    """Attempt on-premise LDAP/AD bind when enabled. Returns user profile dict on success, None otherwise."""
    cfg = get_ldap_config()
    if not cfg["ldap_enabled"] or not cfg["ldap_server_url"] or not username or not password:
        return None
    try:
        import ldap3  # type: ignore
    except ImportError:
        return None

    try:
        host, port, use_ssl = _parse_ldap_host_port(cfg["ldap_server_url"])
        tpl = cfg["ldap_user_dn_template"] or "{username}"
        bind_dn = tpl.replace("{username}", username.strip()).replace("{base_dn}", cfg["ldap_base_dn"])
        srv = ldap3.Server(host, port=port, use_ssl=use_ssl, connect_timeout=6)
        conn = ldap3.Connection(srv, user=bind_dn, password=password, auto_bind=True)
        conn.unbind()
        return {
            "username": username.strip(),
            "role": cfg["ldap_default_role"] if cfg["ldap_default_role"] in ("admin", "operator") else "operator",
            "department": cfg["ldap_default_department"] or "Umum",
            "auth_source": "ldap",
        }
    except Exception:
        return None
