"""The production database was created by v1 (single event, UNIQUE(email)). Migration must keep its rows."""
import sqlite3

from astra import db as dbm
from conftest import make_app, rows

V1_SCHEMA = """
CREATE TABLE attendees (id INTEGER PRIMARY KEY AUTOINCREMENT, star_id TEXT NOT NULL UNIQUE, token TEXT NOT NULL UNIQUE,
  full_name TEXT NOT NULL, email TEXT NOT NULL UNIQUE, organization TEXT NOT NULL, phone TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'REGISTERED' CHECK (status IN ('REGISTERED','CHECKED_IN','INVALID')),
  registered_at TEXT NOT NULL, checked_in_at TEXT, qr_png BLOB, email_status TEXT NOT NULL DEFAULT 'pending', email_error TEXT);
CREATE TABLE checkins (id INTEGER PRIMARY KEY AUTOINCREMENT, attendee_id INTEGER REFERENCES attendees(id),
  result TEXT NOT NULL, scanned_at TEXT NOT NULL, operator TEXT, note TEXT);
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
INSERT INTO settings VALUES ('event_name', 'ASTRA Seminar');
INSERT INTO attendees(star_id, token, full_name, email, organization, phone, registered_at, email_status)
  VALUES ('AST-AAAA-BBBB', 'tok123456789012345678', 'Real Person', 'real@example.com', 'UP', '09171234567', '2026-11-21T06:00:00+00:00', 'failed');
INSERT INTO checkins(attendee_id, result, scanned_at) VALUES (1, 'CHECKED_IN', '2026-11-21T06:10:00+00:00');
"""


def test_v1_database_is_migrated_without_losing_rows(tmp_path):
    path = tmp_path / "astra.db"
    c = sqlite3.connect(path)
    c.executescript(V1_SCHEMA)
    c.close()
    app = make_app(tmp_path)
    a = rows(app, "SELECT * FROM attendees")
    assert len(a) == 1 and a[0]["full_name"] == "Real Person" and a[0]["token"] == "tok123456789012345678"
    ev = rows(app, "SELECT * FROM events WHERE id = ?", (a[0]["event_id"],))[0]
    assert ev["status"] == "draft" and ev["title"] == "ASTRA Seminar"  # organizer must review before it goes public
    assert rows(app, "SELECT event_id FROM checkins")[0]["event_id"] == ev["id"]
    # new rules now apply: same email may register for a second event; CANCELLED is a valid status
    conn = dbm.connect(app.config["DATABASE"])
    conn.execute("UPDATE attendees SET status = 'CANCELLED' WHERE id = 1")
    conn.execute("INSERT INTO events(organizer_id, slug, title, starts_at, status, created_at, updated_at) "
                 "VALUES (1, 'second', 'Second', '2027-01-01T00:00:00+00:00', 'published', 'x', 'x')")
    conn.execute("INSERT INTO attendees(event_id, star_id, token, full_name, email, organization, phone, registered_at) "
                 "VALUES (2, 'AST-CCCC-DDDD', 'tok2', 'Real Person', 'real@example.com', 'UP', '+639171234567', 'x')")
    conn.close()
    # re-running is safe
    make_app(tmp_path)
    assert len(rows(app, "SELECT id FROM attendees")) == 2
    assert len(rows(app, "SELECT id FROM events")) == 2
