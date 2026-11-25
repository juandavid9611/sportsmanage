"""Rows that are not bookers (the lineup mirror, step 3) are invisible to every booker reader, compare and repair."""
from core.participation_legacy import (
    bookers_by_event, compare, from_booker, is_booker_row, plan_repair, with_participation_bookers,
)

NOW = "2026-11-24T10:00:00+00:00"
EVENT = {"id": "t1", "account_id": "acc1", "bookers": {"u1": {"approved": True, "goals": 1}}}
BOOKER_ROW = from_booker(EVENT, "u1", EVENT["bookers"]["u1"], NOW)
LINEUP_ROW = {"id": "lineup#m1#r1", "source": "lineup", "account_id": "acc1", "event_id": "t1", "user_id": "u2",
              "attended": True, "goals": 4}


def test_rows_without_a_source_are_bookers():
    assert is_booker_row(BOOKER_ROW) and is_booker_row({**BOOKER_ROW, "source": "booker"})
    assert not is_booker_row(LINEUP_ROW)


def test_compare_and_repair_ignore_lineup_rows():
    assert compare([EVENT], [BOOKER_ROW, LINEUP_ROW]) == {"missing": [], "extra": [], "different": []}
    assert plan_repair([EVENT], [BOOKER_ROW, LINEUP_ROW], NOW) == ([], [])


def test_booker_reconstruction_ignores_lineup_rows():
    assert list(bookers_by_event([BOOKER_ROW, LINEUP_ROW])["t1"]) == ["u1"]
    assert list(with_participation_bookers([EVENT], [LINEUP_ROW])[0]["bookers"]) == []
