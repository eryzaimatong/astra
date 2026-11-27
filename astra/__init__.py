"""ASTRA: multi-event registration, QR tickets and door check-in."""
import hmac
import logging
import os
import secrets
import time
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, abort, g, jsonify, render_template, request, session

from . import db as dbm

ROOT = Path(__file__).resolve().parent.parent
SERVERLESS = bool(os.environ.get("VERCEL"))
log = logging.getLogger("astra")
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")

CSP = (
    "default-src 'self'; "
    "script-src 'self' https://unpkg.com; "
    "style-src 'self' https://fonts.googleapis.com; "
    "font-src https://fonts.gstatic.com; "
    "img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; "
    "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)


def _secret_key(instance_path):
    env = os.environ.get("SECRET_KEY")
    if env:
        return env
    if SERVERLESS:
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
    instance_path = (test_config or {}).get("INSTANCE_PATH") or env("ASTRA_INSTANCE") or (
        "/tmp/astra" if SERVERLESS else str(ROOT / "instance"))
    Path(instance_path).mkdir(parents=True, exist_ok=True)
    app = Flask(__name__, instance_path=instance_path)
    base_url = (env("BASE_URL", "http://localhost:5000") or "").rstrip("/")
    app.config.update(
        INSTANCE_PATH=instance_path,
        DATABASE=env("DATABASE_URL") or str(Path(instance_path) / "astra.db"),
        BASE_URL=base_url, SERVERLESS=SERVERLESS,
        SECRET_KEY=(test_config or {}).get("SECRET_KEY") or _secret_key(instance_path),
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=base_url.startswith("https://"),
        PERMANENT_SESSION_LIFETIME=60 * 60 * 14,  # a full event day
        MAX_CONTENT_LENGTH=5 * 1024 * 1024,       # banner uploads; text forms are capped per field
        ADMIN_EMAIL=env("ADMIN_EMAIL") or env("ADMIN_USERNAME"), ADMIN_PASSWORD=env("ADMIN_PASSWORD"),
        SMTP_HOST=env("SMTP_HOST"), SMTP_PORT=env("SMTP_PORT", "587"), SMTP_USER=env("SMTP_USER"),
        SMTP_PASSWORD=env("SMTP_PASSWORD"), SMTP_SECURITY=env("SMTP_SECURITY", "starttls"),
        MAIL_FROM=env("MAIL_FROM") or env("SMTP_USER"), MAIL_DAILY_LIMIT=int(env("MAIL_DAILY_LIMIT")) if env("MAIL_DAILY_LIMIT") else None,
        MAIL_ASYNC=not SERVERLESS, CRON_SECRET=env("CRON_SECRET"),
        # registrations per IP per 10 min. Carrier-grade NAT and campus/venue wifi put hundreds of people on
        # one IP, so this is only a flood guard; the per-email limit and honeypot do the real work.
        REG_IP_LIMIT=(int(env("REG_IP_LIMIT", "1000") or 1000), 600),
    )
    if test_config:
        app.config.update(test_config)
        if "DATABASE" not in test_config:
            app.config["DATABASE"] = str(Path(app.config["INSTANCE_PATH"]) / "astra.db")

    dbm.init_db(app.config["DATABASE"])
    conn = dbm.connect(app.config["DATABASE"])
    try:
        from .auth import bootstrap_owner
        owner = bootstrap_owner(conn, app.config["ADMIN_EMAIL"], app.config["ADMIN_PASSWORD"])
        if owner:
            legacy = ({r["key"]: r["value"] for r in conn.all("SELECT key, value FROM settings")}
                      if "settings" in dbm._tables(conn) else {})
            dbm.adopt_legacy_rows(conn, owner, legacy)
        elif not app.config["ADMIN_PASSWORD"]:
            log.warning("ADMIN_PASSWORD is not set: organizer sign-in is disabled until it is")
    finally:
        conn.close()
    app.teardown_appcontext(dbm.close_db)

    # ---------- request plumbing ----------
    def csrf_token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(24)
        return session["csrf"]

    @app.before_request
    def start():
        g.request_id = secrets.token_hex(4)
        g.t0 = time.time()
        session.permanent = True
        if request.method in ("POST", "PUT", "PATCH", "DELETE") and not request.path.startswith("/api/cron/"):
            sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token") or ""
            if not hmac.compare_digest(sent, session.get("csrf", "\0")):
                if request.path.startswith("/api/") or request.is_json:
                    return jsonify(error="Your session expired. Reload the page and try again.", code="csrf"), 400
                abort(400)

    @app.after_request
    def headers(resp):
        resp.headers["Content-Security-Policy"] = CSP
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"  # ticket URLs carry the secret token
        resp.headers["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=()"
        resp.headers["X-Request-ID"] = getattr(g, "request_id", "")
        if hasattr(g, "t0"):
            resp.headers["Server-Timing"] = f"app;dur={(time.time() - g.t0) * 1000:.0f}"
        if app.config["BASE_URL"].startswith("https://"):
            resp.headers["Strict-Transport-Security"] = "max-age=31536000"
        if request.path.startswith(("/admin", "/api", "/t/", "/e/")) and "Cache-Control" not in resp.headers:
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.context_processor
    def inject():
        from .auth import current_organizer
        from . import timefmt
        return {"csrf_token": csrf_token, "organizer": current_organizer(), "tf": timefmt,
                "request_id": getattr(g, "request_id", "")}

    @app.route("/healthz")
    def healthz():
        t = time.time()
        try:
            dbm.get_db().one("SELECT 1 AS ok")
            ok = "ok"
        except Exception as exc:  # noqa: BLE001
            log.error("healthz db error rid=%s %s", g.request_id, type(exc).__name__)
            ok = "error"
        return jsonify(status="ok" if ok == "ok" else "degraded", db=ok,
                       db_ms=round((time.time() - t) * 1000)), (200 if ok == "ok" else 503)

    # ---------- errors: a human message plus a reference the organizer can quote ----------
    def page(code, title, message):
        if request.path.startswith("/api/"):
            return jsonify(error=message, code=code, request_id=g.get("request_id")), code
        return render_template("error.html", code=code, title=title, message=message), code

    app.register_error_handler(400, lambda e: page(400, "Request not accepted",
                               "Something about that request didn't check out. Go back, reload the page and try again."))
    app.register_error_handler(403, lambda e: page(403, "Not allowed", "Your account can't do that."))
    app.register_error_handler(404, lambda e: page(404, "Page not found", "That page, event or ticket doesn't exist, or the link is incomplete."))
    app.register_error_handler(413, lambda e: page(413, "File too large", "Use an image under 4 MB."))
    app.register_error_handler(429, lambda e: page(429, "Too many tries", "Please wait a few minutes, then try again."))

    @app.errorhandler(500)
    def server_error(e):
        log.exception("unhandled error rid=%s path=%s", g.get("request_id"), request.path.split("/t/")[0])
        return page(500, "Something went wrong on our side",
                    "Your information wasn't lost. Please try again in a moment. If it keeps happening, "
                    f"show the organizers this reference: {g.get('request_id')}.")

    from . import admin, api, public
    app.register_blueprint(public.bp)
    app.register_blueprint(admin.bp)
    app.register_blueprint(api.bp)
    return app
