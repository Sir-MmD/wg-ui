#!/usr/bin/env bash
#
# WG-UI host bootstrap.
#
# Creates a Python virtualenv, installs pinned dependencies and (optionally)
# installs a systemd service so the panel starts on boot as root. The panel
# needs root to install Docker and manage the WireGuard container.
#
# Usage:
#   sudo ./install.sh            # set up venv + install systemd service
#   ./install.sh --no-service    # only set up the venv (run manually)
#
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$PROJECT_DIR/.venv"
PORT="${WGUI_PORT:-2055}"
INSTALL_SERVICE=1

for arg in "$@"; do
  case "$arg" in
    --no-service) INSTALL_SERVICE=0 ;;
    *) echo "Unknown argument: $arg"; exit 1 ;;
  esac
done

# --- Locate a package manager (informational) --------------------------------
detect_pm() {
  for pm in apt-get dnf yum pacman zypper apk; do
    if command -v "$pm" >/dev/null 2>&1; then echo "$pm"; return; fi
  done
  echo "none"
}
echo ">> Detected package manager: $(detect_pm)"

# --- Python ------------------------------------------------------------------
PY="$(command -v python3 || true)"
if [ -z "$PY" ]; then
  echo "!! python3 not found. Install Python 3.11+ and re-run." >&2
  exit 1
fi
echo ">> Using $($PY --version)"

echo ">> Creating virtualenv at $VENV_DIR"
"$PY" -m venv "$VENV_DIR"
"$VENV_DIR/bin/python" -m pip install --upgrade pip >/dev/null
echo ">> Installing pinned dependencies"
"$VENV_DIR/bin/pip" install -r "$PROJECT_DIR/requirements.txt"

# --- systemd service ---------------------------------------------------------
if [ "$INSTALL_SERVICE" -eq 1 ] && [ "$(id -u)" -ne 0 ]; then
  echo
  echo ">> Dependencies are installed, but the systemd service needs root."
  echo ">> Re-run with 'sudo ./install.sh' to install the service, or start manually:"
  echo "   sudo $VENV_DIR/bin/python $PROJECT_DIR/run.py   # root: full Docker/system control"
  echo "        $VENV_DIR/bin/python $PROJECT_DIR/run.py   # or just: python3 run.py"
  exit 0
fi

if [ "$INSTALL_SERVICE" -eq 1 ]; then
  if ! command -v systemctl >/dev/null 2>&1; then
    echo ">> systemd not found — skipping service install. Start manually with:"
    echo "   $VENV_DIR/bin/python $PROJECT_DIR/run.py"
    exit 0
  fi

  SERVICE_FILE="/etc/systemd/system/wg-ui.service"
  echo ">> Writing $SERVICE_FILE"
  cat > "$SERVICE_FILE" <<EOF
[Unit]
Description=WG-UI WireGuard management panel
After=network-online.target docker.service
Wants=network-online.target

[Service]
Type=simple
User=root
WorkingDirectory=$PROJECT_DIR
Environment=WGUI_PORT=$PORT
Environment=WGUI_DATA_DIR=$PROJECT_DIR/data
ExecStart=$VENV_DIR/bin/python $PROJECT_DIR/run.py
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

  systemctl daemon-reload
  systemctl enable --now wg-ui.service
  echo ">> wg-ui.service enabled and started."
  echo ">> Panel: http://$(hostname -I 2>/dev/null | awk '{print $1}'):$PORT  (admin / admin)"
else
  echo ">> Done. Start the panel with:"
  echo "   $VENV_DIR/bin/python $PROJECT_DIR/run.py"
fi
