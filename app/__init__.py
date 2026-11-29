from flask import Flask
from flask_wtf.csrf import CSRFProtect
import config


csrf = CSRFProtect()


def create_app():
    app = Flask(__name__)

    app.config["SECRET_KEY"] = config.SECRET_KEY
    app.config["WTF_CSRF_ENABLED"] = True
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["PERMANENT_SESSION_LIFETIME"] = 1800

    csrf.init_app(app)

    # Make sure the users table and VM owner column exist
    # (idempotent; the installer also runs this).
    from app.database import init_db

    try:
        init_db()
    except Exception:
        app.logger.exception("Database schema check failed")

    from app.auth import auth
    from app.routes import main
    from app.admin import admin
    from app.terminal import register_terminal_routes
    from app.integration import integration

    app.register_blueprint(auth)
    app.register_blueprint(main)
    app.register_blueprint(admin)

    # IDP Portal API: token-authenticated, so not a browser form.
    csrf.exempt(integration)
    app.register_blueprint(integration)

    @app.context_processor
    def hub_link():
        return {"hub_url": getattr(config, "HUB_URL", "") or ""}

    register_terminal_routes(app)

    return app
