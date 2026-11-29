#!/usr/bin/env bash
# ONE script to erase everything and bring it all back, fresh from GitHub:
#   - Sandbox VM service: all disposable VMs, the dashboard, its users and database
#   - IDP Portal: Backstage + PostgreSQL containers, image and data
# Then reinstalls the dashboard (asks for new admin credentials), builds the
# hub, and connects the two.
#
#   ~/reinstall-platform.sh        (run as your normal user, not sudo)
#
# Kept: the Ubuntu image cache, Docker itself, other VMs/containers
# (e.g. the TecMint roadmap), and a backup of the old repository folder.
set -Eeuo pipefail

REPO_URL="git@github.com:Harsh-Trivedi03/disposable-vm-release.git"
REPO_DIR="$HOME/disposable-vm-release"
BACKUP_DIR="$HOME/.disposable-vm-release-backup-$(date +%Y%m%d-%H%M%S)"

fail() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }
step() { printf '\n===== %s =====\n' "$*"; }

[[ "$EUID" -ne 0 ]] || fail "Run this as your normal user, without sudo."

step "CHECK EXISTING REPOSITORY"
[[ -f "$REPO_DIR/destroy.sh" ]] || fail "$REPO_DIR/destroy.sh not found."
if [[ -n "$(git -C "$REPO_DIR" status --porcelain)" ]]; then
    git -C "$REPO_DIR" status --short
    fail "The repository has uncommitted changes. Commit or back them up first."
fi
echo "PASS: repository is clean"

step "VERIFY GITHUB ACCESS"
git ls-remote "$REPO_URL" HEAD >/dev/null || fail "Cannot reach $REPO_URL"
echo "PASS: GitHub is accessible"

cat <<'EOF'

This will PERMANENTLY ERASE:
  - every disposable VM and its disk
  - the IDP dashboard, all its user accounts and its database
  - the IDP Portal containers, image and database (catalog history, SLO data)

and then reinstall both from the latest GitHub version.
You will be asked for a NEW dashboard admin username and password.
EOF
read -r -p 'Type ERASE to continue: ' answer
[[ "$answer" == "ERASE" ]] || { echo "Cancelled. Nothing was changed."; exit 0; }

sudo -v

WORK_DIR="$(mktemp -d "$HOME/.platform-reinstall.XXXXXX")"
trap 'rm -rf "$WORK_DIR"' EXIT

step "ERASE IDP PORTAL"
if [[ -f "$REPO_DIR/hub/compose.yaml" ]]; then
    sudo docker compose -f "$REPO_DIR/hub/compose.yaml" --project-directory "$REPO_DIR/hub" \
        down --volumes --rmi all --remove-orphans || true
    echo "Hub containers, image and database removed"
else
    echo "No hub installed; skipping"
fi

step "ERASE SANDBOX VM SERVICE"
printf 'DESTROY\n' | sudo "$REPO_DIR/destroy.sh"

step "CLONE LATEST GITHUB VERSION"
git clone "$REPO_URL" "$WORK_DIR/repo"
[[ -f "$WORK_DIR/repo/start.sh" && -f "$WORK_DIR/repo/hub/deploy-hub.sh" ]] ||
    fail "start.sh or hub/deploy-hub.sh missing from the cloned repository."

step "REPLACE LOCAL REPOSITORY"
mv "$REPO_DIR" "$BACKUP_DIR"
if ! mv "$WORK_DIR/repo" "$REPO_DIR"; then
    mv "$BACKUP_DIR" "$REPO_DIR"
    fail "Could not replace the repository. Original restored."
fi
rm -rf "$BACKUP_DIR/hub/node_modules"     # 1+ GB of build dependencies; not needed in a backup
echo "Old folder kept at $BACKUP_DIR"

step "INSTALL SANDBOX VM SERVICE"
cd "$REPO_DIR"
sudo ./start.sh

step "BUILD AND CONNECT IDP PORTAL"
sudo ./hub/deploy-hub.sh

step "ALL DONE"
echo "Repository:  $REPO_DIR"
echo "Backup:      $BACKUP_DIR"
echo "Hub:         http://localhost:7007"
"$REPO_DIR/show-dashboard-url.sh" || true
