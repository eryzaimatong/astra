"""QR code generation. The QR encodes only an opaque token, never personal data."""
import io

import qrcode
from qrcode.constants import ERROR_CORRECT_M

from .db import QR_PREFIX

NAVY = "#10172B"


def qr_png_bytes(token):
    qr = qrcode.QRCode(error_correction=ERROR_CORRECT_M, box_size=12, border=4)
    qr.add_data(QR_PREFIX + token)
    qr.make(fit=True)
    img = qr.make_image(fill_color=NAVY, back_color="white").convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


