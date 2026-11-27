"""'Viral post' drill: N participants (all from this machine's single IP, like carrier-grade NAT) open the
event page, register, open their ticket and trigger the email, C at a time. Reports latency percentiles."""
import json, re, statistics, sys, threading, time, http.cookiejar, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor

BASE, ORG_EMAIL, ORG_PW, N, C = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5])
PREFIX = sys.argv[6] if len(sys.argv) > 6 else "load"

class NR(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None

def opener():
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()), NR)

def call(op, url, data=None, headers=None):
    t = time.time()
    req = urllib.request.Request(url, urllib.parse.urlencode(data).encode() if isinstance(data, dict) else data, headers or {})
    try:
        r = op.open(req, timeout=60); code, body, loc = r.status, r.read(), r.headers.get("Location")
        st = r.headers.get("Server-Timing", "")
        if st.startswith("app;dur="):
            with lock:
                server_ms.setdefault(req.get_method() + " " + url.split("/")[3], []).append(float(st[8:]))
    except urllib.error.HTTPError as e:
        code, body, loc = e.code, e.read(), e.headers.get("Location")
        st = e.headers.get("Server-Timing", "")
        if st.startswith("app;dur="):
            with lock:
                server_ms.setdefault(req.get_method() + " " + url.split("/")[3], []).append(float(st[8:]))
    except (urllib.error.URLError, ConnectionError, TimeoutError) as e:  # client-side network failure
        code, body, loc = "neterr", b"", None
    return code, body.decode(errors="replace"), loc, (time.time() - t) * 1000

server_ms, lock = {}, threading.Lock()
csrf = lambda html: re.search(r'(?:name="csrf_token" value|data-csrf)="([^"]+)"', html).group(1)

# organizer creates the event
org = opener()
code, html, _, _ = call(org, BASE + "/admin/login")
call(org, BASE + "/admin/login", {"email": ORG_EMAIL, "password": ORG_PW, "csrf_token": csrf(html)})
_, html, _, _ = call(org, BASE + "/admin/events/new")
code, _, loc, _ = call(org, BASE + "/admin/events/new", {
    "csrf_token": csrf(html), "title": f"Viral Drill {PREFIX}", "slug": "", "description": "Load drill", "starts_at": "2026-12-20T09:00",
    "ends_at": "2026-12-20T17:00", "venue": "Drill Hall", "map_url": "", "capacity": str(N + 50), "reg_opens_at": "", "reg_closes_at": "",
    "contact_email": "", "status": "published", "extra_fields": "", "staff_pin": "482913"})
assert code == 303, code
eid = loc.rstrip("/").split("/")[-1]
_, dash, _, _ = call(org, f"{BASE}/admin/events/{eid}")
slug = re.search(r'/e/([a-z0-9-]+)"', dash).group(1)
print("event", eid, slug, flush=True)

timings = {"page": [], "register": [], "ticket": [], "send": []}
codes = {}

def user(i):
    op = opener()
    c1, h, _, t1 = call(op, f"{BASE}/e/{slug}")
    if c1 != 200:
        with lock:
            codes.setdefault("page", {}).setdefault(c1, 0); codes["page"][c1] += 1
        return
    form = {"csrf_token": csrf(h), "form_id": re.search(r'name="form_id" value="([^"]+)"', h).group(1),
            "full_name": f"Load Tester {i}", "email": f"attendee+{PREFIX}{i}@gmail.com", "organization": ["UP", "Ateneo", "DLSU", "UST"][i % 4],
            "phone": f"0917{i:07d}", "consent": "1"}
    c2, _, loc, t2 = call(op, f"{BASE}/e/{slug}", form)
    out = [("page", c1, t1), ("register", c2, t2)]
    if c2 == 303 and loc:
        c3, th, _, t3 = call(op, BASE + loc)
        out.append(("ticket", c3, t3))
        if c3 != 200:
            th = h
        tok = re.search(r"/t/([^?]+)", loc).group(1)
        c4, _, _, t4 = call(op, f"{BASE}/t/{tok}/send", b"", {"X-CSRF-Token": csrf(th)})
        out.append(("send", c4, t4))
    with lock:
        for k, c, t in out:
            timings[k].append(t); codes.setdefault(k, {}).setdefault(c, 0); codes[k][c] += 1

t0 = time.time()
with ThreadPoolExecutor(C) as ex:
    list(ex.map(user, range(N)))
wall = time.time() - t0
pct = lambda xs, p: sorted(xs)[min(len(xs) - 1, int(len(xs) * p))] if xs else None
print(f"users={N} concurrency={C} wall={wall:.1f}s")
for k, xs in timings.items():
    if xs:
        print(f"{k:9s} n={len(xs):4d} p50={pct(xs,.5):7.0f}ms p95={pct(xs,.95):7.0f}ms max={max(xs):7.0f}ms codes={codes.get(k)}")
for k, xs in sorted(server_ms.items()):
    if len(xs) > 5:
        print(f"server-side {k:12s} n={len(xs):4d} p50={pct(xs,.5):6.0f}ms p95={pct(xs,.95):6.0f}ms max={max(xs):6.0f}ms")
_, s, _, _ = call(org, f"{BASE}/api/events/{eid}/summary")
st = json.loads(s)
print("dashboard stats:", st["stats"], "mail:", st["mail"])
