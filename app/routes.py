
from flask import (
    Blueprint, render_template, request,
    redirect, url_for, flash, session
)
from datetime import datetime, timezone

from app.vm_manager import list_vms
from app.database import get_all_vms
from app.vm_service import create_vm, delete_vm
from app.auth import login_required, current_user, ROLE_ADMIN


main = Blueprint("main", __name__)


def user_can_access_vm(user, name, records=None):
    """Admin may access every VM; a user only active VMs they own."""
    if user is None:
        return False
    if user["role"] == ROLE_ADMIN:
        return True

    if records is None:
        records = {vm["name"]: vm for vm in get_all_vms()}

    record = records.get(name)
    return (
        record is not None
        and (record.get("owner") or "").lower() == user["username"].lower()
    )


@main.route("/")
@login_required
def dashboard():
    user = current_user()

    try:
        vms = list_vms()
        error = None

        registered_vms = {
            vm["name"]: vm for vm in get_all_vms()
        }

        now = datetime.now(timezone.utc)

        if user["role"] != ROLE_ADMIN:
            vms = [
                vm for vm in vms
                if user_can_access_vm(user, vm["name"], registered_vms)
            ]

        for vm in vms:
            record = registered_vms.get(vm["name"])

            vm["managed"] = record is not None
            vm["expires_at"] = None
            vm["remaining_minutes"] = None
            vm["owner"] = record.get("owner") if record else None

            if record:
                vm["expires_at"] = record["expires_at"]

                expiry = datetime.fromisoformat(
                    record["expires_at"]
                )

                remaining = (
                    expiry - now
                ).total_seconds()

                vm["remaining_minutes"] = max(
                    0, int(remaining // 60)
                )

    except Exception as exc:
        vms = []
        error = str(exc)

    return render_template(
        "index.html",
        vms=vms,
        error=error,
        user=user,
        is_admin=user["role"] == ROLE_ADMIN
    )


@main.route("/vms", methods=["POST"])
@login_required
def create():
    try:
        memory_mb = int(request.form.get("memory_mb", ""))
        vcpus = int(request.form.get("vcpus", ""))
        disk_gb = int(request.form.get("disk_gb", ""))
        lifetime_minutes = int(
            request.form.get("lifetime_minutes", "")
        )

        if memory_mb not in (512, 1024, 1536):
            raise ValueError("Invalid memory selection")

        if vcpus not in (1, 2):
            raise ValueError("Invalid vCPU selection")

        if disk_gb not in (5, 10):
            raise ValueError("Invalid disk selection")

        if lifetime_minutes not in (30, 60, 240, 480):
            raise ValueError("Invalid VM lifetime")

        result = create_vm(
            memory_mb,
            vcpus,
            disk_gb,
            lifetime_minutes,
            owner=current_user()["username"]
        )

        flash(
            f"VM {result['name']} created successfully."
        )

        session["terminal_vm"] = result["name"]
        return redirect(
            url_for("terminal_page", name=result["name"])
        )

    except (ValueError, TypeError) as exc:
        flash(str(exc))

    except Exception as exc:
        flash(f"VM creation failed: {exc}")

    return redirect(url_for("main.dashboard"))


@main.route("/vms/<name>/delete", methods=["POST"])
@login_required
def delete(name):
    next_page = request.form.get("next")
    target = (
        url_for("admin.panel")
        if next_page == "admin" and current_user()["role"] == ROLE_ADMIN
        else url_for("main.dashboard")
    )

    try:
        if not user_can_access_vm(current_user(), name):
            raise ValueError("You can only delete your own VMs")

        delete_vm(name)
        flash(f"VM {name} deleted successfully.")

    except Exception as exc:
        flash(f"VM deletion failed: {exc}")

    return redirect(target)


@main.route("/health")
def health():
    return {"status": "ok"}
