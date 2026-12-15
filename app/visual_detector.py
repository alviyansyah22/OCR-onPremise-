"""Smart Offline CPU Visual Detector for QR Codes, Materai/e-Materai, and Signatures (Tanda Tangan).

Precision-engineered to eliminate false positives on printed text, watermarks, logos, and ID photos:
1. QR Codes: Multi-pass decoding (color, grayscale, CLAHE+Otsu binary, 2x upscale) + rich ID classification.
2. Materai / e-Materai: e-Materai QR + OCR keyword + high-detail guilloche visual stamp check (never triggers
   on KTP/NPWP/KK cards, top header logos, or smooth photo clothing), with IoU deduplication.
3. Signatures (TTD): Document-aware zone gating (NPWP has no TTD; KTP only bottom-right under photo;
   Invoices/Contracts/Kwitansi/KK prefer signature anchor zones & lower regions), strict printed-text overlap
   rejection, high-contrast pen-ink verification (eliminates faint background watermarks), and IoU merging.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np


def _rect_to_box(x: float, y: float, w: float, h: float) -> List[List[float]]:
    x1, y1 = round(float(x), 1), round(float(y), 1)
    x2, y2 = round(float(x + w), 1), round(float(y + h), 1)
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


def _box_to_xyxy(box: Any) -> Optional[Tuple[float, float, float, float]]:
    if not box or len(box) < 4:
        return None
    try:
        xs = [float(p[0]) for p in box]
        ys = [float(p[1]) for p in box]
        return min(xs), min(ys), max(xs), max(ys)
    except Exception:
        return None


def _overlap_ratio_with_box(
    a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]
) -> float:
    """Fraction of box `a` covered by box `b`."""
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    if ix2 <= ix1 or iy2 <= iy1:
        return 0.0
    inter = (ix2 - ix1) * (iy2 - iy1)
    area_a = max(1.0, (a[2] - a[0]) * (a[3] - a[1]))
    return inter / area_a


def _iou(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    if ix2 <= ix1 or iy2 <= iy1:
        return 0.0
    inter = (ix2 - ix1) * (iy2 - iy1)
    area_a = max(1.0, (a[2] - a[0]) * (a[3] - a[1]))
    area_b = max(1.0, (b[2] - b[0]) * (b[3] - b[1]))
    return inter / max(1.0, area_a + area_b - inter)


def _deduplicate_detections(items: List[Dict[str, Any]], iou_thresh: float = 0.25) -> List[Dict[str, Any]]:
    """Keep highest-confidence detection when boxes overlap."""
    ordered = sorted(items, key=lambda d: float(d.get("confidence", 0.0)), reverse=True)
    kept: List[Dict[str, Any]] = []
    kept_xy: List[Tuple[float, float, float, float]] = []
    for it in ordered:
        xy = _box_to_xyxy(it.get("box"))
        if not xy:
            continue
        if any(_iou(xy, prev) >= iou_thresh for prev in kept_xy):
            continue
        kept.append(it)
        kept_xy.append(xy)
    return kept


def _infer_doc_category(ocr_blocks: List[Dict[str, Any]], doc_type: Optional[str] = None) -> str:
    """Infer document category from explicit doc_type or OCR text so visual detectors apply smart priors."""
    dt = (doc_type or "").strip().lower()
    if dt in ("npwp", "ktp", "kk", "paspor", "sim", "stnk", "invoice", "faktur_pajak", "kwitansi", "kontrak"):
        return dt
    full_up = " ".join(str(b.get("text") or "") for b in (ocr_blocks or [])).upper()
    if "DIREKTORAT JENDERAL PAJAK" in full_up and "NPWP" in full_up and "FAKTUR PAJAK" not in full_up:
        return "npwp"
    if "KARTU KELUARGA" in full_up:
        return "kk"
    if "PROVINSI" in full_up and ("BERLAKU HINGGA" in full_up or "KEWARGANEGARAAN" in full_up):
        return "ktp"
    if "PASPOR" in full_up and "REPUBLIK INDONESIA" in full_up:
        return "paspor"
    if "SURAT IZIN MENGEMUDI" in full_up:
        return "sim"
    if "FAKTUR PAJAK" in full_up:
        return "faktur_pajak"
    if "INVOICE" in full_up or "TAGIHAN" in full_up:
        return "invoice"
    return "general"


# ---------------------------------------------------------------------------
# 1. Smart Multi-Pass QR Code Detector
# ---------------------------------------------------------------------------


def _classify_qr_data(data: str) -> str:
    low = data.lower()
    if "efaktur" in low or "pajak.go.id" in low or "svc.efaktur" in low:
        return "e-Faktur DJP"
    if "materai" in low or "meterai" in low or "peruri" in low:
        return "e-Materai"
    if "dukcapil" in low or "kemendagri" in low:
        return "Dukcapil / Kependudukan"
    if "samsat" in low or "korlantas" in low or "polri" in low:
        return "STNK / Samsat"
    if "000201" in low and ("qris" in low or "id.co." in low):
        return "QRIS / Pembayaran"
    if low.startswith(("http://", "https://")):
        return "URL"
    return "Teks"


def detect_qr_codes(image: np.ndarray) -> List[Dict[str, Any]]:
    """Detect and decode QR codes using multi-pass OpenCV (color, gray, CLAHE+Otsu, 2x upscale)."""
    detector = cv2.QRCodeDetector()
    found: List[Dict[str, Any]] = []
    seen_data = set()

    def _try_image(img_variant: np.ndarray, scale: float = 1.0) -> None:
        try:
            ok, decoded_info, points, _ = detector.detectAndDecodeMulti(img_variant)
        except Exception:
            ok, decoded_info, points = False, [], None

        if ok and points is not None:
            for data, pts in zip(decoded_info, points):
                txt = (data or "").strip()
                if not txt or txt in seen_data:
                    continue
                seen_data.add(txt)
                poly = [[round(float(p[0]) / scale, 1), round(float(p[1]) / scale, 1)] for p in pts]
                found.append(
                    {
                        "type": _classify_qr_data(txt),
                        "data": txt,
                        "box": poly,
                        "confidence": 0.99,
                    }
                )
        else:
            try:
                txt, pts, _ = detector.detectAndDecode(img_variant)
            except Exception:
                txt, pts = "", None
            txt = (txt or "").strip()
            if txt and pts is not None and txt not in seen_data:
                seen_data.add(txt)
                poly = [[round(float(p[0]) / scale, 1), round(float(p[1]) / scale, 1)] for p in pts[0]]
                found.append(
                    {
                        "type": _classify_qr_data(txt),
                        "data": txt,
                        "box": poly,
                        "confidence": 0.99,
                    }
                )

    # Pass 1: Original BGR
    _try_image(image, 1.0)

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image
    # Pass 2: Grayscale
    if not found:
        _try_image(gray, 1.0)
    # Pass 3: CLAHE + Otsu binarized (rescues low-contrast scanned Faktur Pajak / STNK QR codes!)
    if not found:
        clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8)).apply(gray)
        _, bw = cv2.threshold(clahe, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        _try_image(bw, 1.0)
    # Pass 4: Upscaled 1.8x for small QR codes (e-Materai / corner STNK QR)
    if not found and max(image.shape[:2]) < 2200:
        up = cv2.resize(gray, None, fx=1.8, fy=1.8, interpolation=cv2.INTER_CUBIC)
        _try_image(up, 1.8)

    return found


# ---------------------------------------------------------------------------
# 2. Smart Materai / e-Materai Detector
# ---------------------------------------------------------------------------


def detect_materai(
    image: np.ndarray,
    ocr_blocks: List[Dict[str, Any]],
    qr_codes: List[Dict[str, Any]],
    doc_category: str = "general",
) -> List[Dict[str, Any]]:
    """Detect Indonesian Materai (physical Rp10.000/6.000/3.000) and digital e-Materai cleanly."""
    # Identity cards never carry Materai stamps
    if doc_category in ("ktp", "npwp", "kk", "paspor", "sim"):
        return []

    results: List[Dict[str, Any]] = []
    h, w = image.shape[:2]
    page_area = float(h * w)

    # 1. Verified e-Materai QR codes
    for qr in qr_codes:
        if qr.get("type") == "e-Materai":
            results.append(
                {
                    "label": "e-Materai (QR Terverifikasi)",
                    "nominal": "10000",
                    "confidence": 0.99,
                    "method": "e_materai_qr",
                    "box": qr["box"],
                }
            )

    # 2. High-precision OCR keyword match (exclude financial table line labels like 'BEA MATERAI LUNAS' / 'BIAYA MATERAI = 0')
    materai_stamp_re = re.compile(
        r"\b(E[\-\s]?M[EA]TERAI|M[EA]TERAI\s+TEMPEL|TEMPEL|SEPULUH\s+RIBU\s+RUPIAH|PERURI)\b",
        re.IGNORECASE,
    )
    table_fee_re = re.compile(r"\b(BEA\s*M[EA]TERAI|BIAYA\s*M[EA]TERAI|STAMP\s*DUTY)\b", re.IGNORECASE)

    for b in ocr_blocks:
        txt = str(b.get("text") or "")
        if not materai_stamp_re.search(txt) or table_fee_re.search(txt):
            continue
        up = txt.upper()
        nominal = None
        if "10000" in up or "10.000" in up or "SEPULUH RIBU" in up:
            nominal = "10000"
        elif "6000" in up or "6.000" in up:
            nominal = "6000"
        elif "3000" in up or "3.000" in up:
            nominal = "3000"
        results.append(
            {
                "label": f"Materai {nominal}" if nominal else "Materai / e-Materai",
                "nominal": nominal,
                "confidence": round(min(0.96, max(0.82, float(b.get("confidence", 0.85)))), 4),
                "method": "ocr_keyword",
                "box": b["box"],
            }
        )

    # 3. Visual stamp detection (only in signature/lower region y >= 25%, with fine engraving texture check!)
    if not results:
        hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(gray, 60, 160)

        # Materai 10000 (pink/magenta/terracotta-red) & e-Materai (purple/violet)
        mask1 = cv2.inRange(hsv, np.array([135, 55, 55]), np.array([179, 255, 255]))
        mask2 = cv2.inRange(hsv, np.array([0, 55, 55]), np.array([16, 255, 255]))
        stamp_mask = cv2.bitwise_or(mask1, mask2)

        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (11, 11))
        closed = cv2.morphologyEx(stamp_mask, cv2.MORPH_CLOSE, kernel)
        contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        for cnt in contours:
            x, y, cw, ch = cv2.boundingRect(cnt)
            cy = y + ch / 2.0
            # Never trigger on top header company logos (e.g. IPPI purple logo)
            if cy < h * 0.25:
                continue
            area = float(cw * ch)
            ratio = cw / max(1.0, float(ch))
            fill = cv2.contourArea(cnt) / max(1.0, area)
            if not ((0.005 * page_area <= area <= 0.08 * page_area) and (0.6 <= ratio <= 1.8) and fill >= 0.42):
                continue
            # Engraving texture check: real Materai has high fine edge density (>= 0.08); smooth logos/shirts do not!
            edge_density = float(np.count_nonzero(edges[y : y + ch, x : x + cw])) / max(1.0, area)
            if edge_density < 0.08:
                continue
            results.append(
                {
                    "label": "Materai (Visual Stamp)",
                    "nominal": "10000",
                    "confidence": round(min(0.90, 0.60 + fill * 0.25 + min(0.15, edge_density * 0.5)), 4),
                    "method": "visual_stamp",
                    "box": _rect_to_box(x, y, cw, ch),
                }
            )

    return _deduplicate_detections(results, iou_thresh=0.20)[:3]


# ---------------------------------------------------------------------------
# 3. Smart Signature (Tanda Tangan) Detector — Zero Printed-Text / Watermark FP
# ---------------------------------------------------------------------------


def detect_signatures(
    image: np.ndarray,
    ocr_blocks: List[Dict[str, Any]],
    qr_codes: List[Dict[str, Any]],
    materai_list: List[Dict[str, Any]],
    doc_category: str = "general",
) -> List[Dict[str, Any]]:
    """Detect handwritten signatures (Tanda Tangan) with strict printed-text & watermark rejection."""
    # NPWP cards never contain handwritten signatures
    if doc_category == "npwp":
        return []

    h, w = image.shape[:2]
    page_area = float(h * w)
    if page_area <= 0:
        return []

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)

    # Local background luminance (so faint watermarks like 'PENDUDUK KARTU' or NPWP background lines are ignored!)
    bg_blur = cv2.GaussianBlur(gray, (51, 51), 0)
    contrast_diff = cv2.subtract(bg_blur, gray)

    # Require STRONG pen-stroke darkness (>= 42 gray levels darker than local background)
    dark_ink = np.where((contrast_diff >= 42) & (gray < 165), 255, 0).astype(np.uint8)
    # True pen-blue ink (saturated & clearly darker than white/light-blue card background)
    blue_ink = cv2.inRange(hsv, np.array([100, 75, 35]), np.array([132, 255, 195]))
    blue_ink = cv2.bitwise_and(blue_ink, np.where(contrast_diff >= 35, 255, 0).astype(np.uint8))

    ink_mask = cv2.bitwise_or(dark_ink, blue_ink)

    # Remove long horizontal/vertical table borders
    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(30, w // 18), 1))
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(30, h // 18)))
    h_lines = cv2.morphologyEx(ink_mask, cv2.MORPH_OPEN, h_kernel)
    v_lines = cv2.morphologyEx(ink_mask, cv2.MORPH_OPEN, v_kernel)
    ink_mask = cv2.subtract(ink_mask, cv2.bitwise_or(h_lines, v_lines))

    # Collect printed OCR boxes (mask ALL printed text >= 0.55 confidence so printed text NEVER becomes TTD!)
    text_xy_boxes: List[Tuple[float, float, float, float]] = []

    def _mask_boxes(boxes_list: List[Dict[str, Any]], pad: int = 4, is_ocr: bool = False) -> None:
        for item in boxes_list:
            if is_ocr and float(item.get("confidence", 1.0)) < 0.55:
                continue
            xy = _box_to_xyxy(item.get("box"))
            if not xy:
                continue
            if is_ocr:
                text_xy_boxes.append(xy)
            x1 = max(0, int(xy[0]) - pad)
            y1 = max(0, int(xy[1]) - pad)
            x2 = min(w, int(xy[2]) + pad)
            y2 = min(h, int(xy[3]) + pad)
            ink_mask[y1:y2, x1:x2] = 0

    _mask_boxes(ocr_blocks, pad=4, is_ocr=True)
    _mask_boxes(qr_codes, pad=10)
    _mask_boxes(materai_list, pad=4)

    # Remove tiny salt-and-pepper noise
    ink_mask = cv2.morphologyEx(
        ink_mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2, 2))
    )

    # Signature anchor keywords
    sig_anchor_re = re.compile(
        r"\b(TANDA\s*TANGAN|TTD|HORMAT\s*KAMI|MENGETAHUI|MENYETUJUI|DISETUJUI|PENERIMA|DIREKTUR|"
        r"MANAGER|FINANCE|KEPALA\s*KELUARGA|KEPALA\s*DINAS|PEMEGANG|SIGNED|AUTHORIZED)\b",
        re.IGNORECASE,
    )
    anchor_points: List[Tuple[float, float]] = []
    for b in ocr_blocks:
        if sig_anchor_re.search(str(b.get("text") or "")):
            xy = _box_to_xyxy(b.get("box"))
            if xy:
                anchor_points.append(((xy[0] + xy[2]) / 2.0, (xy[1] + xy[3]) / 2.0))

    # Dilate strokes to connect cursive signature curves
    dilate_w = max(12, int(w * 0.018))
    dilate_h = max(8, int(h * 0.012))
    grouped = cv2.dilate(
        ink_mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (dilate_w, dilate_h)), iterations=1
    )
    contours, _ = cv2.findContours(grouped, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    candidates: List[Dict[str, Any]] = []
    for cnt in contours:
        x, y, cw, ch = cv2.boundingRect(cnt)
        area = float(cw * ch)
        if area < 0.0028 * page_area or area > 0.12 * page_area:
            continue
        if cw < 42 or ch < 22:
            continue
        aspect = cw / max(1.0, float(ch))
        if not (0.65 <= aspect <= 5.5):
            continue

        cx, cy = x + cw / 2.0, y + ch / 2.0
        cand_xy = (float(x), float(y), float(x + cw), float(y + ch))

        # Document-specific spatial gating!
        if doc_category == "ktp":
            # On Indonesian e-KTP, signature ONLY lives in bottom-right under the photo (x >= 55%, y >= 62%)
            if not (cx >= w * 0.55 and cy >= h * 0.62):
                continue
        elif doc_category == "kk":
            # On KK, signatures ONLY live in bottom third (y >= 68%)
            if cy < h * 0.68:
                continue
        else:
            # Never trigger on top header company logos (y < 28% of page)
            if cy < h * 0.28:
                continue

        # Strict printed-text overlap rejection (never flag printed text boxes as signatures!)
        if any(_overlap_ratio_with_box(cand_xy, txy) >= 0.35 for txy in text_xy_boxes):
            continue

        roi_ink = ink_mask[y : y + ch, x : x + cw]
        ink_pixels = int(np.count_nonzero(roi_ink))
        ink_density = float(ink_pixels) / max(1.0, area)
        # Real cursive pen signatures have 4% - 42% ink density (solid photos/logos exceed 45%!)
        if not (0.04 <= ink_density <= 0.42):
            continue

        # Stroke contrast verification: real pen ink has clear darkness contrast over local paper
        roi_contrast = contrast_diff[y : y + ch, x : x + cw]
        mean_stroke_contrast = float(np.mean(roi_contrast[roi_ink > 0])) if ink_pixels > 0 else 0.0
        if mean_stroke_contrast < 48.0:
            continue

        roi_blue = blue_ink[y : y + ch, x : x + cw]
        blue_ratio = float(np.count_nonzero(roi_blue)) / max(1.0, float(ink_pixels))
        ink_color = "Biru" if blue_ratio >= 0.28 else "Hitam"

        near_anchor = any(
            abs(cx - ax) < w * 0.28 and abs(cy - ay) < h * 0.22 for ax, ay in anchor_points
        )
        in_lower_region = cy >= h * 0.52

        if doc_category not in ("ktp", "kk") and not near_anchor and not in_lower_region:
            continue

        conf = 0.66
        if near_anchor:
            conf += 0.20
        if in_lower_region:
            conf += 0.07
        if ink_color == "Biru":
            conf += 0.06

        candidates.append(
            {
                "label": f"Tanda Tangan ({ink_color})",
                "ink_color": ink_color,
                "confidence": round(min(0.96, conf), 4),
                "near_anchor": near_anchor,
                "box": _rect_to_box(x, y, cw, ch),
            }
        )

    return _deduplicate_detections(candidates, iou_thresh=0.25)[:3]


def detect_visual_elements(
    image: np.ndarray,
    ocr_blocks: List[Dict[str, Any]],
    doc_type: Optional[str] = None,
) -> Dict[str, Any]:
    """Run all offline smart visual detectors (QR, Materai, Signatures) on a document page."""
    doc_category = _infer_doc_category(ocr_blocks, doc_type=doc_type)
    qr_codes = detect_qr_codes(image)
    materai = detect_materai(image, ocr_blocks, qr_codes, doc_category=doc_category)
    signatures = detect_signatures(image, ocr_blocks, qr_codes, materai, doc_category=doc_category)

    return {
        "qr_codes": qr_codes,
        "materai": materai,
        "signatures": signatures,
        "summary": {
            "has_qr": len(qr_codes) > 0,
            "qr_count": len(qr_codes),
            "has_materai": len(materai) > 0,
            "materai_count": len(materai),
            "has_signature": len(signatures) > 0,
            "signature_count": len(signatures),
        },
    }
