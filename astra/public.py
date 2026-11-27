"""Attendee-facing pages: event page + registration, ticket, lost-ticket recovery, staff door sign-in."""
import io
import json

from flask import (Blueprint, Response, abort, current_app, jsonify, redirect, render_template, request,
                   send_file, session, url_for)
from werkzeug.security import check_password_hash

from . import auth, mailq, registry
from . import db as dbm
from . import events as evs
from .tickets import ensure_qr, ics, ticket_png
from .validation import clean_name, clean_text, normalize_email, normalize_phone, suggest_email

bp = Blueprint("public", __name__)

REG_EMAIL_LIMIT = (6, 3600)    # per event+email per hour
FIND_IP_LIMIT = (30, 3600)
FIND_EMAIL_LIMIT = (3, 3600)
SEND_LIMIT = (12, 3600)


def _limited(key, limit):
    return not dbm.hit(dbm.get_db(), key, *limit)


def _event_or_404(slug):
    ev = dbm.get_db().one("SELECT * FROM events WHERE slug = ?", (slug,))
    if not ev:
        abort(404)
    if ev["status"] == "draft":
        org = auth.current_organizer()
        if not org or org["id"] != ev["organizer_id"]:
            abort(404)
    return ev


def _ticket_or_404(token):
    conn = dbm.get_db()
    a = conn.one("SELECT * FROM attendees WHERE token = ?", (token,))
    if not a:
        abort(404)
    return a, conn.one("SELECT * FROM events WHERE id = ?", (a["event_id"],))


def ticket_url(token):
    return current_app.config["BASE_URL"] + url_for("public.ticket", token=token)


@bp.route("/")
def home():
    conn = dbm.get_db()
    rows = conn.all("SELECT * FROM events WHERE status IN ('published','closed') ORDER BY starts_at")
    upcoming = []
    for ev in rows:
        st = evs.state(ev, evs.active_count(conn, ev["id"]))
        if st != "ended":
            upcoming.append({"ev": ev, "state": st})
    return render_template("home.html", upcoming=upcoming)


def _render_event(ev, values=None, errors=None, status=200, notice=None):
    conn = dbm.get_db()
    taken = evs.active_count(conn, ev["id"])
    return render_template("event.html", ev=ev, state=evs.state(ev, taken), taken=taken,
                           seats=evs.seats_left(ev, taken), fields=evs.fields_of(ev), values=values or {},
                           errors=errors or {}, notice=notice, form_id=dbm.new_token()), status


def _read_registration(ev, form):
    v, errors = {}, {}
    raw_name = form.get("full_name", "")
    v["full_name"] = clean_name(raw_name)
    if not v["full_name"]:
        errors["full_name"] = ("Shorten your name to 120 characters." if len(raw_name.strip()) > 120
                               else "Enter your full name as it should appear on your ticket.")
    email_raw = form.get("use_email") or form.get("email", "")
    v["email"] = normalize_email(email_raw)
    v["email_raw"] = email_raw.strip()
    if not v["email"]:
        errors["email"] = "Enter an email address like juan@gmail.com. Your ticket is sent there."
    elif not form.get("email_confirmed") and not form.get("use_email"):
        fix = suggest_email(v["email"])
        if fix:
            errors["email"] = f"Did you mean {fix}?"
            v["suggestion"] = fix
    org_raw = form.get("organization", "")
    v["organization"] = clean_text(org_raw, 120)
    if not v["organization"]:
        errors["organization"] = "Enter your school, company or group. Write “Independent” if none."
    elif len(" ".join(org_raw.split())) > 120:
        errors["organization"] = "Shorten this to 120 characters."
    v["phone_raw"] = form.get("phone", "").strip()[:40]
    v["phone"] = normalize_phone(v["phone_raw"])
    if not v["phone"]:
        errors["phone"] = "Enter a mobile number like 0917 123 4567."
    v["consent"] = bool(form.get("consent"))
    if not v["consent"]:
        errors["consent"] = "Tick the box to agree to the privacy notice. We can't register you without it."
    extra = {}
    for f in evs.fields_of(ev):
        val = clean_text(form.get(f"x_{f['id']}", ""), 200)
        if f["options"] and val and val not in f["options"]:
            val = ""
        if f["required"] and not val:
            errors[f"x_{f['id']}"] = "Please answer this question."
        extra[f["label"]] = val
    v["extra"] = extra
    return v, errors


@bp.route("/e/<slug>", methods=["GET", "POST"])
def event_page(slug):
    ev = _event_or_404(slug)
    if request.method == "GET":
        return _render_event(ev)
    if request.form.get("website"):  # honeypot
        abort(400)
    ip = auth.client_ip()
    if _limited(f"reg-ip:{ip}", tuple(current_app.config["REG_IP_LIMIT"])):
        return _render_event(ev, request.form, notice=("limit", "Lots of people are registering from your network right now. Wait a minute and submit again."), status=429)
    v, errors = _read_registration(ev, request.form)
    if errors:
        values = dict(request.form)
        values["email"] = v["email_raw"]
        values["suggestion"] = v.get("suggestion")
        return _render_event(ev, values, errors, 422)
    if _limited(f"reg-email:{ev['id']}:{v['email']}", REG_EMAIL_LIMIT):
        return _render_event(ev, request.form, notice=("limit", "Too many tries for this email address. Wait a few minutes, or use “Find my ticket”."), status=429)
    conn = dbm.get_db()
    mine = session.get("tickets", {})
    try:
        a = registry.register(conn, ev, v, submit_key=request.form.get("form_id"))
    except registry.Duplicate as dup:
        if mine.get(str(ev["id"])) == dup.row["token"] or (dup.row["submit_key"] and dup.row["submit_key"] == request.form.get("form_id")):
            return redirect(url_for("public.ticket", token=dup.row["token"], new=1), 303)
        return render_template("already.html", ev=ev, email=v["email"]), 409
    except registry.Full:
        return _render_event(ev, status=409)
    except registry.NotOpen:
        return _render_event(ev, status=409)
    mine[str(ev["id"])] = a["token"]
    session["tickets"] = dict(list(mine.items())[-20:])
    if current_app.config.get("MAIL_ASYNC"):
        mailq.process_in_background(dict(current_app.config), a["id"])
    return redirect(url_for("public.ticket", token=a["token"], new=1), 303)


@bp.route("/e/<slug>/banner")
def banner(slug):
    ev = _event_or_404(slug)
    if not ev["banner"]:
        abort(404)
    resp = send_file(io.BytesIO(bytes(ev["banner"])), mimetype=ev["banner_type"] or "image/jpeg")
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


@bp.route("/e/<slug>/find-ticket", methods=["GET", "POST"])
def find_ticket(slug):
    ev = _event_or_404(slug)
    if request.method == "GET":
        return render_template("find_ticket.html", ev=ev, done=False)
    ip = auth.client_ip()
    email = normalize_email(request.form.get("email", ""))
    if _limited(f"find-ip:{ip}", FIND_IP_LIMIT) or (email and _limited(f"find-email:{email}", FIND_EMAIL_LIMIT)):
        return render_template("find_ticket.html", ev=ev, done=False,
                               error="Too many requests. Wait a few minutes, then try again."), 429
    if not email:
        return render_template("find_ticket.html", ev=ev, done=False,
                               error="Enter the email address you registered with."), 422
    conn = dbm.get_db()
    a = conn.one("SELECT * FROM attendees WHERE event_id = ? AND email = ? AND status IN ('REGISTERED','CHECKED_IN')",
                 (ev["id"], email))
    if a:
        mailq.queue(conn, a["id"], ev["id"], "resend")
        mailq.process(dict(current_app.config), conn, limit=1, attendee_id=a["id"])
    # identical response whether or not the address is registered
    return render_template("find_ticket.html", ev=ev, done=True, email=email)


# ---------- tickets ----------
@bp.route("/t/<token>")
def ticket(token):
    a, ev = _ticket_or_404(token)
    conn = dbm.get_db()
    return render_template("ticket.html", a=a, ev=ev, new=bool(request.args.get("new")),
                           rank=registry.rank_of(conn, a), mail=mailq.ticket_email_status(conn, a["id"]),
                           fields=json.loads(a["extra"] or "{}"))


@bp.route("/t/<token>/qr.png")
def ticket_qr(token):
    a, _ = _ticket_or_404(token)
    return send_file(io.BytesIO(ensure_qr(dbm.get_db(), a)), mimetype="image/png",
                     as_attachment=bool(request.args.get("download")), download_name=f"ticket-qr-{a['star_id']}.png")


@bp.route("/t/<token>/ticket.png")
def ticket_image(token):
    a, ev = _ticket_or_404(token)
    return send_file(io.BytesIO(ticket_png(a, ev)), mimetype="image/png",
                     as_attachment=bool(request.args.get("download")), download_name=f"ticket-{a['star_id']}.png")


@bp.route("/t/<token>/event.ics")
def ticket_ics(token):
    a, ev = _ticket_or_404(token)
    return Response(ics(ev, a, ticket_url(token)), mimetype="text/calendar",
                    headers={"Content-Disposition": f"attachment; filename={ev['slug']}.ics"})


@bp.route("/t/<token>/status")
def ticket_status(token):
    a, _ = _ticket_or_404(token)
    conn = dbm.get_db()
    if mailq.ticket_email_status(conn, a["id"]) != "sent" and not _limited(f"send:{token}", SEND_LIMIT):
        mailq.process(dict(current_app.config), conn, limit=2, attendee_id=a["id"], budget_s=8)  # retry when due
    return jsonify(status=a["status"], email_status=mailq.ticket_email_status(conn, a["id"]))


@bp.route("/t/<token>/send", methods=["POST"])
def ticket_send(token):
    """Called by the ticket page right after registration: delivers this attendee's queued emails now."""
    a, _ = _ticket_or_404(token)
    conn = dbm.get_db()
    if not _limited(f"send:{token}", SEND_LIMIT):
        mailq.process(dict(current_app.config), conn, limit=3, attendee_id=a["id"])
    return jsonify(email_status=mailq.ticket_email_status(conn, a["id"]))


# ---------- door staff ----------
@bp.route("/e/<slug>/staff", methods=["GET", "POST"])
def staff_login(slug):
    ev = _event_or_404(slug)
    if request.method == "GET":
        return render_template("staff_login.html", ev=ev, error=None)
    if not ev["staff_pin_hash"]:
        return render_template("staff_login.html", ev=ev, error="Door access isn't set up for this event yet. Ask the organizer for a PIN."), 403
    if _limited(f"pin:{ev['id']}:{auth.client_ip()}", auth.PIN_LIMIT) or _limited(f"pin-ev:{ev['id']}", auth.PIN_EVENT_LIMIT):
        return render_template("staff_login.html", ev=ev, error="Too many wrong PINs. Wait 15 minutes, or ask the organizer to check the PIN."), 429
    pin = request.form.get("pin", "").strip()
    name = clean_text(request.form.get("staff_name"), 40) or "Door staff"
    if not check_password_hash(ev["staff_pin_hash"], pin):
        return render_template("staff_login.html", ev=ev, error="That PIN isn't right for this event."), 401
    session["staff"] = {"event_id": ev["id"], "name": name, "pin_v": ev["staff_pin_hash"][-16:]}
    return redirect(url_for("public.door", slug=slug), 303)


@bp.route("/e/<slug>/door")
def door(slug):
    ev = _event_or_404(slug)
    found, operator = auth.door_access(ev["id"])
    if not found:
        return redirect(url_for("public.staff_login", slug=slug))
    return render_template("door.html", ev=ev, operator=operator, stats=registry.stats(dbm.get_db(), ev["id"]),
                           staff_mode=not auth.current_organizer())


@bp.route("/e/<slug>/staff/logout", methods=["POST"])
def staff_logout(slug):
    session.pop("staff", None)
    return redirect(url_for("public.staff_login", slug=slug), 303)


# ---------- links from older emails ----------
@bp.route("/pass/<token>")
@bp.route("/registered/<token>")
def legacy_ticket(token):
    return redirect(url_for("public.ticket", token=token), 301)
