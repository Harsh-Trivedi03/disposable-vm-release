#!/usr/bin/env bash
set -Eeuo pipefail

INSTALL_DIR="/opt/disposable-vm"
VM_STORAGE_DIR="/var/lib/libvirt/images/disposable-vm"
CACHE_DIR="/var/cache/disposable-vm"
SERVICE_USER="disposable-web"
SERVICE_GROUP="disposable-web"

if [[ "$EUID" -ne 0 ]]; then
    echo "ERROR: Run this script with sudo: sudo ./destroy.sh" >&2
    exit 1
fi

echo "This will permanently remove:"
echo "  - Disposable VM domains and their instance disks"
echo "  - The installed dashboard and application data"
echo "  - Application systemd units, helper and sudoers rule"
echo "  - Application firewall and SELinux rules"
echo "  - The disposable-web service account"
echo
echo "It will preserve:"
echo "  - This Git repository"
echo "  - $CACHE_DIR and its cached Ubuntu image"
echo "  - The libvirt default network"
echo "  - Other libvirt VMs and system packages"
echo

read -r -p 'Type DESTROY to continue: ' confirmation
if [[ "$confirmation" != "DESTROY" ]]; then
    echo "Cancelled."
    exit 0
fi

echo
echo "===== STOP DASHBOARD SERVICES ====="
systemctl disable --now disposable-vm-expiry.timer 2>/dev/null || true
systemctl stop disposable-vm-expiry.service 2>/dev/null || true
systemctl disable --now disposable-vm-dashboard.service 2>/dev/null || true

echo
echo "===== REMOVE MANAGED LIBVIRT VMS ====="
/usr/bin/python3 - <<'PY'
import os
import re
import xml.etree.ElementTree as ET
import libvirt

base = "/var/lib/libvirt/images/disposable-vm"
instances = os.path.join(base, "instances")
pattern = re.compile(r"disposable-[a-f0-9]{8}\Z")

conn = libvirt.open("qemu:///system")
if conn is None:
    raise SystemExit("ERROR: Cannot connect to system libvirt")

try:
    domains = conn.listAllDomains(0)

    for domain in domains:
        name = domain.name()

        if not name.startswith("disposable-"):
            continue

        if not pattern.fullmatch(name):
            raise SystemExit(
                f"ERROR: Unexpected disposable VM name {name!r}; "
                "refusing to remove it"
            )

        expected_dir = os.path.realpath(os.path.join(instances, name))
        root = ET.fromstring(domain.XMLDesc(0))
        disk_files = []

        for disk in root.findall("./devices/disk"):
            # Cloud-init ISOs are read-only CD-ROMs, not VM data disks.
            if disk.get("device") == "cdrom":
                continue

            if disk.get("device") != "disk":
                raise SystemExit(
                    f"ERROR: VM {name} has an unsupported device type; "
                    "refusing cleanup"
                )

            source = disk.find("source")
            if source is None:
                raise SystemExit(
                    f"ERROR: VM {name} has a disk without a source"
                )

            disk_path = source.get("file")
            if not disk_path:
                raise SystemExit(
                    f"ERROR: VM {name} has a non-file or unsupported disk "
                    "source; refusing cleanup"
                )

            real_path = os.path.realpath(disk_path)

            try:
                inside = os.path.commonpath(
                    [expected_dir, real_path]
                ) == expected_dir
            except ValueError:
                inside = False

            if not inside:
                raise SystemExit(
                    f"ERROR: VM {name} references storage outside its "
                    f"instance directory: {disk_path}"
                )

            disk_files.append(real_path)

        if not disk_files:
            raise SystemExit(
                f"ERROR: VM {name} has no verified managed disk; "
                "refusing cleanup"
            )

        print(f"Removing managed VM: {name}")

        if domain.isActive():
            domain.destroy()

        if domain.isPersistent():
            domain.undefine()

    print("PASS: All managed VM domains removed")
finally:
    conn.close()
PY

echo
echo "===== REMOVE APPLICATION STORAGE ====="
if [[ -L "$VM_STORAGE_DIR" ]]; then
    echo "ERROR: VM storage path is a symlink; refusing removal" >&2
    exit 1
fi

if [[ -d "$VM_STORAGE_DIR" ]]; then
    rm -rf --one-file-system -- "$VM_STORAGE_DIR"
fi

echo
echo "===== REMOVE FIREWALL RULES ====="
if command -v firewall-cmd >/dev/null 2>&1 &&
   systemctl is-active --quiet firewalld; then

    interface="$(
        ip route show default |
        awk 'NR == 1 {
            for (i = 1; i <= NF; i++) {
                if ($i == "dev") {
                    print $(i + 1)
                    exit
                }
            }
        }'
    )"

    zone=""
    if [[ -n "$interface" ]]; then
        zone="$(firewall-cmd --get-zone-of-interface="$interface" 2>/dev/null || true)"
    fi
    if [[ -z "$zone" || "$zone" == "no zone" ]]; then
        zone="$(firewall-cmd --get-default-zone)"
    fi

    for network in "10.0.0.0/8" "172.16.0.0/12" "192.168.0.0/16"; do
        rule="rule family=\"ipv4\" source address=\"$network\" port port=\"5000\" protocol=\"tcp\" accept"

        if firewall-cmd --permanent --zone="$zone" \
            --query-rich-rule="$rule" >/dev/null 2>&1; then
            firewall-cmd --permanent --zone="$zone" \
                --remove-rich-rule="$rule"
            echo "Removed dashboard rule for $network from zone $zone"
        fi
    done

    firewall-cmd --reload
else
    echo "firewalld is not active; no firewall rules changed"
fi

echo
echo "===== REMOVE SELINUX APPLICATION RULE ====="
if command -v semanage >/dev/null 2>&1; then
    if semanage fcontext -l -C 2>/dev/null |
        awk '$1 == "/opt/disposable-vm(/.*)?" { found=1 } END { exit !found }'; then
        semanage fcontext -d '/opt/disposable-vm(/.*)?'
        echo "Removed application SELinux file-context rule"
    else
        echo "No custom application SELinux rule found"
    fi
fi

echo
echo "===== REMOVE SYSTEMD UNITS ====="
rm -f \
    /etc/systemd/system/disposable-vm-dashboard.service \
    /etc/systemd/system/disposable-vm-expiry.service \
    /etc/systemd/system/disposable-vm-expiry.timer

systemctl daemon-reload
systemctl reset-failed \
    disposable-vm-dashboard.service \
    disposable-vm-expiry.service \
    disposable-vm-expiry.timer 2>/dev/null || true

echo
echo "===== REMOVE HELPER AND SUDOERS RULE ====="
rm -f /usr/local/sbin/disposable-vm-helper
rm -f /etc/sudoers.d/disposable-vm-helper

echo
echo "===== REMOVE APPLICATION INSTALLATION ====="
if [[ -L "$INSTALL_DIR" ]]; then
    echo "ERROR: Installation path is a symlink; refusing removal" >&2
    exit 1
fi

if [[ -d "$INSTALL_DIR" ]]; then
    rm -rf --one-file-system -- "$INSTALL_DIR"
fi

echo
echo "===== REMOVE SERVICE ACCOUNT ====="
if id "$SERVICE_USER" >/dev/null 2>&1; then
    userdel "$SERVICE_USER"
fi

if getent group "$SERVICE_GROUP" >/dev/null 2>&1; then
    groupdel "$SERVICE_GROUP"
fi

echo
echo "===== VERIFY CACHE PRESERVED ====="
if [[ -d "$CACHE_DIR" ]]; then
    ls -lh "$CACHE_DIR"
    echo "PASS: Ubuntu image cache preserved"
else
    echo "WARNING: Cache directory was not found"
fi

echo
echo "===== DESTROY COMPLETED ====="
echo "Application removed."
echo "Git repository and Ubuntu cache were not touched."
