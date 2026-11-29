"""Machine-to-machine API for the IDP Portal (Backstage).

Every endpoint needs ``Authorization: Bearer <HUB_API_TOKEN>``. When
HUB_API_TOKEN is not configured the whole API answers 404, so a plain
dashboard installation behaves exactly as before.

    GET    /api/integration/catalog       users + active VMs (catalog sync)
    GET    /api/integration/slo           SLI counts for SLO reporting
    POST   /api/integration/vms           create a VM for a dashboard user
    DELETE /api/integration/vms/<name>    release a VM (owner must match)
"""
import hmac
import math
import re
from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify, request

import config
from app.database import get_all_vms, get_db, get_user, list_users
from app.vm_service import create_vm, delete_vm

integration = Blueprint("integration", __name__, url_prefix="/api/integration")

TICKET_RE = re.compile(r"^[A-Z][A-Z0-9]{1,9}-\d{1,7}$")
REQUESTER_RE = re.compile(r"^[A-Za-z0-9_.:/@-]{1,120}$")


def _error(status, message):
    response = jsonify({"error": message})
    response.status_code = status
    return response


@integration.before_request
def _require_token():
    token = getattr(config, "HUB_API_TOKEN", "") or ""
    if not token:
        return _error(404, "Not found")

    header = request.headers.get("Authorization", "")
    supplied = header[7:] if header.startswith("Bearer ") else ""
    if not hmac.compare_digest(supplied.encode(), token.encode()):
        return _error(401, "Invalid or missing integration token")
    return None


def _account(username):
    """Return the canonical username if it is an active account, else None."""
    if not username:
        return None
    if username.lower() == config.ADMIN_USERNAME.lower():
        return config.ADMIN_USERNAME
    record = get_user(username)
    if record and record["is_active"]:
        return record["username"]
    return None


# ----- catalog -----

@integration.get("/catalog")
def catalog():
    users = [{
        "username": config.ADMIN_USERNAME,
        "role": "admin",
        "active": True,
        "created_at": None,
    }]
    for account in list_users():
        users.append({
            "username": account["username"],
            "role": "user",
            "active": bool(account["is_active"]),
            "created_at": account["created_at"],
        })

    vms = [{
        "name": vm["name"],
        "owner": vm.get("owner"),
        "status": vm["status"],
        "memory_mb": vm["memory_mb"],
        "vcpus": vm["vcpus"],
        "disk_gb": vm["disk_gb"],
        "created_at": vm["created_at"],
        "expires_at": vm["expires_at"],
    } for vm in get_all_vms()]

    return jsonify({
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "users": users,
        "vms": vms,
    })


# ----- SLO data -----

def _percentile(values, pct):
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(pct / 100 * len(ordered)) - 1)
    return ordered[index]


def _parse(ts):
    value = datetime.fromisoformat(ts)
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _window(since, speed_threshold_ms, cleanup_grace_s):
    cutoff = since.isoformat()
    with get_db() as conn:
        creates = conn.execute("""
            SELECT ok, duration_ms FROM sli_events
            WHERE kind = 'vm_create' AND timestamp >= ?
        """, (cutoff,)).fetchall()
        deletes = conn.execute("""
            SELECT ok FROM sli_events
            WHERE kind = 'vm_delete' AND timestamp >= ?
        """, (cutoff,)).fetchall()
        expired = conn.execute("""
            SELECT expires_at, deleted_at FROM virtual_machines
            WHERE status = 'expired' AND deleted_at >= ?
        """, (cutoff,)).fetchall()
        overdue = conn.execute("""
            SELECT expires_at FROM virtual_machines
            WHERE deleted_at IS NULL AND expires_at >= ?
        """, (cutoff,)).fetchall()

    ok_durations = [r["duration_ms"] for r in creates
                    if r["ok"] and r["duration_ms"] is not None]

    now = datetime.now(timezone.utc)
    grace = timedelta(seconds=cleanup_grace_s)
    cleanup_total = len(expired)
    cleanup_good = sum(
        1 for r in expired
        if _parse(r["deleted_at"]) - _parse(r["expires_at"]) <= grace
    )
    # VMs still alive past expiry + grace are late clean-ups too.
    late_now = sum(1 for r in overdue if now - _parse(r["expires_at"]) > grace)
    cleanup_total += late_now

    return {
        "provisioning": {
            "total": len(creates),
            "good": sum(1 for r in creates if r["ok"]),
        },
        "provisioning_speed": {
            "total": len(ok_durations),
            "good": sum(1 for d in ok_durations if d <= speed_threshold_ms),
            "p50_ms": _percentile(ok_durations, 50),
            "p95_ms": _percentile(ok_durations, 95),
        },
        "release": {
            "total": len(deletes),
            "good": sum(1 for r in deletes if r["ok"]),
        },
        "cleanup": {
            "total": cleanup_total,
            "good": cleanup_good,
            "overdue_now": late_now,
        },
    }


@integration.get("/slo")
def slo():
    try:
        days = min(max(int(request.args.get("days", 30)), 1), 90)
        speed = min(max(int(request.args.get("speed_threshold_s", 180)), 10), 3600)
        grace = min(max(int(request.args.get("cleanup_grace_s", 300)), 60), 86400)
    except ValueError:
        return _error(400, "days, speed_threshold_s and cleanup_grace_s must be integers")

    now = datetime.now(timezone.utc)
    return jsonify({
        "generated_at": now.isoformat(),
        "thresholds": {"speed_threshold_s": speed, "cleanup_grace_s": grace},
        "window": _window(now - timedelta(days=days), speed * 1000, grace),
        "last_24h": _window(now - timedelta(hours=24), speed * 1000, grace),
        "window_days": days,
    })


# ----- self-service actions -----

@integration.post("/vms")
def create():
    body = request.get_json(silent=True) or {}

    owner = _account(str(body.get("owner", "")).strip())
    if owner is None:
        return _error(400, "owner must be an active dashboard user")

    ticket = str(body.get("ticket", "") or "").strip().upper()
    if ticket and not TICKET_RE.match(ticket):
        return _error(400, "ticket must look like a Jira key, e.g. PROJ-123")

    requested_by = str(body.get("requested_by", "") or "").strip()
    if requested_by and not REQUESTER_RE.match(requested_by):
        return _error(400, "requested_by contains unsupported characters")

    try:
        memory_mb = int(body.get("memory_mb"))
        vcpus = int(body.get("vcpus"))
        disk_gb = int(body.get("disk_gb"))
        lifetime = int(body.get("lifetime_minutes"))
    except (TypeError, ValueError):
        return _error(400, "memory_mb, vcpus, disk_gb and lifetime_minutes are required integers")

    note = "Source=idp-portal"
    if ticket:
        note += f" Ticket={ticket}"
    if requested_by:
        note += f" RequestedBy={requested_by}"

    try:
        result = create_vm(memory_mb, vcpus, disk_gb, lifetime,
                           owner=owner, source="idp-portal", note=note)
    except ValueError as exc:
        return _error(400, str(exc))
    except Exception as exc:
        return _error(502, f"VM creation failed: {exc}")

    record = next((vm for vm in get_all_vms() if vm["name"] == result["name"]), {})
    return jsonify({
        "name": result["name"],
        "owner": owner,
        "ticket": ticket or None,
        "expires_at": record.get("expires_at"),
        "terminal_path": f"/terminal/{result['name']}",
    }), 201


@integration.delete("/vms/<name>")
def release(name):
    owner = _account(request.args.get("owner", "").strip())
    if owner is None:
        return _error(400, "owner must be an active dashboard user")

    record = next((vm for vm in get_all_vms() if vm["name"] == name), None)
    if record is None:
        return _error(404, "No active managed VM with that name")

    is_admin = owner.lower() == config.ADMIN_USERNAME.lower()
    if not is_admin and (record.get("owner") or "").lower() != owner.lower():
        return _error(403, f"{name} belongs to {record.get('owner') or 'nobody'}, not {owner}")

    try:
        delete_vm(name, source="idp-portal")
    except ValueError as exc:
        return _error(404, str(exc))
    except Exception as exc:
        return _error(502, f"VM release failed: {exc}")

    return jsonify({"name": name, "released": True})
