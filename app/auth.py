from flask import (
    Blueprint, render_template, request,
    redirect, url_for, session, flash, g, abort
)
from werkzeug.security import check_password_hash, generate_password_hash
from functools import wraps
import config

from app.database import get_user

auth = Blueprint("auth", __name__)

ROLE_ADMIN = "admin"
ROLE_USER = "user"

# Used so a login attempt for an unknown user costs the same as a real one.
_DUMMY_HASH = generate_password_hash("disposable-vm-timing-equaliser")


def current_user():
    """Return {"username", "role"} for the signed-in user, or None.

    Re-validated on every request so disabling or deleting a user
    takes effect immediately, even for an existing session.
    """
    if "current_user" in g:
        return g.current_user

    user = None

    if session.get("authenticated"):
        username = session.get("username")
        role = session.get("role")

        if role == ROLE_ADMIN and username == config.ADMIN_USERNAME:
            user = {"username": username, "role": ROLE_ADMIN}

        elif role == ROLE_USER and username:
            record = get_user(username)
            if record and record["is_active"]:
                user = {"username": record["username"], "role": ROLE_USER}

    g.current_user = user
    return user


def is_admin():
    user = current_user()
    return user is not None and user["role"] == ROLE_ADMIN


def login_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if current_user() is None:
            session.clear()
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)

    return wrapped_view


def admin_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        user = current_user()
        if user is None:
            session.clear()
            return redirect(url_for("auth.login"))
        if user["role"] != ROLE_ADMIN:
            abort(403)
        return view(*args, **kwargs)

    return wrapped_view


def _authenticate(username, password):
    """Return the role for valid credentials, otherwise None."""
    if username == config.ADMIN_USERNAME:
        if check_password_hash(config.ADMIN_PASSWORD_HASH, password):
            return ROLE_ADMIN
        return None

    record = get_user(username) if username else None

    if record is None:
        check_password_hash(_DUMMY_HASH, password)
        return None

    if check_password_hash(record["password_hash"], password) and record["is_active"]:
        return ROLE_USER

    return None


@auth.route("/login", methods=["GET", "POST"])
def login():
    if current_user() is not None:
        return redirect(url_for("main.dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")

        role = _authenticate(username, password)

        if role is not None:
            if role == ROLE_USER:
                username = get_user(username)["username"]

            session.clear()
            session["authenticated"] = True
            session["username"] = username
            session["role"] = role
            session.permanent = True
            return redirect(url_for("main.dashboard"))

        flash("Invalid username or password.")

    return render_template("login.html")


@auth.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
