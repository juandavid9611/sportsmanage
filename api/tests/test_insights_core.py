from datetime import datetime, timedelta, timezone

import pytest

from core.insights import (
    Scope, ScopeError, player_competitive, player_training, resolve_scope, team_competitive, team_training,
    tour_kind, tour_start, window_tours,
)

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


# ── event helpers ──
def test_tour_kind_accepts_both_spellings_and_ignores_others():
    assert tour_kind({"eventType": "match"}) == "match"
    assert tour_kind({"event_type": "training"}) == "training"
    assert tour_kind({"eventType": "money"}) is None and tour_kind({}) is None


def test_tour_start_understands_epoch_seconds_ms_and_iso():
    s = datetime(2026, 11, 1, 15, 0, tzinfo=timezone.utc)
    assert tour_start({"available": {"startDate": int(s.timestamp())}}) == s
    assert tour_start({"available": {"startDate": int(s.timestamp() * 1000)}}) == s
    assert tour_start({"available": {"startDate": "2026-11-01T10:00:00-05:00"}}) == s
    assert tour_start({"available": {"startDate": "garbage"}}) is None
    assert tour_start({"available": {}}) is None and tour_start({}) is None


def test_window_keeps_past_events_inside_the_window_of_the_right_kind_and_workspace():
    tours = [
        tour("a", days_ago=3), tour("old", days_ago=200), tour("future", days_ago=-2),
        tour("t", "training", 3), tour("other", group="ws2"),
        {"id": "nodate", "eventType": "match", "group": "ws1"},
    ]
    got = window_tours(tours, now=NOW, days=90, kind="match", workspace_ids=frozenset({"ws1"}))
    assert [t["id"] for t in got] == ["a"]
    all_ws = window_tours(tours, now=NOW, days=90, kind="match", workspace_ids=None)
    assert sorted(t["id"] for t in all_ws) == ["a", "other"]


# ── scope ──
def test_admin_sees_the_club_and_can_narrow_to_a_workspace():
    ms_ = [membership("admin", "ws1"), membership("user", "ws2")]
    assert resolve_scope(ms_, "acc1", None) == Scope("account", None)
    assert resolve_scope(ms_, "acc1", "ws2") == Scope("account", frozenset({"ws2"}))


def test_coach_sees_only_the_workspaces_where_they_coach():
    ms_ = [membership("coach", "ws1"), membership("user", "ws2")]
    assert resolve_scope(ms_, "acc1", None) == Scope("workspace", frozenset({"ws1"}))
    assert resolve_scope(ms_, "acc1", "ws1") == Scope("workspace", frozenset({"ws1"}))
    with pytest.raises(ScopeError):
        resolve_scope(ms_, "acc1", "ws2")


def test_a_player_sees_only_themselves():
    scope = resolve_scope([membership("user", "ws1"), membership("user", "ws2")], "acc1", None)
    assert scope == Scope("self", frozenset({"ws1", "ws2"}))
    assert resolve_scope([membership("user", "ws1")], "acc1", "ws1") == Scope("self", frozenset({"ws1"}))
    with pytest.raises(ScopeError):
        resolve_scope([membership("user", "ws1")], "acc1", "ws9")


def test_disabled_missing_and_foreign_memberships_grant_nothing():
    with pytest.raises(ScopeError):
        resolve_scope([membership("admin", status="disabled")], "acc1", None)
    with pytest.raises(ScopeError):
        resolve_scope([membership("admin", account="other")], "acc1", None)
    with pytest.raises(ScopeError):
        resolve_scope([membership("admin", ws=None)], "acc1", None)
    with pytest.raises(ScopeError):
        resolve_scope([], "acc1", None)


def test_a_membership_without_status_counts_as_active():
    m = {"role": "coach", "workspace_id": "ws1"}
    assert resolve_scope([m], "acc1", None).kind == "workspace"


def test_admin_requested_workspace_is_not_checked_against_memberships():
    assert resolve_scope([membership("admin", "ws1")], "acc1", "wsX") == Scope("account", frozenset({"wsX"}))


# ── player cards ──
def test_player_competitive_counts_only_their_rows_and_matches_in_scope():
    matches = [tour("m1"), tour("m2"), tour("m3")]
    rows = [
        row("m1", "u1", goals=2, assists=1, mvp=True, yellow_card=True),
        row("m2", "u1", attended=False, goals=5),          # did not attend: contributes nothing
        row("m3", "u2", goals=9),                           # someone else
        row("zzz", "u1", goals=7),                          # event outside the matches given
    ]
    card = player_competitive("u1", matches, rows)
    assert card == {"matchesTotal": 3, "matchesPlayed": 1, "goals": 2, "assists": 1, "mvp": 1,
                    "yellowCards": 1, "redCards": 0, "goalsPerMatch": 2.0}


def test_player_competitive_with_nothing_is_zeros_not_a_crash():
    assert player_competitive("u1", [], []) == {"matchesTotal": 0, "matchesPlayed": 0, "goals": 0, "assists": 0,
                                                "mvp": 0, "yellowCards": 0, "redCards": 0, "goalsPerMatch": 0.0}


def test_player_training_attendance_and_lateness():
    sessions = [tour("t1", "training"), tour("t2", "training"), tour("t3", "training"), tour("t4", "training")]
    rows = [row("t1", "u1"), row("t2", "u1", late=True), row("t3", "u1", attended=False)]
    assert player_training("u1", sessions, rows) == {"sessionsTotal": 4, "sessionsAttended": 2,
                                                     "attendancePct": 50, "late": 1}
    assert player_training("u1", [], []) == {"sessionsTotal": 0, "sessionsAttended": 0, "attendancePct": 0, "late": 0}


# ── team cards ──
def test_team_competitive_record_and_rankings():
    matches = [tour("m1", scores={"home": 3, "away": 1}), tour("m2", scores={"home": 1, "away": 1}),
               tour("m3", scores={"home": 0, "away": 2}), tour("m4")]
    rows = [
        row("m1", "u1", goals=2, assists=1, mvp=True), row("m2", "u1", goals=1),
        row("m1", "u2", goals=1, assists=3, yellow_card=True), row("m3", "u3", red_card=True, yellow_card=True),
        row("m1", "u4", attended=False, goals=9),
    ]
    cards = {c["id"]: c for c in team_competitive(matches, rows, top=2)}
    assert cards["team_record"]["stats"] == {"played": 4, "wins": 1, "draws": 2, "losses": 1,
                                             "goalsFor": 4, "goalsAgainst": 4}
    assert [r["userId"] for r in cards["top_scorers"]["rows"]] == ["u1", "u2"]
    assert cards["top_scorers"]["rows"][0] == {"userId": "u1", "name": "N-u1", "goals": 3, "assists": 1}
    assert [r["userId"] for r in cards["top_assists"]["rows"]] == ["u2", "u1"]
    assert cards["discipline"]["rows"][0] == {"userId": "u3", "name": "N-u3", "yellowCards": 1, "redCards": 1}
    assert cards["mvp"]["rows"] == [{"userId": "u1", "name": "N-u1", "mvp": 1}]


def test_team_competitive_with_no_data_is_empty_not_a_crash():
    cards = {c["id"]: c for c in team_competitive([], [])}
    assert cards["team_record"]["stats"]["played"] == 0
    assert cards["top_scorers"]["rows"] == [] and cards["discipline"]["rows"] == []


def test_team_training_measures_against_the_roster():
    sessions = [tour("t1", "training"), tour("t2", "training")]
    rows = [row("t1", "u1"), row("t2", "u1"), row("t1", "u2")]
    members = {"u1": "Ana", "u2": "Beto", "u3": "Cris"}      # u3 never signed up
    cards = {c["id"]: c for c in team_training(sessions, rows, members, top=2)}
    assert cards["attendance_summary"]["stats"] == {"sessionsTotal": 2, "membersTracked": 3,
                                                    "averageAttendancePct": 50}
    assert cards["lowest_attendance"]["rows"][0] == {"userId": "u3", "name": "Cris", "attended": 0, "total": 2, "pct": 0}
    assert [r["userId"] for r in cards["highest_attendance"]["rows"]] == ["u1", "u2"]


def test_team_training_without_sessions_or_members_does_not_divide_by_zero():
    cards = {c["id"]: c for c in team_training([], [], {})}
    assert cards["attendance_summary"]["stats"] == {"sessionsTotal": 0, "membersTracked": 0, "averageAttendancePct": 0}
    cards = {c["id"]: c for c in team_training([], [], {"u1": "Ana"})}
    assert cards["attendance_summary"]["stats"]["membersTracked"] == 0 and cards["lowest_attendance"]["rows"] == []


# ── fix round 1 ──
def test_team_training_measures_each_member_against_their_own_workspaces():
    sessions = [tour("a1", "training", group="wsA"), tour("a2", "training", group="wsA"),
                tour("b1", "training", group="wsB")]
    rows = [row("a1", "u1"), row("a2", "u1"), row("b1", "u2")]
    members = {"u1": "Ana", "u2": "Beto", "u3": "Cris"}
    mw = {"u1": frozenset({"wsA"}), "u2": frozenset({"wsB"})}      # u3 has no entry: 0 sessions
    cards = {c["id"]: c for c in team_training(sessions, rows, members, member_workspaces=mw)}
    # u3 has no sessions in their workspaces: not tracked, not in the average or the rankings
    assert cards["attendance_summary"]["stats"] == {"sessionsTotal": 3, "membersTracked": 2,
                                                    "averageAttendancePct": 100}
    by_id = {r["userId"]: r for r in cards["highest_attendance"]["rows"]}
    assert by_id["u1"] == {"userId": "u1", "name": "Ana", "attended": 2, "total": 2, "pct": 100}
    assert by_id["u2"] == {"userId": "u2", "name": "Beto", "attended": 1, "total": 1, "pct": 100}
    assert "u3" not in by_id and "u3" not in [r["userId"] for r in cards["lowest_attendance"]["rows"]]


def test_team_training_two_perfect_members_in_two_workspaces_average_100():
    sessions = [tour("a1", "training", group="wsA"), tour("b1", "training", group="wsB")]
    rows = [row("a1", "u1"), row("b1", "u2")]
    mw = {"u1": frozenset({"wsA"}), "u2": frozenset({"wsB"})}
    cards = {c["id"]: c for c in team_training(sessions, rows, {"u1": "Ana", "u2": "Beto"}, member_workspaces=mw)}
    assert cards["attendance_summary"]["stats"]["averageAttendancePct"] == 100
    assert [r["pct"] for r in cards["lowest_attendance"]["rows"]] == [100, 100]


def test_window_boundaries_are_inclusive_at_now_and_days_ago_only():
    one = timedelta(seconds=1)

    def at(tid, when):
        return {"id": tid, "eventType": "match", "group": "ws1", "available": {"startDate": int(when.timestamp())}}

    tours = [at("now", NOW), at("edge", NOW - timedelta(days=30)), at("too_old", NOW - timedelta(days=30) - one),
             at("future", NOW + one)]
    got = window_tours(tours, now=NOW, days=30, kind="match", workspace_ids=None)
    assert [t["id"] for t in got] == ["now", "edge"]


def test_naive_iso_date_is_bogota_time():
    assert tour_start({"available": {"startDate": "2026-11-24T10:00:00"}}) == datetime(2026, 11, 24, 15, 0, tzinfo=timezone.utc)


def test_disabled_admin_plus_active_user_membership_is_self():
    scope = resolve_scope([membership("admin", "ws1", status="disabled"), membership("user", "ws2")], "acc1", None)
    assert scope == Scope("self", frozenset({"ws2"}))


def test_pending_membership_grants_no_access():
    with pytest.raises(ScopeError):
        resolve_scope([membership("admin", status="pending")], "acc1", None)


def test_row_without_event_id_never_matches_a_tour_without_id():
    idless = {"eventType": "training", "group": "ws1", "available": {"startDate": ms(2)}}
    stray = {"user_id": "u1", "attended": True}
    assert player_training("u1", [idless], [stray])["sessionsAttended"] == 0


# ── final fix wave ──
def _team(sessions, rows, members, mw):
    return {c["id"]: c for c in team_training(sessions, rows, members, member_workspaces=mw)}


def test_team_training_member_who_moved_workspace_never_exceeds_100():
    sessions = [tour("a1", "training", group="ws1"), tour("a2", "training", group="ws1"),
                tour("b1", "training", group="ws2")]
    rows = [row("a1", "u1"), row("a2", "u1"), row("b1", "u1")]        # old rows in ws1, now active only in ws2
    cards = _team(sessions, rows, {"u1": "Ana"}, {"u1": frozenset({"ws2"})})
    assert cards["highest_attendance"]["rows"] == [{"userId": "u1", "name": "Ana", "attended": 1, "total": 1, "pct": 100}]


def test_team_training_session_without_group_counts_for_nobody():
    sessions = [tour("a1", "training", group="ws1"), tour("g1", "training", group=None)]
    rows = [row("a1", "u1"), row("g1", "u1")]
    cards = _team(sessions, rows, {"u1": "Ana"}, {"u1": frozenset({"ws1"})})
    assert cards["highest_attendance"]["rows"] == [{"userId": "u1", "name": "Ana", "attended": 1, "total": 1, "pct": 100}]


def test_team_training_guest_at_another_squads_session_is_not_counted():
    sessions = [tour("a1", "training", group="ws1"), tour("b1", "training", group="ws2")]
    rows = [row("a1", "u1"), row("b1", "u1")]                          # u1 guested at ws2's session
    cards = _team(sessions, rows, {"u1": "Ana"}, {"u1": frozenset({"ws1"})})
    assert cards["highest_attendance"]["rows"] == [{"userId": "u1", "name": "Ana", "attended": 1, "total": 1, "pct": 100}]


def test_team_training_members_without_sessions_are_left_out_of_average_and_rankings():
    sessions = [tour("a1", "training", group="ws1")]
    rows = [row("a1", "u1", attended=False)]
    mw = {"u1": frozenset({"ws1"}), "u2": frozenset({"ws9"})}
    cards = _team(sessions, rows, {"u1": "Ana", "u2": "Beto"}, mw)
    assert cards["attendance_summary"]["stats"] == {"sessionsTotal": 1, "membersTracked": 1, "averageAttendancePct": 0}
    assert [r["userId"] for r in cards["lowest_attendance"]["rows"]] == ["u1"]
    assert [r["userId"] for r in cards["highest_attendance"]["rows"]] == ["u1"]
