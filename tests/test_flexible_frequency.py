import io
import re
from datetime import date, datetime, timedelta, timezone

import pytest

from app import _validate_completion_date, is_due_today, is_overdue
from progress import WEEKDAY_NAMES, calculate_overall_progress, habit_streak
from reminders import format_reminder_schedule, reminder_due

OWNER_EMAIL = "person@example.com"

# Mon 11/16 - Sun 11/22 2026
MONDAY = date(2026, 11, 16)
TUESDAY = date(2026, 11, 17)
WEDNESDAY = date(2026, 11, 18)
THURSDAY = date(2026, 11, 19)
FRIDAY = date(2026, 11, 20)

VALID_HABIT = {
    "name": "Gym",
    "description": "",
    "target": "1",
    "frequency": "daily",
}


def make_habit(frequency="selected_days", **fields):
    habit = {
        "name": "Gym",
        "frequency": frequency,
        "target": 1,
        "created_at": datetime(2026, 10, 1),
        "start_date": "2026-10-01",
        "completed_dates": [],
        "skipped_dates": [],
    }
    if frequency == "selected_days":
        habit["frequency_days"] = ["monday", "friday"]
    if frequency == "every_n_days":
        habit["frequency_interval"] = 3
        habit["start_date"] = "2026-11-16"
    habit.update(fields)
    return habit


def _edit_habit(client, habit_id, **changes):
    client.get(f"/habits/{habit_id}/edit")
    with client.session_transaction() as session:
        token = session["habit_form_token"]

    return client.post(
        f"/habits/{habit_id}/edit", data={**VALID_HABIT, "csrf_token": token, **changes}
    )


# choosing a frequency


def test_form_offers_every_frequency(authenticated_client):
    html = authenticated_client.get("/habit-tracker").get_data(as_text=True)

    for value in ("daily", "weekly", "selected_days", "every_n_days"):
        assert f'value="{value}"' in html
    assert "Selected days" in html
    assert "Every few days" in html
    assert 'name="frequency_days"' in html
    assert 'name="frequency_interval"' in html


def test_selected_days_habit_saves_its_days(authenticated_client, habits):
    response = authenticated_client.post(
        "/habit-tracker",
        data={**VALID_HABIT, "frequency": "selected_days", "frequency_days": ["friday", "monday"]},
    )

    assert response.status_code == 302
    habit = habits.find_one({"name": "Gym"})
    assert habit["frequency"] == "selected_days"
    assert habit["frequency_days"] == ["monday", "friday"]


def test_every_n_days_habit_saves_n(authenticated_client, habits):
    response = authenticated_client.post(
        "/habit-tracker",
        data={**VALID_HABIT, "frequency": "every_n_days", "frequency_interval": "3"},
    )

    assert response.status_code == 302
    habit = habits.find_one({"name": "Gym"})
    assert habit["frequency"] == "every_n_days"
    assert habit["frequency_interval"] == 3


@pytest.mark.parametrize("interval", ["", "0", "-1", "1.5", "abc", "366"])
def test_every_n_days_needs_a_positive_whole_number(authenticated_client, habits, interval):
    response = authenticated_client.post(
        "/habit-tracker",
        data={**VALID_HABIT, "frequency": "every_n_days", "frequency_interval": interval},
    )

    assert response.status_code == 400
    assert b"Enter how many days apart, as a whole number from 1 to 365." in response.data
    assert habits.count_documents({}) == 0


def test_selected_days_needs_at_least_one_day(authenticated_client, habits):
    response = authenticated_client.post(
        "/habit-tracker", data={**VALID_HABIT, "frequency": "selected_days"}
    )

    assert response.status_code == 400
    assert b"Choose at least one day for this habit." in response.data
    assert habits.count_documents({}) == 0


# due only on its own days


def test_selected_days_habit_is_due_only_on_its_days():
    habit = make_habit()

    assert is_due_today(habit, MONDAY)
    assert not is_due_today(habit, TUESDAY)
    assert not is_due_today(habit, WEDNESDAY)
    assert is_due_today(habit, FRIDAY)


def test_every_n_days_habit_is_due_every_n_days_from_its_start():
    habit = make_habit("every_n_days")

    assert is_due_today(habit, MONDAY)
    assert not is_due_today(habit, TUESDAY)
    assert not is_due_today(habit, WEDNESDAY)
    assert is_due_today(habit, THURSDAY)


def test_dashboard_lists_habit_only_on_its_days(authenticated_client, habits):
    today = datetime.now(timezone.utc).date()
    today_name = WEEKDAY_NAMES[today.weekday()]
    other_days = [day for day in WEEKDAY_NAMES if day != today_name]
    for name, days in (("Due today", [today_name]), ("Not today", other_days)):
        habits.insert_one(
            {**make_habit(frequency_days=days), "name": name, "user_email": OWNER_EMAIL}
        )

    html = authenticated_client.get("/dashboard").get_data(as_text=True)
    todays = html[html.index("Today's Habits") : html.index("All My Habits")]

    assert "Due today" in todays
    assert "Not today" not in todays


def test_days_off_do_not_count_against_progress():
    # due Mon and Fri, done both times: Tue-Thu don't count as missed
    habit = make_habit(completed_dates=["2026-11-16", "2026-11-20"])

    progress = calculate_overall_progress([habit], end_date=FRIDAY, period_days=7)

    assert progress["scheduled"] == 2
    assert progress["percentage"] == 100


def test_streak_carries_over_days_off():
    habit = make_habit(completed_dates=["2026-11-13", "2026-11-16", "2026-11-20"])

    assert habit_streak(habit, FRIDAY)["current_streak"] == 3


def test_reminders_go_out_only_on_its_days():
    habit = make_habit(reminder_enabled=True, reminder_time="08:00", reminder_timezone="UTC")

    assert reminder_due(habit, datetime(2026, 11, 16, 8, tzinfo=timezone.utc)) is not None
    assert reminder_due(habit, datetime(2026, 11, 17, 8, tzinfo=timezone.utc)) is None


def test_past_completion_must_be_on_one_of_its_days():
    habit = make_habit()

    assert _validate_completion_date("2026-11-16", habit, FRIDAY)[1] is None
    assert _validate_completion_date("2026-11-17", habit, FRIDAY) == (
        None,
        "Choose a day this habit is scheduled for.",
    )


# overdue habits carry over every day until they're done


def test_missed_overdue_habit_shows_up_every_day_until_done():
    habit = make_habit(when_missed="overdue")  # Monday was missed

    for day in (TUESDAY, WEDNESDAY, THURSDAY):
        assert is_due_today(habit, day)
        assert is_overdue(habit, day)


def test_completing_carried_over_habit_clears_it():
    habit = make_habit(when_missed="overdue", completed_dates=["2026-11-17"])

    assert is_due_today(habit, TUESDAY)  # still listed today, shown as done
    assert not is_overdue(habit, TUESDAY)
    assert not is_due_today(habit, WEDNESDAY)  # back to only its own days


def test_skipped_day_is_not_carried_over():
    habit = make_habit(when_missed="overdue", skipped_dates=["2026-11-16"])

    assert not is_due_today(habit, TUESDAY)
    assert not is_overdue(habit, TUESDAY)


def test_habit_set_to_count_as_missed_is_not_carried_over():
    habit = make_habit(when_missed="fail")

    assert not is_due_today(habit, TUESDAY)
    assert not is_overdue(habit, TUESDAY)


# changing the frequency later


def test_edit_can_switch_to_every_n_days_and_back(authenticated_client, habits):
    habit_id = habits.insert_one(
        {**make_habit("daily"), "target": 1, "user_email": OWNER_EMAIL}
    ).inserted_id

    response = _edit_habit(
        authenticated_client, habit_id, frequency="every_n_days", frequency_interval="2"
    )
    assert response.status_code == 302
    habit = habits.find_one({"_id": habit_id})
    assert habit["frequency"] == "every_n_days"
    assert habit["frequency_interval"] == 2

    response = _edit_habit(authenticated_client, habit_id, frequency="daily")
    assert response.status_code == 302
    habit = habits.find_one({"_id": habit_id})
    assert habit["frequency"] == "daily"
    assert habit["frequency_interval"] is None
    assert habit["completed_dates"] == []


def test_edit_form_shows_saved_days(authenticated_client, habits):
    habit_id = habits.insert_one({**make_habit(), "user_email": OWNER_EMAIL}).inserted_id

    html = authenticated_client.get(f"/habits/{habit_id}/edit").get_data(as_text=True)

    assert re.search(r'value="monday"\s+checked', html)
    assert not re.search(r'value="tuesday"\s+checked', html)


# showing the frequency


def test_frequency_shows_in_words(authenticated_client, habits):
    habits.insert_one({**make_habit(), "name": "Gym days", "user_email": OWNER_EMAIL})
    habits.insert_one({**make_habit("every_n_days"), "name": "Laundry", "user_email": OWNER_EMAIL})

    html = authenticated_client.get("/dashboard").get_data(as_text=True)

    assert "Mon, Fri" in html
    assert "every 3 days" in html
    assert "selected_days" not in html.split("All My Habits")[1]


def test_reminder_description_uses_its_days():
    habit = make_habit(reminder_time="08:00")

    assert format_reminder_schedule(habit) == "Mon, Fri at 8:00 AM"


# export and import keep the days and N


@pytest.mark.parametrize(
    ("fields", "saved"),
    [
        ({}, {"frequency_days": ["monday", "friday"]}),
        (
            {"frequency": "every_n_days", "frequency_interval": 4},
            {"frequency_interval": 4},
        ),
    ],
)
def test_export_and_import_keep_its_days(authenticated_client, habits, fields, saved):
    habit_id = habits.insert_one({**make_habit(), **fields, "user_email": OWNER_EMAIL}).inserted_id

    exported = authenticated_client.get(f"/habits/{habit_id}/export").data
    habits.delete_many({})
    response = authenticated_client.post(
        "/habits/import",
        data={"file": (io.BytesIO(exported), "Gym.habit")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 302
    imported = habits.find_one()
    assert imported["frequency"] == fields.get("frequency", "selected_days")
    for field, value in saved.items():
        assert imported[field] == value


def test_import_rejects_selected_days_without_days(authenticated_client, habits):
    habit_id = habits.insert_one({**make_habit(), "user_email": OWNER_EMAIL}).inserted_id
    exported = authenticated_client.get(f"/habits/{habit_id}/export").data
    broken = exported.replace(b"selected_days:monday,friday", b"selected_days:")
    habits.delete_many({})

    response = authenticated_client.post(
        "/habits/import",
        data={"file": (io.BytesIO(broken), "Gym.habit")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 400
    assert habits.count_documents({}) == 0


def test_daily_habit_export_is_unchanged(authenticated_client, habits):
    habit_id = habits.insert_one({**make_habit("daily"), "user_email": OWNER_EMAIL}).inserted_id

    exported = authenticated_client.get(f"/habits/{habit_id}/export").get_data(as_text=True)

    assert ",daily," in exported
    assert "daily:" not in exported


def test_every_n_days_pattern_over_a_week():
    # every 3 days from Monday lands on Thursday and the next Sunday
    habit = make_habit("every_n_days")
    due_days = [MONDAY + timedelta(days=offset) for offset in range(7)]

    assert [is_due_today(habit, day) for day in due_days] == [
        True,
        False,
        False,
        True,
        False,
        False,
        True,
    ]
