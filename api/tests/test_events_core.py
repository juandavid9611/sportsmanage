"""core/events.py: the canonical Event rules, one test per rule, ported from the tests of the old sources
(test_events_core, services/test_calendar_participate, the old participation hook tests,
services/test_club_tournament_service). The sign-up, attendance and call-up rules moved to the Participation rows:
tests/test_participation_core.py."""
from decimal import Decimal

import pytest

from core.events import (
    CATEGORIES, training_title,
    EVENT_ATTRIBUTES, INTERNAL_ATTRIBUTES, RETIRED_ATTRIBUTES, WIRE_FIELDS, EventValidationError, event_type,
    has_details, new_event, public_view, to_utc_iso, update_fields,
)

NOW = "2026-11-24T10:00:00+00:00"
START_MS, END_MS = 1764000000000, 1764007200000
START, END = "2025-11-24T16:00:00+00:00", "2025-11-24T18:00:00+00:00"
ATTENDANCE_MAP = RETIRED_ATTRIBUTES[1]  # the stored name of the old attendance map (core.events spells it)


# ── attributes and wire ──

def test_the_wire_is_d7_and_never_carries_internal_attributes():
    assert WIRE_FIELDS == (
        "id", "workspace_id", "type", "category", "title", "start_at", "end_at", "all_day", "location",
        "description", "color", "scores", "images", "media", "services", "content", "tags",
        "publish", "staff", "opponent", "competition_id", "lineup_saved_at", "calendar_event_id", "club_match_id",
        "has_details", "created_at", "updated_at")
    assert set(EVENT_ATTRIBUTES) == set(WIRE_FIELDS) | set(INTERNAL_ATTRIBUTES)
    assert RETIRED_ATTRIBUTES == ("participants", ATTENDANCE_MAP, "lineup") and not set(RETIRED_ATTRIBUTES) & set(
        EVENT_ATTRIBUTES)


def test_public_view_drops_tenant_markers_the_retired_maps_and_foreign_attributes_and_turns_decimals_into_numbers():
    item = {"id": "e1", "account_id": "acc1", "migrated_at": NOW, "migration_digest": "x", "app_written_at": NOW,
            "archived": True, "title": "vs Rojos", "scores": {"home": Decimal("2"), "away": Decimal("1.5")},
            ATTENDANCE_MAP: {"u1": {"goals": Decimal("3")}}, "participants": {"u1": "Ana"}, "lineup": {"entries": []},
            "lineup_saved_at": NOW, "images": ["k"], "location": None}
    assert public_view(item) == {"id": "e1", "title": "vs Rojos", "scores": {"home": 2, "away": 1.5},
                                 "lineup_saved_at": NOW, "images": ["k"]}


# ── dates and type (ported from test_events_core) ──

def test_to_utc_iso_reads_every_stored_form():
    assert to_utc_iso(START_MS) == START
    assert to_utc_iso(START_MS // 1000) == START
    assert to_utc_iso(str(START_MS)) == START
    assert to_utc_iso(Decimal(START_MS)) == START
    assert to_utc_iso(START_MS + 123) == START  # whole seconds
    assert to_utc_iso("2025-11-24T11:00:00-05:00") == START
    assert to_utc_iso("2025-11-24T16:00:00Z") == START
    assert to_utc_iso("2025-11-24T11:00:00") == START  # naive = Bogota
    assert to_utc_iso("2025-11-24") == "2025-11-24T05:00:00+00:00"  # midnight Bogota


def test_to_utc_iso_is_none_for_absent_garbage_or_unrepresentable():
    for raw in (None, "", True, "garbage", "nan", float("inf"), {"x": 1}, "9999-12-31T23:00:00",
                "0001-01-01T00:00:00+14:00"):
        assert to_utc_iso(raw) is None


def test_event_type_keeps_training_and_match_and_a_friendly_is_a_match():
    assert [event_type(c) for c in ("training", "match", "friendly", "money", "other", None)] == [
        "training", "match", "match", "other", "other", "other"]


def test_the_categories_are_exactly_match_training_friendly_other():
    assert CATEGORIES == ("match", "training", "friendly", "other")
    for category in CATEGORIES:
        assert new_event(body(category=category), event_id="e", account_id="a", now=NOW)["category"] == category
    for bad in ("money", "Partido", "amistoso", ""):
        with pytest.raises(EventValidationError, match="category"):
            new_event(body(category=bad), event_id="e", account_id="a", now=NOW)
    with pytest.raises(EventValidationError, match="category"):
        update_fields({"category": "money"}, EXISTING)


def test_an_event_without_a_category_is_of_type_other_and_stores_no_category():
    item = new_event(body(category=None), event_id="e", account_id="a", now=NOW)
    assert item["type"] == "other" and "category" not in item and item["services"] == []


def test_a_friendly_gets_the_match_service_default():
    assert new_event(body(category="friendly"), event_id="e", account_id="a", now=NOW)["services"] == ["match"]


TRAINING_TITLE = "Entrenamiento Miércoles 26 de Noviembre de 2025 - 11:00 AM"  # the old details name, byte for byte


def test_the_training_title_is_the_old_generated_name():
    assert training_title("2025-11-26T16:00:00+00:00") == TRAINING_TITLE
    assert training_title(1764172800000) == TRAINING_TITLE
    assert training_title("2025-11-26T23:30:00+00:00") == "Entrenamiento Miércoles 26 de Noviembre de 2025 - 6:30 PM"
    assert training_title(None) == "Entrenamiento"


def test_a_training_title_is_always_generated_and_a_typed_one_is_ignored():
    item = new_event(body(category="training", title="Entreno", start_at=1764172800000, end_at=None),
                     event_id="e", account_id="a", now=NOW)
    assert item["title"] == TRAINING_TITLE
    item = new_event(body(category="training", title=None, start_at=1764172800000, end_at=None),
                     event_id="e", account_id="a", now=NOW)
    assert item["title"] == TRAINING_TITLE  # no title needed for a training


def test_a_training_title_follows_its_start_and_a_new_training_gets_one():
    training = {"id": "e1", "workspace_id": "ws1", "type": "training", "category": "training",
                "title": TRAINING_TITLE, "start_at": "2025-11-26T16:00:00+00:00"}
    moved = update_fields({"start_at": "2025-11-26T23:30:00+00:00", "title": "Entreno"}, training)
    assert moved["title"] == "Entrenamiento Miércoles 26 de Noviembre de 2025 - 6:30 PM"
    assert update_fields({"title": "Entreno"}, training) == {}  # a typed title for a training is ignored
    match = {**training, "type": "match", "category": "match", "title": "vs Rojos"}
    assert update_fields({"category": "training"}, match)["title"] == TRAINING_TITLE
    assert update_fields({"category": "match", "title": "vs Azules"}, training)["title"] == "vs Azules"


def test_the_generated_title_at_noon_midnight_and_for_an_all_day_date():
    assert training_title("2025-11-26T17:00:00+00:00") == "Entrenamiento Miércoles 26 de Noviembre de 2025 - 12:00 PM"
    assert training_title("2025-11-27T05:00:00+00:00") == "Entrenamiento Jueves 27 de Noviembre de 2025 - 12:00 AM"
    assert training_title("2025-11-27") == "Entrenamiento Jueves 27 de Noviembre de 2025 - 12:00 AM"


def test_every_write_of_a_training_normalizes_a_typed_title_and_a_legacy_category():
    typed = {"id": "e1", "workspace_id": "ws1", "type": "training", "category": "training", "title": "Entreno",
             "start_at": "2025-11-26T16:00:00+00:00"}
    assert update_fields({}, typed) == {"title": TRAINING_TITLE}  # an empty edit normalizes it
    assert update_fields({"location": "Sede"}, typed) == {"location": "Sede", "title": TRAINING_TITLE}
    money = {"id": "e2", "workspace_id": "ws1", "type": "other", "category": "money", "title": "Cuota"}
    assert update_fields({}, money) == {"category": "other", "type": "other"}
    unknown = {**money, "category": "fiesta"}
    assert update_fields({"location": "x"}, unknown) == {"location": "x", "category": "other", "type": "other"}


def test_an_empty_edit_leaves_a_match_title_and_a_training_turned_match_keeps_its_title():
    match = {"id": "e1", "workspace_id": "ws1", "type": "match", "category": "match", "title": "vs Rojos",
             "start_at": "2025-11-26T16:00:00+00:00"}
    assert update_fields({}, match) == {}
    training = {**match, "type": "training", "category": "training", "title": TRAINING_TITLE}
    assert update_fields({"category": "match"}, training) == {"category": "match", "type": "match"}


def test_matches_friendlies_and_others_need_their_typed_title():
    for category in ("match", "friendly", "other"):
        with pytest.raises(EventValidationError, match="title"):
            new_event(body(category=category, title=None), event_id="e", account_id="a", now=NOW)


def test_details_come_from_the_stored_marker_never_from_the_id():
    assert has_details({"id": "cm_m1", "has_details": True}) and has_details({"id": "a1b2", "has_details": True})
    for item in ({"id": "event_1"}, {"id": "a1b2", "has_details": False}, {"id": "x", "has_details": "yes"}):
        assert not has_details(item)


def test_a_new_event_has_details_unless_told_otherwise_and_the_body_cannot_set_it():
    assert new_event(body(), event_id="e", account_id="a", now=NOW)["has_details"] is True
    assert new_event(body(), event_id="e", account_id="a", now=NOW, has_details=False)["has_details"] is False
    with pytest.raises(EventValidationError, match="Unknown"):
        new_event(body(has_details=False), event_id="e", account_id="a", now=NOW)


# ── create ──

def body(**over):
    base = {"workspace_id": "ws1", "title": "vs Rojos", "category": "match", "start_at": START_MS, "end_at": END_MS,
            "location": "Cancha 1"}
    base.update(over)
    return base


def test_a_new_event_gets_the_old_defaults_and_the_write_markers():
    item = new_event(body(), event_id="e1", account_id="acc1", now=NOW)
    assert item == {
        "id": "e1", "account_id": "acc1", "workspace_id": "ws1", "type": "match", "category": "match",
        "title": "vs Rojos", "start_at": START, "end_at": END, "all_day": False, "location": "Cancha 1",
        "scores": {"home": 0, "away": 0}, "images": [], "services": ["match"],
        "content": "", "tags": [], "publish": "draft", "staff": [], "created_at": NOW, "updated_at": NOW,
        "app_written_at": NOW, "has_details": True}


def test_services_default_from_the_group_and_the_category_like_the_old_builder():
    assert new_event(body(workspace_id="male"), event_id="e", account_id="a", now=NOW)["services"] == [
        "Vittoria Masculino", "match"]
    assert new_event(body(category=None), event_id="e", account_id="a", now=NOW)["services"] == []


def test_create_needs_a_workspace_a_title_and_a_start():
    for missing in ("workspace_id", "title", "start_at"):
        with pytest.raises(EventValidationError, match=missing):
            new_event(body(**{missing: None}), event_id="e", account_id="a", now=NOW)


def test_create_rejects_unknown_fields_so_a_body_never_writes_ids_or_maps_it_does_not_own():
    for field in ("id", "account_id", "participants", "lineup", "lineup_saved_at", "app_written_at",
                  "calendar_event_id"):
        with pytest.raises(EventValidationError, match="Unknown"):
            new_event(body(**{field: "x"}), event_id="e", account_id="a", now=NOW)


def test_type_is_derived_from_the_category_and_a_given_type_must_agree():
    assert new_event(body(category="other"), event_id="e", account_id="a", now=NOW)["type"] == "other"
    assert new_event(body(category="friendly"), event_id="e", account_id="a", now=NOW)["type"] == "match"
    item = new_event(body(category=None, type="training"), event_id="e", account_id="a", now=NOW)
    assert item["type"] == "training" and item["category"] == "training"
    with pytest.raises(EventValidationError):
        new_event(body(type="training"), event_id="e", account_id="a", now=NOW)
    with pytest.raises(EventValidationError):
        new_event(body(type="money"), event_id="e", account_id="a", now=NOW)


def test_dates_are_stored_as_utc_iso_and_must_be_readable_and_ordered():
    assert new_event(body(start_at="2025-11-24T11:00:00-05:00", end_at=None), event_id="e", account_id="a",
                     now=NOW)["start_at"] == START
    with pytest.raises(EventValidationError):
        new_event(body(start_at="garbage"), event_id="e", account_id="a", now=NOW)
    with pytest.raises(EventValidationError, match="before"):
        new_event(body(start_at=END_MS, end_at=START_MS), event_id="e", account_id="a", now=NOW)


def test_field_types_are_checked():
    for bad in ({"title": 3}, {"all_day": "yes"}, {"tags": ["a", 1]}, {"staff": "u1"},
                {"scores": {"home": -1, "away": 0}}, {"scores": {"home": 1.5}}, {"scores": {"home": True}},
                {"scores": {"home": 1, "extra": 2}}):
        with pytest.raises(EventValidationError):
            new_event(body(**bad), event_id="e", account_id="a", now=NOW)


def test_the_retired_maps_are_not_body_fields():
    for name in RETIRED_ATTRIBUTES:
        with pytest.raises(EventValidationError, match="Unknown"):
            new_event(body(**{name: {}}), event_id="e", account_id="a", now=NOW)
        with pytest.raises(EventValidationError, match="Unknown"):
            update_fields({name: {}}, EXISTING_EVENT)


EXISTING_EVENT = {"id": "e1", "workspace_id": "ws1", "start_at": "2025-11-24T16:00:00+00:00"}


def test_blank_index_keys_and_none_values_are_never_stored():
    item = new_event(body(end_at="", competition_id="", color=None), event_id="e", account_id="a", now=NOW)
    assert not {"end_at", "competition_id", "color"} & item.keys()
    assert None not in item.values()


# ── update ──

EXISTING = {"id": "e1", "account_id": "acc1", "workspace_id": "ws1", "start_at": START, "end_at": END,
            "competition_id": "ct1", "title": "vs Rojos"}


def test_update_returns_only_the_given_fields_and_none_leaves_an_attribute_as_is():
    assert update_fields({"title": "Final", "location": None, "scores": {"home": 2, "away": 1}}, EXISTING) == {
        "title": "Final", "scores": {"home": 2, "away": 1}}


def test_update_removes_end_and_competition_with_blank():
    assert update_fields({"end_at": "", "competition_id": ""}, EXISTING) == {"end_at": None, "competition_id": None}


def test_update_never_moves_an_event_to_another_workspace():
    assert update_fields({"workspace_id": "ws1"}, EXISTING) == {}
    with pytest.raises(EventValidationError):
        update_fields({"workspace_id": "ws2"}, EXISTING)


def test_update_checks_the_window_against_the_stored_dates_and_refuses_an_empty_title():
    with pytest.raises(EventValidationError):
        update_fields({"end_at": "2025-11-24T10:00:00+00:00"}, EXISTING)
    with pytest.raises(EventValidationError):
        update_fields({"start_at": ""}, EXISTING)
    with pytest.raises(EventValidationError):
        update_fields({"title": "  "}, EXISTING)
    assert update_fields({"category": "training"}, EXISTING) == {
        "category": "training", "type": "training", "title": "Entrenamiento Lunes 24 de Noviembre de 2025 - 11:00 AM"}
