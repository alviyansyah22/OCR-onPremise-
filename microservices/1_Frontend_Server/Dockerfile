FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BACKEND_API_URL=http://backend-core:8010 \
    INTERNAL_OCR_TOKEN=ocr-internal-3tier-secret-2026

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY frontend_server.py ./
COPY public ./public

RUN useradd -m -u 1001 appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 3000

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:3000/frontend/health', timeout=3)" || exit 1

CMD ["uvicorn", "frontend_server:app", "--host", "0.0.0.0", "--port", "3000", "--no-server-header"]
