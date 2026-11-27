"""Who may do what.

Organizers sign in with email (or username) + password and only ever see events they own.
Door staff sign in per event with that event's PIN and may only scan / check in for it.
"""
import hmac
from functools import wraps

from flask import abort, current_app, g, jsonify, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from . import db as dbm

LOGIN_LIMIT = (10, 900)    # 10 attempts per identifier+IP per 15 minutes
PIN_EVENT_LIMIT = (30, 900)  # all IPs together: 30 tries per event per 15 minutes
PIN_LIMIT = (10, 900)      # 10 PIN attempts per event+IP per 15 minutes


def client_ip():
    if current_app.config.get("SERVERLESS") or current_app.config.get("TRUST_PROXY"):
        real = request.headers.get("X-Real-IP") or request.headers.get("X-Forwarded-For", "").split(",")[0]
        if real.strip():
            return real.strip()
    return request.remote_addr or "?"


def hash_password(pw):
    return generate_password_hash(pw)


def bootstrap_owner(conn, ident, password):
    """First run: the account from ADMIN_EMAIL/ADMIN_USERNAME + ADMIN_PASSWORD becomes the owner."""
    if not ident or not password:
        return None
    row = conn.one("SELECT id FROM organizers WHERE is_owner = 1 ORDER BY id LIMIT 1")
    if row:
        return row["id"]
    row = conn.one(
        "INSERT INTO organizers(email, name, password_hash, is_owner, created_at) VALUES (?,?,?,1,?) "
        "ON CONFLICT(email) DO UPDATE SET is_owner = 1 RETURNING id",
        (ident.strip().lower(), "Owner", hash_password(password), dbm.now_iso()))
    return row["id"]


def verify_login(conn, ident, password):
    row = conn.one("SELECT * FROM organizers WHERE email = ?", ((ident or "").strip().lower(),))
    if row and check_password_hash(row["password_hash"], password or ""):
        return row
    check_password_hash(_DUMMY, password or "")  # same cost whether or not the account exists
    return None


_DUMMY = generate_password_hash("timing-equaliser")


def current_organizer():
    if "organizer" not in g:
        oid = session.get("org_id")
        g.organizer = dbm.get_db().one("SELECT id, email, name, is_owner FROM organizers WHERE id = ?", (oid,)) if oid else None
    return g.organizer


def wants_json():
    return request.path.startswith("/api/")


def organizer_required(view):
    @wraps(view)
    def wrapped(*a, **kw):
        if not current_organizer():
            if wants_json():
                return jsonify(error="Sign in as an organizer to continue."), 401
            return redirect(url_for("admin.login", next=request.full_path.rstrip("?")))
        return view(*a, **kw)
    return wrapped


def owner_required(view):
    @wraps(view)
    @organizer_required
    def wrapped(*a, **kw):
        if not current_organizer()["is_owner"]:
            abort(403)
        return view(*a, **kw)
    return wrapped


def own_event(event_id):
    """The event if the signed-in organizer owns it, else 404 (never reveal that it exists)."""
    org = current_organizer()
    ev = dbm.get_db().one("SELECT * FROM events WHERE id = ? AND organizer_id = ?", (event_id, org["id"])) if org else None
    if ev is None:
        abort(404)
    return ev


def door_access(event_id):
    """For scanner APIs: the event's owner, or staff signed in to this exact event. Returns (event, operator)."""
    org = current_organizer()
    conn = dbm.get_db()
    if org:
        ev = conn.one("SELECT * FROM events WHERE id = ? AND organizer_id = ?", (event_id, org["id"]))
        if ev:
            return ev, org["email"]
    staff = session.get("staff")
    if staff and staff.get("event_id") == event_id:
        ev = conn.one("SELECT * FROM events WHERE id = ?", (event_id,))
        if ev and ev["staff_pin_hash"] and hmac.compare_digest(staff.get("pin_v", ""), ev["staff_pin_hash"][-16:]):
            return ev, staff.get("name") or "Door staff"
    return None, None


def door_required(view):
    @wraps(view)
    def wrapped(event_id, *a, **kw):
        ev, operator = door_access(event_id)
        if not ev:
            if not current_organizer() and not session.get("staff"):
                return jsonify(error="Sign in to scan tickets."), 401
            return jsonify(error="You don't have access to this event."), 404
        g.event, g.operator = ev, operator
        return view(event_id, *a, **kw)
    return wrapped
