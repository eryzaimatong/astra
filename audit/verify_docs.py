"""Cross-check docs/*.md against the code: routes, file paths, environment variables and interface labels."""
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from astra import create_app  # noqa: E402

docs = {p.name: p.read_text(encoding="utf-8") for p in (ROOT / "docs").glob("*.md")}
text = "\n".join(docs.values())
problems = []

# ---- routes ----
app = create_app({"TESTING": True, "INSTANCE_PATH": tempfile.mkdtemp(), "SECRET_KEY": "x", "ADMIN_EMAIL": "a@b.c",
                  "ADMIN_PASSWORD": "p" * 14, "MAIL_ASYNC": False})
rules = [re.sub(r"<[^>]+>", "<>", r.rule) for r in app.url_map.iter_rules()]
rule_set = set(rules)
route_refs = set(re.findall(r"`((?:GET |POST )?/[A-Za-z0-9_/<>.\- ]*)`", text))
checked = 0
for ref in sorted(route_refs):
    path = re.sub(r"^(GET|POST) ", "", ref).strip()
    norm = re.sub(r"<[^>]+>", "<>", path).split("?")[0].rstrip("/") or "/"
    norm = norm.replace("/<>/", "/<>/")
    candidates = {norm, norm.replace("<link name>", "<>")}
    ok = any(c in rule_set for c in candidates) or any(r.startswith(norm.rstrip("/")) for r in rule_set) or norm in ("/",)
    # suffix forms such as "/qr.png" or "/<aid>" are written relative to a parent route
    if not ok and (norm.startswith("/<>") or norm.count("/") <= 1 and norm.rsplit("/", 1)[-1] in {r.rsplit("/", 1)[-1] for r in rule_set}):
        ok = True
    checked += 1
    if not ok:
        problems.append(f"route not found in url_map: {ref}")

# ---- file paths ----
for ref in sorted(set(re.findall(r"`((?:astra|tests|docs|audit|api|static|templates)/[A-Za-z0-9_./\-]+)`", text))):
    candidates = [ROOT / ref, ROOT / "astra" / ref, ROOT / "astra" / "templates" / ref, ROOT / "astra" / "static" / ref]
    if not any(c.exists() for c in candidates) and not ref.endswith("/"):
        problems.append(f"file path not found: {ref}")
for ref in ("requirements.txt", "requirements-dev.txt", ".env.example", "vercel.json", "run.py", "ASTRA_READINESS_REPORT.md"):
    if ref in text and not (ROOT / ref).exists():
        problems.append(f"file missing: {ref}")

# ---- environment variables ----
code = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "astra").glob("*.py")) + (ROOT / ".env.example").read_text(encoding="utf-8")
for var in sorted(set(re.findall(r"`([A-Z][A-Z0-9_]{3,})`", text))):
    if var in {"GET", "POST", "CSRF", "UTC", "PNG", "JSON", "HTTPS", "PIN", "TODO", "FIXME", "XXX", "HACK"}:
        continue
    if var.startswith(("ASTRA_",)) and var != "ASTRA_INSTANCE":
        continue
    if var not in code and var not in ("TEST_DATABASE_URL", "TEST_DATABASE_IS_SCRATCH", "CHROME", "FLASK_DEBUG", "SCHEMA_VERSION"):
        problems.append(f"environment variable not in code: {var}")

# ---- interface labels used in the guide ----
labels = [
    "Create event", "Publish", "Start check-in", "Edit event", "Email everyone", "Attendees", "Check-in", "Overview",
    "Email delivery", "Team", "Account", "Sign out", "Copy", "Create PIN", "New PIN", "Export CSV", "Resend ticket",
    "Mark ticket invalid", "Restore ticket", "Cancel registration", "Save details", "Save changes", "Send queued now",
    "Add an organizer", "Reset password or remove", "Register and get my ticket", "Find my ticket", "Send my ticket",
    "Email my ticket again", "Save ticket image", "Add to calendar", "Print", "Organizer sign-in", "Open the scanner",
    "Start camera", "Scan a photo", "Find by name", "Walk-in", "Check in", "Register and check in", "Undo this check-in",
    "Sound on", "Back to event", "Register now", "The basics", "Door and status", "Extra questions", "Link name",
    "Door PIN for staff", "Registration link", "Door staff link", "Not here yet", "No-shows", "Sent in last 24 h",
    "Privacy notice (Data Privacy Act of 2012)", "Your ticket goes to", "Event full", "This event was cancelled",
    "This event has ended", "Registration is closed", "Saved, not verified", "Already checked in", "Ticket revoked",
    "Registration cancelled", "Wrong event", "Not a valid ticket", "Registration open", "Opens soon", "Change password",
]
ui = "\n".join(p.read_text(encoding="utf-8") for p in list((ROOT / "astra" / "templates").rglob("*.html")) + list((ROOT / "astra" / "static" / "js").glob("*.js")) + [ROOT / "astra" / "api.py"])
for lab in labels:
    if lab not in ui:
        problems.append(f"interface label not found in templates/js: {lab!r}")

print(f"routes checked: {checked}, labels checked: {len(labels)}")
print("PROBLEMS:" if problems else "No problems found.")
for p in problems:
    print(" -", p)
sys.exit(1 if problems else 0)
