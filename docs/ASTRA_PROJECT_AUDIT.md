# ASTRA Project Completion Audit

Assessment of implementation, functionality and deployment readiness

| | |
|---|---|
| Author | Eryza Mae Imatong |
| Version | 1.0, covering the main branch and the production deployment of 28 November 2026 |
| Date | 28 November 2026 |

## 1. Summary

### 1.1 Verdict

**MOSTLY COMPLETE.** The application implements every planned workflow, passes its automated test suite, and is deployed and serving traffic. No critical defect was found. The verdict is not COMPLETE for three reasons: production has no published event yet, several checks that depend on physical devices and third-party mail clients have not been performed, and a small set of known limitations (listed in section 7) should be understood before a large event.

### 1.2 Scope of the audit

The audit covered the full repository as it stood on 28 November 2026: 12 Python modules (about 2,500 lines), 10 public and 11 organizer templates, six JavaScript files, one stylesheet, the database schema and migration code, the deployment configuration, and the live production deployment. The audit changed no application behavior. One test-only change was made (section 4.3).

### 1.3 Evidence base

| Evidence | Result |
|---|---|
| Automated test suite (`pytest`) | 103 passed, 0 failed (SQLite) |
| Source search for `TODO`, `FIXME`, `XXX`, `HACK`, placeholder or dummy content | No matches in `astra/`, `api/` or `tests/` |
| Live production endpoints | `/healthz`, `/`, `/admin/login` return 200; an unknown event returns 404 |
| Production security headers | Content-Security-Policy, Strict-Transport-Security, X-Frame-Options, Referrer-Policy and Permissions-Policy present |
| Production database | Schema version 3, one draft event, one organizer, all attendee rows attached to an event |
| Production configuration | Twelve environment variables present (names verified; values are write-only in the host's dashboard) |
| Browser checks on the running application | Registration, ticket, door scanner, offline queue, undo, walk-in and organizer screens exercised at 360 px and 1280 px; public screens at 768 px |
| Lighthouse (accessibility and best practices) | 100 on nine audited screens; performance 81 warm and 56 cold on throttled slow 3G |
| Staging drills (performed earlier, staging since removed) | 200-user registration drill: server processing p95 at or below 83 ms; 30-step dress rehearsal passed with matching dashboard, CSV and database counts |

## 2. Implementation completeness

### 2.1 Planned features

The original brief required registration, unique QR generation, confirmation email, on-site scanning and an administration dashboard. A later brief added multi-event support. All are implemented.

| Requirement | Status | Where |
|---|---|---|
| Public registration with validation and duplicate prevention | Implemented | `astra/public.py`, `astra/validation.py`, `templates/event.html` |
| Unique participant ID and unforgeable QR token | Implemented | `astra/db.py` (`new_star_id`, `new_token`), `astra/tickets.py` |
| Ticket on screen, image download, calendar file | Implemented | `templates/ticket.html`, `astra/tickets.py` |
| Confirmation email with embedded QR | Implemented, verified with Gmail | `astra/mailq.py` |
| Camera and manual check-in, duplicate and invalid handling | Implemented, camera path partly verified | `astra/registry.py`, `astra/api.py`, `static/js/door.js` |
| Organizer dashboard, attendee management, CSV export | Implemented | `astra/admin.py`, `templates/admin/` |
| Multiple events with independent data, links and staff access | Implemented | `astra/events.py`, `astra/auth.py` |
| Capacity, registration windows, event states | Implemented | `astra/events.py` (`state`) |
| Lost-ticket recovery | Implemented | `public.find_ticket` |
| Data Privacy Act consent record | Implemented | `registry.register` (`consent_at`, `consent_version`) |
| Organizer accounts and team management | Implemented | `astra/auth.py`, `admin.team` |
| Delivery log and retry queue for email | Implemented | `astra/mailq.py`, `templates/admin/email.html` |

### 2.2 Placeholder and unfinished content

No placeholder content, mock data or disabled controls were found in the code. One item in production data is a placeholder: the event created by the migration (section 7, issue A-01).

### 2.3 Features that could not be confirmed as functional

None of the implemented features were found to be non-functional. Two behaviors are implemented but depend on environments the audit could not reach, and are therefore listed as unverified in section 6.

## 3. Functional assessment

### 3.1 Workflows

| Workflow | Method | Result |
|---|---|---|
| Register with valid details | Test suite; browser at 360 px | Passes; ticket shown immediately; values stored normalized |
| Register with errors | Test suite; browser | Server returns 422 with field messages; typed values retained; focus moves to the error summary |
| Email typo (`gmial.com`) | Test suite; browser | Hint shown on field blur; server blocks until the person confirms or accepts the suggestion |
| Five rapid submissions of one form | Script against the running server | One registration; all responses point to the same ticket |
| Last seat contested by six simultaneous requests | Test suite | Exactly one succeeds |
| Same email at two events | Test suite | Allowed; blocked within one event with a resend route |
| Ticket email delivery | Production | Four messages accepted by Gmail; arrival confirmed in the owner's inbox for each |
| Door scan, repeat scan, forged code, other event's ticket | Browser using the real QR decoder on ticket images | Green, amber, red and red verdicts respectively, each with a distinct message |
| Eight simultaneous scans of one ticket | Test suite | Seven report a duplicate, one admits |
| Undo, find by name, walk-in | Browser; test suite | Work; walk-in sends the ticket immediately |
| Offline scanning | Browser (simulated network loss) | Scan queued, marked "Saved, not verified", synchronized on reconnection; a permanently refused item no longer blocks the queue |
| Organizer isolation | Test suite | Another organizer's event routes return 404 for pages and APIs |
| Staff isolation | Browser; test suite | Staff PIN limits access to one event; scanning another event returns 404 |
| CSV export | Test suite | Cells beginning with `=`, `+`, `-` or `@` are prefixed with an apostrophe |
| Event cancellation and rescheduling notices | Test suite | One queued message per active registrant |

### 3.2 Validation and error handling

Input is validated on the server for every public and organizer form, and again in the browser for immediate feedback. Phone numbers are normalized to E.164, names retain accents and suffixes, and free text has control characters removed. Rate limits are stored in the database so they hold across serverless instances. Errors presented to users carry a plain-language message; server faults also show a short reference identifier that is also written to the log.

## 4. Technical assessment

### 4.1 Architecture

The application is a single Flask service with server-rendered templates and a small amount of vanilla JavaScript. The structure is conventional and consistent: modules are separated by responsibility (authentication, event rules, registration and check-in, email queue, ticket artifacts, time formatting, validation), routes are grouped into three blueprints, and the data layer presents one interface over SQLite and Postgres. No unused modules were found. Total application code is under 4,000 lines including the stylesheet, which keeps the system reviewable by one person.

### 4.2 Security

| Area | Finding |
|---|---|
| Secrets | None committed to the repository or its history. A search of all commits for credential patterns found only configuration names. Environment files are ignored by Git |
| Authentication | Passwords stored as salted hashes (Werkzeug). Sign-in attempts are rate-limited. Door PINs are hashed. Staff sessions end when the PIN changes |
| Authorization | Every organizer route and API resolves the event through the signed-in organizer; unknown or foreign events return 404 |
| Request forgery | CSRF token required on every state-changing request except the token-authenticated cron endpoint |
| Output encoding | Templates auto-escape; email HTML escapes every interpolated value; tested with script and attribute injection strings |
| Transport and headers | HTTPS enforced by the host with HSTS; strict Content-Security-Policy; frame embedding denied; referrer withheld |
| Personal data | Attendee lists are reachable only by authenticated organizers; door staff receive names and groups but not email addresses |
| Ticket secrecy | 144-bit random token; QR contains only the token; tickets are bound to one event |
| Residual risks | See issues A-06, A-08, A-12 and A-13 |

### 4.3 Defect found and corrected during the audit

Four rate-limit tests failed intermittently because the limiter counts in fixed fifteen-minute windows and a run that crossed a window boundary reset the counter. The application behaved as designed; the tests did not control time. The tests now freeze the clock (`frozen_window` fixture in `tests/conftest.py`). The full suite passes after the change.

### 4.4 Build and deployment

The project deploys with `vercel deploy --prod` or by pushing to `main` once the repository is connected. Builds completed in 12 to 17 seconds throughout the engagement. Command-line deployments occasionally failed with a transient network error and succeeded on retry.

### 4.5 Responsiveness

The stylesheet defines breakpoints at 1100, 900, 680 and 600 px. Measurements of horizontal overflow showed none at 640 px on the registration, ticket, door and home screens, none at 768 px on the home, event, staff sign-in and organizer sign-in screens, and none at 360 px on the screens exercised. Organizer screens behind sign-in were not measured at 768 px (issue A-16).

### 4.6 Performance

Server processing time under a 200-registration drill from a single IP was 25 ms median and 46 ms at the 95th percentile for event pages, and 58 ms median and 83 ms at the 95th percentile for registration posts. Total transfer for an event page is about 102 KiB. Cold starts are the principal performance concern: a request after an idle period took about 2.4 seconds on the server, and Lighthouse on simulated slow 3G recorded a first contentful paint of 8.3 s cold and 3.6 s warm.

## 5. User experience

A first-time attendee needs no instructions: the event page leads with the title, date and venue, the form has four labeled fields, and the ticket appears at once. Organizer screens follow a fixed pattern (event list, event overview, attendees, check-in) and use plain labels. The door screen is intended for use with a queue of people. It shows one large verdict, color plus an icon character and text, sound and vibration cues, and manual fallbacks.

Accessibility was checked with Lighthouse (100 on nine screens), keyboard traversal (skip link first, visible focus on every control), 200 percent zoom equivalence (no horizontal scrolling at 640 px) and touch-target sizing (44 px minimum on form controls and door buttons). Testing with a screen reader was not performed.

Points that could confuse a new organizer: the first sign-in uses the password set in the server environment, and a migrated installation presents a draft event with placeholder details until the organizer edits it. Both are covered in the user guide.

## 6. Verification not performed

The following items require devices, accounts or networks that were not available to the audit. Each should be checked by a person before a large event.

| Item | Reason it is open | How to verify |
|---|---|---|
| Camera scanning on a physical phone | Only image-based decoding with the same library was exercised | Open the door link on an Android phone and an iPhone; scan a ticket on a second phone at full and low brightness, and a printed ticket |
| Real loss of connectivity at the door | Simulated by overriding the browser's online state | Enable airplane mode during scanning; confirm the "Saved, not verified" banner and later synchronization |
| Email rendering in Gmail mobile, Outlook and Yahoo | Delivery to Gmail was confirmed; rendering was not inspected | Register with one address per provider and open the message on a phone |
| Sender and spam placement for the new sender address | Message arrival confirmed by the owner; header contents not inspected | Open the message headers in Gmail and confirm the `From` address |
| Link previews in Messenger and Telegram | Open Graph tags are present and tested; previews were not rendered | Paste an event link into a chat |
| Facebook Messenger in-app browser | Not available | Open the event link from within Messenger and register |
| Screen reader behavior | Not available | Walk through the registration form and ticket page with TalkBack or VoiceOver |
| Organizer screens at 768 px | Sign-in credentials could not be supplied to the browser tool without exposing them | Open the organizer screens in a tablet-sized window |
| Full test suite against Postgres after the multi-event rebuild | Direct connections to the hosted database timed out from the development machine; Postgres code paths were exercised through the staging drills | Run the suite against a scratch database (section 8.4 of the documentation) |

## 7. Issues

Severity definitions. High: prevents or endangers normal use. Medium: degrades an important workflow or carries operational risk. Low: limitation, inconvenience or technical debt. No high-severity issue is open.

| ID | Issue | Location | Severity | Impact | Recommended resolution |
|---|---|---|---|---|---|
| A-01 | Production has no published event. The only event is a draft created by the migration, with a start time equal to the migration time and an empty venue | Production `events` table | Medium | Public registration is unavailable; emails would show a placeholder date | Edit the event, set the real details, set Status to Published |
| A-02 | Scanner library is loaded from a public CDN (`unpkg.com`, version 2.3.8) | `templates/door.html`, CSP in `astra/__init__.py` | Medium | If the CDN is unreachable at the venue, camera scanning does not start; name search and manual entry still work | Copy the library into `astra/static/js/` and reference it locally; tighten the CSP accordingly |
| A-03 | Cold-start latency on serverless and a database that scales to zero | `vercel.json`, hosting plan | Medium | First request after idle takes several seconds | Keep an organizer dashboard open before doors open; for critical events use an always-on plan |
| A-04 | Email throughput limited by Gmail SMTP. The default cap is 90 messages per day for Gmail | `astra/mailq.py` (`daily_cap`) | Medium | Large registration bursts are delayed; tickets still display on screen | Use a transactional provider for events above roughly 80 registrants per day; set `MAIL_DAILY_LIMIT` |
| A-05 | Retry queue is drained by page views, dashboards, manual action and a once-daily cron | `vercel.json`, `astra/mailq.py` | Low | A failed ticket email may wait until someone triggers a send | Add an external scheduler that calls `/api/cron/email` every few minutes, or upgrade the plan for frequent cron |
| A-06 | Rate limiter uses fixed windows | `astra/db.py` (`hit`) | Low | Up to twice the configured count can pass across a window boundary | Acceptable for this use; use a sliding window if limits become security-critical |
| A-07 | No waiting list when an event is full | `astra/events.py` | Low | Interested people must check back | Add a waitlist table and promotion on cancellation |
| A-08 | No organizer action permanently deletes an attendee's data; cancellation retains the record | `astra/admin.py` | Low | Data subject deletion requests require manual database work | Add a documented delete action and a retention period |
| A-09 | Obsolete `settings` table and unused columns remain after migration | Production database | Low | None functionally; minor clutter | Drop in a later cleanup migration after backup |
| A-10 | `ADMIN_PASSWORD` seeds only the first owner; later changes to the variable are ignored | `astra/auth.py` (`bootstrap_owner`) | Low | An owner who forgets the password cannot recover it through the variable | Use the Account page; for lockout, update the hash in the database or add a recovery command |
| A-11 | A cancelled attendee who registers again sees the "already registered" page, and Find my ticket sends nothing to them | `astra/public.py` | Low | Confusing, though rare | Allow re-registration over a cancelled record |
| A-12 | Ticket tokens appear in URL paths | `astra/public.py` | Low | Tokens are visible in hosting request logs and browser history, which only the owner and the attendee access | Accept; do not share ticket links |
| A-13 | Web fonts load from Google Fonts | `templates/base.html` | Low | Falls back to system fonts if unreachable; appearance changes only | Self-host the two font families |
| A-14 | Events have a single owner; no co-organizer sharing | `astra/auth.py` | Low | A second organizer cannot manage the same event | Add an event-members table |
| A-15 | No continuous integration | Repository | Low | Tests run only when a developer runs them | Add a workflow that runs `pytest` on each push |
| A-16 | Organizer screens not measured at tablet width | See section 6 | Low | Layout defects, if any, are unknown | Check manually |
| A-17 | Vercel Deployment Protection is enabled for deployment-specific URLs | Vercel project settings | Informational | Preview and per-deployment URLs require a Vercel login; the production aliases are public | None required |

## 8. Deployment readiness

| Question | Assessment |
|---|---|
| Is production configured? | Yes. Database, secret key, base URL, owner credentials, mail credentials and cron secret are present |
| Are external dependencies accounted for? | Yes. Vercel (hosting), Neon (Postgres), Gmail SMTP (mail), unpkg and Google Fonts (static assets) |
| Does the build succeed? | Yes. The most recent production build completed and the health check reports the database reachable |
| Are deployments automated? | Yes. The Vercel project is connected to the GitHub repository; pushes to `main` deploy to production |
| Is email delivery configured? | Yes, using a dedicated Gmail account. Throughput limits apply (A-04) |
| What remains? | Publish an event (A-01), perform the device checks in section 6, and decide whether to resolve A-02 before the first live event |

The application can be used for a live event once A-01 is resolved and the camera and email checks in section 6 have been performed on the devices that will be used.
