"""Gmail-style daily quota: emails must wait for the quota to reset, not burn their retries and be dropped."""
import socketserver
import threading

import pytest

from astra import mailq
from conftest import create_event, csrf, event_slug, login, make_app, register, rows, token_from


class _QuotaSMTP(socketserver.StreamRequestHandler):
    def handle(self):
        w = lambda s: self.wfile.write((s + "\r\n").encode())
        w("220 quota-sink")
        for line in iter(self.rfile.readline, b""):
            cmd = line.decode(errors="replace").strip().upper()
            if cmd.startswith("MAIL"):
                w("550 5.4.5 Daily user sending quota exceeded.")
            elif cmd.startswith("QUIT"):
                w("221 bye"); return
            else:
                w("250 ok")


@pytest.fixture
def quota_port():
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _QuotaSMTP)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1]
    srv.shutdown(); srv.server_close()


def test_quota_rejection_defers_without_using_retries(tmp_path, quota_port):
    app = make_app(tmp_path, quota_port)
    c = app.test_client()
    login(c)
    token = token_from(register(c, event_slug(app, create_event(c))))
    for _ in range(3):  # however often the page/dashboards poke the queue while the quota is exhausted
        c.post(f"/t/{token}/send", headers={"X-CSRF-Token": csrf(c, f"/t/{token}")})
    log = rows(app, "SELECT * FROM email_log")[0]
    assert log["status"] == "queued" and log["attempts"] == 0
    assert "quota" in log["last_error"].lower() and log["next_attempt_at"]


def test_gmail_gets_a_conservative_default_daily_cap(tmp_path):
    app = make_app(tmp_path, SMTP_HOST="smtp.gmail.com", MAIL_DAILY_LIMIT=None)
    assert mailq.daily_cap(app.config) <= 100
    other = make_app(tmp_path / "x", SMTP_HOST="smtp-relay.brevo.com", MAIL_DAILY_LIMIT=None)
    assert mailq.daily_cap(other.config) == 300
