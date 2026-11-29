# IDP Portal

A [Backstage](https://backstage.io) developer portal (v1.57, open source) connected to the sandbox VM service in this repository; together they form the Internal Developer Platform (IDP).

| Feature | Where |
|---|---|
| Software catalog: teams, systems, services, APIs, resources | http://localhost:7007/catalog |
| **Live platform data**: dashboard users become Users, running VMs become Resources (synced every minute) | Catalog → Resource → `sandbox-vm` |
| **Self-service**: request or release a sandbox VM, optionally linked to a Jira key | http://localhost:7007/create |
| **Reliability**: SLOs, error budgets, burn rates, 24-hour uptime strip | http://localhost:7007/reliability |
| TechDocs: IDP docs and the Engineering Playbook | http://localhost:7007/docs |
| API docs: the Sandbox integration API (OpenAPI) | http://localhost:7007/api-docs |

## Run

```bash
sudo ./hub/deploy-hub.sh          # build/upgrade and start (keeps hub data)
sudo ./hub/deploy-hub.sh --wipe   # start again from an empty hub database
```

The script connects the hub to the installed dashboard. It creates `HUB_API_TOKEN` and `HUB_URL` in `/opt/disposable-vm/.env` if missing, and writes `hub/.env` (mode 600, git-ignored). Containers use `restart: always`, so the hub comes back after every reboot. It listens on `127.0.0.1:7007` only.

To erase **everything** (VMs, dashboard, users, hub) and reinstall from GitHub: `~/reinstall-platform.sh`.

## How it is wired

| Piece | File |
|---|---|
| Catalog provider (users + VMs, every minute) | `packages/backend/src/modules/sandbox/provider.ts` |
| Scaffolder actions `sandbox:vm:create`, `sandbox:vm:release` | `packages/backend/src/modules/sandbox/actions.ts` |
| SLO backend: probes every minute, Postgres storage, `/api/slo/summary` | `packages/backend/src/plugins/slo/index.ts` |
| Reliability page | `packages/app/src/modules/reliability/` |
| Catalog files, templates, docs | `catalog/` |
| SLO targets (SLOs as code) | `app-config.yaml` → `slo.objectives` |
| Container build / stack | `Dockerfile`, `compose.yaml` |

The dashboard side is `app/integration.py`, a token-protected API that is switched off unless `HUB_API_TOKEN` is set.

## Change things

- **Add a service:** put a `catalog-info.yaml` in its repository and register it, or add it under `catalog/` and add a location in both app-config files.
- **Add an SLO:** add an entry to `slo.objectives`. Indicator types: `probe-success`, `probe-latency` (add a probe under `slo.probes`), `sandbox`.
- **Apply changes:** `sudo ./hub/deploy-hub.sh` rebuilds the image. Hub data is kept.

## Before sharing with the team

Guest sign-in is enabled for local exploration. Before exposing the hub beyond this laptop, add Microsoft Entra ID sign-in, a permission policy, HTTPS, and Postgres backups. The checklist is in the playbook's *Internal developer platform* page.
