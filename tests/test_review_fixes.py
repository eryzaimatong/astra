"""Regression tests for the code-review findings on audit/readiness."""
import sqlite3
from datetime import datetime, timedelta, timezone

from astra import db as dbm
from astra import mailq
from conftest import (api, create_event, csrf, event_slug, login, make_app, register, rows, token_from)
from test_events import staff_login
from test_migration import V1_SCHEMA
from test_pipeline import decode_qr


# R1: concurrent cold starts must not create two legacy events
def test_legacy_adoption_is_idempotent(tmp_path):
    c = sqlite3.connect(tmp_path / "astra.db"); c.executescript(V1_SCHEMA); c.close()
    app = make_app(tmp_path)
    conn = dbm.connect(app.config["DATABASE"])
    try:
        assert dbm.adopt_legacy_rows(conn, 1, "ASTRA Seminar") is None  # second run finds nothing to adopt
    finally:
        conn.close()
    assert len(rows(app, "SELECT id FROM events")) == 1


# R2: a ticket whose QR image is missing heals instead of crashing
def test_missing_qr_image_is_regenerated(client, app, smtp_sink):
    login(client)
    token = token_from(register(client, event_slug(app, create_event(client))))
    conn = dbm.connect(app.config["DATABASE"]); conn.execute("UPDATE attendees SET qr_png = NULL"); conn.close()
    r = client.get(f"/t/{token}/qr.png")
    assert r.status_code == 200 and decode_qr(r.data) == "ASTRA1." + token
    assert rows(app, "SELECT qr_png FROM attendees")[0]["qr_png"]
    conn = dbm.connect(app.config["DATABASE"]); conn.execute("UPDATE attendees SET qr_png = NULL"); conn.close()
    out = client.post(f"/t/{token}/send", headers={"X-CSRF-Token": csrf(client, f"/t/{token}")}).get_json()
    assert out["email_status"] == "sent"


# R4: a failed ticket email is retried when the attendee's ticket page polls, not only from dashboards/cron
def test_status_poll_retries_due_email(client, app, smtp_sink):
    login(client)
    token = token_from(register(client, event_slug(app, create_event(client))))
    past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(timespec="seconds")
    conn = dbm.connect(app.config["DATABASE"])
    conn.execute("UPDATE email_log SET status = 'failed', attempts = 1, next_attempt_at = ?", (past,)); conn.close()
    assert client.get(f"/t/{token}/status").get_json()["email_status"] == "sent"
    assert len(smtp_sink.messages) == 1


# R5: queue processing stops when its time budget is used up (serverless functions have a hard limit)
def test_processing_respects_time_budget(client, app, smtp_sink):
    login(client)
    slug = event_slug(app, create_event(client))
    for i in range(3):
        register(app.test_client(), slug, email=f"b{i}@example.com")
    conn = dbm.connect(app.config["DATABASE"])
    try:
        out = mailq.process(dict(app.config), conn, limit=10, budget_s=0)
    finally:
        conn.close()
    assert out["sent"] == 0 and out["out_of_time"]
    assert {r["status"] for r in rows(app, "SELECT status FROM email_log")} == {"queued"}


# R6: the owner can reset an organizer's password and remove them
def test_owner_can_reset_and_remove_organizers(client, app):
    login(client)
    client.post("/admin/team", data={"name": "Org B", "email": "b@astra.test", "password": "another long password",
                                     "csrf_token": csrf(client, "/admin/team")})
    bid = rows(app, "SELECT id FROM organizers WHERE email = 'b@astra.test'")[0]["id"]
    r = client.post(f"/admin/team/{bid}/password", data={"password": "a brand new password", "csrf_token": csrf(client, "/admin/team")})
    assert r.status_code == 303
    other = app.test_client()
    assert login(other, "b@astra.test", "a brand new password").status_code == 303
    r = client.post(f"/admin/team/{bid}/remove", data={"csrf_token": csrf(client, "/admin/team")})
    assert r.status_code == 303 and not rows(app, "SELECT id FROM organizers WHERE id = ?", (bid,))
    assert other.get("/admin").status_code == 302  # their open session no longer works
    owner_id = rows(app, "SELECT id FROM organizers WHERE is_owner = 1")[0]["id"]
    client.post(f"/admin/team/{owner_id}/remove", data={"csrf_token": csrf(client, "/admin/team")})
    assert rows(app, "SELECT id FROM organizers WHERE id = ?", (owner_id,))  # the owner can't be removed


# minor: invalid submissions don't count against someone's email address
def test_bad_submissions_cannot_lock_out_an_email(client, app):
    login(client)
    slug = event_slug(app, create_event(client))
    for _ in range(8):
        register(app.test_client(), slug, email="victim@example.com", phone="nope")
    assert register(app.test_client(), slug, email="victim@example.com").status_code == 303


# minor: PIN guessing is limited per event across all IPs too
def test_pin_guessing_limited_across_ips(client, app, frozen_window):
    login(client)
    slug = event_slug(app, create_event(client, staff_pin="482913"))
    codes = []
    for i in range(32):
        c = app.test_client()
        r = c.post(f"/e/{slug}/staff", data={"pin": "000000", "staff_name": "x", "csrf_token": csrf(c, f"/e/{slug}/staff")},
                   environ_overrides={"REMOTE_ADDR": f"10.0.0.{i}"})
        codes.append(r.status_code)
    assert 429 in codes


# minor: door staff search shows what they need, not attendees' email addresses
def test_staff_search_hides_emails(client, app):
    login(client)
    eid = create_event(client, staff_pin="482913")
    slug = event_slug(app, eid)
    register(client, slug, full_name="Maria Clara", email="maria@example.com")
    staff, _ = staff_login(app, slug)
    found = staff.get(f"/api/events/{eid}/search?q=maria").get_json()["results"]
    assert found and "email" not in found[0]
    assert "email" in client.get(f"/api/events/{eid}/search?q=maria").get_json()["results"][0]  # organizers still see it


# minor: restoring a cancelled registration can't overbook a full event
def test_restore_respects_capacity(client, app):
    login(client)
    eid = create_event(client, capacity="1")
    slug = event_slug(app, eid)
    register(client, slug, email="first@example.com")
    aid = rows(app, "SELECT id FROM attendees")[0]["id"]
    client.post(f"/admin/events/{eid}/attendees/{aid}/cancel", data={"csrf_token": csrf(client, "/admin")})
    register(app.test_client(), slug, email="second@example.com")
    client.post(f"/admin/events/{eid}/attendees/{aid}/validity", data={"action": "restore", "csrf_token": csrf(client, "/admin")})
    assert rows(app, "SELECT status FROM attendees WHERE id = ?", (aid,))[0]["status"] == "CANCELLED"
