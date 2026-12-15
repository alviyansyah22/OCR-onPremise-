"""End-to-end smoke test for OCR On-Premise v2 (Parsers, PostgreSQL, Batch, Auth, API Keys, Audit)."""

from __future__ import annotations

import io
import socket
import sys
import threading
import time
from pathlib import Path

import pymupdf
import requests
import uvicorn
from PIL import Image, ImageDraw, ImageFont

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.config import ADMIN_PASSWORD, ADMIN_USERNAME  # noqa: E402
from app.main import app  # noqa: E402
from app.parsers import parse_ktp  # noqa: E402


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _load_font(size: int = 24):
    for candidate in ("arial.ttf", "DejaVuSans.ttf", "C:/Windows/Fonts/arial.ttf"):
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def make_test_invoice_image() -> bytes:
    img = Image.new("RGB", (900, 520), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font_title = _load_font(30)
    font = _load_font(22)

    lines = [
        ("PT MAJU BERSAMA INDONESIA", font_title),
        ("No. Invoice: INV-2026-0091", font),
        ("Tanggal: 09/12/2026", font),
        ("Kertas A4 80gsm 2 Rim          Rp 110.000", font),
        ("Tinta Printer Hitam 1 Botol    Rp 95.000", font),
        ("Subtotal                       Rp 205.000", font),
        ("PPN 11%                        Rp 22.550", font),
        ("Grand Total                    Rp 227.550", font),
    ]
    y = 35
    for text, fnt in lines:
        draw.text((40, y), text, fill=(15, 23, 42), font=fnt)
        y += 55

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_test_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=400)
    page.insert_text((50, 70), "PROVINSI SULAWESI SELATAN", fontsize=16)
    page.insert_text((50, 95), "KOTA MAKASSAR", fontsize=15)
    page.insert_text((50, 125), "NIK: 7371141211850012", fontsize=14)
    page.insert_text((50, 155), "Nama: MUHAMMAD LUTFI", fontsize=14)
    page.insert_text((50, 185), "Desa/Kel: TAMALANREA INDAH", fontsize=14)
    page.insert_text((50, 215), "Agama: ISLAM   Status Kawin: BELUM KAWIN", fontsize=14)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def test_multicolumn_ktp_parser() -> None:
    """Verify real-world 2-column KTP layout parsing (from user screenshot)."""
    sample_lines = [
        "PROVINSI SULAWESI SELATAN",
        "KOTA MAKASSAR",
        "NIK 7371141211850012",
        "Nama MUHAMMAD LUTFI",
        "Tempat/Tgi Lahir :PARE-PARE, 12-11-1985 Jenis Kelamin LAKI-",
        "LAKI Gol Darah AB",
        "Alamat JL PERINTIS KEMERDEKAAN 9 NO 20",
        "RT/RW 002/008",
        "Desa/Kel TAMALANREA INDAH",
        "Kecamatan TAMALANREA",
        "Agama ISLAM Status Kawin BELUM KAWIN",
        "Pekerjaan:WIRASWASTA Berlaku Hingga 12-11-2019 KOTA MAKASSAR, 25-11-2014",
        "Kewarganegaraan: WNI KEPALA DINAS KEPENDUDUKAN DAN CATATANSIPIL",
    ]
    blocks = [
        {"text": ln, "confidence": 0.98, "box": [[10, i * 30], [500, i * 30], [500, i * 30 + 20], [10, i * 30 + 20]]}
        for i, ln in enumerate(sample_lines)
    ]
    parsed = parse_ktp(blocks)["fields"]
    assert parsed["nik"] == "7371141211850012", parsed
    assert parsed["nama"] == "MUHAMMAD LUTFI", parsed
    assert parsed["tempat_tgl_lahir"] == "PARE-PARE, 12-11-1985", parsed
    assert parsed["jenis_kelamin"] == "LAKI-LAKI", parsed
    assert parsed["gol_darah"] == "AB", parsed
    assert parsed["kel_desa"] == "TAMALANREA INDAH", parsed
    assert parsed["agama"] == "ISLAM", parsed
    assert parsed["status_perkawinan"] == "BELUM KAWIN", parsed
    assert parsed["pekerjaan"] == "WIRASWASTA", parsed
    assert parsed["berlaku_hingga"] == "12-11-2019", parsed
    assert parsed["kewarganegaraan"] == "WNI", parsed
    print("[OK] Multi-column KTP parser passed (16/16 fields clean!)")


def main() -> None:
    test_multicolumn_ktp_parser()

    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    for _ in range(40):
        try:
            r = requests.get(f"{base_url}/api/health", timeout=2)
            if r.status_code == 200:
                break
        except requests.RequestException:
            time.sleep(0.25)
    else:
        raise RuntimeError("Server failed to start within timeout.")

    try:
        # 1. Health & DB connected
        r_health = requests.get(f"{base_url}/api/health", timeout=10)
        assert r_health.status_code == 200
        health = r_health.json()
        assert health["database"]["connected"] is True, health
        print("[OK] Health + PostgreSQL:", health["database"])

        # 2. Unauthorized check when AUTH_REQUIRED=true
        r_unauth = requests.get(f"{base_url}/api/history", timeout=5)
        assert r_unauth.status_code == 401, f"Expected 401, got {r_unauth.status_code}"

        # 3. Login -> Bearer token
        r_login = requests.post(
            f"{base_url}/api/auth/login",
            json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD},
            timeout=10,
        )
        assert r_login.status_code == 200, r_login.text
        token = r_login.json()["access_token"]
        bearer_headers = {"Authorization": f"Bearer {token}"}
        print("[OK] Admin login succeeded")

        # 4. Create API Key & test X-API-Key auth
        r_key = requests.post(
            f"{base_url}/api/keys",
            headers=bearer_headers,
            json={"name": "smoke-test-key"},
            timeout=10,
        )
        assert r_key.status_code == 200, r_key.text
        key_data = r_key.json()
        api_key_headers = {"X-API-Key": key_data["api_key"]}
        print("[OK] API Key created:", key_data["key_prefix"])

        # 5. Single OCR via X-API-Key (saved to PostgreSQL)
        inv_bytes = make_test_invoice_image()
        r_inv = requests.post(
            f"{base_url}/api/ocr",
            headers=api_key_headers,
            files={"file": ("invoice_smoke.png", inv_bytes, "image/png")},
            data={"doc_type": "invoice", "include_preview": "false"},
            timeout=60,
        )
        assert r_inv.status_code == 200, r_inv.text
        inv_json = r_inv.json()
        doc_id = inv_json["document_id"]
        assert doc_id, "document_id missing!"
        print("[OK] Single OCR saved to PostgreSQL:", doc_id)

        # 6. History search + manual edit + re-export
        r_hist = requests.get(
            f"{base_url}/api/history?q=invoice_smoke", headers=bearer_headers, timeout=10
        )
        assert r_hist.status_code == 200 and r_hist.json()["total"] >= 1
        r_edit = requests.put(
            f"{base_url}/api/history/{doc_id}",
            headers=bearer_headers,
            json={"full_text": inv_json["pages"][0]["full_text"] + "\n[VERIFIED]"},
            timeout=10,
        )
        assert r_edit.status_code == 200 and r_edit.json()["is_edited"] is True
        r_exp = requests.get(
            f"{base_url}/api/history/{doc_id}/export/xlsx", headers=bearer_headers, timeout=15
        )
        assert r_exp.status_code == 200 and len(r_exp.content) > 100
        print("[OK] History search, manual edit, and re-export .xlsx passed")

        # 7. Batch OCR (2 files) + batch consolidated .xlsx export
        pdf_bytes = make_test_pdf()
        r_batch = requests.post(
            f"{base_url}/api/ocr/batch",
            headers=bearer_headers,
            files=[
                ("files", ("batch_inv.png", inv_bytes, "image/png")),
                ("files", ("batch_ktp.pdf", pdf_bytes, "application/pdf")),
            ],
            data={"doc_type": "ktp", "batch_name": "Smoke Batch"},
            timeout=90,
        )
        assert r_batch.status_code == 200, r_batch.text
        batch_id = r_batch.json()["batch"]["id"]
        assert r_batch.json()["batch"]["completed_files"] == 2
        r_bexp = requests.get(
            f"{base_url}/api/batches/{batch_id}/export/xlsx", headers=bearer_headers, timeout=15
        )
        assert r_bexp.status_code == 200 and len(r_bexp.content) > 100
        print("[OK] Batch OCR (2 files) + consolidated .xlsx export passed")

        # 8. Audit logs + cleanup test key & test docs
        r_audit = requests.get(f"{base_url}/api/audit-logs?limit=10", headers=bearer_headers, timeout=10)
        assert r_audit.status_code == 200 and len(r_audit.json()["items"]) >= 3
        print("[OK] Audit logs recorded:", len(r_audit.json()["items"]))

        requests.delete(f"{base_url}/api/keys/{key_data['id']}", headers=bearer_headers, timeout=10)
        requests.delete(f"{base_url}/api/history/{doc_id}", headers=bearer_headers, timeout=10)
        for item in r_batch.json()["items"]:
            if item.get("document_id"):
                requests.delete(f"{base_url}/api/history/{item['document_id']}", headers=bearer_headers, timeout=10)

        print("\nALL V2 E2E CHECKS PASSED!")
    finally:
        server.should_exit = True
        thread.join(timeout=5)


if __name__ == "__main__":
    main()
