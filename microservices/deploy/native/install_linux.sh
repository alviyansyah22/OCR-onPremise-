#!/usr/bin/env bash
set -euo pipefail

# Portable Native Installer untuk Linux (Ubuntu / Debian / RHEL / Rocky) — Tanpa Docker + systemd
# Contoh:
#   sudo ./install_linux.sh --tier frontend --port 3000 --backend-url http://192.168.1.20:8010 --install-systemd
#   sudo ./install_linux.sh --tier backend --port 8010 --ocr-engine-urls http://192.168.1.30:8012 --install-systemd
#   sudo ./install_linux.sh --tier ocr_engine --port 8012 --install-systemd

TIER="all"
INSTALL_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_URL="http://127.0.0.1:8010"
OCR_ENGINE_URLS="http://127.0.0.1:8012"
INTERNAL_TOKEN="ocr-internal-3tier-secret-2026"
FRONTEND_PORT="3000"
BACKEND_PORT="8010"
OCR_ENGINE_PORT="8012"
INSTALL_SYSTEMD="false"
RUN_USER="${SUDO_USER:-$USER}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --tier) TIER="$2"; shift 2 ;;
    --backend-url) BACKEND_URL="$2"; shift 2 ;;
    --ocr-engine-urls) OCR_ENGINE_URLS="$2"; shift 2 ;;
    --internal-token) INTERNAL_TOKEN="$2"; shift 2 ;;
    --frontend-port) FRONTEND_PORT="$2"; shift 2 ;;
    --backend-port) BACKEND_PORT="$2"; shift 2 ;;
    --ocr-engine-port) OCR_ENGINE_PORT="$2"; shift 2 ;;
    --port) FRONTEND_PORT="$2"; BACKEND_PORT="$2"; OCR_ENGINE_PORT="$2"; shift 2 ;;
    --install-systemd) INSTALL_SYSTEMD="true"; shift 1 ;;
    *) echo "[ERROR] Argumen tidak dikenal: $1"; exit 1 ;;
  esac
done

PYTHON_BIN="$(command -v python3 || true)"
if [ -z "$PYTHON_BIN" ]; then
  echo "[ERROR] python3 tidak ditemukan. Install python3 & python3-venv terlebih dahulu."
  exit 1
fi

VENV_DIR="$INSTALL_ROOT/.venv"
WHEEL_DIR="$INSTALL_ROOT/wheelhouse"

if [ ! -x "$VENV_DIR/bin/python" ]; then
  echo "[1/3] Membuat virtual environment di $VENV_DIR ..."
  "$PYTHON_BIN" -m venv "$VENV_DIR"
fi

if [ "$TIER" = "all" ]; then
  TIERS=("frontend" "backend" "ocr_engine")
else
  TIERS=("$TIER")
fi

install_reqs() {
  local req="$1"
  if [ -f "$req" ]; then
    if [ -d "$WHEEL_DIR" ] && [ "$(ls -A "$WHEEL_DIR" 2>/dev/null)" ]; then
      "$VENV_DIR/bin/pip" install --no-index --find-links="$WHEEL_DIR" -r "$req"
    else
      "$VENV_DIR/bin/pip" install -r "$req"
    fi
  fi
}

write_systemd_unit() {
  local svc_name="$1"
  local work_dir="$2"
  local app_target="$3"
  local port="$4"
  local unit_file="/etc/systemd/system/${svc_name}.service"

  cat > "$unit_file" <<EOF
[Unit]
Description=OCR On-Premise ${svc_name}
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=${RUN_USER}
WorkingDirectory=${work_dir}
Environment="BACKEND_API_URL=${BACKEND_URL}"
Environment="OCR_ENGINE_URLS=${OCR_ENGINE_URLS}"
Environment="INTERNAL_OCR_TOKEN=${INTERNAL_TOKEN}"
Environment="OMP_NUM_THREADS=4"
ExecStart=${VENV_DIR}/bin/uvicorn ${app_target} --host 0.0.0.0 --port ${port} --no-server-header
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

  systemctl daemon-reload
  systemctl enable --now "${svc_name}.service"
  echo "  [SYSTEMD OK] ${svc_name}.service aktif di port ${port} (cek: systemctl status ${svc_name})"
}

echo "[2/3] Menginstal dependensi Python..."
for t in "${TIERS[@]}"; do
  case "$t" in
    frontend)   install_reqs "$INSTALL_ROOT/1_Frontend_Server/requirements.txt" ;;
    backend)    install_reqs "$INSTALL_ROOT/2_Backend_Core_API_CMS/requirements.txt" ;;
    ocr_engine) install_reqs "$INSTALL_ROOT/3_OCR_Engine_Service/requirements.txt" ;;
    *) echo "[ERROR] Tier tidak valid: $t"; exit 1 ;;
  esac
done

echo "[3/3] Konfigurasi layanan..."
for t in "${TIERS[@]}"; do
  case "$t" in
    frontend)
      if [ "$INSTALL_SYSTEMD" = "true" ]; then
        write_systemd_unit "ocr-frontend" "$INSTALL_ROOT/1_Frontend_Server" "frontend_server:app" "$FRONTEND_PORT"
      else
        echo "  [READY] Jalankan: cd $INSTALL_ROOT/1_Frontend_Server && $VENV_DIR/bin/uvicorn frontend_server:app --host 0.0.0.0 --port $FRONTEND_PORT"
      fi
      ;;
    backend)
      if [ "$INSTALL_SYSTEMD" = "true" ]; then
        write_systemd_unit "ocr-backend" "$INSTALL_ROOT/2_Backend_Core_API_CMS" "main_backend:app" "$BACKEND_PORT"
      else
        echo "  [READY] Jalankan: cd $INSTALL_ROOT/2_Backend_Core_API_CMS && $VENV_DIR/bin/uvicorn main_backend:app --host 0.0.0.0 --port $BACKEND_PORT"
      fi
      ;;
    ocr_engine)
      if [ "$INSTALL_SYSTEMD" = "true" ]; then
        write_systemd_unit "ocr-engine" "$INSTALL_ROOT/3_OCR_Engine_Service" "main_ocr_engine:app" "$OCR_ENGINE_PORT"
      else
        echo "  [READY] Jalankan: cd $INSTALL_ROOT/3_OCR_Engine_Service && $VENV_DIR/bin/uvicorn main_ocr_engine:app --host 0.0.0.0 --port $OCR_ENGINE_PORT"
      fi
      ;;
  esac
done

echo ""
echo "[OK] Instalasi Linux Native selesai!"
