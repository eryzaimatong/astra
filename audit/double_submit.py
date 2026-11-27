"""Five taps on Submit while the first request is still in flight: same session, same form."""
import re, sys, threading, http.cookiejar, urllib.request, urllib.parse
BASE, SLUG = sys.argv[1], sys.argv[2]
jar = http.cookiejar.CookieJar()
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar), NoRedirect)
html = op.open(f"{BASE}/e/{SLUG}").read().decode()
form = {"csrf_token": re.search(r'name="csrf_token" value="([^"]+)"', html).group(1),
        "form_id": re.search(r'name="form_id" value="([^"]+)"', html).group(1),
        "full_name": "Double Tap", "email": "attendee+astra2@gmail.com", "organization": "Ateneo",
        "phone": "09181234567", "consent": "1", "x_1": "3rd"}
out = []
def tap():
    try:
        r = op.open(urllib.request.Request(f"{BASE}/e/{SLUG}", urllib.parse.urlencode(form).encode()))
        out.append((r.status, r.headers.get("Location")))
    except urllib.error.HTTPError as e:
        out.append((e.code, e.headers.get("Location")))
ts = [threading.Thread(target=tap) for _ in range(5)]
[t.start() for t in ts]; [t.join() for t in ts]
for o in out: print(o)
print("distinct ticket locations:", len({o[1] for o in out if o[1]}))
