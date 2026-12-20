"""Multi-engine On-Premise OCR: PaddleOCR (RapidOCR ONNX CPU) + Tesseract OCR."""

from __future__ import annotations

import os
import shutil
import threading
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional

import cv2
import numpy as np
import pytesseract
from pytesseract import Output
from rapidocr import RapidOCR

from app.config import (
    CPU_THREADS,
    DEFAULT_OCR_ENGINE,
    MODELS_DIR,
    TESSDATA_DIR,
    TESSERACT_CMD,
    TESSERACT_LANG,
)


def _resolve_tesseract_cmd() -> Optional[str]:
    """Locate the tesseract executable on Windows/Linux."""
    candidates = []
    if TESSERACT_CMD:
        candidates.append(TESSERACT_CMD)
    which_path = shutil.which("tesseract")
    if which_path:
        candidates.append(which_path)
    candidates.extend(
        [
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            "/usr/bin/tesseract",
            "/usr/local/bin/tesseract",
        ]
    )
    for c in candidates:
        if c and Path(c).is_file():
            return str(c)
    return None


class PaddleOCREngine:
    """Thread-safe wrapper around RapidOCR running PaddleOCR ONNX models on CPU."""

    engine_key = "paddleocr"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.engine_name = "PaddleOCR (RapidOCR ONNX CPU)"
        MODELS_DIR.mkdir(parents=True, exist_ok=True)

        params: Dict[str, Any] = {
            "Global.use_det": True,
            # Disable per-line 180-deg cls classifier: full-page auto_orient already handles rotation,
            # and Chinese-trained cls_mobile frequently mis-flips OCR-A e-KTP NIK digits upside-down!
            "Global.use_cls": False,
            "Global.use_rec": True,
        }
        if CPU_THREADS > 0:
            params["EngineConfig.onnxruntime.intra_op_num_threads"] = CPU_THREADS
            params["EngineConfig.onnxruntime.inter_op_num_threads"] = 1

        try:
            self._ocr = RapidOCR(params=params)
        except TypeError:
            self._ocr = RapidOCR()

    def predict(self, image: np.ndarray) -> List[Dict[str, Any]]:
        """Run text detection, orientation classification, and recognition on a BGR image."""
        with self._lock:
            output = self._ocr(image)

        blocks: List[Dict[str, Any]] = []
        if output is None:
            return blocks

        if hasattr(output, "boxes") and hasattr(output, "txts") and hasattr(output, "scores"):
            boxes = output.boxes
            txts = output.txts
            scores = output.scores
            if boxes is None or txts is None or scores is None:
                return blocks
            for box, txt, score in zip(boxes, txts, scores):
                pts = [[round(float(p[0]), 1), round(float(p[1]), 1)] for p in box]
                blocks.append(
                    {
                        "text": str(txt),
                        "confidence": round(float(score), 4),
                        "box": pts,
                    }
                )
            return blocks

        raw_items = output[0] if isinstance(output, tuple) else output
        if not raw_items:
            return blocks
        for item in raw_items:
            if len(item) >= 3:
                box, txt, score = item[0], item[1], item[2]
                pts = [[round(float(p[0]), 1), round(float(p[1]), 1)] for p in box]
                blocks.append(
                    {
                        "text": str(txt),
                        "confidence": round(float(score), 4),
                        "box": pts,
                    }
                )
        return blocks


class TesseractOCREngine:
    """Thread-safe Tesseract OCR engine returning PaddleOCR-compatible line blocks."""

    engine_key = "tesseract"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.cmd_path = _resolve_tesseract_cmd()
        if not self.cmd_path:
            raise RuntimeError(
                "Binary Tesseract OCR belum ditemukan. Install Tesseract-OCR atau atur OCR_TESSERACT_CMD di .env."
            )
        pytesseract.pytesseract.tesseract_cmd = self.cmd_path
        self.version = str(pytesseract.get_tesseract_version())
        self.tessdata_dir = (
            str(TESSDATA_DIR)
            if TESSDATA_DIR.is_dir() and any(TESSDATA_DIR.glob("*.traineddata"))
            else ""
        )
        if self.tessdata_dir:
            os.environ["TESSDATA_PREFIX"] = self.tessdata_dir
        self.tessdata_flag = ""
        self.installed_langs = self._detect_languages()
        self.active_lang = self._pick_language(TESSERACT_LANG, self.installed_langs)
        self.engine_name = f"Tesseract OCR {self.version} ({self.active_lang})"

    @staticmethod
    def _detect_languages() -> List[str]:
        try:
            return pytesseract.get_languages(config="")
        except Exception:
            return ["eng"]

    @staticmethod
    def _pick_language(preferred: str, installed: List[str]) -> str:
        requested = [p.strip() for p in preferred.split("+") if p.strip()]
        valid = [lang for lang in requested if lang in installed]
        if valid:
            return "+".join(valid)
        if "eng" in installed:
            return "eng"
        return installed[0] if installed else "eng"

    def predict(self, image: np.ndarray) -> List[Dict[str, Any]]:
        """Run Tesseract OCR and group word boxes into line-level blocks."""
        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        with self._lock:
            pytesseract.pytesseract.tesseract_cmd = self.cmd_path
            if self.tessdata_dir:
                os.environ["TESSDATA_PREFIX"] = self.tessdata_dir
            data = pytesseract.image_to_data(
                rgb,
                lang=self.active_lang,
                config="--oem 3 --psm 6",
                output_type=Output.DICT,
            )

        grouped: Dict[tuple, List[Dict[str, Any]]] = defaultdict(list)
        n = len(data.get("text", []))
        for i in range(n):
            txt = (data["text"][i] or "").strip()
            if not txt:
                continue
            try:
                conf = float(data["conf"][i])
            except (TypeError, ValueError):
                conf = -1.0
            if conf < 0:
                continue

            x = float(data["left"][i])
            y = float(data["top"][i])
            w = float(data["width"][i])
            h = float(data["height"][i])
            line_key = (
                data["block_num"][i],
                data["par_num"][i],
                data["line_num"][i],
            )
            grouped[line_key].append(
                {
                    "text": txt,
                    "conf": conf / 100.0,
                    "x1": x,
                    "y1": y,
                    "x2": x + w,
                    "y2": y + h,
                }
            )

        blocks: List[Dict[str, Any]] = []
        for words in grouped.values():
            words.sort(key=lambda w: w["x1"])
            line_text = " ".join(w["text"] for w in words)
            avg_conf = sum(w["conf"] for w in words) / len(words)
            x1 = round(min(w["x1"] for w in words), 1)
            y1 = round(min(w["y1"] for w in words), 1)
            x2 = round(max(w["x2"] for w in words), 1)
            y2 = round(max(w["y2"] for w in words), 1)
            blocks.append(
                {
                    "text": line_text,
                    "confidence": round(max(0.0, min(1.0, avg_conf)), 4),
                    "box": [[x1, y1], [x2, y1], [x2, y2], [x1, y2]],
                }
            )

        blocks.sort(key=lambda b: (b["box"][0][1], b["box"][0][0]))
        return blocks


class DocTROCREngine:
    """Thread-safe Mindee DocTR (OnnxTR) ONNX CPU engine — 100% local, zero PyTorch."""

    engine_key = "doctr"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.engine_name = "DocTR (OnnxTR ONNX CPU)"
        doctr_dir = MODELS_DIR / "doctr"
        hf_dir = MODELS_DIR / "huggingface"
        doctr_dir.mkdir(parents=True, exist_ok=True)
        hf_dir.mkdir(parents=True, exist_ok=True)
        os.environ["ONNXTR_CACHE_DIR"] = str(doctr_dir)
        os.environ["HF_HOME"] = str(hf_dir)
        from onnxtr.models import ocr_predictor

        self._model = ocr_predictor(
            det_arch="fast_base",
            reco_arch="crnn_vgg16_bn",
            assume_straight_pages=True,
        )

    def predict(self, image: np.ndarray) -> List[Dict[str, Any]]:
        h, w = image.shape[:2]
        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        with self._lock:
            exported = self._model([rgb]).export()

        blocks: List[Dict[str, Any]] = []
        for page in exported.get("pages") or []:
            for blk in page.get("blocks") or []:
                for ln in blk.get("lines") or []:
                    words = ln.get("words") or []
                    if not words:
                        continue
                    txt = " ".join(str(wd.get("value") or "").strip() for wd in words if wd.get("value")).strip()
                    if not txt:
                        continue
                    confs = [float(wd.get("confidence") or 0.9) for wd in words]
                    avg_conf = sum(confs) / max(1, len(confs))
                    geom = ln.get("geometry")
                    if geom and len(geom) == 2:
                        (nx1, ny1), (nx2, ny2) = geom
                        x1, y1 = round(float(nx1) * w, 1), round(float(ny1) * h, 1)
                        x2, y2 = round(float(nx2) * w, 1), round(float(ny2) * h, 1)
                    else:
                        x1, y1, x2, y2 = 0.0, 0.0, float(w), float(h)
                    blocks.append(
                        {
                            "text": txt,
                            "confidence": round(max(0.0, min(1.0, avg_conf)), 4),
                            "box": [[x1, y1], [x2, y1], [x2, y2], [x1, y2]],
                        }
                    )
        blocks.sort(key=lambda b: (b["box"][0][1], b["box"][0][0]))
        return blocks


class SuryaOCREngine:
    """Thread-safe Surya OCR 0.24+ VLM engine (uses vLLM on NVIDIA GPU or llama.cpp on CPU, models on Drive D)."""

    engine_key = "surya"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.engine_name = "Surya OCR (VLM Local)"
        hf_dir = MODELS_DIR / "huggingface"
        surya_dir = MODELS_DIR / "surya"
        hf_dir.mkdir(parents=True, exist_ok=True)
        surya_dir.mkdir(parents=True, exist_ok=True)
        os.environ["HF_HOME"] = str(hf_dir)
        os.environ["XDG_CACHE_HOME"] = str(surya_dir)
        # Auto-wire bundled llama-server binary on Drive D if LLAMA_CPP_BINARY is not set
        if not os.environ.get("LLAMA_CPP_BINARY"):
            local_llama = surya_dir / "llama_cpp" / ("llama-server.exe" if os.name == "nt" else "llama-server")
            if local_llama.is_file():
                os.environ["LLAMA_CPP_BINARY"] = str(local_llama)
        from surya.settings import settings as surya_settings
        if os.environ.get("LLAMA_CPP_BINARY") and hasattr(surya_settings, "LLAMA_CPP_BINARY"):
            surya_settings.LLAMA_CPP_BINARY = os.environ["LLAMA_CPP_BINARY"]
        from surya import RecognitionPredictor

        self._predictor = RecognitionPredictor()

    def predict(self, image: np.ndarray) -> List[Dict[str, Any]]:
        from PIL import Image as PilImage

        h, w = image.shape[:2]
        pil_img = PilImage.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
        with self._lock:
            results = self._predictor([pil_img])

        blocks: List[Dict[str, Any]] = []
        if not results:
            return blocks
        page_res = results[0]
        raw_lines = getattr(page_res, "text_lines", None) or getattr(page_res, "blocks", None) or []
        for idx, item in enumerate(raw_lines):
            txt = str(getattr(item, "text", None) or getattr(item, "html", None) or "").strip()
            if not txt:
                continue
            conf = float(getattr(item, "confidence", None) or 0.92)
            bbox = getattr(item, "bbox", None)
            if bbox and len(bbox) == 4:
                x1, y1, x2, y2 = [round(float(v), 1) for v in bbox]
            else:
                step = max(18.0, (h * 0.85) / max(1, len(raw_lines)))
                x1, x2 = 20.0, float(w - 20)
                y1 = round(min(h - 10, 20.0 + idx * step), 1)
                y2 = round(min(h - 2, y1 + step * 0.8), 1)
            blocks.append(
                {
                    "text": txt,
                    "confidence": round(max(0.0, min(1.0, conf)), 4),
                    "box": [[x1, y1], [x2, y1], [x2, y2], [x1, y2]],
                }
            )
        blocks.sort(key=lambda b: (b["box"][0][1], b["box"][0][0]))
        return blocks


def _is_module_installed(mod_name: str) -> bool:
    import importlib.util

    return importlib.util.find_spec(mod_name) is not None


_ENGINES: Dict[str, Any] = {}
_ENGINE_INIT_LOCK = threading.Lock()


def get_ocr_engine(engine_key: Optional[str] = None):
    """Return a singleton OCR engine ('paddleocr', 'tesseract', 'doctr', or 'surya')."""
    key = (engine_key or DEFAULT_OCR_ENGINE or "paddleocr").strip().lower()
    if key in ("paddle", "rapidocr"):
        key = "paddleocr"
    if key in ("onnxtr",):
        key = "doctr"
    if key not in ("paddleocr", "tesseract", "doctr", "surya"):
        raise ValueError(f"Engine OCR '{key}' tidak didukung. Pilih: paddleocr, tesseract, doctr, surya, hybrid, atau gemini.")

    if key not in _ENGINES:
        with _ENGINE_INIT_LOCK:
            if key not in _ENGINES:
                if key == "paddleocr":
                    _ENGINES[key] = PaddleOCREngine()
                elif key == "tesseract":
                    _ENGINES[key] = TesseractOCREngine()
                elif key == "doctr":
                    _ENGINES[key] = DocTROCREngine()
                else:
                    _ENGINES[key] = SuryaOCREngine()
    return _ENGINES[key]


def list_available_engines() -> List[Dict[str, Any]]:
    """Return availability metadata for all supported OCR engines."""
    paddle = get_ocr_engine("paddleocr")
    engines = [
        {
            "key": "paddleocr",
            "name": paddle.engine_name,
            "available": True,
            "description": "Rekomendasi utama — akurat untuk KTP, invoice, teks miring & tulisan tangan",
        }
    ]

    tess_cmd = _resolve_tesseract_cmd()
    if tess_cmd:
        try:
            tess = get_ocr_engine("tesseract")
            engines.append(
                {
                    "key": "tesseract",
                    "name": tess.engine_name,
                    "available": True,
                    "languages": tess.installed_langs,
                    "description": "Ringan & cepat di CPU untuk dokumen scan teks bersih",
                }
            )
            engines.append(
                {
                    "key": "hybrid",
                    "name": f"Hybrid (PaddleOCR + {tess.engine_name})",
                    "available": True,
                    "description": "PaddleOCR + Tesseract + per-field crop OCR; pilih hasil terbaik tiap field",
                }
            )
        except Exception as exc:
            engines.append(
                {
                    "key": "tesseract",
                    "name": "Tesseract OCR",
                    "available": False,
                    "error": str(exc),
                    "description": "Belum aktif — periksa instalasi Tesseract OCR",
                }
            )
    else:
        engines.append(
            {
                "key": "tesseract",
                "name": "Tesseract OCR",
                "available": False,
                "error": "Binary tesseract belum terpasang",
                "description": "Install Tesseract OCR untuk mengaktifkan engine ini",
            }
        )
        engines.append(
            {
                "key": "hybrid",
                "name": "Hybrid (PaddleOCR + Tesseract)",
                "available": False,
                "error": "Membutuhkan Tesseract OCR terpasang",
                "description": "Install Tesseract OCR untuk mengaktifkan mode Hybrid",
            }
        )

    # DocTR (OnnxTR ONNX CPU — lazy loaded so 0 MB RAM until selected)
    doctr_ok = _is_module_installed("onnxtr")
    engines.append(
        {
            "key": "doctr",
            "name": "DocTR (OnnxTR ONNX CPU)",
            "available": doctr_ok,
            "description": "Engine ONNX CPU dari Mindee — akurat untuk dokumen bisnis, Invoice & tabel",
        }
    )

    # Surya OCR (VLM Local — lazy loaded; ideal GPU, bisa CPU via llama.cpp)
    surya_ok = _is_module_installed("surya")
    engines.append(
        {
            "key": "surya",
            "name": "Surya OCR (VLM Local)",
            "available": surya_ok,
            "description": "Engine VLM lokal untuk layout rumit & multi-kolom (ideal GPU; di CPU lambat)",
        }
    )

    return engines
