"""Offline Hardware-Bound Enterprise Licensing Engine (Ed25519 Asymmetric, 100% Air-Gapped).

Supports:
- Ed25519 Asymmetric Signatures (Private Key ONLY in Vendor Vault; Public Key embedded on client)
- Pre-Trained Document Packs (`identity_hr`, `finance_tax`, `healthcare`, `legal`, or `*`)
- Granular Quotas (`max_workers`, `max_docs_per_month`, `max_users`, `max_custom_classes`)
- Feature Flags (`workflow_external_export`, `multi_verificator`, `portal_async_api`,
  `imap_hotfolder`, `ldap_sso`, `pii_masking_iso`, `hybrid_ai_llm`)
- Hard Enforcement toggle (`OCR_LICENSE_ENFORCE=true` or Admin setting `license_enforce_strict`)
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import platform
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

# Public key ONLY (safe to ship to client servers; cannot generate licenses)
DEFAULT_VENDOR_PUBLIC_KEY_PEM = (
    "-----BEGIN PUBLIC KEY-----\n"
    "MCowBQYDK2VwAyEAIGLTJMqa9Ttqz94HnQ+mgXp8n1x6e7VPXqwWLsMxouk=\n"
    "-----END PUBLIC KEY-----\n"
)

_LEGACY_HMAC_SECRET = os.getenv(
    "OCR_LICENSE_VENDOR_SECRET",
    "OCR-ONPREM-ENTERPRISE-VENDOR-MASTER-KEY-2026-V1",
).encode("utf-8")

DEFAULT_PRIVATE_KEY_PATH = Path("D:/OCR_Vendor_Vault/vendor_license_private.pem")

# Official Pre-Trained Document Packs Catalog
DOCUMENT_PACKS_CATALOG: Dict[str, Dict[str, Any]] = {
    "identity_hr": {
        "code": "identity_hr",
        "name": "Identitas & HRD",
        "icon": "🪪",
        "description": "KTP, Kartu Keluarga, NPWP, Paspor, SIM, BPJS/KIS, STNK, Slip Gaji, Ijazah.",
        "classes": ["ktp", "kk", "npwp", "paspor", "sim", "bpjs", "kartu_indonesia_sehat", "stnk", "slip_gaji", "ijazah"],
    },
    "finance_tax": {
        "code": "finance_tax",
        "name": "Finance & Pajak",
        "icon": "🧾",
        "description": "Invoice, Faktur Pajak, Kwitansi, PO, Surat Jalan, Rekening Koran.",
        "classes": ["invoice", "faktur_pajak", "kwitansi", "po", "purchase_order", "surat_jalan", "rekening_koran"],
    },
    "healthcare": {
        "code": "healthcare",
        "name": "Medis & Asuransi",
        "icon": "🏥",
        "description": "Kwitansi RS, Resep Dokter, Surat Rujukan, Klaim Asuransi, Hasil Lab.",
        "classes": ["kwitansi_rs", "resep_dokter", "surat_rujukan", "klaim_asuransi", "hasil_lab", "medis"],
    },
    "legal": {
        "code": "legal",
        "name": "Legal & Korporasi",
        "icon": "📜",
        "description": "Akta Perusahaan, NIB, SIUP, Kontrak/NDA, Sertifikat Properti.",
        "classes": ["akta_perusahaan", "nib", "siup", "kontrak", "nda", "sertifikat", "legal"],
    },
}

ALL_FEATURES: List[str] = [
    "workflow_external_export",
    "multi_verificator",
    "portal_async_api",
    "imap_hotfolder",
    "ldap_sso",
    "pii_masking_iso",
    "hybrid_ai_llm",
]

TIER_PRESETS: Dict[str, Dict[str, Any]] = {
    "Starter": {
        "max_workers": 1,
        "max_docs_per_month": 5000,
        "max_users": 5,
        "max_custom_classes": 3,
        "licensed_packs": ["identity_hr"],
        "features": ["pii_masking_iso"],
    },
    "Business": {
        "max_workers": 3,
        "max_docs_per_month": 30000,
        "max_users": 25,
        "max_custom_classes": 15,
        "licensed_packs": ["identity_hr", "finance_tax"],
        "features": [
            "workflow_external_export",
            "multi_verificator",
            "portal_async_api",
            "pii_masking_iso",
            "hybrid_ai_llm",
        ],
    },
    "Enterprise": {
        "max_workers": 16,
        "max_docs_per_month": 0,
        "max_users": 0,
        "max_custom_classes": 0,
        "licensed_packs": ["*"],
        "features": list(ALL_FEATURES),
    },
}


def get_machine_id() -> str:
    """Compute a stable, deterministic offline Hardware ID for this Windows/Linux server."""
    raw = "|".join(
        [
            platform.node() or "host",
            platform.machine() or "arch",
            str(uuid.getnode()),
            platform.system() or "os",
        ]
    )
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest().upper()
    return f"OCR-{digest[:4]}-{digest[4:8]}-{digest[8:12]}-{digest[12:16]}"


def _b64u_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64u_decode(text: str) -> bytes:
    pad = "=" * ((4 - len(text) % 4) % 4)
    return base64.urlsafe_b64decode((text + pad).encode("ascii"))


def _load_public_key() -> Ed25519PublicKey:
    pem = os.getenv("OCR_LICENSE_PUBLIC_KEY_PEM", "").strip() or DEFAULT_VENDOR_PUBLIC_KEY_PEM
    pub = serialization.load_pem_public_key(pem.encode("utf-8"))
    if not isinstance(pub, Ed25519PublicKey):
        raise ValueError("Public key lisensi bukan Ed25519.")
    return pub


def _load_private_key(private_key_path: Optional[Path] = None) -> Ed25519PrivateKey:
    p = Path(private_key_path or os.getenv("OCR_LICENSE_PRIVATE_KEY_PATH") or DEFAULT_PRIVATE_KEY_PATH)
    if not p.is_file():
        raise FileNotFoundError(
            f"Vendor Private Key tidak ditemukan di {p}. Kunci privat hanya disimpan di laptop Vendor."
        )
    priv = serialization.load_pem_private_key(p.read_bytes(), password=None)
    if not isinstance(priv, Ed25519PrivateKey):
        raise ValueError("Private key lisensi bukan Ed25519.")
    return priv


def _resolve_pack_status(
    licensed_packs: List[str],
    allowed_classes: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    norm = [str(p).strip().lower() for p in (licensed_packs or []) if str(p).strip()]
    allow_all_packs = "*" in norm or "all" in norm
    cls_norm = _normalize_class_list(allowed_classes) if allowed_classes is not None else ["*"]
    is_alacarte = "*" not in cls_norm
    cls_set = set(cls_norm)
    out: List[Dict[str, Any]] = []
    for code, meta in DOCUMENT_PACKS_CATALOG.items():
        if is_alacarte:
            matched = [c for c in meta.get("classes", []) if c in cls_set]
            unlocked = len(matched) > 0
            out.append({**meta, "unlocked": unlocked, "matched_classes": matched})
        else:
            out.append({**meta, "unlocked": allow_all_packs or (code in norm)})
    return out


def _normalize_class_list(classes: Optional[List[str]]) -> List[str]:
    if not classes:
        return ["*"]
    out: List[str] = []
    for c in classes:
        val = str(c or "").strip().lower()
        if not val:
            continue
        if val in ("*", "all"):
            return ["*"]
        if val not in out:
            out.append(val)
    return out or ["*"]


def generate_license_key(
    company: str,
    tier: str = "Enterprise",
    machine_id: str = "*",
    expires_at: str = "2027-12-31",
    max_workers: Optional[int] = None,
    max_docs_per_month: Optional[int] = None,
    max_users: Optional[int] = None,
    max_custom_classes: Optional[int] = None,
    licensed_packs: Optional[List[str]] = None,
    allowed_classes: Optional[List[str]] = None,
    features: Optional[List[str]] = None,
    notes: str = "",
    private_key_path: Optional[Path] = None,
) -> str:
    """Sign an offline Ed25519 License Key (`OCR2.<payload>.<signature>`) using Vendor Private Key.

    Supports both Pack-based licensing (`licensed_packs`) and Ala-Carte Per-Class licensing
    (`allowed_classes`, e.g. `["ktp", "kk", "npwp", "paspor"]`).
    """
    priv = _load_private_key(private_key_path)
    preset = TIER_PRESETS.get(tier, TIER_PRESETS["Enterprise"])
    norm_classes = _normalize_class_list(allowed_classes)
    payload = {
        "v": 2,
        "alg": "Ed25519",
        "company": str(company or "Client").strip()[:120],
        "tier": str(tier or "Enterprise").strip()[:40],
        "machine_id": str(machine_id or "*").strip().upper(),
        "expires_at": str(expires_at or "2027-12-31").strip()[:20],
        "max_workers": max(1, int(preset["max_workers"] if max_workers is None else max_workers)),
        "max_docs_per_month": max(0, int(preset["max_docs_per_month"] if max_docs_per_month is None else max_docs_per_month)),
        "max_users": max(0, int(preset["max_users"] if max_users is None else max_users)),
        "max_custom_classes": max(0, int(preset["max_custom_classes"] if max_custom_classes is None else max_custom_classes)),
        "licensed_packs": list(preset["licensed_packs"] if licensed_packs is None else licensed_packs),
        "allowed_classes": norm_classes,
        "features": list(preset["features"] if features is None else features),
        "issued_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "notes": str(notes or "").strip()[:160],
    }
    raw_json = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    p_b64 = _b64u_encode(raw_json)
    sig = priv.sign(p_b64.encode("ascii"))
    return f"OCR2.{p_b64}.{_b64u_encode(sig)}"


def verify_license_key(license_key: str, current_machine_id: Optional[str] = None) -> Dict[str, Any]:
    """Verify an offline Ed25519 (`OCR2.`) or legacy (`OCR1.`) license key."""
    hw_id = (current_machine_id or get_machine_id()).upper()
    key = str(license_key or "").strip()
    if not key:
        return {
            "valid": True,
            "mode": "trial",
            "algorithm": "Ed25519 Asymmetric",
            "status": "Evaluasi / Development Mode",
            "machine_id": hw_id,
            "company": "Internal / Belum Diaktivasi",
            "tier": "Evaluation",
            "expires_at": "Unlimited (Eval)",
            "max_workers": 4,
            "max_docs_per_month": 0,
            "max_users": 0,
            "max_custom_classes": 0,
            "licensed_packs": ["*"],
            "allowed_classes": ["*"],
            "packs_detail": _resolve_pack_status(["*"]),
            "features": list(ALL_FEATURES),
            "days_remaining": None,
            "detail": "Belum ada License Key terpasang. Semua modul & pack terbuka pada mode evaluasi lokal.",
        }

    parts = key.split(".")
    if len(parts) != 3 or parts[0] not in ("OCR2", "OCR1"):
        return {
            "valid": False,
            "mode": "invalid",
            "algorithm": "Ed25519 Asymmetric",
            "status": "Format License Key Tidak Valid",
            "machine_id": hw_id,
            "packs_detail": _resolve_pack_status([]),
            "detail": "Format kunci harus diawali 'OCR2.<payload>.<signature>'.",
        }

    prefix, p_b64, s_b64 = parts
    if prefix == "OCR2":
        alg_label = "Ed25519 Asymmetric (Public Key)"
        try:
            pub = _load_public_key()
            pub.verify(_b64u_decode(s_b64), p_b64.encode("ascii"))
        except Exception:
            return {
                "valid": False,
                "mode": "tampered",
                "algorithm": alg_label,
                "status": "Signature Ed25519 Tidak Valid",
                "machine_id": hw_id,
                "packs_detail": _resolve_pack_status([]),
                "detail": "Tanda tangan kriptografi Ed25519 tidak cocok atau lisensi telah dimodifikasi.",
            }
    else:
        alg_label = "HMAC-SHA256 (Legacy OCR1)"
        expected_sig = _b64u_encode(
            hmac.new(_LEGACY_HMAC_SECRET, p_b64.encode("ascii"), hashlib.sha256).digest()[:24]
        )
        if not hmac.compare_digest(expected_sig, s_b64):
            return {
                "valid": False,
                "mode": "tampered",
                "algorithm": alg_label,
                "status": "Signature Lisensi Tidak Valid",
                "machine_id": hw_id,
                "packs_detail": _resolve_pack_status([]),
                "detail": "License Key tidak cocok atau telah dimodifikasi.",
            }

    try:
        payload = json.loads(_b64u_decode(p_b64).decode("utf-8"))
    except Exception as exc:
        return {
            "valid": False,
            "mode": "corrupt",
            "algorithm": alg_label,
            "status": "Payload Lisensi Rusak",
            "machine_id": hw_id,
            "packs_detail": _resolve_pack_status([]),
            "detail": str(exc),
        }

    bound_id = str(payload.get("machine_id") or "*").upper()
    if bound_id not in ("*", "ANY") and bound_id != hw_id:
        return {
            "valid": False,
            "mode": "hardware_mismatch",
            "algorithm": alg_label,
            "status": "Hardware ID Tidak Cocok",
            "machine_id": hw_id,
            "bound_machine_id": bound_id,
            "company": payload.get("company", ""),
            "tier": payload.get("tier", ""),
            "packs_detail": _resolve_pack_status([]),
            "detail": f"Lisensi ini terikat ke server {bound_id}, bukan {hw_id}.",
        }

    exp_str = str(payload.get("expires_at") or "").strip()
    days_left: Optional[int] = None
    if exp_str and exp_str.lower() not in ("lifetime", "never", "unlimited"):
        try:
            exp_dt = datetime.strptime(exp_str[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
            days_left = (exp_dt - datetime.now(timezone.utc)).days + 1
            if days_left < 0:
                return {
                    "valid": False,
                    "mode": "expired",
                    "algorithm": alg_label,
                    "status": "Lisensi Kedaluwarsa",
                    "machine_id": hw_id,
                    "company": payload.get("company", ""),
                    "tier": payload.get("tier", ""),
                    "expires_at": exp_str,
                    "days_remaining": days_left,
                    "packs_detail": _resolve_pack_status([]),
                    "detail": f"Masa berlaku lisensi berakhir pada {exp_str}. Silakan perpanjang lisensi.",
                }
        except ValueError:
            pass

    raw_packs = payload.get("licensed_packs")
    lic_packs = list(raw_packs) if raw_packs is not None else ["*"]
    lic_classes = _normalize_class_list(payload.get("allowed_classes"))
    lic_feats = list(payload.get("features") or ALL_FEATURES)

    return {
        "valid": True,
        "mode": "licensed",
        "algorithm": alg_label,
        "status": "Aktif & Terverifikasi Offline",
        "machine_id": hw_id,
        "bound_machine_id": bound_id,
        "company": payload.get("company", "Enterprise Client"),
        "tier": payload.get("tier", "Enterprise"),
        "expires_at": exp_str or "Lifetime",
        "issued_at": payload.get("issued_at", ""),
        "max_workers": int(payload.get("max_workers") or 4),
        "max_docs_per_month": int(payload.get("max_docs_per_month") or 0),
        "max_users": int(payload.get("max_users") or 0),
        "max_custom_classes": int(payload.get("max_custom_classes") or 0),
        "licensed_packs": lic_packs,
        "allowed_classes": lic_classes,
        "packs_detail": _resolve_pack_status(lic_packs, lic_classes),
        "features": lic_feats,
        "days_remaining": days_left,
        "notes": payload.get("notes", ""),
        "detail": f"Lisensi {payload.get('tier', 'Enterprise')} ({alg_label}) aktif untuk {payload.get('company', '')}.",
    }


def get_deployment_role() -> str:
    """Return 'client' when deployed at a customer server (OCR_DEPLOYMENT_ROLE=client), else 'vendor'."""
    raw = os.getenv("OCR_DEPLOYMENT_ROLE", "vendor").strip().lower()
    return "client" if raw in ("client", "customer", "prod_client") else "vendor"


def is_enforcement_locked_by_env() -> bool:
    """True when Hard Enforcement is locked by server environment and cannot be turned off via Admin UI."""
    if get_deployment_role() == "client":
        return True
    return os.getenv("OCR_LICENSE_ENFORCE", "").strip().lower() in ("1", "true", "yes")


def is_license_enforcement_active(settings: Optional[Dict[str, Any]] = None) -> bool:
    if is_enforcement_locked_by_env():
        return True
    if settings and str(settings.get("license_enforce_strict", "false")).strip().lower() in ("1", "true", "yes"):
        return True
    return False


def check_license_enforcement() -> tuple[bool, str, Dict[str, Any]]:
    """Check license validity & monthly doc quota when strict enforcement is active."""
    from app.db import get_conn, get_system_settings

    settings = get_system_settings()
    key = str(settings.get("offline_license_key") or "").strip()
    status = verify_license_key(key)
    enforce = is_license_enforcement_active(settings)
    status["enforce_strict"] = enforce
    status["deployment_role"] = get_deployment_role()
    status["enforcement_locked_by_env"] = is_enforcement_locked_by_env()

    # Attach live usage metrics for Admin CMS dashboard
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) AS cnt FROM ocr_documents WHERE date_trunc('month', created_at) = date_trunc('month', NOW())"
                )
                status["docs_used_this_month"] = int((cur.fetchone() or {}).get("cnt") or 0)
                cur.execute("SELECT COUNT(*) AS cnt FROM users WHERE is_active = TRUE")
                status["active_users_count"] = int((cur.fetchone() or {}).get("cnt") or 0)
                cur.execute("SELECT COUNT(*) AS cnt FROM document_classes WHERE is_active = TRUE")
                status["active_classes_count"] = int((cur.fetchone() or {}).get("cnt") or 0)
    except Exception:
        pass

    if not enforce:
        return True, "", status

    if status.get("mode") == "trial":
        return (
            False,
            f"Mode Hard Enforcement aktif: Lisensi resmi belum diaktivasi. Kirim Hardware ID ({status['machine_id']}) ke vendor.",
            status,
        )
    if not status.get("valid"):
        return False, status.get("detail") or "Lisensi tidak valid atau sudah kedaluwarsa.", status

    max_docs = int(status.get("max_docs_per_month") or 0)
    used_docs = int(status.get("docs_used_this_month") or 0)
    if max_docs > 0 and used_docs >= max_docs:
        return (
            False,
            f"Kuota lisensi bulanan tercapai ({used_docs}/{max_docs} dokumen). Hubungi vendor untuk upgrade kuota.",
            status,
        )

    return True, "", status


def check_user_quota_allowed() -> tuple[bool, str]:
    ok, err, st = check_license_enforcement()
    if not st.get("enforce_strict"):
        return True, ""
    if not ok:
        return False, err
    max_u = int(st.get("max_users") or 0)
    cur_u = int(st.get("active_users_count") or 0)
    if max_u > 0 and cur_u >= max_u:
        return False, f"Batas lisensi jumlah User aktif tercapai ({cur_u}/{max_u}). Upgrade paket lisensi untuk menambah user."
    return True, ""


def get_effective_allowed_classes(status: Dict[str, Any]) -> Optional[List[str]]:
    """Return explicit whitelist of allowed class codes when restricted, or None if all classes allowed."""
    if not status.get("enforce_strict"):
        return None
    if not status.get("valid") or status.get("mode") == "trial":
        return []
    allowed_cls = _normalize_class_list(status.get("allowed_classes"))
    if "*" not in allowed_cls:
        return allowed_cls
    packs = [str(p).strip().lower() for p in (status.get("licensed_packs") or ["*"])]
    if "*" in packs or "all" in packs:
        return None
    unlocked: List[str] = []
    for pcode in packs:
        meta = DOCUMENT_PACKS_CATALOG.get(pcode)
        if meta:
            for c in meta.get("classes", []):
                if c not in unlocked:
                    unlocked.append(c)
    return unlocked


def check_class_pack_allowed(doc_type: str, *, allow_auto: bool = True) -> tuple[bool, str]:
    """When Hard Enforcement is active, verify if a document class is unlocked by `allowed_classes` or `licensed_packs`."""
    ok, err, st = check_license_enforcement()
    if not st.get("enforce_strict"):
        return True, ""
    if not ok:
        return False, err
    dt = str(doc_type or "").strip().lower()
    if not dt or (allow_auto and dt == "auto"):
        return True, ""

    # 1. Priority #1: Exact Ala-Carte Per-Class Whitelist (`allowed_classes`)
    allowed_cls = _normalize_class_list(st.get("allowed_classes"))
    if "*" not in allowed_cls:
        if dt in allowed_cls:
            return True, ""
        pretty = ", ".join(c.upper() for c in allowed_cls)
        return (
            False,
            f"Class '{dt.upper()}' tidak termasuk dalam lisensi satuan Anda (Class aktif: {pretty}). Hubungi vendor untuk membuka class ini.",
        )

    # 2. Priority #2: Pack-based Licensing (`licensed_packs`)
    if dt == "general":
        return True, ""
    packs = [str(p).strip().lower() for p in (st.get("licensed_packs") or ["*"])]
    if "*" in packs or "all" in packs:
        return True, ""
    for pcode, meta in DOCUMENT_PACKS_CATALOG.items():
        if dt in meta["classes"]:
            if pcode in packs:
                return True, ""
            return (
                False,
                f"Class '{dt.upper()}' termasuk dalam Pack '{meta['name']}' yang belum aktif di lisensi Anda. Hubungi vendor untuk membuka Pack ini.",
            )
    return True, ""


def filter_classes_by_license(
    classes: List[Dict[str, Any]],
    *,
    active_only: bool = True,
) -> List[Dict[str, Any]]:
    """Filter or annotate document classes according to active Ed25519 license enforcement."""
    ok, _err, st = check_license_enforcement()
    if not st.get("enforce_strict"):
        return [{**c, "license_unlocked": True} for c in classes]

    allowed = get_effective_allowed_classes(st) if ok else []
    if allowed is None:
        return [{**c, "license_unlocked": True} for c in classes]

    allowed_set = set(allowed)
    result: List[Dict[str, Any]] = []
    for c in classes:
        code = str(c.get("code") or "").strip().lower()
        unlocked = code in allowed_set
        if active_only and not unlocked:
            continue
        result.append({**c, "license_unlocked": unlocked})
    return result
