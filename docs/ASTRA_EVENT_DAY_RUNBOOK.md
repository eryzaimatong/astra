# ASTRA Event-Day Runbook

Preparation, operation and contingency procedures for an event

| | |
|---|---|
| Author | Eryza Mae Imatong |
| Version | 1.0 |
| Date | 28 November 2026 |

## 1. Roles and equipment

| Role | Responsibility |
|---|---|
| Event lead | Signs in as an organizer, keeps the event overview open, decides disputes, owns the door PIN |
| Door staff | Sign in with the door PIN, scan tickets and register walk-ins |
| Help desk | One person with a laptop who handles name searches, tickets that will not scan and cancellations |

Plan for at least two door phones and one additional phone as a spare. One phone handles roughly 60 arrivals per 30 minutes. Each phone needs a full battery, a power bank and a data connection that does not depend on the venue's wifi.

## 2. Twenty-four hours before

1. Open the event's Overview page. Confirm the date, time (Philippine Time), venue and map link, and that Status is Published.
2. Open Email delivery. The Failing count must be zero. If it is not, read the error shown for the failing messages and correct the cause, usually an expired mail password, before continuing.
3. On Overview, select New PIN (or Create PIN) for the event. Record the PIN on paper and give it only to the event lead and the door staff.
4. Open Attendees and select Export CSV. Store the file on two devices. It is the fallback attendee list if the service is unavailable.
5. If a reminder is wanted, use Email everyone. Each message counts against the daily sending limit shown on Email delivery.
6. Charge all door devices.

## 3. One hour before

1. Open the Overview page on a laptop and keep it open. This keeps the service and database responsive.
2. On each door phone, open the door link, enter the PIN and a station name such as Gate A, and select Open the scanner.
3. Select Start camera and allow camera access. Scan a test ticket, confirm the green Checked in result, then select Undo this check-in.
4. Open `/healthz` on the venue wifi and on mobile data. The response must contain `"db": "ok"`. If the wifi is unreliable, use mobile data.

## 4. Operating the door

Each scan produces one of the results below. The staff member acts on what the screen states.

| Result | Color | Action |
|---|---|---|
| Checked in | Green | Admit the person |
| Already checked in | Amber | The screen shows when and by whom. Compare the name with the person's identification. If a staff member scanned by mistake, that staff member selects Undo this check-in |
| Wrong event | Red | The ticket belongs to the event named on screen. Direct the person to that event |
| Not a valid ticket | Red | Search by name. If the person is registered, select Check in beside their name. Otherwise refer them to the help desk |
| Ticket revoked, Registration cancelled | Red | Do not admit. Refer the person to the event lead |
| Saved, not verified | Blue | No connection. See section 5.1 |

A person without a ticket, or with a phone that cannot display it, is found with Find by name, checked against identification, and admitted with Check in. A person who never registered is registered with Walk-in, which also emails their ticket.

## 5. Contingencies

### 5.1 Network unavailable

Door phones continue to accept scans and store them on the device. A banner states that scans are saved but not verified. Admit a person only if their ticket shows their name and the correct event. Record walk-ins on paper and add them when the connection returns. Stored scans are verified automatically on reconnection; check the log on each device afterwards for any that were refused.

### 5.2 Camera does not start

Check that the browser has permission to use the camera and that the address begins with `https://`. If the scanner library does not load, use Scan a photo or Find by name. The scanner library is retrieved from a public content network, so a venue that blocks it requires the manual methods.

### 5.3 Ticket email missing

The ticket is always available on screen and as a saved image. The person can use Find my ticket on the event page to receive it again, or the help desk can select Resend ticket on the attendee's record. If many emails are delayed, Email delivery shows whether the daily sending limit has been reached; queued messages are sent when it resets.

### 5.4 Incorrect event details

Select Edit event, correct the details and leave the notification option selected so that registrants are informed. Check Email delivery that the messages are sent.

### 5.5 Capacity reached

The event page shows Event full. If seats are released by cancellations, they become available automatically. To raise the limit, change Seats on Edit event.

## 6. After the event

1. Open Attendees, select the No-shows filter and export the list. Export the full CSV as the attendance record.
2. Compare the checked-in figure on Overview with the CSV.
3. Registration closes automatically when the event ends; no status change is required.
4. Create a new door PIN so that the old one cannot be reused.
5. Review Email delivery for messages that failed.
6. Keep the exported files only for as long as they are needed, in line with the privacy notice shown to participants.

## 7. Reference

| Item | Value |
|---|---|
| Public site | `https://astraeventapp.vercel.app` |
| Organizer sign-in | `/admin/login` |
| Door sign-in | `/e/<link name>/staff` |
| Health check | `/healthz` |
| Session length | 14 hours |
| Door PIN attempts | 10 per 15 minutes per network address, 30 per event |
| Email attempts per message | 5, at 2, 10, 30 and 120 minutes |
| Gmail daily cap (default) | 90 messages |
