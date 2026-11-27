"""Organizer pages. Every event route goes through auth.own_event, which 404s for other organizers' events."""
import csv
import io
import json

from flask import (Blueprint, Response, abort, current_app, flash, redirect, render_template, request, session,
                   url_for)

from . import auth, mailq, registry
from . import db as dbm
from . import events as evs
from .auth import current_organizer, organizer_required, own_event, owner_required
from .timefmt import to_local_input
from .validation import clean_name, clean_text, normalize_email, normalize_phone

bp = Blueprint("admin", __name__)


def _safe_next(target):
    return target if target and target.startswith("/") and not target.startswith("//") else None


@bp.route("/admin/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        if current_organizer():
            return redirect(url_for("admin.home"))
        return render_template("admin/login.html", error=None)
    ident = (request.form.get("email") or request.form.get("username") or "").strip().lower()
    conn = dbm.get_db()
    if not conn.one("SELECT id FROM organizers LIMIT 1"):
        return render_template("admin/login.html", error="Sign-in isn't set up yet. Set ADMIN_EMAIL and ADMIN_PASSWORD on the server."), 503
    if not dbm.hit(conn, f"login:{ident}:{auth.client_ip()}", *auth.LOGIN_LIMIT):
        return render_template("admin/login.html", error="Too many attempts. Wait 15 minutes, then try again."), 429
    org = auth.verify_login(conn, ident, request.form.get("password", ""))
    if not org:
        return render_template("admin/login.html", error="That email and password don't match an organizer account."), 401
    session.clear()
    session["org_id"] = org["id"]
    return redirect(_safe_next(request.args.get("next")) or url_for("admin.home"), 303)


@bp.route("/admin/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("admin.login"), 303)


@bp.route("/admin")
@organizer_required
def home():
    conn = dbm.get_db()
    rows = conn.all("SELECT * FROM events WHERE organizer_id = ? ORDER BY starts_at DESC", (current_organizer()["id"],))
    for ev in rows[:3]:  # opportunistic queue drain; the cron is only daily on the free plan
        if mailq.process(dict(current_app.config), conn, limit=3, event_id=ev["id"], budget_s=8)["out_of_time"]:
            break
    cards = []
    for ev in rows:
        s = registry.stats(conn, ev["id"])
        cards.append({"ev": ev, "s": s, "state": evs.state(ev, s["total"])})
    return render_template("admin/events.html", cards=cards, active="events")


# ---------- event create / edit ----------
def _form_values(ev):
    if not ev:
        return {"status": "draft"}
    v = dict(ev)
    for k in ("starts_at", "ends_at", "reg_opens_at", "reg_closes_at"):
        v[k] = to_local_input(ev[k])
    v["extra_fields"] = evs.fields_to_text(ev["extra_fields"])
    v["capacity"] = ev["capacity"] or ""
    return v


@bp.route("/admin/events/new", methods=["GET", "POST"])
@organizer_required
def event_new():
    if request.method == "GET":
        return render_template("admin/event_form.html", ev=None, values=_form_values(None), errors={}, active="new")
    conn = dbm.get_db()
    v, errors = evs.read_form(request.form, conn, request.files)
    if errors:
        return render_template("admin/event_form.html", ev=None, values=dict(request.form), errors=errors, active="new"), 422
    eid = evs.save(conn, current_organizer()["id"], v)
    flash("Event created." + (" It's live: share the link below." if v["status"] == "published" else " It's a draft until you publish it."), "ok")
    return redirect(url_for("admin.event_dashboard", event_id=eid), 303)


@bp.route("/admin/events/<int:event_id>/edit", methods=["GET", "POST"])
@organizer_required
def event_edit(event_id):
    ev = own_event(event_id)
    if request.method == "GET":
        return render_template("admin/event_form.html", ev=ev, values=_form_values(ev), errors={}, active="edit")
    conn = dbm.get_db()
    v, errors = evs.read_form(request.form, conn, request.files, existing=ev)
    if errors:
        return render_template("admin/event_form.html", ev=ev, values=dict(request.form), errors=errors, active="edit"), 422
    evs.save(conn, ev["organizer_id"], v, existing=ev)
    changed = any(v[k] != ev[k] for k in ("starts_at", "ends_at", "venue")) or (v["status"] == "cancelled" != ev["status"])
    sent = 0
    if request.form.get("notify") and changed:
        sent = mailq.queue_many(conn, event_id, "change")
    flash("Saved." + (f" {sent} registrant{'s' if sent != 1 else ''} will be emailed about the change." if sent else ""), "ok")
    return redirect(url_for("admin.event_dashboard", event_id=event_id), 303)


@bp.route("/admin/events/<int:event_id>/status", methods=["POST"])
@organizer_required
def event_status(event_id):
    ev = own_event(event_id)
    status = request.form.get("status")
    if status not in evs.STATUSES:
        abort(400)
    conn = dbm.get_db()
    conn.execute("UPDATE events SET status = ?, updated_at = ? WHERE id = ?", (status, dbm.now_iso(), event_id))
    sent = 0
    if status == "cancelled" and request.form.get("notify"):
        sent = mailq.queue_many(conn, event_id, "change")
    label = {"published": "Published. Registration is open.", "closed": "Registration closed.",
             "cancelled": "Event cancelled.", "draft": "Moved back to draft. The public page is hidden."}[status]
    flash(label + (f" {sent} registrants will be emailed." if sent else ""), "ok")
    return redirect(url_for("admin.event_dashboard", event_id=event_id), 303)


# ---------- per-event pages ----------
@bp.route("/admin/events/<int:event_id>")
@organizer_required
def event_dashboard(event_id):
    ev = own_event(event_id)
    conn = dbm.get_db()
    s = registry.stats(conn, event_id)
    return render_template("admin/dashboard.html", ev=ev, s=s, state=evs.state(ev, s["total"]),
                           activity=registry.activity(conn, event_id), mail=mailq.backlog(conn, event_id),
                           public_url=current_app.config["BASE_URL"] + url_for("public.event_page", slug=ev["slug"]),
                           door_url=current_app.config["BASE_URL"] + url_for("public.staff_login", slug=ev["slug"]),
                           active="overview")


@bp.route("/admin/events/<int:event_id>/attendees")
@organizer_required
def attendees(event_id):
    ev = own_event(event_id)
    conn = dbm.get_db()
    q, status, view = request.args.get("q", ""), request.args.get("status", ""), request.args.get("view", "")
    return render_template("admin/attendees.html", ev=ev, rows=registry.search_all(conn, event_id, q, status, view),
                           q=q, status=status, view=view, counts=registry.counts(conn, event_id), active="attendees")


def _csv_safe(v):
    v = "" if v is None else str(v)
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


@bp.route("/admin/events/<int:event_id>/attendees.csv")
@organizer_required
def attendees_csv(event_id):
    ev = own_event(event_id)
    conn = dbm.get_db()
    rows = registry.search_all(conn, event_id, request.args.get("q", ""), request.args.get("status", ""), request.args.get("view", ""))
    labels = [f["label"] for f in evs.fields_of(ev)]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["star_id", "full_name", "email", "organization", "phone", "status", "source", "registered_at_utc",
                "checked_in_at_utc", "checked_in_by", "consent_at_utc"] + labels)
    for r in rows:
        extra = json.loads(r["extra"] or "{}")
        w.writerow([_csv_safe(r[k]) for k in ("star_id", "full_name", "email", "organization", "phone", "status", "source",
                                              "registered_at", "checked_in_at", "checked_in_by", "consent_at")]
                   + [_csv_safe(extra.get(lb, "")) for lb in labels])
    return Response("﻿" + buf.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename={ev['slug']}-attendees.csv"})


def _attendee(event_id, aid):
    a = dbm.get_db().one("SELECT * FROM attendees WHERE id = ? AND event_id = ?", (aid, event_id))
    if not a:
        abort(404)
    return a


@bp.route("/admin/events/<int:event_id>/attendees/<int:aid>")
@organizer_required
def attendee(event_id, aid):
    ev = own_event(event_id)
    a = _attendee(event_id, aid)
    conn = dbm.get_db()
    return render_template("admin/attendee.html", ev=ev, a=a, extra=json.loads(a["extra"] or "{}"),
                           history=conn.all("SELECT * FROM checkins WHERE attendee_id = ? ORDER BY id DESC", (aid,)),
                           mails=conn.all("SELECT * FROM email_log WHERE attendee_id = ? ORDER BY id DESC", (aid,)),
                           active="attendees")


@bp.route("/admin/events/<int:event_id>/attendees/<int:aid>/resend", methods=["POST"])
@organizer_required
def resend(event_id, aid):
    own_event(event_id)
    a = _attendee(event_id, aid)
    conn = dbm.get_db()
    mailq.queue(conn, a["id"], event_id, "resend")
    out = mailq.process(dict(current_app.config), conn, limit=2, attendee_id=a["id"])
    if out["sent"]:
        flash("Ticket email sent.", "ok")
    elif out["capped"]:
        flash("Today's email limit is reached. The ticket is queued and will go out automatically.", "warn")
    else:
        flash("The email couldn't be sent. It's queued and will be retried. Check Email delivery for the reason.", "error")
    return redirect(url_for("admin.attendee", event_id=event_id, aid=aid), 303)


@bp.route("/admin/events/<int:event_id>/attendees/<int:aid>/cancel", methods=["POST"])
@organizer_required
def cancel_registration(event_id, aid):
    own_event(event_id)
    registry.set_status(dbm.get_db(), event_id, _attendee(event_id, aid)["id"], "CANCELLED", current_organizer()["email"])
    flash("Registration cancelled. The seat is free and the ticket will no longer scan.", "ok")
    return redirect(url_for("admin.attendee", event_id=event_id, aid=aid), 303)


@bp.route("/admin/events/<int:event_id>/attendees/<int:aid>/validity", methods=["POST"])
@organizer_required
def validity(event_id, aid):
    own_event(event_id)
    a = _attendee(event_id, aid)
    action = "RESTORE" if request.form.get("action") == "restore" else "INVALID"
    if not registry.set_status(dbm.get_db(), event_id, a["id"], action, current_organizer()["email"]):
        flash("Can't restore: the event is full. Raise the seat count first, or cancel someone else.", "error")
    else:
        flash("Ticket restored." if action == "RESTORE" else "Ticket marked invalid. It will be rejected at the door.", "ok")
    return redirect(url_for("admin.attendee", event_id=event_id, aid=aid), 303)


@bp.route("/admin/events/<int:event_id>/attendees/<int:aid>/edit", methods=["POST"])
@organizer_required
def attendee_edit(event_id, aid):
    own_event(event_id)
    a = _attendee(event_id, aid)
    name = clean_name(request.form.get("full_name", ""))
    email = normalize_email(request.form.get("email", ""))
    phone = normalize_phone(request.form.get("phone", "")) if request.form.get("phone", "").strip() else ""
    org = clean_text(request.form.get("organization"), 120)
    if not name or not email or phone is None:
        flash("Check the name, email and phone number, then save again.", "error")
    else:
        conn = dbm.get_db()
        try:
            conn.execute("UPDATE attendees SET full_name = ?, email = ?, phone = ?, organization = ? WHERE id = ?",
                         (name, email, phone, org, a["id"]))
            flash("Details saved." + (" Use “Resend ticket” to send it to the new address." if email != a["email"] else ""), "ok")
        except dbm.INTEGRITY_ERRORS:
            flash("Another registration for this event already uses that email.", "error")
    return redirect(url_for("admin.attendee", event_id=event_id, aid=aid), 303)


@bp.route("/admin/events/<int:event_id>/announce", methods=["GET", "POST"])
@organizer_required
def announce(event_id):
    ev = own_event(event_id)
    conn = dbm.get_db()
    if request.method == "GET":
        return render_template("admin/announce.html", ev=ev, count=registry.stats(conn, event_id)["total"], errors={},
                               values={}, active="announce")
    subject = clean_text(request.form.get("subject"), 120)
    message = (request.form.get("message") or "").replace("\r\n", "\n").strip()[:4000]
    errors = {}
    if len(subject) < 3:
        errors["subject"] = "Write a short subject line."
    if len(message) < 3:
        errors["message"] = "Write the message you want to send."
    if errors:
        return render_template("admin/announce.html", ev=ev, count=registry.stats(conn, event_id)["total"], errors=errors,
                               values=request.form, active="announce"), 422
    n = mailq.queue_many(conn, event_id, "announcement", subject, message)
    flash(f"Message queued for {n} registrant{'s' if n != 1 else ''}. It sends over the next few minutes; track it under Email delivery.", "ok")
    return redirect(url_for("admin.event_dashboard", event_id=event_id), 303)


@bp.route("/admin/events/<int:event_id>/scan")
@organizer_required
def scan(event_id):
    ev = own_event(event_id)
    return render_template("door.html", ev=ev, operator=current_organizer()["email"],
                           stats=registry.stats(dbm.get_db(), event_id), staff_mode=False)


@bp.route("/admin/events/<int:event_id>/door-pin", methods=["POST"])
@organizer_required
def door_pin(event_id):
    own_event(event_id)
    pin = evs.new_pin()
    dbm.get_db().execute("UPDATE events SET staff_pin_hash = ?, updated_at = ? WHERE id = ?",
                         (auth.hash_password(pin), dbm.now_iso(), event_id))
    flash(f"New door PIN: {pin}. Write it down now; it won't be shown again. Staff signed in with the old PIN are signed out.", "pin")
    return redirect(url_for("admin.event_dashboard", event_id=event_id), 303)


# ---------- account, team, email ----------
@bp.route("/admin/team", methods=["GET", "POST"])
@owner_required
def team():
    conn = dbm.get_db()
    errors = {}
    if request.method == "POST":
        name = clean_name(request.form.get("name", ""))
        email = normalize_email(request.form.get("email", ""))
        pw = request.form.get("password", "")
        if not name:
            errors["name"] = "Enter their name."
        if not email:
            errors["email"] = "Enter their email address."
        if len(pw) < 12:
            errors["password"] = "Use at least 12 characters."
        if not errors:
            try:
                conn.execute("INSERT INTO organizers(email, name, password_hash, created_at) VALUES (?,?,?,?)",
                             (email, name, auth.hash_password(pw), dbm.now_iso()))
                flash(f"{name} can now sign in with {email}. Share the password with them privately.", "ok")
                return redirect(url_for("admin.team"), 303)
            except dbm.INTEGRITY_ERRORS:
                errors["email"] = "An organizer with that email already exists."
    people = conn.all("SELECT id, email, name, is_owner, created_at FROM organizers ORDER BY id")
    return render_template("admin/team.html", people=people, errors=errors, values=request.form, active="team"), (422 if errors else 200)


@bp.route("/admin/team/<int:org_id>/password", methods=["POST"])
@owner_required
def team_password(org_id):
    conn = dbm.get_db()
    pw = request.form.get("password", "")
    if len(pw) < 12:
        flash("Use at least 12 characters for the new password.", "error")
    elif conn.execute("UPDATE organizers SET password_hash = ? WHERE id = ?", (auth.hash_password(pw), org_id)).rowcount:
        flash("Password reset. Share it with them privately.", "ok")
    return redirect(url_for("admin.team"), 303)


@bp.route("/admin/team/<int:org_id>/remove", methods=["POST"])
@owner_required
def team_remove(org_id):
    conn = dbm.get_db()
    person = conn.one("SELECT * FROM organizers WHERE id = ?", (org_id,))
    if not person or person["is_owner"]:
        flash("The owner account can't be removed.", "error")
    elif conn.one("SELECT COUNT(*) AS n FROM events WHERE organizer_id = ?", (org_id,))["n"]:
        flash(f"{person['name']} still has events. Cancel or finish those first; attendee data stays with the events.", "error")
    else:
        conn.execute("DELETE FROM organizers WHERE id = ?", (org_id,))
        flash(f"{person['name']} was removed and can no longer sign in.", "ok")
    return redirect(url_for("admin.team"), 303)


@bp.route("/admin/account", methods=["GET", "POST"])
@organizer_required
def account():
    if request.method == "POST":
        conn = dbm.get_db()
        org = current_organizer()
        if not auth.verify_login(conn, org["email"], request.form.get("current", "")):
            flash("Your current password isn't right.", "error")
        elif len(request.form.get("new", "")) < 12:
            flash("Use at least 12 characters for the new password.", "error")
        else:
            conn.execute("UPDATE organizers SET password_hash = ? WHERE id = ?", (auth.hash_password(request.form["new"]), org["id"]))
            flash("Password changed.", "ok")
        return redirect(url_for("admin.account"), 303)
    return render_template("admin/account.html", active="account")


@bp.route("/admin/email", methods=["GET", "POST"])
@organizer_required
def email_log():
    conn = dbm.get_db()
    org = current_organizer()
    if request.method == "POST":
        total = {"sent": 0, "failed": 0, "capped": False}
        for ev in conn.all("SELECT id FROM events WHERE organizer_id = ?", (org["id"],)):
            out = mailq.process(dict(current_app.config), conn, limit=25, event_id=ev["id"], budget_s=20)
            if out["out_of_time"]:
                total["capped"] = True
            total["sent"] += out["sent"]; total["failed"] += out["failed"]; total["capped"] |= out["capped"]
        flash(f"Sent {total['sent']}, failed {total['failed']}." + (" Daily limit reached; the rest stay queued." if total["capped"] else ""),
              "ok" if not total["failed"] else "warn")
        return redirect(url_for("admin.email_log"), 303)
    rows = conn.all(
        "SELECT l.*, a.full_name, a.email, e.title FROM email_log l JOIN events e ON e.id = l.event_id "
        "LEFT JOIN attendees a ON a.id = l.attendee_id WHERE e.organizer_id = ? ORDER BY l.id DESC LIMIT 200", (org["id"],))
    counts = {}
    for r in conn.all("SELECT l.status, COUNT(*) AS n FROM email_log l JOIN events e ON e.id = l.event_id "
                      "WHERE e.organizer_id = ? GROUP BY l.status", (org["id"],)):
        counts[r["status"]] = r["n"]
    return render_template("admin/email.html", rows=rows, counts=counts, sent24=mailq.sent_last_24h(conn),
                           cap=mailq.daily_cap(current_app.config), smtp=bool(current_app.config.get("SMTP_HOST")),
                           active="email")
