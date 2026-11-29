#!/usr/bin/env bash
# Show every address the dashboard can be opened from, and test each one.
# Run any time the network changes (new Wi-Fi or hotspot). No sudo needed.

set -uo pipefail

PORT=5000

green() { printf '\033[1;32m%s\033[0m' "$1"; }
red()   { printf '\033[1;31m%s\033[0m' "$1"; }
bold()  { printf '\033[1m%s\033[0m' "$1"; }

echo
bold "===== DISPOSABLE VM DASHBOARD LINKS ====="; echo
echo

# 1. Is the dashboard running at all?
if curl --silent --fail --max-time 5 --output /dev/null "http://127.0.0.1:$PORT/login"; then
    echo "Dashboard service : $(green 'running')"
else
    echo "Dashboard service : $(red 'NOT responding')"
    echo "  Check it with: sudo systemctl status disposable-vm-dashboard.service"
    echo
    exit 1
fi

# 2. Which interface is the internet (Wi-Fi / hotspot / LAN) using?
default_dev="$(ip route show default 2>/dev/null |
    awk 'NR == 1 { for (i = 1; i <= NF; i++) if ($i == "dev") { print $(i + 1); exit } }')"
wifi_name="$(nmcli -t -f NAME,DEVICE connection show --active 2>/dev/null |
    awk -F: -v d="$default_dev" '$2 == d { sub(/[ \t]+$/, "", $1); print $1; exit }')"

echo "Network           : ${wifi_name:-unknown} (${default_dev:-no default route})"
echo

# 3. List every IPv4 address, skipping loopback and the internal VM bridge.
recommended=""
found=0

while read -r dev cidr; do
    ip_addr="${cidr%/*}"

    case "$dev" in
        lo|virbr*|vnet*|docker*|podman*|veth*) continue ;;
    esac

    found=1
    url="http://$ip_addr:$PORT"

    if curl --silent --fail --max-time 5 --output /dev/null "$url/login"; then
        status="$(green 'WORKS')"
    else
        status="$(red 'no response')"
    fi

    note=""
    if [[ "$dev" == "$default_dev" ]]; then
        note="  <- current network"
        [[ -z "$recommended" ]] && recommended="$url"
    fi

    printf '  %-28s %-12s via %s%s\n' "$url" "$status" "$dev" "$note"
done < <(ip -4 -o addr show scope global 2>/dev/null | awk '{ print $2, $4 }')

if (( found == 0 )); then
    echo "  $(red 'No network address found.') Connect to Wi-Fi or a hotspot first."
    echo
    exit 1
fi

echo
if [[ -n "$recommended" ]]; then
    echo "$(bold 'Open this link:')  $(green "$recommended")"
else
    echo "Use one of the WORKS links above."
fi

echo
echo "Open it from a phone or laptop connected to the SAME Wi-Fi / hotspot."
echo "If it works here but not on the other device, the hotspot may block"
echo "device-to-device traffic (client isolation) - try another hotspot."
echo
