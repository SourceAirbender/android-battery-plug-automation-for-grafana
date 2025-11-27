#!/usr/bin/env bash
set -euo pipefail

if [ "${EUID:-$(id -u)}" -eq 0 ]; then
  echo "[ERROR] Please run this script as a normal user, not root."
  echo "It will use sudo only where necessary."
  exit 1
fi

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$PROJECT_DIR/venv"
REQUIREMENTS_FILE="$PROJECT_DIR/requirements.txt"

echo "[INFO] Project directory: $PROJECT_DIR"

# 1. Ensure .env exists
if [ ! -f "$PROJECT_DIR/.env" ]; then
  if [ -f "$PROJECT_DIR/.env.example" ]; then
    echo "[INFO] .env not found, creating from .env.example"
    cp "$PROJECT_DIR/.env.example" "$PROJECT_DIR/.env"
    echo "[WARN] Please edit $PROJECT_DIR/.env with your real IPs, IDs and keys before starting services."
  else
    echo "[ERROR] Neither .env nor .env.example exists. Create .env first."
    exit 1
  fi
fi

# 2. Load env for checks
set -a
# shellcheck source=/dev/null
. "$PROJECT_DIR/.env"
set +a

# 3. Check required commands
echo "[INFO] Checking required commands..."
for cmd in python3 pip ping adb curl; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "[WARN] Command '$cmd' not found. Please install it (or adjust install.sh)."
  fi
done

if ! command -v python3 >/dev/null 2>&1; then
  echo "[ERROR] python3 is required."
  exit 1
fi

# 4. Validate critical env vars
if [ -z "${DEVICES:-}" ]; then
  echo "[ERROR] DEVICES is not set in .env"
  exit 1
fi

if [ -z "${PROMETHEUS_URL:-}" ]; then
  echo "[ERROR] PROMETHEUS_URL is not set in .env"
  exit 1
fi

IFS=',' read -ra DEV_ARR <<< "$DEVICES"
if [ "${#DEV_ARR[@]}" -eq 0 ]; then
  echo "[ERROR] DEVICES is empty after parsing."
  exit 1
fi

missing_env=0
required_suffixes=("ADB_IP" "EXPORTER_PORT" "PLUG_ID" "PLUG_IP" "PLUG_KEY")
for dev in "${DEV_ARR[@]}"; do
  dev_trimmed="${dev//[[:space:]]/}"
  [ -z "$dev_trimmed" ] && continue
  upper=$(echo "$dev_trimmed" | tr '[:lower:]' '[:upper:]')
  for suffix in "${required_suffixes[@]}"; do
    var="${upper}_${suffix}"
    if [ -z "${!var:-}" ]; then
      echo "[ERROR] Missing required env var: $var"
      missing_env=1
    fi
  done
done

if [ "$missing_env" -ne 0 ]; then
  echo "[ERROR] One or more required env vars are missing. Fix .env and rerun."
  exit 1
fi

# 5. Create / reuse venv and install dependencies
if [ ! -d "$VENV_DIR" ]; then
  echo "[INFO] Creating virtualenv at $VENV_DIR"
  python3 -m venv "$VENV_DIR"
else
  echo "[INFO] Using existing virtualenv at $VENV_DIR"
fi

echo "[INFO] Installing Python dependencies..."
"$VENV_DIR/bin/pip" install --upgrade pip
"$VENV_DIR/bin/pip" install -r "$REQUIREMENTS_FILE"

# 6. Ping plug IPs
echo "[INFO] Pinging plug IPs..."
for dev in "${DEV_ARR[@]}"; do
  dev_trimmed="${dev//[[:space:]]/}"
  [ -z "$dev_trimmed" ] && continue
  upper=$(echo "$dev_trimmed" | tr '[:lower:]' '[:upper:]')
  ip_var="${upper}_PLUG_IP"
  ip="${!ip_var:-}"
  if [ -z "$ip" ]; then
    echo "[WARN] $ip_var not set; skipping ping for $dev_trimmed."
    continue
  fi
  echo "[INFO] Pinging plug for $dev_trimmed at $ip..."
  if ping -c 1 -W 1 "$ip" >/dev/null 2>&1; then
    echo "[OK] Plug $dev_trimmed reachable at $ip."
  else
    echo "[WARN] Plug $dev_trimmed at $ip NOT reachable. Check network / power."
  fi
done

# 7. Check Prometheus host reachability (best-effort)
PROM_URL_STRIPPED="${PROMETHEUS_URL#http://}"
PROM_URL_STRIPPED="${PROM_URL_STRIPPED#https://}"
PROM_HOST="${PROM_URL_STRIPPED%%/*}"

if [ -n "$PROM_HOST" ]; then
  echo "[INFO] Testing reachability of Prometheus host: $PROM_HOST"
  if ping -c 1 -W 1 "$PROM_HOST" >/dev/null 2>&1; then
    echo "[OK] Prometheus host reachable."
  else
    echo "[WARN] Prometheus host '$PROM_HOST' not reachable. Ensure network config is correct."
  fi
fi

# 8. Create systemd unit files (from here, no separate files needed)
SERVICE_EXPORTERS=android_info_exporters.service
SERVICE_PLUGS=android_plug_automation.service

echo "[INFO] Creating systemd unit: $SERVICE_EXPORTERS"
sudo tee "/etc/systemd/system/$SERVICE_EXPORTERS" >/dev/null <<EOF
[Unit]
Description=Android Battery & Storage Exporters
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=$PROJECT_DIR
EnvironmentFile=$PROJECT_DIR/.env
ExecStart=$VENV_DIR/bin/python $PROJECT_DIR/android_info_exporters.py
Restart=always
User=$USER
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
EOF

echo "[INFO] Creating systemd unit: $SERVICE_PLUGS"
sudo tee "/etc/systemd/system/$SERVICE_PLUGS" >/dev/null <<EOF
[Unit]
Description=Android Plug Automation Controller
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=$PROJECT_DIR
EnvironmentFile=$PROJECT_DIR/.env
ExecStart=$VENV_DIR/bin/python $PROJECT_DIR/android_plug_automation.py
Restart=always
User=$USER
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
EOF

echo "[INFO] Reloading systemd daemon..."
sudo systemctl daemon-reload

echo "[INFO] Enabling and starting services..."
sudo systemctl enable --now "$SERVICE_EXPORTERS" "$SERVICE_PLUGS"

echo "[DONE] Installation complete."
echo "Check status with:"
echo "  systemctl status $SERVICE_EXPORTERS"
echo "  systemctl status $SERVICE_PLUGS"
