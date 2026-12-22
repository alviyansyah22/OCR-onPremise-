FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LB_USE_ENV_TOPOLOGY=true \
    FRONTEND_SERVICE_URL=http://frontend-web:3000 \
    BACKEND_API_URL=http://backend-core:8010 \
    OCR_ENGINE_URLS=http://ocr-engine-1:8012,http://ocr-engine-2:8012,http://ocr-engine-3:8012 \
    INTERNAL_OCR_TOKEN=ocr-internal-3tier-secret-2026

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY __init__.py lb_server.py dashboard.html workers.json cluster_topology.json ./loadbalancer/

RUN useradd -m -u 1001 appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/lb/dashboard', timeout=3)" || exit 1

CMD ["uvicorn", "loadbalancer.lb_server:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]
