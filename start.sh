#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

if [[ "$EUID" -ne 0 ]]; then
    echo "Run with: sudo ./start.sh"
    exit 1
fi

exec "$SCRIPT_DIR/scripts/install.sh"
