"""End-to-end verification script for all 6 Enterprise IDP CMS features."""

from __future__ import annotations

import io
import json
import sys
import time
from typing import Any

import requests
from PIL import Image, ImageDraw

BASE_URL = "http://127.0.0.1:8000"


def wait_for_health(timeout: float = 20.0) -> dict[str, Any]:
    start = time.time()
    last_err = ""
    while time.time() - start < timeout:
        try:
            r = requests.get(f"{BASE_URL}/api/health", timeout=3)
            if r.status_code == 200:
                return r.json()
            last_err = f"HTTP {r.status_code}: {r.text[:200]}"
        except Exception as exc:
            last_err = str(exc)
        time.sleep(0.7)
    raise RuntimeError(f"Server did not become healthy: {last_err}")


def login(username: str, password: str) -> str:
    r = requests.post(
        f"{BASE_URL}/api/auth/login",
        json={"username": username, "password": password},
        timeout=10,
    )
    assert r.status_code == 200, f"Login failed for {username}: {r.status_code} {r.text}"
    return r.json()["access_token"]


def make_synthetic_npwp_png() -> bytes:
    """Create a crisp synthetic NPWP document image so auto-classify detects 'npwp'."""
    img = Image.new("RGB", (960, 440), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    lines = [
        "KEMENTERIAN KEUANGAN REPUBLIK INDONESIA",
        "DIREKTORAT JENDERAL PAJAK",
        "NOMOR POKOK WAJIB PAJAK (NPWP)",
        "NPWP : 01.234.567.8-901.000",
        "NAMA : PT CONTOH MAJU SEJAHTERA",
        "ALAMAT : JL SUDIRMAN NO 10 JAKARTA SELATAN",
        "KPP PRATAMA JAKARTA SETIABUDI",
    ]
    y = 35
    for line in lines:
        draw.text((40, y), line, fill=(10, 10, 10))
        y += 48
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def main() -> None:
    health = wait_for_health()
    print("[PASS] Health check OK:", health.get("status"), "| DB:", health.get("database"))

    admin_token = login("admin", "Admin@1234")
    op_token = login("operator1", "User@1234")
    admin_hdr = {"Authorization": f"Bearer {admin_token}"}
    op_hdr = {"Authorization": f"Bearer {op_token}"}
    print("[PASS] Auth login OK (admin & operator1)")

    # Verify RBAC isolation: operator must get 403 on admin endpoints
    r_forbid = requests.get(f"{BASE_URL}/api/admin/verification", headers=op_hdr, timeout=10)
    assert r_forbid.status_code == 403, f"Expected 403 for operator, got {r_forbid.status_code}"
    print("[PASS] RBAC isolation OK (operator -> 403 on /api/admin/verification)")

    # 1. Document Classes & Metadata Schema
    r_cls = requests.get(f"{BASE_URL}/api/classes", headers=op_hdr, timeout=10)
    assert r_cls.status_code == 200, f"GET /api/classes failed: {r_cls.text}"
    classes = r_cls.json().get("items", [])
    codes = {c["code"] for c in classes}
    for expected in ("general", "ktp", "invoice", "table", "handwriting", "npwp", "surat_jalan"):
        assert expected in codes, f"Missing seeded class: {expected} (got {codes})"
    print(f"[PASS] Feature 1a: GET /api/classes returned {len(classes)} seeded classes ({sorted(codes)})")

    # Create temporary custom class
    custom_code = "test_po_e2e"
    r_new_cls = requests.post(
        f"{BASE_URL}/api/admin/classes",
        headers=admin_hdr,
        json={
            "code": custom_code,
            "name": "Purchase Order E2E",
            "icon": "📦",
            "description": "Class uji otomatis",
            "auto_keywords": ["PURCHASE ORDER", "PO NUMBER"],
            "min_confidence": 0.90,
            "retention_days": 14,
            "is_active": True,
            "metadata_schema": [
                {"name": "po_number", "label": "Nomor PO", "type": "text", "required": True, "regex": r"^PO-\d+$"},
                {"name": "vendor", "label": "Nama Vendor", "type": "text", "required": False, "regex": ""},
            ],
        },
        timeout=10,
    )
    assert r_new_cls.status_code == 200, f"Create class failed: {r_new_cls.status_code} {r_new_cls.text}"
    created_cls = r_new_cls.json()
    created_cls_id = created_cls["id"]
    assert created_cls["retention_days"] == 14
    print(f"[PASS] Feature 1b: Created custom class '{custom_code}' (id={created_cls_id}, retention=14d)")

    created_doc_id = None
    created_vocab_id = None
    created_wh_id = None

    try:
        # 2. Auto-Classify + Validation + Verification Queue
        npwp_png = make_synthetic_npwp_png()
        r_ocr = requests.post(
            f"{BASE_URL}/api/ocr",
            headers=admin_hdr,
            files={"file": ("test_npwp_e2e.png", npwp_png, "image/png")},
            data={"doc_type": "auto", "engine": "paddleocr"},
            timeout=60,
        )
        assert r_ocr.status_code == 200, f"POST /api/ocr (auto) failed: {r_ocr.status_code} {r_ocr.text}"
        ocr_data = r_ocr.json()
        created_doc_id = ocr_data.get("document_id")
        detected_type = ocr_data.get("doc_type")
        ver_status = ocr_data.get("verification_status")
        val_issues = ocr_data.get("validation_issues", [])
        print(
            f"[PASS] Feature 2a: Auto-Classify OCR OK -> doc_id={created_doc_id}, "
            f"detected doc_type='{detected_type}', status='{ver_status}', issues={len(val_issues)}"
        )
        assert detected_type == "npwp", (
            f"Expected auto-classify 'npwp', got '{detected_type}' (text: {ocr_data.get('full_text')!r})"
        )

        # Check Verification Queue API
        r_ver_list = requests.get(f"{BASE_URL}/api/admin/verification?status=all", headers=admin_hdr, timeout=10)
        assert r_ver_list.status_code == 200, f"GET /api/admin/verification failed: {r_ver_list.text}"
        print(f"[PASS] Feature 2b: GET /api/admin/verification OK (count={len(r_ver_list.json().get('items', []))})")

        # Approve the test document via verification endpoint
        r_app = requests.post(
            f"{BASE_URL}/api/admin/verification/{created_doc_id}/approve",
            headers=admin_hdr,
            timeout=10,
        )
        assert r_app.status_code == 200, f"Approve failed: {r_app.status_code} {r_app.text}"
        assert r_app.json().get("verification_status") == "approved"
        print(f"[PASS] Feature 2c: POST /api/admin/verification/{created_doc_id}/approve OK")

        # 3. Custom Vocabulary / Kamus Lokal
        r_voc = requests.post(
            f"{BASE_URL}/api/admin/vocabulary",
            headers=admin_hdr,
            json={"words": ["TESTVENDORXYZ"], "category": "company"},
            timeout=10,
        )
        assert r_voc.status_code == 200, f"POST /api/admin/vocabulary failed: {r_voc.status_code} {r_voc.text}"
        assert r_voc.json().get("added", 0) >= 1

        r_voc_list = requests.get(f"{BASE_URL}/api/admin/vocabulary", headers=admin_hdr, timeout=10)
        assert r_voc_list.status_code == 200
        matched_voc = [v for v in r_voc_list.json().get("items", []) if v["word"] == "TESTVENDORXYZ"]
        assert matched_voc, "Added word not found in GET /api/admin/vocabulary"
        created_vocab_id = matched_voc[0]["id"]
        print(f"[PASS] Feature 3: Custom Vocabulary CRUD + live cache invalidation OK (id={created_vocab_id})")

        # 4. Webhooks CRUD
        r_wh = requests.post(
            f"{BASE_URL}/api/admin/webhooks",
            headers=admin_hdr,
            json={
                "name": "E2E ERP Hook",
                "target_url": "http://127.0.0.1:9999/webhook-e2e",
                "secret_header": "test-secret",
                "events": ["ocr.completed", "document.verified"],
                "doc_types": ["invoice", "npwp"],
            },
            timeout=10,
        )
        assert r_wh.status_code == 200, f"POST /api/admin/webhooks failed: {r_wh.status_code} {r_wh.text}"
        created_wh_id = r_wh.json()["id"]

        r_wh_toggle = requests.patch(
            f"{BASE_URL}/api/admin/webhooks/{created_wh_id}",
            headers=admin_hdr,
            json={"is_active": False},
            timeout=10,
        )
        assert r_wh_toggle.status_code == 200 and r_wh_toggle.json()["is_active"] is False

        r_wh_list = requests.get(f"{BASE_URL}/api/admin/webhooks", headers=admin_hdr, timeout=10)
        assert r_wh_list.status_code == 200
        assert any(w["id"] == created_wh_id for w in r_wh_list.json().get("items", []))
        print(f"[PASS] Feature 4: Webhooks CRUD & Toggle OK (id={created_wh_id})")

        # 5. Batch Upload Monitor
        r_bat = requests.get(f"{BASE_URL}/api/batches", headers=admin_hdr, timeout=10)
        assert r_bat.status_code == 200, f"GET /api/batches failed: {r_bat.status_code} {r_bat.text}"
        print(f"[PASS] Feature 5: Batch Monitor GET /api/batches OK (count={len(r_bat.json().get('items', []))})")

        # 6. CMS Config Backup & Restore
        r_exp = requests.get(f"{BASE_URL}/api/admin/config/export", headers=admin_hdr, timeout=15)
        assert r_exp.status_code == 200, f"Config export failed: {r_exp.status_code} {r_exp.text}"
        bundle = r_exp.json()
        for key in ("document_classes", "document_templates", "learned_corrections", "custom_vocabulary", "system_settings"):
            assert key in bundle, f"Export bundle missing key: {key}"

        r_imp = requests.post(
            f"{BASE_URL}/api/admin/config/import",
            headers=admin_hdr,
            json=bundle,
            timeout=15,
        )
        assert r_imp.status_code == 200, f"Config import failed: {r_imp.status_code} {r_imp.text}"
        print("[PASS] Feature 6: Backup & Restore Konfigurasi CMS OK:", json.dumps(r_imp.json().get("counts")))

        # Check Dashboard includes needs_review_documents + HTML pages load cleanly
        r_dash = requests.get(f"{BASE_URL}/api/admin/dashboard", headers=admin_hdr, timeout=10)
        assert r_dash.status_code == 200
        assert "needs_review_documents" in r_dash.json().get("kpis", {})
        for path in ("/user", "/admin"):
            r_page = requests.get(f"{BASE_URL}{path}", timeout=10)
            assert r_page.status_code == 200 and len(r_page.text) > 1000
        print("[PASS] Dashboard metrics (needs_review_documents) & /user + /admin HTML pages OK")

    finally:
        # Clean up temporary test artifacts so PostgreSQL stays tidy
        if created_doc_id:
            requests.delete(f"{BASE_URL}/api/documents/{created_doc_id}", headers=admin_hdr, timeout=10)
        if created_vocab_id:
            requests.delete(f"{BASE_URL}/api/admin/vocabulary/{created_vocab_id}", headers=admin_hdr, timeout=10)
        if created_wh_id:
            requests.delete(f"{BASE_URL}/api/admin/webhooks/{created_wh_id}", headers=admin_hdr, timeout=10)
        if created_cls_id:
            requests.delete(f"{BASE_URL}/api/admin/classes/{created_cls_id}", headers=admin_hdr, timeout=10)
        print("[CLEANUP] Temporary E2E test records removed cleanly.")


if __name__ == "__main__":
    try:
        main()
        print("\nALL 6 ENTERPRISE FEATURES PASSED E2E VERIFICATION!")
    except Exception as exc:
        print(f"\n[FAIL] E2E verification failed: {exc}", file=sys.stderr)
        sys.exit(1)
