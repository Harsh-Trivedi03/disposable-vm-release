import libvirt
import xml.etree.ElementTree as ET
import config

LIBVIRT_URI = config.LIBVIRT_URI
LIBVIRT_NETWORK = config.LIBVIRT_NETWORK
MANAGED_PREFIX = "disposable-"


def get_connection():
    conn = libvirt.openReadOnly(LIBVIRT_URI)
    if conn is None:
        raise RuntimeError("Could not connect to libvirt in read-only mode")
    return conn


def get_vm_ip(conn, domain):
    """Find the VM's IPv4 address from the libvirt DHCP lease."""
    try:
        root = ET.fromstring(domain.XMLDesc())
        mac = root.find("./devices/interface/mac").get("address")

        network = conn.networkLookupByName(LIBVIRT_NETWORK)
        leases = network.DHCPLeases(mac)

        for lease in leases:
            ip = lease.get("ipaddr", "")
            if ":" not in ip:
                return ip

    except (libvirt.libvirtError, AttributeError, TypeError):
        pass

    return None


def list_vms():
    conn = get_connection()

    try:
        results = []

        for domain in conn.listAllDomains():
            name = domain.name()

            # Only show VMs managed by this project.
            if not name.startswith(MANAGED_PREFIX):
                continue

            state, max_memory, memory, vcpus, cpu_time = domain.info()

            states = {
                libvirt.VIR_DOMAIN_RUNNING: "running",
                libvirt.VIR_DOMAIN_BLOCKED: "blocked",
                libvirt.VIR_DOMAIN_PAUSED: "paused",
                libvirt.VIR_DOMAIN_SHUTDOWN: "shutting down",
                libvirt.VIR_DOMAIN_SHUTOFF: "stopped",
                libvirt.VIR_DOMAIN_CRASHED: "crashed",
                libvirt.VIR_DOMAIN_PMSUSPENDED: "suspended",
            }

            results.append({
                "name": name,
                "state": states.get(state, "unknown"),
                "memory_mb": round(memory / 1024),
                "vcpus": vcpus,
                "ip": get_vm_ip(conn, domain),
            })

        return results

    finally:
        conn.close()
