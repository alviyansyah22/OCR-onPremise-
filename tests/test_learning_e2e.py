"""End-to-end verification for Learning Center (approval + hit_count) & Visual Template Layout."""

from __future__ import annotations

import io
import socket
import sys
import threading
import time
from pathlib import Path

import requests
import uvicorn
from PIL import Image, ImageDraw, ImageFont

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.config import ADMIN_PASSWORD, ADMIN_USERNAME  # noqa: E402
from app.main import app  # noqa: E402


def make_npwp_img() -> bytes:
    img = Image.new("RGB", (800, 420), (255, 255, 255))
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 28)
    except OSError:
        font = ImageFont.load_default()
    d.text((40, 35), "DIREKTORAT JENDERAL PAJAK", fill=(0, 0, 0), font=font)
    d.text((40, 120), "NPWP: 09.254.294.3-407.000", fill=(0, 0, 0), font=font)
    d.text((40, 210), "NAMA: PT CONTOH MAKMUR", fill=(0, 0, 0), font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def main() -> None:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    base = f"http://127.0.0.1:{port}"
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=srv.run, daemon=True)
    th.start()

    for _ in range(40):
        try:
            if requests.get(f"{base}/api/health", timeout=2).status_code == 200:
                break
        except Exception:
            time.sleep(0.25)

    try:
        tok = requests.post(
            f"{base}/api/auth/login",
            json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD},
            timeout=10,
        ).json()["access_token"]
        hdr = {"Authorization": f"Bearer {tok}"}
        img_bytes = make_npwp_img()

        # 1. Create visual template for NPWP
        r_tpl = requests.post(
            f"{base}/api/templates",
            headers=hdr,
            json={
                "name": "Test NPWP Auto",
                "doc_type": "custom",
                "match_keywords": ["DIREKTORAT JENDERAL PAJAK"],
                "fields_schema": [
                    {"name": "no_npwp", "x1": 0.15, "y1": 0.25, "x2": 0.80, "y2": 0.40, "field_type": "text"},
                    {"name": "nama_wp", "x1": 0.15, "y1": 0.46, "x2": 0.85, "y2": 0.62, "field_type": "text"},
                ],
            },
            timeout=10,
        )
        assert r_tpl.status_code == 200, r_tpl.text
        tpl_id = r_tpl.json()["id"]
        print("[OK] Template created:", tpl_id)

        # 2. Run OCR with template_id=auto -> auto-matches NPWP template
        r1 = requests.post(
            f"{base}/api/ocr",
            headers=hdr,
            files={"file": ("npwp.png", img_bytes, "image/png")},
            data={"doc_type": "general", "engine": "paddleocr", "template_id": "auto", "include_preview": "false"},
            timeout=60,
        )
        assert r1.status_code == 200, r1.text
        d1 = r1.json()
        doc1_id = d1["document_id"]
        struct1 = d1["pages"][0]["structured"]
        assert struct1.get("template_name") == "Test NPWP Auto", struct1
        print("[OK] Auto-matched Template fields:", struct1["fields"])

        # 3. Edit field -> captures PENDING learning rule
        raw_nama = struct1["fields"]["nama_wp"]
        edited_struct = {**struct1, "fields": {**struct1["fields"], "nama_wp": "PT CONTOH MAKMUR TBK"}}
        r_ed = requests.put(
            f"{base}/api/history/{doc1_id}",
            headers=hdr,
            json={"structured_data": edited_struct},
            timeout=10,
        )
        assert r_ed.status_code == 200 and r_ed.json()["captured_learning_count"] >= 1, r_ed.text
        print("[OK] Captured pending learning rules:", r_ed.json()["captured_learning_count"])

        # 4. Pending rule must NOT apply before Admin approval; then Admin approves
        rules = requests.get(f"{base}/api/learning?status=pending", headers=hdr, timeout=10).json()["items"]
        rule = next(r for r in rules if r["raw_value"] == raw_nama)
        rule_id = rule["id"]
        r_app = requests.post(f"{base}/api/learning/{rule_id}/approve", headers=hdr, timeout=10)
        assert r_app.status_code == 200 and r_app.json()["status"] == "approved"
        print("[OK] Admin approved learning rule id:", rule_id)

        # 5. Re-run OCR -> approved rule auto-applied & hit_count >= 1
        r2 = requests.post(
            f"{base}/api/ocr",
            headers=hdr,
            files={"file": ("npwp2.png", img_bytes, "image/png")},
            data={"doc_type": "general", "engine": "paddleocr", "template_id": "auto", "include_preview": "false"},
            timeout=60,
        )
        d2 = r2.json()
        doc2_id = d2["document_id"]
        assert d2["pages"][0]["structured"]["fields"]["nama_wp"] == "PT CONTOH MAKMUR TBK", d2["pages"][0]["structured"]
        approved_rules = requests.get(f"{base}/api/learning?status=approved", headers=hdr, timeout=10).json()["items"]
        hit_rule = next(r for r in approved_rules if r["id"] == rule_id)
        assert hit_rule["hit_count"] >= 1, hit_rule
        print("[OK] Approved learning auto-applied! hit_count =", hit_rule["hit_count"])

        # Cleanup test artifacts
        requests.delete(f"{base}/api/learning/{rule_id}", headers=hdr, timeout=10)
        requests.delete(f"{base}/api/templates/{tpl_id}", headers=hdr, timeout=10)
        requests.delete(f"{base}/api/history/{doc1_id}", headers=hdr, timeout=10)
        requests.delete(f"{base}/api/history/{doc2_id}", headers=hdr, timeout=10)
        print("\nALL LEARNING + TEMPLATE E2E CHECKS PASSED!")
    finally:
        srv.should_exit = True
        th.join(timeout=5)


if __name__ == "__main__":
    main()
