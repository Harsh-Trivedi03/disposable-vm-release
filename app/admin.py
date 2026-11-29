import re
import sqlite3
from datetime import datetime, timezone

from flask import (
    Blueprint, render_template, request, redirect, url_for, flash, current_app
)
from werkzeug.security import generate_password_hash

import config
from app.auth import admin_required
from app.database import (
    get_all_vms, list_users, create_user, get_user,
    set_user_active, set_user_password, delete_user, count_active_vms_for
)
from app import host_stats


admin = Blueprint("admin", __name__, url_prefix="/admin")

USERNAME_PATTERN = re.compile(r"[A-Za-z0-9_.-]{3,32}")
MIN_PASSWORD_LENGTH = 12


def _remaining_minutes(expires_at, now):
    if not expires_at:
        return None
    try:
        expiry = datetime.fromisoformat(expires_at)
    except ValueError:
        return None
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    return max(0, int((expiry - now).total_seconds() // 60))


def build_stats():
    """Everything the admin panel shows, as plain JSON-safe data."""
    errors = []

    try:
        live_vms = host_stats.collect_vms()
    except Exception as exc:
        current_app.logger.exception("Admin panel: libvirt read failed")
        live_vms = []
        errors.append(f"Could not read VMs from libvirt: {exc}")

    try:
        host = host_stats.snapshot(live_vms)
    except Exception as exc:
        current_app.logger.exception("Admin panel: host read failed")
        host = None
        errors.append(f"Could not read host resources: {exc}")

    records = {vm["name"]: vm for vm in get_all_vms()}
    now = datetime.now(timezone.utc)

    vms = []
    for vm in live_vms:
        record = records.get(vm["name"])
        owner = (record or {}).get("owner")
        vms.append({
            **vm,
            "owner": owner,
            "registered": record is not None,
            "created_at": (record or {}).get("created_at"),
            "expires_at": (record or {}).get("expires_at"),
            "remaining_minutes": _remaining_minutes(
                (record or {}).get("expires_at"), now
            ),
        })

    # Per-user totals. Every known account appears, even with no VMs.
    users = {
        config.ADMIN_USERNAME.lower(): {
            "username": config.ADMIN_USERNAME,
            "role": "admin",
            "is_active": True,
        }
    }
    for account in list_users():
        users[account["username"].lower()] = {
            "username": account["username"],
            "role": "user",
            "is_active": bool(account["is_active"]),
            "created_at": account["created_at"],
        }

    for entry in users.values():
        entry.update({
            "vm_count": 0, "running": 0, "vcpus": 0, "memory_bytes": 0,
            "disk_provisioned_bytes": 0, "disk_used_bytes": 0,
        })

    for vm in vms:
        key = (vm["owner"] or "").lower()
        if key not in users:
            label = vm["owner"] or "(no owner recorded)"
            users[key] = {
                "username": label, "role": "unknown", "is_active": False,
                "vm_count": 0, "running": 0, "vcpus": 0, "memory_bytes": 0,
                "disk_provisioned_bytes": 0, "disk_used_bytes": 0,
            }
        entry = users[key]
        entry["vm_count"] += 1
        entry["disk_provisioned_bytes"] += vm["disk_provisioned_bytes"] or 0
        entry["disk_used_bytes"] += vm["disk_used_bytes"] or 0
        if vm["active"]:
            entry["running"] += 1
            entry["vcpus"] += vm["vcpus"]
            entry["memory_bytes"] += vm["memory_bytes"]

    user_rows = sorted(
        users.values(),
        key=lambda u: (u["role"] != "admin", u["username"].lower())
    )

    return {
        "generated_at": now.isoformat(),
        "host": host,
        "vms": vms,
        "users": user_rows,
        "errors": errors,
    }


@admin.route("/")
@admin_required
def panel():
    return render_template(
        "admin.html",
        admin_username=config.ADMIN_USERNAME,
        min_password_length=MIN_PASSWORD_LENGTH,
    )


@admin.route("/api/stats")
@admin_required
def api_stats():
    return build_stats()


# ----- user management -----

def _validate_password(password, confirm):
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"Password must contain at least {MIN_PASSWORD_LENGTH} characters"
        )
    if password != confirm:
        raise ValueError("Passwords do not match")


def _require_existing_user(username):
    record = get_user(username)
    if record is None:
        raise ValueError("User not found")
    return record


@admin.route("/users", methods=["POST"])
@admin_required
def add_user():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    confirm = request.form.get("confirm", "")

    try:
        if not USERNAME_PATTERN.fullmatch(username):
            raise ValueError(
                "Username must be 3-32 characters: letters, numbers, "
                "dot, underscore or hyphen"
            )
        if username.lower() == config.ADMIN_USERNAME.lower():
            raise ValueError("That username belongs to the administrator")
        _validate_password(password, confirm)

        try:
            create_user(username, generate_password_hash(password))
        except sqlite3.IntegrityError:
            raise ValueError(f"User {username} already exists")

        flash(f"User {username} created.")
    except ValueError as exc:
        flash(f"Could not create user: {exc}")

    return redirect(url_for("admin.panel") + "#users")


@admin.route("/users/<username>/toggle", methods=["POST"])
@admin_required
def toggle_user(username):
    try:
        record = _require_existing_user(username)
        new_state = not record["is_active"]
        set_user_active(record["username"], new_state)
        flash(
            f"User {record['username']} "
            f"{'enabled' if new_state else 'disabled'}."
        )
    except ValueError as exc:
        flash(f"Could not update user: {exc}")

    return redirect(url_for("admin.panel") + "#users")


@admin.route("/users/<username>/password", methods=["POST"])
@admin_required
def reset_password(username):
    try:
        record = _require_existing_user(username)
        password = request.form.get("password", "")
        _validate_password(password, request.form.get("confirm", ""))
        set_user_password(record["username"], generate_password_hash(password))
        flash(f"Password for {record['username']} changed.")
    except ValueError as exc:
        flash(f"Could not change password: {exc}")

    return redirect(url_for("admin.panel") + "#users")


@admin.route("/users/<username>/delete", methods=["POST"])
@admin_required
def remove_user(username):
    try:
        record = _require_existing_user(username)
        active = count_active_vms_for(record["username"])
        if active:
            raise ValueError(
                f"{record['username']} still has {active} active VM(s). "
                "Delete them first, or disable the user instead."
            )
        delete_user(record["username"])
        flash(f"User {record['username']} deleted.")
    except ValueError as exc:
        flash(f"Could not delete user: {exc}")

    return redirect(url_for("admin.panel") + "#users")
