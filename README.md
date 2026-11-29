# Disposable VM Dashboard

A self-service dashboard for creating temporary Ubuntu virtual machines using KVM/libvirt. Includes browser-based SSH terminal access and automatic VM expiry.

## Requirements

- RHEL 10, x86_64
- Hardware virtualization enabled and `/dev/kvm` available
- At least 4 GiB host RAM
- Internet access during installation for packages and the Ubuntu cloud image
- Network access from client devices to the host on TCP port 5000

## Installation

From the repository directory, run `sudo ./start.sh`.

The installer checks the host, installs dependencies, configures libvirt and VM storage, deploys the application, generates SSH keys, initializes the database, and prompts for dashboard credentials.

After successful installation, open `http://<host-lan-ip>:5000`.

The installer refuses to overwrite an existing deployment. It is not an upgrade script.

## Usage

1. Open the dashboard in a browser.
2. Sign in using the credentials created during installation.
3. Select VM resources and lifetime.
4. Create the VM and use its browser terminal.
5. Delete the VM manually or let it expire automatically.

Available VM settings:

| Setting | Options |
|---|---|
| Memory | 512 MB, 1024 MB, 1536 MB |
| vCPU | 1 or 2 |
| Disk | 5 GB or 10 GB |
| Lifetime | 30 minutes, 1 hour, 4 hours, 8 hours |

The expiry timer checks for expired VMs once per minute.

## Users and the admin panel

The administrator account (created during installation, stored in `.env`) can open **Admin Panel** from the dashboard at `http://<host-lan-ip>:5000/admin/`.

The admin panel shows:

- **Host capacity** for CPU, RAM and storage: how much is used by disposable VMs, how much is reserved for the host, and how much remains for new VMs.
- **Live host usage**: a CPU and RAM chart that refreshes every 10 seconds.
- **Users**: each user's running and total VMs, vCPU, RAM and disk usage. Add users, disable or enable them, reset passwords, or delete them.
- **All virtual machines**: every disposable VM, its owner, IP address, allocated and actual RAM, disk used and provisioned, and time left.

Ordinary users sign in on the same login page. They see, open terminals for and delete only their own VMs. Disabling a user signs them out immediately; their running VMs continue until they expire. A user with active VMs cannot be deleted.

### Host reserve

The host reserve is for planning only. It never blocks VM creation; the existing limit of 2 active VMs still applies. Defaults are 25% of each resource, with a minimum of 1 vCPU, 2048 MB RAM and 20 GB disk. To change them, add any of these lines to `/opt/disposable-vm/.env` and restart the dashboard:

```
HOST_RESERVED_VCPUS=1
HOST_RESERVED_MEMORY_MB=3072
HOST_RESERVED_DISK_GB=25
```

For RAM and storage, the host share is the reserve or what the host is actually using, whichever is larger, so "remaining" never shows more than is actually free.

## Network access

The dashboard listens on TCP port 5000. The installer adds firewalld rules for private IPv4 client networks. Router or hotspot client isolation may still prevent access.

## Service management

Check dashboard status: `sudo systemctl status disposable-vm-dashboard.service`

Check expiry timer: `sudo systemctl status disposable-vm-expiry.timer`

Follow dashboard logs: `sudo journalctl -u disposable-vm-dashboard.service -f`

View expiry logs: `sudo journalctl -u disposable-vm-expiry.service`

## Security

- Restrict repository and host access to trusted administrators.
- Never commit private keys, `.env` files, application secrets, databases, VM images, or personal credentials.
- This dashboard is intended for a trusted private network. Do not expose port 5000 directly to the public internet.
