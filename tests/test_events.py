"""Multi-event behaviour: isolation, states, duplicates, consent, typos, staff access, door tools."""
import re

from conftest import (OWNER, api, create_event, csrf, event_slug, future, login, past, register, rows, token_from)


def add_organizer(client, email="b@astra.test", password="another long password"):
    return client.post("/admin/team", data={"name": "Org B", "email": email, "password": password,
                                            "csrf_token": csrf(client, "/admin/team")})


# ---------- organizer auth & isolation ----------
def test_admin_requires_login(client):
    for path in ("/admin", "/admin/events/new", "/admin/team", "/api/events/1/summary"):
        assert client.get(path).status_code in (302, 401), path


def test_organizers_cannot_touch_each_others_events(client, app):
    login(client)
    eid = create_event(client)
    assert add_organizer(client).status_code == 303
    client.post("/admin/logout", data={"csrf_token": csrf(client, "/admin")})
    assert login(client, "b@astra.test", "another long password").status_code == 303
    for path in (f"/admin/events/{eid}", f"/admin/events/{eid}/attendees", f"/admin/events/{eid}/attendees.csv",
                 f"/admin/events/{eid}/edit", f"/admin/events/{eid}/scan", f"/api/events/{eid}/summary"):
        assert client.get(path).status_code == 404, path
    r = api(client, "POST", f"/api/events/{eid}/scan", {"code": "ASTRA1.x"})
    assert r.status_code == 404
    assert "Dev Seminar 2026" not in client.get("/admin").get_data(as_text=True)


def test_only_owner_can_add_organizers(client):
    login(client)
    add_organizer(client)
    client.post("/admin/logout", data={"csrf_token": csrf(client, "/admin")})
    login(client, "b@astra.test", "another long password")
    assert add_organizer(client, "c@astra.test").status_code == 403


def test_passwords_are_hashed(client, app):
    login(client)
    add_organizer(client)
    stored = [r["password_hash"] for r in rows(app, "SELECT password_hash FROM organizers")]
    assert all(h and "another long password" not in h and OWNER[1] not in h for h in stored)


# ---------- public event states ----------
def test_event_page_shows_details_in_manila_time_and_og_tags(client, app):
    login(client)
    slug = event_slug(app, create_event(client, title="Dev Seminar 2026", starts_at=future(10, 9)))
    assert slug == "dev-seminar-2026"
    html = client.get(f"/e/{slug}").get_data(as_text=True)
    assert "9:00 AM" in html and "PHT" in html
    assert '<meta property="og:title" content="Dev Seminar 2026' in html
    assert 'property="og:image"' in html and 'property="og:description"' in html


def test_slugs_are_unique(client, app):
    login(client)
    a = event_slug(app, create_event(client, title="Same Title"))
    b = event_slug(app, create_event(client, title="Same Title"))
    assert a != b


def test_draft_is_hidden_from_public(client, app):
    login(client)
    slug = event_slug(app, create_event(client, status="draft"))
    anon = app.test_client()
    assert anon.get(f"/e/{slug}").status_code == 404
    assert client.get(f"/e/{slug}").status_code == 200  # organizer preview


def test_each_closed_state_has_a_purposeful_page(client, app):
    login(client)
    cases = {
        "This event was cancelled": dict(status="cancelled"),
        "Registration is closed": dict(status="closed"),
        "This event has ended": dict(starts_at=past(3, 9), ends_at=past(3, 17)),
        "Registration opens": dict(reg_opens_at=future(3, 9)),
        "Registration closed on": dict(reg_closes_at=past(1, 9)),
    }
    for text, over in cases.items():
        slug = event_slug(app, create_event(client, title="State " + text[:10], **over))
        html = app.test_client().get(f"/e/{slug}").get_data(as_text=True)
        assert text in html, text
        assert 'id="register-form"' not in html, text
        r = register(app.test_client(), slug)
        assert r.status_code in (403, 409, 422), text


# ---------- registration rules ----------
def test_same_email_two_events_ok_same_event_blocked_with_resend_path(client, app):
    login(client)
    a = event_slug(app, create_event(client, title="Event A"))
    b = event_slug(app, create_event(client, title="Event B"))
    assert register(client, a).status_code == 303
    assert register(client, b).status_code == 303
    again = register(app.test_client(), a, email="JUAN@example.com")
    body = again.get_data(as_text=True)
    assert again.status_code == 409 and "already registered" in body and "find-ticket" in body


def test_resubmitting_same_form_in_same_session_returns_same_ticket(client, app):
    login(client)
    slug = event_slug(app, create_event(client))
    t1 = token_from(register(client, slug))
    t2 = token_from(register(client, slug))
    assert t1 == t2 and len(rows(app, "SELECT id FROM attendees")) == 1


def test_consent_is_required(client, app):
    login(client)
    slug = event_slug(app, create_event(client))
    r = register(client, slug, consent="")
    assert r.status_code == 422 and "privacy notice" in r.get_data(as_text=True)
    html = client.get(f"/e/{slug}").get_data(as_text=True)
    assert 'name="consent"' in html and "checked" not in re.search(r'<input[^>]*name="consent"[^>]*>', html).group(0)


def test_typo_email_needs_confirmation(client, app):
    login(client)
    slug = event_slug(app, create_event(client))
    r = register(client, slug, email="juan@gmial.com")
    body = r.get_data(as_text=True)
    assert r.status_code == 422 and "juan@gmail.com" in body
    assert register(client, slug, email="juan@gmial.com", email_confirmed="1").status_code == 303


def test_server_side_validation_rejects_bad_input(client, app):
    login(client)
    slug = event_slug(app, create_event(client))
    for over in ({"full_name": ""}, {"email": "nope"}, {"phone": "12345"}, {"organization": ""},
                 {"full_name": "x" * 500}, {"organization": "y" * 500}):
        assert register(app.test_client(), slug, **over).status_code == 422, over


def test_custom_fields_per_event(client, app):
    login(client)
    slug = event_slug(app, create_event(client, extra_fields="Year level*: 1st | 2nd | 3rd | 4th\nT-shirt size"))
    html = client.get(f"/e/{slug}").get_data(as_text=True)
    assert "Year level" in html and "T-shirt size" in html
    assert register(app.test_client(), slug).status_code == 422  # required custom field missing
    fields = re.findall(r'name="(x_\d+)"', html)
    r = register(app.test_client(), slug, **{fields[0]: "2nd", fields[1]: "M"})
    assert r.status_code == 303
    assert "2nd" in rows(app, "SELECT extra FROM attendees")[0]["extra"]


def test_crowd_on_one_ip_is_not_locked_out_but_one_email_is_limited(client, app, frozen_window):
    login(client)
    slug = event_slug(app, create_event(client))
    codes = [register(app.test_client(), slug, email=f"cgnat{i}@example.com").status_code for i in range(50)]
    assert codes.count(303) == 50, codes
    spam = [register(app.test_client(), slug, email="target@example.com").status_code for _ in range(8)]
    assert 429 in spam


# ---------- recovery ----------
def test_find_ticket_does_not_reveal_registration_and_resends(client, app, smtp_sink):
    login(client)
    slug = event_slug(app, create_event(client))
    register(client, slug)
    page = f"/e/{slug}/find-ticket"
    c1 = app.test_client()
    known = c1.post(page, data={"email": "juan@example.com", "csrf_token": csrf(c1, page)})
    c2 = app.test_client()
    unknown = c2.post(page, data={"email": "nobody@example.com", "csrf_token": csrf(c2, page)})
    strip = lambda r: re.sub(r'(value|data-csrf)="[^"]*"', "", r.get_data(as_text=True)).replace(
        "juan@example.com", "EMAIL").replace("nobody@example.com", "EMAIL")
    assert known.status_code == unknown.status_code == 200
    assert strip(known) == strip(unknown)
    kinds = [r["kind"] for r in rows(app, "SELECT kind FROM email_log")]
    assert kinds.count("resend") == 1


# ---------- staff & door ----------
def staff_login(app, slug, pin="482913", name="Gate A"):
    c = app.test_client()
    r = c.post(f"/e/{slug}/staff", data={"pin": pin, "staff_name": name, "csrf_token": csrf(c, f"/e/{slug}/staff")})
    return c, r


def test_staff_pin_scopes_access_to_one_event(client, app):
    login(client)
    a = create_event(client, title="Event A", staff_pin="482913")
    b = create_event(client, title="Event B", staff_pin="771204")
    ta = token_from(register(client, event_slug(app, a)))
    tb = token_from(register(client, event_slug(app, b), email="b@example.com"))
    staff, r = staff_login(app, event_slug(app, a))
    assert r.status_code == 303
    door = f"/e/{event_slug(app, a)}/door"
    assert staff.get(door).status_code == 200
    ok = api(staff, "POST", f"/api/events/{a}/scan", {"code": "ASTRA1." + ta}, page=door).get_json()
    assert ok["result"] == "CHECKED_IN"
    assert rows(app, "SELECT checked_in_by FROM attendees WHERE token = ?", (ta,))[0]["checked_in_by"] == "Gate A"
    # cannot scan another event, cannot open organizer pages
    assert api(staff, "POST", f"/api/events/{b}/scan", {"code": "ASTRA1." + tb}, page=door).status_code == 404
    assert staff.get(f"/admin/events/{a}/attendees").status_code in (302, 401, 404)
    # wrong-event ticket at event A's door
    wrong = api(staff, "POST", f"/api/events/{a}/scan", {"code": "ASTRA1." + tb}, page=door).get_json()
    assert wrong["result"] == "WRONG_EVENT" and "Event B" in wrong["message"]


def test_wrong_pin_rejected_and_rate_limited(client, app, frozen_window):
    login(client)
    slug = event_slug(app, create_event(client, staff_pin="482913"))
    codes = [staff_login(app, slug, pin="000000")[1].status_code for _ in range(12)]
    assert codes[0] == 401 and 429 in codes


def test_undo_manual_search_and_walkin(client, app):
    login(client)
    eid = create_event(client)
    slug = event_slug(app, eid)
    token = token_from(register(client, slug, full_name="Maria Clara", email="maria@example.com"))
    page = f"/admin/events/{eid}/scan"
    r = api(client, "POST", f"/api/events/{eid}/scan", {"code": "ASTRA1." + token}, page=page).get_json()
    aid = r["attendee"]["id"]
    undo = api(client, "POST", f"/api/events/{eid}/undo", {"attendee_id": aid}, page=page).get_json()
    assert undo["ok"] and rows(app, "SELECT status FROM attendees WHERE id = ?", (aid,))[0]["status"] == "REGISTERED"
    found = client.get(f"/api/events/{eid}/search?q=mari").get_json()["results"]
    assert [f["name"] for f in found] == ["Maria Clara"]
    manual = api(client, "POST", f"/api/events/{eid}/checkin", {"attendee_id": aid}, page=page).get_json()
    assert manual["result"] == "CHECKED_IN"
    walk = api(client, "POST", f"/api/events/{eid}/walkin", {"full_name": "Walk In", "email": "walk@example.com",
                                                          "organization": "", "phone": "", "consent": True}, page=page).get_json()
    assert walk["result"] == "CHECKED_IN"
    w = rows(app, "SELECT source, status FROM attendees WHERE email = 'walk@example.com'")[0]
    assert w == {"source": "walk-in", "status": "CHECKED_IN"}
    assert api(client, "POST", f"/api/events/{eid}/scan", {"code": "ASTRA1.forged-token-value"}, page=page).get_json()["result"] == "INVALID"


def test_cancelled_registration_frees_seat_and_rejects_scan(client, app):
    login(client)
    eid = create_event(client, capacity="1")
    slug = event_slug(app, eid)
    token = token_from(register(client, slug))
    aid = rows(app, "SELECT id FROM attendees")[0]["id"]
    client.post(f"/admin/events/{eid}/attendees/{aid}/cancel", data={"csrf_token": csrf(client, "/admin")})
    assert api(client, "POST", f"/api/events/{eid}/scan", {"code": "ASTRA1." + token}).get_json()["result"] == "CANCELLED"
    assert register(app.test_client(), slug, email="next@example.com").status_code == 303


# ---------- organizer tools ----------
def test_csv_export_is_formula_safe_and_counts_match(client, app):
    login(client)
    eid = create_event(client)
    slug = event_slug(app, eid)
    register(client, slug, full_name="=HYPERLINK(\"http://x\")", organization="+SUM(A1)", email="f@example.com")
    register(app.test_client(), slug, email="g@example.com", organization="@cmd")
    csv_text = client.get(f"/admin/events/{eid}/attendees.csv").get_data(as_text=True)
    assert "'=HYPERLINK" in csv_text and "'+SUM" in csv_text and "'@cmd" in csv_text
    assert len(csv_text.strip().splitlines()) - 1 == 2
    s = client.get(f"/api/events/{eid}/summary").get_json()["stats"]
    assert s["total"] == 2


def test_announcement_queues_one_email_per_active_registrant(client, app):
    login(client)
    eid = create_event(client)
    slug = event_slug(app, eid)
    for i in range(3):
        register(app.test_client(), slug, email=f"a{i}@example.com")
    r = client.post(f"/admin/events/{eid}/announce", data={"subject": "Venue moved", "message": "Now at Room 2.",
                                                          "csrf_token": csrf(client, "/admin")})
    assert r.status_code == 303
    assert len([x for x in rows(app, "SELECT kind FROM email_log") if x["kind"] == "announcement"]) == 3


def test_rescheduling_can_notify_registrants(client, app):
    login(client)
    eid = create_event(client)
    register(client, event_slug(app, eid))
    data = {"title": "Dev Seminar 2026", "slug": event_slug(app, eid), "description": "", "starts_at": future(12, 13),
            "ends_at": future(12, 17), "venue": "New Hall", "map_url": "", "capacity": "", "reg_opens_at": "",
            "reg_closes_at": "", "contact_email": "", "status": "published", "extra_fields": "", "staff_pin": "",
            "notify": "1", "csrf_token": csrf(client, "/admin")}
    assert client.post(f"/admin/events/{eid}/edit", data=data).status_code == 303
    assert [x["kind"] for x in rows(app, "SELECT kind FROM email_log")].count("change") == 1


# ---------- security ----------
def test_xss_is_escaped_everywhere(client, app):
    login(client)
    evil = '"><img src=x onerror=alert(1)><script>alert(2)</script>'
    eid = create_event(client, title="Safe " + evil[:40], description=evil)
    slug = event_slug(app, eid)
    token = token_from(register(client, slug, full_name="Evil " + evil[:60], organization=evil[:100], email="x@example.com"))
    for path in (f"/e/{slug}", f"/t/{token}", f"/admin/events/{eid}", f"/admin/events/{eid}/attendees"):
        html = client.get(path).get_data(as_text=True)
        assert "<script>alert(2)" not in html and "<img src=x onerror" not in html, path


def test_health_endpoint(client):
    r = client.get("/healthz")
    assert r.status_code == 200 and r.get_json()["db"] == "ok"


def test_old_pass_links_redirect(client, app):
    login(client)
    token = token_from(register(client, event_slug(app, create_event(client))))
    assert client.get(f"/pass/{token}").status_code in (301, 308)


def test_walkin_ticket_is_emailed_immediately(client, app, smtp_sink):
    login(client)
    eid = create_event(client)
    page = f"/admin/events/{eid}/scan"
    api(client, "POST", f"/api/events/{eid}/walkin", {"full_name": "Walk In", "email": "walk@example.com",
                                                   "organization": "", "phone": "", "consent": True}, page=page)
    assert len(smtp_sink.messages) == 1
    assert rows(app, "SELECT status FROM email_log")[0]["status"] == "sent"


def test_wrong_pin_keeps_the_staff_name(client, app):
    login(client)
    slug = event_slug(app, create_event(client, staff_pin="482913"))
    _, r = staff_login(app, slug, pin="000000", name="Gate B Marco")
    assert r.status_code == 401 and 'value="Gate B Marco"' in r.get_data(as_text=True)
