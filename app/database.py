import sqlite3
from pathlib import Path
from datetime import datetime, timezone

DB_PATH = (
    Path(__file__).resolve().parent.parent
    / "database"
    / "disposable-vms.db"
)


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def _column_names(conn, table):
    return {
        row["name"]
        for row in conn.execute(f"PRAGMA table_info({table})")
    }


def init_db():
    """Create or upgrade the schema. Safe to run repeatedly and concurrently."""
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

        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            )
        """)

        # Upgrade: record which dashboard user owns each VM.
        if "owner" not in _column_names(conn, "virtual_machines"):
            try:
                conn.execute(
                    "ALTER TABLE virtual_machines ADD COLUMN owner TEXT"
                )
            except sqlite3.OperationalError as exc:
                # Another worker added it at the same moment.
                if "duplicate column" not in str(exc).lower():
                    raise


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


# ----- Dashboard users (the administrator lives in .env, not here) -----

def get_user(username):
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()
        return dict(row) if row else None


def list_users():
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM users ORDER BY username COLLATE NOCASE"
        ).fetchall()
        return [dict(row) for row in rows]


def create_user(username, password_hash):
    with get_db() as conn:
        conn.execute("""
            INSERT INTO users (username, password_hash, is_active, created_at)
            VALUES (?, ?, 1, ?)
        """, (username, password_hash, datetime.now(timezone.utc).isoformat()))


def set_user_active(username, active):
    with get_db() as conn:
        return conn.execute(
            "UPDATE users SET is_active = ? WHERE username = ?",
            (1 if active else 0, username)
        ).rowcount


def set_user_password(username, password_hash):
    with get_db() as conn:
        return conn.execute(
            "UPDATE users SET password_hash = ? WHERE username = ?",
            (password_hash, username)
        ).rowcount


def delete_user(username):
    with get_db() as conn:
        return conn.execute(
            "DELETE FROM users WHERE username = ?", (username,)
        ).rowcount


def count_active_vms_for(username):
    with get_db() as conn:
        return conn.execute("""
            SELECT COUNT(*) FROM virtual_machines
            WHERE deleted_at IS NULL AND owner = ? COLLATE NOCASE
        """, (username,)).fetchone()[0]
