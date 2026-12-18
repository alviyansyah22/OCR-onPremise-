"""Smart Offline CPU Visual Detector v2 for QR Codes, Materai/e-Materai, and Signatures (Tanda Tangan).

Precision-engineered for Indonesian enterprise documents (KTP, Invoice, Kwitansi, Faktur Pajak, Kontrak/NDA, KK, STNK):
1. QR Codes: Multi-pass full-page decoding (BGR, Gray, CLAHE+Otsu, Adaptive Threshold) + Square ROI Cropper
   with 2.2x upscale & quiet-zone padding (catches small corner QR codes on high-res A4 scans & dual QR pages).
2. Materai / e-Materai: e-Materai QR + High-precision OCR keyword & 17-char Peruri serial code regex +
   Multi-band visual stamp check (Materai 10.000 pink/terracotta, e-Materai violet, Materai 6.000 green)
   tolerant to pen signatures drawn across the stamp, with guilloche engraving texture verification.
3. Signatures (TTD): Document-aware spatial gating (NPWP = none; KTP = tight bottom-right zone under photo
   supporting compact signatures; Contracts/Invoices/Kwitansi = multi-party anchors + Materai proximity boost),
   NEVER erases signatures crossing Materai, rejects printed text, watermarks, solid photos & circular stamps.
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
    if "KWITANSI" in full_up or "KUITANSI" in full_up:
        return "kwitansi"
    if "PERJANJIAN" in full_up or "KONTRAK" in full_up or "PIHAK PERTAMA" in full_up:
        return "kontrak"
    if "INVOICE" in full_up or "TAGIHAN" in full_up:
        return "invoice"
    return "general"


# ---------------------------------------------------------------------------
# 1. Smart Multi-Pass + Square-ROI QR Code Detector v2
# ---------------------------------------------------------------------------


def _classify_qr_data(data: str) -> str:
    low = data.lower()
    if "efaktur" in low or "pajak.go.id" in low or "svc.efaktur" in low or "coretax" in low:
        return "e-Faktur DJP"
    if "materai" in low or "meterai" in low or "peruri" in low:
        return "e-Materai"
    if "dukcapil" in low or "kemendagri" in low:
        return "Dukcapil / Kependudukan"
    if "oss.go.id" in low or "bkpm" in low:
        return "NIB / OSS"
    if "bpjs" in low:
        return "BPJS"
    if "samsat" in low or "korlantas" in low or "polri" in low:
        return "STNK / Samsat"
    if "000201" in low and ("qris" in low or "id.co." in low):
        return "QRIS / Pembayaran"
    if low.startswith(("http://", "https://")):
        return "URL"
    return "Teks"


def _find_qr_candidate_rois(gray: np.ndarray) -> List[Tuple[int, int, int, int]]:
    """Locate compact square high-frequency blocks likely to be small QR codes on A4 scans."""
    h, w = gray.shape[:2]
    page_area = float(h * w)
    if page_area <= 0:
        return []

    # Morphological gradient + close highlights dense checkerboard QR modules
    clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8)).apply(gray)
    bw = cv2.adaptiveThreshold(
        clahe, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 21, 8
    )
    k_sz = max(7, int(min(h, w) * 0.011))
    if k_sz % 2 == 0:
        k_sz += 1
    closed = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k_sz, k_sz)))
    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    rois: List[Tuple[int, int, int, int, float]] = []
    for cnt in contours:
        x, y, cw, ch = cv2.boundingRect(cnt)
        if cw < 38 or ch < 38:
            continue
        ratio = cw / max(1.0, float(ch))
        if not (0.72 <= ratio <= 1.38):
            continue
        area = float(cw * ch)
        if not (0.0012 * page_area <= area <= 0.14 * page_area):
            continue
        roi_bw = bw[y : y + ch, x : x + cw]
        density = float(np.count_nonzero(roi_bw)) / max(1.0, area)
        # Real QR codes have balanced black/white module density (~22% - 70%)
        if not (0.20 <= density <= 0.72):
            continue
        rois.append((x, y, cw, ch, area))

    # Check largest/most-likely square candidates first (limit to 8 for CPU speed)
    rois.sort(key=lambda r: r[4], reverse=True)
    return [(x, y, cw, ch) for x, y, cw, ch, _ in rois[:8]]


def detect_qr_codes(image: np.ndarray) -> List[Dict[str, Any]]:
    """Detect and decode single or multiple QR codes using multi-pass + ROI upscale decoding."""
    detector = cv2.QRCodeDetector()
    found: List[Dict[str, Any]] = []
    seen_data: set[str] = set()

    def _add_qr(txt: str, pts_arr: Any, scale: float = 1.0, off_x: float = 0.0, off_y: float = 0.0) -> None:
        clean = (txt or "").strip()
        if not clean or clean in seen_data:
            return
        seen_data.add(clean)
        poly = [
            [round(float(p[0]) / scale + off_x, 1), round(float(p[1]) / scale + off_y, 1)]
            for p in pts_arr
        ]
        found.append(
            {
                "type": _classify_qr_data(clean),
                "data": clean,
                "box": poly,
                "confidence": 0.99,
            }
        )

    def _try_image(img_variant: np.ndarray, scale: float = 1.0, off_x: float = 0.0, off_y: float = 0.0) -> None:
        try:
            ok, decoded_info, points, _ = detector.detectAndDecodeMulti(img_variant)
        except Exception:
            ok, decoded_info, points = False, [], None

        if ok and points is not None:
            for data, pts in zip(decoded_info, points):
                _add_qr(data, pts, scale=scale, off_x=off_x, off_y=off_y)
        try:
            txt, pts, _ = detector.detectAndDecode(img_variant)
        except Exception:
            txt, pts = "", None
        if txt and pts is not None and len(pts) > 0:
            _add_qr(txt, pts[0], scale=scale, off_x=off_x, off_y=off_y)

    # Pass 1: Original BGR
    _try_image(image, 1.0)

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image
    # Pass 2: CLAHE + Otsu binarized (always run even if Pass 1 found 1 QR, to catch dual QR pages!)
    clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8)).apply(gray)
    _, bw_otsu = cv2.threshold(clahe, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    _try_image(bw_otsu, 1.0)

    # Pass 3: Adaptive threshold (rescues uneven lighting / smartphone shadows)
    if not found:
        bw_adapt = cv2.adaptiveThreshold(
            clahe, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 10
        )
        _try_image(bw_adapt, 1.0)

    # Pass 4: Square ROI Cropper + Quiet-Zone White Border + 2.2x Upscale (rescues tiny e-Materai / STNK / A4 QR!)
    h, w = gray.shape[:2]
    found_xys = [xy for xy in (_box_to_xyxy(it["box"]) for it in found) if xy]
    for rx, ry, rw, rh in _find_qr_candidate_rois(gray):
        cand_xy = (float(rx), float(ry), float(rx + rw), float(ry + rh))
        if any(_iou(cand_xy, prev) >= 0.30 for prev in found_xys):
            continue
        pad = max(12, int(max(rw, rh) * 0.18))
        x1, y1 = max(0, rx - pad), max(0, ry - pad)
        x2, y2 = min(w, rx + rw + pad), min(h, ry + rh + pad)
        crop = gray[y1:y2, x1:x2]
        if crop.size == 0:
            continue
        # Add clean white quiet zone border + upscale for crisp module edges
        qpad = 16
        bordered = cv2.copyMakeBorder(crop, qpad, qpad, qpad, qpad, cv2.BORDER_CONSTANT, value=255)
        scale = 2.2 if max(crop.shape[:2]) < 320 else 1.4
        up = cv2.resize(bordered, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        off_x = x1 - qpad
        off_y = y1 - qpad
        before = len(found)
        _try_image(up, scale=scale, off_x=off_x, off_y=off_y)
        if len(found) == before:
            _, up_bw = cv2.threshold(up, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            _try_image(up_bw, scale=scale, off_x=off_x, off_y=off_y)
        if len(found) > before:
            xy_new = _box_to_xyxy(found[-1]["box"])
            if xy_new:
                found_xys.append(xy_new)

    return _deduplicate_detections(found, iou_thresh=0.30)


# ---------------------------------------------------------------------------
# 2. Smart Materai / e-Materai Detector v2
# ---------------------------------------------------------------------------

_MATERAI_STAMP_RE = re.compile(
    r"\b(E[\-\s]?M[EA]TERAI|M[EA]TERAI\s+TEMPEL|SEPULUH\s+RIBU\s+RUPIAH|ENAM\s+RIBU\s+RUPIAH|PERURI|TGL\.?\s*20)\b",
    re.IGNORECASE,
)
_MATERAI_SERIAL_RE = re.compile(r"\b[0-9A-Z]{5}A[A-Z]{2}[0-9]{8,10}\b")
_TABLE_FEE_RE = re.compile(
    r"\b(BEA\s*M[EA]TERAI|BIAYA\s*M[EA]TERAI|STAMP\s*DUTY|M[EA]TERAI\s*[:=]\s*[\d.,]+)\b",
    re.IGNORECASE,
)


def detect_materai(
    image: np.ndarray,
    ocr_blocks: List[Dict[str, Any]],
    qr_codes: List[Dict[str, Any]],
    doc_category: str = "general",
) -> List[Dict[str, Any]]:
    """Detect Indonesian Materai (physical Rp10.000/6.000/3.000) and digital e-Materai with high precision."""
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

    # 2. High-precision OCR keyword & 17-char Peruri serial code match
    for b in ocr_blocks:
        txt = str(b.get("text") or "").strip()
        if not txt or _TABLE_FEE_RE.search(txt):
            continue
        has_kw = bool(_MATERAI_STAMP_RE.search(txt))
        has_serial = bool(_MATERAI_SERIAL_RE.search(txt.replace(" ", "")))
        if not (has_kw or has_serial):
            continue
        xy = _box_to_xyxy(b.get("box"))
        if xy and ((xy[1] + xy[3]) / 2.0) < h * 0.18:
            # Skip top-of-page header mentions unless explicit e-Materai/serial
            if not has_serial and "E-M" not in txt.upper():
                continue
        up = txt.upper()
        nominal = None
        if "10000" in up or "10.000" in up or "SEPULUH RIBU" in up or has_serial:
            nominal = "10000"
        elif "6000" in up or "6.000" in up or "ENAM RIBU" in up:
            nominal = "6000"
        elif "3000" in up or "3.000" in up:
            nominal = "3000"
        results.append(
            {
                "label": f"Materai {nominal}" if nominal else "Materai / e-Materai",
                "nominal": nominal,
                "confidence": round(min(0.97, max(0.86, float(b.get("confidence", 0.88)))), 4),
                "method": "ocr_serial" if has_serial else "ocr_keyword",
                "box": b["box"],
            }
        )

    # 3. Multi-band Visual Stamp Detector (Materai 10000 pink/terracotta, e-Materai violet, Materai 6000 green)
    # Always runs even if 1 OCR hit exists (in case a contract has 2 materai — Pihak 1 & Pihak 2!)
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 55, 155)

    # Pink/magenta/violet (Materai 10000 & e-Materai) + Terracotta-red + Materai 6000 emerald-green
    m_pink_violet = cv2.inRange(hsv, np.array([128, 42, 48]), np.array([179, 255, 255]))
    m_terracotta = cv2.inRange(hsv, np.array([0, 48, 48]), np.array([16, 255, 255]))
    m_green6k = cv2.inRange(hsv, np.array([42, 45, 45]), np.array([86, 255, 225]))

    for stamp_mask, nominal_guess, color_tag in (
        (cv2.bitwise_or(m_pink_violet, m_terracotta), "10000", "10000"),
        (m_green6k, "6000", "6000"),
    ):
        # Larger close kernel (19x19) bridges pen signatures drawn right across the Materai!
        k_close = max(15, int(min(h, w) * 0.014))
        if k_close % 2 == 0:
            k_close += 1
        closed = cv2.morphologyEx(
            stamp_mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k_close, k_close))
        )
        contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        for cnt in contours:
            x, y, cw, ch = cv2.boundingRect(cnt)
            cy = y + ch / 2.0
            if cy < h * 0.22:
                continue
            area = float(cw * ch)
            ratio = cw / max(1.0, float(ch))
            fill = cv2.contourArea(cnt) / max(1.0, area)
            if not ((0.004 * page_area <= area <= 0.085 * page_area) and (0.55 <= ratio <= 1.85) and fill >= 0.36):
                continue

            # Fine guilloche engraving check: real Materai has high fine edge density & Laplacian detail
            roi_edges = edges[y : y + ch, x : x + cw]
            edge_density = float(np.count_nonzero(roi_edges)) / max(1.0, area)
            lap_var = float(cv2.Laplacian(gray[y : y + ch, x : x + cw], cv2.CV_64F).var())
            if edge_density < 0.075 or lap_var < 150.0:
                continue

            # Reject hollow circular company stamps (very low center color fill vs border ring)
            inner_mask = stamp_mask[
                y + ch // 4 : y + (3 * ch) // 4,
                x + cw // 4 : x + (3 * cw) // 4,
            ]
            inner_fill = float(np.count_nonzero(inner_mask)) / max(1.0, float(inner_mask.size))
            if inner_fill < 0.14:
                continue

            results.append(
                {
                    "label": f"Materai {color_tag} (Visual)",
                    "nominal": nominal_guess,
                    "confidence": round(min(0.93, 0.64 + fill * 0.20 + min(0.14, edge_density * 0.5)), 4),
                    "method": "visual_stamp",
                    "box": _rect_to_box(x, y, cw, ch),
                }
            )

    return _deduplicate_detections(results, iou_thresh=0.22)[:4]


# ---------------------------------------------------------------------------
# 3. Smart Signature (Tanda Tangan) Detector v2 — High Recall + Zero FP
# ---------------------------------------------------------------------------

_SIG_ANCHOR_RE = re.compile(
    r"\b(TANDA\s*TANGAN|TTD|HORMAT\s*KAMI|MENGETAHUI|MENYETUJUI|DISETUJUI|PENERIMA|"
    r"DIREKTUR|DIREKSI|MANAGER|FINANCE|KEPALA\s*KELUARGA|KEPALA\s*DINAS|PEMEGANG|"
    r"PIHAK\s*PERTAMA|PIHAK\s*KEDUA|YANG\s*MENYERAHKAN|YANG\s*MENERIMA|KASIR|"
    r"SIGNED|AUTHORIZED|SIGNATURE|JAKARTA\s*,|BEKASI\s*,|SEMARANG\s*,|SURABAYA\s*,|BANDUNG\s*,)\b",
    re.IGNORECASE,
)


def detect_signatures(
    image: np.ndarray,
    ocr_blocks: List[Dict[str, Any]],
    qr_codes: List[Dict[str, Any]],
    materai_list: List[Dict[str, Any]],
    doc_category: str = "general",
) -> List[Dict[str, Any]]:
    """Detect handwritten signatures (Tanda Tangan) accurately across KTP, Invoices, Kwitansi & Contracts."""
    if doc_category in ("npwp", "struk_belanja", "paspor"):
        return []

    h, w = image.shape[:2]
    page_area = float(h * w)
    if page_area <= 0:
        return []

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)

    # Local background luminance (eliminates faint background watermarks & uneven lighting)
    blur_k = 51 if min(h, w) >= 400 else 31
    bg_blur = cv2.GaussianBlur(gray, (blur_k, blur_k), 0)
    contrast_diff = cv2.subtract(bg_blur, gray)

    # Dark pen ink (black/dark-gray ballpoint/gel pen)
    dark_thresh = 34 if doc_category == "ktp" else 40
    dark_ink = np.where((contrast_diff >= dark_thresh) & (gray < 172), 255, 0).astype(np.uint8)
    # Blue pen ink (saturated & darker than paper)
    blue_ink = cv2.inRange(hsv, np.array([96, 65, 30]), np.array([135, 255, 205]))
    blue_ink = cv2.bitwise_and(blue_ink, np.where(contrast_diff >= 30, 255, 0).astype(np.uint8))

    ink_mask = cv2.bitwise_or(dark_ink, blue_ink)

    # Remove long horizontal/vertical table borders & signature underlines
    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(28, w // 18), 1))
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(28, h // 18)))
    h_lines = cv2.morphologyEx(ink_mask, cv2.MORPH_OPEN, h_kernel)
    v_lines = cv2.morphologyEx(ink_mask, cv2.MORPH_OPEN, v_kernel)
    ink_mask = cv2.subtract(ink_mask, cv2.bitwise_or(h_lines, v_lines))

    # Mask printed OCR text boxes (tight pad=1 on KTP so signatures directly under date aren't clipped!)
    text_xy_boxes: List[Tuple[float, float, float, float]] = []
    ocr_pad = 1 if doc_category == "ktp" else 3
    for item in ocr_blocks:
        conf_b = float(item.get("confidence", 1.0))
        txt_b = str(item.get("text") or "").strip()
        # Never mask low-confidence OCR garbage that is actually a handwritten signature misread as 1-3 chars!
        if conf_b < 0.62 or (len(txt_b) <= 3 and conf_b < 0.80):
            continue
        xy = _box_to_xyxy(item.get("box"))
        if not xy:
            continue
        text_xy_boxes.append(xy)
        x1 = max(0, int(xy[0]) - ocr_pad)
        y1 = max(0, int(xy[1]) - ocr_pad)
        x2 = min(w, int(xy[2]) + ocr_pad)
        y2 = min(h, int(xy[3]) + ocr_pad)
        ink_mask[y1:y2, x1:x2] = 0

    # Always mask QR codes (checkerboard pattern) — DO NOT mask Materai so signatures crossing Materai stay intact!
    for qr in qr_codes:
        xy = _box_to_xyxy(qr.get("box"))
        if xy:
            ink_mask[max(0, int(xy[1]) - 8) : min(h, int(xy[3]) + 8), max(0, int(xy[0]) - 8) : min(w, int(xy[2]) + 8)] = 0

    materai_xy_boxes = [xy for xy in (_box_to_xyxy(m.get("box")) for m in materai_list) if xy]

    # Remove tiny salt-and-pepper specks
    ink_mask = cv2.morphologyEx(
        ink_mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2, 2))
    )

    # Collect signature anchor points from OCR text
    anchor_points: List[Tuple[float, float]] = []
    for b in ocr_blocks:
        if _SIG_ANCHOR_RE.search(str(b.get("text") or "")):
            xy = _box_to_xyxy(b.get("box"))
            if xy:
                anchor_points.append(((xy[0] + xy[2]) / 2.0, (xy[1] + xy[3]) / 2.0))

    # Connect cursive strokes with gentle morphological dilation
    if doc_category == "ktp":
        dilate_w = max(7, int(w * 0.012))
        dilate_h = max(6, int(h * 0.010))
    else:
        dilate_w = max(12, int(w * 0.018))
        dilate_h = max(8, int(h * 0.012))
    grouped = cv2.dilate(
        ink_mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (dilate_w, dilate_h)), iterations=1
    )
    contours, _ = cv2.findContours(grouped, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    min_area_frac = 0.0010 if doc_category == "ktp" else 0.0022
    min_cw = 24 if doc_category == "ktp" else 40
    min_ch = 16 if doc_category == "ktp" else 20

    candidates: List[Dict[str, Any]] = []
    for cnt in contours:
        x, y, cw, ch = cv2.boundingRect(cnt)
        area = float(cw * ch)
        if area < min_area_frac * page_area or area > 0.13 * page_area:
            continue
        if cw < min_cw or ch < min_ch:
            continue
        aspect = cw / max(1.0, float(ch))
        if not (0.55 <= aspect <= 6.0):
            continue

        cx, cy = x + cw / 2.0, y + ch / 2.0
        cand_xy = (float(x), float(y), float(x + cw), float(y + ch))

        # Document-specific spatial gating
        if doc_category == "ktp":
            # Indonesian e-KTP signature lives strictly in bottom-right under photo & date
            if not (cx >= w * 0.56 and cy >= h * 0.62):
                continue
        elif doc_category == "kk":
            if cy < h * 0.66:
                continue
        else:
            if cy < h * 0.25:
                continue

        # Reject printed text boxes
        if any(_overlap_ratio_with_box(cand_xy, txy) >= 0.38 for txy in text_xy_boxes):
            continue

        roi_ink = ink_mask[y : y + ch, x : x + cw]
        ink_pixels = int(np.count_nonzero(roi_ink))
        ink_density = float(ink_pixels) / max(1.0, area)
        # Real cursive pen signatures have 3.5% - 44% ink density (solid photos/logos exceed 45%!)
        if not (0.035 <= ink_density <= 0.44):
            continue

        # Reject solid/thick blobs (photos/logos) via stroke thinness (perimeter of ink vs ink area)
        ink_edges = cv2.Canny(roi_ink, 50, 150)
        thinness = float(np.count_nonzero(ink_edges)) / max(1.0, float(ink_pixels))
        if thinness < 0.18:
            continue

        # Stroke contrast verification
        roi_contrast = contrast_diff[y : y + ch, x : x + cw]
        mean_stroke_contrast = float(np.mean(roi_contrast[roi_ink > 0])) if ink_pixels > 0 else 0.0
        min_contrast = 38.0 if doc_category == "ktp" else 44.0
        if mean_stroke_contrast < min_contrast:
            continue

        roi_blue = blue_ink[y : y + ch, x : x + cw]
        blue_ratio = float(np.count_nonzero(roi_blue)) / max(1.0, float(ink_pixels))
        ink_color = "Biru" if blue_ratio >= 0.26 else "Hitam"

        # Anti-hollow-circular-stamp filter: circular blue stamp without cursive center strokes
        cnt_area = float(cv2.contourArea(cnt))
        cnt_perim = max(1.0, float(cv2.arcLength(cnt, True)))
        circularity = (4.0 * np.pi * cnt_area) / (cnt_perim * cnt_perim)
        if ink_color == "Biru" and 0.80 <= aspect <= 1.25 and circularity > 0.72:
            inner = roi_ink[ch // 4 : (3 * ch) // 4, cw // 4 : (3 * cw) // 4]
            inner_dens = float(np.count_nonzero(inner)) / max(1.0, float(inner.size))
            if inner_dens < 0.04:
                continue

        near_anchor = any(
            abs(cx - ax) < w * 0.30 and abs(cy - ay) < h * 0.24 for ax, ay in anchor_points
        )
        near_materai = any(
            _overlap_ratio_with_box(cand_xy, mxy) > 0.05
            or (abs(cx - (mxy[0] + mxy[2]) / 2.0) < w * 0.18 and abs(cy - (mxy[1] + mxy[3]) / 2.0) < h * 0.14)
            for mxy in materai_xy_boxes
        )
        in_lower_region = cy >= h * 0.50

        if doc_category not in ("ktp", "kk") and not near_anchor and not near_materai and not in_lower_region:
            continue

        conf = 0.68
        if near_anchor:
            conf += 0.17
        if near_materai:
            conf += 0.12
        if in_lower_region:
            conf += 0.06
        if ink_color == "Biru":
            conf += 0.05

        candidates.append(
            {
                "label": f"Tanda Tangan ({ink_color})",
                "ink_color": ink_color,
                "confidence": round(min(0.97, conf), 4),
                "near_anchor": near_anchor,
                "near_materai": near_materai,
                "box": _rect_to_box(x, y, cw, ch),
            }
        )

    return _deduplicate_detections(candidates, iou_thresh=0.25)[:4]


def detect_visual_elements(
    image: np.ndarray,
    ocr_blocks: List[Dict[str, Any]],
    doc_type: Optional[str] = None,
) -> Dict[str, Any]:
    """Run all offline smart visual detectors v2 (QR, Materai, Signatures) on a document page."""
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
