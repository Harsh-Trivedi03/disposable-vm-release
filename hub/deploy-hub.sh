#!/usr/bin/env bash
# Build and start the IDP Portal (Backstage + PostgreSQL) and connect
# it to the installed IDP dashboard.
#
#   sudo ./hub/deploy-hub.sh          build/upgrade, keep hub data
#   sudo ./hub/deploy-hub.sh --wipe   remove hub containers, image and data first
#
# Safe to rerun. Comes back after every reboot (restart: always).
set -Eeuo pipefail

HUB_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DASH_ENV="/opt/disposable-vm/.env"
HUB_URL="http://localhost:7007"
COMPOSE=(docker compose -f "$HUB_DIR/compose.yaml" --project-directory "$HUB_DIR")

log()  { printf '\n===== %s =====\n' "$*"; }
fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

[[ "$EUID" -eq 0 ]] || fail "Run with sudo: sudo $0 $*"
if ! command -v docker >/dev/null || ! docker compose version >/dev/null 2>&1; then
    log "INSTALL DOCKER (first time on this machine)"
    "$HUB_DIR/../scripts/install-docker.sh"
fi
systemctl is-enabled --quiet docker || systemctl enable --now docker

if [[ "${1:-}" == "--wipe" ]]; then
    log "WIPE EXISTING HUB"
    "${COMPOSE[@]}" down --volumes --rmi all --remove-orphans 2>/dev/null || true
    rm -f "$HUB_DIR/.env"
    echo "Hub containers, image and database removed"
fi

log "CONNECT TO THE IDP DASHBOARD"
[[ -f "$DASH_ENV" ]] || fail "IDP dashboard is not installed ($DASH_ENV missing). Run: sudo ./start.sh"

token="$(sed -n 's/^HUB_API_TOKEN=//p' "$DASH_ENV" | tail -n1)"
changed=0
if [[ -z "$token" ]]; then
    token="$(openssl rand -hex 32)"
    printf 'HUB_API_TOKEN=%s\n' "$token" >> "$DASH_ENV"
    changed=1
    echo "Created a new integration token"
fi
if ! grep -q '^HUB_URL=' "$DASH_ENV"; then
    printf 'HUB_URL=%s\n' "$HUB_URL" >> "$DASH_ENV"
    changed=1
fi
chown root:disposable-web "$DASH_ENV"
chmod 0640 "$DASH_ENV"

if (( changed )); then
    systemctl restart disposable-vm-dashboard.service
fi
for _ in $(seq 1 30); do
    curl -fs -o /dev/null http://127.0.0.1:5000/login && break
    sleep 1
done

code="$(curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $token" \
        http://127.0.0.1:5000/api/integration/catalog || true)"
case "$code" in
    200) echo "PASS: integration API answers" ;;
    404) fail "The installed dashboard has no integration API yet. Run: sudo ./scripts/update-dashboard.sh" ;;
    *)   fail "Integration API check failed (HTTP $code)" ;;
esac

log "WRITE HUB SETTINGS"
pg_password="$(sed -n 's/^POSTGRES_PASSWORD=//p' "$HUB_DIR/.env" 2>/dev/null | tail -n1 || true)"
[[ -n "$pg_password" ]] || pg_password="$(openssl rand -hex 24)"
umask 077
printf 'POSTGRES_PASSWORD=%s\nSANDBOX_TOKEN=%s\n' "$pg_password" "$token" > "$HUB_DIR/.env"
owner="${SUDO_USER:-root}"
chown "$owner": "$HUB_DIR/.env"
chmod 0600 "$HUB_DIR/.env"
echo "Settings in $HUB_DIR/.env (mode 600)"

log "BUILD AND START (first build takes 10-25 minutes)"
"${COMPOSE[@]}" up -d --build

log "WAIT FOR THE HUB"
ready=0
for _ in $(seq 1 120); do
    if curl -fs -o /dev/null http://127.0.0.1:7007/.backstage/health/v1/readiness; then ready=1; break; fi
    sleep 5
done
if (( ready != 1 )); then
    "${COMPOSE[@]}" logs --tail 60 backstage >&2 || true
    fail "Hub did not become ready within 10 minutes"
fi

cat <<EOF

PASS: IDP Portal is running
  Hub:                 $HUB_URL
  Reliability (SLOs):  $HUB_URL/reliability
  Request a sandbox VM:   $HUB_URL/create/templates/default/request-sandbox-vm
  IDP dashboard:  http://localhost:5000  (shows an "IDP Portal" button)

  Logs:   sudo docker logs -f idp-portal-backstage
  Status: sudo docker compose -f $HUB_DIR/compose.yaml ps
EOF
