import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from core.insights import ScopeError
from services.insights_service import InsightsService, UnknownPillar

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)


def ms(days_ago):
    return int((NOW - timedelta(days=days_ago)).timestamp() * 1000)


def tour(tid, kind="match", days_ago=3, group="ws1", scores=None):
    t = {"id": tid, "eventType": kind, "available": {"startDate": ms(days_ago)}, "group": group}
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


class FakeTours:
    def __init__(self, tours):
        self.tours = tours
        self.calls = []

    def list_tours(self, account_id, *, group=None, tour_type=None):
        self.calls.append(account_id)
        return self.tours


class FakeParticipations:
    def __init__(self, rows, allow_account=True):
        self.rows = rows
        self.allow_account = allow_account
        self.calls = []

    def list_by_user(self, user_id, account_id):
        self.calls.append(("user", user_id, account_id))
        return [r for r in self.rows if r["user_id"] == user_id]

    def list_by_account(self, account_id):
        if not self.allow_account:
            raise AssertionError("list_by_account must not be called for a player")
        self.calls.append(("account", account_id))
        return self.rows


class FakeUsers:
    def __init__(self, users_by_group, allow=True):
        self.users_by_group = users_by_group
        self.allow = allow
        self.calls = []

    def list_users(self, account_id, *, group=None, include_disabled=False):
        if not self.allow:
            raise AssertionError("list_users must not be called for a player")
        self.calls.append({"account_id": account_id, "group": group, "include_disabled": include_disabled})
        if group is None:
            return [u for us in self.users_by_group.values() for u in us]
        return self.users_by_group.get(group, [])


class FakeMemberships:
    def __init__(self, memberships):
        self.memberships = memberships
        self.calls = []

    def get_user_account_memberships(self, user_id, account_id, include_workspaceless=False):
        self.calls.append((user_id, account_id))
        return self.memberships


USERS = {"ws1": [{"id": "u1", "name": "Ana"}, {"id": "u2", "name": "Beto"}], "ws2": [{"id": "u3", "name": "Cleo"}]}


def build(memberships, tours=None, rows=None, player=False, days_clock=NOW):
    tours = tours if tours is not None else []
    rows = rows if rows is not None else []
    parts = FakeParticipations(rows, allow_account=not player)
    users = FakeUsers(USERS, allow=not player)
    svc = InsightsService(FakeTours(tours), parts, users, FakeMemberships(memberships), clock=lambda: days_clock)
    return svc, parts, users


def test_player_competitive_only_own_numbers_and_no_leak():
    tours = [tour("m1", scores={"home": 2, "away": 1}), tour("m2", scores={"home": 0, "away": 3})]
    rows = [row("m1", "me", goals=2, assists=1, mvp=True), row("m2", "other-user-id", name="Secret Name", goals=9)]
    svc, parts, users = build([membership("user")], tours, rows, player=True)
    out = svc.get("competitive", user_id="me", account_id="acc1")
    assert out["scope"] == {"kind": "self", "workspaceIds": ["ws1"]}
    assert [c["id"] for c in out["cards"]] == ["player"]
    stats = out["cards"][0]["stats"]
    assert stats["goals"] == 2 and stats["assists"] == 1 and stats["mvp"] == 1 and stats["matchesPlayed"] == 1
    assert stats["matchesTotal"] == 2
    dumped = json.dumps(out)
    assert "other-user-id" not in dumped and "Secret Name" not in dumped
    assert "Ana" not in dumped and "Beto" not in dumped
    assert parts.calls == [("user", "me", "acc1")]
    assert users.calls == []


def test_player_training_card_is_attendance():
    tours = [tour("t1", "training"), tour("t2", "training")]
    rows = [row("t1", "me", late=True), row("t2", "someone-else")]
    svc, parts, _ = build([membership("user")], tours, rows, player=True)
    out = svc.get("training", user_id="me", account_id="acc1")
    assert [c["id"] for c in out["cards"]] == ["attendance"]
    assert out["cards"][0]["stats"] == {"sessionsTotal": 2, "sessionsAttended": 1, "attendancePct": 50, "late": 1}
    assert "someone-else" not in json.dumps(out)


def test_coach_gets_team_cards_and_roster_from_workspace():
    tours = [tour("m1", scores={"home": 3, "away": 1}), tour("m2", scores={"home": 1, "away": 1}, group="ws2")]
    rows = [row("m1", "u1", goals=3), row("m2", "u3", goals=5)]
    svc, _, users = build([membership("coach", "ws1")], tours, rows)
    out = svc.get("competitive", user_id="c", account_id="acc1")
    assert out["scope"] == {"kind": "workspace", "workspaceIds": ["ws1"]}
    cards = {c["id"]: c for c in out["cards"]}
    assert cards["team_record"]["stats"]["played"] == 1 and cards["team_record"]["stats"]["wins"] == 1
    assert [r["userId"] for r in cards["top_scorers"]["rows"]] == ["u1"]

    ttours = [tour("t1", "training"), tour("t2", "training", group="ws2")]
    trows = [row("t1", "u1")]
    svc, _, users = build([membership("coach", "ws1")], ttours, trows)
    out = svc.get("training", user_id="c", account_id="acc1")
    assert users.calls == [{"account_id": "acc1", "group": "ws1", "include_disabled": False}]
    cards = {c["id"]: c for c in out["cards"]}
    assert cards["attendance_summary"]["stats"] == {"sessionsTotal": 1, "membersTracked": 2, "averageAttendancePct": 50}
    assert [r["userId"] for r in cards["lowest_attendance"]["rows"]] == ["u2", "u1"]


def test_admin_account_scope_and_narrowing():
    tours = [tour("t1", "training"), tour("t2", "training", group="ws2")]
    svc, _, users = build([membership("admin", "ws1")], tours, [])
    out = svc.get("training", user_id="a", account_id="acc1")
    assert out["scope"] == {"kind": "account", "workspaceIds": None}
    assert users.calls == [{"account_id": "acc1", "group": None, "include_disabled": False}]
    assert {c["id"]: c for c in out["cards"]}["attendance_summary"]["stats"]["membersTracked"] == 3

    svc, _, users = build([membership("admin", "ws1")], tours, [])
    out = svc.get("training", user_id="a", account_id="acc1", workspace_id="ws2")
    assert out["scope"] == {"kind": "account", "workspaceIds": ["ws2"]}
    assert users.calls == [{"account_id": "acc1", "group": "ws2", "include_disabled": False}]
    assert {c["id"]: c for c in out["cards"]}["attendance_summary"]["stats"]["membersTracked"] == 1


def test_coach_other_workspace_raises_scope_error():
    svc, _, _ = build([membership("coach", "ws1")])
    with pytest.raises(ScopeError):
        svc.get("competitive", user_id="c", account_id="acc1", workspace_id="ws2")


def test_no_active_membership_raises_scope_error():
    svc, _, _ = build([membership("admin", status="disabled")])
    with pytest.raises(ScopeError):
        svc.get("competitive", user_id="x", account_id="acc1")


def test_memberships_read_account_scoped_for_the_caller():
    svc, _, _ = build([membership("admin")])
    svc.get("competitive", user_id="a", account_id="acc1")
    assert svc._memberships.calls == [("a", "acc1")]


@pytest.mark.parametrize("pillar", ["financial", "garbage", ""])
def test_unknown_pillar(pillar):
    svc, _, _ = build([membership("admin")])
    with pytest.raises(UnknownPillar):
        svc.get(pillar, user_id="a", account_id="acc1")


def test_future_old_and_other_workspace_events_are_ignored():
    tours = [
        tour("ok", days_ago=3, scores={"home": 1, "away": 0}),
        tour("future", days_ago=-2, scores={"home": 5, "away": 0}),
        tour("old", days_ago=200, scores={"home": 5, "away": 0}),
        tour("other", group="ws2", scores={"home": 5, "away": 0}),
        tour("train", "training"),
    ]
    rows = [row(t, "u1", goals=4) for t in ("ok", "future", "old", "other", "train")]
    svc, _, _ = build([membership("coach", "ws1")], tours, rows)
    out = svc.get("competitive", user_id="c", account_id="acc1")
    stats = out["cards"][0]["stats"]
    assert stats == {"played": 1, "wins": 1, "draws": 0, "losses": 0, "goalsFor": 1, "goalsAgainst": 0}
    scorers = [c for c in out["cards"] if c["id"] == "top_scorers"][0]
    assert scorers["rows"][0]["goals"] == 4


def test_days_is_passed_to_window():
    tours = [tour("recent", days_ago=5), tour("mid", days_ago=40)]
    svc, _, _ = build([membership("coach", "ws1")], tours)
    narrow = svc.get("competitive", user_id="c", account_id="acc1", days=30)
    wide = svc.get("competitive", user_id="c", account_id="acc1", days=90)
    assert narrow["windowDays"] == 30 and wide["windowDays"] == 90
    assert narrow["cards"][0]["stats"]["played"] == 1
    assert wide["cards"][0]["stats"]["played"] == 2
    assert wide["generatedAt"] == NOW.isoformat()


def test_response_is_json_serializable_with_decimals():
    tours = [tour("m1", scores={"home": Decimal("2"), "away": Decimal("1")})]
    rows = [row("m1", "u1", goals=Decimal("3"), assists=Decimal("1"))]
    svc, _, _ = build([membership("admin")], tours, rows)
    out = svc.get("competitive", user_id="a", account_id="acc1")
    json.dumps(out)
    svc, _, _ = build([membership("user")], tours, rows, player=True)
    json.dumps(svc.get("competitive", user_id="u1", account_id="acc1"))
