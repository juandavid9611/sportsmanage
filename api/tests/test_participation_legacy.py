from decimal import Decimal

from core.participation_legacy import (
    CORE_FIELDS, booker_changes, booker_core, compare, from_booker, participation_core, participation_id,
    plan_backfill,
)

NOW = "2026-11-24T10:00:00"
EVENT = {"id": "event_1", "account_id": "acc1", "calendar_event_id": "cal_1"}


def booker(**overrides):
    base = {"id": "u1", "name": "Ana", "approved": True, "late": False, "yellowCard": False, "redCard": False,
            "mvp": False, "goals": 0, "assists": 0}
    base.update(overrides)
    return base


def test_id_is_deterministic():
    assert participation_id("event_1", "u1") == "event_1#u1"


def test_booker_core_maps_names_and_defaults():
    assert booker_core(booker(approved=True, yellowCard=True, goals=2)) == {
        "attended": True, "late": False, "yellow_card": True, "red_card": False, "mvp": False,
        "goals": 2, "assists": 0,
    }
    assert booker_core({}) == {"attended": False, "late": False, "yellow_card": False, "red_card": False,
                               "mvp": False, "goals": 0, "assists": 0}
    assert booker_core(None) == booker_core({})


def test_booker_core_coerces_dynamodb_values():
    core = booker_core({"goals": Decimal("3"), "assists": None, "approved": Decimal("1"), "mvp": None})
    assert core["goals"] == 3 and isinstance(core["goals"], int)
    assert core["assists"] == 0
    assert core["attended"] is True and core["mvp"] is False


def test_booker_core_keeps_negative_counters_as_stored():
    assert booker_core({"goals": -1})["goals"] == -1


def test_core_fields_are_the_mirrored_ones():
    assert CORE_FIELDS == ("attended", "late", "yellow_card", "red_card", "mvp", "goals", "assists")


def test_from_booker_builds_the_item():
    item = from_booker(EVENT, "u1", booker(goals=1), NOW)
    assert item == {
        "id": "event_1#u1", "account_id": "acc1", "event_id": "event_1", "user_id": "u1", "name": "Ana",
        "calendar_event_id": "cal_1", "attended": True, "late": False, "yellow_card": False, "red_card": False,
        "mvp": False, "goals": 1, "assists": 0, "created_at": NOW, "updated_at": NOW,
    }


def test_from_booker_omits_absent_optional_fields():
    item = from_booker({"id": "event_2", "account_id": "acc1"}, "u9", {"approved": False}, NOW)
    assert "calendar_event_id" not in item and "name" not in item
    assert item["attended"] is False


def test_participation_core_reads_a_stored_item():
    item = from_booker(EVENT, "u1", booker(goals=2, mvp=True), NOW)
    assert participation_core(item) == booker_core(booker(goals=2, mvp=True))


def test_changes_for_a_new_event_upsert_everyone():
    after = {"bookers": {"u1": booker(), "u2": booker(id="u2")}}
    assert booker_changes(None, after) == (["u1", "u2"], [])


def test_changes_only_include_what_changed():
    before = {"bookers": {"u1": booker(), "u2": booker(id="u2")}}
    after = {"bookers": {"u1": booker(goals=1), "u2": booker(id="u2")}}
    assert booker_changes(before, after) == (["u1"], [])


def test_a_name_change_is_an_upsert():
    before = {"bookers": {"u1": booker()}}
    after = {"bookers": {"u1": booker(name="Ana Maria")}}
    assert booker_changes(before, after) == (["u1"], [])


def test_removed_bookers_are_deletes():
    before = {"bookers": {"u1": booker(), "u2": booker(id="u2")}}
    after = {"bookers": {"u1": booker()}}
    assert booker_changes(before, after) == ([], ["u2"])


def test_no_bookers_change_means_no_work():
    same = {"bookers": {"u1": booker()}, "title": "A"}
    other = {"bookers": {"u1": booker()}, "title": "B"}
    assert booker_changes(same, other) == ([], [])
    assert booker_changes({}, {}) == ([], [])
    assert booker_changes(None, None) == ([], [])


def test_plan_backfill_lists_every_booker_and_skips_malformed_ones():
    events = [
        {**EVENT, "bookers": {"u1": booker(), "u2": "garbage"}},
        {"id": "event_2", "account_id": "acc1", "bookers": {}},
        {"id": "event_3", "account_id": "acc1"},
    ]
    items, skipped = plan_backfill(events, NOW)
    assert [i["id"] for i in items] == ["event_1#u1"]
    assert skipped == [("event_1", "u2")]


def test_compare_reports_missing_extra_and_different():
    events = [{**EVENT, "bookers": {"u1": booker(goals=2), "u2": booker(id="u2")}}]
    participations = [
        from_booker(EVENT, "u1", booker(goals=1), NOW),
        from_booker(EVENT, "u3", booker(id="u3"), NOW),
    ]
    drift = compare(events, participations)
    assert drift["missing"] == ["event_1#u2"]
    assert drift["extra"] == ["event_1#u3"]
    assert drift["different"] == [("event_1#u1", {"goals": (2, 1)})]


def test_compare_is_clean_when_equal():
    events = [{**EVENT, "bookers": {"u1": booker()}}]
    assert compare(events, [from_booker(EVENT, "u1", booker(), NOW)]) == {"missing": [], "extra": [], "different": []}


def test_compare_skips_malformed_bookers():
    events = [{**EVENT, "bookers": {"u1": "garbage"}}]
    assert compare(events, []) == {"missing": [], "extra": [], "different": []}


def test_counters_default_to_zero_when_not_numeric():
    for bad in ("abc", [], {}, None, "", "1.5", object()):
        assert booker_core({"goals": bad, "assists": bad})["goals"] == 0
        assert booker_core({"goals": bad, "assists": bad})["assists"] == 0
        assert participation_core({"goals": bad, "assists": bad})["goals"] == 0


def test_counters_keep_numeric_values():
    assert booker_core({"goals": "3"})["goals"] == 3
    assert booker_core({"goals": Decimal("3")})["goals"] == 3
    assert booker_core({"goals": Decimal("0")})["goals"] == 0
    assert booker_core({"goals": Decimal("1.5")})["goals"] == 1  # truncates, as before
    assert booker_core({"goals": True})["goals"] == 1  # bool is an int: pinned
    assert participation_core({"goals": "3", "assists": Decimal("2")})["assists"] == 2


def test_backfill_and_compare_survive_a_non_numeric_counter():
    event = {**EVENT, "bookers": {"u1": booker(goals="abc")}}
    items, skipped = plan_backfill([event], NOW)
    assert items[0]["goals"] == 0 and skipped == []
    assert compare([event], items) == {"missing": [], "extra": [], "different": []}
