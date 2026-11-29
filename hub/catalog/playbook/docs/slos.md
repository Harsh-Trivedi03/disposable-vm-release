# SLAs, SLOs and error budgets

| Term | Meaning | Example |
|---|---|---|
| **SLI** (indicator) | A measured ratio of good events to valid events | API requests answered successfully within 500 ms ÷ all requests |
| **SLO** (objective) | Internal target for an SLI over a window | 99.9% over 30 days |
| **SLA** (agreement) | Promise to users or customers, with consequences | 99.5% monthly availability |
| **Error budget** | 100% minus the SLO: the failure we accept | 0.1% of requests, about 43 minutes of full outage a month |

**Rule of thumb:** SLA < SLO < what we actually achieve. The gap is the safety margin.

## Starter SLOs by service type

These are reasonable starting points. Measure first, then agree targets.

| Service type | SLI | Starter target |
|---|---|---|
| Real-time APIs | Successful responses | 99.9% |
| | Responses under the agreed latency (e.g. 500 ms p95) | 99% |
| Web apps | Page loads that succeed within 3 s | 99.5% |
| Batch jobs | Runs finished before their deadline | 99% |
| Data feeds | Updates live within N hours of publication | 99% |

## Error budget policy (proposal)

1. **Budget healthy:** normal releases.
2. **Budget under 25% or burn rate over 2× for a day:** the owning team reviews causes in standup, and risky changes need sign-off.
3. **Budget exhausted:** feature releases for that service pause, except security fixes. The next sprint's top item is the biggest reliability cause.
4. Review SLOs every quarter. If a target is never at risk, it may be too loose; if it is always breached, it may be wrong or need investment.

## How we start

- Pick **one** user-facing service. Define 2 SLOs for it.
- Measure first (4 weeks) before agreeing targets.
- Add the SLOs to `slo.objectives` in the hub config. They show up on the [Reliability page](/reliability) next to the sandbox VM service.
- Production SLIs should come from real traffic (load balancer or APM metrics, e.g. Prometheus or Azure Monitor), not only probes.
