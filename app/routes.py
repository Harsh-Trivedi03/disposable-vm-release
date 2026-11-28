
from flask import (
    Blueprint, render_template, request,
    redirect, url_for, flash, session
)
from datetime import datetime, timezone

from app.vm_manager import list_vms
from app.database import get_all_vms
from app.vm_service import create_vm, delete_vm
from app.auth import login_required


main = Blueprint("main", __name__)


@main.route("/")
@login_required
def dashboard():
    try:
        vms = list_vms()
        error = None

        registered_vms = {
            vm["name"]: vm for vm in get_all_vms()
        }

        now = datetime.now(timezone.utc)

        for vm in vms:
            record = registered_vms.get(vm["name"])

            vm["managed"] = record is not None
            vm["expires_at"] = None
            vm["remaining_minutes"] = None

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
        error=error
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
            lifetime_minutes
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
    try:
        delete_vm(name)
        flash(f"VM {name} deleted successfully.")

    except Exception as exc:
        flash(f"VM deletion failed: {exc}")

    return redirect(url_for("main.dashboard"))


@main.route("/health")
def health():
    return {"status": "ok"}
