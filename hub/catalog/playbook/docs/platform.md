# Internal developer platform

The IDP Portal (open-source Backstage) is the front door. It does not replace the issue tracker, CI/CD or monitoring; it links them and adds ownership, templates and docs.

## Catalog: ownership you can query

Each repository gets a `catalog-info.yaml` with owner, system, lifecycle, APIs and dependencies. Benefits:

- **Incidents:** find the owning team and runbook in seconds.
- **Impact analysis:** the dependency graph shows what breaks if a service changes.

## Golden paths (templates)

| Template | Status |
|---|---|
| Request / release a sandbox VM | **Live** in this hub |
| New stateless service (repo, pipeline, Dockerfile, catalog-info, docs, SLO stub) | Next: needs a Git provider integration (GitHub, GitLab or Azure DevOps) |
| Register an existing repository | Built into Backstage (*Create → Register existing component*) |
| Ticket-timed sandbox VM with approval for extensions | Planned: an issue-tracker webhook sets the lifetime from the ticket's due date |

## Production checklist for the hub

- [ ] **SSO:** real sign-in (GitHub, Google, Microsoft or any OIDC provider), with users and groups imported from it.
- [ ] **Permissions:** replace the allow-all policy, so only owners can release others' resources and only the platform team edits templates.
- [ ] **Git provider:** an integration token, plus catalog discovery of `catalog-info.yaml` across repositories.
- [ ] **TechDocs:** build docs in CI and publish to object storage.
- [ ] **Runs on a server:** a small VM or Kubernetes, Postgres with backups, HTTPS.
