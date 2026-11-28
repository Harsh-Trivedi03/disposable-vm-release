# Disposable VM Dashboard

A self-service dashboard for creating temporary Ubuntu virtual machines using KVM/libvirt. Includes browser-based SSH terminal access and automatic VM expiry.

## Requirements

- RHEL 10, x86_64
- Hardware virtualization enabled and `/dev/kvm` available
- At least 4 GiB host RAM
- Internet access during installation for packages and the Ubuntu cloud image
- Network access from client devices to the host on TCP port 5000

## Installation

From the repository directory, run `sudo ./scripts/install.sh`.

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
