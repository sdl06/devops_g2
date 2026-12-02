"""Flask application configuration."""

import os
import secrets
from pathlib import Path

from flask import Flask, jsonify, request, session
from flask_migrate import Migrate
from sqlalchemy.exc import SQLAlchemyError

from .models import db


def create_app(config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
        SQLALCHEMY_DATABASE_URI=os.environ.get(
            "DATABASE_URL",
            "sqlite:///" + str(Path(__file__).resolve().parent.parent / "split.sqlite3"),
        ),
        SQLALCHEMY_ENGINE_OPTIONS=(
            {"connect_args": {"encryption": os.environ.get("DB_ENCRYPTION", "request")}}
            if os.environ.get("DATABASE_URL", "").startswith("mssql+pymssql://")
            else {}
        ),
        BILL_SERVICE_URL=os.environ.get("BILL_SERVICE_URL", ""),
        STAFF_API_TOKEN=os.environ.get("STAFF_API_TOKEN", ""),
        STAFF_USERNAME=os.environ.get("STAFF_USERNAME", ""),
        STAFF_PASSWORD_HASH=os.environ.get("STAFF_PASSWORD_HASH", ""),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE=os.environ.get("COOKIE_SAMESITE", "Lax"),
        SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "false").lower() == "true",
        CORS_ORIGIN=os.environ.get("CORS_ORIGIN", ""),
    )
    if config:
        app.config.update(config)
    db.init_app(app)

    @app.after_request
    def add_cors_headers(response):
        origin = request.headers.get("Origin")
        allowed_origin = app.config["CORS_ORIGIN"]
        if allowed_origin:
            response.vary.add("Origin")

        if origin and origin == allowed_origin:
            response.headers["Access-Control-Allow-Origin"] = allowed_origin
            response.headers["Access-Control-Allow-Credentials"] = "true"
            allowed_headers = "Content-Type, X-CSRFToken"
            if request.endpoint == "split.browser_staff_progress":
                allowed_headers += ", Authorization"
            elif request.endpoint == "split.staff_bill":
                allowed_headers += ", Authorization, X-EasyPay-Staff"
            response.headers["Access-Control-Allow-Headers"] = allowed_headers
            response.headers["Access-Control-Allow-Methods"] = (
                "GET, POST, PUT, PATCH, DELETE, OPTIONS"
            )

        return response

    Migrate(app, db)
    from .routers import api

    app.register_blueprint(api, url_prefix="/api")

    @app.before_request
    def protect_csrf():
        # Staff requests use the staff login and the X-EasyPay-Staff header
        # instead of the guest cookie, so they have no CSRF token (see routers/staff.py).
        if request.endpoint == "split.staff_bill":
            return None
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            expected = session.get("csrf_token")
            supplied = request.headers.get("X-CSRFToken", "")
            if not expected or not secrets.compare_digest(expected, supplied):
                return jsonify(error="Missing or invalid CSRF token."), 403

    @app.get("/health")
    def health():
        return jsonify(status="ok")

    @app.errorhandler(SQLAlchemyError)
    def database_error(error):
        db.session.rollback()
        app.logger.exception("Database operation failed")
        return jsonify(error="Database is unavailable. Try again shortly."), 503

    return app
