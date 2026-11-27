"""Public attendee-facing routes: registration, success, Celestial Pass."""
import io
import re

from flask import (Blueprint, abort, current_app, redirect, render_template, request,
                   send_file, url_for)

from . import db as dbm
from . import mailer
from .qr import qr_png_bytes

bp = Blueprint("public", __name__)

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^\+?[0-9 ()\-.]{7,25}$")


def validate(form):
    v = {
        "full_name": " ".join(form.get("full_name", "").split()),
        "email": form.get("email", "").strip(),
        "organization": " ".join(form.get("organization", "").split()),
        "phone": form.get("phone", "").strip(),
    }
    errors = {}
    if len(v["full_name"]) < 2:
        errors["full_name"] = "Please enter your full name."
    elif len(v["full_name"]) > 120:
        errors["full_name"] = "That name is too long (120 characters max)."
    if not v["email"]:
        errors["email"] = "Please enter your email address."
    elif len(v["email"]) > 254 or not EMAIL_RE.match(v["email"]):
        errors["email"] = "That doesn't look like a valid email address."
    if not v["organization"]:
        errors["organization"] = "Please enter your organization (or “Independent”)."
    elif len(v["organization"]) > 120:
        errors["organization"] = "That is too long (120 characters max)."
    digits = re.sub(r"\D", "", v["phone"])
    if not v["phone"]:
        errors["phone"] = "Please enter a contact number."
    elif not PHONE_RE.match(v["phone"]) or not 7 <= len(digits) <= 15:
        errors["phone"] = "Use 7–15 digits; you may include +, spaces, dashes or brackets."
    return v, errors


def pass_url(token):
    return current_app.config["BASE_URL"] + url_for("public.celestial_pass", token=token)


@bp.route("/", methods=["GET", "POST"])
def register():
    values, errors = {}, {}
    if request.method == "POST":
        values, errors = validate(request.form)
        if request.form.get("website"):  # honeypot: humans never see this field
            abort(400)
        conn = dbm.get_db()
        if not errors:
            try:
                att = dbm.create_attendee(conn, values["full_name"], values["email"],
                                          values["organization"], values["phone"])
            except dbm.DuplicateEmail:
                errors["email"] = ("This email is already registered. Check your inbox for your "
                                   "Celestial Pass, or ask the organizers for help.")
            else:
                cfg = current_app.config
                png = qr_png_bytes(att["token"])
                dbm.set_qr_png(conn, att["id"], png)  # QR image stored with the attendee record
                mailer.queue_confirmation(dict(cfg), att, dbm.get_settings(conn), png, pass_url(att["token"]))
                return redirect(url_for("public.registered", token=att["token"]))
        return render_template("register.html", values=values, errors=errors, n=dbm.count_all(conn)), 422
    return render_template("register.html", values=values, errors=errors, n=dbm.count_all(dbm.get_db()))


def _attendee_or_404(token):
    att = dbm.get_by_token(dbm.get_db(), token)
    if att is None:
        abort(404)
    return att


@bp.route("/registered/<token>")
def registered(token):
    att = _attendee_or_404(token)
    conn = dbm.get_db()
    return render_template("registered.html", a=att, n=dbm.count_all(conn), rank=dbm.rank_of(conn, att["id"]))


@bp.route("/pass/<token>")
def celestial_pass(token):
    att = _attendee_or_404(token)
    conn = dbm.get_db()
    return render_template("pass.html", a=att, rank=dbm.rank_of(conn, att["id"]), n=dbm.count_all(conn))


@bp.route("/pass/<token>/qr.png")
def pass_qr(token):
    att = _attendee_or_404(token)
    png = bytes(att["qr_png"]) if att["qr_png"] else None
    if not png:  # self-heal if the image is ever missing
        png = qr_png_bytes(att["token"])
        dbm.set_qr_png(dbm.get_db(), att["id"], png)
    download = request.args.get("download")
    return send_file(io.BytesIO(png), mimetype="image/png", as_attachment=bool(download),
                     download_name=f"celestial-pass-{att['star_id']}.png")


@bp.route("/pass/<token>/status")
def pass_status(token):
    att = _attendee_or_404(token)
    return {"status": att["status"], "email_status": att["email_status"]}
