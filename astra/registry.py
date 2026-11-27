"""Registrations and door check-in. Every state change is atomic and logged."""
import json

from . import db as dbm
from . import events as evs
from .tickets import QR_PREFIX, qr_png
from .timefmt import stamp

CONSENT_VERSION = "2026-11-27"


class Duplicate(Exception):
    def __init__(self, row):
        self.row = row


class Full(Exception):
    pass


class NotOpen(Exception):
    def __init__(self, state):
        self.state = state


def register(conn, ev, data, source="online", submit_key=None, enforce_state=True):
    """Create one registration (with QR and queued ticket email) in a single transaction.

    Capacity is checked inside the transaction with the event row locked, so the last seat
    can't be sold twice. Raises Duplicate / Full / NotOpen.
    """
    from . import mailq
    for _ in range(6):
        star_id, token = dbm.new_star_id(), dbm.new_token()
        png = qr_png(token)  # generated before the row exists: a saved registration always has its QR
        try:
            with dbm.tx(conn):
                locked = conn.one("SELECT * FROM events WHERE id = ?" + (" FOR UPDATE" if conn.pg else ""), (ev["id"],))
                ev = locked or ev  # decide capacity/state from the row we hold the lock on
                existing = conn.one("SELECT * FROM attendees WHERE event_id = ? AND email = ?", (ev["id"], data["email"]))
                if existing:
                    raise Duplicate(existing)
                taken = evs.active_count(conn, ev["id"])
                if enforce_state:
                    st = evs.state(ev, taken)
                    if st == "full":
                        raise Full()
                    if st != "open":
                        raise NotOpen(st)
                now = dbm.now_iso()
                row = conn.one(
                    "INSERT INTO attendees(event_id, star_id, token, full_name, email, organization, phone, "
                    "registered_at, qr_png, consent_at, consent_version, extra, source, submit_key, email_status) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) RETURNING *",
                    (ev["id"], star_id, token, data["full_name"], data["email"], data["organization"], data["phone"],
                     now, png, now if data.get("consent") else None, CONSENT_VERSION if data.get("consent") else None,
                     json.dumps(data.get("extra") or {}, ensure_ascii=False), source, submit_key, "queued"))
                mailq.queue(conn, row["id"], ev["id"], "ticket")
                return row
        except dbm.INTEGRITY_ERRORS:
            dup = conn.one("SELECT * FROM attendees WHERE event_id = ? AND email = ?", (ev["id"], data["email"]))
            if dup:
                raise Duplicate(dup)
            continue  # star_id/token collision: try again
    raise RuntimeError("Could not allocate a unique ticket")


# ---------- check-in ----------
def parse_code(code):
    code = (code or "").strip()
    if code.startswith(QR_PREFIX):
        return "token", code[len(QR_PREFIX):]
    up = code.upper()
    if len(up) == 13 and up.startswith("AST-") and up[8] == "-":
        return "star_id", up
    return "token", code


def _log(conn, event_id, attendee_id, result, operator, note=None):
    conn.execute("INSERT INTO checkins(event_id, attendee_id, result, scanned_at, operator, note) VALUES (?,?,?,?,?,?)",
                 (event_id, attendee_id, result, dbm.now_iso(), operator, note))


def check_in(conn, event_id, code=None, operator=None, attendee_id=None):
    """Returns {'result': CHECKED_IN|DUPLICATE|REVOKED|CANCELLED|WRONG_EVENT|INVALID, 'attendee', 'other_event'}."""
    with dbm.tx(conn):
        if attendee_id is not None:
            row = conn.one("SELECT * FROM attendees WHERE id = ?", (attendee_id,))
        else:
            kind, value = parse_code(code)
            row = None
            if value and len(value) <= 128:
                row = conn.one(f"SELECT * FROM attendees WHERE {kind} = ?", (value,))
        other = None
        if row is None:
            result = "INVALID"
        elif row["event_id"] != event_id:
            other = conn.one("SELECT title, starts_at FROM events WHERE id = ?", (row["event_id"],))
            result, row = "WRONG_EVENT", None
        elif row["status"] == "INVALID":
            result = "REVOKED"
        elif row["status"] == "CANCELLED":
            result = "CANCELLED"
        else:
            cur = conn.execute(
                "UPDATE attendees SET status = 'CHECKED_IN', checked_in_at = ?, checked_in_by = ? "
                "WHERE id = ? AND status = 'REGISTERED'", (dbm.now_iso(), operator, row["id"]))
            result = "CHECKED_IN" if cur.rowcount == 1 else "DUPLICATE"
            row = conn.one("SELECT * FROM attendees WHERE id = ?", (row["id"],))
        _log(conn, event_id, row["id"] if row else None, result, operator,
             None if row else ("ticket for another event" if other else "unrecognised code"))
    return {"result": result, "attendee": row, "other_event": other}


def undo(conn, event_id, attendee_id, operator):
    with dbm.tx(conn):
        cur = conn.execute("UPDATE attendees SET status = 'REGISTERED', checked_in_at = NULL, checked_in_by = NULL "
                           "WHERE id = ? AND event_id = ? AND status = 'CHECKED_IN'", (attendee_id, event_id))
        if cur.rowcount == 1:
            _log(conn, event_id, attendee_id, "UNDONE", operator)
            return True
    return False


def set_status(conn, event_id, attendee_id, status, operator):
    """Organizer actions: CANCELLED (frees the seat), INVALID (revoke), or restore."""
    row = conn.one("SELECT * FROM attendees WHERE id = ? AND event_id = ?", (attendee_id, event_id))
    if not row:
        return None
    if status == "RESTORE":
        status = "CHECKED_IN" if row["checked_in_at"] else "REGISTERED"
        if row["status"] == "CANCELLED":
            cap = conn.one("SELECT capacity FROM events WHERE id = ?", (event_id,))["capacity"]
            if cap and evs.active_count(conn, event_id) >= cap:
                return None  # restoring would overbook
    conn.execute("UPDATE attendees SET status = ?, cancelled_at = ? WHERE id = ?",
                 (status, dbm.now_iso() if status == "CANCELLED" else None, attendee_id))
    _log(conn, event_id, attendee_id, "STATUS_" + status, operator)
    return status


def search(conn, event_id, q, limit=15):
    q = (q or "").strip().lower()
    if len(q) < 2:
        return []
    like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    return conn.all(
        "SELECT * FROM attendees WHERE event_id = ? AND (LOWER(full_name) LIKE ? ESCAPE '\\' OR LOWER(email) LIKE ? "
        "ESCAPE '\\' OR LOWER(star_id) LIKE ? ESCAPE '\\' OR phone LIKE ? ESCAPE '\\') ORDER BY full_name LIMIT ?",
        (event_id, like, like, like, like, limit))


def search_all(conn, event_id, q="", status="", view=""):
    sql, args = "SELECT * FROM attendees WHERE event_id = ?", [event_id]
    if status in ("REGISTERED", "CHECKED_IN", "INVALID", "CANCELLED"):
        sql += " AND status = ?"; args.append(status)
    if view == "noshow":
        sql += " AND status = 'REGISTERED'"
    q = (q or "").strip().lower()
    if q:
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        sql += (" AND (LOWER(full_name) LIKE ? ESCAPE '\\' OR LOWER(email) LIKE ? ESCAPE '\\' OR "
                "LOWER(organization) LIKE ? ESCAPE '\\' OR LOWER(star_id) LIKE ? ESCAPE '\\' OR phone LIKE ? ESCAPE '\\')")
        args += [like] * 5
    return conn.all(sql + " ORDER BY registered_at DESC, id DESC", args)


# ---------- figures for dashboards ----------
def stats(conn, event_id):
    r = conn.one(
        "SELECT SUM(CASE WHEN status='REGISTERED' THEN 1 ELSE 0 END) AS pending,"
        " SUM(CASE WHEN status='CHECKED_IN' THEN 1 ELSE 0 END) AS checked_in,"
        " SUM(CASE WHEN status='INVALID' THEN 1 ELSE 0 END) AS invalid,"
        " SUM(CASE WHEN status='CANCELLED' THEN 1 ELSE 0 END) AS cancelled "
        "FROM attendees WHERE event_id = ?", (event_id,))
    p, c, i, x = (int(r[k] or 0) for k in ("pending", "checked_in", "invalid", "cancelled"))
    total = p + c
    return {"total": total, "checked_in": c, "pending": p, "invalid": i, "cancelled": x,
            "percent": round(c * 100 / total, 1) if total else 0.0}


def counts(conn, event_id):
    s = stats(conn, event_id)
    return {"ALL": s["total"] + s["invalid"] + s["cancelled"], "REGISTERED": s["pending"],
            "CHECKED_IN": s["checked_in"], "INVALID": s["invalid"], "CANCELLED": s["cancelled"]}


def activity(conn, event_id, limit=8):
    rows = conn.all(
        "SELECT c.id, c.result, c.scanned_at, c.operator, a.full_name, a.star_id, a.organization "
        "FROM checkins c LEFT JOIN attendees a ON a.id = c.attendee_id "
        "WHERE c.event_id = ? AND c.result IN ('CHECKED_IN','DUPLICATE','REVOKED','INVALID','WRONG_EVENT','CANCELLED','UNDONE') "
        "ORDER BY c.id DESC LIMIT ?", (event_id, limit))
    for r in rows:
        r["when"] = stamp(r["scanned_at"])
    return rows


def sky_rows(conn, event_id):
    return conn.all("SELECT id, full_name, status FROM attendees WHERE event_id = ? AND status <> 'CANCELLED' ORDER BY id",
                    (event_id,))


def arrival_times(conn, event_id):
    return [r["checked_in_at"] for r in conn.all(
        "SELECT checked_in_at FROM attendees WHERE event_id = ? AND status = 'CHECKED_IN' ORDER BY checked_in_at", (event_id,))]


def org_breakdown(conn, event_id, limit=6):
    rows = conn.all(
        "SELECT MIN(organization) AS name, COUNT(*) AS total, "
        "SUM(CASE WHEN status='CHECKED_IN' THEN 1 ELSE 0 END) AS arrived FROM attendees "
        "WHERE event_id = ? AND status IN ('REGISTERED','CHECKED_IN') AND organization <> '' "
        "GROUP BY LOWER(organization) ORDER BY COUNT(*) DESC, MIN(organization) LIMIT ?", (event_id, limit))
    return [{"name": r["name"], "total": int(r["total"]), "arrived": int(r["arrived"] or 0)} for r in rows]


def rank_of(conn, attendee):
    return conn.one("SELECT COUNT(*) AS n FROM attendees WHERE event_id = ? AND id < ? AND status <> 'CANCELLED'",
                    (attendee["event_id"], attendee["id"]))["n"]
