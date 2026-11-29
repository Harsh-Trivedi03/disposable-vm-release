# Delivery, quality and security

## DORA metrics (from your CI/CD system)

| Metric | Where it comes from | Healthy direction |
|---|---|---|
| Deployment frequency | Release pipeline runs to production | Up |
| Lead time for changes | First commit to production deploy | Down |
| Change failure rate | Deploys followed by a hotfix, rollback or incident | Down |
| Time to restore | Incident open to mitigated | Down |

Measure team trends, never individuals.

## Pipeline standard (every service)

1. Build and unit tests on every pull request; main stays green.
2. **Quality gate:** static analysis (e.g. SonarQube) and coverage on new code.
3. **Security:** dependency and container scanning (e.g. Trivy or OWASP Dependency-Check), secret scanning, and an SBOM (CycloneDX) stored with each release.
4. **Ephemeral test environment:** deploy the stateless services to a sandbox VM from Terraform in the pipeline, then run API and UI tests (e.g. Postman/Newman, Playwright).
5. Deploy with approval; the pipeline run itself is the change record.

## Secrets and configuration

No secrets in Git. Use a secret manager (e.g. Vault or your cloud's key vault) or pipeline secret variables. Rotate tokens (including `HUB_API_TOKEN`) on staff changes.
