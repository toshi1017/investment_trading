#!/usr/bin/env bash
# =============================================================================
# SMART SHIELD - Google Cloud (Compute Engine e2-micro) Setup Script
# Tested on Ubuntu 24.04 / 22.04 LTS & Debian 12
# Usage:
#   chmod +x deploy/gcp_setup.sh
#   ./deploy/gcp_setup.sh
# =============================================================================
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_USER="$(whoami)"
SERVICE_NAME="smart-shield"

echo "=== [1/6] Setting timezone to Asia/Tokyo (JST) ==="
sudo timedatectl set-timezone Asia/Tokyo
date

echo "=== [2/6] Creating 2GB swap file (prevents OOM on e2-micro 1GB RAM) ==="
if ! swapon --show | grep -q '/swapfile'; then
  sudo fallocate -l 2G /swapfile || sudo dd if=/dev/zero of=/swapfile bs=1M count=2048
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile
  sudo swapon /swapfile
  if ! grep -q '/swapfile' /etc/fstab; then
    echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab > /dev/null
  fi
  echo "Swap 2GB enabled."
else
  echo "Swap already exists, skipping."
fi
free -h

echo "=== [3/6] Installing Python 3 & venv packages ==="
sudo apt-get update -y
sudo apt-get install -y python3 python3-venv python3-pip git

echo "=== [4/6] Creating virtual environment & installing requirements ==="
cd "$APP_DIR"
if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

echo "=== [5/6] Preparing .env and notification_config.json ==="
if [ ! -f "$APP_DIR/.env" ]; then
  cp "$APP_DIR/.env.example" "$APP_DIR/.env"
  chmod 600 "$APP_DIR/.env"
  echo "Created .env from .env.example (please edit with your LINE tokens!)."
fi

if [ ! -f "$APP_DIR/notification_config.json" ]; then
  cat <<'EOF' > "$APP_DIR/notification_config.json"
{
  "enabled": true,
  "channel": "line_bot",
  "notify_on_strong_buy": true,
  "notify_on_buy": true,
  "notify_on_strong_sell": true,
  "notify_on_sell": true,
  "notify_on_trade_closed": true,
  "notify_system_alerts": true,
  "daily_heartbeat": true,
  "heartbeat_hour": 8,
  "min_confidence": 60,
  "check_interval_minutes": 5,
  "notify_on_early_exit": true
}
EOF
  echo "Created default notification_config.json."
fi

echo "=== [6/6] Installing systemd service ($SERVICE_NAME) ==="
SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"
sudo tee "$SERVICE_FILE" > /dev/null <<EOF
[Unit]
Description=SMART SHIELD Trading Scanner & Notifier
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=${APP_USER}
WorkingDirectory=${APP_DIR}
Environment="PYTHONUNBUFFERED=1"
Environment="TZ=Asia/Tokyo"
ExecStart=${APP_DIR}/.venv/bin/python ${APP_DIR}/app.py
Restart=always
RestartSec=15

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable "${SERVICE_NAME}"

echo ""
echo "==================================================================="
echo "Setup complete!"
echo "Next steps:"
echo "  1. Edit .env with your LINE tokens:"
echo "       nano ${APP_DIR}/.env"
echo "  2. Start the service:"
echo "       sudo systemctl start ${SERVICE_NAME}"
echo "  3. Check status & logs:"
echo "       sudo systemctl status ${SERVICE_NAME}"
echo "       tail -f ${APP_DIR}/logs/app.log"
echo "==================================================================="
