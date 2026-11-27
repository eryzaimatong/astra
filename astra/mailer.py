"""Confirmation email: HTML + plain text, QR embedded inline (CID) so it stays scannable."""
import smtplib
import ssl
import threading
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from html import escape
from pathlib import Path

from . import db as dbm

PREFS = ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "SMTP_SECURITY", "MAIL_FROM")


def smtp_configured(cfg):
    return bool(cfg.get("SMTP_HOST"))


def build_message(cfg, attendee, event, qr_png, pass_url):
    name, star_id = attendee["full_name"], attendee["star_id"]
    event_name = event.get("event_name") or "ASTRA"
    when = " · ".join(x for x in (event.get("event_date"), event.get("event_venue")) if x)

    msg = EmailMessage()
    msg["Subject"] = f"Your place among the stars is confirmed — {event_name}"
    msg["From"] = formataddr(("ASTRA", cfg.get("MAIL_FROM") or "astra@localhost"))
    msg["To"] = formataddr((name, attendee["email"]))
    msg["Message-ID"] = make_msgid(domain="astra.local")

    text = (
        f"Your place among the stars is confirmed.\n\n"
        f"Hello {name},\n\n"
        f"You are registered for {event_name}." + (f"\n{when}" if when else "") + "\n\n"
        f"Your Star ID: {star_id}\n\n"
        f"CHECK-IN\n"
        f"1. Open the attached QR code (Celestial Pass) on your phone, or print it.\n"
        f"2. Show it to the organizer at the arrival desk. It is scanned once.\n"
        f"3. If the code will not scan, give the desk your Star ID: {star_id}\n\n"
        f"Your pass online: {pass_url}\n\n"
        f"Every attendee is a star.\n— ASTRA\n"
    )
    msg.set_content(text)

    cid = make_msgid(domain="astra.local")
    n, e, ev, sid = escape(name), escape(event_name), escape(when), escape(star_id)
    html = f"""<!doctype html>
<html><body style="margin:0;padding:0;background:#0b1020;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#0b1020;">
<tr><td align="center" style="padding:32px 12px;">
 <table role="presentation" width="560" cellpadding="0" cellspacing="0" style="max-width:560px;width:100%;background:#10172B;border:1px solid #3a4468;border-radius:6px;">
  <tr><td align="center" style="padding:36px 32px 8px;font-family:Georgia,'Times New Roman',serif;color:#D6B978;font-size:13px;letter-spacing:6px;">&#10022;&nbsp;A S T R A&nbsp;&#10022;</td></tr>
  <tr><td align="center" style="padding:12px 32px 6px;font-family:Georgia,'Times New Roman',serif;color:#F1EBDD;font-size:30px;line-height:1.2;">Your place among the stars is confirmed.</td></tr>
  <tr><td align="center" style="padding:8px 40px 24px;font-family:Arial,Helvetica,sans-serif;color:#cfcabd;font-size:15px;line-height:1.6;">Hello {n}, you are registered for <strong style="color:#F1EBDD;">{e}</strong>.{('<br>' + ev) if ev else ''}</td></tr>
  <tr><td align="center" style="padding:0 32px;"><table role="presentation" cellpadding="0" cellspacing="0" style="border-top:1px solid #D6B978;border-bottom:1px solid #3a4468;width:100%;"><tr><td align="center" style="padding:18px 0;font-family:Arial,Helvetica,sans-serif;">
     <div style="color:#A99ACD;font-size:11px;letter-spacing:3px;text-transform:uppercase;">Your Star ID</div>
     <div style="color:#D6B978;font-family:'Courier New',monospace;font-size:28px;letter-spacing:3px;padding-top:6px;">{sid}</div></td></tr></table></td></tr>
  <tr><td align="center" style="padding:28px 32px 6px;">
     <div style="background:#ffffff;display:inline-block;padding:14px;border-radius:4px;"><img src="cid:{cid[1:-1]}" width="220" height="220" alt="Celestial Pass QR code for {sid}" style="display:block;width:220px;height:220px;"></div></td></tr>
  <tr><td align="center" style="padding:10px 32px 24px;font-family:Arial,Helvetica,sans-serif;color:#A99ACD;font-size:12px;letter-spacing:2px;text-transform:uppercase;">Celestial Pass</td></tr>
  <tr><td style="padding:0 40px 8px;font-family:Arial,Helvetica,sans-serif;color:#F1EBDD;font-size:14px;line-height:1.7;">
     <div style="color:#D6B978;font-size:12px;letter-spacing:3px;text-transform:uppercase;padding-bottom:8px;">Arrival check-in</div>
     <ol style="margin:0;padding-left:20px;color:#cfcabd;">
       <li>Open this email on your phone (or print it) and turn the screen brightness up.</li>
       <li>Show the QR code at the arrival desk. It is scanned once.</li>
       <li>If it will not scan, give the desk your Star ID: <strong style="color:#F1EBDD;">{sid}</strong>.</li></ol></td></tr>
  <tr><td align="center" style="padding:20px 32px 8px;"><a href="{escape(pass_url)}" style="font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#10172B;background:#D6B978;text-decoration:none;padding:12px 26px;border-radius:3px;display:inline-block;">View your Celestial Pass</a></td></tr>
  <tr><td align="center" style="padding:24px 32px 32px;font-family:Georgia,'Times New Roman',serif;font-style:italic;color:#A99ACD;font-size:14px;">Every attendee is a star.</td></tr>
 </table></td></tr></table></body></html>"""
    msg.add_alternative(html, subtype="html")
    msg.get_payload()[1].add_related(qr_png, "image", "png", cid=cid, filename=f"{star_id}.png")
    # Also attach as a downloadable file so the QR survives clients that block inline images.
    msg.add_attachment(qr_png, maintype="image", subtype="png", filename=f"celestial-pass-{star_id}.png")
    return msg


def deliver(cfg, msg):
    """Send via SMTP, or save an .eml locally when SMTP isn't configured.

    Returns (status, error): status is 'sent' | 'saved_locally' | 'failed'.
    """
    if not smtp_configured(cfg):
        out = Path(cfg["INSTANCE_PATH"]) / "outbox"
        out.mkdir(parents=True, exist_ok=True)
        safe = "".join(c for c in msg["To"] if c.isalnum() or c in "@.-_") or "mail"
        (out / f"{safe}-{abs(hash(msg['Message-ID'])) % 10**8}.eml").write_bytes(bytes(msg))
        return "saved_locally", "SMTP not configured; email saved to instance/outbox"
    try:
        host, port = cfg["SMTP_HOST"], int(cfg.get("SMTP_PORT") or 587)
        mode = (cfg.get("SMTP_SECURITY") or "starttls").lower()
        if mode == "ssl":
            smtp = smtplib.SMTP_SSL(host, port, timeout=20, context=ssl.create_default_context())
        else:
            smtp = smtplib.SMTP(host, port, timeout=20)
        with smtp:
            smtp.ehlo()
            if mode == "starttls":
                smtp.starttls(context=ssl.create_default_context())
                smtp.ehlo()
            if cfg.get("SMTP_USER"):
                smtp.login(cfg["SMTP_USER"], cfg.get("SMTP_PASSWORD") or "")
            smtp.send_message(msg)
        return "sent", None
    except Exception as exc:  # noqa: BLE001 - report any delivery failure
        return "failed", f"{type(exc).__name__}: {exc}"[:300]


def send_confirmation(cfg, attendee, event, qr_png, pass_url):
    """Build + deliver, then record the outcome in the database (own connection; thread-safe)."""
    msg = build_message(cfg, attendee, event, qr_png, pass_url)
    status, error = deliver(cfg, msg)
    conn = dbm.connect(cfg["DATABASE"])
    try:
        dbm.set_email_status(conn, attendee["id"], status, error)
    finally:
        conn.close()
    return status, error


def queue_confirmation(cfg, attendee, event, qr_png, pass_url):
    args = (cfg, dict(attendee), event, qr_png, pass_url)
    if cfg.get("MAIL_ASYNC", True):
        threading.Thread(target=send_confirmation, args=args, daemon=True).start()
        return None
    return send_confirmation(*args)
