# Sandbox VM service SLOs

Live values are on the [Reliability page](/reliability). The targets are defined in `hub/app-config.yaml` (`slo.objectives`).

| SLO | Indicator (good ÷ valid events) | Target, 30 days |
|---|---|---|
| Dashboard is up | Minute probes of `/health` that answer 2xx | 99.5% |
| Dashboard is fast | Minute probes answering 2xx within 1 s | 99% |
| Provisioning succeeds | VM create requests that end with a running VM | 98% |
| Provisioning is quick | Successful creates finished within 180 s | 95% |
| Expired VMs are cleaned up | Expired VMs deleted within 5 min of expiry | 99% |

## Why these

They measure what an engineer feels: *can I open it, does it respond, do I get a VM, and quickly?* The clean-up SLO protects everyone else, because a VM that outlives its lifetime blocks capacity and is a security risk.

## Error budget policy

- **Budget left (green):** ship changes normally.
- **Under 25% (amber):** the platform team reviews recent failures this week, and changes need a rollback plan.
- **Exhausted (red):** freeze non-urgent platform changes. The next work item is the top cause of failures, until the 30-day SLI is back above target.
