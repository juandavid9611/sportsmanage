from core.lineups import (
    LINEUP_FIELDS, guest_user_id, lineup_drift, lineup_row_id, plan_lineup_rows, stat_conflicts,
)

NOW = "2026-11-24T10:00:00+00:00"
MATCH = {"id": "m1", "account_id": "acc1", "tournament_id": "ct1", "lineup": {"saved_at": "x", "entries": [
    {"roster_entry_id": "r1", "called_up": True, "status": "titular", "minutes": 70, "goals": 2, "yellow_card": True},
    {"roster_entry_id": "r2", "called_up": True, "status": "suplente", "minutes": 20},
    {"roster_entry_id": "r3", "called_up": False, "status": "", "minutes": 0},
    {"roster_entry_id": "gone", "called_up": True},
]}}
ROSTER = {"r1": {"id": "r1", "user_id": "u1"}, "r2": {"id": "r2", "guest_name": "Invitado"},
          "r3": {"id": "r3", "user_id": "u3"}}


def test_ids_are_keyed_by_match_and_roster_entry():
    assert lineup_row_id("m1", "r1") == "lineup#m1#r1"
    assert guest_user_id("r2") == "guest#r2"


def test_plan_maps_every_entry_with_a_roster_entry():
    rows = {r["id"]: r for r in plan_lineup_rows(MATCH, ROSTER, "t1", NOW)}
    assert sorted(rows) == ["lineup#m1#r1", "lineup#m1#r2", "lineup#m1#r3"]
    assert rows["lineup#m1#r1"] == {
        "id": "lineup#m1#r1", "source": "lineup", "account_id": "acc1", "event_id": "t1", "club_match_id": "m1",
        "roster_entry_id": "r1", "competition_id": "ct1", "user_id": "u1", "guest": False, "called_up": True,
        "lineup_status": "starter", "minutes": 70, "goals": 2, "assists": 0, "mvp": False, "late": False,
        "yellow_card": True, "red_card": False, "created_at": NOW, "updated_at": NOW,
    }
    guest = rows["lineup#m1#r2"]
    assert guest["user_id"] == "guest#r2" and guest["guest"] is True and guest["name"] == "Invitado"
    assert guest["lineup_status"] == "sub"
    assert rows["lineup#m1#r3"]["called_up"] is False and rows["lineup#m1#r3"]["lineup_status"] == ""


def test_a_match_without_a_lineup_has_no_rows():
    assert plan_lineup_rows({**MATCH, "lineup": None}, ROSTER, "t1", NOW) == []


def test_drift_compares_only_lineup_rows():
    planned = plan_lineup_rows(MATCH, ROSTER, "t1", NOW)
    stored = [dict(planned[0], minutes=10), planned[1], {"id": "lineup#m1#old", "source": "lineup"},
              {"id": "t1#u1", "event_id": "t1", "user_id": "u1"}]
    drift = lineup_drift(planned, stored)
    assert drift["missing"] == ["lineup#m1#r3"] and drift["extra"] == ["lineup#m1#old"]
    assert drift["different"] == [("lineup#m1#r1", {"minutes": (70, 10)})]
    assert "event_id" in LINEUP_FIELDS


def test_stat_conflicts_compare_a_called_up_users_lineup_with_their_booker_row():
    planned = plan_lineup_rows(MATCH, ROSTER, "t1", NOW)
    bookers = [{"id": "t1#u1", "event_id": "t1", "user_id": "u1", "goals": 1, "yellow_card": True},
               {"id": "t1#u3", "event_id": "t1", "user_id": "u3", "goals": 5}]  # u3 not called up: ignored
    assert stat_conflicts(planned, bookers) == [("t1", "u1", ["goals"])]
