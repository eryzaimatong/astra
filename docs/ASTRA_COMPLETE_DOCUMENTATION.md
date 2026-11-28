# ASTRA Complete Project Documentation and User Guide

Event registration, QR ticketing and door check-in

| | |
|---|---|
| Author | Eryza Mae Imatong |
| Version | 1.0 |
| Date | 28 November 2026 |

## 1. Project overview

### 1.1 What ASTRA is

ASTRA is a web application for running seminars and similar events. An organizer creates an event and shares its link. Participants register through a short form and receive a ticket containing a QR code, both on screen and by email. At the venue, staff scan the QR codes with a phone to verify each arrival. The organizer follows registrations and arrivals on a live dashboard.

The application supports any number of events. Each event has its own public link, registrations, tickets, door staff access and dashboard, and organizers see only their own events.

### 1.2 Problem addressed

Small organizing teams, typically student groups, run events with spreadsheets, shared forms and manual attendance lists. These approaches produce duplicate registrations, mistyped email addresses, forged or shared tickets, long queues at the door and attendance figures that cannot be reconciled afterwards. ASTRA replaces them with a single workflow in which every registration is unique, every ticket can be verified, and every arrival is recorded once with a time and the name of the staff member who admitted the person.

### 1.3 Intended users

| Role | Description |
|---|---|
| Participant | A person registering for an event. Needs a phone or computer and an email address |
| Organizer | Creates and manages events, reads the dashboard, exports lists, sends announcements. Signs in with an email address or username and a password |
| Owner | The first organizer, created from server configuration. Can also add, reset and remove other organizers |
| Door staff | Volunteers who scan tickets. They do not need an account; they enter an event-specific PIN supplied by the organizer |

### 1.4 Design concept

The visual identity is based on an observatory. Each registered person is drawn as a star in a constellation, and the chart is generated from the registration data on the event page, the ticket and the organizer dashboard. The palette consists of midnight navy, champagne gold, lavender and a cream paper tone. On public pages the chart is decorative. On the organizer dashboard it is functional: each star links to the attendee's record, and its color shows whether the person has arrived.

### 1.5 Distinguishing characteristics

- Tickets contain only a random token. No personal information is encoded in the QR code, and a ticket is valid only at the event it was issued for.
- Registration never depends on email. The ticket is displayed immediately, can be saved as an image, and is emailed in the background with automatic retries.
- Check-in is atomic: two scanners cannot admit the same ticket, and every scan, including rejected ones, is recorded.
- Philippine conventions are built in: times are shown in Philippine Time, mobile numbers in common local formats are accepted and normalized, and a privacy notice referring to the Data Privacy Act of 2012 is shown with a recorded consent.

## 2. Features and capabilities

Every feature below is implemented. Section 2.13 lists limitations and unimplemented capabilities.

### 2.1 Public events page

Location: the root address. Lists published and closed events that have not ended, with date, venue and a status label (Registration open, Full, Registration closed, Opens soon, Cancelled). When no event qualifies, it shows a message that no events are open. Draft events never appear.

### 2.2 Event page and registration

Location: `/e/<link name>`. Shows the title, date and time in Philippine Time, venue with an optional map link, an optional banner image and description, and the number of seats remaining when a capacity is set. The registration form collects full name, email address, school, company or group, and mobile number, plus any extra questions the organizer defined, and requires acceptance of the privacy notice.

![Event page with the registration form](images/event-page.png)

The page adapts to the event's state. Instead of the form it can show Event full, This event was cancelled, This event has ended, Registration is closed, Registration opens at a stated time, or Registration closed on a stated date. A draft event is visible only to its owner, with a notice that it is a preview.

On phones, a Register now button beneath the event details scrolls to the form. The page carries Open Graph tags so that links shared in messaging apps display a title, description and image.

### 2.3 Form validation and data quality

| Check | Behavior |
|---|---|
| Name | At least two letters, up to 120 characters. Accents, apostrophes, hyphens and suffixes such as Jr. or III are preserved; surplus spaces are removed |
| Email | Trimmed and lowercased; format checked on the server. Common provider typos (for example gmial.com, yahoo.con) trigger a prompt offering the corrected address; the person may confirm that their spelling is intended |
| Mobile number | Accepts 09171234567, +639171234567, 0917 123 4567 and 0917-123-4567; stored as +639171234567. Numbers outside the Philippines are accepted in international format. Landline numbers are accepted |
| Group | Required, up to 120 characters. The field hint suggests writing Independent when none applies |
| Consent | The privacy notice checkbox is unchecked by default and required. Acceptance is stored with a timestamp and a notice version |
| Extra questions | Required questions must be answered; choice questions accept only listed options |
| Duplicates | One registration per email address per event. A repeat submission by the same browser returns the existing ticket; from another browser it shows a page offering to email the ticket again |
| Repeated submission | Submitting the same form repeatedly, for example by tapping the button several times, creates one registration |
| Bot protection | A hidden field rejects automated submissions; per-address and per-network rate limits apply |

![Prompt shown when an email address appears to be mistyped](images/registration-form-typo-hint.png)

Fields are checked in the browser when the person leaves them, and the server repeats every check. Values typed into a form are retained when errors are returned.

### 2.4 Ticket page

Location: `/t/<token>`, reached immediately after registration and from the email. It shows the event, date and time, venue, the attendee's name and group, a ticket code in the form AST-XXXX-XXXX, the QR code, and the current status (Registered, Checked in, Invalid). A small constellation on the ticket shows the attendee's own group of six stars.

![Ticket page shown immediately after registration](images/ticket.png)

Actions: Save ticket image (a portrait PNG suitable for a phone gallery), Add to calendar (an `.ics` file), and Print. A line below the ticket reports whether the confirmation email has been sent, is being sent or could not be sent, and in the last case states that the ticket still works at the door.

Legacy links of the form `/pass/<token>` and `/registered/<token>` redirect to the ticket page.

### 2.5 Confirmation email

Sent from the configured Gmail account with the event title as the sender name followed by "via ASTRA". The subject takes the form `Your ticket for <event title> (<date>)`. The message contains the event title, date, venue and map link, the ticket code as text, the QR code embedded as an inline image, a link to the ticket page, an Add to calendar link, and brief door instructions. A plain-text alternative contains the same information so that the message is usable with images disabled. The QR image and an `.ics` file are also attached. If the organizer supplied a contact email, it is set as the reply address.

Emails are queued, not sent during registration. They are attempted when the ticket page loads, when an organizer opens the events list or a dashboard, when an organizer chooses Send queued now, and by a daily scheduled job. A failed message is retried after 2, 10, 30 and 120 minutes, for five attempts in total. When the provider reports that its daily quota is exhausted, the message waits one hour without consuming an attempt. A configurable daily cap prevents the application from exceeding the provider's limit.

### 2.6 Lost-ticket recovery

Location: `/e/<link name>/find-ticket`, linked as Find my ticket. A person enters their email address and, if it is registered for that event, the ticket is sent again. The response is identical whether or not the address is registered, so the page cannot be used to discover who has registered. Requests are rate-limited.

### 2.7 Door check-in

Location: `/e/<link name>/door` for staff, `/admin/events/<id>/scan` for organizers. Staff first sign in at `/e/<link name>/staff` with the event's door PIN and a station name such as Gate A, which is recorded with every check-in they perform.

![Door screen after a successful check-in](images/door-checked-in.png)

The screen shows a large verdict panel, the event's check-in counter (for example 142 of 200), the camera, and manual tools.

| Verdict | Color | Meaning |
|---|---|---|
| Checked in | Green | The ticket was valid and has now been used; the person's name and group are shown |
| Already checked in | Amber | The ticket was used earlier; the time and the staff member are shown |
| Ticket revoked | Red | An organizer marked the ticket invalid |
| Registration cancelled | Red | The registration was cancelled |
| Wrong event | Red | The ticket is valid but belongs to another event, which is named |
| Not a valid ticket | Red | The code matches no ticket |
| Saved, not verified | Blue | No network connection; see below |

![Verdict for a ticket that was already used](images/door-already-checked-in.png)

![Verdict for a code that matches no ticket](images/door-not-a-valid-ticket.png)

![Verdict for a ticket issued for a different event](images/door-wrong-event.png)

Each verdict also carries a symbol and wording, so it is not conveyed by color alone. A short tone and a vibration accompany results on devices that support them; sound can be switched off.

Manual tools: Scan a photo decodes a QR code from an image file; Find by name searches by name, email, ticket code or phone number and offers a Check in button per person; Walk-in registers a new person (name, email, optional group and mobile number, with a confirmation that they accepted the privacy notice), checks them in and emails their ticket; Undo this check-in reverses a mistaken check-in. Entering a ticket code such as AST-XXXX-XXXX in the search box also finds a person.

Offline behavior: if the network is unavailable, scans are stored on the device and a banner states that they are saved but not verified. They are submitted automatically when the connection returns and their results appear in the device's log. A scan that the server permanently refuses is set aside with a message instead of blocking later scans.

### 2.8 Organizer dashboard

Location: `/admin/events/<id>`, titled with the event name. It contains:

![Event overview with the star chart, attendance dial, arrivals timeline and group breakdown](images/dashboard.png)

- A star chart of all registrants. Gold stars have checked in, lavender stars are expected, and a rose cross marks an invalid ticket. Selecting a star opens that person's record.
- An attendance dial showing the percentage checked in, with counts for checked in, not here yet, registered in total and invalid.
- A timeline of arrivals in ten-minute intervals with a running total and the busiest interval.
- A breakdown by school or group showing arrivals against registrations.
- A list of the latest scans, including rejected ones.
- The registration link and the door staff link with Copy buttons, and Create PIN or New PIN.
- A Publish button while the event is a draft, and Start check-in.

The page refreshes itself every eight seconds while open and also drains the email queue.

### 2.9 Attendee management

Location: `/admin/events/<id>/attendees`. A searchable table with filters All, Not here yet, Checked in, Cancelled, Invalid and No-shows (registered people who never arrived), each with its count. Export CSV downloads the current filtered list.

![Attendee list with filters and search](images/attendees.png)

![Attendee record](images/attendee-record.png)

An attendee's record shows their details, which can be edited, the ticket code and QR code, the consent timestamp, check-in time and staff member, answers to extra questions, and a history of scans and emails. Actions: Save details, Resend ticket, Mark ticket invalid (and Restore ticket), and Cancel registration, which frees the seat and stops the ticket from scanning. Restoring a cancelled registration is refused if the event is full.

The CSV (the ticket code is in the column `star_id`) contains ticket code, name, email, group, phone, status, source (online or walk-in), registration and check-in times in UTC, the staff member, the consent time, and one column per extra question. Cells that begin with a formula character are prefixed so that spreadsheet software treats them as text.

### 2.10 Event creation and editing

Location: `/admin/events/new` and `/admin/events/<id>/edit`.

![Event form](images/event-form.png)

| Field | Notes |
|---|---|
| Event title | Required, 3 to 120 characters |
| Description | Optional plain text, line breaks preserved |
| Starts, Ends | Philippine Time; the end must follow the start |
| Venue, Map link | Map link must begin with https:// |
| Banner image | JPG, PNG or WebP up to 4 MB; re-encoded and resized by the server |
| Seats | Optional capacity |
| Contact email | Reply address for ticket emails |
| Registration opens, closes | Optional window |
| Extra questions | One per line; a trailing asterisk makes a question required; text after a colon, separated by vertical bars, defines a choice list; up to eight |
| Link name | The part of the public address after `/e/`; generated from the title when blank |
| Door PIN for staff | 6 to 10 digits; blank keeps the existing PIN |
| Status | Draft, Published, Closed or Cancelled |

When saving an existing event, a checkbox offers to email registrants if the date, time, venue or status changed. Cancelling an event from its status control can likewise notify registrants.

### 2.11 Organizer communications

Email everyone (`/admin/events/<id>/announce`) sends a subject and message to all active registrants, each message also carrying the event details and the recipient's ticket link. Email delivery (`/admin/email`) lists every email with its result, attempts and error, shows sent, queued and failing totals and the 24-hour count against the daily cap, and offers Send queued now.

![Email delivery log](images/email-delivery.png)

### 2.12 Accounts and administration

| Function | Location | Notes |
|---|---|---|
| Organizer sign-in | `/admin/login` | Email address or username, and password; rate-limited |
| Change password | `/admin/account` | At least 12 characters |
| Team | `/admin/team` | Owner only: add an organizer with a temporary password, reset a password, remove an organizer who owns no events |
| Door PIN | Event Overview | Create PIN or New PIN shows the PIN once; a new PIN signs out staff using the old one |
| Sign out | Sidebar | Ends the session |
| Health check | `/healthz` | Public; reports database reachability |
| Email retry job | `/api/cron/email` | Requires a bearer secret; used by the scheduler |

![Organizer sign-in](images/organizer-sign-in.png)

![Team management](images/team.png)

### 2.13 Limitations and features not implemented

- There is no waiting list; a full event shows Event full until someone cancels.
- There is no function that permanently deletes an attendee; cancelled registrations remain in the database.
- Events have one owner; two organizers cannot manage the same event.
- Camera scanning requires the scanner library to load from an external content network.
- Organizer password recovery is performed by the owner; there is no self-service reset by email.
- Checks on physical phones and on how messages render in Outlook and Yahoo have not been performed (see the audit document).

## 3. User guide

### 3.1 For participants

1. Open the event link you were given. The page shows the title, date, time and venue.
2. Complete the form under Register: full name, email address, school, company or group, and mobile number. Write Independent if you have no group.
3. Check the line that reads Your ticket goes to followed by your address. If a message asks whether you meant a corrected address, choose the suggested button or confirm your spelling.
4. Tick the privacy notice. Select Privacy notice (Data Privacy Act of 2012) to read what is collected, why, and who sees it.
5. Select Register and get my ticket.
6. Your ticket appears. Select Save ticket image so that it is on your phone, and Add to calendar if you wish. The ticket works at the door even if the email is delayed.
7. Check your email for the message titled Your ticket for the event name. If it does not arrive within a few minutes, look in Spam and Promotions, then use Find my ticket on the event page.

On the day, show the QR code on your phone with the brightness raised, or show a printed copy. If it does not scan, give the staff the ticket code that appears under the QR code.

If the page says the email is already registered, you do not need to register again; choose Email my ticket again.

### 3.2 For organizers

#### First sign-in

Open the site address followed by `/admin/login`, or select Organizer sign-in at the top right of the home page. Enter your username or email and password. The first owner account uses the credentials set in the server configuration. After signing in, select your name at the bottom of the sidebar, which opens Account, and change the password.

#### Creating an event

1. On Events, select Create event.
2. Under The basics, enter the title, start and end times, venue, optional map link, description and banner.
3. Under Registration, set seats if there is a limit, a contact email, and the optional registration window and extra questions.
4. Under Door and status, enter a door PIN of 6 to 10 digits and leave Status as Draft while you review.
5. Select Create event. The overview page opens.
6. Open the registration link in a new tab (as the owner you can preview a draft) and check it.
7. Return to the overview and select Publish. The event now appears on the home page and accepts registrations.

#### Sharing the event

On the overview, select Copy beside Registration link and post it. Give door staff the Door staff link and the PIN. The PIN is displayed once when created; if it is lost, create a new one.

#### Monitoring registrations

The overview shows the live star chart, totals and arrivals. Select Attendees to search, filter and export. Select a person to correct a typing error, resend their ticket, or cancel their registration.

#### Changing an event

Select Edit event in the sidebar. Changes appear on the public page at once. If you change the date, time, venue or status, keep the checkbox ticked to email everyone who registered. To stop registrations without cancelling, set Status to Closed. To cancel the event, set Status to Cancelled.

#### Sending a message

Select Email everyone, enter a subject and message, and select the Send button, which states the number of recipients. The messages are queued and sent over the following minutes; follow progress under Email delivery.

#### Reading Email delivery

Failing counts messages that did not send; they retry automatically. If the number rises, the usual causes are an expired mail password or the provider's daily quota. The Sent in last 24 h figure shows consumption against the daily cap. Select Send queued now to process waiting messages immediately.

#### Managing the team

The owner selects Team, completes Add an organizer with name, email and a temporary password of at least 12 characters, and shares that password privately. Under Reset password or remove, an organizer's password can be replaced, and an organizer who owns no events can be removed. Removal takes effect immediately, including for sessions already open.

### 3.3 For door staff

1. Open the door link, enter the PIN and your station name, and select Open the scanner.
2. Select Start camera and allow camera access when the browser asks.
3. Hold each QR code inside the frame. The result panel shows the verdict and the person's name and group.
4. If a scan was a mistake, select Undo this check-in while the result is still on screen.
5. If a code will not scan or a person has no ticket, use Find by name, select Check in beside their name, or switch to Walk-in and register them.
6. If the banner states that there is no connection, continue scanning but admit people only if you can see a ticket with their name and the correct event. The scans are verified automatically when the connection returns.

Use the Sign out button when the shift ends.

### 3.4 Event-day sequence

The day before: confirm date, venue and map link on the overview; confirm that Email delivery shows no failing messages; create or rotate the door PIN; export the attendee list as a backup. One hour before: open the overview on a laptop and keep it open, which keeps the service and database responsive; sign in on each door phone and scan a test ticket, then undo it. During the event: watch the arrivals timeline and the latest scans. Afterwards: use the No-shows filter and Export CSV to reconcile attendance.

## 4. Interface and navigation guide

### 4.1 Pages and routes

| Audience | Route | Page |
|---|---|---|
| Public | `/` | Upcoming events |
| Public | `/e/<link name>` | Event page and registration form |
| Public | `/e/<link name>/find-ticket` | Resend ticket by email |
| Public | `/t/<token>` | Ticket |
| Public | `/t/<token>/ticket.png`, `/qr.png`, `/event.ics` | Ticket image, QR image, calendar file |
| Public | `/e/<link name>/staff` | Door sign-in |
| Door staff | `/e/<link name>/door` | Scanner |
| Organizer | `/admin/login` | Sign-in |
| Organizer | `/admin` | Events list |
| Organizer | `/admin/events/new` | Create event |
| Organizer | `/admin/events/<id>` | Event overview |
| Organizer | `/admin/events/<id>/attendees` and `/<aid>` | Attendee list and record |
| Organizer | `/admin/events/<id>/scan` | Scanner |
| Organizer | `/admin/events/<id>/announce` | Email everyone |
| Organizer | `/admin/events/<id>/edit` | Edit event |
| Organizer | `/admin/email` | Email delivery |
| Organizer | `/admin/team`, `/admin/account` | Team, account |

### 4.2 Navigation structure

Public pages share a top bar with the ASTRA mark, which returns to the events list, and a link to Organizer sign-in. The registration and sign-in screens use a split layout: a night-sky panel with the star chart on the left and a cream form panel on the right; on phones the panels stack.

![Events list](images/organizer-events.png)

![Event page on a phone](images/event-page-mobile.png)

![Door screen on a phone](images/door-mobile.png)

Organizer pages use a sidebar (a bottom tab bar on phones). The top level contains Events, Email delivery and, for the owner, Team. When an event is open, a group named after the event appears with Overview, Attendees, Check-in, Email everyone and Edit event. The bottom of the sidebar shows the signed-in account and Sign out.

The door screen is a separate full-width layout with a fixed header showing the event name, the signed-in station, the check-in counter and either Sign out (door staff) or Back to event (organizers), followed by the verdict panel, camera, manual tools and a log of scans made on the device.

### 4.3 Recurring interface elements

| Element | Function |
|---|---|
| Status badge | Registered (outlined), Checked in (filled gold), Invalid or Cancelled (rose). Each includes a symbol and a word |
| Status pill | Event status: Draft, Published, Closed, Cancelled, Full, Ended |
| Star chart | A visualization of registrants; interactive on the dashboard |
| Verdict panel | Large colored area on the door screen; the only element staff must read |
| Flash message | A bar at the top of a page confirming or rejecting an action |
| Copy button | Copies the adjacent link to the clipboard |
| Error summary | Appears above a form after a failed submission and lists the number of fields to correct; the fields carry their own messages |

## 5. Technical architecture

### 5.1 Technology stack

| Layer | Technology | Role |
|---|---|---|
| Language and framework | Python 3.14 locally (3.12 on the host), Flask 3 | Request handling, routing, templating |
| Templates | Jinja2 (bundled with Flask) | Server-rendered HTML with automatic escaping |
| Client code | Vanilla JavaScript, one stylesheet | Form behavior, star chart, dashboard refresh, scanner |
| Database | SQLite for local use and tests; PostgreSQL 18 (Neon) in production | Persistent data |
| Database driver | `sqlite3` (standard library) and `psycopg` 3 | Access through one wrapper class |
| QR codes | `qrcode` with Pillow | Generating QR images and the ticket image |
| Image handling | Pillow | Banner re-encoding, ticket image |
| Email | `smtplib` over SMTP (Gmail) | Delivery |
| Scanning | `html5-qrcode` 2.3.8, loaded from unpkg | Camera decoding in the browser |
| Hosting | Vercel serverless functions, region sin1 | Runs the Flask application |
| Configuration | Environment variables; `python-dotenv` locally | Secrets and settings |

### 5.2 Application structure

`astra/__init__.py` builds the application: configuration, database initialization, request hooks (CSRF validation, security headers, timing), error handlers and blueprint registration. Three blueprints separate concerns: `public` (attendee-facing routes), `admin` (organizer pages) and `api` (JSON endpoints used by the door screen and dashboard).

Business rules live outside the route modules. `events.py` decides an event's public state and parses the event form. `registry.py` performs registration and check-in transactions and computes dashboard figures. `mailq.py` owns the email queue. `tickets.py` produces the QR image, ticket image and calendar file. `auth.py` provides organizer and door-staff authorization. `validation.py` normalizes names, email addresses and phone numbers. `timefmt.py` converts between stored UTC time and Philippine Time. `db.py` defines the schema, the migration and the connection wrapper.

### 5.3 State management

There is no client-side framework. Server state is in the database. Browser state is limited to a signed session cookie (organizer or staff identity, CSRF token, a list of tickets created in that browser), and, on the door screen, a queue of offline scans in local storage. The dashboard and ticket page poll the server for updates.

### 5.4 Authentication and authorization

Organizers authenticate with an email or username and a password checked against a salted hash. The session cookie is signed with the application secret, marked HttpOnly and SameSite=Lax, marked Secure when the base address uses HTTPS, and lasts 14 hours.

Every organizer route resolves the event through `auth.own_event`, which returns a not-found response for events the organizer does not own. Door staff authenticate per event with a PIN; the session records the event and a fragment of the PIN hash, so changing the PIN invalidates existing staff sessions. The scanning endpoints accept either an event's owner or staff signed in to that same event (`auth.door_access`). Attendee email addresses are included in API responses only for organizers.

Public ticket access depends on possession of the token. The token is 144 bits of randomness (`secrets.token_urlsafe(18)`).

### 5.5 Rate limits

| Action | Limit | Window |
|---|---|---|
| Registration, per network address | 1,000 (`REG_IP_LIMIT`) | 10 minutes |
| Registration, per event and email | 6 complete submissions | 1 hour |
| Organizer sign-in, per identifier and address | 10 | 15 minutes |
| Door PIN, per event and address | 10 | 15 minutes |
| Door PIN, per event across addresses | 30 | 15 minutes |
| Find my ticket, per address and per email | 30 and 3 | 1 hour |
| Ticket page email trigger, per ticket | 12 | 1 hour |

Counters are stored in the `rate_limits` table and use fixed windows. The address used is taken from the host's forwarding header when running on Vercel.

### 5.6 Registration and check-in flow

Registration. The browser posts the form to `/e/<link name>`. The server validates, normalizes and rate-limits the request. `registry.register` generates a ticket code and token, renders the QR image, then in one database transaction locks the event row (Postgres), re-checks for a duplicate and for capacity, inserts the attendee with the QR image and consent record, and inserts a queued `ticket` row in `email_log`. The browser is redirected to the ticket page, whose script requests `/t/<token>/send`; that call attempts the queued email and the page reports the result.

Check-in. The door page posts a scanned code to `/api/events/<id>/scan`. `registry.check_in` parses the code, finds the attendee and, in one transaction, applies a conditional update that changes REGISTERED to CHECKED_IN only if the row is still REGISTERED, then records the outcome in `checkins`. The number of rows affected distinguishes a first scan from a repeat. The response carries the verdict, the person and updated counts.

### 5.7 External services

| Service | Use | Requirement |
|---|---|---|
| Vercel | Hosting, HTTPS, scheduled job | Project `astra`; Hobby plan permits one scheduled run per day |
| Neon | Managed PostgreSQL | Pooled connection string in `DATABASE_URL`; compute scales to zero when idle |
| Gmail SMTP | Outgoing mail | Account with two-step verification and an app password |
| unpkg | Scanner library | Reachable from the door device |
| Google Fonts | Typefaces | Optional; system fonts are used if unavailable |
| GitHub | Source repository; deployment trigger | Public repository `eryzaimatong/astra` |

### 5.8 Principal dependencies

Runtime dependencies are declared in `requirements.txt`: Flask (3.0 or later), qrcode with the Pillow extra, python-dotenv and psycopg with its binary extra. Development and test dependencies in `requirements-dev.txt` add pytest and OpenCV (headless), which the tests use to decode generated QR images. The PDF build script also uses the `markdown` and `pypdf` packages and Google Chrome, and the screenshot script uses Playwright.

### 5.9 API endpoints

All endpoints below require a valid CSRF token for POST requests, supplied in the `X-CSRF-Token` header or a form field.

| Method and path | Access | Purpose |
|---|---|---|
| `POST /api/events/<id>/scan` | Owner or event staff | Verify a QR code or ticket code and check the person in |
| `POST /api/events/<id>/checkin` | Owner or event staff | Check in a person selected from search results |
| `POST /api/events/<id>/undo` | Owner or event staff | Reverse a check-in |
| `GET /api/events/<id>/search?q=` | Owner or event staff | Search registrants; staff results omit email |
| `POST /api/events/<id>/walkin` | Owner or event staff | Register and check in a new person |
| `GET /api/events/<id>/stats` | Owner or event staff | Check-in counters |
| `GET /api/events/<id>/summary` | Owner | Dashboard data: statistics, activity, star chart, arrivals, groups, email queue |
| `GET /api/cron/email` | Bearer `CRON_SECRET` | Process due emails |
| `GET /healthz` | Public | Database reachability |
| `POST /t/<token>/send`, `GET /t/<token>/status` | Holder of the token | Trigger and read ticket email status |

Scan and check-in responses contain `result` (one of `CHECKED_IN`, `DUPLICATE`, `REVOKED`, `CANCELLED`, `WRONG_EVENT`, `INVALID`), a `title` and `message` for display, the `attendee` object and current `stats`.

## 6. Project structure

```
Astra/
  api/index.py              Vercel entry point that exposes the Flask app
  astra/
    __init__.py             Application factory, hooks, error pages, /healthz
    admin.py                Organizer pages and actions
    api.py                  JSON endpoints for scanner, dashboard and cron
    auth.py                 Organizer and door-staff authorization, rate-limit constants
    db.py                   Schema, migration, connection wrapper, rate limiter
    events.py               Event form parsing, public event state, custom fields
    mailq.py                Email queue, message building, SMTP delivery
    public.py               Attendee pages: event, ticket, recovery, door sign-in
    registry.py             Registration and check-in transactions, dashboard queries
    tickets.py              QR image, ticket image, calendar file
    timefmt.py              Philippine Time formatting
    validation.py           Name, email and phone normalization
    templates/              Jinja templates (admin/ for organizer pages)
    static/                 css/astra.css, js/*.js, favicon, social preview image
  tests/                    pytest suite (103 tests) and shared fixtures
  audit/                    Scripts and evidence from the readiness audit
  docs/                     Documentation, audit, runbook, screenshots and the scripts that build them
  vercel.json               Region, function limits, daily cron, routing
  requirements.txt          Runtime dependencies
  requirements-dev.txt      Runtime plus test dependencies
  .env.example              Template of environment variables
  run.py                    Local development entry point
```

Where to look when changing a feature:

| Change | Start in |
|---|---|
| Registration form fields or wording | `templates/event.html`, `public._read_registration`, `static/js/register.js` |
| Event states and their messages | `events.state`, the state branches in `templates/event.html` |
| Ticket content or email layout | `templates/ticket.html`, `mailq.build`, `tickets.py` |
| Door verdict wording | `api.py` (`_verdict`), `static/js/door.js`, verdict styles in `astra.css` |
| Dashboard figures | `registry.py` (`stats`, `org_breakdown`, `arrival_times`), `static/js/dashboard.js` |
| Rate limits | Constants in `public.py` and `auth.py`; `REG_IP_LIMIT` in configuration |
| Database changes | `db.py` (`SCHEMA`, `INDEXES`, `migrate`, `SCHEMA_VERSION`) |
| Visual design | `static/css/astra.css`; star chart geometry in `static/js/sky.js` |

## 7. Database and data management

### 7.1 Technology and approach

Production uses PostgreSQL on Neon; local development and tests use a SQLite file at `instance/astra.db`. The SQL in the code uses `?` placeholders and syntax common to both engines, and `db.Conn` translates placeholders for Postgres. Differences are confined to `db.py`: identity columns, binary column type, row locking, and advisory locks used during migration.

On start, `init_db` compares a schema version stored in the `meta` table with `SCHEMA_VERSION`. If they match it does nothing. Otherwise it creates missing tables, adds missing columns, creates indexes and records the version. On Postgres the migration holds an advisory lock so that several instances starting together do not collide. Databases created by the first single-event version are upgraded in place; their registrations are attached to a draft event for the organizer to review.

### 7.2 Tables

| Table | Purpose | Principal fields |
|---|---|---|
| `organizers` | Accounts | `email` (unique), `name`, `password_hash`, `is_owner` |
| `events` | One row per event | `organizer_id`, `slug` (unique), `title`, `starts_at`, `ends_at`, `venue`, `map_url`, `capacity`, `reg_opens_at`, `reg_closes_at`, `status`, `contact_email`, `extra_fields` (JSON), `staff_pin_hash`, `banner` |
| `attendees` | One row per registration | `event_id`, `star_id` (ticket code, unique), `token` (unique), `full_name`, `email`, `organization`, `phone`, `status`, `registered_at`, `checked_in_at`, `checked_in_by`, `qr_png`, `consent_at`, `consent_version`, `extra` (JSON), `source`, `submit_key`, `cancelled_at` |
| `checkins` | Log of every scan and status change | `event_id`, `attendee_id`, `result`, `scanned_at`, `operator`, `note` |
| `email_log` | Email queue and delivery history | `attendee_id`, `event_id`, `kind`, `subject`, `body`, `status`, `attempts`, `last_error`, `created_at`, `sent_at`, `next_attempt_at` |
| `rate_limits` | Counters for the limits in section 5.5 | `key`, `window_start`, `count` |
| `meta` | Schema version | `key`, `value` |

Relationships: an organizer owns events; an event has attendees, check-in rows and email rows; an attendee has check-in rows and email rows. The unique index `ux_attendees_event_email` on `(event_id, email)` enforces one registration per event per address. Further indexes cover attendee status by event, check-ins by event, due emails and events by organizer. Timestamps are stored as UTC ISO 8601 text and converted to Philippine Time for display.

Attendee status is one of REGISTERED, CHECKED_IN, INVALID or CANCELLED. Event status is draft, published, closed or cancelled. The public state of an event (open, full, not yet open, registration closed, ended and so on) is derived from the status, the clock, the registration window and the number of active registrations.

### 7.3 Data lifecycle

| Operation | How it occurs |
|---|---|
| Create | Registration inserts an attendee and an email row in one transaction. Walk-in registration follows the same path. Event creation inserts an event |
| Read | Organizer pages and APIs filter every query by event; public ticket pages look up by token |
| Update | Check-in is a conditional update; undo, cancel, invalidate and restore are explicit organizer actions, each logged in `checkins`; organizers may edit an attendee's name, email, group and phone |
| Delete | Attendee rows are not deleted; cancelling sets the status and frees the seat. An organizer with no events can be removed. Permanent deletion of attendee data is not implemented |

### 7.4 Validation and integrity

Input validation is in `validation.py` and the form readers in `public.py` and `events.py`. The database enforces uniqueness of ticket codes, tokens, event link names and per-event emails, and restricts status values with check constraints. Capacity is checked inside the registration transaction while the event row is locked, and check-in uses a conditional update, so neither can be violated by concurrent requests. Tests exercise both with simultaneous threads.

### 7.5 Security considerations for data

Attendee data is personal information. It is reachable only through authenticated organizer pages and the CSV export, and door staff see only what is needed to admit a person. Passwords and PINs are stored as hashes. Backups and retention are the responsibility of the database host; the Neon project is configured with a six-hour history window for point-in-time restore. Consent timestamps and the notice version are stored with each registration. The database URL and all secrets are environment variables and are not part of the repository.

## 8. Installation and local development

### 8.1 Prerequisites

Python 3.12 or later (3.14 was used for development), Git, and a terminal. Node.js and the Vercel command-line tool are needed only for deployment. Google Chrome is needed only to regenerate the PDF versions of these documents.

### 8.2 Setup

```
git clone https://github.com/eryzaimatong/astra.git
cd astra
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
copy .env.example .env
```

On macOS or Linux use `.venv/bin/python` and `cp`. Edit `.env` and set at least `ADMIN_EMAIL` (an email address or a username) and `ADMIN_PASSWORD`. Leave `DATABASE_URL` unset to use a local SQLite file. Mail variables are optional locally.

### 8.3 Running

```
.venv\Scripts\python run.py
```

The server listens on `http://127.0.0.1:5000`. Sign in at `/admin/login` with the credentials from `.env`; the owner account is created on first start. The database file and a generated secret key are written to `instance/`, which is ignored by Git. Setting `FLASK_DEBUG=1` enables the reloader.

To read email locally without a mail account, run the capture server and point the application at it:

```
.venv\Scripts\python -I audit/smtp_sink.py
```

with `SMTP_HOST=127.0.0.1`, `SMTP_PORT=2525` and `SMTP_SECURITY=none` in `.env`. Each message is written to `audit/mail/`.

### 8.4 Tests

```
.venv\Scripts\python -m pytest -q
```

The suite has 103 tests and takes about 75 seconds. It builds an isolated application per test, starts a local SMTP server to receive real messages, decodes generated QR images with OpenCV, and exercises concurrent registration and scanning with threads. To run it against Postgres, set `TEST_DATABASE_URL` to a scratch database and `TEST_DATABASE_IS_SCRATCH=yes-wipe-it`. The tests delete all data in that database, and the guard refuses to run without the second variable.

### 8.5 Environment variables

| Variable | Required | Description |
|---|---|---|
| `ADMIN_EMAIL` or `ADMIN_USERNAME` | Yes | Identity of the first owner account |
| `ADMIN_PASSWORD` | Yes | Password of the first owner; read only when no owner exists |
| `SECRET_KEY` | Production | Signs session cookies. Generated into `instance/` locally when absent; required on Vercel |
| `DATABASE_URL` | Production | Postgres connection string; SQLite is used when unset |
| `BASE_URL` | Production | Public address, used for links in emails and to set Secure cookies |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY` | For email | Server, port and mode (`starttls`, `ssl` or `none`) |
| `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` | For email | Account, app password and sender address |
| `MAIL_DAILY_LIMIT` | No | Messages per rolling 24 hours; default 90 for Gmail, 300 otherwise |
| `CRON_SECRET` | Production | Bearer secret for the scheduled email job |
| `REG_IP_LIMIT` | No | Registrations per network address per 10 minutes; default 1000 |
| `ASTRA_INSTANCE` | No | Directory for the local database and generated key |

### 8.6 Troubleshooting setup

| Symptom | Cause and remedy |
|---|---|
| Sign-in page states that sign-in is not set up | No organizer exists because `ADMIN_PASSWORD` was empty at first start. Set it and restart |
| Sign-in fails with the correct password after changing `.env` | The variable seeds only the first owner. Use the Account page, or delete `instance/astra.db` for a local reset |
| `psycopg` import error | Install dependencies with `requirements.txt`; the `binary` extra provides the library |
| Tests abort with a message about a scratch database | `TEST_DATABASE_URL` is set without the confirmation variable. Unset it, or follow section 8.4 |
| Camera does not start locally | Browsers allow camera access on `localhost` and HTTPS only. Use `http://localhost:5000`, not the machine's network address |

## 9. Deployment and production

### 9.1 Environment

Production runs on Vercel as the project `astra`, served at `https://astraeventapp.vercel.app` (the earlier address `astra-mu-seven-29.vercel.app` remains active). The function runs in the Singapore region. The database is a Neon Postgres project named `astra` in the Singapore region. Outgoing mail uses a dedicated Gmail account through SMTP.

### 9.2 Configuration

`vercel.json` sets the region, a 30-second function limit, routing of every path to `api/index.py`, and a scheduled call to `/api/cron/email` at 01:00 UTC daily (09:00 Philippine Time). Because the platform freezes background threads after a response, ASTRA does not use threads in production: email is sent by the triggers described in section 2.5.

Environment variables are set in the Vercel project settings (Environment Variables) or with the command-line tool. Values are write-only after saving. The variables are listed in section 8.5.

### 9.3 Deploying updates

The Vercel project is connected to the GitHub repository. Pushing to `main` starts a production build:

```
git push origin main
```

Other branches produce preview deployments, which are protected by Vercel sign-in. Before pushing, run the test suite. To deploy from a working copy without pushing, run `vercel deploy --prod` from the repository root after confirming that `.vercel/project.json` names the project `astra`. Changing an environment variable requires a redeploy to take effect.

On start, the application migrates the database if the schema version has changed. Take a database backup (Neon branch or export) before deploying a change that alters `db.py`.

### 9.4 Verifying a deployment

1. In the Vercel dashboard, the newest deployment under Deployments shows Ready.
2. `GET /healthz` returns a JSON body with `"db": "ok"` and status 200.
3. The home page loads, and `/admin/login` accepts a sign-in.
4. Under Email delivery, no message is Failing. To test mail, register a walk-in with an address you control from the door screen, then cancel the test entry.
5. Response headers include `Content-Security-Policy`, `Strict-Transport-Security` and `X-Request-ID`; the `Server-Timing` header reports processing time.

### 9.5 Email provider guidance

Gmail documents a limit of 500 messages per day for its web interface; reports from users put sending through SMTP at about 100 per day, which is not documented by Google. ASTRA therefore defaults to 90 per day for Gmail and queues the remainder. Events expecting more than about 80 registrations in a day should use a transactional email provider; the change consists of the SMTP variables and `MAIL_DAILY_LIMIT`.

## 10. Maintenance and troubleshooting

### 10.1 Common problems

| Symptom | Likely cause | Resolution |
|---|---|---|
| Ticket page says the email could not be sent | SMTP password revoked or expired, or provider quota reached | Open Email delivery and read the error. Create a new app password, update `SMTP_PASSWORD`, redeploy, then Send queued now |
| Emails delayed after a burst of registrations | Daily cap reached; messages are queued | Wait for the cap to reset, raise `MAIL_DAILY_LIMIT` if the provider allows it, or use another provider |
| Registration page returns 429 | Rate limit reached for the address or email | Wait; raise `REG_IP_LIMIT` only if many legitimate users share a network address |
| Door screen shows no camera | Browser permission denied, non-HTTPS address, or scanner library blocked | Allow camera access, use the HTTPS address, and use Scan a photo or Find by name meanwhile |
| Staff cannot sign in | Wrong PIN, PIN changed, or limit reached after repeated wrong attempts | Check the PIN on the overview; wait 15 minutes after a lockout |
| First page load is slow | Idle function and database waking | Open the dashboard before the event; subsequent requests are fast |
| Error page shows a reference | Unhandled server error | Search the host's runtime logs for the reference (the value of the `X-Request-ID` header) |
| Event link shows not found | Event is a draft, link name changed, or the link is incomplete | Check Status and Link name on Edit event |

### 10.2 Diagnosing issues

Use `/healthz` to distinguish a database problem from an application problem. Vercel's runtime logs contain request paths and the reference of each error. The `email_log` table, shown on Email delivery, holds the last error for each failed message. The `checkins` table records every scan and status change with its operator, which answers most disputes at the door.

### 10.3 Routine maintenance

- Keep a current backup of the database before each event and after registration closes. Export the attendee list as CSV.
- Rotate the door PIN for every event, and change the owner password periodically.
- Revoke and recreate the Gmail app password if it may have been exposed.
- Review Email delivery after each event.
- Apply dependency updates deliberately: update `requirements.txt` ranges, run the full suite locally, then deploy. Pillow and `psycopg` have native components and should be tested on the Vercel build before relying on them.
- Removing an organizer is not possible while they own events; cancel the events first.

### 10.4 Changing the code safely

Add a test for the behavior first; the existing tests show patterns for registering through the real routes and for concurrent requests. Changes to the schema require editing `SCHEMA`, `INDEXES` or `migrate`, incrementing `SCHEMA_VERSION`, and testing the migration against a copy of the production database. Tests that depend on rate limits should use the `frozen_window` fixture, because limits count in fixed windows.

### 10.5 Known limitations

The limitations recorded in the audit apply: dependence on a CDN for the scanner library, cold starts, the email provider's throughput, the once-daily scheduled retry, fixed-window rate limits, ticket tokens in URLs, and the absence of a waiting list or permanent deletion. See `docs/ASTRA_PROJECT_AUDIT.md`, section 7.

## 11. Future development

The following items are proposals. None is implemented.

| Item | Rationale | Notes |
|---|---|---|
| Self-host the scanner library and fonts | Removes the external dependency at the venue | Copy files into `static/`, adjust the Content-Security-Policy |
| Waiting list | Captures demand when an event is full | New table; promote on cancellation and email the person |
| Permanent deletion and retention policy | Supports data-subject requests | Delete action plus a documented retention period |
| Frequent scheduled email retry | Removes the dependence on page views | External scheduler calling `/api/cron/email`, or a paid plan |
| Transactional email provider | Removes the Gmail throughput limit | SMTP variables only; no code change |
| Co-organizers on an event | Shared ownership for larger teams | Event membership table; change `own_event` |
| Continuous integration | Runs the suite on each push | A workflow that installs `requirements-dev.txt` and runs `pytest` |
| Postgres test run in CI | Guards the production engine | Use a disposable database with the confirmation variable |
| Sliding-window rate limiting | Removes the boundary burst | Replace `db.hit` |
| Cleanup migration | Drops the obsolete `settings` table | After a backup |

Scalability notes: the design handles registration bursts of a few hundred over minutes; the measured server processing time was under 100 ms at the 95th percentile. The practical limits are the email provider, the database plan's compute and connection limits, and the serverless plan's invocation limits. The star chart renders every registrant as a graphic element and remains responsive for several hundred, but would need aggregation for several thousand.

## 12. Quick reference

### 12.1 Addresses

| Purpose | Address |
|---|---|
| Public site | `https://astraeventapp.vercel.app` |
| Organizer sign-in | `/admin/login` |
| Event page | `/e/<link name>` |
| Ticket | `/t/<token>` |
| Door sign-in and scanner | `/e/<link name>/staff`, `/e/<link name>/door` |
| Health check | `/healthz` |
| Source repository | `https://github.com/eryzaimatong/astra` |

### 12.2 Commands

| Task | Command |
|---|---|
| Install | `.venv\Scripts\python -m pip install -r requirements-dev.txt` |
| Run locally | `.venv\Scripts\python run.py` |
| Test | `.venv\Scripts\python -m pytest -q` |
| Deploy | `git push origin main` |
| Rebuild PDFs | `.venv\Scripts\python docs/build_pdf.py` |

### 12.3 Configuration files

| File | Content |
|---|---|
| `.env` | Local secrets (not committed) |
| `.env.example` | Template of variables |
| `vercel.json` | Region, limits, cron, routing |
| `requirements.txt`, `requirements-dev.txt` | Dependencies |
| `astra/db.py` | Schema and migration |

### 12.4 Key numbers

| Item | Value |
|---|---|
| Ticket token length | 144 bits |
| QR error correction | Level M with a four-module quiet zone |
| Session lifetime | 14 hours |
| Door PIN | 6 to 10 digits |
| Password minimum | 12 characters |
| Email attempts | 5, at 2, 10, 30 and 120 minutes |
| Gmail daily cap (default) | 90 messages |
| Dashboard refresh | 8 seconds |
| Time zone | Philippine Time (UTC+8, no daylight saving) |

### 12.5 Common workflows

| Goal | Steps |
|---|---|
| Open registration | Create event, review the draft, select Publish, copy the Registration link |
| Prepare the door | Create PIN, copy the Door staff link, test a scan and undo it |
| Resend a ticket | Attendees, select the person, Resend ticket |
| Correct a wrong date | Edit event, change the time, keep the notify checkbox ticked, Save changes |
| Admit someone without a ticket | Door screen, Walk-in, complete the form, Register and check in |
| Reconcile attendance | Attendees, filter No-shows, Export CSV |

### 12.6 External services

Vercel (hosting and scheduled job), Neon (Postgres), Gmail SMTP (mail), GitHub (repository), unpkg (scanner library), Google Fonts (typefaces).
