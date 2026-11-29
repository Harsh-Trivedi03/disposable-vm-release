# Using sandbox VMs

## From the IDP Portal (recommended)

1. Open **Create → Request a sandbox VM**.
2. Choose the owner (your dashboard account) and, ideally, the Jira ticket you are working on.
3. Pick a size and lifetime, then **Create**. Provisioning takes 30-120 seconds.
4. Use **Open browser terminal** on the result page. The VM also appears in the catalog as a *Resource* of type `sandbox-vm`, owned by you.

To give capacity back early, use **Create → Release a sandbox VM**.

## From the dashboard

Open the IDP dashboard, choose size and lifetime, and press **Create VM**. Both routes use the same platform, limits and audit log.

## Sizes and lifetimes

| Size | vCPU | RAM | Disk |
|---|---|---|---|
| Small | 1 | 512 MB | 5 GB |
| Medium | 1 | 1 GB | 10 GB |
| Large | 2 | 1.5 GB | 10 GB |

Lifetimes are 30 minutes, 1 hour, 4 hours or 8 hours. Treat a sandbox VM as disposable and keep code in Git.
