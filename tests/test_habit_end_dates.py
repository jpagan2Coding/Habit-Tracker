from datetime import date, datetime, timezone

import pytest

from app import (
    _parse_end_date,
    _parse_habit_file,
    is_due_today,
    is_habit_inactive,
)
from progress import calculate_overall_progress, habit_summary
from reminders import reminder_due

TODAY = date(2026, 11, 29)

VALID_HABIT = {
    "name": "Read a book",
    "description": "",
    "target": "1",
    "frequency": "daily",
    "start_date": "2026-11-29",
}


def make_habit(**changes):
    return {
        "name": "Read a book",
        "target": 1,
        "frequency": "daily",
        "user_email": "person@example.com",
        "created_at": datetime(2026, 11, 23, tzinfo=timezone.utc),
        "start_date": "2026-11-23",
        "completed_dates": [],
        **changes,
    }


@pytest.fixture(autouse=True)
def fixed_date(monkeypatch):
    monkeypatch.setattr("app.current_app_date", lambda: TODAY)


# End date validation


def test_blank_end_date_is_allowed():
    assert _parse_end_date("", "2026-11-29", TODAY) == (None, None)


def test_valid_end_date_is_accepted():
    assert _parse_end_date(
        "2026-12-05", "2026-11-29", TODAY
    ) == ("2026-12-05", None)


@pytest.mark.parametrize(
    "end_date",
    ["invalid", "2026-11-28"],
)
def test_invalid_end_date_is_rejected(end_date):
    _, error = _parse_end_date(end_date, "2026-11-29", TODAY)
    assert error is not None


def test_end_date_cannot_precede_start_date():
    _, error = _parse_end_date("2026-12-01", "2026-12-05", TODAY)
    assert error is not None


def test_existing_past_end_date_can_be_retained():
    assert _parse_end_date(
        "2026-11-28",
        "2026-11-23",
        TODAY,
        current="2026-11-28",
    ) == ("2026-11-28", None)


# Habit creation


def test_create_form_contains_end_date(authenticated_client):
    response = authenticated_client.get("/habit-tracker")

    assert response.status_code == 200
    assert b'name="end_date"' in response.data


def test_create_habit_with_end_date(authenticated_client, habits):
    response = authenticated_client.post(
        "/habit-tracker",
        data={**VALID_HABIT, "end_date": "2026-12-05"},
    )

    assert response.status_code == 302
    habit = habits.find_one({"name": "Read a book"})
    assert habit["end_date"] == "2026-12-05"


def test_create_habit_without_end_date(authenticated_client, habits):
    response = authenticated_client.post(
        "/habit-tracker", data=VALID_HABIT
    )

    assert response.status_code == 302
    habit = habits.find_one({"name": "Read a book"})
    assert habit.get("end_date") is None


def test_create_rejects_invalid_end_date(authenticated_client, habits):
    response = authenticated_client.post(
        "/habit-tracker",
        data={**VALID_HABIT, "end_date": "2026-11-28"},
    )

    assert response.status_code == 400
    assert habits.count_documents({}) == 0


# Habit editing


def edit_habit(client, habit_id, **changes):
    client.get(f"/habits/{habit_id}/edit")

    with client.session_transaction() as session:
        token = session["habit_form_token"]

    return client.post(
        f"/habits/{habit_id}/edit",
        data={
            **VALID_HABIT,
            "start_date": "2026-11-23",
            "csrf_token": token,
            **changes,
        },
    )


def test_edit_habit_end_date(authenticated_client, habits):
    habit_id = habits.insert_one(
        make_habit(end_date="2026-12-01")
    ).inserted_id

    response = edit_habit(
        authenticated_client, habit_id, end_date="2026-12-10"
    )

    assert response.status_code == 302
    assert habits.find_one({"_id": habit_id})["end_date"] == "2026-12-10"


def test_clear_end_date_reactivates_habit(authenticated_client, habits):
    habit_id = habits.insert_one(
        make_habit(end_date="2026-11-28")
    ).inserted_id

    response = edit_habit(authenticated_client, habit_id, end_date="")

    assert response.status_code == 302

    saved = habits.find_one({"_id": habit_id})
    assert saved.get("end_date") is None
    assert not is_habit_inactive(saved, TODAY)


# Habit activity and dashboard status


def test_habit_is_active_on_end_date():
    habit = make_habit(end_date=TODAY.isoformat())

    assert is_due_today(habit, TODAY)
    assert not is_habit_inactive(habit, TODAY)


def test_habit_is_inactive_after_end_date():
    habit = make_habit(end_date="2026-11-28")

    assert not is_due_today(habit, TODAY)
    assert is_habit_inactive(habit, TODAY)


def test_habit_without_end_date_remains_active():
    assert is_due_today(make_habit(), TODAY)


def test_ended_habit_displays_inactive(authenticated_client, habits):
    habits.insert_one(
        make_habit(name="Ended habit", end_date="2026-11-28")
    )

    html = authenticated_client.get("/dashboard").get_data(as_text=True)

    todays = html[html.index("Today's Habits"):html.index("All My Habits")]
    all_habits = html[html.index("All My Habits"):]

    assert "Ended habit" not in todays
    assert "Ended habit" in all_habits
    assert "Inactive" in all_habits


def test_ended_habit_cannot_be_completed(authenticated_client, habits):
    habit_id = habits.insert_one(
        make_habit(end_date="2026-11-28")
    ).inserted_id

    with authenticated_client.session_transaction() as session:
        session["habit_form_token"] = "test-token"

    response = authenticated_client.post(
        f"/habits/{habit_id}/complete",
        data={"csrf_token": "test-token"},
    )

    assert response.status_code == 409
    assert habits.find_one({"_id": habit_id})["completed_dates"] == []


# Progress and reminder behavior


def test_progress_excludes_days_after_end_date():
    habit = make_habit(
        end_date="2026-11-25",
        completed_dates=[
            "2026-11-23",
            "2026-11-24",
            "2026-11-25",
        ],
    )

    result = calculate_overall_progress(
        [habit], end_date=TODAY, period_days=7
    )

    assert result["scheduled"] == 3
    assert result["completed"] == 3
    assert result["percentage"] == 100


def test_streak_is_preserved_after_end_date():
    habit = make_habit(
        end_date="2026-11-25",
        completed_dates=[
            "2026-11-23",
            "2026-11-24",
            "2026-11-25",
        ],
    )

    result = habit_summary(habit, TODAY)

    assert result["current_streak"] == 3
    assert result["longest_streak"] == 3


def test_no_reminder_after_end_date():
    habit = make_habit(
        end_date="2026-11-28",
        reminder_enabled=True,
        reminder_time="08:00",
        reminder_timezone="UTC",
    )

    assert reminder_due(
        habit, datetime(2026, 11, 29, 8, tzinfo=timezone.utc)
    ) is None


def test_reminder_allowed_on_end_date():
    habit = make_habit(
        end_date="2026-11-29",
        reminder_enabled=True,
        reminder_time="08:00",
        reminder_timezone="UTC",
    )

    assert reminder_due(
        habit, datetime(2026, 11, 29, 8, tzinfo=timezone.utc)
    ) == "2026-11-29:08:00"


# Export and import


def test_export_preserves_end_date(authenticated_client, habits):
    habit_id = habits.insert_one(
        make_habit(end_date="2026-11-25")
    ).inserted_id

    response = authenticated_client.get(f"/habits/{habit_id}/export")

    assert response.status_code == 200

    restored = _parse_habit_file(response.data)

    assert restored["end_date"] == "2026-11-25"
    assert restored["start_date"] == "2026-11-23"
    assert is_habit_inactive(restored, TODAY)


def test_export_preserves_lifecycle_and_goal_settings(
    authenticated_client, habits
):
    habit = make_habit(
        target=2,
        initial_target=1,
        target_history=[
            {"effective_date": "2026-11-26", "target": 2}
        ],
        end_date="2026-12-05",
        completed_dates=[
            "2026-11-23",
            "2026-11-24",
            "2026-11-25",
        ],
    )

    habit_id = habits.insert_one(habit).inserted_id

    response = authenticated_client.get(f"/habits/{habit_id}/export")

    assert response.status_code == 200

    restored = _parse_habit_file(response.data)

    assert restored["end_date"] == habit["end_date"]
    assert restored["initial_target"] == habit["initial_target"]
    assert restored["target_history"] == habit["target_history"]
    assert restored["completed_dates"] == habit["completed_dates"]
