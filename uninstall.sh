#!/usr/bin/env bash
set -euo pipefail

if [ "${EUID:-$(id -u)}" -eq 0 ]; then
  echo "[ERROR] Please run this script as a normal user, not root."
  exit 1
fi

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$PROJECT_DIR/venv"

SERVICES=(
  "android_info_exporters.service"
  "android_plug_automation.service"
)

echo "[INFO] Stopping and disabling systemd services..."
for svc in "${SERVICES[@]}"; do
  if systemctl list-unit-files | grep -q "^$svc"; then
    echo "  -> Stopping $svc"
    sudo systemctl stop "$svc" || true
    echo "  -> Disabling $svc"
    sudo systemctl disable "$svc" || true
    if [ -f "/etc/systemd/system/$svc" ]; then
      echo "  -> Removing /etc/systemd/system/$svc"
      sudo rm -f "/etc/systemd/system/$svc"
    fi
  else
    echo "  -> Service $svc not found, skipping."
  fi
done

echo "[INFO] Reloading systemd daemon..."
sudo systemctl daemon-reload

if [ -d "$VENV_DIR" ]; then
  echo "[INFO] Removing virtualenv at $VENV_DIR"
  rm -rf "$VENV_DIR"
fi

echo "[DONE] Uninstall complete. Project files remain at $PROJECT_DIR."
