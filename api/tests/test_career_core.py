"""core/career.py: what counts in a sporting career (player and coach) and who may read it."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from core.career import build_career, can_view, match_result, past_matches, player_match

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)
ACC = "acc1"


def at(days_ago):
    return (NOW - timedelta(days=days_ago)).isoformat()


def match(eid, days_ago=3, comp="c1", ws="ws1", home=0, away=0, details=True, staff=(), category="match", kind="match"):
    e = {"id": eid, "type": kind, "category": category, "start_at": at(days_ago), "workspace_id": ws,
         "opponent": f"Rival {eid}", "scores": {"home": Decimal(home), "away": Decimal(away)}, "staff": list(staff)}
    if comp:
        e["competition_id"] = comp
    if details:
        e["has_details"] = True
    return e


def row(eid, user="u1", **kw):
    return {"event_id": eid, "user_id": user, **kw}


COMPS = [{"id": "c1", "name": "Liga Bogotá", "category": "Sub-15", "workspace_id": "ws1", "created_at": at(200)},
         {"id": "c2", "name": "Copa Norte", "category": "Sub-15", "workspace_id": "ws1", "created_at": at(100)},
         {"id": "c3", "name": "Copa sin partidos", "category": "", "workspace_id": "ws2", "created_at": at(5)}]
WSS = [{"id": "ws1", "name": "Sub-15"}, {"id": "ws2", "name": "Sub-17"}]


def career(events, rows=(), roster=(), memberships=()):
    return build_career("u1", events=events, rows=rows, roster_entries=roster, competitions=COMPS, workspaces=WSS,
                        memberships=memberships, now=NOW)


# ── what counts ──

def test_past_matches_drop_future_trainings_and_sort_oldest_first():
    events = [match("late", 1), match("future", -2), match("early", 9), {**match("t", 4), "type": "training"}]
    assert [e["id"] for e in past_matches(events, NOW)] == ["early", "late"]


def test_a_friendly_is_a_match():
    assert [e["id"] for e in past_matches([match("f", category="friendly")], NOW)] == ["f"]


def test_result_needs_details_and_home_is_the_club():
    assert match_result(match("a", home=3, away=1)) == {"goalsFor": 3, "goalsAgainst": 1, "result": "win"}
    assert match_result(match("b", home=0, away=2))["result"] == "loss"
    assert match_result(match("c", home=1, away=1))["result"] == "draw"
    assert match_result(match("d", details=False)) is None


def test_row_counts_when_called_up_or_attended():
    e = match("m")
    assert player_match(e, row("m")) is None
    assert player_match(e, row("m", attended=False)) is None
    assert player_match(e, row("m", called_up=True))["played"] is False
    assert player_match(e, row("m", attended=True))["played"] is True
    assert player_match(e, row("m", called_up=True, minutes=Decimal(20)))["played"] is True
    assert player_match(e, row("m", called_up=True, lineup_status="starter"))["played"] is True
    # "Dio aviso" after the call-up: called up, not played.
    assert player_match(e, row("m", called_up=True, attended=False))["played"] is False


# ── player ──

def test_player_totals_and_groups_by_competition():
    events = [match("m1", 30, "c1", home=2, away=0), match("m2", 20, "c1", home=1, away=1),
              match("m3", 10, "c2", home=0, away=1), match("f1", 5, None, category="friendly")]
    rows = [row("m1", called_up=True, lineup_status="starter", minutes=70, goals=2, assists=1, mvp=True),
            row("m2", called_up=True, lineup_status="sub", minutes=15, yellow_card=True),
            row("m3", called_up=True, attended=False),
            row("f1", attended=True, goals=1)]
    roster = [{"tournament_id": "c1", "user_id": "u1", "number": Decimal(10), "position": "Delantero"},
              {"tournament_id": "c3", "user_id": "u1", "number": None, "position": ""}]
    p = career(events, rows, roster)["player"]
    t = p["totals"]
    assert (t["calledUp"], t["matchesPlayed"], t["starts"], t["subs"], t["minutes"]) == (3, 3, 1, 1, 85)
    assert (t["goals"], t["assists"], t["mvp"], t["yellowCards"], t["redCards"]) == (3, 1, 1, 1, 0)
    # Rostered in c1, c2 (by a match) and c3 (roster only); played in c1 only.
    assert (t["competitions"], t["competitionsPlayed"]) == (3, 1)
    # Record of the matches they PLAYED: m1 win, m2 draw, f1 0-0 draw (m3 not played).
    assert (t["wins"], t["draws"], t["losses"]) == (1, 2, 0)
    assert t["goalsPerMatch"] == 1.0 and t["minutesPerMatch"] == 28
    assert t["seasons"] == [2026]

    ids = [g["competitionId"] for g in p["competitions"]]
    assert ids[-1] is None, "the no-competition group goes last"
    c1 = next(g for g in p["competitions"] if g["competitionId"] == "c1")
    assert (c1["name"], c1["category"], c1["workspaceName"], c1["number"], c1["position"]) == (
        "Liga Bogotá", "Sub-15", "Sub-15", 10, "Delantero")
    assert [m["eventId"] for m in c1["matches"]] == ["m2", "m1"], "newest first"
    c3 = next(g for g in p["competitions"] if g["competitionId"] == "c3")
    assert c3["totals"]["matchesPlayed"] == 0 and c3["matches"] == [] and c3["workspaceName"] == "Sub-17"


def test_player_ignores_other_people_guests_and_unknown_events():
    events = [match("m1")]
    rows = [row("m1", user="u2", attended=True), row("m1", attended=True, guest=True), row("gone", attended=True)]
    assert career(events, rows)["player"]["totals"]["matchesPlayed"] == 0


def test_result_is_hidden_without_details():
    p = career([match("m1", details=False)], [row("m1", called_up=True, minutes=90)])["player"]
    line = p["competitions"][0]["matches"][0]
    assert line["result"] is None and line["goalsFor"] is None
    assert p["totals"]["matchesWithResult"] == 0


# ── coach ──

def test_coach_counts_matches_where_they_are_staff():
    events = [match("m1", 30, "c1", home=3, away=0, staff=["u1"]), match("m2", 20, "c1", home=1, away=2, staff=["u1", "u9"]),
              match("m3", 10, "c2", home=2, away=2, staff=["u1"]), match("m4", 5, "c2", staff=["u9"]),
              match("m5", -3, "c2", staff=["u1"]), match("m6", 4, None, details=False, staff=["u1"])]
    c = career(events)["coach"]
    t = c["totals"]
    assert (t["matches"], t["matchesWithResult"], t["wins"], t["draws"], t["losses"]) == (4, 3, 1, 1, 1)
    assert (t["goalsFor"], t["goalsAgainst"], t["competitions"]) == (6, 4, 2)
    assert t["winPct"] == 33 and t["pointsPct"] == 44
    assert [g["competitionId"] for g in c["competitions"]] == ["c2", "c1", None]


def test_roles_and_json_safe_output():
    out = career([match("m1", staff=["u1"])], [row("m1", attended=True, goals=Decimal(1))],
                 memberships=[{"role": "coach"}, {"role": "user"}, {"role": "coach"}])
    assert out["roles"] == ["coach", "user"]
    assert isinstance(out["player"]["totals"]["goals"], int)


# ── access ──

def m(role, ws="ws1", status="active"):
    return {"role": role, "workspace_id": ws, "status": status, "account_id": ACC}


def test_access_self_admin_and_coach_of_their_workspace():
    assert can_view("u1", "u1", [], [], ACC)
    assert can_view("a", "u1", [m("admin", "wsX")], [m("user", "ws1")], ACC)
    assert can_view("c", "u1", [m("coach", "ws1")], [m("user", "ws1", status="inactive")], ACC)


def test_access_denied_to_other_players_foreign_coaches_and_inactive_admins():
    assert not can_view("p", "u1", [m("user", "ws1")], [m("user", "ws1")], ACC)
    assert not can_view("c", "u1", [m("coach", "ws2")], [m("user", "ws1")], ACC)
    assert not can_view("a", "u1", [m("admin", status="inactive")], [m("user")], ACC)
    assert not can_view("a", "u1", [{**m("admin"), "account_id": "other"}], [m("user")], ACC)
