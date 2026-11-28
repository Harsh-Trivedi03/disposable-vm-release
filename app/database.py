import sqlite3
from pathlib import Path
from datetime import datetime, timezone

DB_PATH = (
    Path(__file__).resolve().parent.parent
    / "database"
    / "disposable-vms.db"
)


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS virtual_machines (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                memory_mb INTEGER NOT NULL,
                vcpus INTEGER NOT NULL,
                disk_gb INTEGER NOT NULL,
                ip_address TEXT,
                status TEXT NOT NULL DEFAULT 'provisioning',
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                deleted_at TEXT
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                vm_name TEXT NOT NULL,
                action TEXT NOT NULL,
                details TEXT,
                timestamp TEXT NOT NULL
            )
        """)


def log_event(vm_name, action, details=""):
    with get_db() as conn:
        conn.execute("""
            INSERT INTO audit_logs
            (vm_name, action, details, timestamp)
            VALUES (?, ?, ?, ?)
        """, (
            vm_name,
            action,
            details,
            datetime.now(timezone.utc).isoformat()
        ))


def get_all_vms():
    with get_db() as conn:
        rows = conn.execute("""
            SELECT *
            FROM virtual_machines
            WHERE deleted_at IS NULL
            ORDER BY created_at DESC
        """).fetchall()

        return [dict(row) for row in rows]
