#!/usr/bin/env bash

set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd -- "$SCRIPT_DIR/.." && pwd)"

APP_NAME="Disposable VM Dashboard"
INSTALL_DIR="/opt/disposable-vm"
VM_STORAGE_DIR="/var/lib/libvirt/images/disposable-vm"

log() {
    printf '\n[INFO] %s\n' "$1"
}

warn() {
    printf '\n[WARN] %s\n' "$1"
}

fail() {
    printf '\n[ERROR] %s\n' "$1" >&2
    exit 1
}

require_command() {
    command -v "$1" >/dev/null 2>&1 ||
        fail "Required command not found: $1"
}

preflight() {
    log "Starting ${APP_NAME} installation preflight"

    [[ "$EUID" -eq 0 ]] ||
        fail "Run this installer as root: sudo ./scripts/install.sh"

    [[ -r /etc/os-release ]] ||
        fail "Cannot identify the operating system"

    source /etc/os-release

    [[ "${ID:-}" == "rhel" ]] ||
        fail "This installer currently supports RHEL 10 only"

    [[ "${VERSION_ID:-}" == 10* ]] ||
        fail "Unsupported RHEL version: ${VERSION_ID:-unknown}"

    [[ "$(uname -m)" == "x86_64" ]] ||
        fail "Only x86_64 hosts are currently supported"

    for command in \
        dnf systemctl getent id groupadd useradd \
        install chmod chown awk grep sed python3
    do
        require_command "$command"
    done

    [[ -c /dev/kvm ]] ||
        fail "/dev/kvm is missing. Enable hardware virtualization."

    total_memory_kb="$(awk '/MemTotal/ {print $2}' /proc/meminfo)"
    total_memory_gb=$((total_memory_kb / 1024 / 1024))

    (( total_memory_gb >= 4 )) ||
        fail "At least 4 GiB RAM is required. Detected: ${total_memory_gb} GiB"

    [[ -d "$PROJECT_DIR" ]] ||
        fail "Release project directory is missing"

    # Protect existing deployment paths, including dangling symlinks.
    for target in \
        "$INSTALL_DIR" \
        "$VM_STORAGE_DIR" \
        /usr/local/sbin/disposable-vm-helper \
        /etc/sudoers.d/disposable-vm-helper
    do
        [[ ! -e "$target" && ! -L "$target" ]] ||
            fail "Existing installation path detected: $target"
    done

    # Protect an existing service account or group.
    if getent passwd disposable-web >/dev/null; then
        fail "User disposable-web already exists. Remove the previous installation first."
    fi

    if getent group disposable-web >/dev/null; then
        fail "Group disposable-web already exists. Remove the previous installation first."
    fi

    # Protect existing systemd units, including symlinks.
    for unit in \
        disposable-vm-dashboard.service \
        disposable-vm-expiry.service \
        disposable-vm-expiry.timer
    do
        unit_path="/etc/systemd/system/$unit"

        [[ ! -e "$unit_path" && ! -L "$unit_path" ]] ||
            fail "An existing systemd unit was found: $unit_path"
    done

    # Refuse to continue if an earlier interrupted installation
    # left unpublished staging directories behind.
    if compgen -G "/opt/.disposable-vm-install.*" >/dev/null; then
        fail "Stale application staging directory detected under /opt"
    fi

    if compgen -G "/var/lib/libvirt/images/.disposable-vm.*" >/dev/null; then
        fail "Stale VM storage staging directory detected under libvirt images"
    fi

    # Required release files.
    required_files=(
        "run.py"
        "requirements.txt"
        "config.py.example"
        "app/__init__.py"
        "app/admin.py"
        "app/auth.py"
        "app/database.py"
        "app/expiry_worker.py"
        "app/host_stats.py"
        "app/routes.py"
        "app/terminal.py"
        "app/vm_manager.py"
        "app/vm_service.py"
        "app/templates/admin.html"
        "app/templates/index.html"
        "app/templates/login.html"
        "app/templates/terminal.html"
        "app/static/vendor/xterm/xterm.js"
        "app/static/vendor/xterm/xterm.css"
        "app/static/vendor/xterm-fit/addon-fit.js"
        "scripts/install.sh"
        "scripts/disposable-vm-helper"
        "sudoers/disposable-vm"
        "systemd/disposable-vm-dashboard.service"
        "systemd/disposable-vm-expiry.service"
        "systemd/disposable-vm-expiry.timer"
    )

    for file in "${required_files[@]}"; do
        [[ -f "$PROJECT_DIR/$file" && ! -L "$PROJECT_DIR/$file" ]] ||
            fail "Required release file is missing or is a symlink: $file"
    done

    required_directories=(
        "app"
        "app/templates"
        "app/static"
        "scripts"
        "sudoers"
        "systemd"
    )

    for directory in "${required_directories[@]}"; do
        [[ -d "$PROJECT_DIR/$directory" && ! -L "$PROJECT_DIR/$directory" ]] ||
            fail "Required release directory is missing or is a symlink: $directory"
    done

    log "Preflight checks passed"

    printf 'Operating system : %s %s\n' "$PRETTY_NAME" "$VERSION_ID"
    printf 'Architecture     : %s\n' "$(uname -m)"
    printf 'Memory           : %s GiB\n' "$total_memory_gb"
    printf 'KVM device       : available\n'
    printf 'Release directory: %s\n' "$PROJECT_DIR"
    printf 'Install directory: %s (not present)\n' "$INSTALL_DIR"

}

install_dependencies() {
    log "Installing required RHEL packages"

    dnf install -y \
        qemu-kvm \
        libvirt \
        libvirt-client \
        virt-install \
        python3 \
        python3-pip \
        python3-libvirt \
        firewalld \
        iproute \
        policycoreutils \
        policycoreutils-python-utils \
        openssh-clients \
        curl \
        openssl \
        sudo \
        git

    log "Required RHEL packages installed"
}

verify_dependencies() {
    log "Verifying required commands"

    for command in \
        systemctl getent id groupadd useradd \
        install chmod chown visudo firewall-cmd \
        ip systemd-analyze restorecon semanage mktemp \
        virsh virt-install qemu-img curl openssl \
        ssh-keygen python3 sha256sum awk grep sed
    do
        require_command "$command"
    done

    /usr/bin/python3 -m pip --version >/dev/null ||
        fail "Python pip module is not available"

    /usr/bin/python3 -m venv --help >/dev/null ||
        fail "Python venv module is not available"

    log "All required commands and Python modules are available"
}

configure_libvirt_network() (
    log "Checking libvirt default network"

    if ! virsh -c qemu:///system net-info default >/dev/null 2>&1; then
        log "Checking for an IPv4 route conflict with 192.168.122.0/24"

        ip -j -4 route show table all |
            /usr/bin/python3 -c '
import ipaddress
import json
import sys

target = ipaddress.ip_network("192.168.122.0/24")
routes = json.load(sys.stdin)

for route in routes:
    destination = route.get("dst", "default")

    if destination in ("default", "0.0.0.0/0"):
        continue

    try:
        network = ipaddress.ip_network(destination, strict=False)
    except ValueError:
        print(
            f"Could not safely parse IPv4 route destination: {destination}",
            file=sys.stderr
        )
        raise SystemExit(1)

    if network.overlaps(target):
        print(
            f"Conflicting IPv4 route detected: {destination}",
            file=sys.stderr
        )
        raise SystemExit(1)
' || fail "The libvirt subnet 192.168.122.0/24 overlaps an existing IPv4 route"

        log "Creating the default NAT network"

        network_xml_file="$(mktemp /run/disposable-vm-default-network.XXXXXX)"
        trap 'rm -f -- "$network_xml_file"' EXIT

        cat > "$network_xml_file" <<'XML'
<network>
  <name>default</name>
  <forward mode='nat'/>
  <bridge name='virbr0' stp='on' delay='0'/>
  <ip address='192.168.122.1' netmask='255.255.255.0'>
    <dhcp>
      <range start='192.168.122.2' end='192.168.122.254'/>
    </dhcp>
  </ip>
</network>
XML

        virsh -c qemu:///system net-define "$network_xml_file" ||
            fail "Could not define the default libvirt network"
    fi

    network_xml="$(virsh -c qemu:///system net-dumpxml default)"

    if ! /usr/bin/python3 -c '
import sys
import xml.etree.ElementTree as ET

root = ET.fromstring(sys.stdin.read())

name = root.findtext("name")
forward = root.find("forward")
bridge = root.find("bridge")
ip = root.find("ip")
dhcp = ip.find("dhcp") if ip is not None else None
dhcp_range = dhcp.find("range") if dhcp is not None else None

valid = (
    name == "default"
    and forward is not None
    and forward.get("mode") == "nat"
    and bridge is not None
    and bridge.get("name") == "virbr0"
    and ip is not None
    and ip.get("address") == "192.168.122.1"
    and ip.get("netmask") == "255.255.255.0"
    and dhcp_range is not None
    and dhcp_range.get("start") == "192.168.122.2"
    and dhcp_range.get("end") == "192.168.122.254"
)

if not valid:
    raise SystemExit("Default network configuration does not match requirements")
' <<< "$network_xml"; then
        fail "The default libvirt network configuration is incompatible"
    fi

    if ! virsh -c qemu:///system net-start default; then
        network_info="$(virsh -c qemu:///system net-info default)" ||
            fail "Could not inspect the default libvirt network"

        if ! grep -Eq '^Active:[[:space:]]+yes$' <<< "$network_info"; then
            fail "Could not start the default libvirt network"
        fi

        log "Default libvirt network is already active"
    fi

    virsh -c qemu:///system net-autostart default ||
        fail "Could not enable default libvirt network autostart"

    log "Default libvirt network is ready"
)

configure_libvirt() {
    log "Enabling modular libvirt sockets"

    systemctl enable --now \
        virtqemud.socket \
        virtnetworkd.socket \
        virtlogd.socket

    log "Verifying system libvirt connection"

    virsh -c qemu:///system list --all

    log "Modular libvirt is available"
}

check_existing_managed_domains() {
    log "Checking for existing disposable VMs"

    require_command virsh

    existing_managed_domains="$(
        virsh -c qemu:///system list --all --name |
        awk 'NF && /^disposable-/'
    )"

    if [[ -n "$existing_managed_domains" ]]; then
        printf '%s\n' "$existing_managed_domains" >&2
        fail "Existing disposable VMs detected. Refusing to continue."
    fi

    log "No existing disposable VMs detected"
}



prepare_vm_storage() (
    log "Preparing disposable VM storage"

    [[ ! -e "$VM_STORAGE_DIR" ]] ||
        fail "$VM_STORAGE_DIR already exists. Refusing to modify existing storage."

    [[ -d /var/lib/libvirt/images ]] ||
        fail "Libvirt image directory does not exist"

    getent group qemu >/dev/null ||
        fail "The qemu group does not exist"

    download_dir="$(mktemp -d /var/tmp/disposable-vm-download.XXXXXX)"
    staging_dir=""

    cleanup_storage_staging() {
        rm -rf -- "$download_dir"

        if [[ -n "$staging_dir" && -d "$staging_dir" ]]; then
            rm -rf -- "$staging_dir"
        fi
    }

    trap cleanup_storage_staging EXIT

    image_url="https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img"
    sums_url="https://cloud-images.ubuntu.com/noble/current/SHA256SUMS"

    cache_dir="/var/cache/disposable-vm"
    cache_image="$cache_dir/ubuntu-24.04-server-cloudimg-amd64.img"
    cache_checksum="$cache_dir/ubuntu-24.04-server-cloudimg-amd64.sha256"
    sums_file="$download_dir/SHA256SUMS"

    install -d -o root -g root -m 0755 "$cache_dir"

    if [[ -s "$cache_image" && -s "$cache_checksum" ]]; then
        log "Reusing cached Ubuntu 24.04 cloud image"
        image_file="$cache_image"
        expected_checksum="$(<"$cache_checksum")"
    else
        log "Ubuntu image cache not found; downloading Ubuntu 24.04 cloud image"

        image_file="$download_dir/noble-server-cloudimg-amd64.img"

        curl --fail --location --silent --show-error \
            --retry 3 --retry-delay 2 --connect-timeout 20 \
            --output "$image_file" "$image_url" ||
            fail "Ubuntu image download failed"

        [[ -s "$image_file" ]] ||
            fail "Downloaded Ubuntu image is empty"

        log "Downloading Ubuntu image checksums"

        curl --fail --location --silent --show-error \
            --retry 3 --retry-delay 2 --connect-timeout 20 \
            --output "$sums_file" "$sums_url" ||
            fail "Ubuntu checksum download failed"

        log "Finding expected SHA-256 checksum"

        expected_checksum="$(
            awk '
                {
                    filename = $2
                    sub(/^\*/, "", filename)

                    if (filename == "noble-server-cloudimg-amd64.img") {
                        print $1
                        found++
                    }
                }
                END {
                    if (found != 1) {
                        exit 1
                    }
                }
            ' "$sums_file"
        )" || fail "Could not find exactly one Ubuntu image checksum"
    fi

    [[ "$expected_checksum" =~ ^[[:xdigit:]]{64}$ ]] ||
        fail "Ubuntu image checksum is missing or invalid"

    log "Verifying Ubuntu image SHA-256"

    printf '%s  %s\n' "$expected_checksum" "$image_file" |
        sha256sum --check --status ||
        fail "Ubuntu image checksum verification failed"

    if [[ "$image_file" != "$cache_image" ]]; then
        log "Saving verified Ubuntu image in permanent cache"

        install -o root -g root -m 0644 "$image_file" "$cache_image"
        printf '%s\n' "$expected_checksum" > "$download_dir/image.sha256"
        install -o root -g root -m 0644 \
            "$download_dir/image.sha256" "$cache_checksum"

        image_file="$cache_image"
    fi

    log "Verifying QCOW2 image format"

    qemu-img info --output=json "$image_file" |
        /usr/bin/python3 -c '
import json
import sys

info = json.load(sys.stdin)

if info.get("format") != "qcow2":
    raise SystemExit("Downloaded Ubuntu image is not QCOW2")

print("PASS: QCOW2 image format")
' || fail "Ubuntu image format verification failed"

    log "Checking Ubuntu image integrity"

    qemu-img check "$image_file" ||
        fail "Ubuntu image integrity check failed"

    [[ ! -e "$VM_STORAGE_DIR" ]] ||
        fail "VM storage appeared during installation. Refusing to overwrite it."

    log "Creating temporary VM storage staging directory"

    staging_dir="$(mktemp -d /var/lib/libvirt/images/.disposable-vm.XXXXXX)"

    install -d -o root -g qemu -m 0750 "$staging_dir/instances"

    log "Moving verified golden image into staging directory"

    install -o qemu -g qemu -m 0640 \
        "$image_file" "$staging_dir/ubuntu-base.qcow2"

    log "Verifying staged golden image"

    qemu-img check "$staging_dir/ubuntu-base.qcow2" ||
        fail "Staged golden image integrity check failed"

    chown root:qemu "$staging_dir"
    chmod 0750 "$staging_dir"

    [[ ! -e "$VM_STORAGE_DIR" ]] ||
        fail "Final VM storage path already exists. Refusing to overwrite it."

    log "Publishing verified VM storage directory"

    mv -T -- "$staging_dir" "$VM_STORAGE_DIR"
    staging_dir=""

    log "Golden image installed successfully"
    log "VM storage permissions configured successfully"
)

deploy_application() (
    log "Deploying dashboard application"

    [[ ! -e "$INSTALL_DIR" ]] ||
        fail "Installation directory already exists: $INSTALL_DIR"

    staging_dir="$(mktemp -d /opt/.disposable-vm-install.XXXXXX)"

    cleanup_application_staging() {
        if [[ -n "${staging_dir:-}" && -d "$staging_dir" ]]; then
            rm -rf -- "$staging_dir"
        fi
    }

    trap cleanup_application_staging EXIT

    cp -a \
        "$PROJECT_DIR/app" \
        "$PROJECT_DIR/run.py" \
        "$PROJECT_DIR/requirements.txt" \
        "$PROJECT_DIR/config.py.example" \
        "$staging_dir/"

    mv "$staging_dir/config.py.example" "$staging_dir/config.py"

    install -d -o root -g disposable-web -m 0770 \
        "$staging_dir/database"

    install -d -o root -g disposable-web -m 0750 \
        "$staging_dir/keys"

    chown -R root:disposable-web "$staging_dir/app"

    chown root:root \
        "$staging_dir/run.py" \
        "$staging_dir/requirements.txt" \
        "$staging_dir/config.py"

    chmod -R go-w "$staging_dir/app"

    chmod 0644 \
        "$staging_dir/run.py" \
        "$staging_dir/requirements.txt"

    chown root:disposable-web "$staging_dir/config.py"
    chmod 0640 "$staging_dir/config.py"

    chown root:disposable-web "$staging_dir"
    chmod 0750 "$staging_dir"

    [[ ! -e "$INSTALL_DIR" ]] ||
        fail "Installation directory appeared during deployment"

    mv -T -- "$staging_dir" "$INSTALL_DIR"
    staging_dir=""

    log "Dashboard application deployed successfully"
)

configure_firewall() {
    log "Configuring private-network dashboard access"

    systemctl enable --now firewalld ||
        fail "Could not enable firewalld"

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
    )" || fail "Could not inspect the default network route"

    [[ -n "$interface" ]] ||
        fail "Could not detect the default network interface"

    zone="$(firewall-cmd --get-zone-of-interface="$interface" 2>/dev/null || true)"

    if [[ -z "$zone" || "$zone" == "no zone" ]]; then
        zone="$(firewall-cmd --get-default-zone)" ||
            fail "Could not determine the default firewalld zone"
    fi

    [[ -n "$zone" ]] ||
        fail "Could not determine firewalld zone"

    case "$zone" in
        libvirt|libvirt-routed|trusted)
            fail "Refusing to add dashboard access rules to protected zone: $zone"
            ;;
    esac

    log "Network interface: $interface"
    log "Firewalld zone: $zone"

    private_networks=(
        "10.0.0.0/8"
        "172.16.0.0/12"
        "192.168.0.0/16"
    )

    added_rules=()

    rollback_firewall_rules() {
        local rollback_failed=0
        local rule

        for rule in "${added_rules[@]}"; do
            if ! firewall-cmd --permanent \
                --zone="$zone" \
                --remove-rich-rule="$rule" >/dev/null
            then
                rollback_failed=1
            fi
        done

        if (( rollback_failed == 0 )); then
            firewall-cmd --reload >/dev/null || rollback_failed=1
        fi

        if (( rollback_failed != 0 )); then
            warn "Firewall rollback was incomplete. Inspect zone $zone manually."
        else
            warn "Firewall rules added by this run were rolled back."
        fi
    }

    firewall_error() {
        local message="$1"
        rollback_firewall_rules
        fail "$message"
    }

    for network in "${private_networks[@]}"; do
        firewall_rule="rule family=\"ipv4\" source address=\"$network\" port port=\"5000\" protocol=\"tcp\" accept"

        if firewall-cmd --permanent \
            --zone="$zone" \
            --query-rich-rule="$firewall_rule" >/dev/null 2>&1
        then
            log "Firewall rule already exists for $network"
        else
            if ! firewall-cmd --permanent \
                --zone="$zone" \
                --add-rich-rule="$firewall_rule" >/dev/null
            then
                firewall_error "Could not add firewall rule for $network"
            fi

            added_rules+=("$firewall_rule")
            log "Added firewall rule for $network"
        fi
    done

    if ! firewall-cmd --reload; then
        firewall_error "Could not reload firewalld"
    fi

    for network in "${private_networks[@]}"; do
        firewall_rule="rule family=\"ipv4\" source address=\"$network\" port port=\"5000\" protocol=\"tcp\" accept"

        if ! firewall-cmd --zone="$zone" \
            --query-rich-rule="$firewall_rule" >/dev/null
        then
            firewall_error "Firewall rule verification failed for $network"
        fi

        log "Verified firewall rule for $network"
    done

    log "Dashboard TCP port 5000 is allowed from private IPv4 networks in zone $zone"
}

configure_selinux_contexts() {
    log "Configuring persistent SELinux application context"

    existing_rule="$(
        semanage fcontext -l -C |
        awk -v path="$INSTALL_DIR(/.*)?" '$1 == path { print; found=1 } END { if (!found) exit 1 }' ||
        true
    )"

    if [[ -n "$existing_rule" ]]; then
        if ! grep -q 'object_r:usr_t:' <<< "$existing_rule"; then
            fail "An incompatible SELinux file-context rule already references $INSTALL_DIR"
        fi

        log "Existing compatible application SELinux rule found; reusing it"
    else
        semanage fcontext -a -t usr_t "$INSTALL_DIR(/.*)?" ||
            fail "Could not add application SELinux file-context rule"
    fi

    restorecon -RF "$INSTALL_DIR" "$VM_STORAGE_DIR" ||
        fail "Could not restore application and VM storage SELinux contexts"

    log "SELinux application and VM storage contexts configured"
}

install_systemd_units() {
    log "Validating systemd service units"

    source_systemd="$PROJECT_DIR/systemd"

    units=(
        disposable-vm-dashboard.service
        disposable-vm-expiry.service
        disposable-vm-expiry.timer
    )

    source_paths=()

    for unit in "${units[@]}"; do
        source_unit="$source_systemd/$unit"

        [[ -f "$source_unit" && ! -L "$source_unit" ]] ||
            fail "Systemd unit file is missing or is a symlink: $unit"

        source_paths+=("$source_unit")
    done

    # Validate actual source files before installing them.
    systemd-analyze verify "${source_paths[@]}" ||
        fail "Systemd source unit validation failed"

    log "Systemd source files passed validation"

    for unit in "${units[@]}"; do
        install -o root -g root -m 0644 \
            "$source_systemd/$unit" "/etc/systemd/system/$unit" ||
            fail "Could not install systemd unit: $unit"
    done

    systemctl daemon-reload ||
        fail "Could not reload systemd configuration"

    systemd-analyze verify \
        /etc/systemd/system/disposable-vm-dashboard.service \
        /etc/systemd/system/disposable-vm-expiry.service \
        /etc/systemd/system/disposable-vm-expiry.timer ||
        fail "Installed systemd unit validation failed"

    log "Systemd units installed and validated"
}

install_sudoers_rule() {
    log "Validating restricted sudoers rule"

    source_sudoers="$PROJECT_DIR/sudoers/disposable-vm"
    target_sudoers="/etc/sudoers.d/disposable-vm-helper"

    [[ -f "$source_sudoers" && ! -L "$source_sudoers" ]] ||
        fail "Sudoers source file is missing or is a symlink"

    temporary_sudoers="$(mktemp /run/disposable-vm-sudoers.XXXXXX)" ||
        fail "Could not create temporary sudoers file"

    if ! install -o root -g root -m 0440 \
        "$source_sudoers" "$temporary_sudoers"
    then
        rm -f "$temporary_sudoers"
        fail "Could not prepare temporary sudoers file"
    fi

    if ! visudo -cf "$temporary_sudoers"; then
        rm -f "$temporary_sudoers"
        fail "Sudoers source validation failed"
    fi

    rm -f "$temporary_sudoers"

    [[ ! -e "$target_sudoers" && ! -L "$target_sudoers" ]] ||
        fail "Sudoers target already exists: $target_sudoers"

    install -o root -g root -m 0440 \
        "$source_sudoers" "$target_sudoers" ||
        fail "Could not install sudoers rule"

    if ! visudo -c; then
        rm -f "$target_sudoers"
        fail "Full sudoers configuration validation failed; new rule was removed"
    fi

    log "Restricted sudoers rule installed and validated"
}

install_vm_helper() {
    log "Validating privileged VM helper"

    source_helper="$SCRIPT_DIR/disposable-vm-helper"
    target_helper="/usr/local/sbin/disposable-vm-helper"

    [[ -f "$source_helper" && ! -L "$source_helper" ]] ||
        fail "VM helper source file is missing or is a symlink"

    /usr/bin/python3 - "$source_helper" <<'PYTHON'
import ast
import pathlib
import sys

helper_path = pathlib.Path(sys.argv[1])
ast.parse(helper_path.read_text(), filename=str(helper_path))
print("PASS: VM helper Python syntax")
PYTHON

    [[ ! -e "$target_helper" && ! -L "$target_helper" ]] ||
        fail "VM helper target already exists: $target_helper"

    install -o root -g root -m 0750 \
        "$source_helper" "$target_helper" ||
        fail "Could not install VM helper"

    log "VM helper installed successfully"
}

initialize_database() {
    log "Initializing application database"

    [[ -d "$INSTALL_DIR/database" ]] ||
        fail "Database directory does not exist"

    chown root:disposable-web "$INSTALL_DIR/database"
    chmod 0770 "$INSTALL_DIR/database"

    (
        cd "$INSTALL_DIR" ||
            fail "Could not enter deployed application directory"

        PYTHONPATH="$INSTALL_DIR" \
            "$INSTALL_DIR/.venv/bin/python" - <<'PYTHON'
from app.database import DB_PATH, init_db, get_db

init_db()

with get_db() as conn:
    tables = {
        row["name"]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }

required = {"virtual_machines", "audit_logs", "users"}

if not required.issubset(tables):
    raise SystemExit("Database schema verification failed")

print("PASS: Database initialized")
print("PASS: Required database tables exist")
print(f"Database path: {DB_PATH}")
PYTHON
    )

    [[ -f "$INSTALL_DIR/database/disposable-vms.db" ]] ||
        fail "Database file was not created"

    chown root:disposable-web "$INSTALL_DIR/database/disposable-vms.db"
    chmod 0660 "$INSTALL_DIR/database/disposable-vms.db"

    log "Database initialization completed"
}

create_dashboard_credentials() (
    log "Configuring dashboard administrator credentials"

    admin_username=""
    admin_password=""
    admin_password_confirm=""

    trap 'unset admin_password admin_password_confirm' EXIT

    read -r -p "Dashboard administrator username: " admin_username

    [[ "$admin_username" =~ ^[a-zA-Z0-9_.-]{3,32}$ ]] ||
        fail "Username must be 3-32 characters: letters, numbers, dot, underscore or hyphen"

    read -r -s -p "Dashboard administrator password: " admin_password
    printf '\n'

    read -r -s -p "Confirm administrator password: " admin_password_confirm
    printf '\n'

    [[ ${#admin_password} -ge 12 ]] ||
        fail "Administrator password must contain at least 12 characters"

    [[ "$admin_password" == "$admin_password_confirm" ]] ||
        fail "Administrator passwords do not match"

    printf '%s' "$admin_password" |
        INSTALL_DIR="$INSTALL_DIR" \
        ADMIN_USERNAME="$admin_username" \
        "$INSTALL_DIR/.venv/bin/python" -c '
import os
import secrets
import sys
from pathlib import Path
from werkzeug.security import generate_password_hash

install_dir = Path(os.environ["INSTALL_DIR"])
username = os.environ["ADMIN_USERNAME"]
password = sys.stdin.read()

if not password:
    raise SystemExit("Password input was empty")

secret_key = secrets.token_hex(32)
password_hash = generate_password_hash(password)

env_path = install_dir / ".env"

content = (
    f"SECRET_KEY={secret_key}\n"
    f"ADMIN_USERNAME={username}\n"
    f"ADMIN_PASSWORD_HASH={password_hash}\n"
)

fd = os.open(env_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)

with os.fdopen(fd, "w") as env_file:
    env_file.write(content)

import grp

service_gid = grp.getgrnam("disposable-web").gr_gid

os.chown(env_path, 0, service_gid)
os.chmod(env_path, 0o640)

print("PASS: Dashboard credentials created")
'

    log "Dashboard credentials configured"
)

install_python_environment() {
    log "Creating Python virtual environment"

    [[ -x /usr/bin/python3 ]] ||
        fail "System Python is not installed"

    [[ -f "$INSTALL_DIR/requirements.txt" ]] ||
        fail "Application requirements file is missing"

    /usr/bin/python3 -m venv \
        --system-site-packages \
        "$INSTALL_DIR/.venv"

    "$INSTALL_DIR/.venv/bin/python" -m pip install \
        --disable-pip-version-check \
        --no-cache-dir \
        -r "$INSTALL_DIR/requirements.txt"

    log "Verifying Python dependencies"

    PYTHONPATH="$INSTALL_DIR" \
        "$INSTALL_DIR/.venv/bin/python" - <<'PYTHON'
from importlib.metadata import version

import flask
import flask_wtf
import flask_sock
import gunicorn
import libvirt

required_packages = {
    "Flask": "flask",
    "Flask-WTF": "flask-wtf",
    "Flask-Sock": "flask-sock",
    "Gunicorn": "gunicorn",
    "simple-websocket": "simple-websocket",
}

for display_name, package_name in required_packages.items():
    print(f"PASS: {display_name} {version(package_name)}")

print("PASS: Python libvirt bindings", libvirt.getVersion())
PYTHON

    log "Python environment installed successfully"
}

create_service_account() {
    log "Creating dashboard service account"

    if getent passwd disposable-web >/dev/null; then
        fail "User disposable-web already exists. Refusing to reuse it."
    fi

    if getent group disposable-web >/dev/null; then
        fail "Group disposable-web already exists. Refusing to reuse it."
    fi

    useradd \
        --system \
        --user-group \
        --home-dir "$INSTALL_DIR" \
        --shell /sbin/nologin \
        disposable-web

    id disposable-web ||
        fail "Could not verify disposable-web account"

    log "Dashboard service account created"
}

generate_ssh_keys() (
    log "Generating SSH keys"

    getent group disposable-web >/dev/null ||
        fail "The disposable-web group does not exist"

    keys_dir="$INSTALL_DIR/keys"

    install -d -o root -g disposable-web -m 0750 "$keys_dir"
    install -d -o root -g disposable-web -m 0750 "$keys_dir/known_hosts"

    host_private="$keys_dir/host_ed25519"
    host_public="$keys_dir/host_ed25519.pub"
    terminal_private="$keys_dir/terminal_ed25519"
    terminal_public="$keys_dir/terminal_ed25519.pub"

    keys_complete=0

    cleanup_generated_keys() {
        if [[ "$keys_complete" -ne 1 ]]; then
            rm -f -- \
                "$host_private" \
                "$host_public" \
                "$terminal_private" \
                "$terminal_public"
        fi
    }

    trap cleanup_generated_keys EXIT

    for key_file in \
        "$host_private" \
        "$host_public" \
        "$terminal_private" \
        "$terminal_public"
    do
        [[ ! -e "$key_file" ]] ||
            fail "SSH key already exists: $key_file"
    done

    umask 077

    log "Generating host-to-guest key pair"

    ssh-keygen -q -t ed25519 -N "" \
        -C "disposable-vm-host" \
        -f "$host_private"

    log "Generating browser-terminal key pair"

    ssh-keygen -q -t ed25519 -N "" \
        -C "disposable-vm-terminal" \
        -f "$terminal_private"

    chown root:root "$host_private" "$host_public"
    chmod 0600 "$host_private"
    chmod 0644 "$host_public"

    chown root:disposable-web "$terminal_private"
    chown root:root "$terminal_public"
    chmod 0640 "$terminal_private"
    chmod 0644 "$terminal_public"

    keys_complete=1

    log "SSH key pairs generated successfully"
)

main() {
    preflight "$@"

    install_dependencies
    verify_dependencies

    create_service_account

    configure_libvirt
    configure_libvirt_network
    check_existing_managed_domains

    prepare_vm_storage
    deploy_application
    configure_selinux_contexts
    install_python_environment
    generate_ssh_keys

    create_dashboard_credentials
    initialize_database

    install_vm_helper
    install_sudoers_rule
    install_systemd_units

    configure_firewall

    log "Starting dashboard service"
    systemctl enable --now disposable-vm-dashboard.service ||
        fail "Could not enable and start dashboard service"

    log "Starting VM expiry timer"
    systemctl enable --now disposable-vm-expiry.timer ||
        fail "Could not enable and start expiry timer"

    systemctl is-active --quiet disposable-vm-dashboard.service ||
        fail "Dashboard service is not active"

    systemctl is-active --quiet disposable-vm-expiry.timer ||
        fail "VM expiry timer is not active"

    log "Waiting for dashboard HTTP health check"

    dashboard_ready=0

    for ((attempt = 1; attempt <= 30; attempt++)); do
        if curl --fail --silent --output /dev/null \
            http://127.0.0.1:5000/login
        then
            dashboard_ready=1
            break
        fi

        sleep 2
    done

    if (( dashboard_ready != 1 )); then
        systemctl --no-pager --full status disposable-vm-dashboard.service >&2 || true
        fail "Dashboard did not respond successfully on port 5000"
    fi

    log "Installation completed successfully"
    printf 'Expiry timer: active\n'

    # Print the real dashboard links for the current network.
    "$PROJECT_DIR/show-dashboard-url.sh" ||
        printf '\nDashboard URL: http://<host-lan-ip>:5000\n'
}

main "$@"
