"""The monthly usage report counts the users who signed up for calendar events from the Participation rows (plan
participation-fold-in P1.6), on stored events and rows as the fold left them."""
from unittest import mock

with mock.patch("dotenv.load_dotenv"):  # never load a developer's real env file
    from migrations.usage_report import calendar_participation

NOW = "2026-11-25T10:00:00+00:00"


def _event(event_id, *, calendar=True, **fields):
    out = {"id": event_id, "account_id": "acc1", "workspace_id": "ws1", "type": "training", "category": "training",
           "has_details": True, "start_at": "2026-10-02T23:00:00+00:00", "updated_at": NOW, **fields}
    if calendar:
        out["calendar_event_id"] = event_id
    return out


def _row(event_id, uid, name, **fields):
    return {"id": f"{event_id}#{uid}", "event_id": event_id, "user_id": uid, "name": name, "account_id": "acc1",
            "workspace_id": "ws1", **fields}


# Stored events: sign-ups, a user who withdrew and keeps recorded data (u3: attended, rsvp no), an event without
# details (sign-ups only), an event off the calendar and one with nobody.
EVENTS = [
    _event("e1"),
    _event("e2"),
    _event("e3", has_details=False, type="other", category="other"),
    _event("e4", calendar=False),
    _event("e5"),
]
ROWS = [
    _row("e1", "u1", "Ana", rsvp="yes", attended=True, goals=2),
    _row("e1", "u2", "Beto", rsvp="yes", attended=True),
    _row("e1", "u6", "Fede", rsvp="yes", attended=True),
    _row("e1", "u3", "Caro", rsvp="no", attended=True, goals=1, late=True),
    _row("e2", "u1", "Ana", rsvp="yes", attended=True),
    _row("e3", "u2", "Beto", rsvp="yes"),
    _row("e4", "u4", "Dani", rsvp="yes", attended=True),
]


def calendar_events(events):
    return [e for e in events if e.get("calendar_event_id")]


def test_the_counts_from_the_rows():
    events, users = calendar_participation(calendar_events(EVENTS), ROWS)
    assert events == 3  # e1, e2, e3: e4 is off the calendar, e5 has nobody
    assert users == {"u1": "Ana", "u2": "Beto", "u6": "Fede"}  # u3 withdrew, u4 is on e4 only


def test_only_sign_ups_of_users_on_calendar_events_count():
    events = [{"id": "e1", "calendar_event_id": "e1"}, {"id": "e2", "calendar_event_id": "e2"}]
    rows = [
        {"event_id": "e1", "user_id": "u1", "name": "Ana", "rsvp": "yes"},
        {"event_id": "e1", "user_id": "u2", "name": "Beto", "rsvp": "no", "attended": True, "goals": 1},  # withdrew
        {"event_id": "e1", "user_id": "u3", "name": "Caro", "attended": True},                   # never answered
        {"event_id": "e1", "user_id": "guest#r1", "guest": True, "name": "Invitado", "called_up": True},
        {"event_id": "e1", "user_id": "guest#r2", "name": "Invitado Dos", "rsvp": "yes"},        # guest by its id
        {"event_id": "e2", "user_id": "u4", "rsvp": "yes", "source": "lineup"},                  # old call-up row
        {"event_id": "e9", "user_id": "u5", "name": "Fuera", "rsvp": "yes"},                     # not on the calendar
        {"event_id": "e2", "user_id": "u1", "name": "Ana", "rsvp": "yes"},
    ]
    assert calendar_participation(events, rows) == (2, {"u1": "Ana"})
    assert calendar_participation([], rows) == (0, {})
