"""Authentication & granular permission dependencies (Session Bearer Token + X-API-Key)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from fastapi import Depends, Header, HTTPException, Request

from app.config import AUTH_REQUIRED
from app.db import (
    DEFAULT_ADMIN_PERMISSIONS,
    DEFAULT_OPERATOR_PERMISSIONS,
    get_user_by_token,
    verify_api_key,
)


@dataclass
class AuthContext:
    actor: str
    role: str
    auth_method: str  # session | api_key | anonymous
    ip_address: str
    permissions: Dict[str, bool] = field(default_factory=dict)
    department: str = "ALL"
    allowed_doc_types: List[str] = field(default_factory=list)

    def has_perm(self, perm_key: str) -> bool:
        if self.role == "admin":
            return bool(self.permissions.get(perm_key, True))
        return bool(self.permissions.get(perm_key, False))

    def can_access_doc_type(self, doc_type: str) -> bool:
        if self.role == "admin" or not self.allowed_doc_types:
            return True
        if "*" in self.allowed_doc_types:
            return True
        return str(doc_type or "general").strip().lower() in self.allowed_doc_types


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def get_current_auth(
    request: Request,
    authorization: Optional[str] = Header(default=None),
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
) -> AuthContext:
    """Validate Bearer session token or X-API-Key header when OCR_AUTH_REQUIRED is enabled."""
    ip = _client_ip(request)

    if x_api_key:
        key_rec = verify_api_key(x_api_key.strip())
        if not key_rec:
            raise HTTPException(status_code=401, detail="API Key tidak valid atau sudah dicabut.")
        return AuthContext(
            actor=f"apikey:{key_rec['name']}",
            role="api",
            auth_method="api_key",
            ip_address=ip,
            permissions=dict(DEFAULT_OPERATOR_PERMISSIONS),
        )

    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    elif request.cookies.get("ocr_session"):
        token = str(request.cookies.get("ocr_session") or "").strip()

    if token:
        user = get_user_by_token(token)
        if not user:
            raise HTTPException(status_code=401, detail="Sesi tidak valid atau sudah kedaluwarsa.")
        return AuthContext(
            actor=user["username"],
            role=user["role"],
            auth_method="session",
            ip_address=ip,
            permissions=user.get("permissions") or {},
            department=str(user.get("department") or "ALL"),
            allowed_doc_types=list(user.get("allowed_doc_types") or []),
        )

    if not AUTH_REQUIRED:
        return AuthContext(
            actor="anonymous",
            role="admin",
            auth_method="anonymous",
            ip_address=ip,
            permissions=dict(DEFAULT_ADMIN_PERMISSIONS),
        )

    raise HTTPException(
        status_code=401,
        detail="Autentikasi diperlukan. Silakan login atau sertakan header X-API-Key.",
    )


def _log_access_denied(auth: AuthContext, reason: str, resource_id: Optional[str] = None) -> None:
    try:
        from app.db import write_audit_log

        write_audit_log(
            actor=auth.actor,
            auth_method=auth.auth_method,
            action="security.access_denied",
            resource_type="access_control",
            resource_id=resource_id,
            ip_address=auth.ip_address,
            status_code=403,
            details={"reason": reason, "role": auth.role},
        )
    except Exception:
        pass


def require_admin(auth: AuthContext = Depends(get_current_auth)) -> AuthContext:
    if auth.role != "admin":
        _log_access_denied(auth, "admin_only_endpoint")
        raise HTTPException(status_code=403, detail="Akses khusus administrator.")
    return auth


def enforce_permission(auth: AuthContext, perm_key: str, label: str = "") -> None:
    if not auth.has_perm(perm_key):
        _log_access_denied(auth, f"missing_permission:{perm_key}")
        detail = f"Anda tidak memiliki izin untuk: {label or perm_key}."
        raise HTTPException(status_code=403, detail=detail)


def enforce_document_access(
    auth: AuthContext, doc: Dict[str, Any], action_label: str = "mengakses"
) -> None:
    """IDOR / Row-Level Access Control: operators can only access their own documents; admins access all."""
    if auth.role == "admin":
        return
    owner = str(doc.get("created_by") or "").strip().lower()
    actor = str(auth.actor or "").strip().lower()
    if owner and actor and owner == actor:
        return
    _log_access_denied(auth, f"idor_document_{action_label}", resource_id=str(doc.get("id") or ""))
    raise HTTPException(
        status_code=403,
        detail=f"Akses ditolak: Anda hanya diperbolehkan {action_label} dokumen milik akun Anda sendiri.",
    )
