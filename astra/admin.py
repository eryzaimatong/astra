"""Organizer-only routes: login, Mission Control, attendees, scanner, settings, JSON API."""
import csv
import hmac
import io
import time
from functools import wraps

from flask import (Blueprint, Response, abort, current_app, flash, jsonify, redirect,
                   render_template, request, session, url_for)

from . import db as dbm
from . import mailer
from .public import pass_url
from .qr import qr_png_bytes

bp = Blueprint("admin", __name__)

_attempts = {}  # ip -> [count, window_start]
MAX_ATTEMPTS, WINDOW = 5, 300


def login_required(view):
    @wraps(view)
    def wrapped(*a, **kw):
        if not session.get("admin"):
            if request.path.startswith("/api/"):
                return jsonify(error="Organizer sign-in required."), 401
            return redirect(url_for("admin.login", next=request.full_path.rstrip("?")))
        return view(*a, **kw)
    return wrapped


def _safe_next(target):
    return target if target and target.startswith("/") and not target.startswith("//") else None


def _throttled(ip):
    rec = _attempts.get(ip)
    if rec and time.time() - rec[1] > WINDOW:
        _attempts.pop(ip, None)
        rec = None
    return bool(rec and rec[0] >= MAX_ATTEMPTS)


@bp.route("/admin/login", methods=["GET", "POST"])
def login():
    cfg = current_app.config
    error = None
    if request.method == "POST":
        ip = request.remote_addr or "?"
        if not cfg["ADMIN_PASSWORD"]:
            error = "Organizer login is not configured. Set ADMIN_PASSWORD in the .env file."
        elif _throttled(ip):
            error = "Too many attempts. Please wait a few minutes and try again."
        else:
            ok_user = hmac.compare_digest(request.form.get("username", ""), cfg["ADMIN_USERNAME"])
            ok_pass = hmac.compare_digest(request.form.get("password", ""), cfg["ADMIN_PASSWORD"])
            if ok_user and ok_pass:
                _attempts.pop(ip, None)
                session.clear()
                session["admin"] = cfg["ADMIN_USERNAME"]
                return redirect(_safe_next(request.args.get("next")) or url_for("admin.dashboard"))
            rec = _attempts.setdefault(ip, [0, time.time()])
            rec[0] += 1
            error = "Those credentials were not recognized."
        return render_template("admin/login.html", error=error), 401
    if session.get("admin"):
        return redirect(url_for("admin.dashboard"))
    return render_template("admin/login.html", error=None)


@bp.route("/admin/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("admin.login"))


# ---------- Mission Control ----------
@bp.route("/admin")
@login_required
def dashboard():
    conn = dbm.get_db()
    return render_template("admin/dashboard.html", s=dbm.stats(conn),
                           activity=dbm.recent_activity(conn, 8), active="dashboard")


def _dashboard_payload(conn):
    return {
        "stats": dbm.stats(conn),
        "activity": dbm.recent_activity(conn, 8),
        "sky": dbm.sky_rows(conn),
        "arrivals": dbm.arrival_times(conn),
        "orgs": dbm.org_breakdown(conn),
    }


@bp.route("/api/summary")
@login_required
def api_summary():
    return jsonify(_dashboard_payload(dbm.get_db()))


# ---------- attendees ----------
@bp.route("/admin/attendees")
@login_required
def attendees():
    q, status = request.args.get("q", ""), request.args.get("status", "")
    rows = dbm.search(dbm.get_db(), q, status)
    return render_template("admin/attendees.html", rows=rows, q=q, status=status, active="attendees",
                           counts=dbm.status_counts(dbm.get_db()))


def _csv_safe(v):
    v = "" if v is None else str(v)
    return "'" + v if v[:1] in "=+-@\t\r" else v  # neutralise spreadsheet formula injection


@bp.route("/admin/attendees.csv")
@login_required
def attendees_csv():
    rows = dbm.search(dbm.get_db(), request.args.get("q", ""), request.args.get("status", ""))
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["star_id", "full_name", "email", "organization", "phone", "status",
                "registered_at_utc", "checked_in_at_utc"])
    for r in rows:
        w.writerow([_csv_safe(r[k]) for k in ("star_id", "full_name", "email", "organization",
                                               "phone", "status", "registered_at", "checked_in_at")])
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=astra-attendees.csv"})


def _get_or_404(attendee_id):
    row = dbm.get_by_id(dbm.get_db(), attendee_id)
    if row is None:
        abort(404)
    return row


@bp.route("/admin/attendees/<int:attendee_id>")
@login_required
def attendee_detail(attendee_id):
    a = _get_or_404(attendee_id)
    conn = dbm.get_db()
    return render_template("admin/attendee.html", a=a, history=dbm.attendee_history(conn, a["id"]),
                           rank=dbm.rank_of(conn, a["id"]), active="attendees")


@bp.route("/admin/attendees/<int:attendee_id>/validity", methods=["POST"])
@login_required
def set_validity(attendee_id):
    a = _get_or_404(attendee_id)
    valid = request.form.get("action") == "restore"
    dbm.set_valid(dbm.get_db(), a["id"], valid)
    flash("Pass restored." if valid else "Pass marked invalid. It will no longer check in.", "ok")
    return redirect(url_for("admin.attendee_detail", attendee_id=a["id"]))


@bp.route("/admin/attendees/<int:attendee_id>/resend", methods=["POST"])
@login_required
def resend(attendee_id):
    a = _get_or_404(attendee_id)
    conn = dbm.get_db()
    cfg = dict(current_app.config)
    cfg["MAIL_ASYNC"] = False
    status, err = mailer.queue_confirmation(cfg, a, dbm.get_settings(conn),
                                            qr_png_bytes(a["token"]), pass_url(a["token"]))
    if status == "sent":
        flash("Confirmation email sent.", "ok")
    elif status == "saved_locally":
        flash("SMTP is not configured, so the email was saved to instance/outbox instead of sent.", "warn")
    else:
        flash("Email failed: " + (err or "unknown error"), "error")
    return redirect(url_for("admin.attendee_detail", attendee_id=a["id"]))


# ---------- arrival verification ----------
@bp.route("/admin/scan")
@login_required
def scan():
    return render_template("admin/scan.html", s=dbm.stats(dbm.get_db()), active="scan")


MESSAGES = {
    "CHECKED_IN": ("Star Illuminated", "Arrival verified. Welcome in."),
    "DUPLICATE": ("Already Checked In", "This pass has already been used."),
    "REVOKED": ("Pass Revoked", "This pass was marked invalid by an organizer. Do not admit; refer to a supervisor."),
    "INVALID": ("Unrecognized Signal", "This code does not match any registered attendee."),
}


@bp.route("/api/scan", methods=["POST"])
@login_required
def api_scan():
    payload = request.get_json(silent=True) or {}
    code = payload.get("code")
    if not isinstance(code, str) or not code.strip() or len(code) > 200:
        return jsonify(error="No code received."), 400
    conn = dbm.get_db()
    out = dbm.check_in(conn, code, operator=session.get("admin"))
    title, message = MESSAGES[out["result"]]
    a = out["attendee"]
    return jsonify(
        result=out["result"], title=title, message=message,
        attendee=None if a is None else {
            "id": a["id"], "name": a["full_name"], "organization": a["organization"],
            "star_id": a["star_id"], "email": a["email"], "status": a["status"],
            "checked_in_at": a["checked_in_at"],
        },
        stats=dbm.stats(conn),
    )


# ---------- settings ----------
@bp.route("/admin/settings", methods=["GET", "POST"])
@login_required
def settings():
    conn = dbm.get_db()
    if request.method == "POST":
        vals = {k: " ".join(request.form.get(k, "").split())[:120] for k in dbm.DEFAULT_SETTINGS}
        if not vals["event_name"]:
            flash("Event name is required.", "error")
        else:
            dbm.save_settings(conn, vals)
            flash("Event details saved.", "ok")
        return redirect(url_for("admin.settings"))
    cfg = current_app.config
    return render_template("admin/settings.html", active="settings", smtp=mailer.smtp_configured(cfg),
                           mail_from=cfg.get("MAIL_FROM"), base_url=cfg["BASE_URL"])
