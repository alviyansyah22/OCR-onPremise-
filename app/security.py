"""Enterprise On-Premise Security Controls (100% Offline):

1. Login Brute-Force Lockout (5 failed attempts -> 15 min temporary lockout)
2. Sliding-Window API Rate Limiter (anti-DoS for heavy OCR endpoints)
3. Magic Bytes File Signature Validator + Anti Image-Bomb (Decompression Bomb) Guard
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import secrets
import threading
import time
from collections import deque
from pathlib import Path
from typing import Deque, Dict, Tuple
from urllib.parse import urlparse

from PIL import Image

from app.config import BASE_DIR

# Cap max decoded image pixels (~40 MP) to prevent Decompression/Image Bomb RAM exhaustion
Image.MAX_IMAGE_PIXELS = 40_000_000

PREVIEW_ENC_MAGIC = b"OCRENC1\x00"
_PREVIEW_KEY_FILE = BASE_DIR / "storage" / ".preview.key"
_PREVIEW_KEY_CACHE: bytes | None = None
_PREVIEW_KEY_LOCK = threading.Lock()


def _get_preview_aes_key() -> bytes:
    """Return 32-byte AES-256 key from env OCR_PREVIEW_ENCRYPTION_KEY or persistent Drive D keyfile."""
    global _PREVIEW_KEY_CACHE
    with _PREVIEW_KEY_LOCK:
        if _PREVIEW_KEY_CACHE is not None:
            return _PREVIEW_KEY_CACHE
        env_key = os.getenv("OCR_PREVIEW_ENCRYPTION_KEY", "").strip()
        if env_key:
            _PREVIEW_KEY_CACHE = hashlib.sha256(env_key.encode("utf-8")).digest()
            return _PREVIEW_KEY_CACHE
        _PREVIEW_KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
        if _PREVIEW_KEY_FILE.is_file():
            raw = _PREVIEW_KEY_FILE.read_bytes().strip()
            if len(raw) >= 32:
                _PREVIEW_KEY_CACHE = hashlib.sha256(raw).digest()
                return _PREVIEW_KEY_CACHE
        generated = secrets.token_hex(32).encode("ascii")
        _PREVIEW_KEY_FILE.write_bytes(generated)
        _PREVIEW_KEY_CACHE = hashlib.sha256(generated).digest()
        return _PREVIEW_KEY_CACHE


def encrypt_preview_bytes(plain_bytes: bytes) -> bytes:
    """Encrypt preview JPEG bytes at rest with AES-256-GCM (magic + 12-byte nonce + ciphertext)."""
    if not plain_bytes or plain_bytes.startswith(PREVIEW_ENC_MAGIC):
        return plain_bytes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    key = _get_preview_aes_key()
    nonce = os.urandom(12)
    ct = AESGCM(key).encrypt(nonce, plain_bytes, PREVIEW_ENC_MAGIC)
    return PREVIEW_ENC_MAGIC + nonce + ct


def decrypt_preview_bytes(disk_bytes: bytes) -> bytes:
    """Decrypt AES-256-GCM preview bytes from disk (transparently passes legacy plain JPEGs)."""
    if not disk_bytes or not disk_bytes.startswith(PREVIEW_ENC_MAGIC):
        return disk_bytes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    key = _get_preview_aes_key()
    nonce = disk_bytes[len(PREVIEW_ENC_MAGIC) : len(PREVIEW_ENC_MAGIC) + 12]
    ct = disk_bytes[len(PREVIEW_ENC_MAGIC) + 12 :]
    return AESGCM(key).decrypt(nonce, ct, PREVIEW_ENC_MAGIC)


def validate_password_strength(password: str) -> None:
    """Enforce corporate strong password policy (>=8 chars, upper, lower, digit, symbol)."""
    pw = str(password or "")
    errors = []
    if len(pw) < 8:
        errors.append("minimal 8 karakter")
    if not re.search(r"[A-Z]", pw):
        errors.append("minimal 1 huruf besar (A-Z)")
    if not re.search(r"[a-z]", pw):
        errors.append("minimal 1 huruf kecil (a-z)")
    if not re.search(r"\d", pw):
        errors.append("minimal 1 angka (0-9)")
    if not re.search(r"[^A-Za-z0-9]", pw):
        errors.append("minimal 1 simbol (!@#$%^&* dll.)")
    if errors:
        raise ValueError("Password terlalu lemah — wajib memenuhi: " + ", ".join(errors) + ".")


_FORBIDDEN_SYSTEM_PREFIXES = (
    "c:\\windows",
    "c:\\program files",
    "c:\\programdata",
    "c:\\users\\default",
    "/etc",
    "/usr",
    "/bin",
    "/sbin",
    "/root",
    "/proc",
    "/sys",
    "/dev",
)


def validate_hotfolder_path(path_str: str) -> str:
    """Prevent OS path traversal or targeting sensitive system directories for Hot Folder."""
    raw = str(path_str or "").strip()
    if not raw:
        return ""
    if ".." in Path(raw).parts:
        raise ValueError("Path Hot Folder tidak boleh mengandung traversal ('..').")
    resolved = str(Path(raw).resolve())
    low = resolved.lower().replace("/", "\\") if os.name == "nt" else resolved.lower()
    for bad in _FORBIDDEN_SYSTEM_PREFIXES:
        b_norm = bad.replace("/", "\\") if os.name == "nt" else bad
        if low == b_norm or low.startswith(b_norm + ("\\" if os.name == "nt" else "/")):
            raise ValueError(
                f"Path Hot Folder '{resolved}' mengarah ke direktori sistem OS yang dilarang demi keamanan."
            )
    return resolved


_BLOCKED_SSRF_PORTS = {22, 23, 25, 135, 139, 445, 1433, 3306, 3389, 5432, 6379, 11434, 27017}
_BLOCKED_SSRF_HOSTS = {"169.254.169.254", "169.254.170.2", "metadata.google.internal"}


def validate_webhook_url(url_str: str) -> str:
    """SSRF Guard for Webhooks: allow only http(s) and block metadata IPs & sensitive internal DB/OS ports."""
    raw = str(url_str or "").strip()
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("URL Webhook harus menggunakan protokol http:// atau https:// yang valid.")
    host_low = parsed.hostname.strip().lower()
    if host_low in _BLOCKED_SSRF_HOSTS:
        raise ValueError(f"Host Webhook '{host_low}' diblokir oleh SSRF Guard.")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if port in _BLOCKED_SSRF_PORTS:
        raise ValueError(
            f"Port Webhook :{port} diblokir oleh SSRF Guard (port layanan internal sensitif seperti PostgreSQL/Redis/SSH/SMB)."
        )
    return raw


class LoginBruteForceGuard:
    """Thread-safe brute-force lockout guard per (ip, username) and per ip."""

    def __init__(self, max_attempts: int = 5, window_sec: int = 900, lockout_sec: int = 900) -> None:
        self.max_attempts = max_attempts
        self.window_sec = window_sec
        self.lockout_sec = lockout_sec
        self._lock = threading.Lock()
        self._failures: Dict[str, Deque[float]] = {}
        self._locked_until: Dict[str, float] = {}

    def _keys(self, ip: str, username: str) -> Tuple[str, str]:
        return (f"user:{(username or '').strip().lower()}", f"ip:{(ip or 'unknown').strip()}")

    def check_locked(self, ip: str, username: str) -> Tuple[bool, int]:
        """Return (is_locked, remaining_seconds)."""
        now = time.time()
        with self._lock:
            for k in self._keys(ip, username):
                until = self._locked_until.get(k, 0.0)
                if until > now:
                    return True, int(until - now) + 1
                if k in self._locked_until:
                    del self._locked_until[k]
        return False, 0

    def record_failure(self, ip: str, username: str) -> Tuple[bool, int, int]:
        """Record a failed login. Returns (newly_locked, attempts_count, remaining_lockout_sec)."""
        now = time.time()
        cutoff = now - self.window_sec
        locked = False
        max_cnt = 0
        with self._lock:
            for k in self._keys(ip, username):
                dq = self._failures.setdefault(k, deque())
                while dq and dq[0] < cutoff:
                    dq.popleft()
                dq.append(now)
                max_cnt = max(max_cnt, len(dq))
                if len(dq) >= self.max_attempts:
                    self._locked_until[k] = now + self.lockout_sec
                    dq.clear()
                    locked = True
        return locked, max_cnt, (self.lockout_sec if locked else 0)

    def record_success(self, ip: str, username: str) -> None:
        with self._lock:
            for k in self._keys(ip, username):
                self._failures.pop(k, None)
                self._locked_until.pop(k, None)


class SlidingWindowRateLimiter:
    """Thread-safe per-IP sliding-window rate limiter for CPU-heavy OCR endpoints."""

    def __init__(self, max_requests: int = 60, window_sec: int = 60) -> None:
        self.max_requests = max(1, int(max_requests))
        self.window_sec = max(1, int(window_sec))
        self._lock = threading.Lock()
        self._hits: Dict[str, Deque[float]] = {}

    def allow(self, key: str) -> Tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        now = time.time()
        cutoff = now - self.window_sec
        with self._lock:
            dq = self._hits.setdefault(key or "unknown", deque())
            while dq and dq[0] < cutoff:
                dq.popleft()
            if len(dq) >= self.max_requests:
                retry = max(1, int(self.window_sec - (now - dq[0])) + 1)
                return False, retry
            dq.append(now)
            return True, 0


def validate_file_magic_bytes(filename: str, raw_bytes: bytes) -> None:
    """Verify binary file signature matches extension and guard against Image Bombs.

    Raises ValueError if file is spoofed, malformed, or exceeds pixel safety limits.
    """
    ext = Path(filename or "").suffix.lower()
    if len(raw_bytes) < 4:
        raise ValueError("File terlalu kecil atau rusak (signature tidak valid).")

    head = raw_bytes[:16]
    is_valid_image_magic = (
        head.startswith(b"\xff\xd8\xff")
        or head.startswith(b"\x89PNG\r\n\x1a\n")
        or (head[:4] == b"RIFF" and head[8:12] == b"WEBP")
        or head.startswith(b"BM")
        or head.startswith(b"II*\x00")
        or head.startswith(b"MM\x00*")
        or head.startswith(b"GIF87a")
        or head.startswith(b"GIF89a")
    )
    valid = False
    if ext == ".pdf":
        # Allow optional leading UTF-8 BOM or whitespace before %PDF-
        valid = b"%PDF-" in raw_bytes[:1024]
    elif ext in (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"):
        # Allow cross-image mismatch (e.g. WhatsApp/web PNG or WEBP saved with .jpg extension)
        # while STILL strictly blocking non-image files (.exe, .html, .php, .zip, etc.)!
        valid = is_valid_image_magic
    else:
        raise ValueError(f"Ekstensi file '{ext}' tidak diizinkan.")

    if not valid:
        raise ValueError(
            f"Signature binary file tidak cocok dengan ekstensi '{ext}'. "
            "Upload ditolak demi keamanan (kemungkinan file rusak atau ekstensi dipalsukan)."
        )

    # Anti Image-Bomb / Decompression Bomb check for raster images
    if ext != ".pdf":
        try:
            with Image.open(io.BytesIO(raw_bytes)) as im:
                w, h = im.size
                if w <= 0 or h <= 0 or (w * h) > 40_000_000:
                    raise ValueError(
                        f"Resolusi gambar terlalu besar ({w}x{h} piksel, maks 40 MP) — ditolak (Image Bomb Guard)."
                    )
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f"File gambar tidak valid atau korup: {exc}") from exc


# Global singleton instances
LOGIN_GUARD = LoginBruteForceGuard(max_attempts=5, window_sec=900, lockout_sec=900)
OCR_RATE_LIMITER = SlidingWindowRateLimiter(max_requests=60, window_sec=60)
