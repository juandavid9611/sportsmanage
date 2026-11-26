"""The monthly usage report counts the users who signed up for calendar events from the Participation rows (plan
participation-fold-in P1.6): the SAME counts the old count over the events' `participants` maps gave, checked on the
golden record folded into rows by the P0 fold."""
from unittest import mock

with mock.patch("dotenv.load_dotenv"):  # never load a developer's real env file
    from migrations.usage_report import calendar_participation

from tests.test_participation_compat import GOLDEN, folded


def old_count(events):
    """The old rule, on the events' maps (what usage_report.py did before the fold-in)."""
    users, with_participants = {}, 0
    for event in sorted(events, key=lambda e: e["id"]):  # the order the row count reads them
        participants = event.get("participants", {})
        if participants:
            with_participants += 1
            for uid, name in participants.items():
                users.setdefault(uid, name)
    return with_participants, users


def calendar_events(events):
    return [e for e in events if e.get("calendar_event_id")]


def test_the_counts_from_the_rows_are_the_counts_from_the_old_maps():
    events, rows = folded(GOLDEN["events"], GOLDEN["roster"])
    on_calendar = calendar_events(GOLDEN["events"])
    old_events, old_users = old_count(on_calendar)
    new_events, new_users = calendar_participation(calendar_events(events.values()),
                                                   [r for event_rows in rows.values() for r in event_rows])
    assert (new_events, new_users) == (old_events, old_users)  # the same users with the same names
    assert old_events == 3 and set(old_users) == {"u1", "u2", "u6"}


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
