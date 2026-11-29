# 90-day plan

How a small team could adopt the platform.

| Phase | Weeks | Deliverables | Done when |
|---|---|---|---|
| **Pilot** | 1-4 | Hub on a shared server with SSO; a few engineers using sandbox VMs for real tickets; one service catalogued with docs | Pilot engineers get environments without asking anyone |
| **Measure** | 5-8 | SLIs for 1-2 user-facing services; severity matrix and post-mortem template adopted; DORA baseline from CI/CD | First SLO review held with real data |
| **Scale** | 9-12 | All active services catalogued (owner, API, docs); new-service template; error budget policy agreed | 80% of services have owner and docs; first release decision made using an error budget |

## Success criteria

- Median time to get a test environment: **days → minutes**
- VM-hours left running unused: **near zero** (automatic expiry)
- Every environment linked to a ticket
- Finding the owner and docs of a service is easy

## Open questions

1. Which service goes first for SLOs?
2. Who owns the platform day to day?
3. Where does the hub run after the pilot: a shared server or Kubernetes?
