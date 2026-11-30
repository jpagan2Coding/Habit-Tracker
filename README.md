# Habit Tracker

[![CI](https://github.com/jpagan2Coding/Habit-Tracker/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/jpagan2Coding/Habit-Tracker/actions/workflows/ci.yml)

A web application that helps users create, manage, and track daily habits and progress toward consistent routines.

**Course:** SSW555 — Agile Methods for Software Development  
**Institution:** Stevens Institute of Technology  
**Team:** Habit Builders  

## Team Members

| Name | GitHub |
| --- | --- |
| Miti Patel | [@MitiPatel205](https://github.com/MitiPatel205) |
| Mahima Jain | [@github-mahima](https://github.com/github-mahima) |
| Thys Vanderschoot | [@RegalTurtle](https://github.com/RegalTurtle) |
| Elizabeth Kirstein | [@ElizabethKirstein](https://github.com/ElizabethKirstein) |
| Ismael Fuentes | [@ToniFlamboni](https://github.com/ToniFlamboni) |
| Jaycen Pagan | [@jpagan2Coding](https://github.com/jpagan2Coding) |

## Running the App

Requires Python 3.9+ and [uv](https://github.com/astral-sh/uv).

```bash
uv sync
uv run python app.py
```

Then open [http://localhost:5000](http://localhost:5000).

## Optional Habit Completion Percentage

Edit a habit to enable its completion percentage and choose how many recent
frequency periods to include. Daily habits use days, weekly habits use weeks,
and monthly habits use months. A period only counts as complete when its target
is met; fully skipped periods, full-break periods, and the current unfinished
period are excluded from the percentage. This setting does not change the
habit's normal tracking.

## Push Reminder Setup

Reminders use Web Push and require HTTPS (except localhost), a browser that
supports Push API notifications, and a minute-based worker or cron job. Keep
these values in the server environment; never expose the private key:

```text
VAPID_PUBLIC_KEY=<public key>
VAPID_PRIVATE_KEY=<private key or path to a PEM file>
VAPID_SUBJECT=mailto:admin@example.com
```

Run the reminder worker once per minute:

```bash
uv run python reminders.py
```

The web app does not run this worker automatically. If it is not running,
reminders will not be added to the bell or sent as push notifications. On
Windows, configure Task Scheduler to run the command every minute from the
repository directory while the app is deployed.

The worker sends reminders only on each habit's scheduled days, skips habits
that are on a break, uses the saved browser time zone, and stores delivery
keys in MongoDB to prevent duplicates. Every due reminder is also stored in the dashboard Notification
Center, even when browser push permission is denied or unsupported.

## Streaks

The Dashboard's **Current Streak** panel shows one habit at a time. Flip
through habits with the arrow buttons, the ← → keys, or a swipe. Each habit's
History page shows its current and longest streak.

A streak counts **consecutive days, weeks, or months** (matching the habit's
frequency) in which the habit's target was reached:

- Reaching the target for a day, week, or month adds 1.
- A missed day, week, or month (target not reached) resets the streak to 0.
  This includes an "overdue" habit: the late check-in starts a new streak.
- Skipped days and breaks neither break nor extend a streak.
- The current day, week, or month only counts once its target is reached. While
  it's still in progress it doesn't break the streak.
- Weeks run Monday–Sunday and months are calendar months, the same periods used
  by the Summary page and Today's Habits.

Streaks are recalculated from the saved completion history on every page load.
Completing, undoing, or back-filling a check-in for an earlier date updates the
streak straight away. The rule lives in `progress.py` (`habit_periods`,
`streaks`, `habit_streak`) and is shared by the Dashboard, History, and Summary
pages.

On the Summary page, **Reset progress** clears a habit's saved completion and
skip history after confirmation. The habit and its settings remain unchanged;
streak and completion metrics start fresh from the reset date.

## App Passcode

Users can lock the app with a passcode from **Settings → App passcode**. The
passcode is hashed and kept only on the machine running the app, in
`instance/local_passcodes.sqlite3` (or the file set by `PASSCODE_DB_PATH`). It
is never stored in MongoDB.

## Running Tests

```bash
uv run pytest -v
```

## Development Workflow

- Create a feature branch for each user story.
- Add or update automated tests for feature changes.
- Run `uv run pytest -v` before pushing changes.
- Open a Pull Request to `main`.
- Wait for review and successful CI checks before merging.
