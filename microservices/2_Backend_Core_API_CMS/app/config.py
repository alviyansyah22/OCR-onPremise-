"""Application configuration for Full On-Premise OCR."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

STATIC_DIR = BASE_DIR / "static"
DATABASE_DIR = BASE_DIR / "database"
MODELS_DIR = Path(os.getenv("OCR_MODELS_DIR", str(BASE_DIR / "models")))
TESSDATA_DIR = MODELS_DIR / "tessdata"
PREVIEWS_DIR = Path(os.getenv("OCR_PREVIEWS_DIR", str(BASE_DIR / "storage" / "previews")))

# PostgreSQL Datasource (supports jdbc:postgresql://... or postgresql://...)
DB_URL = os.getenv(
    "OCR_ONPREMISES_DB_URL",
    "jdbc:postgresql://localhost:5432/OCR_Onpremises_db",
)
DB_USER = os.getenv("OCR_ONPREMISES_DB_USER", "postgres")
DB_PASS = os.getenv("OCR_ONPREMISES_DB_PASS", "P@ssw0rd!@")

# Security / Auth settings
AUTH_REQUIRED = os.getenv("OCR_AUTH_REQUIRED", "true").lower() in ("1", "true", "yes")
ADMIN_USERNAME = os.getenv("OCR_ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("OCR_ADMIN_PASSWORD", "Admin@1234")
TOKEN_TTL_HOURS = int(os.getenv("OCR_TOKEN_TTL_HOURS", "12"))

# OCR Engines
DEFAULT_OCR_ENGINE = os.getenv("OCR_DEFAULT_ENGINE", "paddleocr").lower()
TESSERACT_CMD = os.getenv("OCR_TESSERACT_CMD", "").strip()
TESSERACT_LANG = os.getenv("OCR_TESSERACT_LANG", "ind+eng").strip()

# Upload & OCR settings
MAX_FILE_SIZE_MB = int(os.getenv("OCR_MAX_FILE_SIZE_MB", "100"))
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024
MAX_PDF_PAGES = int(os.getenv("OCR_MAX_PDF_PAGES", "100"))
PDF_RENDER_DPI = int(os.getenv("OCR_PDF_RENDER_DPI", "200"))

ALLOWED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tiff", ".tif", ".webp"}
ALLOWED_PDF_EXTENSIONS = {".pdf"}
ALLOWED_EXTENSIONS = ALLOWED_IMAGE_EXTENSIONS | ALLOWED_PDF_EXTENSIONS

# CPU thread tuning for ONNX Runtime (0 = auto)
CPU_THREADS = int(os.getenv("OCR_CPU_THREADS", "0"))

# Security hardening settings (strict same-origin by default; set OCR_CORS_ORIGINS in .env if cross-origin needed)
CORS_ORIGINS = [
    o.strip()
    for o in os.getenv("OCR_CORS_ORIGINS", "").split(",")
    if o.strip()
]
OCR_RATE_LIMIT_PER_MIN = int(os.getenv("OCR_RATE_LIMIT_PER_MIN", "60"))
