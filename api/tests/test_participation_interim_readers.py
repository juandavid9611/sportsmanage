"""The interim old readers (plan participation-fold-in P1, until P1.5 ports them) count only attendance records:
since P1 writes sign-up-only, guest and call-up-only rows without `source`, `counts_as_attendance` must keep every
number identical to a fixture holding only the attendance rows. Reverting it to `is_booker_row` fails the
attendance-map and ParticipationReads tests here. InsightsService also filters with it, but its core already counts
only rows with `attended` true (core/insights.py), so its tests below pin the numbers rather than the filter."""
import pytest

from core.participation_legacy import bookers_by_event, counts_as_attendance, from_booker, is_booker_row
from services.participation_reads import ParticipationReads
from tests.test_insights_service import build, event, membership, row

NOW = "2026-11-25T10:00:00"
EVENT = {"id": "event_1", "account_id": "acc1"}
ATTENDANCE = [from_booker(EVENT, "u1", {"name": "Ana", "approved": True, "goals": 2}, NOW),
              from_booker(EVENT, "u2", {"name": "Beto", "approved": False}, NOW)]
NOT_ATTENDANCE = [  # what P1 writes besides attendance records
    {"id": "event_1#u3", "account_id": "acc1", "event_id": "event_1", "user_id": "u3", "name": "Caro",
     "rsvp": "yes"},                                                                    # sign-up only
    {"id": "event_1#guest#r2", "account_id": "acc1", "event_id": "event_1", "user_id": "guest#r2", "guest": True,
     "name": "Invitado", "roster_entry_id": "r2", "called_up": True, "goals": 5},       # guest
    {"id": "event_1#u7", "account_id": "acc1", "event_id": "event_1", "user_id": "u7", "roster_entry_id": "r7",
     "called_up": True, "goals": 1},                                                    # call-up only
]


def test_only_attendance_records_count():
    assert all(counts_as_attendance(r) for r in ATTENDANCE)
    assert not any(counts_as_attendance(r) for r in NOT_ATTENDANCE)
    assert all(is_booker_row(r) for r in NOT_ATTENDANCE)  # why the old rule is not enough
    assert not counts_as_attendance({**ATTENDANCE[0], "source": "lineup"})


def test_the_attendance_maps_rebuilt_from_rows_ignore_the_other_rows():
    assert bookers_by_event(ATTENDANCE + NOT_ATTENDANCE) == bookers_by_event(ATTENDANCE)


class Repo:
    def __init__(self, rows):
        self.rows = rows

    def list_by_account(self, account_id):
        return list(self.rows)


def goals_and_present(events):
    return (sum(int(b.get("goals") or 0) for e in events for b in e["bookers"].values()),
            sum(1 for e in events for b in e["bookers"].values() if b.get("approved")),
            sorted(u for e in events for u in e["bookers"]))


@pytest.mark.parametrize("mode", ["on", "shadow"])
def test_participation_reads_serve_the_same_numbers(mode):
    events = [{"id": "event_1", "bookers": bookers_by_event(ATTENDANCE)["event_1"]}]
    alerts = []
    mixed = ParticipationReads(Repo(ATTENDANCE + NOT_ATTENDANCE), mode=lambda: mode,
                               alert=lambda **kw: alerts.append(kw), clock=lambda: 0.0)
    pure = ParticipationReads(Repo(ATTENDANCE), mode=lambda: mode, alert=lambda **kw: None, clock=lambda: 0.0)
    assert mixed.read("t", "acc1", events, goals_and_present) == pure.read("t", "acc1", events, goals_and_present)
    assert mixed.read("t", "acc1", events, goals_and_present) == (2, 1, ["u1", "u2"])
    assert alerts == []


def _insights_rows():
    return [row("m1", "u1", goals=3), row("t1", "u1", late=True)]


def _extra_insights_rows():
    return [{"event_id": "m1", "user_id": "guest#r2", "guest": True, "name": "Invitado", "goals": 9,
             "called_up": True},
            {"event_id": "m1", "user_id": "u2", "name": "N-u2", "rsvp": "yes"},
            {"event_id": "t1", "user_id": "u2", "name": "N-u2", "rsvp": "yes"},
            {"event_id": "m1", "user_id": "u4", "roster_entry_id": "r4", "called_up": True, "goals": 4}]


@pytest.mark.parametrize("pillar", ["competitive", "training"])
def test_insights_numbers_are_the_same_with_the_other_rows(pillar):
    events = [event("m1", scores={"home": 3, "away": 1}), event("t1", "training")]
    outs = []
    for rows in (_insights_rows(), _insights_rows() + _extra_insights_rows()):
        svc, _, _, _ = build([membership("coach", "ws1")], events, rows)
        out = svc.get(pillar, user_id="c", account_id="acc1")
        out.pop("generatedAt")
        outs.append(out)
    assert outs[0] == outs[1]


def test_a_players_insights_are_the_same_with_the_other_rows():
    events = [event("m1", scores={"home": 3, "away": 1}), event("t1", "training")]
    outs = []
    for rows in ([row("m1", "me", goals=1)],
                 [row("m1", "me", goals=1), {"event_id": "t1", "user_id": "me", "rsvp": "yes"}]):
        svc, _, _, _ = build([membership("user")], events, rows, player=True)
        out = svc.get("training", user_id="me", account_id="acc1")
        out.pop("generatedAt")
        outs.append(out)
    assert outs[0] == outs[1]


def test_a_players_competitive_numbers_ignore_his_call_up_only_rows():
    events = [event("m1", scores={"home": 3, "away": 1}), event("m2", scores={"home": 0, "away": 1})]
    outs = []
    for rows in ([row("m1", "me", goals=1)],
                 [row("m1", "me", goals=1),
                  {"event_id": "m2", "user_id": "me", "roster_entry_id": "r1", "called_up": True, "goals": 4}]):
        svc, _, _, _ = build([membership("user")], events, rows, player=True)
        out = svc.get("competitive", user_id="me", account_id="acc1")
        out.pop("generatedAt")
        outs.append(out)
    assert outs[0] == outs[1] and outs[1]["cards"][0]["stats"]["goals"] == 1
