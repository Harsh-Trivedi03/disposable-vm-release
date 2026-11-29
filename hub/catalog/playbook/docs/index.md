# Engineering Playbook

**Goal:** ship changes faster, with fewer user-found incidents, and with clear ownership of every service.

This playbook goes with the Internal Developer Platform (IDP) project. It describes the practices the platform is built to support, and how a team could adopt them step by step. The moves below make the right way the easy way.

## Six moves

| # | Move | What changes for an engineer | Measure |
|---|---|---|---|
| 1 | **One catalog with clear ownership** | Every service, API, job and database has an owner team, docs and links in the hub | % of services with owner and docs |
| 2 | **Self-service environments (sandbox VMs)** | A test VM in about a minute, tied to a ticket, deleted automatically | Wait time for an environment; VM-hours wasted |
| 3 | **SLOs and error budgets** | Each user-facing service has 2-4 SLOs; the budget decides "ship or stabilise" | SLOs met; user-reported incidents |
| 4 | **Incident practice** | Clear severities, one incident lead, blameless post-mortems with tracked actions | MTTR; repeat incidents |
| 5 | **Golden paths for delivery** | Templates for new services with CI/CD, scans, docs and SLOs built in | DORA metrics |
| 6 | **Security by default** | SBOMs, dependency and container scans, secrets out of code | Open critical vulnerabilities |

## What runs today in this hub

- **Catalog:** the sandbox VM service, the portal itself, a sample team structure, and an *example* demo shop showing the target shape.
- **Live integration:** Sandbox VM users and VMs sync every minute. VMs can be requested and released from templates.
- **Reliability:** synthetic probes plus platform SLIs, with error budgets and burn rates.
- **Docs:** this playbook and the IDP docs, written as Markdown next to the code.

Start with the [90-day plan](roadmap.md).
