FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    INTERNAL_OCR_TOKEN=ocr-internal-3tier-secret-2026 \
    OMP_NUM_THREADS=4

RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr tesseract-ocr-ind tesseract-ocr-eng \
    libglib2.0-0 libgl1 libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY main_ocr_engine.py ./
COPY app ./app

RUN mkdir -p /app/models /app/storage/tmp \
    && useradd -m -u 1001 appuser \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8012

HEALTHCHECK --interval=20s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request; req=urllib.request.Request('http://127.0.0.1:8012/internal/health', headers={'X-Internal-Token':'ocr-internal-3tier-secret-2026'}); urllib.request.urlopen(req, timeout=3)" || exit 1

CMD ["uvicorn", "main_ocr_engine:app", "--host", "0.0.0.0", "--port", "8012", "--no-server-header"]
