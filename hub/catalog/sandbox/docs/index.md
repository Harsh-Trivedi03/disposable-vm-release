# Sandbox VM service

The Internal Developer Platform (IDP) gives every engineer a clean Ubuntu VM in about a minute, with no ticket and no waiting for the infra team. Every VM has a lifetime and is deleted automatically, so capacity is never lost to forgotten machines.

| Part | What it does |
|---|---|
| **IDP dashboard** (Flask, port 5000) | Create, open (browser terminal) and delete VMs; admin panel with per-user usage and host capacity |
| **VM helper** (root, narrow sudoers rule) | The only privileged part. Creates and deletes libvirt domains from a cached Ubuntu cloud image |
| **Expiry worker** (systemd timer, every minute) | Deletes VMs whose lifetime has ended |
| **Integration API** (`/api/integration`) | Lets the IDP Portal sync users and VMs, read SLIs, and create or release sandbox VMs |
| **IDP Portal** (Backstage, port 7007) | Catalog, self-service templates, these docs and SLO tracking |

## How the pieces connect

```text
 Engineer ──browser──► IDP Portal :7007 ──token API (catalog, slo, vms)──┐
    │                         │                                               ▼
    │                         └──probe /health every minute──► IDP dashboard :5000
    └──────────────browser──────────────────────────────────────►      │
                                                                       │ sudo, JSON
                                     Expiry timer (every minute) ──► VM helper ──► libvirt / KVM
```

## Security model

- Users can see and delete only their own VMs; the admin sees all.
- The hub talks to the dashboard with a 256-bit bearer token (`HUB_API_TOKEN` in `/opt/disposable-vm/.env`, mode 0640). Without the token the API answers 404.
- Every create and delete is written to the audit log, with owner and, when given, the Jira ticket and the hub user who asked.
- The hub listens on `127.0.0.1` only. Before opening it to the team, put SSO (Microsoft Entra ID) in front of it. See the [playbook](/docs/default/component/engineering-playbook/platform/).
