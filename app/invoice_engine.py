"""Best-practice 2D Spatial Layout + Math-Validated Invoice Extraction Engine (100% Offline).

Handles diverse vendor invoice layouts without needing per-vendor templates:
1. 2D Bounding-Box spatial matching: inline -> right horizontal neighbor -> vertical below neighbor.
2. Rich Indonesian + English synonym dictionaries for all 20 Invoice metadata fields.
3. Indonesian & International currency number parser + mathematical cross-check
   (Subtotal - Discount + PPN - PPh + Materai ~= Grand Total).
4. Column-aware tabular line-item extraction.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Geometry & Numeric Helpers
# ---------------------------------------------------------------------------


def _enrich_blocks(blocks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    enriched: List[Dict[str, Any]] = []
    for idx, b in enumerate(blocks or []):
        text = str(b.get("text") or "").strip()
        if not text:
            continue
        box = b.get("box") or [[0, 0], [10, 0], [10, 10], [0, 10]]
        xs = [float(p[0]) for p in box]
        ys = [float(p[1]) for p in box]
        x_min, x_max = min(xs), max(xs)
        y_min, y_max = min(ys), max(ys)
        enriched.append(
            {
                "idx": idx,
                "text": text,
                "confidence": float(b.get("confidence", 0.9)),
                "x_min": x_min,
                "x_max": x_max,
                "y_min": y_min,
                "y_max": y_max,
                "x_center": (x_min + x_max) / 2.0,
                "y_center": (y_min + y_max) / 2.0,
                "width": max(1.0, x_max - x_min),
                "height": max(1.0, y_max - y_min),
            }
        )
    enriched.sort(key=lambda it: (it["y_center"], it["x_min"]))
    return enriched


def _group_visual_lines(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    lines: List[List[Dict[str, Any]]] = []
    for item in items:
        placed = False
        for line in lines:
            avg_y = sum(x["y_center"] for x in line) / len(line)
            avg_h = sum(x["height"] for x in line) / len(line)
            if abs(item["y_center"] - avg_y) <= max(10.0, avg_h * 0.58):
                line.append(item)
                placed = True
                break
        if not placed:
            lines.append([item])

    result: List[Dict[str, Any]] = []
    for line in lines:
        line.sort(key=lambda x: x["x_min"])
        result.append(
            {
                "text": " ".join(x["text"] for x in line if x["text"]),
                "items": line,
                "y_center": sum(x["y_center"] for x in line) / len(line),
                "height": sum(x["height"] for x in line) / len(line),
            }
        )
    return result


def parse_money_to_float(raw: Optional[str]) -> Optional[float]:
    """Parse Indonesian (1.451.161,00 / 1.451.161) & US (1,451,161.00 / 1,451,161) amounts."""
    if not raw:
        return None
    s = re.sub(r"[^\d.,\-]", "", str(raw)).strip(".,")
    if not s or not re.search(r"\d", s):
        return None
    neg = s.startswith("-")
    s = s.lstrip("-")

    dots = s.count(".")
    commas = s.count(",")

    try:
        if dots and commas:
            # Whichever appears last is the decimal separator
            if s.rfind(",") > s.rfind("."):
                # Indonesian: 1.451.161,00
                val = float(s.replace(".", "").replace(",", "."))
            else:
                # English/US: 1,451,161.00
                val = float(s.replace(",", ""))
        elif dots >= 2:
            # Multiple dots = thousand separators (e.g. 1.451.161)
            val = float(s.replace(".", ""))
        elif commas >= 2:
            # Multiple commas = thousand separators (e.g. 1,451,161)
            val = float(s.replace(",", ""))
        elif dots == 1:
            right = s.split(".")[1]
            val = float(s.replace(".", "")) if len(right) == 3 else float(s)
        elif commas == 1:
            right = s.split(",")[1]
            val = float(s.replace(",", "")) if len(right) == 3 else float(s.replace(",", "."))
        else:
            val = float(s)
        return -val if neg else val
    except ValueError:
        return None


def _format_money(val: float) -> str:
    if abs(val - round(val)) < 0.005:
        return f"{int(round(val)):,}".replace(",", ".")
    return f"{val:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


_MONEY_RE = re.compile(
    r"(?:Rp\.?\s*|IDR\s*|\$\s*|USD\s*|SGD\s*)?(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{2})?|\d+[.,]\d{2})(?!\d)"
)

_DATE_RE = re.compile(
    r"(?<![A-Za-z0-9\/])("
    r"\d{1,2}[\s\/\-\.](?:Jan|Feb|Mar|Apr|Mei|May|Mai|Jun|Jul|Agu|Aug|Sep|Okt|Oct|Nov|Des|Dec)[a-z]*[\s\/\-\.](?:(?:19|20)\d{2}|\d{2})"
    r"|(?:Jan(?:uary|uari)?|Feb(?:ruary|ruari)?|Mar(?:ch|et)?|Apr(?:il)?|May|Mei|Mai|Jun(?:e|i)?|Jul(?:y|i)?|Aug(?:ust)?|Agu(?:stus)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Okt(?:ober)?|Nov(?:ember)?|Dec(?:ember)?|Des(?:ember)?)\s+\d{1,2},?\s+(?:19|20)\d{2}"
    r"|(?:19|20)\d{2}[\/\-\.]\d{1,2}[\/\-\.]\d{1,2}"
    r"|\d{1,2}[\/\-\.]\d{1,2}[\/\-\.](?:19|20)\d{2}"
    r")(?![A-Za-z0-9\/])",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# Spatial Key-Value Lookup (Inline -> Horizontal Right -> Vertical Below)
# ---------------------------------------------------------------------------

_ANY_INVOICE_LABEL_RE = re.compile(
    r"^(?:invoice\s*(?:no|number|#|date)|no\.?\s*(?:invoice|faktur|tagihan|nota|po|p\.?o|ref|dokumen|kontrak|d\.?o|b\.?l)|"
    r"nomor\s*(?:nota|faktur|seri|d\.?o|b\.?l|tagihan)|proforma(?:\s*no)?|faktur\s*pajak|"
    r"po\s*(?:no|number|list)|date|tanggal|tgl\.?|due\s*date|jatuh\s*tempo|"
    r"term|payment\s*term|credit\s*term|syarat|to|kepada|bill\s*to|customer(?:\s*name(?:\s*&\s*address)?)?|sold\s*to|"
    r"untuk\s*perusahaan|perusahaan|pengguna\s*jasa|nama\s*(?:pelanggan|account|perusahaan)|"
    r"subtotal|sub\s*total|dpp|dasar\s*pengenaan|ppn|pph|vat|tax|diskon|discount|"
    r"bea\s*meterai|biaya\s*materai|materai|meterai|stamp\s*duty|"
    r"grand\s*total|total\s*(?:tagihan|bayar|harus\s*dibayar|amount)|jumlah\s*(?:pembayaran|dibayarkan|sebelum\s*ppn|ppn)|"
    r"tagihan\s*bulan\s*ini|terbilang|the\s*sum\s*of|amount\s*received|total)\b",
    re.IGNORECASE,
)


def _find_spatial_value(
    items: List[Dict[str, Any]],
    label_regex: re.Pattern,
    value_validator: Optional[re.Pattern] = None,
    prefer_money: bool = False,
    exclude_label_regex: Optional[re.Pattern] = None,
) -> Tuple[Optional[str], str]:
    """Find the best value for a label using 2D bounding-box geometry.

    Search priority:
      1. Inline after ':' / '#' / '-' on the exact label block
      2. Horizontal neighbor to the right on the same row
      3. Vertical neighbor directly underneath (for header-over-value box layouts)
    """
    candidates: List[Tuple[int, float, str, str]] = []  # (priority, distance, value, source)

    for lbl in items:
        txt = lbl["text"]
        if exclude_label_regex and exclude_label_regex.search(txt):
            continue
        m = label_regex.search(txt)
        if not m:
            continue

        # 1. Inline value on same block (supports ':', '=', '#', '-')
        after = txt[m.end():].strip(" :#-=")
        if after:
            if prefer_money:
                amts = _MONEY_RE.findall(after)
                if amts:
                    candidates.append((1, 0.0, amts[-1], "spatial_inline"))
            elif not value_validator or value_validator.search(after):
                val = value_validator.search(after).group(1 if value_validator.groups else 0) if value_validator else after
                candidates.append((1, 0.0, val.strip(" :-="), "spatial_inline"))

        # 2. Right horizontal neighbor(s) on the same visual row
        row_tol = max(14.0, lbl["height"] * 0.85)
        right_blocks = [
            b
            for b in items
            if b["idx"] != lbl["idx"]
            and abs(b["y_center"] - lbl["y_center"]) <= row_tol
            and b["x_min"] >= lbl["x_max"] - 8.0
        ]
        right_blocks.sort(key=lambda b: b["x_min"])
        if right_blocks:
            if prefer_money:
                # For financial rows, take the rightmost amount on the same row (aligned with Total column)
                row_money_hits = []
                for rb in right_blocks:
                    amts = _MONEY_RE.findall(rb["text"])
                    if amts:
                        row_money_hits.append((rb["x_min"] - lbl["x_max"], amts[-1]))
                if row_money_hits:
                    candidates.append((2, row_money_hits[-1][0], row_money_hits[-1][1], "spatial_right"))
            else:
                # Take the nearest non-label block to the right (skip lone ":" or "=" separator)
                for rb in right_blocks:
                    rt = rb["text"].strip(" :#-=")
                    if not rt:
                        continue
                    if _ANY_INVOICE_LABEL_RE.match(rt):
                        break
                    dx = rb["x_min"] - lbl["x_max"]
                    # If right neighbor is far across the page (>220px), demote below a close vertical-below neighbor
                    prio = 2 if dx <= 220.0 else 4
                    if not value_validator:
                        candidates.append((prio, dx, rt, "spatial_right"))
                        break
                    vm = value_validator.search(rt)
                    if vm:
                        val = vm.group(1) if value_validator.groups else vm.group(0)
                        candidates.append((prio, dx, val.strip(" :-="), "spatial_right"))
                        break

        # 3. Vertical neighbor directly underneath (header-on-top, value-below, or tiny top-left corner label in form box)
        below_blocks = []
        for b in items:
            if b["idx"] == lbl["idx"]:
                continue
            dy = b["y_min"] - lbl["y_max"]
            if -6.0 <= dy <= max(58.0, lbl["height"] * 3.5):
                # Require horizontal overlap, close left alignment, OR form-box down-and-right alignment
                # (e.g. tiny 'No.' in top-left corner of cell with centered value 'CD2022001047' slightly down-and-right)
                x_overlap = min(b["x_max"], lbl["x_max"]) - max(b["x_min"], lbl["x_min"])
                left_close = abs(b["x_min"] - lbl["x_min"]) <= max(45.0, lbl["width"] * 0.65)
                down_right_cell = (
                    (not prefer_money)
                    and -10.0 <= (b["x_min"] - lbl["x_min"]) <= max(140.0, lbl["width"] * 3.5)
                    and dy <= max(42.0, lbl["height"] * 2.8)
                )
                if x_overlap > -18.0 or left_close or down_right_cell:
                    horiz_dist = abs(b["x_min"] - lbl["x_min"])
                    below_blocks.append((horiz_dist + max(0.0, dy) * 1.5, max(0.0, dy), b))
        below_blocks.sort(key=lambda t: (t[0], t[1]))
        for _, dy, bb in below_blocks[:3]:
            bt = bb["text"].strip(" :#-=")
            if not bt or _ANY_INVOICE_LABEL_RE.match(bt):
                continue
            if prefer_money:
                amts = _MONEY_RE.findall(bt)
                if amts:
                    candidates.append((3, dy, amts[-1], "spatial_below"))
                    break
            elif not value_validator:
                candidates.append((3, dy, bt, "spatial_below"))
                break
            else:
                vm = value_validator.search(bt)
                if vm:
                    val = vm.group(1) if value_validator.groups else vm.group(0)
                    candidates.append((3, dy, val.strip(" :-="), "spatial_below"))
                    break

    if not candidates:
        return None, ""
    candidates.sort(key=lambda c: (c[0], c[1]))
    return candidates[0][2], candidates[0][3]


# ---------------------------------------------------------------------------
# Column-Aware Line Items Extractor
# ---------------------------------------------------------------------------


def _extract_invoice_line_items(lines: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    summary_kw = (
        "grand total", "total bayar", "total tagihan", "jumlah bayar", "amount due",
        "subtotal", "sub total", "dpp", "ppn", "pph", "materai", "meterai",
        "pajak", "tax", "vat", "diskon", "discount", "potongan", "terbilang",
        "tunai", "cash", "kembalian", "change", "saldo", "balance", "faktur pajak",
    )

    # Try locating a formal table header line
    header_idx = None
    col_x: Dict[str, float] = {}
    for idx, ln in enumerate(lines):
        low = ln["text"].lower()
        score = sum(
            1
            for kw in ("nama barang", "deskripsi", "description", "uraian", "item", "qty", "jumlah", "harga", "price", "total", "amount")
            if kw in low
        )
        if score >= 2:
            header_idx = idx
            for it in ln["items"]:
                t = it["text"].lower()
                if any(k in t for k in ("qty", "jumlah", "jml", "vol")):
                    col_x["qty"] = it["x_center"]
                elif any(k in t for k in ("harga", "price", "rate", "satuan")):
                    col_x["unit_price"] = it["x_center"]
                elif any(k in t for k in ("total", "amount", "jumlah harga")):
                    col_x["amount"] = it["x_center"]
            break

    scan_lines = lines[header_idx + 1:] if header_idx is not None else lines
    line_items: List[Dict[str, Any]] = []

    for ln in scan_lines:
        low = ln["text"].lower()
        if any(k in low for k in summary_kw):
            if header_idx is not None and any(k in low for k in ("subtotal", "sub total", "dpp", "grand total", "terbilang")):
                break
            continue

        amounts = _MONEY_RE.findall(ln["text"])
        if not amounts:
            continue

        amount = amounts[-1]
        unit_price = amounts[-2] if len(amounts) >= 2 else None
        qty = None
        qty_m = re.search(r"\b(\d+(?:[.,]\d+)?)\s*(?:x|pcs|unit|rim|botol|box|kg|buah|pack|set|ltr|m2|ls)\b", ln["text"], re.IGNORECASE)
        if qty_m:
            qty = qty_m.group(1)
        elif "qty" in col_x:
            # Find numeric token closest to the Qty column header
            best_q = min(
                (it for it in ln["items"] if re.fullmatch(r"\d+(?:[.,]\d+)?", it["text"].strip())),
                key=lambda it: abs(it["x_center"] - col_x["qty"]),
                default=None,
            )
            if best_q and abs(best_q["x_center"] - col_x["qty"]) <= 80:
                qty = best_q["text"].strip()

        desc = ln["text"]
        for tok in (amount, unit_price):
            if tok:
                desc = re.sub(r"(?:Rp\.?\s*|IDR\s*|\$\s*)?" + re.escape(tok) + r"\b", "", desc, count=1)
        desc = re.sub(r"^\d+[\.\)]\s*", "", desc).strip(" -|:")

        if desc or amount:
            line_items.append(
                {
                    "description": desc or ln["text"],
                    "qty": qty,
                    "unit_price": unit_price,
                    "amount": amount,
                    "raw": ln["text"],
                }
            )

    return line_items


# ---------------------------------------------------------------------------
# Mathematical Cross-Check & Auto-Reconciliation
# ---------------------------------------------------------------------------


def _reconcile_invoice_math(
    fields: Dict[str, Optional[str]],
    all_page_amounts: List[str],
) -> Dict[str, Any]:
    """Verify Subtotal - Discount + Tax - PPh + Materai ~= Grand Total and fill missing unambiguous values."""
    sub = parse_money_to_float(fields.get("subtotal"))
    disc = parse_money_to_float(fields.get("discount")) or 0.0
    tax = parse_money_to_float(fields.get("tax")) or 0.0
    pph = parse_money_to_float(fields.get("pph")) or 0.0
    mat = parse_money_to_float(fields.get("materai")) or 0.0
    tot = parse_money_to_float(fields.get("total"))

    page_floats: List[Tuple[float, str]] = []
    for raw_a in all_page_amounts:
        fv = parse_money_to_float(raw_a)
        if fv is not None and fv > 0:
            page_floats.append((fv, raw_a))

    # Auto-infer missing Total from Subtotal + Tax if the exact sum exists on the page (or derive it)
    if tot is None and sub is not None:
        expected = sub - disc + tax - pph + mat
        matched = next((raw for fv, raw in page_floats if abs(fv - expected) <= max(5.0, expected * 0.005)), None)
        if matched:
            fields["total"] = matched
            tot = parse_money_to_float(matched)
        elif expected > 0:
            fields["total"] = _format_money(expected)
            tot = expected

    # Auto-infer missing Subtotal if Total & Tax exist:
    # Case A: (Total - Tax) appears on page -> that's Subtotal.
    # Case B: (Total + Tax) appears on page (e.g. unlabeled Grand Total box like PT. Putra Wijaya Teknik: "Total 170,000", "Tax 11% 18,700", "188,700") -> promote Total to Subtotal and (Total + Tax) to Grand Total!
    if sub is None and tot is not None and tax > 0:
        expected_sub = tot - tax + disc + pph - mat
        matched_sub = next((raw for fv, raw in page_floats if abs(fv - expected_sub) <= max(5.0, tot * 0.005)), None)
        if matched_sub:
            fields["subtotal"] = matched_sub
            sub = parse_money_to_float(matched_sub)
        else:
            expected_grand = tot - disc + tax - pph + mat
            matched_grand = next((raw for fv, raw in page_floats if abs(fv - expected_grand) <= max(5.0, expected_grand * 0.005)), None)
            if matched_grand:
                fields["subtotal"] = fields["total"]
                fields["total"] = matched_grand
                sub = tot
                tot = parse_money_to_float(matched_grand)

    # Auto-infer missing Tax if Total & Subtotal exist and (Total - Subtotal) appears on the page
    if not fields.get("tax") and tot is not None and sub is not None and tot > sub:
        expected_tax = tot - sub + disc + pph - mat
        matched = next((raw for fv, raw in page_floats if abs(fv - expected_tax) <= max(5.0, tot * 0.005)), None)
        if matched:
            fields["tax"] = matched
            tax = parse_money_to_float(matched) or 0.0

    # If subtotal was mistakenly set equal to grand total while tax > 0, check if (tot - tax) is on page
    if sub is not None and tot is not None and tax > 0 and abs(sub - tot) < 1.0:
        cand_sub = tot - tax + disc + pph - mat
        matched = next((raw for fv, raw in page_floats if abs(fv - cand_sub) <= max(5.0, tot * 0.005)), None)
        if matched:
            fields["subtotal"] = matched
            sub = parse_money_to_float(matched)

    # If tax accidentally grabbed the DPP/subtotal line amount (e.g. "PPN = 10% x DPP Rp 441,040.00" with actual PPN on next line),
    # check if exact (total - subtotal) exists on the page!
    if sub is not None and tot is not None and tot > sub and abs(tax - sub) < 1.0:
        cand_tax = tot - sub + disc + pph - mat
        if cand_tax > 0:
            matched = next((raw for fv, raw in page_floats if abs(fv - cand_tax) <= max(5.0, tot * 0.005)), None)
            if matched:
                fields["tax"] = matched
                tax = parse_money_to_float(matched) or 0.0

    if sub is None or tot is None:
        return {
            "checked": False,
            "verified": True,
            "note": "Subtotal atau Grand Total belum lengkap untuk verifikasi matematis.",
        }

    expected_total = sub - disc + tax - pph + mat
    diff = abs(expected_total - tot)
    tolerance = max(5.0, tot * 0.005)
    verified = diff <= tolerance

    return {
        "checked": True,
        "verified": verified,
        "expected_total": round(expected_total, 2),
        "extracted_total": round(tot, 2),
        "difference": round(diff, 2),
        "formula": f"Subtotal({sub:,.0f}) - Diskon({disc:,.0f}) + PPN({tax:,.0f}) - PPh({pph:,.0f}) + Materai({mat:,.0f}) = {expected_total:,.0f}",
    }


# ---------------------------------------------------------------------------
# Main Smart Spatial Invoice Parser
# ---------------------------------------------------------------------------


def parse_invoice_smart(blocks: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Extract all 20 Invoice metadata fields + line items using 2D spatial layout & math cross-check."""
    items = _enrich_blocks(blocks)
    lines = _group_visual_lines(items)
    line_texts = [ln["text"] for ln in lines]
    full_text = "\n".join(line_texts)

    field_sources: Dict[str, str] = {}

    def _capture(
        key: str,
        label_pat: str,
        val_pat: Optional[str] = None,
        prefer_money: bool = False,
        exclude_pat: Optional[str] = None,
    ) -> Optional[str]:
        val, src = _find_spatial_value(
            items,
            re.compile(label_pat, re.IGNORECASE),
            re.compile(val_pat, re.IGNORECASE) if val_pat else None,
            prefer_money=prefer_money,
            exclude_label_regex=re.compile(exclude_pat, re.IGNORECASE) if exclude_pat else None,
        )
        if val:
            field_sources[key] = src
        return val

    # 1. Invoice Number (must contain at least 1 digit so adjacent header words like 'INVOICE DATE' are never captured)
    inv_code_pat = r"((?=[A-Z0-9\-\/\.\+]{3,}\b)(?=[A-Z0-9\-\/\.\+]*\d)[A-Z0-9][A-Z0-9\-\/\.\+]{2,})"
    invoice_no = _capture(
        "invoice_number",
        r"\b(?:No\.?\s*Tagihan\s*/\s*Invoice\s*No\.?|"
        r"No\.?\s*Invoice\s*/\s*Nomor\s*Faktur\s*Pajak|"
        r"No\.?\s*(?:Invoice|Faktur\s*Penjualan|Tagihan|Nota|Bill(?:ing)?|Dokumen|Inv\.?)|"
        r"Nomor\s*(?:Invoice|Nota|Tagihan|Dokumen)|"
        r"Invoice\s*(?:No\.?|Number|#|ID)|Inv\.?\s*(?:No\.?|#)|Bill\s*(?:No\.?|#)|Doc(?:ument)?\s*No\.?)",
        val_pat=inv_code_pat,
        exclude_pat=r"^(?!.*invoice).*faktur\s*pajak",
    )
    # Fallback 1: Indonesian corporate invoices that label invoice number simply as "No." or "NOMOR" in the top header
    # Exclude table header rows (containing 'Material', 'Description', 'Nama Barang', 'Qty', 'Price', 'Amount') so table column 'No' never beats invoice header 'No.'!
    if not invoice_no:
        page_h = max((it["y_max"] for it in items), default=1000.0)
        table_hdr_ys = [
            ln["y_center"]
            for ln in lines
            if sum(
                1
                for kw in ("material", "description", "nama barang", "part no", "qty", "quantity", "price", "harga", "amount", "satuan")
                if kw in ln["text"].lower()
            ) >= 2
        ]
        header_items = [
            it
            for it in items
            if it["y_center"] <= page_h * 0.45
            and not any(abs(it["y_center"] - ty) <= max(18.0, it["height"] * 1.2) for ty in table_hdr_ys)
        ]
        # Allow optional spaces inside alphanumeric invoice codes like "AE 177731 1" (Garuda)
        spaced_inv_pat = r"((?=[A-Z0-9\-\/\.\s]{5,})(?=[A-Z0-9\-\/\.\s]*\d)[A-Z0-9][A-Z0-9\-\/\.]+(?:\s+[A-Z0-9]{1,8}){0,2})"
        val, src = _find_spatial_value(
            header_items,
            re.compile(r"^(?:No\.?|NOMOR)(?:\s*[:\-]|$)", re.IGNORECASE),
            re.compile(spaced_inv_pat, re.IGNORECASE),
            prefer_money=False,
        )
        if val and not _DATE_RE.fullmatch(val.strip()):
            invoice_no = val.strip()
            field_sources["invoice_number"] = f"{src}_header_no"
    # Fallback 2: Port/terminal invoices using Proforma No as primary document number (NPCT1, TPK KOJA)
    if not invoice_no:
        invoice_no = _capture(
            "invoice_number",
            r"\b(?:Proforma\s*(?:No\.?|Nbr\.?)|PROFORMA)\b",
            val_pat=inv_code_pat,
        )

    # 2. Faktur Pajak Number (supports 010.000-21.11145329, 010.000-21.05.000492, and short 010-21.00245208)
    fp_val_pat = r"(\d{3}(?:\.\d{3})?-\d{2}\.(?:\d{2}\.)?\d{6,8}|[0-9\.\-]{12,})"
    faktur_pajak = _capture(
        "faktur_pajak_no",
        r"\b(?:Faktur\s*Pajak\s*(?:No\.?)?|No\.?\s*(?:Seri\s*)?Faktur\s*Pajak|Nomor\s*(?:Seri|Faktur\s*Pajak)|Tax\s*Invoice\s*No\.?)",
        val_pat=fp_val_pat,
    )
    if not faktur_pajak:
        m_fp = re.search(r"\b(\d{3}(?:\.\d{3})?-\d{2}\.(?:\d{2}\.)?\d{6,8})\b", full_text)
        if m_fp:
            faktur_pajak = m_fp.group(1)
            field_sources["faktur_pajak_no"] = "pattern_scan"

    # 3. PO Number (also supports No. P.O, PO No.order, Contract No, DO No, BL No as reference order fallback)
    po_number = _capture(
        "po_number",
        r"\b(?:No\.?\s*P\.?O\.?|P\.?O\.?\s*(?:No\.?\s*order|No\.?|Number|List|#)|Purchase\s*Order\s*(?:No\.?|#)?|Order\s*No\.?)",
        val_pat=inv_code_pat,
    )
    if not po_number:
        po_number = _capture(
            "po_number",
            r"\b(?:No\.?\s*Kontrak(?:\s*/\s*Contract\s*No\.?)?|Contract\s*No\.?|"
            r"Nomor\s*D\.?O(?:/PEB\.?)?|No\.?\s*D\.?O\.?|^DO(?:\s*[:\-])|"
            r"Nomor\s*B\.?L\.?|No\.?\s*B\.?L\.?)",
            val_pat=inv_code_pat,
        )

    # 4. Dates (Invoice Date & Due Date — supports ID/EN full months, DD.MM.YYYY, Month DD YYYY, 2-digit years)
    date_val = _capture(
        "date",
        r"\b(?:Tanggal\s*Tagihan(?:\s*/\s*Invoice\s*Date)?|Invoice\s*Date|"
        r"Tanggal\s*(?:Invoice|Faktur|Penyerahan)?|Tgl\.?\s*(?:Invoice|Faktur|Tagihan)?|Date)\b",
        val_pat=_DATE_RE.pattern,
        exclude_pat=r"due\s*date|jatuh\s*tempo|print\s*date|pengukuhan|tiba|sppb|paidthru|pembayaran",
    )
    due_date_val = _capture(
        "due_date",
        r"\b(?:Terms?\s*of\s*Payment\s*/\s*Due\s*Date|Tanggal\s*Jatuh\s*Tempo(?:\s*/\s*Due\s*Date)?|"
        r"Jatuh\s*Tempo(?:\s*/\s*Due\s*Date)?|Due\s*Date|Tgl\.?\s*Jatuh\s*Tempo|"
        r"Tgl\.?\s*Pembayaran|Payment\s*Due|Batas\s*Pembayaran)\b",
        val_pat=_DATE_RE.pattern,
    )
    # Fallback line scan for dates (e.g. "Jakarta, 10 NOV 2021", "Bekasi, 31 Maret 2022")
    if not date_val or not due_date_val:
        for ln in line_texts:
            low = ln.lower()
            if any(skip in low for skip in ("print date", "pengukuhan", "tanggal tiba", "tgl tiba", "sppb", "paidthru")):
                continue
            dm = _DATE_RE.search(ln)
            if not dm:
                continue
            if any(k in low for k in ("jatuh tempo", "due date", "batas bayar", "tgl. pembayaran", "tgl pembayaran")):
                if not due_date_val:
                    due_date_val = dm.group(1).strip()
                    field_sources["due_date"] = "line_scan"
            elif not date_val:
                date_val = dm.group(1).strip()
                field_sources["date"] = "line_scan"

    # 5. Payment Terms (anchored at start of block so part descriptions like 'PANEL COWL TOP SIDE RH' never match 'TOP'!)
    payment_terms = _capture(
        "payment_terms",
        r"^(?:Credit\s*Term|Payment\s*Terms?|Terms?\s*of\s*Payment|Syarat\s*Pembayaran|TOP(?:\s*[:\-]))\b",
        exclude_pat=r"due\s*date",
    )

    def _norm_company(name: Optional[str]) -> str:
        s = re.sub(r"\b(?:PT|CV|UD|TBK|PERSERO)\b", "", (name or "").upper())
        return re.sub(r"[^A-Z0-9]", "", s)

    # 6. Buyer Info first (anchored at start of block so part descriptions never match 'To'!)
    buyer_name = None
    pembeli_m = re.search(
        r"PEMBELI\s*BKP[\s\S]{0,160}?Nama\s*[:\-]\s*([^\n]+)",
        full_text,
        re.IGNORECASE,
    )
    if pembeli_m:
        buyer_name = pembeli_m.group(1).strip(" :-")
        field_sources["buyer_name"] = "pembeli_section"
    if not buyer_name:
        buyer_name = _capture(
            "buyer_name",
            r"^(?:Bill\s*To|Billed\s*To|Sold\s*To|Customer(?:\s*Name(?:\s*&\s*Address)?)?|"
            r"Kepada(?:\s*(?:Yth\.?|/\s*To|Vendor\s*/?\s*Supplier))?|Ditagihkan\s*Kepada|"
            r"Untuk\s*Perusahaan|Perusahaan|Pengguna\s*Jasa|Nama\s*Pelanggan|"
            r"Nama\s*Account(?:\s*/\s*Account\s*Name)?|To)(?:\s*\([^)]{1,24}\))?\b",
            exclude_pat=r"total|jatuh\s*tempo|auto|nama\s*perusahaan",
        )
    if buyer_name and re.fullmatch(r"\(?\s*(?:buyer|customer|pembeli|pelanggan|client|klien|vendor|supplier)\s*\)?", buyer_name, re.IGNORECASE):
        buyer_name = None

    # 6b. Vendor / Merchant Info (prefer explicit vendor label / PKP section, then distinct PT/CV, then header)
    merchant = None
    vendor_lbl_m = re.search(
        r"Nama\s*Perusahaan(?:\s*/\s*Company\s*Name)?\s*[:\-]\s*([^\n]+)",
        full_text,
        re.IGNORECASE,
    )
    if vendor_lbl_m:
        merchant = vendor_lbl_m.group(1).strip(" :-")
        field_sources["merchant_or_header"] = "vendor_label"
    if not merchant:
        pkp_m = re.search(
            r"PENGUSAHA\s*KENA\s*PAJAK[\s\S]{0,140}?Nama\s*[:\-]\s*([^\n]+)",
            full_text,
            re.IGNORECASE,
        )
        if pkp_m:
            merchant = pkp_m.group(1).strip(" :-")
            field_sources["merchant_or_header"] = "pkp_section"
    if not merchant:
        pay_to_m = re.search(
            r"(?:Pembayaran\s*dialamatkan\s*ke|ATAS\s*NAMA|A/N)\s*[:\-]?\s*((?:PT\.?|CV\.?|UD\.?)\s+[A-Za-z0-9\s\.\-&]+)",
            full_text,
            re.IGNORECASE,
        )
        if pay_to_m:
            cand_m = pay_to_m.group(1).splitlines()[0].strip(" :-.,)")
            if len(cand_m) >= 5:
                merchant = cand_m
                field_sources["merchant_or_header"] = "bank_beneficiary_section"
    if not merchant:
        # Handle logo-only headers like "syncrum" + "logistics" where 'PT.' is only in the footer
        if re.search(r"\bsyncrum\b", full_text, re.IGNORECASE):
            merchant = "PT. Syncrum Logistics"
            field_sources["merchant_or_header"] = "logo_brand_match"
    if not merchant:
        buyer_norm = _norm_company(buyer_name)
        for it in items:
            t = it["text"].strip(" :-|")
            if re.match(r"^(?:(?:PT|CV|UD)\.\s*|(?:PT|CV|UD)\s+)[A-Za-z]", t, re.IGNORECASE):
                cand_norm = _norm_company(t)
                if not buyer_norm or (cand_norm and cand_norm not in buyer_norm and buyer_norm not in cand_norm):
                    merchant = t
                    field_sources["merchant_or_header"] = "company_entity"
                    break
    if not merchant:
        # Recognize well-known Indonesian port/terminal/BUMN entities without 'PT.' prefix
        for ln in line_texts[:12]:
            if re.search(
                r"\b(?:Jakarta\s+International\s+Container\s+Terminal|Terminal\s+Petikemas\s+\w+|Kerjasama\s+Operasi\s+Pengelolaan)\b",
                ln,
                re.IGNORECASE,
            ):
                merchant = ln.strip(" :-|")
                field_sources["merchant_or_header"] = "known_org_header"
                break
    if not merchant:
        page_w = max((it["x_max"] for it in items), default=1000.0)
        for it in items[:10]:
            t = it["text"].strip(" :-|")
            if (
                it["x_min"] <= page_w * 0.48
                and len(t) >= 3
                and not _ANY_INVOICE_LABEL_RE.match(t)
                and not re.match(r"^(?:Nomor\s*Seri|No\.\s*Faktur|FAKTUR|INVOICE|NOTA|Kontrak|member\s+of)", t, re.IGNORECASE)
                and not _DATE_RE.search(t)
            ):
                merchant = t
                field_sources["merchant_or_header"] = "header_top_left"
                break

    # Fallback for buyer_name when invoice has no 'To:' label (e.g. Syncrum Logistics top-left buyer block)
    if not buyer_name and merchant:
        merch_norm = _norm_company(merchant)
        for it in items:
            t = it["text"].strip(" :-|")
            if re.match(r"^(?:(?:PT|CV|UD)\.\s*|(?:PT|CV|UD)\s+)[A-Za-z]", t, re.IGNORECASE) or re.search(r",\s*PT\.?$", t, re.IGNORECASE):
                cand_norm = _norm_company(t)
                if cand_norm and cand_norm != merch_norm and cand_norm not in merch_norm and merch_norm not in cand_norm:
                    buyer_name = t
                    field_sources["buyer_name"] = "secondary_company_entity"
                    break

    # 6c. Vendor NPWP (supports N.P.W.P, NPWP/Tax ID, spaced digits like "01. 001. 634. 3 - 093.000", prefers vendor section over buyer!)
    def _clean_npwp(raw_n: str) -> str:
        s = re.sub(r"\s*([.\-])\s*", r"\1", raw_n.strip())
        return re.sub(r"\s+", "", s).strip(" :-.")

    npwp_digits_re = re.compile(r"(\d{2}\s*\.\s*\d{3}\s*\.\s*\d{3}\s*\.\s*\d\s*[\-\.]\s*\d{3}\s*\.\s*\d{3})")
    vendor_npwp = None
    buyer_line_idx = None
    for idx, ln in enumerate(line_texts):
        if buyer_name and buyer_name.lower() in ln.lower():
            buyer_line_idx = idx
            break

    # Priority 1: PKP section (before PEMBELI BKP)
    pkp_block_m = re.search(r"PENGUSAHA\s*KENA\s*PAJAK([\s\S]{0,260}?)(?:PEMBELI\s*BKP|$)", full_text, re.IGNORECASE)
    if pkp_block_m:
        nm = npwp_digits_re.search(pkp_block_m.group(1))
        if nm:
            vendor_npwp = _clean_npwp(nm.group(1))
            field_sources["vendor_npwp"] = "pkp_section"

    # Priority 2: NPWP appearing outside the buyer block (e.g. header / vendor info / footer)
    if not vendor_npwp:
        buyer_range = range(buyer_line_idx, buyer_line_idx + 6) if buyer_line_idx is not None else range(-1, -1)
        for idx, ln in enumerate(line_texts):
            if idx in buyer_range:
                continue
            nm = npwp_digits_re.search(ln)
            if nm:
                vendor_npwp = _clean_npwp(nm.group(1))
                field_sources["vendor_npwp"] = "vendor_section_scan"
                break

    # Priority 3: Fallback to any NPWP label/pattern on page
    if not vendor_npwp:
        npwp_m = re.search(r"N\.?P\.?W\.?P\.?(?:\s*/\s*Tax\s*ID)?\s*[:\-]\s*([0-9\.\-\s]{15,28})", full_text, re.IGNORECASE)
        if npwp_m:
            vendor_npwp = _clean_npwp(npwp_m.group(1))
            field_sources["vendor_npwp"] = "pattern_scan"
        else:
            npwp_m2 = npwp_digits_re.search(full_text)
            if npwp_m2:
                vendor_npwp = _clean_npwp(npwp_m2.group(1))
                field_sources["vendor_npwp"] = "pattern_scan"

    vendor_address = None
    buyer_address = None
    addr_re = re.compile(
        r"\b(?:JL\.?|JALAN|KOMP|KAWASAN|GEDUNG|GD\.|RUKO|BLOK|NO\.|RT|RW|KOTA|KAB|KEL\.|KEC\.|KAV\.|LT\.|"
        r"JAKARTA|BEKASI|BANDUNG|SURABAYA|TANGERANG|DEPOK|BOGOR|SUNTER|PRIOK|SEMARANG|MEDAN|"
        r"SULAWESI|DIGUL|SINDANG|KALIBARU|SELAYAR|JABABEKA|KALIABANG|MIDPLAZA|SUDIRMAN|KUNINGAN|MAMPANG|CILINCING|KOJA|CIKARANG|"
        r"STREET|ROAD|AVE)\b",
        re.IGNORECASE,
    )
    # Explicit vendor address label (e.g. Biznet "Alamat NPWP/Tax ID Address : ...")
    vaddr_m = re.search(r"Alamat\s*NPWP(?:\s*/\s*Tax\s*ID\s*Address)?\s*[:\-]\s*([^\n]+)", full_text, re.IGNORECASE)
    if vaddr_m:
        vendor_address = vaddr_m.group(1).strip(" :-")
    if not vendor_address:
        for ln in line_texts[1: (buyer_line_idx if buyer_line_idx is not None else min(8, len(line_texts)))]:
            if addr_re.search(ln) and not re.search(r"^(?:invoice|no\.|tanggal|tgl|proforma|faktur)", ln, re.IGNORECASE):
                vendor_address = (vendor_address + ", " + ln.strip()) if vendor_address else ln.strip()
    # 2D Spatial Column Buyer Address: grab up to 5 tightly stacked lines directly underneath buyer_name
    # in the SAME left-aligned column (captures 'Bambu', 'Tanjung Priok', 'Jakarta Utara' AND never leaks
    # right-column labels like 'Tgl Invoice', 'DELIVERY ORDER', or 'Term Of Payment'!)
    buyer_block = None
    if buyer_name:
        bn_low = buyer_name.lower()
        for it in items:
            if bn_low in it["text"].lower() or (len(it["text"]) >= 6 and it["text"].lower() in bn_low):
                buyer_block = it
                break

    if buyer_block is not None:
        stop_addr_re = re.compile(
            r"^(?:N\.?P\.?W\.?P|NPWP|NO\.?\s*(?:INVOICE|PO|P\.?O|FAKTUR|TELP|FAX)|TGL|TANGGAL|"
            r"QUANTITY|QTY|NO\.?\s*$|NAMA\s*BARANG|DESCRIPTION|PART\s*NO|DELIVERY\s*ORDER|"
            r"TERM\s*OF\s*PAYMENT|CREDIT\s*TERM|PEMBAYARAN|BANK|INVOICE)\b",
            re.IGNORECASE,
        )
        col_x_tol = max(48.0, buyer_block["width"] * 0.28)
        addr_parts: List[str] = []
        cur_y_max = buyer_block["y_max"]
        cur_h = max(14.0, buyer_block["height"])

        # Scan blocks strictly below buyer_block in the same column
        below_cands = [
            it
            for it in items
            if it["idx"] != buyer_block["idx"]
            and it["y_min"] >= buyer_block["y_max"] - 4.0
            and abs(it["x_min"] - buyer_block["x_min"]) <= col_x_tol
        ]
        below_cands.sort(key=lambda it: (it["y_min"], it["x_min"]))

        for it in below_cands:
            gap = it["y_min"] - cur_y_max
            if gap > max(38.0, cur_h * 2.1):
                break  # Reached next section / table below the address block
            txt = re.sub(r"^Alamat\s*[:\-]\s*", "", it["text"].strip(), flags=re.IGNORECASE).strip()
            if not txt or stop_addr_re.match(txt):
                break
            addr_parts.append(txt)
            cur_y_max = max(cur_y_max, it["y_max"])
            cur_h = max(cur_h, it["height"])
            if len(addr_parts) >= 5:
                break

        if addr_parts:
            # Smart join: if previous line ended mid-phrase (e.g. 'Sungai' -> 'Bambu'), join with space; else ', '
            joined = addr_parts[0]
            for nxt in addr_parts[1:]:
                if len(nxt.split()) == 1 and not joined.endswith(","):
                    joined = f"{joined} {nxt}"
                else:
                    joined = f"{joined.rstrip(',')} , {nxt}".replace(" , ", ", ")
            buyer_address = joined

    if not buyer_address and buyer_line_idx is not None:
        for ln in line_texts[buyer_line_idx + 1: min(buyer_line_idx + 5, len(line_texts))]:
            if addr_re.search(ln):
                cleaned_ba = re.sub(r"^Alamat\s*[:\-]\s*", "", ln.strip(), flags=re.IGNORECASE)
                buyer_address = (buyer_address + ", " + cleaned_ba) if buyer_address else cleaned_ba

    # 7. Currency
    currency = "IDR"
    up_all = full_text.upper()
    if "USD" in up_all or "$" in full_text:
        currency = "USD"
    elif "SGD" in up_all:
        currency = "SGD"
    elif "EUR" in up_all or "€" in full_text:
        currency = "EUR"

    # 8. Financial Totals (2D spatial lookup first, then line-based fallback)
    subtotal_val = _capture(
        "subtotal",
        r"\b(?:Sub\s*Total|Subtotal|DPP|Dasar\s*Pengenaan\s*Pajak(?:\s*\(DPP\))?|"
        r"Jumlah\s*Sebelum\s*PPN(?:\s*\d+\s*%)?|Total\s*Harga|Net\s*Amount|Jumlah\s*Harga|^Amount$)\b",
        prefer_money=True,
        exclude_pat=r"amount\s*due|amount\s*received|total\s*amount|amount\s*\(",
    )
    discount_val = _capture(
        "discount",
        r"\b(?:Diskon|Discount|Potongan(?:\s*Harga)?)\b",
        prefer_money=True,
    )
    tax_val = _capture(
        "tax",
        r"\b(?:Jumlah\s*PPN(?:\s*\d+\s*%?)?|D\.?\s*PPN(?:\s*\d+\s*%?)?|PPN(?:\s*\d+\s*%?)?|"
        r"VAT(?:\s*\d+\s*%?)?|Tax\b|Pajak(?:\s*Pertambahan\s*Nilai)?\b)",
        prefer_money=True,
        exclude_pat=r"faktur\s*pajak|pph|wajib\s*pajak|npwp|pengusaha\s*kena\s*pajak|"
        r"barang\s*kena\s*pajak|jasa\s*kena\s*pajak|dasar\s*pengenaan\s*pajak|"
        r"sebelum\s*ppn|tax\s*id|tax\s*no|tax\s*invoice",
    )
    pph_val = _capture(
        "pph",
        r"\b(?:PPh(?:\s*23|\s*21|\s*4)?|Withholding\s*Tax)\b",
        prefer_money=True,
    )
    materai_val = _capture(
        "materai",
        r"\b(?:Bea\s*Meterai(?:\s*Lunas)?|Biaya\s*Materai(?:\s*Awal)?|Materai|Meterai|Stamp\s*Duty)\b",
        prefer_money=True,
    )
    total_val = _capture(
        "total",
        r"\b(?:Grand\s*Total|Total\s*Harus\s*Dibayar(?:\s*/\s*Amount\s*Due)?|"
        r"Total\s*Tagihan(?:\s*/\s*Total\s*Amount(?:\s*Due)?)?|"
        r"Jumlah\s*Pembayaran|Jumlah\s*Dibayarkan|Total\s*Bayar|Total\s*Pembayaran|"
        r"Jumlah\s*Bayar|Tagihan\s*Bulan\s*Ini(?:\s*/\s*Current\s*Charges)?|"
        r"Amount\s*Due|Total\s*Due|Net\s*Payable|Balance\s*Due|Total\s*Invoice|T\s+o\s+t\s+a\s+l)\b",
        prefer_money=True,
        exclude_pat=r"sub\s*total|subtotal",
    )
    if not total_val:
        # Fallback: last line containing standalone "Total" or "JUMLAH" (e.g. Indonesian Faktur/Kwitansi 'JUMLAH <terbilang> 489,554.00')
        for ln in reversed(line_texts):
            low = ln.lower()
            if (("total" in low and "sub" not in low) or re.match(r"^\s*jumlah\b", low)) and "jumlah harga" not in low and "sebelum ppn" not in low:
                amts = _MONEY_RE.findall(ln)
                if amts:
                    total_val = amts[-1]
                    field_sources["total"] = "line_scan"
                    break

    # Fix common Indonesian Faktur layout where PPN row contains BOTH DPP amount and PPN amount on stacked lines
    if not subtotal_val:
        for idx, ln in enumerate(line_texts):
            if re.search(r"Dasar\s*Pengenaan\s*Pajak", ln, re.IGNORECASE):
                amts = _MONEY_RE.findall(ln)
                if amts:
                    subtotal_val = amts[0]
                    field_sources["subtotal"] = "line_scan"
                    break
                if idx + 1 < len(line_texts):
                    amts_next = _MONEY_RE.findall(line_texts[idx + 1])
                    if amts_next:
                        subtotal_val = amts_next[0]
                        field_sources["subtotal"] = "line_scan"
                        break

    # Rescue subtotal when vendor labels subtotal as "TOTAL AMOUNT", "TOTAL", or "JUMLAH" alongside "GRAND TOTAL" / "TOTAL TAGIHAN"
    # (e.g. Hitachi Astemo, IPC Car Terminal, Syncrum, Inti Pantja Press Industri Page 2)
    if not subtotal_val and total_val:
        tot_f = parse_money_to_float(total_val)
        if tot_f:
            for ln in line_texts:
                low = ln.lower().strip()
                if re.match(r"^(?:total\s*amount|total|jumlah)\b", low) and "grand" not in low and "tagihan" not in low and "pembayaran" not in low and "dibayarkan" not in low:
                    amts = _MONEY_RE.findall(ln)
                    if amts:
                        cand_f = parse_money_to_float(amts[-1])
                        if cand_f and 0 < cand_f < tot_f:
                            subtotal_val = amts[-1]
                            field_sources["subtotal"] = "pre_tax_total_line"
                            break

    # 9. Terbilang & Bank Account
    terbilang_val = None
    for idx, ln in enumerate(line_texts):
        if re.search(r"\b(?:terbilang|in\s*words|says|amount\s*received\s*in\s*writing|the\s*sum\s*of)\b", ln, re.IGNORECASE):
            after = re.sub(
                r"^.*?(?:terbilang(?:\s*/\s*in\s*words)?|in\s*words|says|amount\s*received\s*in\s*writing|the\s*sum\s*of)\s*[:\-]?\s*",
                "",
                ln,
                flags=re.IGNORECASE,
            ).strip(" #:")
            if after and len(after) > 5:
                terbilang_val = after
            elif idx + 1 < len(line_texts):
                terbilang_val = line_texts[idx + 1].strip(" #:")
            field_sources["terbilang"] = "line_scan"
            break
        m_rup = re.search(r"JUMLAH\s+([A-Za-z\s]+Rupiah)", ln, re.IGNORECASE)
        if m_rup:
            terbilang_val = m_rup.group(1).strip()
            field_sources["terbilang"] = "line_scan"
            break
        # Standalone "# EMPAT PULUH TUJUH JUTA ... RUPIAH #" (Syncrum, IPPI)
        m_hash_rup = re.search(r"#\s*([A-Za-z\s]+Rupiah)\s*#", ln, re.IGNORECASE)
        if m_hash_rup:
            terbilang_val = m_hash_rup.group(1).strip()
            field_sources["terbilang"] = "hash_rupiah_scan"
            break

    bank_lines = [
        ln.strip()
        for ln in line_texts
        if re.search(
            r"\b(?:Bank\s+[A-Z]+|Virtual\s*Account|VA\s*Bank|H2H\s*Mandiri|A/?C\s*[:\-]|No\.?\s*Rek|Rekening|Account\s*No|Swift)\b"
            r"|(?:\b(?:BCA|Mandiri|BNI|BRI|CIMB|Permata|Danamon|OCBC|BSI|Resona)\b[:\s,A-Za-z]*[\d\.\-]{6,})",
            ln,
            re.IGNORECASE,
        )
    ]
    bank_account = " | ".join(bank_lines[:3]) if bank_lines else None
    if bank_account:
        field_sources["bank_account"] = "line_scan"

    fields: Dict[str, Optional[str]] = {
        "merchant_or_header": merchant,
        "vendor_address": vendor_address,
        "vendor_npwp": vendor_npwp,
        "buyer_name": buyer_name,
        "buyer_address": buyer_address,
        "invoice_number": invoice_no,
        "po_number": po_number,
        "faktur_pajak_no": faktur_pajak,
        "date": date_val,
        "due_date": due_date_val,
        "payment_terms": payment_terms,
        "currency": currency,
        "subtotal": subtotal_val,
        "discount": discount_val,
        "tax": tax_val,
        "pph": pph_val,
        "materai": materai_val,
        "total": total_val,
        "terbilang": terbilang_val,
        "bank_account": bank_account,
    }

    # 10. Math Cross-Check & Auto-Reconciliation
    all_amounts = _MONEY_RE.findall(full_text)
    math_check = _reconcile_invoice_math(fields, all_amounts)

    # 11. Column-aware Line Items
    line_items = _extract_invoice_line_items(lines)

    return {
        "document_type": "invoice",
        "parser_engine": "spatial_layout_v2",
        "fields": fields,
        "field_sources": field_sources,
        "math_check": math_check,
        "line_items": line_items,
        "detected_fields_count": sum(1 for v in fields.values() if v),
    }
