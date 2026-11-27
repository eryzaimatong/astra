"""Normalisation and validation for attendee input.

Real-life failures this guards against: typo'd email domains (ticket never arrives),
phone numbers stored in five formats, and names mangled by over-eager cleaning.
"""
import re
import unicodedata

# ---------- email ----------
_LOCAL = re.compile(r"^[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*$")
_LABEL = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")

# Real providers people in the Philippines commonly use; anything here is never "corrected".
KNOWN_DOMAINS = {
    "gmail.com", "yahoo.com", "yahoo.com.ph", "ymail.com", "outlook.com", "hotmail.com", "live.com",
    "icloud.com", "me.com", "mail.com", "gmx.com", "aol.com", "msn.com", "proton.me", "protonmail.com",
}
_POPULAR = ["gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "icloud.com", "ymail.com", "live.com"]
_TYPOS = {
    "gmial.com": "gmail.com", "gmal.com": "gmail.com", "gmai.com": "gmail.com", "gamil.com": "gmail.com",
    "gnail.com": "gmail.com", "gmaill.com": "gmail.com", "gmail.cm": "gmail.com", "gmail.om": "gmail.com",
    "yahooo.com": "yahoo.com", "yhoo.com": "yahoo.com", "yaho.com": "yahoo.com", "hotmial.com": "hotmail.com",
    "hotmal.com": "hotmail.com", "outlok.com": "outlook.com", "outllok.com": "outlook.com", "iclod.com": "icloud.com",
}
_BAD_TLDS = {"co", "con", "cm", "cmo", "om", "comm", "vom", "xom", "cpm", "c0m"}


def normalize_email(raw):
    """Trim + lowercase; None if not a deliverable-looking address. Never contains whitespace/newlines."""
    if not isinstance(raw, str):
        return None
    email = raw.strip().lower()
    if not email or len(email) > 254 or any(ch.isspace() for ch in email) or email.count("@") != 1:
        return None
    local, domain = email.split("@")
    if not local or len(local) > 64 or not _LOCAL.match(local):
        return None
    labels = domain.split(".")
    if len(labels) < 2 or not all(_LABEL.match(lb) for lb in labels) or not re.match(r"^[a-z]{2,24}$", labels[-1]):
        return None
    return email


def _osa(a, b):
    """Optimal string alignment distance (Levenshtein + adjacent transpositions)."""
    d = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) + 1):
        d[i][0] = i
    for j in range(len(b) + 1):
        d[0][j] = j
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[len(a)][len(b)]


def suggest_email(raw):
    """Return a corrected address for an obvious provider typo (gmial.com -> gmail.com), else None."""
    email = normalize_email(raw) or (raw or "").strip().lower()
    if email.count("@") != 1:
        return None
    local, domain = email.split("@")
    if not local or not domain or domain in KNOWN_DOMAINS:
        return None
    fix = _TYPOS.get(domain)
    if not fix:
        base, _, tld = domain.rpartition(".")
        if base in {d.split(".")[0] for d in _POPULAR} and tld in _BAD_TLDS:
            fix = base + ".com"
    if not fix:
        close = [p for p in _POPULAR if _osa(domain, p) == 1]
        fix = close[0] if len(close) == 1 else None
    return f"{local}@{fix}" if fix else None


# ---------- phone ----------
def normalize_phone(raw):
    """Philippine-first phone normalisation to E.164 (+639171234567). None for junk."""
    if not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s:
        return None
    plus = s.startswith("+")
    body = re.sub(r"[\s\-.()]", "", s[1:] if plus else s)
    if not body.isdigit():
        return None
    if plus:
        if body.startswith("63"):
            return _ph(body[2:])
        return "+" + body if re.match(r"^[1-9]\d{7,14}$", body) else None
    if re.match(r"^639\d{9}$", body):
        return "+" + body
    if re.match(r"^09\d{9}$", body):
        return "+63" + body[1:]
    if re.match(r"^9\d{9}$", body):
        return "+63" + body
    if re.match(r"^0[2-8]\d{8}$", body):  # landline: (02) 8123 4567 or 0xx xxx xxxx
        return "+63" + body[1:]
    return None


def _ph(national):
    if re.match(r"^9\d{9}$", national) or re.match(r"^[2-8]\d{8}$", national):
        return "+63" + national
    return None


def display_phone(e164):
    """+639171234567 -> 0917 123 4567 for people; other numbers unchanged."""
    if e164 and re.match(r"^\+639\d{9}$", e164):
        n = "0" + e164[3:]
        return f"{n[:4]} {n[4:7]} {n[7:]}"
    return e164 or ""


# ---------- names & free text ----------
def _strip_controls(s):
    keep_zwj = "‍"  # joins emoji sequences; harmless
    return "".join(ch for ch in s if ch.isspace() or ch == keep_zwj or unicodedata.category(ch) not in ("Cc", "Cf"))


def clean_name(raw, max_len=120):
    """Collapse whitespace, keep accents/apostrophes/hyphens/suffixes. None if empty, too long or letter-less."""
    if not isinstance(raw, str) or "\x00" in raw:
        return None
    s = " ".join(raw.split())
    if s != " ".join(_strip_controls(raw).split()):
        return None
    if not s or len(s) > max_len or sum(ch.isalpha() for ch in s) < 2:
        return None
    return s


def clean_text(raw, max_len):
    """Single-line free text (organization, venue): collapse whitespace, drop control chars."""
    if not isinstance(raw, str):
        return ""
    return " ".join(_strip_controls(raw).split())[:max_len]
