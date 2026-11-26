"""The monthly usage report counts the users who signed up for calendar events from the Participation rows (plan
participation-fold-in P1.6): the SAME counts the old count over the events' `participants` maps gave, checked on
stored events folded into rows by the P0 fold."""
import copy
from unittest import mock

with mock.patch("dotenv.load_dotenv"):  # never load a developer's real env file
    from migrations.usage_report import calendar_participation

from migrations.participation_fold import fold_model

NOW = "2026-11-25T10:00:00+00:00"


def _entry(uid, name, **fields):
    """An old attendance entry of the event maps (the shape the fold reads)."""
    return {"id": uid, "name": name, "approved": True, "late": False, "yellowCard": False, "redCard": False,
            "mvp": False, "goals": 0, "assists": 0, "avatarUrl": None, "guests": 1, **fields}


def _event(event_id, *, calendar=True, **maps):
    out = {"id": event_id, "account_id": "acc1", "workspace_id": "ws1", "type": "training", "category": "training",
           "has_details": True, "start_at": "2026-10-02T23:00:00+00:00", "updated_at": NOW, **maps}
    if calendar:
        out["calendar_event_id"] = event_id
    return out


# Stored events as before the fold: sign-ups, a user who withdrew and keeps recorded data (u3: an attendance entry,
# no sign-up), an event without details (sign-ups only), an event off the calendar and one with nobody.
STORED = [
    _event("e1", participants={"u1": "Ana", "u2": "Beto", "u6": "Fede"},
           bookers={"u1": _entry("u1", "Ana", goals=2), "u2": _entry("u2", "Beto"),
                    "u3": _entry("u3", "Caro", goals=1, late=True), "u6": _entry("u6", "Fede")}),
    _event("e2", participants={"u1": "Ana"}, bookers={"u1": _entry("u1", "Ana")}),
    {**_event("e3", participants={"u2": "Beto"}), "has_details": False, "type": "other", "category": "other"},
    _event("e4", calendar=False, participants={"u4": "Dani"}, bookers={"u4": _entry("u4", "Dani")}),
    _event("e5", participants={}, bookers={}),
]


def folded(events):
    """The events and rows after the P0 fold (default decisions)."""
    plan = fold_model.build(copy.deepcopy(events), {}, [], {}, NOW)
    by_id = {e["id"]: dict(e) for e in events}
    for write in plan.event_writes:
        by_id[write["id"]].update(write["set"])
    rows = {event_id: [] for event_id in by_id}
    for target in plan.targets.values():
        rows[target["event_id"]].append(target)
    return by_id, rows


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
    events, rows = folded(STORED)
    on_calendar = calendar_events(STORED)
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
