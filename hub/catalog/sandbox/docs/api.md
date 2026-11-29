# Integration API

The full contract is in the catalog: [sandbox-integration-api](/catalog/default/api/sandbox-integration-api/definition).

```bash
TOKEN=$(sudo grep ^HUB_API_TOKEN= /opt/disposable-vm/.env | cut -d= -f2)
curl -s -H "Authorization: Bearer $TOKEN" http://localhost:5000/api/integration/catalog | jq
curl -s -H "Authorization: Bearer $TOKEN" http://localhost:5000/api/integration/slo | jq .window
```

| Call | Purpose |
|---|---|
| `GET /catalog` | Users and active VMs (the hub syncs this every minute) |
| `GET /slo?days=30` | Good/total counts per indicator |
| `POST /vms` | Create a VM for an active user (`owner`, sizes, `lifetime_minutes`, optional `ticket`) |
| `DELETE /vms/<name>?owner=` | Release a VM; the owner must match unless it is the admin |
