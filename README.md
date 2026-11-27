# ASTRA — Every attendee is a star.

Event registration and QR credentialing: attendees register, receive a **Star ID** and a QR
**Celestial Pass** by email, and are verified on-site by camera. Organizers run the event from
**Mission Control**.

Stack: Flask · SQLite · Python `qrcode` · SMTP email · `html5-qrcode` (camera scanning).

## Run it
```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
copy .env.example .env      # then edit .env (see below)
.venv\Scripts\python run.py # http://localhost:5000
```
Pages: `/` registration · `/registered/<token>` success · `/pass/<token>` Celestial Pass ·
`/admin/login` → `/admin` Mission Control · `/admin/attendees` · `/admin/scan` · `/admin/settings`.

## What needs your configuration
| Item | Why | Without it |
|---|---|---|
| `ADMIN_PASSWORD` | Organizer login | Login is disabled (nothing is hardcoded) |
| `SMTP_*` + `MAIL_FROM` | Real email delivery. Gmail: enable 2-Step Verification, create an **App Password**, use it as `SMTP_PASSWORD` | Emails are saved as `.eml` in `instance/outbox/`, the UI says "not sent" |
| `BASE_URL` | Pass link inside emails; must be reachable by attendees | Links point at localhost |
| HTTPS | Browsers only allow camera access on `https://` or `localhost` | Camera scanning won't start on a plain-http LAN address. Use the image-scan or manual Star ID fallback, or put the app behind HTTPS |
| Internet on the scanner device | The scanner library loads from unpkg (`html5-qrcode@2.3.8`) and fonts from Google Fonts | Scanner falls back to manual Star ID entry; fonts fall back to system fonts |

Set the event name/date/venue in **Event** (`/admin/settings`).

## Design of the data
- **Star ID** `AST-XXXX-XXXX` is the human-readable ID. The **QR encodes only** `ASTRA1.<random 144-bit token>`,
  so it contains no personal data. The PNG is stored in `instance/qr/` and referenced in the DB.
- Statuses: `REGISTERED`, `CHECKED_IN`, `INVALID` (revoked by an organizer; can be restored).
- Check-in is a single atomic update, so two scanners can never both admit the same pass.
  Every scan (success, duplicate, revoked, unrecognized) is logged with a timestamp.
- Email is unique case-insensitively (enforced by the database).

## Security notes
CSRF on every POST, login rate-limiting, CSP and security headers, `Referrer-Policy: no-referrer`
(pass URLs contain the secret token), CSV export neutralises spreadsheet formulas, secrets only in `.env`.
Anyone holding a pass link/QR can check in as that person; treat them as private.
For production run behind a real WSGI server (e.g. `waitress`/`gunicorn`) over HTTPS.

## Tests
```powershell
.venv\Scripts\python -m pytest -q
```
`tests/test_flow.py` runs the full workflow against a local SMTP sink: register → saved record →
unique Star ID → QR decodes to the stored token (and contains no personal data) → email delivered
with a scannable QR → organizer scan checks in → second scan reports "Already Checked In".
Also covers duplicate emails, validation, CSRF, revoked/invalid codes, manual Star ID, and 8 concurrent scans.

## Not verified in automation
Delivery to a real inbox (needs your SMTP credentials) and live **camera** scanning on a phone
need a manual run-through on your devices. The scan API, QR decoding and the manual/image paths are tested.

## Deployment (free tier: Vercel + Neon)
- **Hosting:** Vercel (serverless Flask via `api/index.py`, `vercel.json`, region `sin1`). **Database:** Neon Postgres
  (set `DATABASE_URL`; without it the app uses a local SQLite file). QR images are stored in the database.
- **Env vars (Vercel → Project → Settings → Environment Variables):** `DATABASE_URL`, `SECRET_KEY`,
  `ADMIN_USERNAME`, `ADMIN_PASSWORD`, `BASE_URL`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`,
  `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM`. Redeploy after changing them: `vercel deploy --prod`.
- Run the suite against Postgres too: `TEST_DATABASE_URL=<neon url> python -m pytest`
  (this **truncates** the attendee tables, so use a scratch database).
- Free-tier notes: Neon pauses compute when idle (first request can take ~1s extra); the login rate limiter is
  per serverless instance, so rely on a long `ADMIN_PASSWORD`.
