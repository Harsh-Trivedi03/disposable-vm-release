"""Read-only host and VM resource statistics for the admin panel.

Nothing here changes the host: it reads /proc, statvfs and a
read-only libvirt connection. Failures degrade to missing values
instead of raising, so the admin panel can never break VM operations.
"""

import os
import time
import xml.etree.ElementTree as ET

import libvirt

import config
from app.vm_manager import get_connection, get_vm_ip, MANAGED_PREFIX


GIB = 1024 ** 3
MIB = 1024 ** 2

STORAGE_PATH = getattr(config, "VM_STORAGE_PATH", None) or os.environ.get(
    "VM_STORAGE_PATH", "/var/lib/libvirt/images"
)


def _env_number(name, default):
    value = getattr(config, name, None)
    if value is None:
        value = os.environ.get(name)
    if value in (None, ""):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if number >= 0 else default


# ----- host readings -----

def _read_cpu_times():
    with open("/proc/stat", encoding="ascii") as file:
        fields = file.readline().split()[1:]
    values = [int(v) for v in fields]
    idle = values[3] + (values[4] if len(values) > 4 else 0)
    return idle, sum(values)


def cpu_utilisation(sample_seconds=0.25):
    try:
        idle1, total1 = _read_cpu_times()
        time.sleep(sample_seconds)
        idle2, total2 = _read_cpu_times()
        delta_total = total2 - total1
        if delta_total <= 0:
            return None
        return round(100.0 * (1 - (idle2 - idle1) / delta_total), 1)
    except (OSError, ValueError, IndexError):
        return None


def read_meminfo():
    info = {}
    with open("/proc/meminfo", encoding="ascii") as file:
        for line in file:
            key, _, rest = line.partition(":")
            parts = rest.split()
            if parts:
                info[key] = int(parts[0]) * 1024
    return info


def host_reservations(cpu_count, mem_total, disk_total):
    """Resources reserved for the host OS (display only, never enforced).

    Defaults: 25% of each resource, at least 1 vCPU / 2 GiB RAM / 20 GiB disk.
    Override in /opt/disposable-vm/.env with HOST_RESERVED_VCPUS,
    HOST_RESERVED_MEMORY_MB and HOST_RESERVED_DISK_GB.
    """
    vcpus = _env_number("HOST_RESERVED_VCPUS", max(1, round(cpu_count * 0.25)))
    memory = _env_number(
        "HOST_RESERVED_MEMORY_MB", max(2048, mem_total * 0.25 / MIB)
    ) * MIB
    disk = _env_number(
        "HOST_RESERVED_DISK_GB", max(20, disk_total * 0.25 / GIB)
    ) * GIB
    return {
        "vcpus": min(vcpus, cpu_count),
        "memory": min(memory, mem_total),
        "disk": min(disk, disk_total),
    }


# ----- VM readings -----

STATES = {
    libvirt.VIR_DOMAIN_RUNNING: "running",
    libvirt.VIR_DOMAIN_BLOCKED: "blocked",
    libvirt.VIR_DOMAIN_PAUSED: "paused",
    libvirt.VIR_DOMAIN_SHUTDOWN: "shutting down",
    libvirt.VIR_DOMAIN_SHUTOFF: "stopped",
    libvirt.VIR_DOMAIN_CRASHED: "crashed",
    libvirt.VIR_DOMAIN_PMSUSPENDED: "suspended",
}


def _disk_usage(domain):
    """Return (provisioned_bytes, used_bytes) summed over the VM's data disks."""
    provisioned = used = 0
    known = False
    try:
        root = ET.fromstring(domain.XMLDesc())
    except (libvirt.libvirtError, ET.ParseError):
        return None, None

    for disk in root.findall("./devices/disk"):
        if disk.get("device") != "disk":
            continue
        target = disk.find("target")
        if target is None or not target.get("dev"):
            continue
        try:
            capacity, allocation, physical = domain.blockInfo(target.get("dev"))
        except libvirt.libvirtError:
            continue
        known = True
        provisioned += capacity
        used += allocation or physical

    return (provisioned, used) if known else (None, None)


def _memory_rss(domain):
    try:
        stats = domain.memoryStats()
    except libvirt.libvirtError:
        return None
    rss = stats.get("rss")
    return rss * 1024 if rss else None


def collect_vms():
    """Every disposable-* libvirt domain, running or not, with usage figures."""
    conn = get_connection()
    try:
        result = []
        for domain in conn.listAllDomains():
            name = domain.name()
            if not name.startswith(MANAGED_PREFIX):
                continue

            try:
                state, max_mem_kib, mem_kib, vcpus, _ = domain.info()
            except libvirt.libvirtError:
                continue

            active = bool(domain.isActive())
            provisioned, used = _disk_usage(domain)

            result.append({
                "name": name,
                "state": STATES.get(state, "unknown"),
                "active": active,
                "vcpus": vcpus,
                "memory_bytes": max_mem_kib * 1024,
                "memory_rss_bytes": _memory_rss(domain) if active else None,
                "disk_provisioned_bytes": provisioned,
                "disk_used_bytes": used,
                "ip": get_vm_ip(conn, domain) if active else None,
            })
        return result
    finally:
        conn.close()


# ----- one snapshot for the admin panel -----

def _segments(total, vm, host):
    remaining = total - vm - host
    return {
        "total": total,
        "vm": vm,
        "host": host,
        "remaining": max(0, remaining),
        "overcommitted": max(0, -remaining),
    }


def snapshot(vms):
    """Build the host summary. `vms` is the output of collect_vms()."""
    cpu_count = os.cpu_count() or 1
    meminfo = read_meminfo()
    mem_total = meminfo.get("MemTotal", 0)
    mem_available = meminfo.get("MemAvailable", meminfo.get("MemFree", 0))
    mem_used = max(0, mem_total - mem_available)

    fs = os.statvfs(STORAGE_PATH)
    disk_total = fs.f_blocks * fs.f_frsize
    disk_free = fs.f_bavail * fs.f_frsize
    disk_used = max(0, disk_total - disk_free)

    reserve = host_reservations(cpu_count, mem_total, disk_total)
    active = [vm for vm in vms if vm["active"]]

    # CPU: VMs claim their vCPUs; host keeps its reservation.
    vm_vcpus = sum(vm["vcpus"] for vm in active)
    cpu = _segments(cpu_count, vm_vcpus, reserve["vcpus"])
    cpu["live_percent"] = cpu_utilisation()
    cpu["reserved"] = reserve["vcpus"]

    # RAM: VMs claim their configured memory. The host share is its
    # reservation or what it is really using now, whichever is larger,
    # so "remaining" is never more than is actually free.
    vm_mem = sum(vm["memory_bytes"] for vm in active)
    vm_rss = sum(
        vm["memory_rss_bytes"] if vm["memory_rss_bytes"] is not None
        else vm["memory_bytes"]
        for vm in active
    )
    host_mem_in_use = max(0, mem_used - vm_rss)
    memory = _segments(
        mem_total, vm_mem, max(reserve["memory"], host_mem_in_use)
    )
    memory["reserved"] = reserve["memory"]
    memory["host_in_use"] = host_mem_in_use
    memory["live_percent"] = (
        round(100.0 * mem_used / mem_total, 1) if mem_total else None
    )

    # Disk: VM overlays occupy real space (stopped VMs too).
    vm_disk = sum(vm["disk_used_bytes"] or 0 for vm in vms)
    host_disk_in_use = max(0, disk_used - vm_disk)
    disk = _segments(
        disk_total, vm_disk, max(reserve["disk"], host_disk_in_use)
    )
    disk["reserved"] = reserve["disk"]
    disk["host_in_use"] = host_disk_in_use
    disk["vm_provisioned"] = sum(vm["disk_provisioned_bytes"] or 0 for vm in vms)
    disk["live_percent"] = (
        round(100.0 * disk_used / disk_total, 1) if disk_total else None
    )
    disk["path"] = STORAGE_PATH

    return {"cpu": cpu, "memory": memory, "disk": disk}
