"""Events: creation/editing from the organizer form, public state, custom fields."""
import io
import json
import re
import secrets
import unicodedata
from datetime import timedelta

from . import db as dbm
from .timefmt import from_local_input, now_utc, parse_iso
from .validation import clean_text, normalize_email

SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,58}[a-z0-9])$")
STATUSES = ("draft", "published", "closed", "cancelled")
ACTIVE = ("REGISTERED", "CHECKED_IN")


def slugify(text):
    s = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:50].strip("-")
    return s or "event"


def unique_slug(conn, wanted, exclude_id=None):
    base, n, slug = wanted, 2, wanted
    while conn.one("SELECT id FROM events WHERE slug = ? AND id <> ?", (slug, exclude_id or 0)):
        slug = f"{base}-{n}"
        n += 1
    return slug


# ---------- custom fields ----------
def parse_fields(text):
    """One question per line. 'Label*' = required. 'Label: a | b | c' = choice list."""
    fields = []
    for i, line in enumerate((text or "").splitlines()):
        line = clean_text(line, 200)
        if not line:
            continue
        label, _, opts = line.partition(":")
        required = label.strip().endswith("*")
        label = label.strip().rstrip("*").strip()[:80]
        options = [o.strip()[:60] for o in opts.split("|") if o.strip()] if opts else []
        if label:
            fields.append({"id": len(fields) + 1, "label": label, "required": required, "options": options[:20]})
        if len(fields) >= 8:
            break
    return fields


def fields_to_text(fields_json):
    out = []
    for f in json.loads(fields_json or "[]"):
        line = f["label"] + ("*" if f["required"] else "")
        if f["options"]:
            line += ": " + " | ".join(f["options"])
        out.append(line)
    return "\n".join(out)


def fields_of(ev):
    return json.loads(ev["extra_fields"] or "[]")


# ---------- form -> record ----------
def read_form(form, conn, files=None, existing=None):
    """Validate the organizer's event form. Returns (values, errors)."""
    errors, v = {}, {}
    v["title"] = clean_text(form.get("title"), 120)
    if len(v["title"]) < 3:
        errors["title"] = "Give the event a title of at least 3 characters."
    v["description"] = (form.get("description") or "").replace("\r\n", "\n").strip()[:4000]
    for key in ("starts_at", "ends_at", "reg_opens_at", "reg_closes_at"):
        try:
            v[key] = from_local_input(form.get(key))
        except ValueError:
            errors[key] = "Use the date picker, for example 12/12/2026 9:00 AM."
            v[key] = None
    if not v["starts_at"] and "starts_at" not in errors:
        errors["starts_at"] = "Set when the event starts."
    if v["starts_at"] and v["ends_at"] and v["ends_at"] <= v["starts_at"]:
        errors["ends_at"] = "The end must be after the start."
    if v["reg_opens_at"] and v["reg_closes_at"] and v["reg_closes_at"] <= v["reg_opens_at"]:
        errors["reg_closes_at"] = "Registration must close after it opens."
    v["venue"] = clean_text(form.get("venue"), 160)
    url = clean_text(form.get("map_url"), 500)
    if url and not re.match(r"^https://", url):
        errors["map_url"] = "Paste a full map link that starts with https://"
    v["map_url"] = url
    cap = (form.get("capacity") or "").strip()
    if cap:
        if not cap.isdigit() or not 1 <= int(cap) <= 100000:
            errors["capacity"] = "Use a whole number of seats, or leave it blank for no limit."
            v["capacity"] = None
        else:
            v["capacity"] = int(cap)
    else:
        v["capacity"] = None
    ce = (form.get("contact_email") or "").strip()
    v["contact_email"] = normalize_email(ce) or ""
    if ce and not v["contact_email"]:
        errors["contact_email"] = "That doesn't look like an email address."
    status = form.get("status") or "draft"
    v["status"] = status if status in STATUSES else "draft"
    v["extra_fields"] = json.dumps(parse_fields(form.get("extra_fields")))
    slug = slugify(form.get("slug") or "") if (form.get("slug") or "").strip() else slugify(v["title"])
    if not SLUG_RE.match(slug):
        errors["slug"] = "Use 3 to 60 lowercase letters, numbers or dashes."
    v["slug"] = unique_slug(conn, slug, existing["id"] if existing else None)
    pin = (form.get("staff_pin") or "").strip()
    if pin and not re.match(r"^\d{6,10}$", pin):
        errors["staff_pin"] = "Use 6 to 10 digits."
    v["staff_pin"] = pin
    banner = files.get("banner") if files else None
    v["banner"], v["banner_type"] = None, None
    if banner and banner.filename:
        data = banner.read(4 * 1024 * 1024 + 1)
        try:
            v["banner"], v["banner_type"] = _clean_banner(data)
        except ValueError as exc:
            errors["banner"] = str(exc)
    return v, errors


def _clean_banner(data):
    """Re-encode uploads (strips metadata and anything that isn't an image)."""
    if len(data) > 4 * 1024 * 1024:
        raise ValueError("Use an image under 4 MB.")
    from PIL import Image
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception:
        raise ValueError("That file isn't a JPG, PNG or WebP image.")
    img = img.convert("RGB")
    img.thumbnail((1600, 900))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=82, optimize=True, progressive=True)
    return out.getvalue(), "image/jpeg"


def save(conn, organizer_id, v, existing=None):
    from .auth import hash_password
    now = dbm.now_iso()
    cols = ["slug", "title", "description", "starts_at", "ends_at", "venue", "map_url", "capacity",
            "reg_opens_at", "reg_closes_at", "status", "contact_email", "extra_fields"]
    vals = [v[c] for c in cols]
    if v.get("staff_pin"):
        cols.append("staff_pin_hash"); vals.append(hash_password(v["staff_pin"]))
    if v.get("banner"):
        cols += ["banner", "banner_type"]; vals += [v["banner"], v["banner_type"]]
    if existing:
        sets = ", ".join(f"{c} = ?" for c in cols)
        conn.execute(f"UPDATE events SET {sets}, updated_at = ? WHERE id = ?", (*vals, now, existing["id"]))
        return existing["id"]
    names = ", ".join(cols + ["organizer_id", "created_at", "updated_at"])
    marks = ", ".join("?" * (len(cols) + 3))
    return conn.one(f"INSERT INTO events({names}) VALUES ({marks}) RETURNING id", (*vals, organizer_id, now, now))["id"]


# ---------- public state ----------
def active_count(conn, event_id):
    return conn.one("SELECT COUNT(*) AS n FROM attendees WHERE event_id = ? AND status IN ('REGISTERED','CHECKED_IN')",
                    (event_id,))["n"]


def ended_at(ev):
    end = parse_iso(ev["ends_at"])
    return end or (parse_iso(ev["starts_at"]) + timedelta(hours=12))


def state(ev, taken, now=None):
    """draft | cancelled | ended | closed | not_open | reg_closed | full | open"""
    now = now or now_utc()
    if ev["status"] == "draft":
        return "draft"
    if ev["status"] == "cancelled":
        return "cancelled"
    if now > ended_at(ev):
        return "ended"
    if ev["status"] == "closed":
        return "closed"
    if ev["reg_opens_at"] and now < parse_iso(ev["reg_opens_at"]):
        return "not_open"
    if ev["reg_closes_at"] and now > parse_iso(ev["reg_closes_at"]):
        return "reg_closed"
    if ev["capacity"] and taken >= ev["capacity"]:
        return "full"
    return "open"


def seats_left(ev, taken):
    return max(0, ev["capacity"] - taken) if ev["capacity"] else None


def new_pin():
    return f"{secrets.randbelow(10**6):06d}"
