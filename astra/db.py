"""Data layer: one schema that runs on SQLite (local/tests) and Postgres (production).

SQL here uses `?` placeholders and portable syntax; `Conn` translates for Postgres.
`init_db` is safe to run on every start: it creates what is missing and migrates the
pre-multi-event schema (v1) in place without deleting data.
"""
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone

from flask import current_app, g

try:  # Postgres driver (production); SQLite is used locally and in tests
    import psycopg
    from psycopg.rows import dict_row
    INTEGRITY_ERRORS = (sqlite3.IntegrityError, psycopg.errors.IntegrityError)
except ImportError:  # pragma: no cover
    psycopg = None
    INTEGRITY_ERRORS = (sqlite3.IntegrityError,)

SCHEMA = """
CREATE TABLE IF NOT EXISTS organizers (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    email         TEXT NOT NULL UNIQUE,
    name          TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    is_owner      INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    organizer_id   INTEGER NOT NULL REFERENCES organizers(id),
    slug           TEXT NOT NULL UNIQUE,
    title          TEXT NOT NULL,
    description    TEXT NOT NULL DEFAULT '',
    starts_at      TEXT NOT NULL,
    ends_at        TEXT,
    venue          TEXT NOT NULL DEFAULT '',
    map_url        TEXT NOT NULL DEFAULT '',
    capacity       INTEGER,
    reg_opens_at   TEXT,
    reg_closes_at  TEXT,
    status         TEXT NOT NULL DEFAULT 'draft'
                   CHECK (status IN ('draft','published','closed','cancelled')),
    contact_email  TEXT NOT NULL DEFAULT '',
    extra_fields   TEXT NOT NULL DEFAULT '[]',
    staff_pin_hash TEXT,
    banner         BLOB,
    banner_type    TEXT,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS attendees (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id        INTEGER REFERENCES events(id),
    star_id         TEXT NOT NULL UNIQUE,
    token           TEXT NOT NULL UNIQUE,
    full_name       TEXT NOT NULL,
    email           TEXT NOT NULL,
    organization    TEXT NOT NULL,
    phone           TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'REGISTERED'
                    CHECK (status IN ('REGISTERED','CHECKED_IN','INVALID','CANCELLED')),
    registered_at   TEXT NOT NULL,
    checked_in_at   TEXT,
    checked_in_by   TEXT,
    qr_png          BLOB,
    email_status    TEXT NOT NULL DEFAULT 'pending',
    email_error     TEXT,
    consent_at      TEXT,
    consent_version TEXT,
    extra           TEXT NOT NULL DEFAULT '{}',
    source          TEXT NOT NULL DEFAULT 'online',
    submit_key      TEXT,
    cancelled_at    TEXT
);
CREATE TABLE IF NOT EXISTS checkins (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id    INTEGER,
    attendee_id INTEGER REFERENCES attendees(id),
    result      TEXT NOT NULL,
    scanned_at  TEXT NOT NULL,
    operator    TEXT,
    note        TEXT
);
CREATE TABLE IF NOT EXISTS email_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    attendee_id     INTEGER REFERENCES attendees(id),
    event_id        INTEGER,
    kind            TEXT NOT NULL,
    subject         TEXT,
    body            TEXT,
    status          TEXT NOT NULL DEFAULT 'queued',
    attempts        INTEGER NOT NULL DEFAULT 0,
    last_error      TEXT,
    created_at      TEXT NOT NULL,
    claimed_at      TEXT,
    sent_at         TEXT,
    next_attempt_at TEXT
);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rate_limits (
    key          TEXT PRIMARY KEY,
    window_start INTEGER NOT NULL,
    count        INTEGER NOT NULL
)
"""

INDEXES = [
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_attendees_event_email ON attendees(event_id, email)",
    "CREATE INDEX IF NOT EXISTS ix_attendees_event_status ON attendees(event_id, status)",
    "CREATE INDEX IF NOT EXISTS ix_checkins_event ON checkins(event_id, id)",
    "CREATE INDEX IF NOT EXISTS ix_email_due ON email_log(status, next_attempt_at)",
    "CREATE INDEX IF NOT EXISTS ix_email_attendee ON email_log(attendee_id)",
    "CREATE INDEX IF NOT EXISTS ix_events_organizer ON events(organizer_id)",
]

# Columns added after v1; used to migrate the original single-event database in place.
ADDED_COLUMNS = {
    "attendees": [("event_id", "INTEGER"), ("checked_in_by", "TEXT"), ("consent_at", "TEXT"),
                  ("consent_version", "TEXT"), ("extra", "TEXT NOT NULL DEFAULT '{}'"),
                  ("source", "TEXT NOT NULL DEFAULT 'online'"), ("submit_key", "TEXT"), ("cancelled_at", "TEXT"),
                  ("qr_png", "BLOB")],
    "checkins": [("event_id", "INTEGER")],
}

SCHEMA_VERSION = "3"  # bump whenever SCHEMA, INDEXES or migrate() change

STAR_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O/1/I/L


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def is_postgres(target):
    return str(target).startswith(("postgres://", "postgresql://"))


def _pg(sql):
    return (sql.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY")
               .replace("INTEGER REFERENCES", "BIGINT REFERENCES")
               .replace("INTEGER NOT NULL REFERENCES", "BIGINT NOT NULL REFERENCES")
               .replace("BLOB", "BYTEA"))


class Conn:
    """Thin wrapper giving SQLite and Postgres the same `execute(sql, args)` surface."""

    def __init__(self, raw, pg):
        self.raw, self.pg = raw, pg

    def execute(self, sql, args=()):
        if self.pg:
            return self.raw.execute(sql.replace("?", "%s"), tuple(args))
        return self.raw.execute(sql, args)

    def one(self, sql, args=()):
        r = self.execute(sql, args).fetchone()
        return dict(r) if r is not None else None

    def all(self, sql, args=()):
        return [dict(r) for r in self.execute(sql, args).fetchall()]

    def close(self):
        self.raw.close()


def connect(target):
    if is_postgres(target):
        if psycopg is None:
            raise RuntimeError("psycopg is required for a Postgres DATABASE_URL")
        raw = psycopg.connect(target, autocommit=True, row_factory=dict_row, connect_timeout=10, prepare_threshold=None)
        return Conn(raw, True)
    raw = sqlite3.connect(target, timeout=15, isolation_level=None, check_same_thread=False)
    raw.row_factory = sqlite3.Row
    raw.execute("PRAGMA foreign_keys = ON")
    raw.execute("PRAGMA journal_mode = WAL")
    raw.execute("PRAGMA busy_timeout = 15000")
    return Conn(raw, False)


def get_db():
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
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


# ---------- schema & migration ----------
def _columns(conn, table):
    if conn.pg:
        return {r["column_name"] for r in conn.all(
            "SELECT column_name FROM information_schema.columns WHERE table_name = ?", (table,))}
    return {r["name"] for r in conn.all(f"PRAGMA table_info({table})")}


def _tables(conn):
    if conn.pg:
        return {r["table_name"] for r in conn.all(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = current_schema()")}
    return {r["name"] for r in conn.all("SELECT name FROM sqlite_master WHERE type = 'table'")}


def _sqlite_rebuild_attendees(conn):
    """v1 SQLite had UNIQUE(email) and a narrower status CHECK; SQLite can only fix that by rebuilding."""
    old_cols = _columns(conn, "attendees")
    # keep checkins' FK pointing at "attendees" (not the renamed copy) and allow the swap
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("PRAGMA legacy_alter_table = ON")
    with tx(conn):
        conn.execute("ALTER TABLE attendees RENAME TO attendees_v1")
        create = SCHEMA.split("CREATE TABLE IF NOT EXISTS attendees")[1].split("CREATE TABLE")[0].rstrip().rstrip(";")
        conn.execute("CREATE TABLE attendees" + create)
        keep = [c for c in _columns(conn, "attendees") if c in old_cols]
        cols = ", ".join(keep)
        conn.execute(f"INSERT INTO attendees ({cols}) SELECT {cols} FROM attendees_v1")
        conn.execute("DROP TABLE attendees_v1")
    conn.execute("PRAGMA legacy_alter_table = OFF")
    conn.execute("PRAGMA foreign_keys = ON")


def migrate(conn):
    """Bring any earlier ASTRA database up to the current schema. Additive and re-runnable."""
    tables = _tables(conn)
    if "attendees" in tables:
        cols = _columns(conn, "attendees")
        if not conn.pg and "event_id" not in cols:
            _sqlite_rebuild_attendees(conn)
        for table, added in ADDED_COLUMNS.items():
            if table not in tables:
                continue
            have = _columns(conn, table)
            for name, decl in added:
                if name not in have:
                    ine = "IF NOT EXISTS " if conn.pg else ""
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {ine}{name} {_pg(decl) if conn.pg else decl}")
        if conn.pg:
            # v1 constraints: one registration per email across *all* events, and no CANCELLED status
            conn.execute("ALTER TABLE attendees DROP CONSTRAINT IF EXISTS attendees_email_key")
            conn.execute("ALTER TABLE attendees DROP CONSTRAINT IF EXISTS attendees_status_check")
            conn.execute("ALTER TABLE attendees ADD CONSTRAINT attendees_status_check CHECK "
                         "(status IN ('REGISTERED','CHECKED_IN','INVALID','CANCELLED'))")


MIGRATION_LOCK = 4_242_001  # Postgres advisory lock id: one instance migrates at a time


def schema_is_current(conn):
    try:
        row = conn.one("SELECT value FROM meta WHERE key = 'schema_version'")
    except Exception:  # meta table doesn't exist yet (fresh or v1 database)
        return False
    return bool(row) and row["value"] == SCHEMA_VERSION


def init_db(target):
    conn = connect(target)
    try:
        if schema_is_current(conn):
            return  # cold starts on serverless: one query instead of ~20 DDL round trips
        if conn.pg:
            # several serverless instances can cold-start at once on a deploy: serialize the migration
            conn.execute("SELECT pg_advisory_lock(?)", (MIGRATION_LOCK,))
            if schema_is_current(conn):
                return
        schema = _pg(SCHEMA) if conn.pg else SCHEMA
        migrate(conn)
        for stmt in filter(None, (s.strip() for s in schema.split(";"))):
            conn.execute(stmt)
        migrate(conn)  # adds columns to any table that pre-existed
        for stmt in INDEXES:
            conn.execute(stmt)
        conn.execute("INSERT INTO meta(key, value) VALUES ('schema_version', ?) "
                     "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (SCHEMA_VERSION,))
    finally:
        if conn.pg:
            try:
                conn.execute("SELECT pg_advisory_unlock_all()")
            except Exception:
                pass
        conn.close()


def adopt_legacy_rows(conn, owner_id, legacy=None):
    """v1 rows have no event. Attach them to a draft 'legacy' event the organizer must review.

    `legacy` is the v1 settings dict (event_name / event_date / event_venue). Safe to call from
    several cold-starting instances: the orphan check is repeated inside the transaction under a lock.
    """
    if not conn.one("SELECT COUNT(*) AS n FROM attendees WHERE event_id IS NULL")["n"]:
        return None
    legacy = legacy if isinstance(legacy, dict) else {"event_name": legacy}
    with tx(conn):
        if conn.pg:
            conn.execute("SELECT pg_advisory_xact_lock(?)", (MIGRATION_LOCK + 1,))
        if not conn.one("SELECT COUNT(*) AS n FROM attendees WHERE event_id IS NULL")["n"]:
            return None  # another instance adopted them while we waited
        now = now_iso()
        slug = "legacy-" + secrets.token_hex(3)
        note = ("Created automatically for registrations made before multi-event support. "
                "Set the real date and venue, then publish.")
        if legacy.get("event_date"):
            note += f" The original event date was entered as: {legacy['event_date']}."
        ev = conn.one(
            "INSERT INTO events(organizer_id, slug, title, description, starts_at, venue, status, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?) RETURNING id",
            (owner_id, slug, legacy.get("event_name") or "ASTRA Seminar", note, now, legacy.get("event_venue") or "",
             "draft", now, now))
        conn.execute("UPDATE attendees SET event_id = ? WHERE event_id IS NULL", (ev["id"],))
        conn.execute("UPDATE checkins SET event_id = ? WHERE event_id IS NULL", (ev["id"],))
    return ev["id"]


# ---------- rate limiting (shared across serverless instances) ----------
def hit(conn, key, limit, window_s):
    """Count one attempt for `key` in a fixed window. Returns True while within `limit`."""
    now = int(time.time())
    start = now - now % window_s
    row = conn.one(
        "INSERT INTO rate_limits(key, window_start, count) VALUES (?, ?, 1) "
        "ON CONFLICT(key) DO UPDATE SET "
        " count = CASE WHEN rate_limits.window_start = excluded.window_start THEN rate_limits.count + 1 ELSE 1 END,"
        " window_start = excluded.window_start "
        "RETURNING count",
        (key, start))
    if secrets.randbelow(200) == 0:  # occasional cleanup of stale windows
        conn.execute("DELETE FROM rate_limits WHERE window_start < ?", (now - 86400,))
    return row["count"] <= limit


def new_star_id():
    pick = lambda n: "".join(secrets.choice(STAR_ALPHABET) for _ in range(n))
    return f"AST-{pick(4)}-{pick(4)}"


def new_token():
    return secrets.token_urlsafe(18)  # 144 bits
