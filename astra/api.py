"""JSON endpoints for the door scanner and organizer dashboards, plus the email cron."""
import hmac

from flask import Blueprint, current_app, g, jsonify, request

from . import mailq, registry
from . import db as dbm
from .auth import current_organizer, door_required, organizer_required, own_event
from .timefmt import date_long, stamp
from .validation import clean_name, clean_text, normalize_email, normalize_phone

bp = Blueprint("api", __name__)


def _person(a):
    if not a:
        return None
    p = {"id": a["id"], "name": a["full_name"], "organization": a["organization"], "star_id": a["star_id"],
         "status": a["status"], "checked_in_at": a["checked_in_at"], "checked_in_label": stamp(a["checked_in_at"]),
         "checked_in_by": a["checked_in_by"]}
    if current_organizer():  # door staff get only what they need to admit someone (RA 10173 data minimisation)
        p["email"] = a["email"]
    return p


def _verdict(out, event_id):
    a, r = out["attendee"], out["result"]
    first = a["full_name"].split()[0] if a else ""
    who = f" by {a['checked_in_by']}" if a and a["checked_in_by"] else ""
    titles = {
        "CHECKED_IN": ("Checked in", f"Welcome, {first}."),
        "DUPLICATE": ("Already checked in", f"Checked in at {stamp(a['checked_in_at']) if a else ''}{who}. Don't admit twice."),
        "REVOKED": ("Ticket revoked", "An organizer marked this ticket invalid. Don't admit; call the organizer."),
        "CANCELLED": ("Registration cancelled", "This registration was cancelled. Send them to the help desk."),
        "WRONG_EVENT": ("Wrong event", f"This ticket is for {out['other_event']['title']} on {date_long(out['other_event']['starts_at'])}."
                        if out.get("other_event") else "This ticket is for another event."),
        "INVALID": ("Not a valid ticket", "This code doesn't match any ticket. Type their Star ID or search by name."),
    }
    t, m = titles[r]
    return jsonify(result=r, title=t, message=m, attendee=_person(a), stats=registry.stats(dbm.get_db(), event_id))


@bp.route("/api/events/<int:event_id>/scan", methods=["POST"])
@door_required
def scan(event_id):
    code = (request.get_json(silent=True) or {}).get("code")
    if not isinstance(code, str) or not code.strip() or len(code) > 300:
        return jsonify(error="No code received. Scan again.", code="empty"), 400
    return _verdict(registry.check_in(dbm.get_db(), event_id, code=code, operator=g.operator), event_id)


@bp.route("/api/events/<int:event_id>/checkin", methods=["POST"])
@door_required
def manual_checkin(event_id):
    aid = (request.get_json(silent=True) or {}).get("attendee_id")
    if not isinstance(aid, int):
        return jsonify(error="Pick a person from the search results."), 400
    return _verdict(registry.check_in(dbm.get_db(), event_id, operator=g.operator, attendee_id=aid), event_id)


@bp.route("/api/events/<int:event_id>/undo", methods=["POST"])
@door_required
def undo(event_id):
    aid = (request.get_json(silent=True) or {}).get("attendee_id")
    ok = isinstance(aid, int) and registry.undo(dbm.get_db(), event_id, aid, g.operator)
    return jsonify(ok=bool(ok), stats=registry.stats(dbm.get_db(), event_id),
                   message="Check-in undone." if ok else "Nothing to undo: that person isn't checked in.")


@bp.route("/api/events/<int:event_id>/search")
@door_required
def search(event_id):
    found = registry.search(dbm.get_db(), event_id, request.args.get("q", ""))
    return jsonify(results=[_person(a) for a in found])


@bp.route("/api/events/<int:event_id>/walkin", methods=["POST"])
@door_required
def walkin(event_id):
    d = request.get_json(silent=True) or {}
    name = clean_name(d.get("full_name", ""))
    email = normalize_email(d.get("email", ""))
    phone_raw = (d.get("phone") or "").strip()
    phone = normalize_phone(phone_raw) if phone_raw else ""
    errors = {}
    if not name:
        errors["full_name"] = "Enter their full name."
    if not email:
        errors["email"] = "Enter their email so they get a ticket."
    if phone is None:
        errors["phone"] = "Use a number like 0917 123 4567, or leave it blank."
    if not d.get("consent"):
        errors["consent"] = "Confirm they agreed to the privacy notice."
    if errors:
        return jsonify(error="Check the highlighted fields.", errors=errors), 422
    conn = dbm.get_db()
    data = {"full_name": name, "email": email, "organization": clean_text(d.get("organization"), 120) or "Walk-in",
            "phone": phone, "consent": True, "extra": {}}
    try:
        a = registry.register(conn, g.event, data, source="walk-in", enforce_state=False)
    except registry.Duplicate as dup:
        a = dup.row
    else:
        mailq.process(dict(current_app.config), conn, limit=1, attendee_id=a["id"])  # send their ticket now
    return _verdict(registry.check_in(conn, event_id, operator=g.operator, attendee_id=a["id"]), event_id)


@bp.route("/api/events/<int:event_id>/stats")
@door_required
def door_stats(event_id):
    return jsonify(stats=registry.stats(dbm.get_db(), event_id))


@bp.route("/api/events/<int:event_id>/summary")
@organizer_required
def summary(event_id):
    own_event(event_id)
    conn = dbm.get_db()
    pumped = mailq.process(dict(current_app.config), conn, limit=5, event_id=event_id, budget_s=10)  # drains the queue while the dashboard is open
    return jsonify(stats=registry.stats(conn, event_id), activity=registry.activity(conn, event_id),
                   sky=registry.sky_rows(conn, event_id), arrivals=registry.arrival_times(conn, event_id),
                   orgs=registry.org_breakdown(conn, event_id), mail=mailq.backlog(conn, event_id), pumped=pumped)


@bp.route("/api/cron/email", methods=["GET", "POST"])
def cron_email():
    secret = current_app.config.get("CRON_SECRET") or ""
    got = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    if not secret or not hmac.compare_digest(got, secret):
        return jsonify(error="unauthorized"), 401
    return jsonify(mailq.process(dict(current_app.config), dbm.get_db(), limit=40, budget_s=22))
