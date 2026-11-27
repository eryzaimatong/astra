import re, sys, http.cookiejar, urllib.request, urllib.parse
BASE, SLUG, EMAIL, NAME = sys.argv[1:5]
class NR(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()), NR)
html = op.open(f"{BASE}/e/{SLUG}").read().decode()
form = {"csrf_token": re.search(r'name="csrf_token" value="([^"]+)"', html).group(1),
        "form_id": re.search(r'name="form_id" value="([^"]+)"', html).group(1),
        "full_name": NAME, "email": EMAIL, "organization": "Test Org", "phone": "09171112222", "consent": "1"}
for i in range(1, 9):
    form[f"x_{i}"] = "1st"
try:
    r = op.open(urllib.request.Request(f"{BASE}/e/{SLUG}", urllib.parse.urlencode(form).encode())); print(r.status, r.headers.get("Location"))
except urllib.error.HTTPError as e:
    print(e.code, e.headers.get("Location"))
