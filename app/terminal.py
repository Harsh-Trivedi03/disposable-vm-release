import fcntl
import ipaddress
import json
import os
import pty
import re
import select
import signal
import socket
import struct
import subprocess
import termios
import time

from datetime import datetime, timezone
from flask import request, session, render_template, redirect, url_for, abort
from flask_sock import Sock
from simple_websocket import ConnectionClosed

from app.database import get_all_vms
from app.vm_manager import list_vms
from app.auth import current_user
import config


SSH_KEY = config.TERMINAL_SSH_KEY

SSH_OPTIONS = [
    "/usr/bin/ssh",
    "-tt",
    "-F", "/dev/null",
    "-i", SSH_KEY,
    "-o", "IdentitiesOnly=yes",
    "-o", "BatchMode=yes",
    "-o", "PasswordAuthentication=no",
    "-o", "KbdInteractiveAuthentication=no",
    "-o", "StrictHostKeyChecking=yes",
    "-o", "GlobalKnownHostsFile=/dev/null",
    "-o", "CheckHostIP=no",
    "-o", "HostKeyAlgorithms=ssh-ed25519",
    "-o", "LogLevel=ERROR",
    "-o", "ConnectTimeout=5",
    "-o", "ConnectionAttempts=1",
    "-o", "ServerAliveInterval=30",
    "-o", "ServerAliveCountMax=3",
    "-o", "ClearAllForwardings=yes",
    "-o", "PermitLocalCommand=no",
]

GUEST_NETWORK = ipaddress.ip_network(config.GUEST_NETWORK)


def send_message(ws, message_type, **data):
    ws.send(json.dumps({
        "type": message_type,
        **data
    }))


def get_terminal_target(name):
    if not re.fullmatch(r"disposable-[a-f0-9]{8}", name):
        raise ValueError("Invalid VM name")

    records = {
        vm["name"]: vm
        for vm in get_all_vms()
    }

    record = records.get(name)

    if record is None or record["deleted_at"] is not None:
        raise ValueError("VM is not an active managed VM")

    if record["status"] != "running":
        raise ValueError("VM is not registered as running")

    expiry = datetime.fromisoformat(record["expires_at"])

    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)

    if expiry <= datetime.now(timezone.utc):
        raise ValueError("VM has expired")

    vm = next(
        (item for item in list_vms() if item["name"] == name),
        None
    )

    if vm is None or vm["state"] != "running":
        raise ValueError("VM is not currently running")

    if not vm["ip"]:
        return None

    ip = ipaddress.ip_address(vm["ip"])

    if (
        ip not in GUEST_NETWORK
        or ip == GUEST_NETWORK.network_address
        or ip == GUEST_NETWORK.broadcast_address
        or str(ip) == "192.168.122.1"
    ):
        raise ValueError("VM has an invalid guest IP address")

    return str(ip)


def wait_for_ssh(ws, name, timeout=180):
    deadline = time.monotonic() + timeout
    last_message = 0

    while time.monotonic() < deadline:
        # Revalidate VM ownership, lifecycle and expiry on every attempt.
        ip = get_terminal_target(name)

        if ip:
            try:
                with socket.create_connection((ip, 22), timeout=2):
                    return ip
            except OSError:
                pass

        now = time.monotonic()

        if now - last_message >= 5:
            message = (
                "Waiting for Ubuntu to obtain a network address..."
                if not ip
                else "Waiting for Ubuntu SSH service..."
            )

            send_message(ws, "status", message=message)
            last_message = now

        # Detect browser disconnect while waiting.
        ws.receive(timeout=0.5)

    return None


def stop_ssh(process):
    if process is None or process.poll() is not None:
        return

    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=3)
    except ProcessLookupError:
        pass


def run_terminal(ws, name):
    master_fd = None
    slave_fd = None
    process = None

    try:
        send_message(
            ws,
            "status",
            message="Preparing Ubuntu terminal..."
        )

        ip = wait_for_ssh(ws, name)

        if not ip:
            send_message(
                ws,
                "error",
                message="Ubuntu SSH did not become available within 180 seconds."
            )
            return

        master_fd, slave_fd = pty.openpty()

        # Initial terminal size: 80 columns x 24 rows.
        fcntl.ioctl(
            slave_fd,
            termios.TIOCSWINSZ,
            struct.pack("HHHH", 24, 80, 0, 0)
        )

        environment = os.environ.copy()
        environment["TERM"] = "xterm-256color"
        environment["LANG"] = "C.UTF-8"

        known_hosts_file = os.path.join(
            config.TERMINAL_KNOWN_HOSTS_DIR,
            name
        )

        ssh_command = SSH_OPTIONS + [
            "-o", f"HostKeyAlias={name}",
            "-o", f"UserKnownHostsFile={known_hosts_file}",
            f"vmuser@{ip}"
        ]

        process = subprocess.Popen(
            ssh_command,
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
            close_fds=True,
            start_new_session=True,
            env=environment
        )

        os.close(slave_fd)
        slave_fd = None

        os.set_blocking(master_fd, False)

        send_message(
            ws,
            "status",
            message="Connecting to Ubuntu as vmuser..."
        )

        last_validation = time.monotonic()

        while process.poll() is None:
            # Recheck VM lifecycle during long-running terminal sessions.
            if time.monotonic() - last_validation >= 10:
                try:
                    current_ip = get_terminal_target(name)

                    if current_ip != ip:
                        send_message(
                            ws,
                            "error",
                            message="VM is no longer available. Terminal session closed."
                        )
                        break

                except ValueError:
                    send_message(
                        ws,
                        "error",
                        message="VM was deleted or expired. Terminal session closed."
                    )
                    break

                last_validation = time.monotonic()

            try:
                message = ws.receive(timeout=0.05)

                if message is not None:
                    data = json.loads(message)

                    if data.get("type") == "input":
                        terminal_input = data.get("data", "")

                        if (
                            isinstance(terminal_input, str)
                            and len(terminal_input) <= 16384
                        ):
                            os.write(
                                master_fd,
                                terminal_input.encode("utf-8")
                            )

                    elif data.get("type") == "resize":
                        cols = data.get("cols")
                        rows = data.get("rows")

                        if (
                            type(cols) is int
                            and type(rows) is int
                            and 20 <= cols <= 300
                            and 5 <= rows <= 100
                        ):
                            fcntl.ioctl(
                                master_fd,
                                termios.TIOCSWINSZ,
                                struct.pack(
                                    "HHHH", rows, cols, 0, 0
                                )
                            )

            except (ConnectionClosed, ValueError, TypeError, OSError):
                break

            ready, _, _ = select.select(
                [master_fd], [], [], 0.05
            )

            if ready:
                try:
                    output = os.read(master_fd, 4096)

                    if output:
                        send_message(
                            ws,
                            "output",
                            data=output.decode(
                                "utf-8", errors="replace"
                            )
                        )

                except OSError:
                    break

        send_message(
            ws,
            "status",
            message="SSH session ended."
        )

    finally:
        stop_ssh(process)

        if slave_fd is not None:
            os.close(slave_fd)

        if master_fd is not None:
            os.close(master_fd)


def register_terminal_routes(app):
    sock = Sock(app)

    @app.get("/terminal/<name>")
    def terminal_page(name):
        from app.routes import user_can_access_vm

        user = current_user()

        if user is None:
            session.clear()
            return redirect(url_for("auth.login"))

        if not user_can_access_vm(user, name):
            abort(404)

        try:
            # Validate managed VM status and expiry.
            # A missing DHCP address is allowed while Ubuntu boots.
            get_terminal_target(name)
        except ValueError:
            abort(404)

        return render_template("terminal.html", vm_name=name)

    @sock.route("/ws/terminal/<name>")
    def terminal(ws, name):
        from app.routes import user_can_access_vm

        # Require an authenticated dashboard session
        # whose user may access this VM.
        user = current_user()

        if user is None or not user_can_access_vm(user, name):
            ws.close()
            return

        # Prevent cross-origin WebSocket connections.
        origin = request.headers.get("Origin")
        expected_origin = request.host_url.rstrip("/")

        if not origin or origin.rstrip("/") != expected_origin:
            ws.close()
            return

        try:
            run_terminal(ws, name)

        except ConnectionClosed:
            # Browser closed the WebSocket normally.
            return

        except Exception:
            app.logger.exception("Browser terminal failed")

            try:
                send_message(
                    ws,
                    "error",
                    message="Terminal connection failed. Check the VM status."
                )
            except Exception:
                pass

            try:
                ws.close()
            except Exception:
                pass

    return sock
