"""Capture the screenshots used in the README and the documentation.

Usage (from the repository root):
    python -m pip install -r requirements-dev.txt
    python docs/capture_screenshots.py

The script starts a throwaway ASTRA instance in a temporary directory, fills it with fictional data,
drives it with Playwright (using the installed Google Chrome, so no browser download is needed) and
writes PNG files to docs/images/. Nothing here touches a real database.
"""
import os
import random
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "docs" / "images"
PORT = 5055
BASE = f"http://127.0.0.1:{PORT}"
ADMIN_EMAIL, ADMIN_PASSWORD, DOOR_PIN = "organizer@example.org", "demo-password-2026", "482913"
PHT = timezone(timedelta(hours=8))

FIRST = ["Maria", "Jose", "Angela", "Miguel", "Patricia", "Carlo", "Bianca", "Rafael", "Camille", "Gabriel", "Isabel", "Marco",
         "Nicole", "Paolo", "Andrea", "Luis", "Katrina", "Daniel", "Sofia", "Enrico", "Hannah", "Rico", "Trisha", "Jerome",
         "Lorraine", "Anton", "Divina", "Ramon", "Jasmine", "Felix", "Corazon", "Benedict", "Alyssa", "Emil", "Roxanne", "Vince"]
LAST = ["Santos", "Reyes", "Cruz", "Bautista", "Ocampo", "Garcia", "Mendoza", "Torres", "Flores", "Villanueva", "Ramos", "Aquino",
        "Castillo", "Dela Cruz", "Navarro", "Salazar", "Fernandez", "Domingo", "Soriano", "Pascual", "Lim", "Tan", "Gonzales", "Rivera"]
GROUPS = ["University of the Philippines Diliman", "Ateneo de Manila University", "De La Salle University", "University of Santo Tomas",
          "Polytechnic University of the Philippines", "Mapua University", "Independent", "Technological Institute of the Philippines"]


class _Sink(socketserver.StreamRequestHandler):
    """Accepts and discards outgoing mail so tickets show as emailed."""

    def handle(self):
        w = lambda s: self.wfile.write((s + "\r\n").encode())
        w("220 sink")
        data = False
        for line in iter(self.rfile.readline, b""):
            if data:
                if line in (b".\r\n", b".\n"):
                    data = False
                    w("250 ok")
                continue
            cmd = line.decode(errors="replace").strip().upper()
            if cmd.startswith("DATA"):
                w("354 go"); data = True
            elif cmd.startswith("QUIT"):
                w("221 bye"); return
            else:
                w("250 ok")


def seed(instance):
    """Create two events and a realistic crowd. Returns (primary_slug, other_slug, tokens)."""
    from astra import auth, create_app, events as evs, mailq, registry
    from astra import db as dbm
    from astra.tickets import qr_png
    from astra.timefmt import PHT as TZ  # noqa: F401

    app = create_app({"TESTING": True, "INSTANCE_PATH": instance, "SECRET_KEY": "demo-secret", "ADMIN_EMAIL": ADMIN_EMAIL,
                      "ADMIN_PASSWORD": ADMIN_PASSWORD, "BASE_URL": BASE, "MAIL_ASYNC": False, "SMTP_HOST": None})
    conn = dbm.connect(app.config["DATABASE"])
    owner = conn.one("SELECT id FROM organizers WHERE is_owner = 1")["id"]
    day = (datetime.now(PHT) + timedelta(days=14)).replace(hour=9, minute=0, second=0, microsecond=0)

    def make_event(title, slug, desc, start, end, venue, cap, extra="", pin=None):
        form = {"title": title, "slug": slug, "description": desc, "starts_at": start.strftime("%Y-%m-%dT%H:%M"),
                "ends_at": end.strftime("%Y-%m-%dT%H:%M"), "venue": venue, "map_url": "https://maps.example.org/venue",
                "capacity": str(cap), "reg_opens_at": "", "reg_closes_at": "", "contact_email": "events@example.org",
                "status": "published", "extra_fields": extra, "staff_pin": pin or ""}
        v, errors = evs.read_form(form, conn)
        assert not errors, errors
        eid = evs.save(conn, owner, v)
        return conn.one("SELECT * FROM events WHERE id = ?", (eid,))

    ev = make_event("Developer Seminar 2026", "developer-seminar-2026",
                    "A one-day seminar on building reliable web applications, with talks, a hands-on workshop and an open forum.\n"
                    "Bring a laptop. Lunch and refreshments are provided.",
                    day, day + timedelta(hours=8), "Auditorium B, Engineering Building, University of the Philippines Diliman, Quezon City",
                    60, "Year level*: 1st | 2nd | 3rd | 4th | Graduate\nDietary requirements", DOOR_PIN)
    other = make_event("Data Science Workshop", "data-science-workshop", "A half-day practical workshop on data analysis.",
                       day + timedelta(days=7), day + timedelta(days=7, hours=4), "Computer Laboratory 3, Ateneo de Manila University", 30)

    rng = random.Random(11)
    names = [f"{f} {l}" for f in FIRST for l in rng.sample(LAST, 1)]
    rng.shuffle(names)
    people = []
    for i, name in enumerate(names[:34]):
        email = name.lower().replace(" ", ".") + f"{i}@example.org"
        row = registry.register(conn, ev, {"full_name": name, "email": email, "organization": GROUPS[i % len(GROUPS)],
                                           "phone": f"+63917{rng.randint(1000000, 9999999)}", "consent": True,
                                           "extra": {"Year level": rng.choice(["1st", "2nd", "3rd", "4th", "Graduate"]), "Dietary requirements": ""}})
        people.append(row)
    guest = registry.register(conn, other, {"full_name": "Liza Manalo", "email": "liza.manalo@example.org", "organization": "Independent",
                                            "phone": "+639175550100", "consent": True, "extra": {}})

    # arrivals: 22 people checked in over a morning, two gates
    arrived = people[:22]
    t0 = day.replace(hour=7, minute=40)
    for n, p in enumerate(arrived):
        when = (t0 + timedelta(minutes=int(n ** 1.35 * 2.4))).astimezone(timezone.utc).isoformat(timespec="seconds")
        who = "Gate A" if n % 3 else "Gate B"
        conn.execute("UPDATE attendees SET status='CHECKED_IN', checked_in_at=?, checked_in_by=? WHERE id=?", (when, who, p["id"]))
        conn.execute("INSERT INTO checkins(event_id, attendee_id, result, scanned_at, operator) VALUES (?,?,?,?,?)", (ev["id"], p["id"], "CHECKED_IN", when, who))
    registry.set_status(conn, ev["id"], people[30]["id"], "INVALID", ADMIN_EMAIL)
    registry.set_status(conn, ev["id"], people[31]["id"], "CANCELLED", ADMIN_EMAIL)
    conn.execute("UPDATE email_log SET status='sent', attempts=1, sent_at=created_at, last_error=NULL")
    conn.execute("UPDATE attendees SET email_status='sent'")
    conn.execute("UPDATE events SET staff_pin_hash = ? WHERE id = ?", (auth.hash_password(DOOR_PIN), ev["id"]))
    tokens = {"fresh": people[25]["token"], "other": guest["token"], "arrived": people[3]["token"], "first_id": people[3]["id"]}
    # QR images for the door demonstration
    for key in ("fresh", "other", "arrived"):
        (Path(instance) / f"{key}.png").write_bytes(qr_png(tokens[key]))
    import qrcode
    qrcode.make("ASTRA1.this-code-was-never-issued-000000").save(Path(instance) / "forged.png")
    conn.close()
    return ev["slug"], other["slug"], tokens, ev["id"]


def wait_for_server():
    for _ in range(60):
        try:
            urllib.request.urlopen(f"{BASE}/healthz", timeout=2)
            return
        except Exception:
            time.sleep(0.5)
    sys.exit("server did not start")


def main():
    from playwright.sync_api import sync_playwright

    OUT.mkdir(parents=True, exist_ok=True)
    sink = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _Sink)
    sink.daemon_threads = True
    threading.Thread(target=sink.serve_forever, daemon=True).start()
    instance = tempfile.mkdtemp(prefix="astra-demo-")
    slug, other_slug, tok, eid = seed(instance)

    env = dict(os.environ, ASTRA_INSTANCE=instance, ADMIN_EMAIL=ADMIN_EMAIL, ADMIN_PASSWORD=ADMIN_PASSWORD, SECRET_KEY="demo-secret",
               BASE_URL=BASE, SMTP_HOST="127.0.0.1", SMTP_PORT=str(sink.server_address[1]), SMTP_SECURITY="none",
               MAIL_FROM="tickets@example.org", PORT=str(PORT), HOST="127.0.0.1")
    env.pop("DATABASE_URL", None)
    server = subprocess.Popen([sys.executable, str(ROOT / "run.py")], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_for_server()
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome")
            desktop = dict(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
            phone = dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)

            def shot(page, name, full=False, settle=0.8):
                page.wait_for_timeout(int(settle * 1000))
                page.screenshot(path=str(OUT / f"{name}.png"), full_page=full)
                print("  ", name)

            # ---------- public side ----------
            ctx = browser.new_context(**desktop)
            page = ctx.new_page()
            page.goto(BASE + "/")
            shot(page, "home")
            page.goto(f"{BASE}/e/{slug}")
            shot(page, "event-page", settle=3.2)
            # validation: typo hint
            page.get_by_label("Full name").fill("Maria Santos")
            page.get_by_label("Email address").fill("maria.santos@gmial.com")
            page.get_by_label("School, company or group").click()
            page.wait_for_timeout(400)
            page.locator("#register-form").screenshot(path=str(OUT / "registration-form-typo-hint.png"))
            print("   registration-form-typo-hint")
            # complete a real registration
            page.get_by_label("Email address").fill("maria.santos@example.org")
            page.get_by_label("School, company or group").fill("University of the Philippines Diliman")
            page.get_by_label("Mobile number").fill("0917 123 4567")
            page.get_by_label("Year level").select_option("3rd")
            page.get_by_label("I agree to the privacy notice below.").check()
            page.get_by_role("button", name="Register and get my ticket").click()
            page.wait_for_url("**/t/**")
            page.wait_for_selector("#mail-line:has-text('was emailed')", timeout=20000)
            shot(page, "ticket", full=True, settle=3.5)
            ctx.close()

            mctx = browser.new_context(**phone)
            m = mctx.new_page()
            m.goto(f"{BASE}/e/{slug}")
            shot(m, "event-page-mobile", settle=3.0)
            m.goto(f"{BASE}/e/{slug}/find-ticket")
            shot(m, "find-ticket-mobile")
            mctx.close()

            # ---------- organizer ----------
            ctx = browser.new_context(**desktop)
            page = ctx.new_page()
            page.goto(BASE + "/admin/login")
            shot(page, "organizer-sign-in", settle=2.5)
            page.get_by_label("Email or username").fill(ADMIN_EMAIL)
            page.get_by_label("Password").fill(ADMIN_PASSWORD)
            page.get_by_role("button", name="Sign in").click()
            page.wait_for_url("**/admin")
            shot(page, "organizer-events")
            page.goto(f"{BASE}/admin/events/{eid}")
            page.wait_for_selector("#admin-sky svg")
            page.wait_for_selector("#timeline svg")
            shot(page, "dashboard", full=True, settle=2.0)
            page.goto(f"{BASE}/admin/events/{eid}/attendees")
            shot(page, "attendees")
            page.goto(f"{BASE}/admin/events/{eid}/attendees/{tok['first_id']}")
            shot(page, "attendee-record", full=True)
            page.goto(f"{BASE}/admin/events/{eid}/edit")
            shot(page, "event-form", full=True)
            page.goto(f"{BASE}/admin/events/{eid}/announce")
            shot(page, "email-everyone")
            page.goto(f"{BASE}/admin/email")
            shot(page, "email-delivery")
            page.goto(f"{BASE}/admin/team")
            shot(page, "team")
            ctx.close()

            # ---------- door ----------
            ctx = browser.new_context(**desktop)
            page = ctx.new_page()
            page.goto(f"{BASE}/e/{slug}/staff")
            shot(page, "door-sign-in")
            page.get_by_label("Door PIN").fill(DOOR_PIN)
            page.get_by_label("Your name or station").fill("Gate A")
            page.get_by_role("button", name="Open the scanner").click()
            page.wait_for_url("**/door")
            shot(page, "door-idle", settle=1.0)

            def scan(png):
                page.set_input_files("#file-scan", str(Path(instance) / png))
                page.wait_for_selector("#result:not(.verdict-idle)", timeout=15000)
                page.wait_for_timeout(500)

            scan("fresh.png")
            shot(page, "door-checked-in", settle=0.3)
            page.wait_for_timeout(3300)
            scan("fresh.png")
            page.locator("#result").screenshot(path=str(OUT / "door-already-checked-in.png"))
            print("   door-already-checked-in")
            page.wait_for_timeout(3300)
            scan("forged.png")
            page.locator("#result").screenshot(path=str(OUT / "door-not-a-valid-ticket.png"))
            print("   door-not-a-valid-ticket")
            page.wait_for_timeout(3300)
            scan("other.png")
            page.locator("#result").screenshot(path=str(OUT / "door-wrong-event.png"))
            print("   door-wrong-event")
            page.locator("#find-q").fill("Santos")
            page.wait_for_timeout(1200)
            shot(page, "door-find-by-name", full=True, settle=0.3)
            ctx.close()

            mctx = browser.new_context(**phone)
            m = mctx.new_page()
            m.goto(f"{BASE}/e/{slug}/staff")
            m.get_by_label("Door PIN").fill(DOOR_PIN)
            m.get_by_label("Your name or station").fill("Gate B")
            m.get_by_role("button", name="Open the scanner").click()
            m.wait_for_url("**/door")
            m.set_input_files("#file-scan", str(Path(instance) / "arrived.png"))
            m.wait_for_selector("#result:not(.verdict-idle)", timeout=15000)
            shot(m, "door-mobile", settle=0.6)
            mctx.close()
            browser.close()
    finally:
        server.terminate()
        sink.shutdown()


if __name__ == "__main__":
    main()
