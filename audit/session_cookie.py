"""Sign in (organizer or door staff) against a running ASTRA and print the session cookie for Lighthouse."""
import re, sys, http.cookiejar, urllib.request, urllib.parse
base, kind, a, b = sys.argv[1:5]
jar = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
path = "/admin/login" if kind == "org" else f"/e/{a}/staff"
tok = re.search(r'name="csrf_token" value="([^"]+)"', op.open(base + path).read().decode()).group(1)
data = {"email": a, "password": b} if kind == "org" else {"pin": b, "staff_name": "Lighthouse"}
data["csrf_token"] = tok
op.open(urllib.request.Request(base + path, urllib.parse.urlencode(data).encode()))
print("; ".join(f"{c.name}={c.value}" for c in jar))
