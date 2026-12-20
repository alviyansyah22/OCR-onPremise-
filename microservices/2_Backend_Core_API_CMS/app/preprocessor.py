"""Image preprocessing, auto-orientation (0/90/180/270 deg), fine deskew, and PDF rasterization (100% offline)."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np
import pymupdf
from PIL import Image, ImageOps


@dataclass
class PreprocessOptions:
    """Configurable preprocessing steps for different document types."""

    auto_orient: bool = True
    auto_crop: bool = False
    remove_shadow: bool = False
    denoise: bool = False
    enhance_contrast: bool = True
    sharpen: bool = False
    deskew: bool = False
    binarize: bool = False
    grayscale: bool = False
    remove_lines: bool = False
    handwriting_mode: bool = False
    max_side: int = 2400
    min_side: int = 640


def load_image_from_bytes(data: bytes) -> np.ndarray:
    """Decode image bytes into a BGR OpenCV numpy array, respecting EXIF rotation."""
    pil_img = Image.open(io.BytesIO(data))
    pil_img = ImageOps.exif_transpose(pil_img)
    if pil_img.mode != "RGB":
        pil_img = pil_img.convert("RGB")
    rgb = np.array(pil_img)
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def parse_page_range(
    page_range: Optional[str], total_pages: int, max_pages: int = 30
) -> List[int]:
    """Parse 1-based PDF page range string (e.g. '1-3, 5') into sorted 0-based indices."""
    if not page_range or not str(page_range).strip():
        return list(range(min(total_pages, max_pages)))
    selected: List[int] = []
    seen: set[int] = set()
    for part in str(page_range).replace(";", ",").split(","):
        token = part.strip()
        if not token:
            continue
        if "-" in token:
            pieces = token.split("-", 1)
            try:
                start = max(1, int(pieces[0].strip()))
                end = min(total_pages, int(pieces[1].strip()))
            except ValueError as exc:
                raise ValueError(
                    f"Format rentang halaman PDF tidak valid: '{token}'. Gunakan contoh: 1-3, 5"
                ) from exc
            if start > end:
                start, end = end, start
            for p in range(start, end + 1):
                idx = p - 1
                if 0 <= idx < total_pages and idx not in seen:
                    seen.add(idx)
                    selected.append(idx)
        else:
            try:
                p = int(token)
            except ValueError as exc:
                raise ValueError(
                    f"Nomor halaman PDF tidak valid: '{token}'. Gunakan contoh: 1-3, 5"
                ) from exc
            idx = p - 1
            if 0 <= idx < total_pages and idx not in seen:
                seen.add(idx)
                selected.append(idx)
    if not selected:
        raise ValueError(
            f"Rentang halaman '{page_range}' di luar jumlah halaman PDF (total {total_pages} halaman)."
        )
    return selected[:max_pages]


def render_pdf_to_images(
    data: bytes, dpi: int = 200, max_pages: int = 30, page_range: Optional[str] = None
) -> Tuple[List[np.ndarray], int]:
    """Render selected PDF pages to BGR numpy arrays using PyMuPDF (no Poppler needed)."""
    doc = pymupdf.open(stream=data, filetype="pdf")
    total_pages = len(doc)
    indices = parse_page_range(page_range, total_pages=total_pages, max_pages=max_pages)
    zoom = dpi / 72.0
    matrix = pymupdf.Matrix(zoom, zoom)

    images: List[np.ndarray] = []
    try:
        for page_idx in indices:
            page = doc.load_page(page_idx)
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            img_rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
                pix.height, pix.width, 3
            )
            images.append(cv2.cvtColor(img_rgb, cv2.COLOR_RGB2BGR))
    finally:
        doc.close()

    return images, total_pages


# ---------------------------------------------------------------------------
# Automatic 90 / 180 / 270 Degree Orientation Detection (100% Offline)
# ---------------------------------------------------------------------------

_DOC_READABLE_KEYWORDS = (
    "PROVINSI", "KABUPATEN", "KOTA", "NIK", "NAMA", "TEMPAT", "LAHIR",
    "ALAMAT", "AGAMA", "PEKERJAAN", "KAWIN", "BERLAKU", "KEWARGANEGARAAN",
    "INVOICE", "FAKTUR", "PAJAK", "NPWP", "KARTU", "KELUARGA", "PASPOR",
    "PASSPORT", "KWITANSI", "TOTAL", "SUBTOTAL", "TANGGAL", "NOMOR",
    "PERJANJIAN", "SURAT", "KEPADA", "PERIHAL", "JUMLAH", "HARGA",
)

_TOP_HEADER_KEYWORDS = (
    "PROVINSI", "KABUPATEN", "KARTU KELUARGA", "INVOICE", "FAKTUR",
    "KWITANSI", "PASPOR", "PASSPORT", "NPWP", "DIREKTORAT", "PERJANJIAN",
    "KEMENTERIAN", "REPUBLIK INDONESIA", "SURAT JALAN",
)


def _box_orientation_stats(blocks: List[Dict[str, Any]]) -> Tuple[float, float]:
    """Return (vertical_ratio, horizontal_ratio) of detected OCR text boxes."""
    vert = 0
    horiz = 0
    for b in blocks:
        box = b.get("box") or []
        if len(box) < 4:
            continue
        xs = [float(p[0]) for p in box]
        ys = [float(p[1]) for p in box]
        w = max(1.0, max(xs) - min(xs))
        h = max(1.0, max(ys) - min(ys))
        # Ignore tiny 1-2 char square tokens (like ":" or "1")
        if max(w, h) < 16.0 or len(str(b.get("text") or "").strip()) < 3:
            continue
        if h > w * 1.25:
            vert += 1
        elif w > h * 1.15:
            horiz += 1
    total = vert + horiz
    if total == 0:
        return 0.0, 0.0
    return vert / total, horiz / total


def _score_orientation(blocks: List[Dict[str, Any]], img_h: int) -> float:
    """Score how upright and readable a candidate image orientation is."""
    if not blocks:
        return 0.0

    confs = [float(b.get("confidence", 0.0)) for b in blocks]
    avg_conf = sum(confs) / len(confs)
    full_up = " ".join(str(b.get("text") or "") for b in blocks).upper()

    kw_hits = sum(1 for kw in _DOC_READABLE_KEYWORDS if kw in full_up)
    vert_ratio, horiz_ratio = _box_orientation_stats(blocks)

    # Check whether document header keywords appear in the top half (upright) vs bottom half (upside down)
    header_pos_bonus = 0.0
    for b in blocks:
        t_up = str(b.get("text") or "").upper()
        if any(hk in t_up for hk in _TOP_HEADER_KEYWORDS):
            ys = [float(p[1]) for p in (b.get("box") or [[0, img_h / 2]])]
            y_norm = (min(ys) + max(ys)) / (2.0 * max(1, img_h))
            if y_norm <= 0.45:
                header_pos_bonus += 22.0
            elif y_norm >= 0.62:
                header_pos_bonus -= 22.0

    # Check standard Indonesian KTP bottom footer ("BERLAKU HINGGA" / "SEUMUR HIDUP") in lower half
    for b in blocks:
        t_up = str(b.get("text") or "").upper()
        if any(fk in t_up for fk in ("BERLAKU HINGGA", "SEUMUR HIDUP", "GRAND TOTAL", "TERBILANG")):
            ys = [float(p[1]) for p in (b.get("box") or [[0, img_h / 2]])]
            y_norm = (min(ys) + max(ys)) / (2.0 * max(1, img_h))
            if y_norm >= 0.50:
                header_pos_bonus += 15.0
            elif y_norm <= 0.35:
                header_pos_bonus -= 15.0

    # Count alphabetic readable words (upside-down text produces garbled short fragments)
    alpha_words = len(re.findall(r"\b[A-Z]{4,}\b", full_up))

    return (
        avg_conf * 100.0
        + kw_hits * 14.0
        + min(alpha_words, 25) * 1.5
        + horiz_ratio * 24.0
        - vert_ratio * 35.0
        + header_pos_bonus
    )


def _rotate_90_multiples(image: np.ndarray, cw_degrees: int) -> np.ndarray:
    deg = cw_degrees % 360
    if deg == 90:
        return cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
    if deg == 180:
        return cv2.rotate(image, cv2.ROTATE_180)
    if deg == 270:
        return cv2.rotate(image, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return image


def auto_orient_upright(image: np.ndarray) -> Tuple[np.ndarray, int]:
    """Automatically detect & fix 90°, 180°, and 270° rotated scans/photos using local PaddleOCR.

    Returns (upright_image, applied_cw_degrees) where applied_cw_degrees is 0, 90, 180, or 270.
    Fast: runs on a compact 820px thumbnail and skips extra rotations when already upright!
    """
    try:
        from app.ocr_engine import get_ocr_engine
        paddle = get_ocr_engine("paddleocr")
    except Exception:
        return image, 0

    h, w = image.shape[:2]
    max_s = max(h, w)
    if max_s > 520:
        sc = 520.0 / float(max_s)
        thumb = cv2.resize(image, (int(w * sc), int(h * sc)), interpolation=cv2.INTER_AREA)
    else:
        thumb = image

    blocks_0 = paddle.predict(thumb)
    if not blocks_0:
        # Try 90 & 270 if nothing detected at 0
        best_deg = 0
        best_score = 0.0
        for deg in (270, 90, 180):
            cand = _rotate_90_multiples(thumb, deg)
            blks = paddle.predict(cand)
            sc = _score_orientation(blks, cand.shape[0])
            if sc > best_score:
                best_score = sc
                best_deg = deg
        if best_deg != 0:
            return _rotate_90_multiples(image, best_deg), best_deg
        return image, 0

    vert_ratio, horiz_ratio = _box_orientation_stats(blocks_0)
    score_0 = _score_orientation(blocks_0, thumb.shape[0])

    # Case 1: Document is clearly sideways (90° CW or 270° CW) -> vertical text boxes dominate!
    if vert_ratio >= 0.42:
        cand_270 = _rotate_90_multiples(thumb, 270)
        cand_90 = _rotate_90_multiples(thumb, 90)
        score_270 = _score_orientation(paddle.predict(cand_270), cand_270.shape[0])
        score_90 = _score_orientation(paddle.predict(cand_90), cand_90.shape[0])

        best_deg = 270 if score_270 >= score_90 else 90
        best_score = max(score_270, score_90)
        if best_score > score_0 + 5.0:
            return _rotate_90_multiples(image, best_deg), best_deg
        return image, 0

    # Case 2: Horizontal boxes — check if document might be upside-down (180°)
    avg_conf_0 = sum(float(b.get("confidence", 0.0)) for b in blocks_0) / len(blocks_0)
    full_up_0 = " ".join(str(b.get("text") or "") for b in blocks_0).upper()
    kw_hits_0 = sum(1 for kw in _DOC_READABLE_KEYWORDS if kw in full_up_0)

    # Check if header keywords appear near the bottom OR true footer keywords appear near the top
    # Note: Do NOT include PHONE/FAX/TELP here because company letterheads put Telp/Phone at the TOP!
    _FOOTER_CLUE_KEYWORDS = ("TERBILANG", "HORMAT KAMI", "DITERIMA OLEH", "MENGETAHUI")
    header_at_bottom = False
    footer_at_top = False
    for b in blocks_0:
        t_up = str(b.get("text") or "").upper()
        ys = [float(p[1]) for p in (b.get("box") or [[0, 0]])]
        y_rel = (min(ys) + max(ys)) / (2.0 * max(1, thumb.shape[0]))
        if any(hk in t_up for hk in _TOP_HEADER_KEYWORDS) and y_rel >= 0.72:
            header_at_bottom = True
        if any(fk in t_up for fk in _FOOTER_CLUE_KEYWORDS) and y_rel <= 0.18:
            footer_at_top = True

    # Never flip 180° if already clearly readable upright (high confidence + readable keywords)
    already_upright = avg_conf_0 >= 0.84 and kw_hits_0 >= 2 and not header_at_bottom
    if not already_upright and (avg_conf_0 < 0.78 or kw_hits_0 < 2 or header_at_bottom or footer_at_top):
        cand_180 = _rotate_90_multiples(thumb, 180)
        blks_180 = paddle.predict(cand_180)
        score_180 = _score_orientation(blks_180, cand_180.shape[0])
        if footer_at_top:
            score_180 += 6.0
        min_margin = 5.0 if (header_at_bottom or footer_at_top) else 12.0
        if score_180 > score_0 + min_margin:
            return _rotate_90_multiples(image, 180), 180

    return image, 0


# ---------------------------------------------------------------------------
# Fine Deskew (-12 to +12 degrees) via Horizontal Projection Profile Variance
# ---------------------------------------------------------------------------


def _estimate_skew_angle(gray: np.ndarray) -> float:
    """Estimate mild skew angle (-12 to +12 deg) using horizontal projection variance (OpenCV 4 safe)."""
    h, w = gray.shape[:2]
    if max(h, w) > 700:
        sc = 700.0 / float(max(h, w))
        small = cv2.resize(gray, (int(w * sc), int(h * sc)), interpolation=cv2.INTER_AREA)
    else:
        small = gray

    blurred = cv2.GaussianBlur(small, (3, 3), 0)
    bw = cv2.adaptiveThreshold(
        blurred, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 25, 12
    )
    if int(np.count_nonzero(bw)) < 250:
        return 0.0

    sh, sw = bw.shape[:2]
    center = (sw / 2.0, sh / 2.0)

    def _proj_score(ang: float) -> float:
        mat = cv2.getRotationMatrix2D(center, ang, 1.0)
        rot = cv2.warpAffine(bw, mat, (sw, sh), flags=cv2.INTER_NEAREST, borderValue=0)
        row_sums = np.sum(rot > 0, axis=1, dtype=np.float64)
        return float(np.var(row_sums))

    base_score = _proj_score(0.0)
    best_angle = 0.0
    best_score = base_score

    # Coarse sweep (-12..+12 step 1.5 deg), then fine sweep around best (+-1.5 step 0.5 deg)
    for ang in np.arange(-12.0, 12.5, 1.5):
        if abs(ang) < 0.1:
            continue
        sc = _proj_score(float(ang))
        if sc > best_score:
            best_score = sc
            best_angle = float(ang)

    if best_angle != 0.0:
        for ang in np.arange(best_angle - 1.5, best_angle + 1.6, 0.5):
            sc = _proj_score(float(ang))
            if sc > best_score:
                best_score = sc
                best_angle = float(ang)

    # Only apply fine deskew if it meaningfully sharpens text-row alignment (> 6% variance gain)
    if abs(best_angle) < 0.8 or best_score < base_score * 1.06:
        return 0.0
    return round(float(best_angle), 2)


def _rotate_image(image: np.ndarray, angle: float) -> np.ndarray:
    """Rotate image around its center with clean edge replication."""
    h, w = image.shape[:2]
    center = (w / 2.0, h / 2.0)
    mat = cv2.getRotationMatrix2D(center, angle, 1.0)
    return cv2.warpAffine(
        image,
        mat,
        (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )


def _order_quad_points(pts: np.ndarray) -> np.ndarray:
    """Order 4 corner points as [top-left, top-right, bottom-right, bottom-left]."""
    rect = np.zeros((4, 2), dtype=np.float32)
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def _auto_crop_document(image: np.ndarray) -> Tuple[np.ndarray, bool]:
    """Detect outer document/card contour (e.g. KTP/SIM/NPWP/receipt on desk), apply 4-point
    perspective dewarp when trapezoidal/angled, or cleanly crop excess background."""
    h, w = image.shape[:2]
    img_area = float(h * w)
    if img_area < 10000:
        return image, False

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 40, 140)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
    closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel)

    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return image, False

    largest = max(contours, key=cv2.contourArea)
    cnt_area = float(cv2.contourArea(largest))
    ratio_cnt = cnt_area / img_area

    # Try 4-point perspective dewarp if contour is a clean quadrilateral occupying 25%..92% of frame
    if 0.25 <= ratio_cnt <= 0.92:
        peri = cv2.arcLength(largest, True)
        approx = cv2.approxPolyDP(largest, 0.02 * peri, True)
        if len(approx) == 4:
            quad = _order_quad_points(approx.reshape(4, 2).astype(np.float32))
            tl, tr, br, bl = quad
            w_top = float(np.linalg.norm(tr - tl))
            w_bot = float(np.linalg.norm(br - bl))
            h_left = float(np.linalg.norm(bl - tl))
            h_right = float(np.linalg.norm(br - tr))
            max_w = int(round(max(w_top, w_bot)))
            max_h = int(round(max(h_left, h_right)))
            # Only warp if output dimensions are sane & aspect ratio is reasonable
            if max_w >= 200 and max_h >= 120 and (0.35 <= (max_w / max_h) <= 3.2):
                dst = np.array(
                    [[0, 0], [max_w - 1, 0], [max_w - 1, max_h - 1], [0, max_h - 1]],
                    dtype=np.float32,
                )
                mat = cv2.getPerspectiveTransform(quad, dst)
                warped = cv2.warpPerspective(
                    image, mat, (max_w, max_h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
                )
                return warped, True

    x, y, cw, ch = cv2.boundingRect(largest)
    box_area = float(cw * ch)
    ratio = box_area / img_area

    # Only crop when the detected document occupies 28%..92% of the frame (avoid cutting text or no-op)
    if 0.28 <= ratio <= 0.92:
        pad_x = max(8, int(cw * 0.02))
        pad_y = max(8, int(ch * 0.02))
        x1 = max(0, x - pad_x)
        y1 = max(0, y - pad_y)
        x2 = min(w, x + cw + pad_x)
        y2 = min(h, y + ch + pad_y)
        return image[y1:y2, x1:x2], True
    return image, False


def analyze_image_quality(image: np.ndarray) -> Dict[str, Any]:
    """Compute fast (<5ms) Laplacian sharpness, brightness, and contrast quality score (0..100)."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image
    # Resize to standard width for scale-invariant blur measurement
    h, w = gray.shape[:2]
    if max(h, w) > 900:
        sc = 900.0 / float(max(h, w))
        sample = cv2.resize(gray, (int(w * sc), int(h * sc)), interpolation=cv2.INTER_AREA)
    else:
        sample = gray

    blur_var = float(cv2.Laplacian(sample, cv2.CV_64F).var())
    brightness = float(np.mean(sample))
    contrast = float(np.std(sample))

    # Map Laplacian variance (30..500+) & contrast (20..75+) to a clean 0..100 quality score
    sharp_pts = min(60.0, (blur_var / 280.0) * 60.0)
    contrast_pts = min(25.0, (contrast / 55.0) * 25.0)
    bright_penalty = 0.0
    if brightness < 85.0:
        bright_penalty = min(15.0, (85.0 - brightness) * 0.25)
    elif brightness > 240.0:
        bright_penalty = min(15.0, (brightness - 240.0) * 0.6)
    score = int(round(max(10.0, min(100.0, 15.0 + sharp_pts + contrast_pts - bright_penalty))))

    if score >= 78:
        status = "Tajam"
    elif score >= 52:
        status = "Cukup"
    else:
        status = "Buram / Pudar"

    return {
        "score": score,
        "status": status,
        "blur_variance": round(blur_var, 1),
        "brightness": round(brightness, 1),
        "contrast": round(contrast, 1),
        "is_faint_thermal": bool(contrast < 38.0 and brightness > 150.0),
        "is_blurry": bool(blur_var < 85.0),
    }


def _remove_shadows(image: np.ndarray) -> np.ndarray:
    """Normalize uneven lighting & remove hand/phone shadows (CamScanner-style background division)."""
    rgb_planes = cv2.split(image)
    result_planes = []
    kernel = np.ones((7, 7), np.uint8)
    for plane in rgb_planes:
        dilated = cv2.dilate(plane, kernel)
        bg = cv2.medianBlur(dilated, 21)
        diff = 255 - cv2.absdiff(plane, bg)
        norm = cv2.normalize(diff, None, alpha=0, beta=255, norm_type=cv2.NORM_MINMAX, dtype=cv2.CV_8UC1)
        result_planes.append(norm)
    return cv2.merge(result_planes)


def _sharpen_text(image: np.ndarray) -> np.ndarray:
    """Unsharp masking tuned for crisp document characters without amplifying grain."""
    blurred = cv2.GaussianBlur(image, (0, 0), sigmaX=1.6)
    return cv2.addWeighted(image, 1.45, blurred, -0.45, 0)


def _binarize_document(image: np.ndarray) -> np.ndarray:
    """Adaptive Gaussian binarization for faded photocopies and thermal receipts."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    bw = cv2.adaptiveThreshold(
        gray,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        31,
        14,
    )
    return cv2.cvtColor(bw, cv2.COLOR_GRAY2BGR)


def _remove_table_lines(image: np.ndarray) -> np.ndarray:
    """Remove thin horizontal/vertical form/table gridlines that touch or slice characters."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    inv = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 15, 10
    )
    h, w = gray.shape[:2]
    h_len = max(25, w // 24)
    v_len = max(25, h // 24)

    horiz_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (h_len, 1))
    vert_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_len))

    h_lines = cv2.morphologyEx(inv, cv2.MORPH_OPEN, horiz_kernel, iterations=1)
    v_lines = cv2.morphologyEx(inv, cv2.MORPH_OPEN, vert_kernel, iterations=1)
    line_mask = cv2.bitwise_or(h_lines, v_lines)
    line_mask = cv2.dilate(line_mask, np.ones((2, 2), np.uint8), iterations=1)

    cleaned = image.copy()
    cleaned[line_mask > 0] = (255, 255, 255)
    return cleaned


def preprocess_image(
    image: np.ndarray, options: PreprocessOptions | None = None
) -> Tuple[np.ndarray, dict]:
    """Apply auto-orientation (90/180/270), auto-crop, shadow removal, scaling, contrast, sharpen, deskew, binarize & denoise."""
    opts = options or PreprocessOptions()
    img = image.copy()
    applied_steps: List[str] = []
    orig_h, orig_w = img.shape[:2]

    # Step 1: Automatic 90° / 180° / 270° upright correction BEFORE scaling/deskew/OCR!
    if opts.auto_orient:
        img, rot_deg = auto_orient_upright(img)
        if rot_deg != 0:
            applied_steps.append(f"auto_orient_{rot_deg}deg")

    # Step 2: Optional Auto-Crop outer desk/background margin
    if opts.auto_crop:
        img, did_crop = _auto_crop_document(img)
        if did_crop:
            applied_steps.append("auto_crop")

    h, w = img.shape[:2]
    longest = max(h, w)
    shortest = min(h, w)

    # Step 3: Upscale very small images (e.g., cropped KTP / thermal receipt photos)
    if shortest < opts.min_side and longest < opts.max_side:
        scale = min(opts.min_side / float(shortest), opts.max_side / float(longest))
        if scale > 1.15:
            img = cv2.resize(
                img,
                (int(w * scale), int(h * scale)),
                interpolation=cv2.INTER_CUBIC,
            )
            applied_steps.append(f"upscale_{scale:.2f}x")
    # Downscale ultra-large images for CPU efficiency
    elif longest > opts.max_side:
        scale = opts.max_side / float(longest)
        img = cv2.resize(
            img,
            (int(w * scale), int(h * scale)),
            interpolation=cv2.INTER_AREA,
        )
        applied_steps.append(f"downscale_{scale:.2f}x")

    # Step 4: Illumination normalization / Shadow removal
    if opts.remove_shadow:
        img = _remove_shadows(img)
        applied_steps.append("remove_shadow")

    if opts.denoise:
        # Bilateral filter is ~100x faster than fastNlMeansDenoisingColored on CPU while keeping text edges sharp
        img = cv2.bilateralFilter(img, 5, 35, 35)
        applied_steps.append("denoise")

    if opts.enhance_contrast:
        lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
        l_ch, a_ch, b_ch = cv2.split(lab)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        l_ch = clahe.apply(l_ch)
        img = cv2.cvtColor(cv2.merge((l_ch, a_ch, b_ch)), cv2.COLOR_LAB2BGR)
        applied_steps.append("clahe_contrast")

    if opts.sharpen:
        img = _sharpen_text(img)
        applied_steps.append("sharpen")

    if opts.deskew:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        angle = _estimate_skew_angle(gray)
        if angle != 0.0:
            img = _rotate_image(img, angle)
            applied_steps.append(f"deskew_{angle:.2f}deg")

    if opts.remove_lines:
        img = _remove_table_lines(img)
        applied_steps.append("remove_lines")

    if opts.handwriting_mode:
        # Dedicated Handwriting Ink Enhancer:
        # 1) Normalize uneven paper shadows via morphological background division
        # 2) Boost thin blue/black ballpoint pen strokes against white paper
        # 3) Gently thicken micro-broken cursive strokes for PP-OCRv6 legibility
        gray_hw = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        bg = cv2.GaussianBlur(gray_hw, (0, 0), sigmaX=25, sigmaY=25)
        norm = cv2.divide(gray_hw, np.maximum(bg, 1), scale=255)
        # Boost contrast on pen ink while keeping paper bright white
        norm = np.clip((norm.astype(np.float32) - 20.0) * 1.18, 0, 255).astype(np.uint8)
        # Mild morphological erosion (darkens/thickens very thin ballpoint strokes by ~0.5px softly)
        eroded = cv2.erode(norm, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2, 2)), iterations=1)
        blended = cv2.addWeighted(norm, 0.65, eroded, 0.35, 0)
        img = cv2.cvtColor(blended, cv2.COLOR_GRAY2BGR)
        applied_steps.append("handwriting_ink_enhance")

    if opts.binarize:
        img = _binarize_document(img)
        applied_steps.append("binarize_bw")
    elif opts.grayscale:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        img = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
        applied_steps.append("grayscale")

    # Pre-flight Quality Analysis + Automatic Faint/Thermal/Dot-Matrix Ink Restorer
    quality = analyze_image_quality(img)
    if quality.get("is_faint_thermal") and not opts.binarize and not opts.handwriting_mode:
        # Restore faded thermal receipt, dot-matrix print, or faint carbon-copy ink
        gray_th = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        bg_th = cv2.GaussianBlur(gray_th, (0, 0), sigmaX=21, sigmaY=21)
        restored = cv2.divide(gray_th, np.maximum(bg_th, 1), scale=255)
        # Gentle dot-matrix stroke closing (reconnects broken dots without thickening normal text)
        inv = 255 - restored
        closed_inv = cv2.morphologyEx(inv, cv2.MORPH_CLOSE, np.ones((2, 2), np.uint8))
        reconnected = 255 - np.maximum(inv, (closed_inv.astype(np.float32) * 0.85).astype(np.uint8))
        reconnected = np.clip((reconnected.astype(np.float32) - 20.0) * 1.18, 0, 255).astype(np.uint8)
        img = cv2.cvtColor(reconnected, cv2.COLOR_GRAY2BGR)
        applied_steps.append("auto_thermal_dotmatrix_restore")
        quality = analyze_image_quality(img)
        quality["auto_enhanced"] = "Thermal / Dot-Matrix Diperkuat"
    elif quality.get("is_blurry") and not opts.sharpen:
        img = _sharpen_text(img)
        applied_steps.append("auto_blur_sharpen")
        quality = analyze_image_quality(img)
        quality["auto_enhanced"] = "Auto-Sharpen Aktif"

    meta = {
        "original_size": [int(orig_w), int(orig_h)],
        "processed_size": [int(img.shape[1]), int(img.shape[0])],
        "applied_steps": applied_steps,
        "quality": quality,
    }
    return img, meta


def preset_options_for_doc_type(doc_type: str) -> PreprocessOptions:
    """Return sensible default preprocessing options for each document category."""
    doc_type = (doc_type or "general").lower()
    if doc_type == "ktp":
        return PreprocessOptions(
            auto_orient=True, denoise=True, enhance_contrast=True, deskew=True, max_side=2000, min_side=900
        )
    if doc_type == "invoice":
        return PreprocessOptions(
            auto_orient=True, denoise=False, enhance_contrast=True, deskew=True, max_side=2400, min_side=800
        )
    if doc_type in ("struk_belanja", "bond"):
        return PreprocessOptions(
            auto_orient=True, denoise=True, enhance_contrast=True, deskew=True, max_side=2400, min_side=1100
        )
    if doc_type == "table":
        return PreprocessOptions(
            auto_orient=True, denoise=False, enhance_contrast=True, deskew=True, max_side=2600, min_side=900
        )
    if doc_type == "handwriting":
        return PreprocessOptions(
            auto_orient=True,
            remove_shadow=True,
            denoise=True,
            enhance_contrast=True,
            sharpen=True,
            deskew=True,
            remove_lines=True,
            handwriting_mode=True,
            max_side=2400,
            min_side=1200,
        )
    return PreprocessOptions(
        auto_orient=True, denoise=False, enhance_contrast=True, deskew=False, max_side=2400, min_side=640
    )
