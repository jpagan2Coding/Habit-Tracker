"""Overall habit progress calculations.

The existing habit schema records completed dates, so those dates remain
supported. Newer records may use ``completion_history`` entries shaped like
``{"date": "YYYY-MM-DD", "status": "completed"}``.

An occurrence is scheduled on every day for daily habits, every seventh day
anchored to the habit creation date for weekly habits, and the matching day
of each month for monthly habits (clamped to the last day when needed).
``target`` is the number of occurrences in each frequency cycle. Completed
occurrences count toward the numerator. Skipped, missed, and undone statuses
remain in the denominator and count as incomplete; an undone record supersedes
an earlier completion for the same date.

Habits can be put on a break. Each break is stored in the habit's ``breaks``
list as ``{"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"}`` (both days included,
UTC dates like ``completed_dates``). Days on a break are neutral: they drop out
of the schedule unless the habit was completed anyway, so a break never lowers
progress and never breaks a streak.
"""

from calendar import monthrange
from datetime import date, datetime, timedelta
from math import ceil

VALID_PROGRESS_PERIODS = (7, 30, 90)
COMPLETION_STATUSES = {"completed", "skipped", "missed", "undone"}

SET_DAY_FREQUENCIES = ("selected_days", "every_n_days")
WEEKDAY_NAMES = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")

def _as_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value[:10])
    return None

def habit_end_day(habit):
    """Return the last day a habit should be tracked."""
    return _as_date(habit.get("end_date"))

def _scheduled_dates(habit, start_date, end_date):
    habit_end = habit_end_day(habit)
    if habit_end is not None:
        end_date = min(end_date, habit_end)
    anchor = _as_date(habit.get("start_date")) or _as_date(habit.get("created_at")) or start_date
    reset_day = _as_date(habit.get("progress_reset_at"))
    first = max(start_date, anchor, reset_day or anchor)
    frequency = habit.get("frequency")
    current = first
    dates = []
    while current <= end_date:
        days_since_anchor = (current - anchor).days
        is_scheduled = (
            frequency == "daily"
            or frequency == "weekly"
            and days_since_anchor % 7 == 0
            or frequency == "monthly"
            and current.day == min(anchor.day, monthrange(current.year, current.month)[1])
            or frequency in SET_DAY_FREQUENCIES
            and is_habit_day(habit, current)
        )
        if is_scheduled:
            dates.append(current)
        current += timedelta(days=1)
    return dates


def is_scheduled_on(habit, on_date):
    """Return whether a habit has a scheduled occurrence on one date."""
    return bool(_scheduled_dates(habit, on_date, on_date))

def is_habit_day(habit, day):
    """Return whether ``day`` is one of the habit's own days.

    Only "selected days" and "every N days" habits skip days. Daily, weekly and
    monthly habits can be done on any day, so every day counts for them.
    """
    frequency = habit.get("frequency")

    if frequency == "selected_days":
        weekday = WEEKDAY_NAMES[day.weekday()]
        return weekday in (habit.get("frequency_days") or [])

    if frequency == "every_n_days":
        first_day = _start_day(habit)
        if first_day is None:
            return True
        interval = max(int(habit.get("frequency_interval") or 1), 1)
        days_since_start = (day - first_day).days
        return days_since_start >= 0 and days_since_start % interval == 0

    return True


def describe_frequency(habit):
    """Return a habit's frequency in words, like "weekly" or "every 3 days"."""
    frequency = habit.get("frequency") or "daily"

    if frequency == "selected_days":
        days = habit.get("frequency_days") or []
        short_names = [day[:3].capitalize() for day in WEEKDAY_NAMES if day in days]
        return ", ".join(short_names)

    if frequency == "every_n_days":
        interval = max(int(habit.get("frequency_interval") or 1), 1)
        if interval == 1:
            return "every day"
        return f"every {interval} days"

    return frequency

def current_break(habit, on_date):
    """Return the break that covers ``on_date``, or None when the habit isn't on one."""
    day = on_date.isoformat()
    for habit_break in habit.get("breaks") or []:
        start = habit_break.get("start")
        end = habit_break.get("end")
        if isinstance(start, str) and isinstance(end, str) and start <= day <= end:
            return habit_break
    return None


def _completion_counts(habit):
    counts = {}
    reset_day = _as_date(habit.get("progress_reset_at"))
    history = habit.get("completion_history") or []
    for record in history:
        if not isinstance(record, dict):
            continue
        record_date = _as_date(record.get("date"))
        if record_date is None or (reset_day and record_date < reset_day):
            continue
        status = record.get("status", "completed")
        if status not in COMPLETION_STATUSES:
            continue
        try:
            count = int(record.get("count", 1))
        except (TypeError, ValueError):
            count = 1
        counts[record_date] = count if status == "completed" else 0

    for completed_date in habit.get("completed_dates", []):
        parsed_date = _as_date(completed_date)
        if (
            parsed_date is not None
            and (reset_day is None or parsed_date >= reset_day)
            and parsed_date not in counts
        ):
            counts[parsed_date] = 1
    return counts


def completion_count_on(habit, on_date):
    """Return the number of completions for a particular date."""
    return max(_completion_counts(habit).get(on_date, 0), 0)


def target_on(habit, on_date):
    """Return the daily target effective on a date.

    Habits without target history retain their existing target behavior.
    Dated target changes currently apply only to daily habits.
    """
    current_target = max(int(habit.get("target") or 1), 1)

    if habit.get("frequency") != "daily":
        return current_target

    target = max(int(habit.get("initial_target") or current_target), 1)
    changes = sorted(
        habit.get("target_history") or [],
        key=lambda record: record["effective_date"],
    )

    for change in changes:
        effective_date = date.fromisoformat(change["effective_date"])
        if effective_date > on_date:
            break
        target = max(int(change["target"]), 1)

    return target


def goal_increase_suggestion(habit, today):
    """Suggest a daily target increase after seven successful prior days.

    This calculation never modifies the habit. Today is excluded from
    the success window. A decision starts a fresh qualification window.
    """
    if habit.get("frequency") != "daily":
        return None

    if habit.get("status", "active") != "active":
        return None
    end = habit_end_day(habit)
    if end is not None and end <= today:
        return None

    if current_break(habit, today):
        return None

    window_start = today - timedelta(days=7)
    window_end = today - timedelta(days=1)
    start_day = _start_day(habit)

    if start_day is None or start_day > window_start:
        return None

    last_decision = _as_date(habit.get("goal_suggestion_last_decision"))
    if last_decision is not None and window_start <= last_decision:
        return None

    history = habit.get("target_history") or []
    if any(date.fromisoformat(change["effective_date"]) > today for change in history):
        return None

    current_target = target_on(habit, today)
    counts = _completion_counts(habit)
    skipped_days = _skipped_dates(habit)

    day = window_start
    while day <= window_end:
        if current_break(habit, day):
            return None

        if day in skipped_days and not counts.get(day):
            return None

        if target_on(habit, day) != current_target:
            return None

        if counts.get(day, 0) < current_target:
            return None

        day += timedelta(days=1)

    return {
        "current_target": current_target,
        "suggested_target": current_target + 1,
        "effective_date": (today + timedelta(days=1)).isoformat(),
        "window_start": window_start.isoformat(),
        "window_end": window_end.isoformat(),
    }


def current_period_progress(habit, today):
    """Return completion progress for the current day, week, or month."""
    frequency = habit.get("frequency") or "daily"
    start = period_start(frequency, today)
    target = target_on(habit, today)
    counts = _completion_counts(habit)

    completed = sum(count for day, count in counts.items() if start <= day <= today)

    completed = min(completed, target)

    if completed >= target:
        status = "Complete"
    elif completed > 0:
        status = "In Progress"
    else:
        status = "Active"

    return {
        "completed": completed,
        "target": target,
        "percentage": round(completed / target * 100),
        "status": status,
    }


def calculate_overall_progress(habits, end_date=None, period_days=7):
    """Return scheduled, completed, and percentage values for a date period."""
    if period_days not in VALID_PROGRESS_PERIODS:
        raise ValueError("period_days must be one of 7, 30, or 90")

    end_date = end_date or date.today()
    start_date = end_date - timedelta(days=period_days - 1)
    scheduled = 0
    completed = 0

    for habit in habits:
        completion_counts = _completion_counts(habit)
        for occurrence_date in _scheduled_dates(habit, start_date, end_date):
            target = target_on(habit, occurrence_date)
            count = completion_counts.get(occurrence_date, 0)
            if not count and current_break(habit, occurrence_date):
                continue
            scheduled += target
            completed += min(count, target)

    percentage = round(completed / scheduled * 100) if scheduled else 0
    return {
        "period_days": period_days,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "scheduled": scheduled,
        "completed": completed,
        "percentage": percentage,
    }


# Per-habit summary metrics.
#
# A habit is measured in periods that match its frequency: days, Monday-start
# weeks, or calendar months (the same periods the "Today's Habits" list uses).
# A period is "met" once its target is reached. Team rule: a skipped day neither
# breaks nor extends a streak, so each skip lowers that period's target by one,
# and a period whose target was skipped away entirely is passed over. Days on a
# break are neutral too: the target shrinks with the share of the period spent on
# a break, and a period spent entirely on one is passed over. Nothing before a
# habit's start date counts. The current period never breaks a streak while it is
# still in progress.

PERIOD_UNITS = {"daily": "day", "weekly": "week", "monthly": "month"}


def period_start(frequency, day):
    """Return the first day of the day, week (Monday), or month containing ``day``."""
    if frequency == "weekly":
        return day - timedelta(days=day.weekday())
    if frequency == "monthly":
        return day.replace(day=1)
    return day


def _next_period_start(frequency, start):
    if frequency == "weekly":
        return start + timedelta(days=7)
    if frequency == "monthly":
        return (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    return start + timedelta(days=1)


def _frequency(habit):
    frequency = habit.get("frequency")
    return frequency if frequency in PERIOD_UNITS else "daily"


def _skipped_dates(habit):
    skipped = {_as_date(value) for value in habit.get("skipped_dates") or []}
    for record in habit.get("completion_history") or []:
        if isinstance(record, dict) and record.get("status") == "skipped":
            skipped.add(_as_date(record.get("date")))
    skipped.discard(None)
    reset_day = _as_date(habit.get("progress_reset_at"))
    if reset_day:
        skipped = {day for day in skipped if day >= reset_day}
    return skipped


def _start_day(habit):
    """The first day counted for progress, including a deliberate progress reset."""
    start_day = _as_date(habit.get("start_date")) or _as_date(habit.get("created_at"))
    reset_day = _as_date(habit.get("progress_reset_at"))
    if start_day is None:
        return reset_day
    if reset_day is None:
        return start_day
    return max(start_day, reset_day)


def _break_days(habit, start, end, counts):
    """Days from ``start`` to ``end`` spent on a break with nothing completed."""
    days = 0
    day = start
    while day <= end:
        if not counts.get(day) and current_break(habit, day):
            days += 1
        day += timedelta(days=1)
    return days


def _totals_by_period(frequency, day_counts):
    totals = {}
    for day, count in day_counts:
        key = period_start(frequency, day)
        totals[key] = totals.get(key, 0) + count
    return totals


def habit_periods(habit, today):
    """Return one entry per period, oldest first, up to the period containing ``today``.

    Periods start from the one the habit began in (its start date, or its
    creation date for older habits, or its earliest logged day if that is
    older). A habit whose start date is still ahead has no periods yet. Each
    entry has ``start``, ``end``, ``completed``, ``skipped``, ``target`` (lowered
    for days on a break), and a ``status`` of ``met``, ``missed``, ``skipped``
    (every needed occurrence was skipped), ``paused`` (the whole period was on a
    break), or ``in_progress`` (the current period, target not reached yet).
    """
    habit_end = habit_end_day(habit)
    has_ended = habit_end is not None and habit_end < today
    if has_ended:
        today = habit_end
    frequency = _frequency(habit)
    counts = _completion_counts(habit)
    recovered_periods = {
        _as_date(value) for value in habit.get("recovered_periods") or []
    }
    if habit_end is not None:
        counts = {
            day: count
            for day, count in counts.items()
            if day <= habit_end
        }
    # a completion replaces a skip on the same day
    skipped_days = {day for day in _skipped_dates(habit) if not counts.get(day)}
    if habit_end is not None:
        skipped_days = {
            day for day in skipped_days if day <= habit_end
        }
    completed_by_period = _totals_by_period(frequency, counts.items())
    skipped_by_period = _totals_by_period(frequency, ((day, 1) for day in skipped_days))

    logged_days = [day for day, count in counts.items() if count] + list(skipped_days)
    start_day = _start_day(habit) or today
    if start_day > today and not logged_days:
        return []
    first_day = min([start_day, today, *logged_days])
    start = period_start(frequency, first_day)
    current = period_start(frequency, today)

    periods = []
    while start <= current:
        next_start = _next_period_start(frequency, start)
        if not is_habit_day(habit, start):
            start = next_start
            continue
        end = next_start - timedelta(days=1)
        completed = completed_by_period.get(start, 0)
        skipped = skipped_by_period.get(start, 0)
        length = (next_start - start).days
        active_days = length - _break_days(habit, start, end, counts)
        target = target_on(habit, start)
        period_target = ceil(target * active_days / length)
        needed = period_target - skipped
        if completed and completed >= needed:
            status = "met"
        elif period_target == 0:
            status = "paused"
        elif needed <= 0:
            status = "skipped"
        elif start == current and not has_ended:
            status = "in_progress"
        else:
            status = "missed"
        periods.append(
            {
                "start": start,
                "end": end,
                "completed": completed,
                "skipped": skipped,
                "target": period_target,
                "status": status,
                "recovered": status == "missed" and start in recovered_periods,
            }
        )
        start = next_start
    return periods


def habit_completion_rate(habit, today, period_count=7):
    """Measure successful frequency periods, excluding skipped and unfinished periods."""
    try:
        period_count = int(period_count)
    except (TypeError, ValueError) as error:
        raise ValueError("period_count must be a positive whole number") from error
    if period_count < 1:
        raise ValueError("period_count must be a positive whole number")

    periods = habit_periods(habit, today)[-period_count:]
    counted = [period for period in periods if period["status"] in ("met", "missed")]
    completed = sum(period["status"] == "met" for period in counted)
    expected = len(counted)
    return {
        "period_count": period_count,
        "unit": PERIOD_UNITS[_frequency(habit)],
        "completed": completed,
        "expected": expected,
        "percentage": round(completed / expected * 100) if expected else None,
    }


def streaks(periods):
    """Return current and longest streaks, preserving recovered periods."""
    current = longest = 0
    for period in periods:
        if period["status"] == "met":
            current += 1
            longest = max(longest, current)
        elif period["status"] == "missed" and not period.get("recovered"):
            current = 0
    return current, longest

def streak_recovery_candidate(habit, today):
    """Return the most recent recoverable missed period, if one exists."""
    if habit.get("status", "active") in ("paused", "archived", "expired"):
        return None

    habit_end = habit_end_day(habit)
    if habit_end is not None and habit_end < today:
        return None

    if current_break(habit, today):
        return None

    periods = habit_periods(habit, today)
    ended_periods = [
        period for period in periods if period["end"] < today
    ]

    if not ended_periods:
        return None

    candidate = ended_periods[-1]

    if candidate["status"] != "missed" or candidate.get("recovered"):
        return None

    previous_streak, _ = streaks(ended_periods[:-1])

    if previous_streak == 0:
        return None

    return candidate["start"].isoformat()

def habit_streak(habit, today, recent_count=7):
    """Return one habit's current streak, for the Dashboard streak panel and history page.

    Uses the same periods and rule as the Summary page, so every page agrees:
    the streak counts consecutive days, weeks, or months (``unit``) in which the
    target was hit. A missed period resets it to 0. Skipped periods and breaks
    neither break nor extend it. The current period only adds to the streak once
    its target is met, and doesn't break it while still in progress.
    Because it's recalculated from the saved history every time, completing,
    undoing, or back-filling a check-in is reflected straight away.

    ``today_status`` is the current period's status (``met``, ``in_progress``,
    ``skipped`` or ``paused``), or None when the habit hasn't started.
    ``recent`` holds the last ``recent_count`` periods, oldest first.
    """
    periods = habit_periods(habit, today)
    current_streak, longest_streak = streaks(periods)
    start_day = _start_day(habit)
    return {
        "unit": PERIOD_UNITS[_frequency(habit)],
        "current_streak": current_streak,
        "longest_streak": longest_streak,
        "starts_on": start_day if not periods and start_day and start_day > today else None,
        "today_status": periods[-1]["status"] if periods else None,
        "recent": periods[-recent_count:],
        "recovery_candidate": streak_recovery_candidate(habit, today),
    }


def habit_summary(habit, today, period_days=7):
    """Return the streaks and completion rate shown for one habit on the summary page.

    ``has_history`` stays False until the habit has been logged at least once or
    one full period has gone by since it started; ``starts_on`` is set while the
    habit's start date is still ahead. The completion rate covers the
    periods overlapping the last ``period_days`` days: skipped occurrences count
    as incomplete (as in overall progress), days on a break don't count, and the
    current period only counts once its target is met, so an unfinished day or
    week isn't held against you.
    """
    if period_days not in VALID_PROGRESS_PERIODS:
        raise ValueError("period_days must be one of 7, 30, or 90")

    periods = habit_periods(habit, today)
    current_streak, longest_streak = streaks(periods)
    window_start = today - timedelta(days=period_days - 1)
    recent = [period for period in periods if period["end"] >= window_start]
    counted = [period for period in recent if period["status"] not in ("in_progress", "paused")]
    expected = sum(period["target"] for period in counted)
    completed = sum(min(period["completed"], period["target"]) for period in counted)

    start_day = _start_day(habit)
    return {
        "unit": PERIOD_UNITS[_frequency(habit)],
        "starts_on": start_day if not periods and start_day and start_day > today else None,
        "has_history": len(periods) > 1
        or any(period["completed"] or period["skipped"] for period in periods),
        "current_streak": current_streak,
        "longest_streak": longest_streak,
        "completed": completed,
        "expected": expected,
        "percentage": round(completed / expected * 100) if expected else None,
        "periods": recent,
    }


def build_habit_history(habit, today, *, overdue=False):
    """Return a habit's completion history, newest period first."""
    history = []

    status_labels = {
        "met": "Completed",
        "missed": "Missed",
        "skipped": "Skipped",
        "paused": "Paused",
        "in_progress": "In progress",
    }

    for period in reversed(habit_periods(habit, today)):
        status = period["status"]

        if status == "in_progress":
            if overdue:
                label = "Overdue"
            elif period["completed"] or period["skipped"]:
                label = "In progress"
            else:
                continue
        elif period.get("recovered"):
            label = "Recovered"
        else:
            label = status_labels[status]

        history.append(
            {
                "start": period["start"],
                "end": period["end"],
                "status": label,
                "completed": period["completed"],
                "skipped": period["skipped"],
                "target": period["target"],
            }
        )

    return history
