"""The four-stage pipeline end to end: register -> QR -> email -> door scan, per event."""
import re
import threading
from email import message_from_bytes, policy

import cv2
import numpy as np

from conftest import (api, create_event, csrf, event_slug, login, make_app, register, rows, token_from)


def decode_qr(png):
    img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    return cv2.QRCodeDetector().detectAndDecode(img)[0]


def test_full_pipeline(client, app, smtp_sink):
    login(client)
    eid = create_event(client)
    slug = event_slug(app, eid)

    # Stage 1: every field lands, unmangled and normalised
    r = register(client, slug, full_name="  José Ñuñez   Jr. ", email=" Jose.Nunez@Example.COM ",
                 organization="Ateneo de Manila", phone="0917-123-4567")
    token = token_from(r)
    a = rows(app, "SELECT * FROM attendees")[0]
    assert a["full_name"] == "José Ñuñez Jr."
    assert a["email"] == "jose.nunez@example.com"
    assert a["organization"] == "Ateneo de Manila"
    assert a["phone"] == "+639171234567"
    assert a["event_id"] == eid and a["status"] == "REGISTERED"
    assert a["consent_at"], "consent timestamp must be stored (RA 10173)"
    assert re.fullmatch(r"AST-[A-Z0-9]{4}-[A-Z0-9]{4}", a["star_id"])

    # Ticket shows immediately, independent of email
    page = client.get(f"/t/{token}?new=1").get_data(as_text=True)
    for must in ("José Ñuñez Jr.", a["star_id"], "Dev Seminar 2026", "UP Diliman"):
        assert must in page

    # Stage 2: QR decodes to the opaque token only
    png = client.get(f"/t/{token}/qr.png").data
    payload = decode_qr(png)
    assert payload == "ASTRA1." + token
    assert "jose" not in payload.lower() and str(a["id"]) != payload
    assert len(token) >= 22  # >=128 bits of randomness

    # Stage 3: registration queued the email (did not send inline) ...
    assert smtp_sink.messages == []
    log = rows(app, "SELECT * FROM email_log")
    assert [(l["kind"], l["status"]) for l in log] == [("ticket", "queued")]
    # ... and the ticket page's send trigger delivers it
    r = client.post(f"/t/{token}/send", headers={"X-CSRF-Token": csrf(client, f"/t/{token}")})
    assert r.status_code == 200 and r.get_json()["email_status"] == "sent"
    assert len(smtp_sink.messages) == 1
    msg = message_from_bytes(smtp_sink.messages[0], policy=policy.default)
    html = msg.get_body(preferencelist=("html",)).get_content()
    text = msg.get_body(preferencelist=("plain",)).get_content()
    assert "cid:" in html and "data:image" not in html
    for must in (a["star_id"], "Dev Seminar 2026", "UP Diliman", f"https://astra.test/t/{token}"):
        assert must in text, must  # works with images off
    pngs = [p.get_content() for p in msg.walk() if p.get_content_type() == "image/png"]
    assert len(pngs) >= 2 and all(decode_qr(p) == payload for p in pngs)  # inline + attachment
    assert any(p.get_content_type() == "text/calendar" for p in msg.walk())

    # Stage 4: door scan (organizer) -> CHECKED_IN, then duplicate
    first = api(client, "POST", f"/api/events/{eid}/scan", {"code": payload}).get_json()
    assert first["result"] == "CHECKED_IN" and first["attendee"]["name"] == "José Ñuñez Jr."
    a = rows(app, "SELECT * FROM attendees")[0]
    assert a["status"] == "CHECKED_IN" and a["checked_in_at"] and a["checked_in_by"] == "owner@astra.test"
    second = api(client, "POST", f"/api/events/{eid}/scan", {"code": payload}).get_json()
    assert second["result"] == "DUPLICATE" and second["attendee"]["checked_in_at"] == first["attendee"]["checked_in_at"]


def test_fifty_registrations_ten_concurrent_have_unique_qr(client, app):
    login(client)
    slug = event_slug(app, create_event(client))
    for i in range(40):
        assert register(client, slug, email=f"p{i}@example.com").status_code == 303
    errs = []

    def worker(i):
        c = app.test_client()
        r = register(c, slug, email=f"c{i}@example.com")
        if r.status_code != 303:
            errs.append(r.status_code)

    ts = [threading.Thread(target=worker, args=(i,)) for i in range(10)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert errs == []
    rs = rows(app, "SELECT token, star_id, qr_png FROM attendees")
    assert len(rs) == 50
    assert len({r["token"] for r in rs}) == 50 and len({r["star_id"] for r in rs}) == 50
    assert all(r["qr_png"] for r in rs)


def test_last_seat_cannot_be_double_booked(client, app):
    login(client)
    slug = event_slug(app, create_event(client, capacity="3"))
    for i in range(2):
        register(client, slug, email=f"s{i}@example.com")
    codes = []

    def worker(i):
        codes.append(register(app.test_client(), slug, email=f"race{i}@example.com").status_code)

    ts = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert codes.count(303) == 1
    assert len(rows(app, "SELECT id FROM attendees")) == 3
    assert "Event full" in client.get(f"/e/{slug}").get_data(as_text=True)


def test_concurrent_scans_admit_once(client, app):
    login(client)
    eid = create_event(client)
    token = token_from(register(client, event_slug(app, eid)))
    from astra import registry
    results = []

    def worker():
        from astra import db as dbm
        c = dbm.connect(app.config["DATABASE"])
        try:
            results.append(registry.check_in(c, eid, "ASTRA1." + token, "gate")["result"])
        finally:
            c.close()

    ts = [threading.Thread(target=worker) for _ in range(8)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert results.count("CHECKED_IN") == 1 and results.count("DUPLICATE") == 7


def test_email_failure_never_blocks_registration_and_is_logged(tmp_path):
    app = make_app(tmp_path, smtp_port=1)  # nothing listens on port 1 -> connection refused
    c = app.test_client()
    login(c)
    slug = event_slug(app, create_event(c))
    r = register(c, slug)
    assert r.status_code == 303
    token = token_from(r)
    assert "Juan dela Cruz" in c.get(f"/t/{token}").get_data(as_text=True)
    out = c.post(f"/t/{token}/send", headers={"X-CSRF-Token": csrf(c, f"/t/{token}")}).get_json()
    assert out["email_status"] == "failed"
    log = rows(app, "SELECT * FROM email_log")[0]
    assert log["status"] == "failed" and log["attempts"] == 1 and log["last_error"]
    assert log["next_attempt_at"], "a retry must be scheduled"
