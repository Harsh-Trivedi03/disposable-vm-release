# Incidents and on-call

## Severity

| Sev | Definition | Response |
|---|---|---|
| 1 | Users cannot use a core function, or data integrity is at risk | Page on-call now; incident lead; status update every 30 min |
| 2 | Degraded for many users, workaround exists | On-call within 30 min; updates hourly |
| 3 | Minor or single user | Next business day |

## Roles

- **Incident lead:** coordinates, decides, keeps the timeline. Usually doesn't type the fix.
- **Fixers:** the owning team, found from the catalog.
- **Communicator:** updates the status channel.

## After every Sev-1 and Sev-2: blameless post-mortem

Do it within 5 working days, as a Markdown file in the service's `docs/` (it then shows in TechDocs).

1. Summary and user impact (duration, who, what)
2. Timeline (detected, acknowledged, mitigated, resolved)
3. Contributing factors. Ask what made the failure possible, not who caused it.
4. What went well, and what was hard
5. Actions, each with an owner and a Jira ticket, reviewed weekly until done

## Metrics

Track the Sev-1/Sev-2 count, **time to detect** (did a user find it first?), **time to mitigate**, and repeat incidents with the same cause. Error budget burn alerts should page *before* customers notice.
