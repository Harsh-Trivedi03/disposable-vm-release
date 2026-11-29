# Runbook

| Symptom | Check | Fix |
|---|---|---|
| Dashboard unreachable | `systemctl status disposable-vm-dashboard` | `sudo systemctl restart disposable-vm-dashboard` |
| Don't know the dashboard URL after a network change | `~/disposable-vm-release/show-dashboard-url.sh` | Use the printed address |
| VM create fails | `journalctl -u disposable-vm-dashboard -n 100` | Check host disk/RAM in the admin panel; `sudo virsh list --all` |
| Expired VMs not deleted | `systemctl list-timers disposable-vm-expiry.timer` | `sudo systemctl enable --now disposable-vm-expiry.timer` |
| Hub shows "IDP SLIs unavailable" | `sudo docker logs idp-portal-backstage --tail 50` | Token mismatch: rerun `hub/deploy-hub.sh` |
| Hub not loading | `sudo docker compose -f ~/disposable-vm-release/hub/compose.yaml ps` | `sudo ~/disposable-vm-release/hub/deploy-hub.sh` |

## Start everything from scratch

```bash
~/reinstall-platform.sh
```

This destroys and reinstalls the IDP from GitHub, wipes the hub (including its database), rebuilds it and connects the two. It asks for confirmation and the new admin credentials.
