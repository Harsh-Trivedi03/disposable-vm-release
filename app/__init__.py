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

    from app.auth import auth
    from app.routes import main
    from app.terminal import register_terminal_routes

    app.register_blueprint(auth)
    app.register_blueprint(main)

    register_terminal_routes(app)

    return app
