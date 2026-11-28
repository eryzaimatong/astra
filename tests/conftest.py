"""Shared fixtures: an app on a throwaway database, a real SMTP sink, and helpers that drive real routes."""
import os
import re
import socketserver
import threading
from datetime import datetime, timedelta, timezone

import pytest

from astra import create_app
from astra import db as dbm

OWNER = ("owner@astra.test", "correct horse battery staple")
MANILA = timezone(timedelta(hours=8))


class _SMTPHandler(socketserver.StreamRequestHandler):
    def handle(self):
        w = lambda s: self.wfile.write((s + "\r\n").encode())
        w("220 sink ready")
        data_mode, buf = False, []
        while True:
            line = self.rfile.readline()
            if not line:
                return
            if data_mode:
                if line in (b".\r\n", b".\n"):
                    self.server.messages.append(b"".join(buf))
                    data_mode, buf = False, []
                    w("250 queued")
                else:
                    buf.append(line[1:] if line.startswith(b"..") else line)
                continue
            cmd = line.decode(errors="replace").strip().upper()
            if cmd.startswith(("EHLO", "HELO")):
                w("250 sink")
            elif cmd.startswith("DATA"):
                w("354 go"); data_mode = True
            elif cmd.startswith("QUIT"):
                w("221 bye"); return
            else:
                w("250 ok")


@pytest.fixture
def smtp_sink():
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _SMTPHandler)
    srv.daemon_threads, srv.messages = True, []
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown(); srv.server_close()


def make_app(tmp_path, smtp_port=None, **over):
    cfg = {
        "TESTING": True, "INSTANCE_PATH": str(tmp_path), "SECRET_KEY": "test-secret",
        "ADMIN_EMAIL": OWNER[0], "ADMIN_PASSWORD": OWNER[1], "BASE_URL": "https://astra.test",
        "MAIL_ASYNC": False, "SMTP_HOST": "127.0.0.1" if smtp_port else None, "SMTP_PORT": smtp_port,
        "SMTP_SECURITY": "none", "MAIL_FROM": "tickets@astra.test", "CRON_SECRET": "cron-secret",
    }
    pg = os.environ.get("TEST_DATABASE_URL")
    if pg:
        # the suite TRUNCATEs every table: refuse anything not explicitly marked as a scratch database
        if os.environ.get("TEST_DATABASE_IS_SCRATCH") != "yes-wipe-it":
            pytest.exit("TEST_DATABASE_URL is set but TEST_DATABASE_IS_SCRATCH=yes-wipe-it is not. "
                        "The tests delete all data in that database; never point them at production.", 2)
        cfg["DATABASE"] = pg
        dbm.init_db(pg)
        c = dbm.connect(pg)
        c.execute("TRUNCATE email_log, checkins, attendees, events, organizers, rate_limits RESTART IDENTITY CASCADE")
        c.close()
    cfg.update(over)
    return create_app(cfg)


@pytest.fixture
def app(tmp_path, smtp_sink):
    return make_app(tmp_path, smtp_sink.server_address[1])


@pytest.fixture
def client(app):
    return app.test_client()


def csrf(client, path="/"):
    html = client.get(path).get_data(as_text=True)
    m = re.search(r'data-csrf="([^"]+)"', html)
    assert m, f"no csrf token on {path}"
    return m.group(1)


def login(client, email=OWNER[0], password=OWNER[1]):
    return client.post("/admin/login", data={"email": email, "password": password, "csrf_token": csrf(client, "/admin/login")})


def manila(dt_str):
    return dt_str  # datetime-local strings are entered in Asia/Manila


def future(days=10, hour=9):
    d = datetime.now(MANILA) + timedelta(days=days)
    return d.replace(hour=hour, minute=0, second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M")


def past(days=2, hour=9):
    d = datetime.now(MANILA) - timedelta(days=days)
    return d.replace(hour=hour, minute=0, second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M")


def create_event(client, **over):
    data = {
        "title": "Dev Seminar 2026", "slug": "", "description": "A day of talks.",
        "starts_at": future(10, 9), "ends_at": future(10, 17), "venue": "UP Diliman, Quezon City",
        "map_url": "https://maps.app.goo.gl/example", "capacity": "", "reg_opens_at": "", "reg_closes_at": "",
        "contact_email": "org@astra.test", "status": "published", "extra_fields": "", "staff_pin": "",
    }
    data.update(over)
    data["csrf_token"] = csrf(client, "/admin")
    r = client.post("/admin/events/new", data=data)
    assert r.status_code == 303, r.get_data(as_text=True)[:2000]
    return int(r.headers["Location"].rstrip("/").split("/")[-1])


def event_slug(app, event_id):
    c = dbm.connect(app.config["DATABASE"])
    try:
        return c.execute("SELECT slug FROM events WHERE id = ?", (event_id,)).fetchone()["slug"]
    finally:
        c.close()


def register(client, slug, **over):
    data = {"full_name": "Juan dela Cruz", "email": "juan@example.com", "organization": "UP Diliman",
            "phone": "0917 123 4567", "consent": "1"}
    data.update(over)
    data["csrf_token"] = csrf(client, f"/e/{slug}")
    return client.post(f"/e/{slug}", data=data)


def token_from(resp):
    loc = resp.headers.get("Location", "")
    m = re.search(r"/t/([A-Za-z0-9_-]+)", loc)
    assert m, f"no ticket redirect: {resp.status_code} {loc}"
    return m.group(1)


def api(client, method, path, json=None, page="/admin"):
    tok = csrf(client, page)
    fn = client.post if method == "POST" else client.get
    return fn(path, json=json, headers={"X-CSRF-Token": tok}) if method == "POST" else fn(path)


def rows(app, sql, args=()):
    c = dbm.connect(app.config["DATABASE"])
    try:
        return [dict(r) for r in c.execute(sql, args).fetchall()]
    finally:
        c.close()


@pytest.fixture
def frozen_window(monkeypatch):
    """Rate limits count in fixed windows (db.hit). Freeze the clock inside one window so a test run that
    happens to cross a window boundary cannot reset the counter halfway through the test."""
    import types
    monkeypatch.setattr("astra.db.time", types.SimpleNamespace(time=lambda: 1_800_000_000.0))
