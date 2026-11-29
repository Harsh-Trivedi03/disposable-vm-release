"""Regenerate docs/architecture-layers.svg (the layer-stack picture in the README).

    python3 docs/make-architecture-svg.py
"""
import html
import pathlib

W, LABEL, PAD, GAP, BH = 1400, 250, 20, 12, 92
BANDS = [
    ("👤 Clients", "Browsers", "#e0f2fe", "#0369a1", [
        ("Engineer's browser", "any device on the LAN → :5000"),
        ("Browser on the host", "→ :5000 dashboard · :7007 portal")]),
    ("🧩 IDP Portal", "Docker · Compose project", "#ede9fe", "#6d28d9", [
        ("Backstage frontend", "React · 127.0.0.1:7007"),
        ("Backstage backend", "Node.js 24 · non-root"),
        ("Catalog · Scaffolder", "sandbox sync · create / release"),
        ("SLO · TechDocs · Search", "probes · error budgets · mkdocs"),
        ("PostgreSQL 17", "idp-portal-postgres")]),
    ("⚙️ Sandbox VM service", "native · systemd", "#dcfce7", "#15803d", [
        ("IDP dashboard", "Flask + Gunicorn · :5000"),
        ("Integration API", "/api/integration · token"),
        ("Browser terminal", "WebSocket → PTY → ssh"),
        ("Expiry timer", "systemd · every minute"),
        ("VM helper", "root · one sudoers rule"),
        ("SQLite", "VMs · users · audit · SLIs")]),
    ("🧱 Virtualization", "KVM / libvirt", "#fef3c7", "#b45309", [
        ("libvirtd", "qemu:///system"),
        ("QEMU / KVM", "one process per VM"),
        ("virbr0 NAT network", "192.168.122.0/24 · dnsmasq"),
        ("qcow2 disks", "base image + per-VM overlay"),
        ("Image cache", "Ubuntu 24.04 cloud image")]),
    ("💻 Sandbox VMs", "guests", "#ffedd5", "#c2410c", [
        ("Ubuntu 24.04 VM", "cloud-init · sshd · 1-2 vCPU"),
        ("Ubuntu 24.04 VM", "cloud-init · sshd"),
        ("Ubuntu 24.04 VM", "cloud-init · sshd"),
        ("… one per request", "deleted automatically at expiry")]),
    ("🐧 Operating system", "RHEL 10", "#f1f5f9", "#475569", [
        ("Linux kernel", "+ KVM module /dev/kvm"),
        ("systemd", "services · timers"),
        ("Docker Engine", "containerd · docker0"),
        ("firewalld", "public · libvirt · docker"),
        ("SELinux", "enforcing")]),
    ("🔩 Hardware", "one physical host", "#e5e7eb", "#374151", [
        ("x86_64 CPU", "VT-x / AMD-V enabled"),
        ("RAM", "VMs + portal + OS"),
        ("SSD", "/var/lib/libvirt · /var/lib/docker")]),
]
NOTE = ("Read bottom-up: hardware → RHEL (KVM, systemd, Docker) → libvirt/QEMU → VMs. The native sandbox VM "
        "service controls libvirt; the containerised portal drives the service only through its token API.")

e = html.escape
parts, y = [], 80
for title, sub, fill, stroke, boxes in BANDS:
    parts.append(f'<rect x="{PAD}" y="{y}" width="{W-2*PAD}" height="{BH}" rx="12" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>')
    parts.append(f'<text x="{PAD+18}" y="{y+40}" font-size="18" font-weight="700" fill="{stroke}">{e(title)}</text>')
    parts.append(f'<text x="{PAD+18}" y="{y+64}" font-size="13" fill="#334155">{e(sub)}</text>')
    x0 = PAD + LABEL
    bw = (W - PAD - 14 - x0 - GAP * (len(boxes) - 1)) / len(boxes)
    for i, (head, detail) in enumerate(boxes):
        bx = x0 + i * (bw + GAP)
        cx = bx + bw / 2
        parts.append(f'<rect x="{bx:.1f}" y="{y+14}" width="{bw:.1f}" height="{BH-28}" rx="8" fill="#ffffff" stroke="{stroke}"/>')
        parts.append(f'<text x="{cx:.1f}" y="{y+42}" font-size="14" font-weight="600" text-anchor="middle" fill="#0f172a">{e(head)}</text>')
        parts.append(f'<text x="{cx:.1f}" y="{y+62}" font-size="11.5" text-anchor="middle" fill="#475569">{e(detail)}</text>')
    y += BH + 14
H = y + 50
svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
       f'font-family="Inter, Segoe UI, Helvetica, Arial, sans-serif">\n<rect width="{W}" height="{H}" fill="#ffffff"/>\n'
       f'<text x="{PAD}" y="46" font-size="26" font-weight="700" fill="#0f172a">Internal Developer Platform: layer stack on one RHEL 10 host</text>\n'
       + "\n".join(parts) +
       f'\n<text x="{PAD}" y="{H-22}" font-size="13" fill="#475569">{e(NOTE)}</text>\n</svg>\n')
out = pathlib.Path(__file__).with_name("architecture-layers.svg")
out.write_text(svg, encoding="utf-8")
print("wrote", out)
