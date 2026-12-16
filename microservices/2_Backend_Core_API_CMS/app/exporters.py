"""Export single and batch OCR results to .txt, .json, and .xlsx formats."""

from __future__ import annotations

import base64
import copy
import csv
import io
import json
import re
from typing import Any, Dict, List, Optional

import fitz
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from PIL import Image

HEADER_FILL = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
HEADER_FONT = Font(bold=True, color="FFFFFF")

# ---------------------------------------------------------------------------
# UU PDP Compliance — Sensitive PII Auto-Masking Engine (100% Offline)
# ---------------------------------------------------------------------------

_PII_FIELD_KEYWORDS = (
    "nik",
    "no_kk",
    "nomor_kk",
    "npwp",
    "rekening",
    "account_no",
    "account_number",
    "bank_account",
    "no_sim",
    "no_paspor",
    "passport",
    "no_hp",
    "handphone",
    "telepon",
    "phone",
    "email",
    "kartu_kredit",
)

_RE_NIK_16 = re.compile(r"\b(\d{6})\d{6}(\d{4})\b")
_RE_NPWP_FMT = re.compile(r"\b(\d{2}\.\d{3})\.\d{3}\.\d-\d{3}\.(\d{3})\b")
_RE_EMAIL = re.compile(r"\b([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*(@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")


def mask_pii_in_text(text: str) -> str:
    """Mask Indonesian NIK (16 digits), formatted NPWP, and email addresses in free text."""
    if not text:
        return text
    out = _RE_NPWP_FMT.sub(r"\1.***.**-***.\2", text)
    out = _RE_NIK_16.sub(r"\1******\2", out)
    out = _RE_EMAIL.sub(r"\1***\2", out)
    return out


def _is_sensitive_field(field_name: str) -> bool:
    low = str(field_name or "").strip().lower()
    return any(kw in low for kw in _PII_FIELD_KEYWORDS)


def mask_sensitive_field_value(field_name: str, value: Any) -> Any:
    """Mask a sensitive structured field value while keeping prefix/suffix for audit traceability."""
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return value
    if not _is_sensitive_field(field_name):
        return mask_pii_in_text(s) if isinstance(value, str) else value
    # Email masking
    if "@" in s:
        return _RE_EMAIL.sub(r"\1***\2", s)
    # Formatted NPWP
    if _RE_NPWP_FMT.search(s):
        return _RE_NPWP_FMT.sub(r"\1.***.**-***.\2", s)
    # Digit-heavy identifiers (NIK, KK, NPWP, No. Rekening, No. HP, SIM, Paspor)
    if len(s) >= 10:
        return f"{s[:6]}{'*' * max(4, len(s) - 10)}{s[-4:]}"
    if len(s) >= 6:
        return f"{s[:2]}{'*' * (len(s) - 4)}{s[-2:]}"
    return "*" * len(s)


def apply_pii_masking_to_result(result: Dict[str, Any]) -> Dict[str, Any]:
    """Return a deep-copied OCR result with sensitive PII masked (UU PDP compliance)."""
    out = copy.deepcopy(result)
    if isinstance(out.get("full_text"), str):
        out["full_text"] = mask_pii_in_text(out["full_text"])
    if isinstance(out.get("structured_data"), dict):
        flds = out["structured_data"].get("fields")
        if isinstance(flds, dict):
            out["structured_data"]["fields"] = {
                k: mask_sensitive_field_value(k, v) for k, v in flds.items()
            }
        # Also mask KK family member NIKs or line items if present
        for list_key in ("anggota_keluarga", "line_items", "items"):
            rows = out["structured_data"].get(list_key)
            if isinstance(rows, list):
                for row in rows:
                    if isinstance(row, dict):
                        for rk, rv in list(row.items()):
                            row[rk] = mask_sensitive_field_value(rk, rv)
    if isinstance(out.get("pages"), list):
        for pg in out["pages"]:
            if not isinstance(pg, dict):
                continue
            if isinstance(pg.get("text"), str):
                pg["text"] = mask_pii_in_text(pg["text"])
            if isinstance(pg.get("blocks"), list):
                for blk in pg["blocks"]:
                    if isinstance(blk, dict) and isinstance(blk.get("text"), str):
                        blk["text"] = mask_pii_in_text(blk["text"])
            st = pg.get("structured")
            if isinstance(st, dict) and isinstance(st.get("fields"), dict):
                st["fields"] = {
                    k: mask_sensitive_field_value(k, v) for k, v in st["fields"].items()
                }
    return out


def apply_pii_masking_to_batch(batch: Dict[str, Any]) -> Dict[str, Any]:
    """Return a deep-copied batch payload with all documents' PII masked."""
    out = copy.deepcopy(batch)
    if isinstance(out.get("documents"), list):
        out["documents"] = [apply_pii_masking_to_result(d) for d in out["documents"]]
    return out


def _style_header_row(ws, row_idx: int = 1) -> None:
    for cell in ws[row_idx]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT


def filter_result_fields(result: Dict[str, Any], selected_fields: Optional[List[str]] = None) -> Dict[str, Any]:
    """Filter structured fields to only the ordered list configured in dynamic export_fields."""
    if not selected_fields:
        return result
    wanted = [str(f).strip().lower() for f in selected_fields if str(f).strip()]
    if not wanted:
        return result
    out = dict(result)
    if isinstance(out.get("structured_data"), dict) and isinstance(out["structured_data"].get("fields"), dict):
        src_f = out["structured_data"]["fields"]
        out["structured_data"] = {
            **out["structured_data"],
            "fields": {k: src_f.get(k) for k in wanted if k in src_f},
        }
    if isinstance(out.get("pages"), list):
        new_pages = []
        for pg in out["pages"]:
            pg_c = dict(pg)
            st = pg_c.get("structured")
            if isinstance(st, dict) and isinstance(st.get("fields"), dict):
                src_f = st["fields"]
                pg_c["structured"] = {
                    **st,
                    "fields": {k: src_f.get(k) for k in wanted if k in src_f},
                }
            new_pages.append(pg_c)
        out["pages"] = new_pages
    return out


def render_dynamic_filename(pattern: str, result: Dict[str, Any], fallback_stem: str) -> str:
    """Render dynamic filename from pattern like '{doc_type}_{invoice_number}_{date}' safely."""
    pat = str(pattern or "").strip()
    if not pat:
        return fallback_stem
    fields: Dict[str, Any] = {}
    if isinstance(result.get("structured_data"), dict):
        fields.update(result["structured_data"].get("fields") or {})
    for pg in result.get("pages") or []:
        st = pg.get("structured") or {}
        if isinstance(st, dict) and isinstance(st.get("fields"), dict):
            for k, v in st["fields"].items():
                if v not in (None, "") and not fields.get(k):
                    fields[k] = v
    ctx = {
        "filename": fallback_stem,
        "doc_type": str(result.get("doc_type") or "doc").upper(),
        **{str(k).lower(): str(v or "") for k, v in fields.items()},
    }

    def _sub(m: re.Match) -> str:
        key = m.group(1).strip().lower()
        val = str(ctx.get(key) or "").strip()
        return re.sub(r"[^A-Za-z0-9_\-]+", "_", val).strip("_")

    rendered = re.sub(r"\{([A-Za-z0-9_]+)\}", _sub, pat)
    rendered = re.sub(r"[^A-Za-z0-9_\-]+", "_", rendered).strip("_")
    return rendered[:100] if rendered else fallback_stem


def export_to_csv(result: Dict[str, Any], selected_fields: Optional[List[str]] = None) -> bytes:
    """Export structured metadata fields (and line items if present) to UTF-8 BOM CSV for Excel/ERP."""
    data = filter_result_fields(result, selected_fields)
    fields: Dict[str, Any] = {}
    if isinstance(data.get("structured_data"), dict):
        fields.update(data["structured_data"].get("fields") or {})
    for pg in data.get("pages") or []:
        st = pg.get("structured") or {}
        if isinstance(st, dict) and isinstance(st.get("fields"), dict):
            for k, v in st["fields"].items():
                if k not in fields or not fields[k]:
                    fields[k] = v

    sio = io.StringIO()
    writer = csv.writer(sio)
    if fields:
        keys = list(fields.keys())
        writer.writerow(["filename", "doc_type", *keys])
        writer.writerow([data.get("filename", ""), data.get("doc_type", ""), *[fields.get(k) or "" for k in keys]])
    else:
        writer.writerow(["filename", "doc_type", "full_text"])
        writer.writerow([data.get("filename", ""), data.get("doc_type", ""), export_to_txt(data).decode("utf-8", errors="ignore")])
    return ("\ufeff" + sio.getvalue()).encode("utf-8")


def export_to_txt(result: Dict[str, Any]) -> bytes:
    """Serialize OCR result into clean UTF-8 plain text."""
    parts = []
    pages = result.get("pages", [])
    if pages:
        for page in pages:
            if len(pages) > 1:
                parts.append(f"=== Halaman {page.get('page', 1)} ===")
            parts.append(page.get("full_text", ""))
            parts.append("")
    else:
        parts.append(result.get("full_text", ""))
    return "\n".join(parts).strip().encode("utf-8")


def export_to_json(result: Dict[str, Any]) -> bytes:
    """Serialize OCR result into pretty-printed UTF-8 JSON."""
    return json.dumps(result, ensure_ascii=False, indent=2, default=str).encode("utf-8")


def export_to_xlsx(result: Dict[str, Any]) -> bytes:
    """Build a multi-sheet Excel workbook (.xlsx) from a single OCR result."""
    wb = Workbook()

    # Sheet 1: Ringkasan & Teks
    ws_summary = wb.active
    ws_summary.title = "Hasil OCR"
    ws_summary.append(["Halaman", "Teks Lengkap", "Jumlah Blok", "Rata-rata Akurasi (%)"])
    _style_header_row(ws_summary, 1)

    pages = result.get("pages", [])
    if not pages and result.get("full_text"):
        pages = [
            {
                "page": 1,
                "full_text": result.get("full_text", ""),
                "blocks": [],
                "avg_confidence": result.get("avg_confidence", 0.0),
                "structured": result.get("structured_data", {}),
            }
        ]

    for page in pages:
        ws_summary.append(
            [
                page.get("page", 1),
                page.get("full_text", ""),
                len(page.get("blocks", [])),
                round(float(page.get("avg_confidence", 0.0)) * 100, 2),
            ]
        )
        ws_summary.cell(row=ws_summary.max_row, column=2).alignment = Alignment(
            wrap_text=True, vertical="top"
        )

    ws_summary.column_dimensions["A"].width = 12
    ws_summary.column_dimensions["B"].width = 80
    ws_summary.column_dimensions["C"].width = 15
    ws_summary.column_dimensions["D"].width = 22

    # Sheet 2: Data Terstruktur (all 23 document classes supported!)
    doc_type = result.get("doc_type", "general")
    has_structured = any(
        (page.get("structured") or result.get("structured_data") or {}).get("fields")
        or (page.get("structured") or result.get("structured_data") or {}).get("rows")
        for page in pages
    )
    if (doc_type == "table" or has_structured) and pages:
        ws_struct = wb.create_sheet(title="Data Terstruktur")
        if doc_type == "table":
            for page in pages:
                parsed = page.get("structured") or result.get("structured_data") or {}
                headers = parsed.get("headers", [])
                rows = parsed.get("rows", [])
                if len(pages) > 1:
                    ws_struct.append([f"--- Halaman {page.get('page', 1)} ---"])
                if headers:
                    ws_struct.append(headers)
                    _style_header_row(ws_struct, ws_struct.max_row)
                for r in rows:
                    ws_struct.append(r)
                ws_struct.append([])
        else:
            ws_struct.append(["Halaman", "Field", "Nilai"])
            _style_header_row(ws_struct, 1)
            for page in pages:
                parsed = page.get("structured") or result.get("structured_data") or {}
                fields = parsed.get("fields", {})
                for k, v in fields.items():
                    ws_struct.append([page.get("page", 1), k, v or ""])
                for item in parsed.get("line_items", []):
                    ws_struct.append(
                        [
                            page.get("page", 1),
                            "item",
                            f"{item.get('description') or item.get('raw', '')} ({item.get('amount', '')})",
                        ]
                    )
            ws_struct.column_dimensions["A"].width = 12
            ws_struct.column_dimensions["B"].width = 26
            ws_struct.column_dimensions["C"].width = 55

    # Sheet 2b: Dedicated Tabel Line-Item (Invoice / KK / Rekening Koran)
    all_line_items: List[tuple[int, Dict[str, Any]]] = []
    for page in pages:
        parsed = page.get("structured") or result.get("structured_data") or {}
        for item in parsed.get("line_items") or []:
            if isinstance(item, dict):
                all_line_items.append((page.get("page", 1), item))
    if all_line_items:
        ws_li = wb.create_sheet(title="Tabel Line-Item")
        # Collect clean column keys excluding internal 'raw'
        li_keys: List[str] = []
        for _, it in all_line_items:
            for k in it.keys():
                if k != "raw" and k not in li_keys:
                    li_keys.append(k)
        ws_li.append(["Halaman", *[k.replace("_", " ").upper() for k in li_keys]])
        _style_header_row(ws_li, 1)
        ws_li.freeze_panes = "A2"
        for pno, it in all_line_items:
            ws_li.append([pno, *[it.get(k) if it.get(k) is not None else "" for k in li_keys]])
        ws_li.column_dimensions["A"].width = 10
        for ci in range(2, len(li_keys) + 2):
            col_l = ws_li.cell(row=1, column=ci).column_letter
            ws_li.column_dimensions[col_l].width = 36 if li_keys[ci - 2] in ("description", "keterangan", "nama") else 18

    # Sheet 3: Detail Blok & Koordinat
    ws_blocks = wb.create_sheet(title="Detail Blok")
    ws_blocks.append(["Halaman", "No", "Teks", "Confidence (%)", "Koordinat Box"])
    _style_header_row(ws_blocks, 1)

    for page in pages:
        pno = page.get("page", 1)
        for idx, b in enumerate(page.get("blocks", []), start=1):
            ws_blocks.append(
                [
                    pno,
                    idx,
                    b.get("text", ""),
                    round(float(b.get("confidence", 0.0)) * 100, 2),
                    json.dumps(b.get("box", [])),
                ]
            )
    ws_blocks.column_dimensions["A"].width = 10
    ws_blocks.column_dimensions["B"].width = 8
    ws_blocks.column_dimensions["C"].width = 55
    ws_blocks.column_dimensions["D"].width = 16
    ws_blocks.column_dimensions["E"].width = 40

    # Sheet 4: Elemen Visual (QR, Materai, Tanda Tangan)
    has_any_vis = any(page.get("visual_elements") for page in pages)
    if has_any_vis:
        ws_vis = wb.create_sheet(title="QR Materai TTD")
        ws_vis.append(["Halaman", "Kategori", "Label / Tipe", "Isi / Detail", "Confidence (%)"])
        _style_header_row(ws_vis, 1)
        for page in pages:
            pno = page.get("page", 1)
            ve = page.get("visual_elements") or {}
            for qr in ve.get("qr_codes", []):
                ws_vis.append([pno, "QR Code", qr.get("type", "QR"), qr.get("data", ""), round(float(qr.get("confidence", 0)) * 100, 1)])
            for mat in ve.get("materai", []):
                ws_vis.append([pno, "Materai", mat.get("label", "Materai"), mat.get("method", ""), round(float(mat.get("confidence", 0)) * 100, 1)])
            for sig in ve.get("signatures", []):
                ws_vis.append([pno, "Tanda Tangan", sig.get("label", "Tanda Tangan"), f"Tinta {sig.get('ink_color', '')}", round(float(sig.get("confidence", 0)) * 100, 1)])
        ws_vis.column_dimensions["A"].width = 10
        ws_vis.column_dimensions["B"].width = 16
        ws_vis.column_dimensions["C"].width = 24
        ws_vis.column_dimensions["D"].width = 55
        ws_vis.column_dimensions["E"].width = 16

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_to_searchable_pdf(
    result: Dict[str, Any],
    preview_fallback_bytes: Optional[bytes] = None,
) -> bytes:
    """Create a 100% offline Searchable PDF with invisible selectable text layer (render_mode=3).

    Users can press Ctrl+F to search or drag-select to copy text directly on top of the scanned image.
    """
    pdf = fitz.open()
    pages = result.get("pages") or []
    if not pages:
        pages = [
            {
                "page": 1,
                "full_text": result.get("full_text", ""),
                "blocks": result.get("blocks", []),
                "preview_base64": result.get("preview_base64", ""),
            }
        ]

    for idx, pg in enumerate(pages):
        img_bytes: Optional[bytes] = None
        b64 = pg.get("preview_base64")
        if b64:
            try:
                img_bytes = base64.b64decode(b64)
            except Exception:
                img_bytes = None
        if not img_bytes and idx == 0 and preview_fallback_bytes:
            img_bytes = preview_fallback_bytes

        if img_bytes:
            with Image.open(io.BytesIO(img_bytes)) as im:
                img_w, img_h = im.size
            # Normalize to A4-friendly point width (595pt) preserving aspect ratio
            page_w = 595.0
            scale = page_w / max(1.0, float(img_w))
            page_h = max(100.0, float(img_h) * scale)
            page = pdf.new_page(width=page_w, height=page_h)
            page.insert_image(fitz.Rect(0, 0, page_w, page_h), stream=img_bytes)

            blocks = pg.get("blocks") or []
            if blocks:
                for b in blocks:
                    txt = str(b.get("text") or "").strip()
                    box = b.get("box") or []
                    if not txt or len(box) < 4:
                        continue
                    xs = [float(pt[0]) for pt in box]
                    ys = [float(pt[1]) for pt in box]
                    x1, x2 = min(xs) * scale, max(xs) * scale
                    y1, y2 = min(ys) * scale, max(ys) * scale
                    bh = max(4.0, y2 - y1)
                    bw = max(8.0, x2 - x1)
                    # Fit font size to box height & width
                    font_size = max(4.0, min(bh * 0.85, (bw / max(1, len(txt))) * 1.85))
                    try:
                        page.insert_text(
                            fitz.Point(x1, y2 - bh * 0.15),
                            txt,
                            fontsize=font_size,
                            fontname="helv",
                            render_mode=3,  # Invisible selectable text layer!
                        )
                    except Exception:
                        pass
            else:
                # Fallback: invisible full_text block for Ctrl+F searchability
                ft = str(pg.get("full_text") or "").strip()
                if ft:
                    page.insert_textbox(
                        fitz.Rect(24, 24, page_w - 24, page_h - 24),
                        ft,
                        fontsize=8,
                        fontname="helv",
                        render_mode=3,
                    )
        else:
            # No image available: create clean readable text PDF page
            page = pdf.new_page(width=595.0, height=842.0)
            ft = str(pg.get("full_text") or "").strip() or "(Halaman kosong)"
            page.insert_textbox(
                fitz.Rect(36, 36, 559, 806),
                ft,
                fontsize=10,
                fontname="helv",
            )

    out = pdf.tobytes(garbage=3, deflate=True)
    pdf.close()
    return out


def export_documents_rekap_xlsx(documents: List[Dict[str, Any]]) -> bytes:
    """Export multiple selected documents into an ERP/Finance-ready Excel workbook.

    Sheet 1: Ringkasan Rekap (all selected docs).
    Sheet 2..N: Dedicated sheet per document class with clean metadata columns.
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "Ringkasan Rekap"
    ws.append(
        [
            "No",
            "Waktu",
            "Nama File",
            "Class Dokumen",
            "Status Verifikasi",
            "Akurasi (%)",
            "Ukuran (KB)",
            "Halaman",
            "Diedit",
            "Ringkasan Teks",
        ]
    )
    _style_header_row(ws, 1)
    ws.freeze_panes = "A2"

    by_class: Dict[str, List[Dict[str, Any]]] = {}
    for idx, d in enumerate(documents, start=1):
        dt = str(d.get("doc_type") or "general").lower()
        by_class.setdefault(dt, []).append(d)
        ws.append(
            [
                idx,
                str(d.get("created_at") or "")[:19].replace("T", " "),
                d.get("filename", ""),
                dt.upper(),
                d.get("verification_status", "approved"),
                round(float(d.get("avg_confidence", 0.0)) * 100, 2),
                round(float(d.get("file_size_bytes", 0)) / 1024.0, 1),
                d.get("processed_pages", 1),
                "Ya" if d.get("is_edited") else "Tidak",
                (d.get("full_text") or "")[:300],
            ]
        )
        ws.cell(row=ws.max_row, column=10).alignment = Alignment(wrap_text=True, vertical="top")

    widths = [6, 20, 32, 16, 16, 13, 13, 10, 10, 60]
    for ci, w in enumerate(widths, start=1):
        ws.column_dimensions[ws.cell(row=1, column=ci).column_letter].width = w

    # Dedicated clean metadata sheet per class (e.g. Rekap INVOICE, Rekap KWITANSI, Rekap KTP)
    used_titles = {"Ringkasan Rekap"}
    for cls_code, cls_docs in by_class.items():
        all_keys: List[str] = []
        for d in cls_docs:
            fields = (d.get("structured_data") or {}).get("fields") or {}
            for k in fields.keys():
                if k not in all_keys:
                    all_keys.append(k)
        if not all_keys:
            continue
        raw_title = f"Rekap {cls_code.upper()}"[:31]
        sheet_title = raw_title
        n = 2
        while sheet_title in used_titles:
            sheet_title = f"{raw_title[:28]}_{n}"
            n += 1
        used_titles.add(sheet_title)

        ws_c = wb.create_sheet(title=sheet_title)
        headers = ["No", "Waktu", "Nama File", "Status", "Akurasi (%)", *[k.replace("_", " ").upper() for k in all_keys]]
        ws_c.append(headers)
        _style_header_row(ws_c, 1)
        ws_c.freeze_panes = "A2"

        for idx, d in enumerate(cls_docs, start=1):
            fields = (d.get("structured_data") or {}).get("fields") or {}
            ws_c.append(
                [
                    idx,
                    str(d.get("created_at") or "")[:19].replace("T", " "),
                    d.get("filename", ""),
                    d.get("verification_status", "approved"),
                    round(float(d.get("avg_confidence", 0.0)) * 100, 2),
                    *[fields.get(k) if fields.get(k) is not None else "" for k in all_keys],
                ]
            )
        base_w = [6, 20, 32, 14, 13]
        for ci, w in enumerate(base_w, start=1):
            ws_c.column_dimensions[ws_c.cell(row=1, column=ci).column_letter].width = w
        for ci in range(len(base_w) + 1, len(headers) + 1):
            ws_c.column_dimensions[ws_c.cell(row=1, column=ci).column_letter].width = 24

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_batch_to_xlsx(batch: Dict[str, Any]) -> bytes:
    """Export an entire batch of OCR documents into a single consolidated Excel file."""
    wb = Workbook()
    docs: List[Dict[str, Any]] = batch.get("documents", [])

    # Sheet 1: Ringkasan Batch
    ws = wb.active
    ws.title = "Ringkasan Batch"
    ws.append(
        [
            "No",
            "Nama File",
            "Jenis Dokumen",
            "Halaman",
            "Akurasi (%)",
            "Waktu (dtk)",
            "Diedit",
            "Teks Hasil OCR",
        ]
    )
    _style_header_row(ws, 1)

    for idx, d in enumerate(docs, start=1):
        ws.append(
            [
                idx,
                d.get("filename", ""),
                d.get("doc_type", ""),
                d.get("processed_pages", 1),
                round(float(d.get("avg_confidence", 0.0)) * 100, 2),
                round(float(d.get("elapsed_seconds", 0.0)), 2),
                "Ya" if d.get("is_edited") else "Tidak",
                d.get("full_text", ""),
            ]
        )
        ws.cell(row=ws.max_row, column=8).alignment = Alignment(
            wrap_text=True, vertical="top"
        )

    ws.column_dimensions["A"].width = 6
    ws.column_dimensions["B"].width = 30
    ws.column_dimensions["C"].width = 15
    ws.column_dimensions["D"].width = 10
    ws.column_dimensions["E"].width = 14
    ws.column_dimensions["F"].width = 12
    ws.column_dimensions["G"].width = 10
    ws.column_dimensions["H"].width = 75

    # Sheet 2: Data Terstruktur Gabungan (sangat berguna untuk Batch KTP / Batch Invoice!)
    all_field_keys: List[str] = []
    for d in docs:
        fields = (d.get("structured_data") or {}).get("fields") or {}
        for k in fields.keys():
            if k not in all_field_keys:
                all_field_keys.append(k)

    if all_field_keys:
        ws_s = wb.create_sheet(title="Data Terstruktur")
        ws_s.append(["Nama File", *all_field_keys])
        _style_header_row(ws_s, 1)
        for d in docs:
            fields = (d.get("structured_data") or {}).get("fields") or {}
            ws_s.append([d.get("filename", ""), *[fields.get(k) or "" for k in all_field_keys]])
        ws_s.column_dimensions["A"].width = 30
        for col_idx in range(2, len(all_field_keys) + 2):
            col_letter = ws_s.cell(row=1, column=col_idx).column_letter
            ws_s.column_dimensions[col_letter].width = 24

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_to_searchable_pdf(
    result: Dict[str, Any],
    preview_fallback_bytes: Optional[bytes] = None,
) -> bytes:
    """Create a 100% offline Searchable PDF with invisible selectable text layer (render_mode=3).

    Users can press Ctrl+F to search or drag-select to copy text directly on top of the scanned image.
    """
    pdf = fitz.open()
    pages = result.get("pages") or []
    if not pages:
        pages = [
            {
                "page": 1,
                "full_text": result.get("full_text", ""),
                "blocks": result.get("blocks", []),
                "preview_base64": result.get("preview_base64", ""),
            }
        ]

    for idx, pg in enumerate(pages):
        img_bytes: Optional[bytes] = None
        b64 = pg.get("preview_base64")
        if b64:
            try:
                img_bytes = base64.b64decode(b64)
            except Exception:
                img_bytes = None
        if not img_bytes and idx == 0 and preview_fallback_bytes:
            img_bytes = preview_fallback_bytes

        if img_bytes:
            with Image.open(io.BytesIO(img_bytes)) as im:
                img_w, img_h = im.size
            # Normalize to A4-friendly point width (595pt) preserving aspect ratio
            page_w = 595.0
            scale = page_w / max(1.0, float(img_w))
            page_h = max(100.0, float(img_h) * scale)
            page = pdf.new_page(width=page_w, height=page_h)
            page.insert_image(fitz.Rect(0, 0, page_w, page_h), stream=img_bytes)

            blocks = pg.get("blocks") or []
            if blocks:
                for b in blocks:
                    txt = str(b.get("text") or "").strip()
                    box = b.get("box") or []
                    if not txt or len(box) < 4:
                        continue
                    xs = [float(pt[0]) for pt in box]
                    ys = [float(pt[1]) for pt in box]
                    x1, x2 = min(xs) * scale, max(xs) * scale
                    y1, y2 = min(ys) * scale, max(ys) * scale
                    bh = max(4.0, y2 - y1)
                    bw = max(8.0, x2 - x1)
                    # Fit font size to box height & width
                    font_size = max(4.0, min(bh * 0.85, (bw / max(1, len(txt))) * 1.85))
                    try:
                        page.insert_text(
                            fitz.Point(x1, y2 - bh * 0.15),
                            txt,
                            fontsize=font_size,
                            fontname="helv",
                            render_mode=3,  # Invisible selectable text layer!
                        )
                    except Exception:
                        pass
            else:
                # Fallback: invisible full_text block for Ctrl+F searchability
                ft = str(pg.get("full_text") or "").strip()
                if ft:
                    page.insert_textbox(
                        fitz.Rect(24, 24, page_w - 24, page_h - 24),
                        ft,
                        fontsize=8,
                        fontname="helv",
                        render_mode=3,
                    )
        else:
            # No image available: create clean readable text PDF page
            page = pdf.new_page(width=595.0, height=842.0)
            ft = str(pg.get("full_text") or "").strip() or "(Halaman kosong)"
            page.insert_textbox(
                fitz.Rect(36, 36, 559, 806),
                ft,
                fontsize=10,
                fontname="helv",
            )

    out = pdf.tobytes(garbage=3, deflate=True)
    pdf.close()
    return out


def export_documents_rekap_xlsx(documents: List[Dict[str, Any]]) -> bytes:
    """Export multiple selected documents into an ERP/Finance-ready Excel workbook.

    Sheet 1: Ringkasan Rekap (all selected docs).
    Sheet 2..N: Dedicated sheet per document class with clean metadata columns.
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "Ringkasan Rekap"
    ws.append(
        [
            "No",
            "Waktu",
            "Nama File",
            "Class Dokumen",
            "Status Verifikasi",
            "Akurasi (%)",
            "Ukuran (KB)",
            "Halaman",
            "Diedit",
            "Ringkasan Teks",
        ]
    )
    _style_header_row(ws, 1)
    ws.freeze_panes = "A2"

    by_class: Dict[str, List[Dict[str, Any]]] = {}
    for idx, d in enumerate(documents, start=1):
        dt = str(d.get("doc_type") or "general").lower()
        by_class.setdefault(dt, []).append(d)
        ws.append(
            [
                idx,
                str(d.get("created_at") or "")[:19].replace("T", " "),
                d.get("filename", ""),
                dt.upper(),
                d.get("verification_status", "approved"),
                round(float(d.get("avg_confidence", 0.0)) * 100, 2),
                round(float(d.get("file_size_bytes", 0)) / 1024.0, 1),
                d.get("processed_pages", 1),
                "Ya" if d.get("is_edited") else "Tidak",
                (d.get("full_text") or "")[:300],
            ]
        )
        ws.cell(row=ws.max_row, column=10).alignment = Alignment(wrap_text=True, vertical="top")

    widths = [6, 20, 32, 16, 16, 13, 13, 10, 10, 60]
    for ci, w in enumerate(widths, start=1):
        ws.column_dimensions[ws.cell(row=1, column=ci).column_letter].width = w

    # Dedicated clean metadata sheet per class (e.g. Rekap INVOICE, Rekap KWITANSI, Rekap KTP)
    used_titles = {"Ringkasan Rekap"}
    for cls_code, cls_docs in by_class.items():
        all_keys: List[str] = []
        for d in cls_docs:
            fields = (d.get("structured_data") or {}).get("fields") or {}
            for k in fields.keys():
                if k not in all_keys:
                    all_keys.append(k)
        if not all_keys:
            continue
        raw_title = f"Rekap {cls_code.upper()}"[:31]
        sheet_title = raw_title
        n = 2
        while sheet_title in used_titles:
            sheet_title = f"{raw_title[:28]}_{n}"
            n += 1
        used_titles.add(sheet_title)

        ws_c = wb.create_sheet(title=sheet_title)
        headers = ["No", "Waktu", "Nama File", "Status", "Akurasi (%)", *[k.replace("_", " ").upper() for k in all_keys]]
        ws_c.append(headers)
        _style_header_row(ws_c, 1)
        ws_c.freeze_panes = "A2"

        for idx, d in enumerate(cls_docs, start=1):
            fields = (d.get("structured_data") or {}).get("fields") or {}
            ws_c.append(
                [
                    idx,
                    str(d.get("created_at") or "")[:19].replace("T", " "),
                    d.get("filename", ""),
                    d.get("verification_status", "approved"),
                    round(float(d.get("avg_confidence", 0.0)) * 100, 2),
                    *[fields.get(k) if fields.get(k) is not None else "" for k in all_keys],
                ]
            )
        base_w = [6, 20, 32, 14, 13]
        for ci, w in enumerate(base_w, start=1):
            ws_c.column_dimensions[ws_c.cell(row=1, column=ci).column_letter].width = w
        for ci in range(len(base_w) + 1, len(headers) + 1):
            ws_c.column_dimensions[ws_c.cell(row=1, column=ci).column_letter].width = 24

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
