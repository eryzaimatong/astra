"""Outgoing email: a queue with retries and a delivery log.

Registration only *queues* an email (same transaction as the registration), so a slow or broken
mail server can never make the form hang or fail. The queue is drained by: the ticket page right
after registration, organizer dashboards while open, an organizer "send now" button, and a cron call.
"""
import smtplib
import ssl
import threading
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from html import escape

from . import db as dbm
from .tickets import ensure_qr, ics
from .timefmt import clock, date_long, when

MAX_ATTEMPTS = 5
BACKOFF_MIN = [2, 10, 30, 120]          # minutes after attempt 1..4
STALE_SENDING = timedelta(minutes=10)    # a 'sending' row older than this was abandoned by a crashed worker


QUOTA_DEFER = timedelta(minutes=60)


def daily_cap(cfg):
    """Emails per rolling 24h. Consumer Gmail over SMTP is reported to allow ~100/day (Google documents 500 for
    the web UI), so default low for Gmail; transactional providers default to 300 (e.g. Brevo's free tier)."""
    if cfg.get("MAIL_DAILY_LIMIT"):
        return int(cfg["MAIL_DAILY_LIMIT"])
    return 90 if "gmail" in (cfg.get("SMTP_HOST") or "").lower() else 300


def _is_quota(exc):
    code = getattr(exc, "smtp_code", None)
    text = str(getattr(exc, "smtp_error", b"") or exc).lower()
    return code in (421, 450, 451, 452, 550, 554) and any(k in text for k in ("quota", "limit", "rate", "4.5.", "5.4.5", "too many"))


def queue(conn, attendee_id, event_id, kind, subject=None, body=None):
    conn.execute("INSERT INTO email_log(attendee_id, event_id, kind, subject, body, status, created_at) "
                 "VALUES (?,?,?,?,?, 'queued', ?)", (attendee_id, event_id, kind, subject, body, dbm.now_iso()))


def queue_many(conn, event_id, kind, subject=None, body=None):
    rows = conn.all("SELECT id FROM attendees WHERE event_id = ? AND status IN ('REGISTERED','CHECKED_IN')", (event_id,))
    with dbm.tx(conn):
        for r in rows:
            queue(conn, r["id"], event_id, kind, subject, body)
    return len(rows)


def sent_last_24h(conn):
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(timespec="seconds")
    return conn.one("SELECT COUNT(*) AS n FROM email_log WHERE status = 'sent' AND sent_at >= ?", (since,))["n"]


def backlog(conn, event_id=None):
    sql = "SELECT status, COUNT(*) AS n FROM email_log WHERE 1=1"
    args = []
    if event_id:
        sql += " AND event_id = ?"; args.append(event_id)
    return {r["status"]: r["n"] for r in conn.all(sql + " GROUP BY status", args)}


# ---------- message content ----------
def _base_url(cfg):
    return (cfg.get("BASE_URL") or "").rstrip("/")


def build(cfg, kind, att, ev, log):
    base = _base_url(cfg)
    ticket_url = f"{base}/t/{att['token']}"
    ics_url = f"{ticket_url}/event.ics"
    title = ev["title"]
    when_txt = when(ev["starts_at"], ev["ends_at"])
    venue = ev["venue"] or "Venue to be announced"
    msg = EmailMessage()
    sender_name = (title[:60] + " via ASTRA") if title else "ASTRA Tickets"
    msg["From"] = formataddr((sender_name, cfg.get("MAIL_FROM") or "tickets@astra.local"))
    msg["To"] = formataddr((att["full_name"], att["email"]))
    if ev["contact_email"]:
        msg["Reply-To"] = ev["contact_email"]
    msg["Message-ID"] = make_msgid(domain="astra.local")

    if kind in ("ticket", "resend"):
        msg["Subject"] = f"Your ticket for {title} ({date_long(ev['starts_at'])})"
        intro = "Your place among the stars is confirmed." if kind == "ticket" else "Here is your ticket again."
        lead = f"Hi {att['full_name']}, you're registered for {title}."
    elif kind == "change":
        msg["Subject"] = f"Updated details: {title}"
        intro = "The event details have changed."
        lead = f"Hi {att['full_name']}, the organizers updated {title}. Your ticket still works; the latest details are below."
        if ev["status"] == "cancelled":
            msg.replace_header("Subject", f"Cancelled: {title}")
            intro = "This event has been cancelled."
            lead = f"Hi {att['full_name']}, the organizers cancelled {title}. Your ticket will not be scanned. Reply to this email if you have questions."
    else:  # announcement
        msg["Subject"] = (log["subject"] or f"Update from {title}")[:140]
        intro = log["subject"] or "A message from the organizers"
        lead = f"Hi {att['full_name']},"

    extra = (log["body"] or "") if kind == "announcement" else ""
    show_ticket = ev["status"] != "cancelled"
    text = [intro, "", lead, ""]
    if extra:
        text += [extra, ""]
    text += [f"Event: {title}", f"When: {when_txt}", f"Where: {venue}"]
    if ev["map_url"]:
        text.append(f"Map: {ev['map_url']}")
    if show_ticket:
        text += ["", f"Your ticket code (Star ID): {att['star_id']}", f"Your ticket: {ticket_url}",
                 f"Add to calendar: {ics_url}", "",
                 "At the door:", "1. Open your ticket on your phone (or print it) and turn the brightness up.",
                 "2. Show the QR code. It is scanned once.",
                 f"3. If it won't scan, tell the staff your Star ID: {att['star_id']}", "",
                 "Bring: a valid ID and this ticket."]
    if ev["contact_email"]:
        text += ["", f"Questions? Reply to this email or write to {ev['contact_email']}."]
    text += ["", "Every attendee is a star.", "ASTRA"]
    msg.set_content("\n".join(text))

    cid = make_msgid(domain="astra.local")
    e = lambda s: escape(s or "")
    rows = "".join(
        f'<tr><td style="padding:4px 0;color:#5a6280;font-size:13px;width:90px;vertical-align:top;">{k}</td>'
        f'<td style="padding:4px 0;color:#10172B;font-size:15px;">{v}</td></tr>'
        for k, v in (("When", e(when_txt)), ("Where", e(venue) + (f' &middot; <a href="{e(ev["map_url"])}" style="color:#7A6430;">Map</a>' if ev["map_url"] else ""))))
    ticket_block = ""
    if show_ticket:
        ticket_block = f"""
  <tr><td align="center" style="padding:26px 32px 6px;">
    <div style="background:#ffffff;display:inline-block;padding:14px;border:1px solid #d9cfb6;"><img src="cid:{cid[1:-1]}" width="220" height="220" alt="QR code for ticket {e(att['star_id'])}" style="display:block;width:220px;height:220px;"></div></td></tr>
  <tr><td align="center" style="padding:8px 32px 4px;font-family:Arial,sans-serif;color:#5a6280;font-size:13px;">Ticket code (Star ID)</td></tr>
  <tr><td align="center" style="padding:0 32px 18px;font-family:'Courier New',monospace;color:#10172B;font-size:26px;letter-spacing:3px;font-weight:bold;">{e(att['star_id'])}</td></tr>
  <tr><td align="center" style="padding:0 32px 8px;">
    <a href="{e(ticket_url)}" style="font-family:Arial,sans-serif;font-size:15px;color:#F1EBDD;background:#10172B;text-decoration:none;padding:13px 24px;display:inline-block;border-bottom:3px solid #D6B978;">View my ticket</a>
    &nbsp; <a href="{e(ics_url)}" style="font-family:Arial,sans-serif;font-size:14px;color:#7A6430;">Add to calendar</a></td></tr>
  <tr><td style="padding:18px 40px 4px;font-family:Arial,sans-serif;color:#10172B;font-size:14px;line-height:1.6;">
    <strong>At the door</strong>
    <ol style="margin:6px 0 0;padding-left:20px;color:#39415F;">
      <li>Open this ticket on your phone (or print it) and turn the brightness up.</li>
      <li>Show the QR code. It is scanned once.</li>
      <li>If it won't scan, tell the staff your Star ID: <strong>{e(att['star_id'])}</strong>.</li></ol>
    <p style="margin:10px 0 0;color:#39415F;">Bring a valid ID.</p></td></tr>"""
    extra_html = f'<tr><td style="padding:0 40px 14px;font-family:Arial,sans-serif;color:#10172B;font-size:15px;line-height:1.6;white-space:pre-line;">{e(extra)}</td></tr>' if extra else ""
    contact = f'<tr><td style="padding:14px 40px 0;font-family:Arial,sans-serif;color:#5a6280;font-size:13px;">Questions? Reply to this email or write to {e(ev["contact_email"])}.</td></tr>' if ev["contact_email"] else ""
    html = f"""<!doctype html><html><body style="margin:0;padding:0;background:#E9E1CD;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#E9E1CD;"><tr><td align="center" style="padding:28px 12px;">
<table role="presentation" width="560" cellpadding="0" cellspacing="0" style="max-width:560px;width:100%;background:#F1EBDD;border-top:6px solid #D6B978;">
  <tr><td style="padding:30px 40px 0;font-family:Georgia,serif;color:#7A6430;font-size:13px;letter-spacing:4px;">&#10022; ASTRA</td></tr>
  <tr><td style="padding:12px 40px 4px;font-family:Georgia,'Times New Roman',serif;color:#10172B;font-size:28px;line-height:1.2;">{e(intro)}</td></tr>
  <tr><td style="padding:6px 40px 14px;font-family:Arial,sans-serif;color:#39415F;font-size:15px;line-height:1.6;">{e(lead)}</td></tr>
  {extra_html}
  <tr><td style="padding:0 40px;"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-top:1px solid #cfc5ab;border-bottom:1px solid #cfc5ab;font-family:Arial,sans-serif;">
    <tr><td colspan="2" style="padding:12px 0 4px;font-family:Georgia,serif;font-size:20px;color:#10172B;">{e(title)}</td></tr>{rows}<tr><td style="padding:6px"></td></tr></table></td></tr>
  {ticket_block}{contact}
  <tr><td style="padding:22px 40px 30px;font-family:Georgia,serif;font-style:italic;color:#7A6430;font-size:14px;">Every attendee is a star.</td></tr>
</table></td></tr></table></body></html>"""
    msg.add_alternative(html, subtype="html")
    if show_ticket:
        png = bytes(att["qr_png"])
        msg.get_payload()[1].add_related(png, "image", "png", cid=cid, filename=f"ticket-{att['star_id']}.png")
        msg.add_attachment(png, maintype="image", subtype="png", filename=f"ticket-{att['star_id']}.png")
        msg.add_attachment(ics(ev, att, ticket_url).encode(), maintype="text", subtype="calendar",
                           filename="event.ics", params={"method": "PUBLISH"})
    return msg


# ---------- delivery ----------
class _Smtp:
    """One SMTP connection per batch, opened lazily."""

    def __init__(self, cfg):
        self.cfg, self.conn = cfg, None

    def send(self, msg):
        if not self.cfg.get("SMTP_HOST"):
            raise RuntimeError("Email is not set up on the server (SMTP_HOST is empty).")
        if self.conn is None:
            host, port = self.cfg["SMTP_HOST"], int(self.cfg.get("SMTP_PORT") or 587)
            mode = (self.cfg.get("SMTP_SECURITY") or "starttls").lower()
            ctx = ssl.create_default_context()
            c = smtplib.SMTP_SSL(host, port, timeout=8, context=ctx) if mode == "ssl" else smtplib.SMTP(host, port, timeout=8)
            c.ehlo()
            if mode == "starttls":
                c.starttls(context=ctx); c.ehlo()
            if self.cfg.get("SMTP_USER"):
                c.login(self.cfg["SMTP_USER"], self.cfg.get("SMTP_PASSWORD") or "")
            self.conn = c
        self.conn.send_message(msg)

    def close(self):
        if self.conn:
            try:
                self.conn.quit()
            except Exception:
                pass


def _claim(conn, log_id):
    now = dbm.now_iso()
    stale = (datetime.now(timezone.utc) - STALE_SENDING).isoformat(timespec="seconds")
    cur = conn.execute(
        "UPDATE email_log SET status = 'sending', attempts = attempts + 1, claimed_at = ? "
        "WHERE id = ? AND (status IN ('queued','failed') OR (status = 'sending' AND claimed_at < ?))",
        (now, log_id, stale))
    return cur.rowcount == 1


def process(cfg, conn, limit=10, attendee_id=None, event_id=None, budget_s=18):
    """Send due emails within `budget_s` seconds (serverless functions are killed at 30 s).
    Returns {'sent', 'failed', 'capped', 'out_of_time'}."""
    import time as _time
    deadline = _time.monotonic() + budget_s
    out = {"sent": 0, "failed": 0, "capped": False, "out_of_time": False}
    cap = daily_cap(cfg)
    room = cap - sent_last_24h(conn)
    if room <= 0:
        out["capped"] = True
        return out
    now = dbm.now_iso()
    stale = (datetime.now(timezone.utc) - STALE_SENDING).isoformat(timespec="seconds")
    sql = ("SELECT * FROM email_log WHERE attempts < ? AND ("
           " (status IN ('queued','failed') AND (next_attempt_at IS NULL OR next_attempt_at <= ?))"
           " OR (status = 'sending' AND claimed_at < ?))")
    args = [MAX_ATTEMPTS, now, stale]
    if attendee_id:
        sql += " AND attendee_id = ?"; args.append(attendee_id)
    if event_id:
        sql += " AND event_id = ?"; args.append(event_id)
    due = conn.all(sql + " ORDER BY id LIMIT ?", args + [min(limit, room)])
    smtp = _Smtp(cfg)
    try:
        for log in due:
            if _time.monotonic() >= deadline:
                out["out_of_time"] = True
                break
            if not _claim(conn, log["id"]):
                continue  # another worker took it
            att = conn.one("SELECT * FROM attendees WHERE id = ?", (log["attendee_id"],))
            ev = conn.one("SELECT * FROM events WHERE id = ?", (log["event_id"],))
            if not att or not ev:
                conn.execute("UPDATE email_log SET status = 'failed', last_error = 'record missing', next_attempt_at = NULL WHERE id = ?", (log["id"],))
                continue
            try:
                ensure_qr(conn, att)
                smtp.send(build(cfg, log["kind"], att, ev, log))
            except Exception as exc:  # noqa: BLE001 - every delivery failure is logged and retried
                if _is_quota(exc):
                    # the provider's daily quota is used up: wait for it, don't spend a retry, stop this batch
                    nxt = (datetime.now(timezone.utc) + QUOTA_DEFER).isoformat(timespec="seconds")
                    conn.execute("UPDATE email_log SET status = 'queued', attempts = attempts - 1, last_error = ?, "
                                 "next_attempt_at = ? WHERE id = ?", (f"Sending quota reached; waiting: {exc}"[:400], nxt, log["id"]))
                    out["capped"] = True
                    break
                attempts = log["attempts"] + 1
                err = f"{type(exc).__name__}: {exc}"[:400]
                nxt = None
                if attempts < MAX_ATTEMPTS:
                    nxt = (datetime.now(timezone.utc) + timedelta(minutes=BACKOFF_MIN[attempts - 1])).isoformat(timespec="seconds")
                conn.execute("UPDATE email_log SET status = 'failed', last_error = ?, next_attempt_at = ? WHERE id = ?",
                             (err, nxt, log["id"]))
                if log["kind"] in ("ticket", "resend"):
                    conn.execute("UPDATE attendees SET email_status = 'failed', email_error = ? WHERE id = ?", (err, att["id"]))
                out["failed"] += 1
                smtp.close(); smtp = _Smtp(cfg)  # don't reuse a broken connection
            else:
                conn.execute("UPDATE email_log SET status = 'sent', sent_at = ?, last_error = NULL, next_attempt_at = NULL WHERE id = ?",
                             (dbm.now_iso(), log["id"]))
                if log["kind"] in ("ticket", "resend"):
                    conn.execute("UPDATE attendees SET email_status = 'sent', email_error = NULL WHERE id = ?", (att["id"],))
                out["sent"] += 1
    finally:
        smtp.close()
    return out


def process_in_background(cfg, attendee_id):
    """Local/long-running servers only. Serverless freezes threads after the response, so it uses triggers instead."""
    def run():
        conn = dbm.connect(cfg["DATABASE"])
        try:
            process(cfg, conn, limit=3, attendee_id=attendee_id)
        finally:
            conn.close()
    threading.Thread(target=run, daemon=True).start()


def ticket_email_status(conn, attendee_id):
    row = conn.one("SELECT status FROM email_log WHERE attendee_id = ? AND kind IN ('ticket','resend') ORDER BY id DESC LIMIT 1",
                   (attendee_id,))
    return row["status"] if row else "none"


def describe_when(ev):
    return f"{date_long(ev['starts_at'])} at {clock(ev['starts_at'])} PHT"
