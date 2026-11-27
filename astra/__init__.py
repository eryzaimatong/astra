"""ASTRA — event registration and QR credentialing."""
import hmac
import logging
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, abort, jsonify, render_template, request, session

from . import db as dbm

ROOT = Path(__file__).resolve().parent.parent

CSP = (
    "default-src 'self'; "
    "script-src 'self' https://unpkg.com; "
    "style-src 'self' https://fonts.googleapis.com; "
    "font-src https://fonts.gstatic.com; "
    "img-src 'self' data: blob:; "
    "media-src 'self' blob:; "
    "connect-src 'self'; "
    "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)


SERVERLESS = bool(os.environ.get("VERCEL"))


def _secret_key(instance_path):
    env = os.environ.get("SECRET_KEY")
    if env:
        return env
    if SERVERLESS:  # no durable disk: a per-instance key would log organizers out randomly
        raise RuntimeError("SECRET_KEY must be set in the environment when deployed")
    f = Path(instance_path) / ".secret_key"
    if f.exists():
        return f.read_text().strip()
    key = secrets.token_hex(32)
    f.write_text(key)
    return key


def create_app(test_config=None):
    if test_config is None:
        load_dotenv(ROOT / ".env")
    env = os.environ.get if test_config is None else (lambda k, d=None: d)

    default_instance = "/tmp/astra" if SERVERLESS else str(ROOT / "instance")
    instance_path = (test_config or {}).get("INSTANCE_PATH") or env("ASTRA_INSTANCE") or default_instance
    Path(instance_path).mkdir(parents=True, exist_ok=True)
    app = Flask(__name__, instance_path=instance_path)

    base_url = (env("BASE_URL", "http://localhost:5000") or "").rstrip("/")
    app.config.update(
        INSTANCE_PATH=instance_path,
        DATABASE=env("DATABASE_URL") or str(Path(instance_path) / "astra.db"),
        BASE_URL=base_url,
        SECRET_KEY=_secret_key(instance_path),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=base_url.startswith("https://"),
        MAX_CONTENT_LENGTH=64 * 1024,
        ADMIN_USERNAME=env("ADMIN_USERNAME", "admin"),
        ADMIN_PASSWORD=env("ADMIN_PASSWORD"),
        SMTP_HOST=env("SMTP_HOST"),
        SMTP_PORT=env("SMTP_PORT", "587"),
        SMTP_USER=env("SMTP_USER"),
        SMTP_PASSWORD=env("SMTP_PASSWORD"),
        SMTP_SECURITY=env("SMTP_SECURITY", "starttls"),
        MAIL_FROM=env("MAIL_FROM") or env("SMTP_USER"),
        MAIL_ASYNC=not SERVERLESS,  # serverless freezes background threads after the response
    )
    if test_config:
        app.config.update(test_config)
        if "DATABASE" not in test_config:
            app.config["DATABASE"] = str(Path(app.config["INSTANCE_PATH"]) / "astra.db")

    if not app.config["ADMIN_PASSWORD"]:
        logging.getLogger("astra").warning(
            "ADMIN_PASSWORD is not set: the organizer login is disabled until you set it in .env"
        )

    dbm.init_db(app.config["DATABASE"])
    app.teardown_appcontext(dbm.close_db)

    # ---------- CSRF ----------
    def csrf_token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(24)
        return session["csrf"]

    @app.before_request
    def check_csrf():
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token") or ""
            if not hmac.compare_digest(sent, session.get("csrf", "\0")):
                if request.path.startswith("/api/"):
                    return jsonify(error="Session expired. Reload the page."), 400
                abort(400)

    @app.after_request
    def security_headers(resp):
        resp.headers["Content-Security-Policy"] = CSP
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"  # pass URLs contain the secret token
        resp.headers["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=()"
        if request.path.startswith(("/admin", "/api", "/pass", "/registered")):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.context_processor
    def inject():
        return {"csrf_token": csrf_token, "event": dbm.get_settings(dbm.get_db()),
                "is_admin": bool(session.get("admin"))}

    @app.errorhandler(400)
    def bad_request(_e):
        return render_template("error.html", code=400, title="Signal interrupted",
                               message="That request could not be verified. Go back, reload the page and try again."), 400

    @app.errorhandler(404)
    def not_found(_e):
        return render_template("error.html", code=404, title="Unrecognized signal",
                               message="We could not find that page or pass."), 404

    @app.errorhandler(413)
    def too_large(_e):
        return render_template("error.html", code=413, title="Transmission too large",
                               message="That request was too large."), 413

    @app.errorhandler(500)
    def server_error(_e):
        return render_template("error.html", code=500, title="Something went dark",
                               message="An unexpected error occurred. Please try again."), 500

    from . import admin, public
    app.register_blueprint(public.bp)
    app.register_blueprint(admin.bp)
    return app
