"""Contoh integrasi Python ke OCR On-Premise API menggunakan X-API-Key."""

from __future__ import annotations

import requests

OCR_BASE_URL = "http://localhost:8000"
API_KEY = "ocrk_GANTI_DENGAN_API_KEY_ANDA"


def ocr_single(file_path: str, doc_type: str = "ktp") -> dict:
    with open(file_path, "rb") as f:
        res = requests.post(
            f"{OCR_BASE_URL}/api/ocr",
            headers={"X-API-Key": API_KEY},
            files={"file": (file_path, f)},
            data={"doc_type": doc_type, "include_preview": "false"},
            timeout=120,
        )
    res.raise_for_status()
    return res.json()


def ocr_batch(file_paths: list[str], doc_type: str = "invoice") -> dict:
    opened = [open(p, "rb") for p in file_paths]
    try:
        files = [("files", (p, fh)) for p, fh in zip(file_paths, opened)]
        res = requests.post(
            f"{OCR_BASE_URL}/api/ocr/batch",
            headers={"X-API-Key": API_KEY},
            files=files,
            data={"doc_type": doc_type, "batch_name": "Import Python"},
            timeout=300,
        )
        res.raise_for_status()
        return res.json()
    finally:
        for fh in opened:
            fh.close()


if __name__ == "__main__":
    result = ocr_single("contoh_ktp.jpg", doc_type="ktp")
    print("Document ID:", result.get("document_id"))
    print("Fields:", result["pages"][0]["structured"]["fields"])
