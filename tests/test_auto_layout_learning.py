"""E2E Test for Universal Auto-Layout Learning (One-Shot Spatial Learning).

Tests that filling a missing/wrong field ONCE on ANY document class:
  1. Finance: Invoice (PT. Contoh Vendor Otomotif) -> new invoice_number auto-extracted!
  2. Identity: KTP -> different person's gol_darah auto-extracted!
  3. Legal: Kontrak / Perjanjian -> new no_kontrak auto-extracted!
  4. HR/Finance: Slip Gaji -> different employee's nik_karyawan auto-extracted!
Cleans up synthetic test templates afterward so production DB remains spotless.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.db import delete_document_template
from app.learning import (
    apply_auto_learned_template_merge,
    learn_layout_from_edit,
    resolve_template,
)


def blk(text: str, x1: float, y1: float, x2: float, y2: float):
    return {"text": text, "confidence": 0.98, "box": [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]}


def main():
    dummy_img = np.full((1000, 1000, 3), 255, dtype=np.uint8)
    created_tpl_ids = []

    try:
        # --- CASE 1: FINANCE (INVOICE) ---
        inv_doc1 = {
            "id": "test-inv-1",
            "doc_type": "invoice",
            "full_text": "PT CONTOH VENDOR OTOMOTIF\nINVOICE\nRefBox\nCD2026001111\nTotal 10.000.000",
            "structured_data": {"fields": {"merchant_or_header": "PT CONTOH VENDOR OTOMOTIF", "invoice_number": "", "total": "10.000.000"}},
            "pages": [{
                "page": 1, "width": 1000, "height": 1000,
                "blocks": [
                    blk("PT CONTOH VENDOR OTOMOTIF", 40, 20, 350, 45),
                    blk("INVOICE", 600, 40, 740, 65),
                    blk("CD2026001111", 620, 180, 780, 205),
                ],
            }],
        }
        ll_inv = learn_layout_from_edit(
            inv_doc1,
            {"fields": {"merchant_or_header": "PT CONTOH VENDOR OTOMOTIF", "invoice_number": "CD2026001111", "total": "10.000.000"}},
            actor="tester",
        )
        assert ll_inv and "invoice_number" in ll_inv["learned_fields"], f"Invoice learn failed: {ll_inv}"
        created_tpl_ids.append(ll_inv["template_id"])

        # Upload Invoice #2 from SAME vendor with BRAND-NEW invoice number!
        inv2_text = "PT CONTOH VENDOR OTOMOTIF\nINVOICE\nCD2026009999\nTotal 25.000.000"
        tpl_inv = resolve_template(inv2_text, "auto", doc_type="invoice")
        assert tpl_inv and tpl_inv["id"] == ll_inv["template_id"], f"Invoice template not matched: {tpl_inv}"
        merged_inv, applied_inv = apply_auto_learned_template_merge(
            dummy_img,
            [blk("PT CONTOH VENDOR OTOMOTIF", 40, 20, 350, 45), blk("CD2026009999", 622, 182, 782, 206)],
            {"fields": {"merchant_or_header": "PT CONTOH VENDOR OTOMOTIF", "invoice_number": None, "total": "25.000.000"}},
            tpl_inv,
            engine_key="paddleocr",
            page_num=1,
        )
        assert merged_inv["fields"]["invoice_number"] == "CD2026009999"
        assert merged_inv["fields"]["total"] == "25.000.000"  # Non-destructive!
        print(f"[PASS] 1. Finance (Invoice)   | Learned={ll_inv['learned_fields']} -> New doc extracted '{merged_inv['fields']['invoice_number']}'")

        # --- CASE 2: IDENTITY (KTP) ---
        ktp_doc1 = {
            "id": "test-ktp-1",
            "doc_type": "ktp",
            "full_text": "PROVINSI JAWA BARAT\nNIK : 3201010101900001\nNama : BUDI SANTOSO\nGol Darah : O",
            "structured_data": {"fields": {"nik": "3201010101900001", "nama": "BUDI SANTOSO", "gol_darah": ""}},
            "pages": [{
                "page": 1, "width": 1000, "height": 600,
                "blocks": [
                    blk("PROVINSI JAWA BARAT", 250, 20, 650, 50),
                    blk("3201010101900001", 250, 120, 600, 155),
                    blk("Gol. Darah : O", 560, 250, 690, 278),
                ],
            }],
        }
        ll_ktp = learn_layout_from_edit(
            ktp_doc1,
            {"fields": {"nik": "3201010101900001", "nama": "BUDI SANTOSO", "gol_darah": "O"}},
            actor="tester",
        )
        # Note: 'O' is 1 char (<2), test with 2-char blood type 'AB' or 'ISLAM' / 'WNI'
        ktp_doc1["pages"][0]["blocks"][2] = blk("Gol. Darah : AB", 560, 250, 700, 278)
        ll_ktp = learn_layout_from_edit(
            ktp_doc1,
            {"fields": {"nik": "3201010101900001", "nama": "BUDI SANTOSO", "gol_darah": "AB"}},
            actor="tester",
        )
        assert ll_ktp and "gol_darah" in ll_ktp["learned_fields"], f"KTP learn failed: {ll_ktp}"
        created_tpl_ids.append(ll_ktp["template_id"])

        # Upload KTP #2 from a DIFFERENT person!
        ktp2_text = "PROVINSI DKI JAKARTA\nNIK : 3174020202950002\nNama : SITI RAHMA\nGol. Darah : B+"
        tpl_ktp = resolve_template(ktp2_text, "auto", doc_type="ktp")
        assert tpl_ktp and tpl_ktp["id"] == ll_ktp["template_id"]
        merged_ktp, _ = apply_auto_learned_template_merge(
            np.full((600, 1000, 3), 255, dtype=np.uint8),
            [blk("Gol. Darah : B+", 562, 252, 700, 278)],
            {"fields": {"nik": "3174020202950002", "nama": "SITI RAHMA", "gol_darah": None}},
            tpl_ktp,
            engine_key="paddleocr",
            page_num=1,
        )
        assert merged_ktp["fields"]["gol_darah"] == "B+"
        assert merged_ktp["fields"]["nama"] == "SITI RAHMA"
        print(f"[PASS] 2. Identity (KTP)      | Learned={ll_ktp['learned_fields']} -> Different person extracted '{merged_ktp['fields']['gol_darah']}'")

        # --- CASE 3: LEGAL (KONTRAK / PERJANJIAN) ---
        leg_doc1 = {
            "id": "test-leg-1",
            "doc_type": "kontrak",
            "full_text": "PT NUSANTARA LEGAL CORP\nPERJANJIAN KERJASAMA\nPKS/2026/001\nPIHAK PERTAMA",
            "structured_data": {"fields": {"pihak_pertama": "PT NUSANTARA LEGAL CORP", "no_kontrak": ""}},
            "pages": [{
                "page": 1, "width": 1000, "height": 1000,
                "blocks": [
                    blk("PT NUSANTARA LEGAL CORP", 250, 30, 750, 60),
                    blk("PERJANJIAN KERJASAMA", 300, 80, 700, 110),
                    blk("PKS/2026/001", 380, 130, 620, 155),
                ],
            }],
        }
        ll_leg = learn_layout_from_edit(
            leg_doc1,
            {"fields": {"pihak_pertama": "PT NUSANTARA LEGAL CORP", "no_kontrak": "PKS/2026/001"}},
            actor="tester",
        )
        assert ll_leg and "no_kontrak" in ll_leg["learned_fields"]
        created_tpl_ids.append(ll_leg["template_id"])

        leg2_text = "PT NUSANTARA LEGAL CORP\nPERJANJIAN KERJASAMA\nPKS/2026/088\nPIHAK PERTAMA"
        tpl_leg = resolve_template(leg2_text, "auto", doc_type="kontrak")
        assert tpl_leg and tpl_leg["id"] == ll_leg["template_id"]
        merged_leg, _ = apply_auto_learned_template_merge(
            dummy_img,
            [blk("PKS/2026/088", 382, 131, 618, 156)],
            {"fields": {"pihak_pertama": "PT NUSANTARA LEGAL CORP", "no_kontrak": None}},
            tpl_leg,
            engine_key="paddleocr",
            page_num=1,
        )
        assert merged_leg["fields"]["no_kontrak"] == "PKS/2026/088"
        print(f"[PASS] 3. Legal (Kontrak)     | Learned={ll_leg['learned_fields']} -> New contract extracted '{merged_leg['fields']['no_kontrak']}'")

        # --- CASE 4: HR / FINANCE (SLIP GAJI) ---
        sg_doc1 = {
            "id": "test-sg-1",
            "doc_type": "slip_gaji",
            "full_text": "PT ALFARIAN TEST PAYROLL\nSLIP GAJI KARYAWAN\nAT-1243\nPenerimaan Bersih 4.425.000",
            "structured_data": {"fields": {"nama_perusahaan": "PT ALFARIAN TEST PAYROLL", "nik_karyawan": ""}},
            "pages": [{
                "page": 1, "width": 1000, "height": 800,
                "blocks": [
                    blk("PT ALFARIAN TEST PAYROLL", 300, 20, 700, 45),
                    blk("SLIP GAJI KARYAWAN", 320, 60, 680, 85),
                    blk("AT-1243", 140, 140, 260, 165),
                ],
            }],
        }
        ll_sg = learn_layout_from_edit(
            sg_doc1,
            {"fields": {"nama_perusahaan": "PT ALFARIAN TEST PAYROLL", "nik_karyawan": "AT-1243"}},
            actor="tester",
        )
        assert ll_sg and "nik_karyawan" in ll_sg["learned_fields"]
        created_tpl_ids.append(ll_sg["template_id"])

        sg2_text = "PT ALFARIAN TEST PAYROLL\nSLIP GAJI KARYAWAN\nAT-9999\nPenerimaan Bersih 5.200.000"
        tpl_sg = resolve_template(sg2_text, "auto", doc_type="slip_gaji")
        assert tpl_sg and tpl_sg["id"] == ll_sg["template_id"]
        merged_sg, _ = apply_auto_learned_template_merge(
            np.full((800, 1000, 3), 255, dtype=np.uint8),
            [blk("AT-9999", 142, 141, 262, 166)],
            {"fields": {"nama_perusahaan": "PT ALFARIAN TEST PAYROLL", "nik_karyawan": None}},
            tpl_sg,
            engine_key="paddleocr",
            page_num=1,
        )
        assert merged_sg["fields"]["nik_karyawan"] == "AT-9999"
        print(f"[PASS] 4. HR/Finance (Slip)   | Learned={ll_sg['learned_fields']} -> Different employee extracted '{merged_sg['fields']['nik_karyawan']}'")

        print("\nSUMMARY: 4/4 Universal Auto-Layout Learning domains 100% PASS!")
    finally:
        for tid in created_tpl_ids:
            if tid:
                delete_document_template(tid)


if __name__ == "__main__":
    main()
