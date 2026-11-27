"""Asia/Manila time. The Philippines has no daylight saving, so a fixed UTC+8 offset is exact
and avoids depending on the host's tz database (absent on some serverless images)."""
from datetime import datetime, timedelta, timezone

PHT = timezone(timedelta(hours=8), "PHT")
_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
           "October", "November", "December"]


def now_utc():
    return datetime.now(timezone.utc)


def parse_iso(iso):
    if not iso:
        return None
    d = datetime.fromisoformat(iso)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def from_local_input(value):
    """'2026-12-12T09:00' typed in Manila -> UTC ISO string. '' -> None. Raises ValueError if malformed."""
    value = (value or "").strip()
    if not value:
        return None
    d = datetime.strptime(value[:16], "%Y-%m-%dT%H:%M").replace(tzinfo=PHT)
    return d.astimezone(timezone.utc).isoformat(timespec="seconds")


def to_local_input(iso):
    d = parse_iso(iso)
    return d.astimezone(PHT).strftime("%Y-%m-%dT%H:%M") if d else ""


def clock(iso):
    d = parse_iso(iso)
    if not d:
        return ""
    d = d.astimezone(PHT)
    h = d.hour % 12 or 12
    return f"{h}:{d.minute:02d} {'AM' if d.hour < 12 else 'PM'}"


def date_long(iso):
    d = parse_iso(iso)
    if not d:
        return ""
    d = d.astimezone(PHT)
    return f"{_DAYS[d.weekday()]}, {d.day} {_MONTHS[d.month - 1]} {d.year}"


def date_short(iso):
    d = parse_iso(iso)
    if not d:
        return ""
    d = d.astimezone(PHT)
    return f"{d.day} {_MONTHS[d.month - 1][:3]} {d.year}"


def when(iso_start, iso_end=None):
    """'Saturday, 12 December 2026, 9:00 AM – 5:00 PM PHT'"""
    if not iso_start:
        return ""
    s = f"{date_long(iso_start)}, {clock(iso_start)}"
    e = parse_iso(iso_end)
    if e:
        if e.astimezone(PHT).date() == parse_iso(iso_start).astimezone(PHT).date():
            s += f" – {clock(iso_end)}"
        else:
            s += f" – {date_short(iso_end)}, {clock(iso_end)}"
    return s + " PHT"


def stamp(iso):
    """Short timestamp for logs and staff screens: '12 Dec 2026, 9:42 AM'."""
    return f"{date_short(iso)}, {clock(iso)}" if iso else ""
