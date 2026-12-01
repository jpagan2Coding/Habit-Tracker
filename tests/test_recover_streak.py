"""Tests for recovering missed habit streaks."""

from datetime import date, timedelta

import pytest

from app import _get_streak_recovery_tokens
from progress import (
    habit_completion_rate,
    habit_streak,
    habit_summary,
    streak_recovery_candidate,
)

TODAY = date(2026, 11, 4)


def make_habit(frequency="daily", target=1, **fields):
    return {
        "name": "Read",
        "frequency": frequency,
        "target": target,
        "status": "active",
        "user_email": "person@example.com",
        "start_date": "2026-11-01",
        "completed_dates": [],
        "recovered_periods": [],
        **fields,
    }


# Daily streak recovery


def test_missed_daily_period_is_recoverable():
    habit = make_habit(
        completed_dates=["2026-11-01", "2026-11-02"],
    )

    assert habit_streak(habit, TODAY)["current_streak"] == 0
    assert streak_recovery_candidate(habit, TODAY) == "2026-11-03"


def test_recover_daily_streak():
    habit = make_habit(
        completed_dates=["2026-11-01", "2026-11-02"],
        recovered_periods=["2026-11-03"],
    )

    streak = habit_streak(habit, TODAY)

    assert streak["current_streak"] == 2
    assert streak["longest_streak"] == 2


def test_completion_after_recovery_extends_streak():
    habit = make_habit(
        completed_dates=[
            "2026-11-01",
            "2026-11-02",
            "2026-11-04",
        ],
        recovered_periods=["2026-11-03"],
    )

    assert habit_streak(habit, TODAY)["current_streak"] == 3


def test_recovery_does_not_change_completion_rate():
    habit = make_habit(
        completed_dates=["2026-11-01", "2026-11-02"],
    )

    before = habit_completion_rate(habit, TODAY)
    summary_before = habit_summary(habit, TODAY)

    habit["recovered_periods"] = ["2026-11-03"]

    after = habit_completion_rate(habit, TODAY)
    summary_after = habit_summary(habit, TODAY)

    assert before == after
    assert summary_before["percentage"] == summary_after["percentage"]
    assert summary_after["current_streak"] == 2
    assert len(habit["completed_dates"]) == 2


def test_recovered_period_does_not_count_as_completion():
    habit = make_habit(
        completed_dates=["2026-11-01", "2026-11-02"],
        recovered_periods=["2026-11-03"],
    )

    period = habit_streak(habit, TODAY)["recent"][-2]

    assert period["status"] == "missed"
    assert period["recovered"] is True
    assert period["completed"] == 0


# Weekly streak recovery


def test_recover_weekly_streak():
    habit = make_habit(
        frequency="weekly",
        target=2,
        start_date="2026-10-12",
        completed_dates=[
            "2026-10-13",
            "2026-10-15",
            "2026-10-20",
            "2026-10-22",
            "2026-10-27",
        ],
    )

    assert habit_streak(habit, TODAY)["current_streak"] == 0
    assert streak_recovery_candidate(habit, TODAY) == "2026-10-26"

    habit["recovered_periods"] = ["2026-10-26"]

    streak = habit_streak(habit, TODAY)

    assert streak["current_streak"] == 2
    assert streak["unit"] == "week"


# Monthly streak recovery


def test_recover_monthly_streak():
    habit = make_habit(
        frequency="monthly",
        start_date="2026-08-01",
        completed_dates=[
            "2026-08-05",
            "2026-09-05",
        ],
    )

    assert habit_streak(habit, TODAY)["current_streak"] == 0
    assert streak_recovery_candidate(habit, TODAY) == "2026-10-01"

    habit["recovered_periods"] = ["2026-10-01"]

    streak = habit_streak(habit, TODAY)

    assert streak["current_streak"] == 2
    assert streak["unit"] == "month"


# Flexible frequency recovery


def test_recover_selected_days_streak():
    habit = make_habit(
        frequency="selected_days",
        frequency_days=["monday", "friday"],
        start_date="2026-10-26",
        completed_dates=[
            "2026-10-26",
            "2026-10-30",
        ],
    )

    assert streak_recovery_candidate(habit, TODAY) == "2026-11-02"

    habit["recovered_periods"] = ["2026-11-02"]

    assert habit_streak(habit, TODAY)["current_streak"] == 2


def test_recover_every_n_days_streak():
    today = date(2026, 11, 2)

    habit = make_habit(
        frequency="every_n_days",
        frequency_interval=3,
        start_date="2026-10-25",
        completed_dates=[
            "2026-10-25",
            "2026-10-28",
        ],
    )

    assert streak_recovery_candidate(habit, today) == "2026-10-31"

    habit["recovered_periods"] = ["2026-10-31"]

    assert habit_streak(habit, today)["current_streak"] == 2


# Recovery eligibility


def test_cannot_recover_same_period_twice():
    habit = make_habit(
        completed_dates=["2026-11-01", "2026-11-02"],
        recovered_periods=["2026-11-03"],
    )

    assert streak_recovery_candidate(habit, TODAY) is None


def test_cannot_recover_completed_period():
    habit = make_habit(
        completed_dates=[
            "2026-11-01",
            "2026-11-02",
            "2026-11-03",
        ],
    )

    assert streak_recovery_candidate(habit, TODAY) is None


def test_cannot_recover_without_previous_streak():
    habit = make_habit()

    assert streak_recovery_candidate(habit, TODAY) is None


def test_cannot_recover_current_unfinished_period():
    habit = make_habit(
        completed_dates=[
            "2026-11-01",
            "2026-11-02",
            "2026-11-03",
        ],
    )

    assert streak_recovery_candidate(habit, TODAY) is None


def test_cannot_recover_two_consecutive_missed_periods():
    habit = make_habit(
        completed_dates=["2026-11-01"],
    )

    assert streak_recovery_candidate(habit, TODAY) is None


def test_skipped_period_does_not_require_recovery():
    habit = make_habit(
        completed_dates=["2026-11-01", "2026-11-02"],
        skipped_dates=["2026-11-03"],
    )

    assert streak_recovery_candidate(habit, TODAY) is None


@pytest.mark.parametrize("status", ["paused", "archived", "expired"])
def test_cannot_recover_inactive_habit(status):
    habit = make_habit(
        status=status,
        completed_dates=["2026-11-01", "2026-11-02"],
    )

    assert streak_recovery_candidate(habit, TODAY) is None


def test_cannot_recover_habit_past_end_date():
    habit = make_habit(
        end_date="2026-11-03",
        completed_dates=["2026-11-01", "2026-11-02"],
    )

    assert streak_recovery_candidate(habit, TODAY) is None


def test_cannot_recover_habit_on_break():
    habit = make_habit(
        completed_dates=["2026-11-01", "2026-11-02"],
        breaks=[
            {
                "start": "2026-11-04",
                "end": "2026-11-06",
            },
        ],
    )

    assert streak_recovery_candidate(habit, TODAY) is None

# Recovery token balance


def test_new_user_receives_five_recovery_tokens(client, mongo_client):
    response = client.post(
        "/register",
        data={
            "username": "recoveryuser",
            "email": "recovery@example.com",
            "password": "password123",
            "confirm_password": "password123",
        },
    )

    assert response.status_code == 302

    users = mongo_client["Habit-Tracker_test"]["users"]
    user = users.find_one({"email": "recovery@example.com"})

    assert user is not None
    assert user["streak_recovery_tokens"] == 5


def test_existing_user_defaults_to_five_recovery_tokens():
    user = {"email": "person@example.com"}

    assert _get_streak_recovery_tokens(user) == 5


@pytest.mark.parametrize("balance", [0, 1, 2, 3, 4, 5])
def test_existing_token_balance_is_preserved(balance):
    user = {"streak_recovery_tokens": balance}

    assert _get_streak_recovery_tokens(user) == balance


def test_missing_user_has_no_recovery_tokens():
    assert _get_streak_recovery_tokens(None) == 0


def test_future_earned_tokens_are_supported():
    user = {"streak_recovery_tokens": 8}

    assert _get_streak_recovery_tokens(user) == 8

# Recovery endpoint tests

CSRF = "test-recovery-csrf-token"


@pytest.fixture
def recovery_client(authenticated_client, monkeypatch):
    with authenticated_client.session_transaction() as session:
        session["habit_form_token"] = CSRF

    monkeypatch.setattr(
        "app.current_app_date",
        lambda: TODAY,
    )

    monkeypatch.setattr(
        "app._run_recovery_transaction",
        lambda db, operation: operation(None),
    )

    return authenticated_client


@pytest.fixture
def recovery_user(mongo_client):
    return mongo_client["Habit-Tracker_test"]["users"]


@pytest.fixture
def recoverable_habit(habits):
    habit = make_habit(
        completed_dates=[
            (TODAY - timedelta(days=3)).isoformat(),
            (TODAY - timedelta(days=2)).isoformat(),
        ],
    )

    return habits.insert_one(habit).inserted_id


def submit_recovery(client, habit_id, period="2026-11-03"):
    return client.post(
        f"/habits/{habit_id}/recover-streak",
        data={
            "csrf_token": CSRF,
            "period": period,
        },
    )

def test_successful_recovery(
    recovery_client, recoverable_habit, recovery_user, habits
):
    response = submit_recovery(
        recovery_client, recoverable_habit
    )

    assert response.status_code == 200

    data = response.get_json()

    assert data["current_streak"] == 2
    assert data["remaining_tokens"] == 4
    assert data["recovered_period"] == "2026-11-03"
    assert "4 recovery tokens remaining" in data["message"]

    user = recovery_user.find_one(
        {"email": "person@example.com"}
    )

    assert user["streak_recovery_tokens"] == 4

    habit = habits.find_one({"_id": recoverable_habit})

    assert habit["recovered_periods"] == ["2026-11-03"]
    assert len(habit["completed_dates"]) == 2


def test_recovery_deducts_from_existing_balance(
    recovery_client, recoverable_habit, recovery_user
):
    recovery_user.update_one(
        {"email": "person@example.com"},
        {"$set": {"streak_recovery_tokens": 3}},
    )

    response = submit_recovery(
        recovery_client, recoverable_habit
    )

    assert response.status_code == 200
    assert response.get_json()["remaining_tokens"] == 2


def test_tokens_are_shared_across_habits(
    recovery_client, recoverable_habit, habits
):
    second_habit = habits.insert_one(
        make_habit(
            name="Exercise",
            completed_dates=["2026-11-01", "2026-11-02"],
        )
    ).inserted_id

    first = submit_recovery(
        recovery_client, recoverable_habit
    )

    second = submit_recovery(
        recovery_client, second_habit
    )

    assert first.status_code == 200
    assert second.status_code == 200

    assert first.get_json()["remaining_tokens"] == 4
    assert second.get_json()["remaining_tokens"] == 3

def test_duplicate_recovery_does_not_deduct_another_token(
    recovery_client, recoverable_habit, recovery_user
):
    first = submit_recovery(
        recovery_client, recoverable_habit
    )

    second = submit_recovery(
        recovery_client, recoverable_habit
    )

    assert first.status_code == 200
    assert second.status_code == 409

    user = recovery_user.find_one(
        {"email": "person@example.com"}
    )

    assert user["streak_recovery_tokens"] == 4


def test_recovery_rejected_when_no_tokens_remain(
    recovery_client, recoverable_habit, recovery_user, habits
):
    recovery_user.update_one(
        {"email": "person@example.com"},
        {"$set": {"streak_recovery_tokens": 0}},
    )

    response = submit_recovery(
        recovery_client, recoverable_habit
    )

    assert response.status_code == 409

    habit = habits.find_one({"_id": recoverable_habit})

    assert habit["recovered_periods"] == []

    user = recovery_user.find_one(
        {"email": "person@example.com"}
    )

    assert user["streak_recovery_tokens"] == 0


def test_ineligible_recovery_does_not_deduct_token(
    recovery_client, recoverable_habit, recovery_user, habits
):
    habits.update_one(
        {"_id": recoverable_habit},
        {"$set": {"completed_dates": []}},
    )

    response = submit_recovery(
        recovery_client, recoverable_habit
    )

    assert response.status_code == 409

    user = recovery_user.find_one(
        {"email": "person@example.com"}
    )

    assert _get_streak_recovery_tokens(user) == 5


def test_stale_recovery_period_is_rejected(
    recovery_client, recoverable_habit, recovery_user
):
    response = submit_recovery(
        recovery_client,
        recoverable_habit,
        period="2026-11-02",
    )

    assert response.status_code == 409

    user = recovery_user.find_one(
        {"email": "person@example.com"}
    )

    assert _get_streak_recovery_tokens(user) == 5

def test_recovery_requires_login(client, recoverable_habit):
    response = submit_recovery(client, recoverable_habit)

    assert response.status_code == 401


def test_recovery_requires_valid_csrf(
    recovery_client, recoverable_habit
):
    response = recovery_client.post(
        f"/habits/{recoverable_habit}/recover-streak",
        data={
            "csrf_token": "invalid",
            "period": "2026-11-03",
        },
    )

    assert response.status_code == 400


def test_cannot_recover_another_users_habit(
    recovery_client, habits, recovery_user
):
    habit_id = habits.insert_one(
        make_habit(
            user_email="other@example.com",
            completed_dates=["2026-11-01", "2026-11-02"],
        )
    ).inserted_id

    response = submit_recovery(recovery_client, habit_id)

    assert response.status_code == 404

    user = recovery_user.find_one(
        {"email": "person@example.com"}
    )

    assert _get_streak_recovery_tokens(user) == 5

# Recovery UI tests


def test_dashboard_shows_recovery_token_balance(recovery_client):
    response = recovery_client.get("/dashboard")

    assert response.status_code == 200
    assert b'id="streak-recovery-balance"' in response.data
    assert b"5 tokens" in b" ".join(response.data.split())


def test_dashboard_shows_recovery_button_for_eligible_habit(
    recovery_client, recoverable_habit
):
    response = recovery_client.get("/dashboard")

    assert response.status_code == 200
    assert b"Recover Streak" in response.data
    assert (
        f"/habits/{recoverable_habit}/recover-streak".encode()
        in response.data
    )


def test_dashboard_hides_recovery_button_after_recovery(
    recovery_client, recoverable_habit
):
    response = submit_recovery(
        recovery_client, recoverable_habit
    )

    assert response.status_code == 200

    dashboard = recovery_client.get("/dashboard")

    assert b"4 tokens" in b" ".join(dashboard.data.split())
    assert b"habit-history-recovered" in dashboard.data
    assert (
        f'action="/habits/{recoverable_habit}/recover-streak"'.encode()
        not in dashboard.data
    )


def test_dashboard_hides_recovery_button_when_tokens_are_exhausted(
    recovery_client, recoverable_habit, recovery_user
):
    recovery_user.update_one(
        {"email": "person@example.com"},
        {"$set": {"streak_recovery_tokens": 0}},
    )

    response = recovery_client.get("/dashboard")

    assert b"No recovery tokens remaining." in response.data
    assert (
        f'action="/habits/{recoverable_habit}/recover-streak"'.encode()
        not in response.data
    )


def test_recovered_period_is_displayed_in_history(
    recovery_client, recoverable_habit
):
    response = submit_recovery(
        recovery_client, recoverable_habit
    )

    assert response.status_code == 200

    history = recovery_client.get(
        f"/habits/{recoverable_habit}/history"
    )

    assert history.status_code == 200
    assert b"Recovered" in history.data
    assert b"habit-history-recovered" in history.data


def test_recovery_tokens_are_not_restored_when_habit_is_deleted(
    recovery_client, recoverable_habit, recovery_user, habits
):
    response = submit_recovery(
        recovery_client, recoverable_habit
    )

    assert response.status_code == 200

    habits.delete_one({"_id": recoverable_habit})

    user = recovery_user.find_one(
        {"email": "person@example.com"}
    )

    assert _get_streak_recovery_tokens(user) == 4

