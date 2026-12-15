"""Pre-download PaddleOCR ONNX models so the app can run 100% offline / air-gapped."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

# Ensure project root is on sys.path
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.ocr_engine import get_ocr_engine  # noqa: E402


def main() -> None:
    print("Mengunduh dan memverifikasi model PaddleOCR ONNX untuk mode offline...")
    engine = get_ocr_engine()
    # Render a small image containing text so det, cls, and rec ONNX models are all initialized & cached
    import cv2

    dummy = np.full((120, 400, 3), 255, dtype=np.uint8)
    cv2.putText(dummy, "OCR ON-PREMISE READY", (20, 75), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 2)
    blocks = engine.predict(dummy)
    print(f"Berhasil! Engine '{engine.engine_name}' siap offline ({len(blocks)} blok teruji).")


if __name__ == "__main__":
    main()
