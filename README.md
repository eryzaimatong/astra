# ASTRA: event registration, QR tickets, door check-in

Multi-event: organizers create events, participants register per event and get a QR ticket on screen and by
email, door staff scan tickets with a phone. Flask + Postgres (Neon) on Vercel; SQLite locally.

## Run locally
```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
copy .env.example .env      # set ADMIN_EMAIL and ADMIN_PASSWORD at least
.venv\Scripts\python run.py # http://localhost:5000
.venv\Scripts\python -m pytest -q
```
Optional local mail capture: `python -I audit/smtp_sink.py` and set `SMTP_HOST=127.0.0.1`, `SMTP_PORT=2525`,
`SMTP_SECURITY=none`. Every message lands in `audit/mail/*.eml`.

## Pages
| Who | Where |
|---|---|
| Public | `/` upcoming events · `/e/<slug>` event page + registration · `/t/<token>` ticket · `/e/<slug>/find-ticket` resend |
| Door staff | `/e/<slug>/staff` (PIN) → `/e/<slug>/door` scanner, name search, walk-in, undo, offline queue |
| Organizers | `/admin/login` → events, per-event overview, attendees (+CSV, no-shows), check-in, email everyone, edit, email delivery log, team (owner) |
| Ops | `/healthz` (DB check), `/api/cron/email` (Bearer `CRON_SECRET`) |

## Environment variables
| Variable | Required | Notes |
|---|---|---|
| `DATABASE_URL` | prod | Neon pooled URL. Without it a local SQLite file is used. |
| `SECRET_KEY` | prod | Long random string. Changing it signs everyone out. |
| `ADMIN_EMAIL` (or `ADMIN_USERNAME`) + `ADMIN_PASSWORD` | yes | Creates the **owner** organizer on first start only. Later changes: Account page. |
| `BASE_URL` | prod | Public https address; used in ticket links inside emails. |
| `SMTP_HOST` `SMTP_PORT` `SMTP_SECURITY` `SMTP_USER` `SMTP_PASSWORD` `MAIL_FROM` | for email | Gmail: 2-Step Verification + App Password. Without them tickets still show on screen; emails stay queued/failed and are listed under Email delivery. |
| `MAIL_DAILY_LIMIT` | no | Emails per rolling 24 h. Default 90 for Gmail SMTP, 300 otherwise. Over the limit, emails wait in the queue. |
| `CRON_SECRET` | prod | Vercel sends it to the daily email-retry cron. |
| `REG_IP_LIMIT` | no | Registrations per IP per 10 min (default 1000; campus/venue wifi and mobile carriers share IPs). |

## Data model and safety rails
- One registration per (event, email); QR encodes `ASTRA1.<144-bit random token>` only. Tickets are bound to their event.
- Registration, its QR and its queued ticket email are written in one transaction; capacity is checked with the event row locked.
- Check-in is a single conditional update: two scanners can't admit the same ticket twice. Every scan is logged.
- Email never blocks registration. Queue: retries after 2, 10, 30, 120 min; provider quota errors wait without using a retry.
- The schema migrates in place from the original single-event database (`astra/db.py:migrate`), re-runnable.
- Tests: `TEST_DATABASE_URL=<scratch postgres> TEST_DATABASE_IS_SCRATCH=yes-wipe-it pytest` runs the suite on Postgres. **It deletes all data in that database.** The guard refuses to run without the second variable.

## Deploying
The Vercel project `astra` is connected to `github.com/eryzaimatong/astra`. Pushing to `main` deploys production
(https://astraeventapp.vercel.app); other branches get preview deployments. Run the tests before pushing to `main`.

## Audit evidence
See `ASTRA_READINESS_REPORT.md` and `audit/` (probes, load drill, rehearsal, Lighthouse results).
