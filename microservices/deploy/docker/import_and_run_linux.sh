#!/usr/bin/env bash
set -euo pipefail

# 100% Offline Docker Loader & Runner untuk Server Linux (Ubuntu / Debian / RHEL / Rocky)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if ! command -v docker >/dev/null 2>&1; then
  echo "[ERROR] Docker tidak ditemukan. Install Docker Engine / Podman terlebih dahulu."
  exit 1
fi

if [ ! -f ".env" ]; then
  cp .env.example .env
  echo "[INFO] File .env dibuat dari .env.example. Silakan sesuaikan password & token di .env jika perlu."
fi

if [ -f "ocr-3tier-images.tar" ]; then
  echo "[1/2] Memuat Docker images offline (ocr-3tier-images.tar)..."
  docker load -i ocr-3tier-images.tar
fi

echo "[2/2] Menjalankan 3-Tier Microservices (Frontend :3000, Backend :8010, OCR Engine :8012)..."
docker compose up -d --no-build

echo ""
echo "[OK] OCR On-Premise 3-Tier aktif!"
echo "  - Portal User : http://<IP-SERVER>:3000/user"
echo "  - Admin CMS   : http://<IP-SERVER>:3000/admin"
echo "  - API Docs    : http://<IP-SERVER>:3000/docs"
echo "  Cek status    : docker compose ps"
