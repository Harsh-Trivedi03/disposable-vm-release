from datetime import datetime, timezone

from app.database import get_db
from app.vm_service import call_helper


def expire_vms():
    now = datetime.now(timezone.utc)

    with get_db() as conn:
        expired_vms = conn.execute("""
            SELECT name
            FROM virtual_machines
            WHERE deleted_at IS NULL
              AND status IN ('running', 'provisioning')
              AND expires_at <= ?
            ORDER BY expires_at ASC
        """, (now.isoformat(),)).fetchall()

    for row in expired_vms:
        name = row["name"]

        print(f"Processing expired VM: {name}", flush=True)

        try:
            call_helper({
                "operation": "delete",
                "name": name
            })

            deleted_at = datetime.now(timezone.utc).isoformat()

            with get_db() as conn:
                updated = conn.execute("""
                    UPDATE virtual_machines
                    SET status = 'expired', deleted_at = ?
                    WHERE name = ?
                      AND deleted_at IS NULL
                      AND expires_at <= ?
                """, (deleted_at, name, deleted_at))

                if updated.rowcount == 1:
                    conn.execute("""
                        INSERT INTO audit_logs
                        (vm_name, action, details, timestamp)
                        VALUES (?, ?, ?, ?)
                    """, (
                        name,
                        "expired",
                        "Automatically terminated after lifetime expiry",
                        deleted_at
                    ))

                    print(f"Expired successfully: {name}", flush=True)

                else:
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

                    print(
                        f"Already handled by another process: {name}",
                        flush=True
                    )

        except Exception as exc:
            print(
                f"Expiry failed for {name}: {exc}",
                flush=True
            )


if __name__ == "__main__":
    expire_vms()
