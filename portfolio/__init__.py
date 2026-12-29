from flask import Flask, jsonify, request
from flask_wtf.csrf import CSRFError, CSRFProtect

from . import config
from .admin import admin
from .auth import auth, login_manager
from .db import initialize
from .likes import likes
from .photos import media
from .public import public

csrf = CSRFProtect()


def create_app():
    app = Flask(__name__, template_folder=str(config.ROOT / "templates"),
                static_folder=str(config.ROOT / "static"))
    config.configure(app)
    initialize()

    login_manager.init_app(app)
    csrf.init_app(app)
    for blueprint in (public, admin, auth, likes, media):
        app.register_blueprint(blueprint)

    @app.errorhandler(CSRFError)
    def csrf_error(error):
        if request.path.startswith("/api/"):
            return jsonify(error="Security token expired or invalid. Refresh the page and retry."), 403
        return "Security token expired or invalid. Refresh the page and retry.", 403

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.path.startswith(("/admin", "/api", "/logout")) or request.path == "/":
            response.headers["Cache-Control"] = "no-store"
        return response

    return app
