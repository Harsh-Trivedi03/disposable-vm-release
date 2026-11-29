
import json
import subprocess
from datetime import datetime, timedelta, timezone

from app.database import get_db
import config


HELPER = config.HELPER_PATH


def call_helper(payload):
    result = subprocess.run(
        ["sudo", "-n", HELPER],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=240
    )

    try:
        response = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(
            result.stderr.strip() or "Invalid response from VM helper"
        )

    if result.returncode != 0 or not response.get("success"):
        raise RuntimeError(response.get("error", "VM operation failed"))

    return response


def create_vm(memory_mb, vcpus, disk_gb, lifetime_minutes, owner=None):
    if type(memory_mb) is not int or memory_mb not in (512, 1024, 1536):
        raise ValueError("Unsupported memory size")

    if type(vcpus) is not int or vcpus not in (1, 2):
        raise ValueError("Unsupported vCPU count")

    if type(disk_gb) is not int or disk_gb not in (5, 10):
        raise ValueError("Unsupported disk size")

    if type(lifetime_minutes) is not int or lifetime_minutes not in (30, 60, 240, 480):
        raise ValueError("Unsupported VM lifetime")

    result = call_helper({
        "operation": "create",
        "memory_mb": memory_mb,
        "vcpus": vcpus,
        "disk_gb": disk_gb
    })

    now = datetime.now(timezone.utc)
    expires = now + timedelta(minutes=lifetime_minutes)

    try:
        with get_db() as conn:
            conn.execute("""
                INSERT INTO virtual_machines
                (name, memory_mb, vcpus, disk_gb, status,
                 created_at, expires_at, owner)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                result["name"],
                memory_mb,
                vcpus,
                disk_gb,
                "running",
                now.isoformat(),
                expires.isoformat(),
                owner
            ))

            conn.execute("""
                INSERT INTO audit_logs
                (vm_name, action, details, timestamp)
                VALUES (?, ?, ?, ?)
            """, (
                result["name"],
                "created",
                f"RAM={memory_mb}MB CPU={vcpus} Disk={disk_gb}GB "
                f"Owner={owner or 'unknown'}",
                now.isoformat()
            ))

    except Exception as registration_error:
        try:
            call_helper({
                "operation": "delete",
                "name": result["name"]
            })
        except Exception as cleanup_error:
            raise RuntimeError(
                f"Database registration failed: {registration_error}. "
                f"Automatic VM cleanup also failed: {cleanup_error}. "
                f"VM {result['name']} may still exist and needs inspection."
            ) from registration_error

        raise RuntimeError(
            f"Database registration failed. "
            f"VM {result['name']} was cleaned up."
        ) from registration_error

    return result


def delete_vm(name):
    with get_db() as conn:
        row = conn.execute("""
            SELECT name
            FROM virtual_machines
            WHERE name = ? AND deleted_at IS NULL
        """, (name,)).fetchone()

    if row is None:
        raise ValueError("VM is not registered as an active managed VM")

    result = call_helper({
        "operation": "delete",
        "name": name
    })

    now = datetime.now(timezone.utc).isoformat()
    already_handled = False

    with get_db() as conn:
        updated = conn.execute("""
            UPDATE virtual_machines
            SET status = 'deleted', deleted_at = ?
            WHERE name = ? AND deleted_at IS NULL
        """, (now, name))

        if updated.rowcount == 0:
            current = conn.execute("""
                SELECT status, deleted_at
                FROM virtual_machines
                WHERE name = ?
            """, (name,)).fetchone()

            if current is None or current["deleted_at"] is None:
                raise RuntimeError(
                    "VM was deleted, but its database record "
                    "could not be reconciled."
                )

            already_handled = True

        else:
            conn.execute("""
                INSERT INTO audit_logs
                (vm_name, action, details, timestamp)
                VALUES (?, ?, ?, ?)
            """, (
                name,
                "deleted",
                "Manually terminated from dashboard",
                now
            ))

    if already_handled:
        result["state"] = "already_deleted"

    return result
