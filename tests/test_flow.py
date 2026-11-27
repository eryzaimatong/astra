"""End-to-end workflow test: register -> QR -> email -> scan -> check-in -> duplicate scan."""
import re
import socketserver
import threading
from email import message_from_bytes, policy

import cv2
import numpy as np
import pytest

from astra import create_app
from astra import db as dbm

SAMPLE = {"full_name": "Amara Okafor", "email": "Amara.Okafor@example.com",
          "organization": "Northwind Labs", "phone": "+63 917 123 4567"}


# ---- tiny SMTP sink so we exercise the real SMTP delivery path ----
class _Handler(socketserver.StreamRequestHandler):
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
            cmd = line.decode().strip().upper()
            if cmd.startswith("EHLO") or cmd.startswith("HELO"):
                w("250 sink")
            elif cmd.startswith(("MAIL", "RCPT", "RSET", "NOOP")):
                w("250 ok")
            elif cmd.startswith("DATA"):
                w("354 go"); data_mode = True
            elif cmd.startswith("QUIT"):
                w("221 bye"); return
            else:
                w("250 ok")


@pytest.fixture
def smtp_sink():
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _Handler)
    srv.daemon_threads, srv.messages = True, []
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown(); srv.server_close()


@pytest.fixture
def app(tmp_path, smtp_sink):
    import os
    extra = {}
    pg = os.environ.get("TEST_DATABASE_URL")  # optional: run the same suite against Postgres
    if pg:
        extra["DATABASE"] = pg
        dbm.init_db(pg)
        c = dbm.connect(pg)
        c.execute("TRUNCATE checkins, attendees RESTART IDENTITY CASCADE")
        c.close()
    return create_app({**extra,
        "TESTING": True, "INSTANCE_PATH": str(tmp_path), "SECRET_KEY": "test-secret",
        "ADMIN_USERNAME": "organizer", "ADMIN_PASSWORD": "correct horse battery",
        "BASE_URL": "https://astra.test", "MAIL_ASYNC": False,
        "SMTP_HOST": "127.0.0.1", "SMTP_PORT": smtp_sink.server_address[1],
        "SMTP_SECURITY": "none", "MAIL_FROM": "astra@astra.test",
    })


@pytest.fixture
def client(app):
    return app.test_client()


def csrf(client, path="/"):
    html = client.get(path).get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1) if 'name="csrf_token"' in html \
        else re.search(r'data-csrf="([^"]+)"', html).group(1)


def register(client, **over):
    data = {**SAMPLE, **over, "csrf_token": csrf(client)}
    return client.post("/", data=data)


def login(client):
    return client.post("/admin/login", data={"username": "organizer", "password": "correct horse battery",
                                              "csrf_token": csrf(client, "/admin/login")})


def scan(client, code):
    return client.post("/api/scan", json={"code": code}, headers={"X-CSRF-Token": csrf(client, "/")})


def decode_qr(png_bytes):
    img = cv2.imdecode(np.frombuffer(png_bytes, np.uint8), cv2.IMREAD_COLOR)
    text, _pts, _ = cv2.QRCodeDetector().detectAndDecode(img)
    return text


def test_full_workflow(client, app, smtp_sink):
    # 1-3. Registration succeeds, details saved, unique Star ID generated
    r = register(client)
    assert r.status_code == 302 and "/registered/" in r.headers["Location"]
    with app.app_context():
        conn = dbm.connect(app.config["DATABASE"])
        row = conn.execute("SELECT * FROM attendees").fetchone()
    assert row["full_name"] == "Amara Okafor"
    assert row["email"] == "amara.okafor@example.com"
    assert row["organization"] == "Northwind Labs" and row["phone"] == "+63 917 123 4567"
    assert re.fullmatch(r"AST-[A-Z0-9]{4}-[A-Z0-9]{4}", row["star_id"])
    assert row["status"] == "REGISTERED" and row["checked_in_at"] is None

    # success page shows the Star ID
    page = client.get(r.headers["Location"]).get_data(as_text=True)
    assert row["star_id"] in page and "Your place among the stars is confirmed." in page

    # 4. QR generated, stored and referenced; encodes a token, not personal data
    png = client.get(f"/pass/{row['token']}/qr.png").data
    assert bytes(row["qr_png"]) == png  # the QR image is stored with the attendee record
    payload = decode_qr(png)
    assert payload == "ASTRA1." + row["token"]
    for secret in ("Amara", "okafor", "example.com", "Northwind", "917"):
        assert secret.lower() not in payload.lower()
    assert row["token"] != row["star_id"]

    # 5. Confirmation email delivered over SMTP with a scannable QR, name and Star ID
    assert len(smtp_sink.messages) == 1
    assert dbm.connect(app.config["DATABASE"]).execute("SELECT email_status FROM attendees").fetchone()["email_status"] == "sent"
    msg = message_from_bytes(smtp_sink.messages[0], policy=policy.default)
    assert msg["To"].endswith("<amara.okafor@example.com>")
    body = msg.get_body(preferencelist=("html",)).get_content()
    assert "Your place among the stars is confirmed." in body
    assert "Amara Okafor" in body and row["star_id"] in body
    images = [p.get_content() for p in msg.walk() if p.get_content_type() == "image/png"]
    assert images and all(decode_qr(i) == payload for i in images)
    assert "cid:" in body and f"https://astra.test/pass/{row['token']}" in body

    # 6-8. Organizer scans: identified and checked in
    assert scan(client, payload).status_code == 401  # must be signed in
    assert login(client).status_code == 302
    first = scan(client, payload).get_json()
    assert first["result"] == "CHECKED_IN" and first["title"] == "Star Illuminated"
    assert first["attendee"]["name"] == "Amara Okafor" and first["attendee"]["star_id"] == row["star_id"]
    assert first["stats"]["checked_in"] == 1 and first["stats"]["pending"] == 0
    stored = dbm.connect(app.config["DATABASE"]).execute("SELECT status, checked_in_at FROM attendees").fetchone()
    assert stored["status"] == "CHECKED_IN" and stored["checked_in_at"]

    # 9. Second scan -> already checked in, original timestamp preserved
    second = scan(client, payload).get_json()
    assert second["result"] == "DUPLICATE" and second["title"] == "Already Checked In"
    assert second["attendee"]["checked_in_at"] == first["attendee"]["checked_in_at"]
    assert second["stats"]["checked_in"] == 1


def test_duplicate_email_rejected_case_insensitive(client):
    assert register(client).status_code == 302
    r = register(client, email="AMARA.OKAFOR@EXAMPLE.COM")
    assert r.status_code == 422 and "already registered" in r.get_data(as_text=True)


@pytest.mark.parametrize("field,value", [
    ("full_name", ""), ("full_name", "A"), ("email", "not-an-email"), ("email", "a@b"),
    ("organization", ""), ("phone", "abc"), ("phone", "123"),
])
def test_validation(client, field, value):
    r = register(client, **{field: value})
    assert r.status_code == 422


def test_rejects_missing_csrf(client):
    assert client.post("/", data=SAMPLE).status_code == 400


def test_invalid_and_revoked_codes(client, app):
    register(client)
    login(client)
    bad = scan(client, "ASTRA1.totally-made-up-token").get_json()
    assert bad["result"] == "INVALID" and bad["title"] == "Unrecognized Signal" and bad["attendee"] is None
    assert scan(client, "garbage").get_json()["result"] == "INVALID"

    conn = dbm.connect(app.config["DATABASE"])
    row = conn.execute("SELECT * FROM attendees").fetchone()
    tok = csrf(client, "/")
    client.post(f"/admin/attendees/{row['id']}/validity", data={"action": "invalidate", "csrf_token": tok})
    assert scan(client, "ASTRA1." + row["token"]).get_json()["result"] == "REVOKED"
    client.post(f"/admin/attendees/{row['id']}/validity", data={"action": "restore", "csrf_token": tok})
    assert scan(client, "ASTRA1." + row["token"]).get_json()["result"] == "CHECKED_IN"


def test_manual_star_id_fallback_and_unique_ids(client, app):
    for i in range(3):
        register(client, email=f"user{i}@example.com")
    conn = dbm.connect(app.config["DATABASE"])
    rows = conn.execute("SELECT star_id, token FROM attendees").fetchall()
    assert len({r["star_id"] for r in rows}) == 3 and len({r["token"] for r in rows}) == 3
    login(client)
    out = scan(client, rows[0]["star_id"].lower()).get_json()
    assert out["result"] == "CHECKED_IN"


def test_concurrent_scans_check_in_once(client, app):
    register(client)
    conn = dbm.connect(app.config["DATABASE"])
    token = conn.execute("SELECT token FROM attendees").fetchone()["token"]
    results = []

    def worker():
        c = dbm.connect(app.config["DATABASE"])
        results.append(dbm.check_in(c, "ASTRA1." + token)["result"])

    ts = [threading.Thread(target=worker) for _ in range(8)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert sorted(results).count("CHECKED_IN") == 1 and results.count("DUPLICATE") == 7


def test_admin_pages_require_login_and_render(client):
    for path in ("/admin", "/admin/attendees", "/admin/scan", "/admin/settings", "/api/summary"):
        assert client.get(path).status_code in (302, 401)
    register(client)
    assert login(client).status_code == 302
    for path in ("/admin", "/admin/attendees", "/admin/attendees?q=amara&status=REGISTERED",
                 "/admin/attendees/1", "/admin/scan", "/admin/settings", "/api/summary", "/admin/attendees.csv"):
        assert client.get(path).status_code == 200, path
    assert "Northwind" in client.get("/admin/attendees?q=northwind").get_data(as_text=True)
    assert "Amara" not in client.get("/admin/attendees?q=zzz").get_data(as_text=True)


def test_bad_login_and_unknown_pass(client):
    r = client.post("/admin/login", data={"username": "organizer", "password": "nope",
                                           "csrf_token": csrf(client, "/admin/login")})
    assert r.status_code == 401
    assert client.get("/pass/does-not-exist").status_code == 404
    assert client.get("/registered/does-not-exist").status_code == 404


def test_email_saved_locally_without_smtp(tmp_path):
    app = create_app({"TESTING": True, "INSTANCE_PATH": str(tmp_path), "SECRET_KEY": "x",
                      "MAIL_ASYNC": False, "SMTP_HOST": None})
    c = app.test_client()
    assert register(c).status_code == 302
    status = dbm.connect(app.config["DATABASE"]).execute("SELECT email_status FROM attendees").fetchone()["email_status"]
    assert status == "saved_locally" and list((tmp_path / "outbox").glob("*.eml"))
