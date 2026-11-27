# ASTRA — Event Registration & QR Credentialing (Design)

Approved by the user in conversation on 2026-11-20.

## Intent
A real, end-to-end credentialing flow: register -> unique Star ID + QR "Celestial Pass" -> branded
confirmation email -> on-site camera check-in -> organizer dashboard. It should feel like one
branded observatory, not a student project.

## Goals
- Working registration, QR, email, check-in, dashboard, all on one codebase.
- Restrained luxury-observatory identity.
- Secure by default: no personal data in the QR, secrets in `.env`.

## Non-goals / anti-goals
- No use of the Figma key art in the app (game-style art; licensing). It only inspired palette/motifs.
- No SPA/build pipeline, no Google Sheets backend.
- No generic SaaS dashboard look, no glow overload, no scattered stars.

## Approaches considered
- **A. Flask + server-rendered Jinja + SQLite (chosen).** One small app, no build step.
- B. FastAPI + React: extra build/CORS complexity, no gain at this scale.
- C. Google Sheets DB: API setup, rate limits, poor check-in atomicity. CSV export instead.

## Design
- **Visual:** user palette (Midnight Navy, Cosmic Blue, Champagne Gold, Lavender, Starlight) with a
  slight violet shift and a restrained orchid "signal" accent (from the art) for focus/active states.
  Fine orbital rings, one four-point star motif, faint constellation lines. Editorial serif display
  (Cormorant Garamond) + Inter. Status never relies on colour alone (icon + label).
- **Pages:** registration, success, Celestial Pass, admin login, Mission Control, attendees (+ detail),
  arrival scanner, event settings (extra).
- **Data:** `attendees` (Star ID `AST-XXXX-XXXX`, separate random QR token, unique email,
  status REGISTERED/CHECKED_IN/INVALID, timestamps, qr_path, email_status), `checkins` log, `settings`.
- **QR:** encodes `ASTRA1.<random token>` only. PNG saved under `instance/qr/`, path stored in DB.
- **Check-in:** atomic `UPDATE ... WHERE status='REGISTERED'`; manual Star ID fallback; duplicate,
  invalid and revoked results distinguished and logged.
- **Security:** admin login (env credentials, rate-limited), CSRF on all POSTs, CSP and security
  headers, `Referrer-Policy: no-referrer` (pass URLs contain the token).
- **Email:** HTML (table-based) with inline CID QR + plain-text part; SMTP via env. With no SMTP
  configured it saves `.eml` to `instance/outbox/` and reports `saved_locally` honestly.
- **Tests:** pytest of the whole workflow including a local SMTP sink and QR decode from the email.

## Left to the builder
Exact copy, spacing, motion details.
