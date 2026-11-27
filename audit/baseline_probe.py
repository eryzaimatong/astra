"""Baseline probe of ASTRA as deployed (pre-fix). Prints evidence lines used in the readiness report."""
import re, tempfile, time
from astra import create_app, db as dbm

tmp = tempfile.mkdtemp()
app = create_app({"TESTING": True, "INSTANCE_PATH": tmp, "SECRET_KEY": "x", "MAIL_ASYNC": False,
                  "SMTP_HOST": None, "ADMIN_PASSWORD": "pw", "ADMIN_USERNAME": "admin"})
c = app.test_client()

def tok(path="/"):
    return re.search(r'name="csrf_token" value="([^"]+)"', c.get(path).get_data(as_text=True)).group(1)

def reg(**kw):
    d = {"full_name": "Juan dela Cruz", "email": "juan@example.com", "organization": "UP", "phone": "09171234567", **kw}
    d["csrf_token"] = tok()
    r = c.post("/", data=d)
    body = r.get_data(as_text=True)
    err = re.findall(r'class="field-msg">([^<]+)<', body)
    return r.status_code, [e.strip() for e in err if e.strip() and "We send" not in e and "Write" not in e and "Include" not in e]

print("== Stage 1 form ==")
for i, ph in enumerate(["09171234567", "+639171234567", "0917 123 4567", "0917-123-4567", "12345", "+1 (555) 000-0000 ext"]):
    print("phone", repr(ph), reg(email=f"p{i}@example.com", phone=ph))
conn = dbm.connect(app.config["DATABASE"])
print("stored phones:", [r["phone"] for r in conn.execute("SELECT phone FROM attendees ORDER BY id")])
print("typo domain gmial.com accepted:", reg(email="juan@gmial.com"))
for i, nm in enumerate(["José Ñuñez Jr.", "Madonna", "Seán O'Brien-Smith III", "  Spaced  Name  ", "Name 😀 Emoji", "A" * 121]):
    print("name", repr(nm[:30]), reg(email=f"n{i}@example.com", full_name=nm))
print("stored names:", [r["full_name"] for r in conn.execute("SELECT full_name FROM attendees WHERE email LIKE 'n%'")])
body = c.get("/").get_data(as_text=True)
print("privacy notice / consent checkbox present:", ("consent" in body.lower()), ("privacy" in body.lower()))
print("consent column in schema:", "consent" in dbm.SCHEMA.lower())
print("server rejects missing CSRF/empty:", c.post("/", data={}).status_code)
print("server rejects oversized (MAX_CONTENT_LENGTH 64KB):", c.post("/", data={"full_name": "x" * 70000}).status_code)
print("== duplicates / multi-event ==")
print("same email twice:", reg(email="dup@example.com"), reg(email="DUP@example.com"))
print("events table exists:", "CREATE TABLE IF NOT EXISTS events" in dbm.SCHEMA)
print("email column globally UNIQUE (blocks same person at a 2nd event):", "email         TEXT NOT NULL UNIQUE" in dbm.SCHEMA)
print("== rate limiting ==")
t = time.time(); codes = [reg(email=f"burst{i}@example.com")[0] for i in range(60)]
print("60 rapid registrations from one client:", {k: codes.count(k) for k in set(codes)}, f"{time.time()-t:.1f}s (no limiter)")
print("== routes ==")
print(sorted(str(r) for r in app.url_map.iter_rules() if "static" not in str(r)))
