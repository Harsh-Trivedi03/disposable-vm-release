#!/usr/bin/env bash
# Update the installed dashboard code in place, keeping users, VMs, the
# database, keys and .env. Rolls back automatically if the health check fails.
#
#   sudo ./scripts/update-dashboard.sh
set -Eeuo pipefail

INSTALL_DIR="/opt/disposable-vm"
PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"

[[ "$EUID" -eq 0 ]] || { echo "Run with sudo: sudo $0" >&2; exit 1; }
[[ -d "$INSTALL_DIR/app" && -f "$INSTALL_DIR/.env" ]] ||
    { echo "ERROR: no installed dashboard at $INSTALL_DIR (run sudo ./start.sh first)" >&2; exit 1; }

stamp="$(date +%Y%m%d-%H%M%S)"
new="$INSTALL_DIR/.app-new-$stamp"
old="$INSTALL_DIR/.app-old-$stamp"

echo "===== STAGE NEW CODE ====="
cp -a "$PROJECT_DIR/app" "$new"
find "$new" -name '__pycache__' -prune -exec rm -rf {} +
chown -R root:disposable-web "$new"
chmod -R go-w "$new"
install -o root -g disposable-web -m 0640 "$PROJECT_DIR/config.py.example" "$INSTALL_DIR/.config.py.new"
cp -a "$INSTALL_DIR/config.py" "$INSTALL_DIR/.config.py.old-$stamp"

rollback() {
    trap - ERR
    echo "!!! Health check failed - restoring previous version" >&2
    if [[ -d "$old" ]]; then
        rm -rf "$INSTALL_DIR/app"
        mv "$old" "$INSTALL_DIR/app"
    fi
    cp -a "$INSTALL_DIR/.config.py.old-$stamp" "$INSTALL_DIR/config.py"
    restorecon -R "$INSTALL_DIR/app" "$INSTALL_DIR/config.py" 2>/dev/null || true
    systemctl restart disposable-vm-dashboard.service
    exit 1
}

echo "===== SWAP ====="
trap rollback ERR
mv "$INSTALL_DIR/app" "$old"
mv "$new" "$INSTALL_DIR/app"
mv "$INSTALL_DIR/.config.py.new" "$INSTALL_DIR/config.py"
restorecon -R "$INSTALL_DIR/app" "$INSTALL_DIR/config.py" 2>/dev/null || true

echo "===== RESTART AND CHECK ====="
systemctl restart disposable-vm-dashboard.service
ok=0
for _ in $(seq 1 30); do
    if curl -fs -o /dev/null http://127.0.0.1:5000/login; then ok=1; break; fi
    sleep 1
done
(( ok == 1 )) || rollback

trap - ERR
rm -rf "$old" "$INSTALL_DIR/.config.py.old-$stamp"
echo "PASS: dashboard updated and healthy (users, VMs and data kept)"
