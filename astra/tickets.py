"""Ticket artefacts: QR PNG (opaque token only), a shareable ticket image, and an .ics invite."""
import io

import qrcode
from qrcode.constants import ERROR_CORRECT_M

from .timefmt import clock, date_long, parse_iso

QR_PREFIX = "ASTRA1."
NAVY = (16, 23, 43)
PAPER = (241, 235, 221)
GOLD = (154, 126, 58)


def qr_image(token, box=12):
    qr = qrcode.QRCode(error_correction=ERROR_CORRECT_M, box_size=box, border=4)  # 4-module quiet zone
    qr.add_data(QR_PREFIX + token)
    qr.make(fit=True)
    return qr.make_image(fill_color="black", back_color="white").convert("RGB")  # never transparent/inverted


def qr_png(token):
    buf = io.BytesIO()
    qr_image(token).save(buf, format="PNG")
    return buf.getvalue()


def ensure_qr(conn, attendee):
    """The stored QR PNG, regenerating and saving it if a row is missing one (v1 rows could be)."""
    if attendee.get("qr_png"):
        return bytes(attendee["qr_png"])
    png = qr_png(attendee["token"])
    conn.execute("UPDATE attendees SET qr_png = ? WHERE id = ?", (png, attendee["id"]))
    attendee["qr_png"] = png
    return png


def _font(size):
    from PIL import ImageFont
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # very old Pillow
        return ImageFont.load_default()


def _wrap(draw, text, font, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if draw.textlength(trial, font=font) <= width:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines[:3]


def ticket_png(attendee, event):
    """1080x1500 portrait image people can save to their photos and show at the door."""
    from PIL import Image, ImageDraw
    W, H, M = 1080, 1500, 80
    img = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 14], fill=(214, 185, 120))
    d.text((M, 70), "ASTRA  ·  CELESTIAL PASS", font=_font(30), fill=GOLD)
    y = 130
    for line in _wrap(d, event["title"], _font(64), W - 2 * M):
        d.text((M, y), line, font=_font(64), fill=NAVY)
        y += 78
    when = f"{date_long(event['starts_at'])}, {clock(event['starts_at'])} PHT"
    d.text((M, y + 10), when, font=_font(32), fill=NAVY)
    if event["venue"]:
        for line in _wrap(d, event["venue"], _font(32), W - 2 * M)[:2]:
            y += 44
            d.text((M, y + 10), line, font=_font(32), fill=NAVY)
    qr = qr_image(attendee["token"], box=14).resize((620, 620), 0)
    qy = max(y + 90, 470)
    img.paste(qr, ((W - 620) // 2, qy))
    y = qy + 650
    for line in _wrap(d, attendee["full_name"], _font(56), W - 2 * M)[:2]:
        d.text((W // 2, y), line, font=_font(56), fill=NAVY, anchor="ma")
        y += 66
    d.text((W // 2, y + 6), attendee["organization"] or "", font=_font(32), fill=NAVY, anchor="ma")
    d.text((W // 2, y + 70), attendee["star_id"], font=_font(54), fill=GOLD, anchor="ma")
    d.text((W // 2, H - 70), "Show this at the arrival desk. One scan per ticket.", font=_font(28), fill=NAVY, anchor="ma")
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _ics_text(s):
    return (s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _ics_time(iso):
    return parse_iso(iso).strftime("%Y%m%dT%H%M%SZ")


def ics(event, attendee, ticket_url):
    end = event["ends_at"] or event["starts_at"]
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//ASTRA//Event Tickets//EN", "METHOD:PUBLISH", "BEGIN:VEVENT",
        f"UID:{attendee['token']}@astra", f"DTSTAMP:{_ics_time(event['updated_at'] or event['starts_at'])}",
        f"DTSTART:{_ics_time(event['starts_at'])}", f"DTEND:{_ics_time(end) if end != event['starts_at'] else _ics_time(event['starts_at'])}",
        f"SUMMARY:{_ics_text(event['title'])}", f"LOCATION:{_ics_text(event['venue'])}",
        f"DESCRIPTION:{_ics_text('Your ticket: ' + ticket_url + chr(10) + 'Star ID: ' + attendee['star_id'])}",
        f"URL:{ticket_url}", "END:VEVENT", "END:VCALENDAR",
    ]
    return "\r\n".join(lines) + "\r\n"
