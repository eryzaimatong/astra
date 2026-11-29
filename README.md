<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/banner-dark.svg">
  <img src="assets/readme/banner-light.svg" alt="ASTRA. Python · Flask · PostgreSQL · QR tickets. register, scan, arrive" width="100%">
</picture>

# ASTRA

Event registration, QR ticketing and door check-in.

![Event page with the registration form](docs/images/event-page.png)

ASTRA is a web application for running seminars and similar events. An organizer publishes an event and shares its link. Participants register in about a minute and receive a ticket with a QR code, on screen and by email. At the venue, staff scan tickets with a phone; each ticket is admitted once and every scan is recorded. Organizers follow registrations and arrivals on a live dashboard.

It was built for student organizations and small teams in the Philippines, so times are shown in Philippine Time, local mobile number formats are accepted, and registration records consent under the Data Privacy Act of 2012.

Author: Eryza Mae Imatong

Live deployment: <https://astraeventapp.vercel.app>

## Contents

- [Features](#features)
- [How it works](#how-it-works)
- [Screenshots](#screenshots)
- [Technology](#technology)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [Testing](#testing)
- [Deployment](#deployment)
- [Project structure](#project-structure)
- [Documentation](#documentation)
- [Security](#security)
- [Known limitations](#known-limitations)

## Features

| Area | Capabilities |
|---|---|
| Events | Any number of events, each with its own link, registrations, tickets, door access and dashboard. Draft, published, closed and cancelled states, capacity, registration window, banner image, custom questions |
| Registration | Four-field form with server-side validation, Philippine phone normalization, email typo detection, duplicate prevention per event, recorded privacy consent, protection against repeated submission |
| Tickets | Ticket page shown immediately, saved as an image, calendar file, print view, lost-ticket recovery by email |
| Email | Queued delivery with retries, delivery log, daily cap, QR embedded in the message, plain-text fallback, announcements and change notices to all registrants |
| Door check-in | Camera scanning, manual entry, search by name, walk-in registration, undo, offline queue, distinct results for valid, repeated, revoked, cancelled, forged and wrong-event tickets |
| Dashboard | Live star chart of registrants, attendance dial, arrivals timeline, breakdown by school or group, latest scans, CSV export, no-show list |
| Administration | Organizer accounts with per-event isolation, owner-managed team, per-event door PIN, delivery log |
| Operations | Health endpoint, request identifiers in error pages, rate limits stored in the database, in-place schema migration |

## How it works

1. **Create and publish.** The organizer fills in the event form and publishes it. The event page is available at `/e/<link name>`.

   ![Event form](docs/images/event-form.png)

2. **Register.** A participant completes the form and receives the ticket immediately. A mistyped email domain triggers a prompt before the registration is accepted.

   ![Ticket page](docs/images/ticket.png)

3. **Check in.** Door staff sign in with the event's PIN and scan each QR code. The result is shown in a large panel and cannot be confused with another.

   ![Door screen](docs/images/door-checked-in.png)

4. **Follow the event.** The dashboard updates every few seconds while it is open.

   ![Event overview](docs/images/dashboard.png)

## Screenshots

<table>
  <tr>
    <td width="50%"><img src="docs/images/home.png" alt="Public events list"><br>Public events list</td>
    <td width="50%"><img src="docs/images/organizer-events.png" alt="Organizer events list"><br>Organizer events list</td>
  </tr>
  <tr>
    <td><img src="docs/images/attendees.png" alt="Attendee list"><br>Attendee list with filters</td>
    <td><img src="docs/images/attendee-record.png" alt="Attendee record"><br>Attendee record</td>
  </tr>
  <tr>
    <td><img src="docs/images/email-delivery.png" alt="Email delivery log"><br>Email delivery log</td>
    <td><img src="docs/images/door-find-by-name.png" alt="Search by name at the door"><br>Search by name at the door</td>
  </tr>
  <tr>
    <td><img src="docs/images/door-already-checked-in.png" alt="Already checked in"><br>Repeated ticket</td>
    <td><img src="docs/images/door-wrong-event.png" alt="Wrong event"><br>Ticket for another event</td>
  </tr>
</table>

Phone layouts:

<table>
  <tr>
    <td width="33%"><img src="docs/images/event-page-mobile.png" alt="Event page on a phone"><br>Event page</td>
    <td width="33%"><img src="docs/images/door-mobile.png" alt="Door screen on a phone"><br>Door screen</td>
    <td width="33%"><img src="docs/images/find-ticket-mobile.png" alt="Find my ticket on a phone"><br>Lost-ticket recovery</td>
  </tr>
</table>

The screenshots show fictional data and are generated by `docs/capture_screenshots.py`.

## Technology

| Layer | Technology |
|---|---|
| Application | Python and Flask, server-rendered Jinja templates |
| Client | Vanilla JavaScript and one stylesheet; no build step |
| Database | PostgreSQL in production, SQLite for local development and tests |
| QR codes and images | `qrcode` and Pillow |
| Email | SMTP through the standard library |
| Camera scanning | `html5-qrcode`, loaded in the browser |
| Hosting | Vercel (serverless Python) with Neon PostgreSQL |
| Tests | pytest, with a local SMTP server and OpenCV to decode generated QR codes |

## Getting started

Requirements: Python 3.12 or later and Git.

```
git clone https://github.com/eryzaimatong/astra.git
cd astra
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
copy .env.example .env
```

On macOS or Linux use `.venv/bin/python` and `cp`. Edit `.env` and set `ADMIN_EMAIL` and `ADMIN_PASSWORD`; they create the first organizer account on the first start. Then run:

```
.venv\Scripts\python run.py
```

The application is served at `http://127.0.0.1:5000`. Sign in at `/admin/login`. Without `DATABASE_URL` the application stores data in a SQLite file under `instance/`.

To receive email locally without an account, run `python -I audit/smtp_sink.py` and set `SMTP_HOST=127.0.0.1`, `SMTP_PORT=2525` and `SMTP_SECURITY=none`. Messages are written to `audit/mail/`.

## Configuration

| Variable | Required | Purpose |
|---|---|---|
| `ADMIN_EMAIL` or `ADMIN_USERNAME`, `ADMIN_PASSWORD` | Yes | Credentials of the first owner account |
| `SECRET_KEY` | Production | Signs session cookies |
| `DATABASE_URL` | Production | PostgreSQL connection string; SQLite is used when unset |
| `BASE_URL` | Production | Public address, used for links in emails |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` | For email | Outgoing mail server and sender |
| `MAIL_DAILY_LIMIT` | No | Messages per 24 hours; defaults to 90 for Gmail and 300 otherwise |
| `CRON_SECRET` | Production | Bearer secret for the scheduled email job |
| `REG_IP_LIMIT` | No | Registrations per network address per 10 minutes (default 1000) |

Never commit `.env`. The file `.env.example` lists every variable.

## Testing

```
.venv\Scripts\python -m pytest -q
```

The suite contains 103 tests and covers validation, registration races, the email queue, the door workflow, organizer isolation and the migration from the first single-event schema. To run it against PostgreSQL, set `TEST_DATABASE_URL` to a disposable database and `TEST_DATABASE_IS_SCRATCH=yes-wipe-it`. The tests delete all data in that database.

## Deployment

The project runs on Vercel and Neon. `vercel.json` sets the region, the function time limit, the routing and a daily scheduled call to `/api/cron/email`. With the repository connected to a Vercel project, a push to `main` deploys to production. The application migrates its database when it starts. Set the variables listed above in the Vercel project settings before the first deployment.

## Project structure

```
api/index.py            Vercel entry point
astra/                  Application package
  __init__.py           Application factory, hooks, error pages
  admin.py, api.py, public.py   Organizer pages, JSON endpoints, attendee pages
  auth.py               Organizer and door-staff authorization
  db.py                 Schema, migration, connection wrapper, rate limiter
  events.py             Event form parsing and public event state
  registry.py           Registration and check-in transactions
  mailq.py              Email queue and delivery
  tickets.py            QR image, ticket image, calendar file
  validation.py         Name, email and phone normalization
  templates/, static/   Jinja templates, stylesheet and scripts
tests/                  Test suite
docs/                   Documentation, screenshots and the scripts that build them
audit/                  Scripts and results from the readiness audit
```

## Documentation

| Document | Contents |
|---|---|
| [Complete documentation and user guide](docs/ASTRA_COMPLETE_DOCUMENTATION.pdf) ([Markdown](docs/ASTRA_COMPLETE_DOCUMENTATION.md)) | Purpose, every feature, step-by-step guides for participants, organizers and door staff, architecture, database, setup, deployment, maintenance |
| [Project audit](docs/ASTRA_PROJECT_AUDIT.pdf) ([Markdown](docs/ASTRA_PROJECT_AUDIT.md)) | Completion verdict, test and verification evidence, open issues with severity |
| [Event-day runbook](docs/ASTRA_EVENT_DAY_RUNBOOK.pdf) ([Markdown](docs/ASTRA_EVENT_DAY_RUNBOOK.md)) | Preparation, door operation, contingencies and follow-up for an event |

The PDF files are produced by `docs/build_pdf.py`, which requires Google Chrome.

## Security

Passwords and door PINs are stored as salted hashes. Every state-changing request carries a CSRF token. Organizer routes resolve events through the signed-in account, so one organizer cannot read or change another's events. Tickets carry a 144-bit random token and no personal data, and are valid for one event only. Attendee lists are available only to authenticated organizers; door staff do not see email addresses. The application sets a strict Content-Security-Policy and related headers. No secrets are stored in the repository.

To report a security problem, contact the repository owner privately instead of opening a public issue.

## Known limitations

- There is no waiting list when an event is full.
- Attendee records are cancelled but not permanently deleted from the interface.
- The camera scanner loads `html5-qrcode` from a public CDN, so scanning by camera needs that CDN to be reachable. Search by name and manual entry do not.
- Events have a single owning organizer.
- On the free hosting tier the first request after a period of inactivity is slow, and the scheduled email retry runs once a day. Other retries run when pages are opened.
- Email through a Gmail account is limited by Google's sending quota.

The audit document lists these and other items with their severity and recommended resolution.
