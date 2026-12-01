import json
from datetime import datetime, timezone

from reminders import NOTE_PREVIEW_LENGTH, reminder_note, send_due_reminders

OWNER_EMAIL = "person@example.com"
REMINDER_TIME = datetime(2026, 11, 3, 9, 30, tzinfo=timezone.utc)

VALID_HABIT = {
    "name": "Gym",
    "target": "1",
    "frequency": "daily",
}


def _add_reminder_habit(database, description=None):
    return (
        database["habits"]
        .insert_one(
            {
                "name": "Gym",
                "description": description,
                "frequency": "daily",
                "target": 1,
                "created_at": datetime(2026, 10, 1),
                "user_email": OWNER_EMAIL,
                "reminder_enabled": True,
                "reminder_time": "09:30",
                "reminder_timezone": "UTC",
            }
        )
        .inserted_id
    )


# adding notes on the habit creation screen


def test_create_form_has_notes_box(authenticated_client):
    html = authenticated_client.get("/habit-tracker").get_data(as_text=True)

    assert 'name="description"' in html
    assert "Notes (optional)" in html


def test_notes_are_saved_with_the_habit(authenticated_client, habits):
    response = authenticated_client.post(
        "/habit-tracker", data={**VALID_HABIT, "description": "Leg day, bring water"}
    )

    assert response.status_code == 302
    assert habits.find_one({"name": "Gym"})["description"] == "Leg day, bring water"


def test_habit_without_notes_is_still_created(authenticated_client, habits):
    response = authenticated_client.post("/habit-tracker", data={**VALID_HABIT, "description": ""})

    assert response.status_code == 302
    assert habits.find_one({"name": "Gym"})["description"] is None


# notes show on the dashboard


def test_notes_show_on_todays_habits(authenticated_client, habits):
    authenticated_client.post(
        "/habit-tracker", data={**VALID_HABIT, "description": "Leg day, bring water"}
    )

    html = authenticated_client.get("/dashboard").get_data(as_text=True)
    todays = html[html.index("Today's Habits") : html.index("All My Habits")]

    assert "Leg day, bring water" in todays


# notes show in notifications


def test_reminder_notification_includes_notes(mongo_client):
    database = mongo_client["Habit-Tracker_test"]
    habit_id = _add_reminder_habit(database, "Leg day, bring water")

    send_due_reminders(database, REMINDER_TIME)

    notification = database["notifications"].find_one({"habit_id": habit_id})
    assert notification["message"] == "Reminder: Gym is scheduled now. Note: Leg day, bring water"


def test_reminder_without_notes_is_unchanged(mongo_client):
    database = mongo_client["Habit-Tracker_test"]
    habit_id = _add_reminder_habit(database)

    send_due_reminders(database, REMINDER_TIME)

    notification = database["notifications"].find_one({"habit_id": habit_id})
    assert notification["message"] == "Reminder: Gym is scheduled now."


def test_push_notification_includes_notes(mongo_client, monkeypatch):
    database = mongo_client["Habit-Tracker_test"]
    _add_reminder_habit(database, "Leg day, bring water")
    database["push_subscriptions"].insert_one(
        {"user_email": OWNER_EMAIL, "subscription": {"endpoint": "https://push.example/1"}}
    )
    monkeypatch.setenv("VAPID_PUBLIC_KEY", "test-public-key")
    monkeypatch.setenv("VAPID_PRIVATE_KEY", "test-private-key")
    monkeypatch.setenv("VAPID_SUBJECT", "mailto:test@example.com")
    sent_payloads = []
    monkeypatch.setattr(
        "pywebpush.webpush", lambda **kwargs: sent_payloads.append(json.loads(kwargs["data"]))
    )

    assert send_due_reminders(database, REMINDER_TIME) == 1
    assert sent_payloads[0]["body"] == "Gym: Leg day, bring water"


def test_long_or_multiline_notes_are_shortened_for_notifications():
    long_note = "Stretch first.\n\n" + "Then run " * 40

    note = reminder_note({"description": long_note})

    assert len(note) <= NOTE_PREVIEW_LENGTH
    assert note.startswith("Stretch first. Then run")
    assert note.endswith("…")
    assert "\n" not in note


def test_short_notes_are_not_changed():
    assert reminder_note({"description": "  Leg day  "}) == "Leg day"
    assert reminder_note({"description": None}) == ""


# adding or changing notes by editing a

def _edit_token(client, habit_id):
    client.get(f"/habits/{habit_id}/edit")
    with client.session_transaction() as session:
        return session["habit_form_token"]


def test_notes_can_be_added_by_editing_a_habit(authenticated_client, habits):
    authenticated_client.post("/habit-tracker", data={**VALID_HABIT, "description": ""})
    habit_id = habits.find_one({"name": "Gym"})["_id"]

    edit_page = authenticated_client.get(f"/habits/{habit_id}/edit").get_data(as_text=True)
    assert "Notes (optional)" in edit_page

    authenticated_client.post(
        f"/habits/{habit_id}/edit",
        data={
            **VALID_HABIT,
            "description": "Leg day, bring water",
            "csrf_token": _edit_token(authenticated_client, habit_id),
        },
    )

    assert habits.find_one({"_id": habit_id})["description"] == "Leg day, bring water"


def test_notes_can_be_removed_by_editing_a_habit(authenticated_client, habits):
    authenticated_client.post(
        "/habit-tracker", data={**VALID_HABIT, "description": "Leg day, bring water"}
    )
    habit_id = habits.find_one({"name": "Gym"})["_id"]

    authenticated_client.post(
        f"/habits/{habit_id}/edit",
        data={
            **VALID_HABIT,
            "description": "",
            "csrf_token": _edit_token(authenticated_client, habit_id),
        },
    )

    assert habits.find_one({"_id": habit_id})["description"] is None


def test_edit_page_shows_existing_notes(authenticated_client, habits):
    authenticated_client.post(
        "/habit-tracker", data={**VALID_HABIT, "description": "Leg day, bring water"}
    )
    habit_id = habits.find_one({"name": "Gym"})["_id"]

    edit_page = authenticated_client.get(f"/habits/{habit_id}/edit").get_data(as_text=True)

    assert "Leg day, bring water" in edit_page


def test_reminder_uses_edited_notes(mongo_client):
    database = mongo_client["Habit-Tracker_test"]
    habit_id = _add_reminder_habit(database, "Leg day")
    database["habits"].update_one(
        {"_id": habit_id}, {"$set": {"description": "Arm day, bring gloves"}}
    )

    send_due_reminders(database, REMINDER_TIME)

    notification = database["notifications"].find_one({"habit_id": habit_id})
    assert notification["message"] == "Reminder: Gym is scheduled now. Note: Arm day, bring gloves"