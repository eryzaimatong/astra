"""SQLite data layer for ASTRA."""
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from flask import current_app, g

try:  # Postgres driver (used in production; SQLite is used locally and in tests)
    import psycopg
    from psycopg.rows import dict_row
    INTEGRITY_ERRORS = (sqlite3.IntegrityError, psycopg.errors.IntegrityError)
except ImportError:  # pragma: no cover
    psycopg = None
    INTEGRITY_ERRORS = (sqlite3.IntegrityError,)

SCHEMA = """
CREATE TABLE IF NOT EXISTS attendees (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    star_id       TEXT NOT NULL UNIQUE,
    token         TEXT NOT NULL UNIQUE,
    full_name     TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    organization  TEXT NOT NULL,
    phone         TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'REGISTERED'
                  CHECK (status IN ('REGISTERED','CHECKED_IN','INVALID')),
    registered_at TEXT NOT NULL,
    checked_in_at TEXT,
    qr_png        BLOB,
    email_status  TEXT NOT NULL DEFAULT 'pending',
    email_error   TEXT
);
CREATE TABLE IF NOT EXISTS checkins (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    attendee_id INTEGER REFERENCES attendees(id),
    result      TEXT NOT NULL,
    scanned_at  TEXT NOT NULL,
    operator    TEXT,
    note        TEXT
);
CREATE INDEX IF NOT EXISTS idx_checkins_time ON checkins(scanned_at DESC);
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

DEFAULT_SETTINGS = {
    "event_name": "ASTRA Seminar",
    "event_date": "",
    "event_venue": "",
}

STAR_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O/1/I/L
STAR_ID_RE = re.compile(r"^AST-[A-Z0-9]{4}-[A-Z0-9]{4}$")
QR_PREFIX = "ASTRA1."


class DuplicateEmail(Exception):
    pass


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def is_postgres(target):
    return str(target).startswith(("postgres://", "postgresql://"))


def _pg_schema():
    return (SCHEMA.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY")
                  .replace("attendee_id INTEGER", "attendee_id BIGINT")
                  .replace("BLOB", "BYTEA"))


class Conn:
    """Thin wrapper giving SQLite and Postgres the same `execute(sql, args)` surface.

    SQL in this module is written with `?` placeholders and portable syntax.
    """

    def __init__(self, raw, pg):
        self.raw, self.pg = raw, pg

    def execute(self, sql, args=()):
        if self.pg:
            return self.raw.execute(sql.replace("?", "%s"), tuple(args))
        return self.raw.execute(sql, args)

    def close(self):
        self.raw.close()


def connect(target):
    if is_postgres(target):
        if psycopg is None:
            raise RuntimeError("psycopg is required for Postgres DATABASE_URL")
        raw = psycopg.connect(target, autocommit=True, row_factory=dict_row, connect_timeout=10, prepare_threshold=None)
        return Conn(raw, True)
    raw = sqlite3.connect(target, timeout=10, isolation_level=None)
    raw.row_factory = sqlite3.Row
    raw.execute("PRAGMA foreign_keys = ON")
    raw.execute("PRAGMA journal_mode = WAL")
    return Conn(raw, False)


def get_db():
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db(target):
    conn = connect(target)
    try:
        if conn.pg:
            for stmt in filter(None, (x.strip() for x in _pg_schema().split(";"))):
                conn.execute(stmt)
        else:
            conn.raw.executescript(SCHEMA)
        for k, v in DEFAULT_SETTINGS.items():
            conn.execute("INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO NOTHING", (k, v))
    finally:
        conn.close()


@contextmanager
def tx(conn):
    conn.execute("BEGIN" if conn.pg else "BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


# ---------- settings ----------
def get_settings(conn):
    out = dict(DEFAULT_SETTINGS)
    for row in conn.execute("SELECT key, value FROM settings"):
        out[row["key"]] = row["value"]
    return out


def save_settings(conn, values):
    with tx(conn):
        for k in DEFAULT_SETTINGS:
            if k in values:
                conn.execute(
                    "INSERT INTO settings(key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (k, values[k]),
                )


# ---------- attendees ----------
def _new_star_id():
    pick = lambda n: "".join(secrets.choice(STAR_ALPHABET) for _ in range(n))
    return f"AST-{pick(4)}-{pick(4)}"


def new_token():
    return secrets.token_urlsafe(18)  # 144 bits of randomness


def create_attendee(conn, full_name, email, organization, phone):
    email = email.strip().lower()
    for _ in range(8):
        star_id, token = _new_star_id(), new_token()
        try:
            cur = conn.execute(
                "INSERT INTO attendees(star_id, token, full_name, email, organization, "
                "phone, registered_at) VALUES (?,?,?,?,?,?,?) RETURNING id",
                (star_id, token, full_name, email, organization, phone, now_iso()),
            )
            return get_by_id(conn, cur.fetchone()["id"])
        except INTEGRITY_ERRORS:
            if email_exists(conn, email):
                raise DuplicateEmail(email)
            continue  # star_id / token collision: regenerate
    raise RuntimeError("Could not allocate a unique Star ID")


def email_exists(conn, email):
    return conn.execute(
        "SELECT 1 FROM attendees WHERE email = ?", (email.strip().lower(),)
    ).fetchone() is not None


def get_by_id(conn, attendee_id):
    return conn.execute("SELECT * FROM attendees WHERE id = ?", (attendee_id,)).fetchone()


def get_by_token(conn, token):
    return conn.execute("SELECT * FROM attendees WHERE token = ?", (token,)).fetchone()


def get_by_star_id(conn, star_id):
    return conn.execute("SELECT * FROM attendees WHERE star_id = ?", (star_id,)).fetchone()


def set_qr_png(conn, attendee_id, png):
    conn.execute("UPDATE attendees SET qr_png = ? WHERE id = ?", (png, attendee_id))


def set_email_status(conn, attendee_id, status, error=None):
    conn.execute(
        "UPDATE attendees SET email_status = ?, email_error = ? WHERE id = ?",
        (status, error, attendee_id),
    )


def set_valid(conn, attendee_id, valid):
    """Void (INVALID) or restore an attendee."""
    row = get_by_id(conn, attendee_id)
    if row is None:
        return None
    if valid:
        new = "CHECKED_IN" if row["checked_in_at"] else "REGISTERED"
    else:
        new = "INVALID"
    conn.execute("UPDATE attendees SET status = ? WHERE id = ?", (new, attendee_id))
    return new


def stats(conn):
    row = conn.execute(
        "SELECT "
        " SUM(CASE WHEN status='REGISTERED' THEN 1 ELSE 0 END) AS pending,"
        " SUM(CASE WHEN status='CHECKED_IN' THEN 1 ELSE 0 END) AS checked_in,"
        " SUM(CASE WHEN status='INVALID' THEN 1 ELSE 0 END)    AS invalid "
        "FROM attendees"
    ).fetchone()
    pending, checked, invalid = int(row["pending"] or 0), int(row["checked_in"] or 0), int(row["invalid"] or 0)
    total = pending + checked
    return {
        "total": total,
        "checked_in": checked,
        "pending": pending,
        "invalid": invalid,
        "percent": round(checked * 100 / total, 1) if total else 0.0,
    }


def count_all(conn):
    return int(conn.execute("SELECT COUNT(*) AS n FROM attendees").fetchone()["n"])


def rank_of(conn, attendee_id):
    """0-based position of an attendee in registration order (drives the star chart)."""
    return int(conn.execute("SELECT COUNT(*) AS n FROM attendees WHERE id < ?", (attendee_id,)).fetchone()["n"])


def sky_rows(conn):
    return [dict(r) for r in conn.execute("SELECT id, full_name, status FROM attendees ORDER BY id").fetchall()]


def arrival_times(conn):
    rows = conn.execute("SELECT scanned_at FROM checkins WHERE result = 'CHECKED_IN' ORDER BY scanned_at").fetchall()
    return [r["scanned_at"] for r in rows]


def org_breakdown(conn, limit=6):
    rows = conn.execute(
        "SELECT MIN(organization) AS name, COUNT(*) AS total,"
        " SUM(CASE WHEN status='CHECKED_IN' THEN 1 ELSE 0 END) AS arrived "
        "FROM attendees WHERE status <> 'INVALID' "
        "GROUP BY LOWER(organization) ORDER BY COUNT(*) DESC, MIN(organization) LIMIT ?",
        (limit,),
    ).fetchall()
    return [{"name": r["name"], "total": int(r["total"]), "arrived": int(r["arrived"] or 0)} for r in rows]


def status_counts(conn):
    st = stats(conn)
    return {"ALL": st["total"] + st["invalid"], "REGISTERED": st["pending"],
            "CHECKED_IN": st["checked_in"], "INVALID": st["invalid"]}


def recent_activity(conn, limit=10):
    rows = conn.execute(
        "SELECT c.id, c.result, c.scanned_at, c.operator, a.full_name, a.star_id, a.organization "
        "FROM checkins c LEFT JOIN attendees a ON a.id = c.attendee_id "
        "ORDER BY c.id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(r) for r in rows]


def attendee_history(conn, attendee_id):
    return conn.execute(
        "SELECT * FROM checkins WHERE attendee_id = ? ORDER BY id DESC", (attendee_id,)
    ).fetchall()


def search(conn, q="", status=""):
    sql, args = "SELECT * FROM attendees WHERE 1=1", []
    if status in ("REGISTERED", "CHECKED_IN", "INVALID"):
        sql += " AND status = ?"
        args.append(status)
    q = (q or "").strip()
    if q:
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        sql += (
            " AND (LOWER(full_name) LIKE ? ESCAPE '\\' OR LOWER(email) LIKE ? ESCAPE '\\' OR"
            " LOWER(organization) LIKE ? ESCAPE '\\' OR LOWER(star_id) LIKE ? ESCAPE '\\'"
            " OR LOWER(phone) LIKE ? ESCAPE '\\')"
        )
        args += [like.lower()] * 5
    sql += " ORDER BY registered_at DESC, id DESC"
    return conn.execute(sql, args).fetchall()


# ---------- check-in ----------
def normalise_code(code):
    code = (code or "").strip()
    if code.startswith(QR_PREFIX):
        return "token", code[len(QR_PREFIX):]
    if STAR_ID_RE.match(code.upper()):
        return "star_id", code.upper()
    return "unknown", code


def check_in(conn, code, operator=None):
    """Verify a scanned code and mark the attendee CHECKED_IN exactly once.

    Returns {"result": CHECKED_IN | DUPLICATE | REVOKED | INVALID, "attendee": row|None}.
    """
    kind, value = normalise_code(code)
    with tx(conn):
        row = None
        if kind == "token" and 0 < len(value) <= 128:
            row = get_by_token(conn, value)
        elif kind == "star_id":
            row = get_by_star_id(conn, value)

        if row is None:
            result = "INVALID"
        elif row["status"] == "INVALID":
            result = "REVOKED"
        else:
            cur = conn.execute(
                "UPDATE attendees SET status='CHECKED_IN', checked_in_at=? "
                "WHERE id=? AND status='REGISTERED'",
                (now_iso(), row["id"]),
            )
            result = "CHECKED_IN" if cur.rowcount == 1 else "DUPLICATE"
            row = get_by_id(conn, row["id"])

        conn.execute(
            "INSERT INTO checkins(attendee_id, result, scanned_at, operator, note) "
            "VALUES (?,?,?,?,?)",
            (row["id"] if row else None, result, now_iso(), operator,
             None if row else "unrecognised code (%d chars)" % len(code or "")),
        )
    return {"result": result, "attendee": row}
