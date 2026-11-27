"""Dress rehearsal against a deployed ASTRA: two events, 30 scripted participants, door drill, CSV, counts.

Usage: python -I audit/rehearsal.py BASE ORG_EMAIL ORG_PASSWORD TAG
Prints every step's outcome; ends with dashboard / CSV counts per event (compare with SQL separately).
"""
import csv, io, json, re, sys, http.cookiejar, urllib.request, urllib.parse

BASE, ORG, PW, TAG = sys.argv[1:5]
PIN_A, PIN_B = "730194", "618205"
results = []


class NR(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None


def opener():
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()), NR)


def call(op, path, data=None, json_body=None, headers=None):
    hdrs = dict(headers or {})
    body = None
    if json_body is not None:
        body = json.dumps(json_body).encode(); hdrs["Content-Type"] = "application/json"
    elif data is not None:
        body = urllib.parse.urlencode(data).encode()
    for attempt in range(3):  # this test machine's network drops connections; retry like a phone would
        try:
            r = op.open(urllib.request.Request(BASE + path, body, hdrs), timeout=60)
            return r.status, r.read().decode(errors="replace"), r.headers.get("Location")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode(errors="replace"), e.headers.get("Location")
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            if attempt == 2:
                raise


csrf = lambda html: re.search(r'(?:name="csrf_token" value|data-csrf)="([^"]+)"', html).group(1)


def check(label, ok, detail=""):
    results.append((label, ok, detail))
    print(("PASS " if ok else "FAIL ") + label + (f"  [{detail}]" if detail else ""), flush=True)


# ---------- organizer sets up two events ----------
org = opener()
_, h, _ = call(org, "/admin/login")
c, _, _ = call(org, "/admin/login", {"email": ORG, "password": PW, "csrf_token": csrf(h)})
check("organizer signs in", c == 303, c)


def make_event(title, cap, pin):
    _, h, _ = call(org, "/admin/events/new")
    c, body, loc = call(org, "/admin/events/new", {
        "csrf_token": csrf(h), "title": title, "slug": "", "description": "Rehearsal event", "starts_at": "2026-12-19T09:00",
        "ends_at": "2026-12-19T12:00", "venue": "Rehearsal Hall", "map_url": "", "capacity": str(cap), "reg_opens_at": "",
        "reg_closes_at": "", "contact_email": "org@astra.test", "status": "published", "extra_fields": "", "staff_pin": pin})
    eid = int(loc.rstrip("/").split("/")[-1])
    _, d, _ = call(org, f"/admin/events/{eid}")
    return eid, re.search(r'/e/([a-z0-9-]+)"', d).group(1)


A, slugA = make_event(f"Rehearsal A {TAG}", 12, PIN_A)
B, slugB = make_event(f"Rehearsal B {TAG}", 50, PIN_B)
check("two events created", A and B, f"A={A}/{slugA} B={B}/{slugB}")

tokens = {}


def register(slug, i, email=None, name=None, confirm=False, op=None):
    op = op or opener()
    _, h, _ = call(op, f"/e/{slug}")
    fid = re.search(r'name="form_id" value="([^"]+)"', h)
    if not fid and "Event full" in h:
        # no form is shown; a stale tab or script posting anyway must still be refused
        c, body, _ = call(op, f"/e/{slug}", {"csrf_token": csrf(h), "full_name": "Late Person", "organization": "X",
                                             "email": f"attendee+{TAG}late{i}@gmail.com", "phone": "09170000000", "consent": "1"})
        return c, h + body, None
    form = {"csrf_token": csrf(h), "form_id": fid.group(1),
            "full_name": name or f"Rehearsal Person {i}", "email": email or f"attendee+{TAG}r{i}@gmail.com",
            "organization": ["UP Diliman", "Ateneo", "DLSU", "Independent"][i % 4], "phone": f"0917 555 {i:04d}", "consent": "1"}
    if confirm:
        form["email_confirmed"] = "1"
    c, body, loc = call(op, f"/e/{slug}", form)
    tok = re.search(r"/t/([A-Za-z0-9_-]+)", loc or "")
    return c, body, tok.group(1) if tok else None


# A: 11 normal registrations (capacity 12)
for i in range(1, 12):
    c, _, t = register(slugA, i)
    tokens[("A", i)] = t
check("A: 11 registrations accepted", all(tokens[("A", i)] for i in range(1, 12)))

# typo email: first blocked with a suggestion, then confirmed by the person
c, body, t = register(slugA, 12, email=f"attendee+{TAG}typo@gmial.com")
check("A: typo email gets 'Did you mean' (422)", c == 422 and "gmail.com" in body, c)
c, body, t = register(slugA, 12, email=f"attendee+{TAG}typo@gmial.com", confirm=True)
tokens[("A", 12)] = t
check("A: typo email kept after person confirms (seat 12/12)", c == 303 and t, c)

# sold out
c, body, _ = register(slugA, 13)
check("A: 13th person sees 'Event full' (409)", c == 409 and "Event full" in body, c)

# duplicate from a different device
c, body, _ = register(slugA, 3)
check("A: duplicate email blocked with resend path (409)", c == 409 and "find-ticket" in body, c)

# cancel one registration -> seat frees -> waiting person gets in
att = json.loads(call(org, f"/api/events/{A}/search?q={TAG}r5")[1])["results"][0]
_, d, _ = call(org, f"/admin/events/{A}")
c, _, _ = call(org, f"/admin/events/{A}/attendees/{att['id']}/cancel", {"csrf_token": csrf(d)})
check("A: organizer cancels person 5", c == 303, c)
c, _, t = register(slugA, 13)
tokens[("A", 13)] = t
check("A: freed seat goes to person 13", c == 303 and t, c)

# B: cross-event registrants (people 1-3 of A also register for B) + 12 new people
for i in (1, 2, 3):
    c, _, t = register(slugB, i)
    tokens[("B", i)] = t
check("B: same emails as A register fine (cross-event)", all(tokens[("B", i)] for i in (1, 2, 3)))
for i in range(20, 32):
    c, _, t = register(slugB, i)
    tokens[("B", i)] = t
check("B: 12 more registrations", all(tokens[("B", i)] for i in range(20, 32)))

# ---------- door drill at event A with staff PIN ----------
door = opener()
_, h, _ = call(door, f"/e/{slugA}/staff")
c, _, _ = call(door, f"/e/{slugA}/staff", {"pin": PIN_A, "staff_name": "Gate 1", "csrf_token": csrf(h)})
check("staff signs in to A with PIN", c == 303, c)
_, page, _ = call(door, f"/e/{slugA}/door")
H = {"X-CSRF-Token": csrf(page)}
scan = lambda code: json.loads(call(door, f"/api/events/{A}/scan", json_body={"code": code}, headers=H)[1])
for i in (1, 2, 3, 4, 6, 7, 8, 9):
    r = scan("ASTRA1." + tokens[("A", i)])
    check(f"door A: person {i} checked in", r["result"] == "CHECKED_IN", r["result"])
r = scan("ASTRA1." + tokens[("A", 2)])
check("door A: second scan says already checked in", r["result"] == "DUPLICATE" and "Checked in at" in r["message"], r["message"])
r = scan("ASTRA1.forged" + "x" * 20)
check("door A: forged code rejected", r["result"] == "INVALID", r["result"])
r = scan("ASTRA1." + tokens[("B", 20)])
check("door A: event B ticket rejected as wrong event", r["result"] == "WRONG_EVENT", r["message"])
r = scan("ASTRA1." + tokens[("A", 5)])
check("door A: cancelled registration rejected", r["result"] == "CANCELLED", r["result"])
c, _, _ = call(door, f"/api/events/{B}/scan", json_body={"code": "ASTRA1." + tokens[("B", 20)]}, headers=H)
check("staff of A cannot scan for B", c == 404, c)
r = json.loads(call(door, f"/api/events/{A}/undo", json_body={"attendee_id": scan("ASTRA1." + tokens[("A", 9)])["attendee"]["id"]}, headers=H)[1])
check("door A: mistaken check-in of person 9 undone", r["ok"], r["message"])
r = json.loads(call(door, f"/api/events/{A}/walkin", json_body={"full_name": "Walk In Rehearsal", "email": f"attendee+{TAG}walk@gmail.com",
                                                             "organization": "", "phone": "", "consent": True}, headers=H)[1])
check("door A: walk-in registered and checked in", r["result"] == "CHECKED_IN", r["result"])
found = json.loads(call(door, f"/api/events/{A}/search?q=Person%2010")[1])["results"]
r = json.loads(call(door, f"/api/events/{A}/checkin", json_body={"attendee_id": found[0]["id"]}, headers=H)[1])
check("door A: person 10 checked in by name search", r["result"] == "CHECKED_IN", r["result"])

# ---------- counts: dashboard vs CSV ----------
for label, eid in (("A", A), ("B", B)):
    s = json.loads(call(org, f"/api/events/{eid}/summary")[1])["stats"]
    _, csv_text, _ = call(org, f"/admin/events/{eid}/attendees.csv")
    rows = list(csv.DictReader(io.StringIO(csv_text.lstrip("﻿"))))
    by = {}
    for r in rows:
        by[r["status"]] = by.get(r["status"], 0) + 1
    print(f"COUNTS {label} event_id={eid} dashboard={s} csv_rows={len(rows)} csv_by_status={by}")
    check(f"{label}: dashboard and CSV agree",
          s["checked_in"] == by.get("CHECKED_IN", 0) and s["pending"] == by.get("REGISTERED", 0)
          and s["cancelled"] == by.get("CANCELLED", 0) and len(rows) == s["total"] + s["cancelled"] + s["invalid"])

print(f"\n{sum(bool(ok) for _, ok, _ in results)}/{len(results)} checks passed")
