FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OCR_ENGINE_URLS=http://ocr-engine-1:8012 \
    INTERNAL_OCR_TOKEN=ocr-internal-3tier-secret-2026

RUN apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 libgl1 libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY main_backend.py ocr_client.py ./
COPY app ./app

RUN mkdir -p /app/storage/tmp /app/storage/vault /app/storage/exports \
    && useradd -m -u 1001 appuser \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8010

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8010/api/health', timeout=3)" || exit 1

CMD ["uvicorn", "main_backend:app", "--host", "0.0.0.0", "--port", "8010", "--no-server-header"]
