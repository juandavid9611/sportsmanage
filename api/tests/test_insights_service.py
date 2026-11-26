import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from core.insights import ScopeError
from services.insights_service import InsightsService, UnknownPillar

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)


def ms(days_ago):
    return (NOW - timedelta(days=days_ago)).isoformat()


def event(tid, kind="match", days_ago=3, group="ws1", scores=None, details=True):
    t = {"id": tid, "type": kind, "start_at": ms(days_ago), "workspace_id": group}
    if details:
        t["has_details"] = True
    if scores is not None:
        t["scores"] = scores
    return t


def row(event, user, **kw):
    base = {"event_id": event, "user_id": user, "name": f"N-{user}", "attended": True, "late": False,
            "yellow_card": False, "red_card": False, "mvp": False, "goals": 0, "assists": 0}
    base.update(kw)
    return base


def membership(role="user", ws="ws1", status="active", account="acc1"):
    return {"role": role, "workspace_id": ws, "status": status, "account_id": account}


class FakeEvents:
    """The event repo: the account's events with a start in the window (the service filters again)."""
    def __init__(self, events):
        self.events = events
        self.calls = []

    def list_by_account_window(self, account_id, since, until):
        self.calls.append(account_id)
        return self.events


class FakeParticipations:
    def __init__(self, rows, allow_account=True):
        self.rows = rows
        self.allow_account = allow_account
        self.calls = []

    def list_by_user(self, user_id, account_id):
        self.calls.append(("user", user_id, account_id))
        if getattr(self, "leaky", False):
            return list(self.rows)
        return [r for r in self.rows if r["user_id"] == user_id]

    def list_by_account(self, account_id):
        if not self.allow_account:
            raise AssertionError("list_by_account must not be called for a player")
        self.calls.append(("account", account_id))
        return self.rows


class FakeUsers:
    """Mimics UserService.list_users: with `group`, returns every user with a membership ROW in that workspace
    (even a disabled one); `memberships` carries only the user's ACTIVE memberships in the account."""

    def __init__(self, users, allow=True):
        self.users = users
        self.allow = allow
        self.calls = []

    def list_users(self, account_id, *, group=None, include_disabled=False):
        if not self.allow:
            raise AssertionError("list_users must not be called for a player")
        self.calls.append({"account_id": account_id, "group": group, "include_disabled": include_disabled})
        return [{k: v for k, v in u.items() if k != "rows"} for u in self.users
                if group is None or group in u["rows"]]


class FakeMemberships:
    def __init__(self, memberships):
        self.memberships = memberships
        self.calls = []

    def get_user_account_memberships(self, user_id, account_id, include_workspaceless=False):
        self.calls.append((user_id, account_id))
        return self.memberships


def person(uid, name, active, disabled=()):
    return {"id": uid, "name": name, "memberships": [{"workspace_id": w, "role": "user"} for w in active],
            "rows": set(active) | set(disabled)}


USERS = [person("u1", "Ana", ["ws1"]), person("u2", "Beto", ["ws1"]), person("u3", "Cleo", ["ws2"]),
         person("u4", "Dani", ["ws2"], disabled=["ws1"])]


def build(memberships, events=None, rows=None, player=False, days_clock=NOW):
    events = events if events is not None else []
    rows = rows if rows is not None else []
    parts = FakeParticipations(rows, allow_account=not player)
    users = FakeUsers(USERS, allow=not player)
    mems = FakeMemberships(memberships)
    svc = InsightsService(FakeEvents(events), parts, users, mems, clock=lambda: days_clock)
    return svc, parts, users, mems


def test_migrated_events_without_details_never_count():
    events = [event("m1", scores={"home": 2, "away": 1}), event("cm_m2", scores={"home": 9, "away": 0}, details=False),
             event("cal_c3", scores={"home": 9, "away": 0}, details=False),
             event("new_match", scores={"home": 0, "away": 0}, details=False)]  # a competition match, no details
    svc, _, _, _m = build([membership("admin")], events, [])
    cards = {c["id"]: c for c in svc.get("competitive", user_id="a", account_id="acc1")["cards"]}
    assert cards["team_record"]["stats"]["played"] == 1


def test_player_competitive_only_own_numbers_and_no_leak():
    events = [event("m1", scores={"home": 2, "away": 1}), event("m2", scores={"home": 0, "away": 3})]
    rows = [row("m1", "me", goals=2, assists=1, mvp=True), row("m2", "other-user-id", name="Secret Name", goals=9),
            row("m1", "foreign-acct-id", name="Foreign Secret", goals=7)]
    svc, parts, users, _m = build([membership("user")], events, rows, player=True)
    parts.leaky = True   # list_by_user also returns other people's rows; the core must filter by user_id
    out = svc.get("competitive", user_id="me", account_id="acc1")
    assert out["scope"] == {"kind": "self", "workspaceIds": ["ws1"]}
    assert [c["id"] for c in out["cards"]] == ["player"]
    stats = out["cards"][0]["stats"]
    assert stats["goals"] == 2 and stats["assists"] == 1 and stats["mvp"] == 1 and stats["matchesPlayed"] == 1
    assert stats["matchesTotal"] == 2
    dumped = json.dumps(out)
    assert "other-user-id" not in dumped and "Secret Name" not in dumped
    assert "foreign-acct-id" not in dumped and "Foreign Secret" not in dumped
    assert "Ana" not in dumped and "Beto" not in dumped
    assert parts.calls == [("user", "me", "acc1")]
    assert users.calls == []


def test_player_training_card_is_attendance():
    events = [event("t1", "training"), event("t2", "training")]
    rows = [row("t1", "me", late=True), row("t2", "someone-else")]
    svc, parts, _, _m = build([membership("user")], events, rows, player=True)
    out = svc.get("training", user_id="me", account_id="acc1")
    assert [c["id"] for c in out["cards"]] == ["attendance"]
    assert out["cards"][0]["stats"] == {"sessionsTotal": 2, "sessionsAttended": 1, "attendancePct": 50, "late": 1}
    assert "someone-else" not in json.dumps(out)


def test_coach_gets_team_cards_and_roster_from_workspace():
    events = [event("m1", scores={"home": 3, "away": 1}), event("m2", scores={"home": 1, "away": 1}, group="ws2")]
    rows = [row("m1", "u1", goals=3), row("m2", "u3", goals=5)]
    svc, _, users, _m = build([membership("coach", "ws1")], events, rows)
    out = svc.get("competitive", user_id="c", account_id="acc1")
    assert out["scope"] == {"kind": "workspace", "workspaceIds": ["ws1"]}
    cards = {c["id"]: c for c in out["cards"]}
    assert cards["team_record"]["stats"]["played"] == 1 and cards["team_record"]["stats"]["wins"] == 1
    assert [r["userId"] for r in cards["top_scorers"]["rows"]] == ["u1"]

    tevents = [event("t1", "training"), event("t2", "training", group="ws2")]
    trows = [row("t1", "u1")]
    svc, _, users, _m = build([membership("coach", "ws1")], tevents, trows)
    out = svc.get("training", user_id="c", account_id="acc1")
    assert users.calls == [{"account_id": "acc1", "group": None, "include_disabled": False}]
    cards = {c["id"]: c for c in out["cards"]}
    assert cards["attendance_summary"]["stats"] == {"sessionsTotal": 1, "membersTracked": 2, "averageAttendancePct": 50}
    assert [r["userId"] for r in cards["lowest_attendance"]["rows"]] == ["u2", "u1"]


def test_admin_account_scope_and_narrowing():
    events = [event("t1", "training"), event("t2", "training", group="ws2")]
    svc, _, users, _m = build([membership("admin", "ws1")], events, [])
    out = svc.get("training", user_id="a", account_id="acc1")
    assert out["scope"] == {"kind": "account", "workspaceIds": None}
    assert users.calls == [{"account_id": "acc1", "group": None, "include_disabled": False}]
    assert {c["id"]: c for c in out["cards"]}["attendance_summary"]["stats"]["membersTracked"] == 4

    svc, _, users, _m = build([membership("admin", "ws1")], events, [])
    out = svc.get("training", user_id="a", account_id="acc1", workspace_id="ws2")
    assert out["scope"] == {"kind": "account", "workspaceIds": ["ws2"]}
    assert users.calls == [{"account_id": "acc1", "group": None, "include_disabled": False}]
    assert {c["id"]: c for c in out["cards"]}["attendance_summary"]["stats"]["membersTracked"] == 2


def test_coach_other_workspace_raises_scope_error():
    svc, _, _, _m = build([membership("coach", "ws1")])
    with pytest.raises(ScopeError):
        svc.get("competitive", user_id="c", account_id="acc1", workspace_id="ws2")


def test_no_active_membership_raises_scope_error():
    svc, _, _, _m = build([membership("admin", status="disabled")])
    with pytest.raises(ScopeError):
        svc.get("competitive", user_id="x", account_id="acc1")


def test_memberships_read_account_scoped_for_the_caller():
    svc, _, _, mems = build([membership("admin")])
    svc.get("competitive", user_id="a", account_id="acc1")
    assert mems.calls == [("a", "acc1")]


@pytest.mark.parametrize("pillar", ["financial", "garbage", ""])
def test_unknown_pillar(pillar):
    svc, _, _, _m = build([membership("admin")])
    with pytest.raises(UnknownPillar):
        svc.get(pillar, user_id="a", account_id="acc1")


def test_future_old_and_other_workspace_events_are_ignored():
    events = [
        event("ok", days_ago=3, scores={"home": 1, "away": 0}),
        event("future", days_ago=-2, scores={"home": 5, "away": 0}),
        event("old", days_ago=200, scores={"home": 5, "away": 0}),
        event("other", group="ws2", scores={"home": 5, "away": 0}),
        event("train", "training"),
    ]
    rows = [row(t, "u1", goals=4) for t in ("ok", "future", "old", "other", "train")]
    svc, _, _, _m = build([membership("coach", "ws1")], events, rows)
    out = svc.get("competitive", user_id="c", account_id="acc1")
    stats = out["cards"][0]["stats"]
    assert stats == {"played": 1, "wins": 1, "draws": 0, "losses": 0, "goalsFor": 1, "goalsAgainst": 0}
    scorers = [c for c in out["cards"] if c["id"] == "top_scorers"][0]
    assert scorers["rows"][0]["goals"] == 4


def test_days_is_passed_to_window():
    events = [event("recent", days_ago=5), event("mid", days_ago=40)]
    svc, _, _, _m = build([membership("coach", "ws1")], events)
    narrow = svc.get("competitive", user_id="c", account_id="acc1", days=30)
    wide = svc.get("competitive", user_id="c", account_id="acc1", days=90)
    assert narrow["windowDays"] == 30 and wide["windowDays"] == 90
    assert narrow["cards"][0]["stats"]["played"] == 1
    assert wide["cards"][0]["stats"]["played"] == 2
    assert wide["generatedAt"] == NOW.isoformat()


def test_response_is_json_serializable_with_decimals():
    events = [event("m1", scores={"home": Decimal("2"), "away": Decimal("1")})]
    rows = [row("m1", "u1", goals=Decimal("3"), assists=Decimal("1"))]
    svc, _, _, _m = build([membership("admin")], events, rows)
    out = svc.get("competitive", user_id="a", account_id="acc1")
    json.dumps(out)
    svc, _, _, _m = build([membership("user")], events, rows, player=True)
    json.dumps(svc.get("competitive", user_id="u1", account_id="acc1"))


def test_player_asking_for_a_workspace_they_do_not_belong_to_raises():
    svc, _, _, _m = build([membership("user", "ws1")], player=True)
    with pytest.raises(ScopeError):
        svc.get("competitive", user_id="me", account_id="acc1", workspace_id="ws2")


def test_roster_excludes_user_whose_membership_in_that_workspace_is_disabled():
    # u4 is active only in ws2 (disabled in ws1), so list_users(group="ws1") returns them, but they must not count.
    events = [event("t1", "training")]
    svc, _, _, _m = build([membership("coach", "ws1")], events, [row("t1", "u1")])
    out = svc.get("training", user_id="c", account_id="acc1")
    dumped = json.dumps(out)
    assert "u4" not in dumped and "Dani" not in dumped
    assert {c["id"]: c for c in out["cards"]}["attendance_summary"]["stats"]["membersTracked"] == 2
    assert {c["id"]: c for c in out["cards"]}["attendance_summary"]["stats"]["averageAttendancePct"] == 50


def test_account_roster_keeps_only_users_with_an_active_membership():
    ghost = person("u9", "Ghost", [], disabled=["ws1"])
    parts = FakeParticipations([])
    users = FakeUsers(USERS + [ghost])
    svc = InsightsService(FakeEvents([event("t1", "training")]), parts, users, FakeMemberships([membership("admin")]),
                          clock=lambda: NOW)
    out = svc.get("training", user_id="a", account_id="acc1")
    assert "Ghost" not in json.dumps(out)
    # u3 and u4 only belong to ws2, which has no session in the window: not tracked
    assert {c["id"]: c for c in out["cards"]}["attendance_summary"]["stats"]["membersTracked"] == 2


def test_coach_of_three_workspaces_reads_the_roster_with_one_list_users_call():
    events = [event("a1", "training", group="ws1"), event("b1", "training", group="ws2")]
    memberships = [membership("coach", "ws1"), membership("coach", "ws2"), membership("coach", "ws3")]
    svc, _, users, _m = build(memberships, events, [row("a1", "u1")])
    out = svc.get("training", user_id="c", account_id="acc1")
    assert users.calls == [{"account_id": "acc1", "group": None, "include_disabled": False}]
    assert {c["id"]: c for c in out["cards"]}["attendance_summary"]["stats"]["membersTracked"] == 4


def test_coach_of_two_workspaces_measures_members_against_their_own_workspace_sessions():
    events = [event("a1", "training", group="ws1"), event("a2", "training", group="ws1"),
             event("b1", "training", group="ws2")]
    rows = [row("a1", "u1"), row("a2", "u1"), row("a1", "u2"), row("a2", "u2"), row("b1", "u3")]
    svc, _, users, _m = build([membership("coach", "ws1"), membership("coach", "ws2")], events, rows)
    out = svc.get("training", user_id="c", account_id="acc1")
    cards = {c["id"]: c for c in out["cards"]}
    assert cards["attendance_summary"]["stats"] == {"sessionsTotal": 3, "membersTracked": 4, "averageAttendancePct": 75}
    by_id = {r["userId"]: r for r in cards["highest_attendance"]["rows"]}
    assert by_id["u1"]["total"] == 2 and by_id["u3"]["total"] == 1
    assert by_id["u4"]["total"] == 1 and by_id["u4"]["pct"] == 0   # active only in ws2, never showed up


def _not_a_record(r):
    """A row that is not an attendance record (a call-up or a sign-up only): no `attended`."""
    return {k: v for k, v in r.items() if k != "attended"}


def test_rows_that_are_not_attendance_records_never_count():
    events = [event("m1", scores={"home": 1, "away": 0}), event("m2", scores={"home": 0, "away": 2})]
    rows = [row("m1", "me", goals=1), _not_a_record(row("m2", "me", goals=5, called_up=True, roster_entry_id="r1"))]
    svc, parts, _u, _m = build([membership("user")], events, rows, player=True)
    assert svc.get("competitive", user_id="me", account_id="acc1")["cards"][0]["stats"]["goals"] == 1


def test_team_scope_ignores_guests_and_rows_that_are_not_attendance_records():
    events = [event("m1", scores={"home": 3, "away": 1})]
    rows = [row("m1", "u1", goals=3), _not_a_record(row("m1", "u2", goals=7, rsvp="yes")),
            {**_not_a_record(row("m1", "guest#r2", goals=9, called_up=True)), "guest": True}]
    svc, _, _, _m = build([membership("coach", "ws1")], events, rows)
    cards = {c["id"]: c for c in svc.get("competitive", user_id="c", account_id="acc1")["cards"]}
    assert [r["userId"] for r in cards["top_scorers"]["rows"]] == ["u1"]
