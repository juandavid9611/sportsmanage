from decimal import Decimal

from core.participation_legacy import (
    booker_from_participation, bookers_by_event, from_booker, with_participation_bookers,
)

NOW = "2026-11-24T10:00:00"
EVENT = {"id": "event_1", "account_id": "acc1"}


def row(user_id="u1", event=EVENT, **booker):
    base = {"name": "Ana", "approved": True}
    base.update(booker)
    return from_booker(event, user_id, base, NOW)


def test_booker_shape_matches_what_the_readers_use():
    item = row(goals=2, assists=1, mvp=True, late=True, yellowCard=True)
    assert booker_from_participation(item) == {
        "id": "u1", "name": "Ana", "avatarUrl": None, "approved": True, "late": True,
        "yellowCard": True, "redCard": False, "mvp": True, "goals": 2, "assists": 1,
    }


def test_missing_fields_and_decimals_do_not_crash():
    item = {"id": "event_1#u9", "event_id": "event_1", "user_id": "u9", "goals": Decimal("3")}
    assert booker_from_participation(item) == {
        "id": "u9", "name": "", "avatarUrl": None, "approved": False, "late": False,
        "yellowCard": False, "redCard": False, "mvp": False, "goals": 3, "assists": 0,
    }


def test_bookers_are_grouped_by_event_and_ordered_by_user_id():
    rows = [row("u2"), row("u1"), row("u1", event={"id": "event_2", "account_id": "acc1"})]
    grouped = bookers_by_event(rows)
    assert list(grouped["event_1"]) == ["u1", "u2"]
    assert list(grouped["event_2"]) == ["u1"]


def test_rows_without_event_or_user_are_ignored():
    assert bookers_by_event([{"id": "x"}, {"id": "y", "event_id": "t"}, {"id": "z", "user_id": "u"}]) == {}


def test_events_get_participation_bookers_and_inputs_are_not_mutated():
    events = [{"id": "event_1", "bookers": {"old": {"id": "old"}}, "x": 1}, {"id": "event_2", "bookers": {"a": {}}}]
    result = with_participation_bookers(events, [row("u1")])
    assert list(result[0]["bookers"]) == ["u1"] and result[0]["x"] == 1
    assert result[1]["bookers"] == {}          # an event with no Participation rows
    assert events[0]["bookers"] == {"old": {"id": "old"}}   # the input is untouched
    assert result[0] is not events[0]


def test_a_event_without_an_id_gets_empty_bookers():
    assert with_participation_bookers([{"name": "x"}], [row("u1")]) == [{"name": "x", "bookers": {}}]
