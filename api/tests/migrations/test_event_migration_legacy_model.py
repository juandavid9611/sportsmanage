"""migrations/event_migration/legacy_model.py: the old grouping and pairing, the canonical Event built from a group,
its digest, and the inverse used by the rollback copy. Pure (no AWS)."""
import json
import pathlib
from decimal import Decimal

import pytest

from migrations.event_migration.legacy_model import (
    BUILD_VERSION, _canonical, build_event_with_notes, migration_notes,
    DROPPED, Sources, build_event, digest, event_id_for, group_all, invert, link_anomalies, match_paired, origin,
    same_environment, tour_paired, unknown_attributes,
)

NOW = "2026-11-24T10:00:00+00:00"
START_MS, END_MS = 1764000000000, 1764007200000  # 2025-11-24 16:00 and 18:00 UTC
START, END = "2025-11-24T16:00:00+00:00", "2025-11-24T18:00:00+00:00"
GOLDEN = pathlib.Path(__file__).resolve().parent.parent / "fixtures" / "event_migration" / "stored_sources.json"


def cal(**over):
    base = {"id": "c1", "account_id": "acc1", "title": "vs Rojos", "category": "match", "event_start": START_MS,
            "event_end": END_MS, "user_group": "ws1", "event_location": "Cancha 1", "all_day": False,
            "tour_id": "t1", "club_match_id": "m1", "participants": {}, "create_tour": True}
    base.update(over)
    return base


def tour(**over):
    base = {"id": "t1", "account_id": "acc1", "tour_name": "vs Rojos", "event_type": "match", "user_group": "ws1",
            "available": {"startDate": START_MS, "endDate": END_MS}, "scores": {"home": Decimal("2"), "away": Decimal("1")},
            "event_location": "Cancha 1", "calendar_event_id": "c1", "bookers": {}}
    base.update(over)
    return base


def match(**over):
    base = {"id": "m1", "account_id": "acc1", "workspace_id": "ws1", "tournament_id": "ct1", "date": "2025-11-24",
            "rival": "vs Rojos", "calendar_event_id": "c1", "lineup": None}
    base.update(over)
    return base


# ── pairing, identity, grouping (ported from the old core/events tests) ──

def test_pairing_needs_both_pointers_and_the_same_account():
    assert tour_paired(cal(), tour()) and match_paired(cal(), match())
    assert not tour_paired(cal(), tour(calendar_event_id="other"))
    assert not tour_paired(cal(tour_id="other"), tour())
    assert not tour_paired(cal(), tour(account_id="acc2"))
    assert not match_paired(cal(), match(calendar_event_id=None))
    assert not tour_paired(None, tour()) and not match_paired(cal(), None)


def test_event_id_prefers_the_tour_then_the_calendar_then_the_match():
    assert event_id_for(Sources(cal(), tour(), match())) == "t1"
    assert event_id_for(Sources(calendar=cal())) == "cal_c1"
    assert event_id_for(Sources(match=match())) == "cm_m1"
    assert event_id_for(Sources()) is None


def test_origin_buckets_of_the_dry_run():
    assert origin(Sources(cal(), tour())) == "calendar" == origin(Sources(calendar=cal()))
    assert origin(Sources(tour=tour())) == "detail_only"
    assert origin(Sources(match=match())) == "match_only"


CALS = [cal(), cal(id="c2", tour_id="t2", club_match_id=None), cal(id="c3", tour_id="t3", club_match_id="m3")]
TOURS = [tour(), tour(id="t2", calendar_event_id="c2"), tour(id="t3", calendar_event_id="cX"),
         tour(id="t4", calendar_event_id=None)]
MATCHES = [match(), match(id="m3", calendar_event_id="c3"), match(id="m5", calendar_event_id=None)]


def test_group_all_puts_every_source_in_exactly_one_group():
    groups = {event_id_for(g): g for g in group_all(CALS, TOURS, MATCHES)}
    assert sorted(groups) == ["cal_c3", "cm_m5", "t1", "t2", "t3", "t4"]
    assert groups["t1"].match["id"] == "m1"
    assert groups["cal_c3"].tour is None and groups["cal_c3"].match["id"] == "m3"  # t3 points elsewhere
    assert groups["t3"].calendar is None


def test_group_all_never_pairs_across_accounts():
    groups = group_all([cal()], [tour(account_id="acc2")], [])
    assert sorted(event_id_for(g) for g in groups) == ["cal_c1", "t1"]


def test_link_anomalies_list_every_broken_or_one_sided_link():
    cals = CALS + [cal(id="c6", tour_id="gone", club_match_id="gone"), cal(id="c7", tour_id=None, club_match_id=None)]
    tours = TOURS + [tour(id="t8", calendar_event_id="missing")]
    report = link_anomalies(cals, tours, MATCHES + [match(id="m9", calendar_event_id="missing")])
    assert report["tour_without_calendar"] == ["t4"]
    assert report["tour_dangling_calendar"] == ["t3", "t8"]
    assert report["calendar_tour_one_sided"] == ["c3"]
    assert report["calendar_dangling_tour"] == ["c6"] and report["calendar_dangling_match"] == ["c6"]
    assert report["calendar_without_tour"] == ["c7"]
    assert report["match_dangling_calendar"] == ["m9"]
    assert all(report[k] == [] for k in report if k.startswith("divergent_"))


def test_link_anomalies_report_every_paired_field_the_event_cannot_keep_twice():
    report = link_anomalies(
        [cal(event_start=START_MS + 3_600_000, event_end=END_MS + 1000_000, category="training", title="Cal",
             event_location="A", user_group="ws1")],
        [tour(tour_name="Tour", event_location="B", user_group="ws2")],
        [match(date="2025-11-30", workspace_id="ws3")])
    for key in ("divergent_start", "divergent_end", "divergent_type", "divergent_location",
                "divergent_workspace", "divergent_match_date", "divergent_match_workspace"):
        assert report[key] == ["c1"], key
    assert report["divergent_title"] == []  # the calendar says training: its title is generated


def test_a_paired_match_on_the_bogota_date_of_the_calendar_start_is_not_divergent():
    late = 1764039600000  # 2025-11-25 03:00 UTC = 2025-11-24 22:00 Bogota
    report = link_anomalies([cal(event_start=late)], [tour(available={"startDate": late, "endDate": END_MS})],
                            [match(date="2025-11-24")])
    assert report["divergent_match_date"] == []


def test_same_environment_needs_every_table_in_the_same_stack():
    assert same_environment("jmanage-dev-Tour", "jmanage-dev-ClubEvent", "jmanage-dev-Calendar")
    assert same_environment("jmanage-Tour", "jmanage-ClubEvent")
    assert not same_environment("jmanage-dev-Tour", "jmanage-ClubEvent")


def test_unknown_attributes_are_reported_by_name():
    assert unknown_attributes(Sources(cal(archived=True), tour(group="ws1"), match(note="x"))) == {
        "calendar": ["archived"], "match": ["note"]}
    assert unknown_attributes(Sources(cal(), tour(), match())) == {}


# ── build_event: the canonical item (section 2) ──

def test_a_full_group_merges_the_three_sources_with_d12_precedence():
    item = build_event(Sources(
        cal(description="Traer peto", color="#00AB55", participants={"u1": "Ana"}),
        tour(images=["k/1.jpg"], services=["match"], content="<p>x</p>", tags=["a"], publish="draft",
             tour_guides=["u9"], bookers={"u1": {"id": "u1", "goals": 1}}, created_at="2026-01-01T10:00:00"),
        match(lineup={"entries": [], "saved_at": NOW}, created_at="2026-01-02T00:00:00+00:00",
              updated_at="2026-01-03T00:00:00+00:00")), NOW)
    assert item == {
        "id": "t1", "account_id": "acc1", "workspace_id": "ws1", "type": "match", "category": "match",
        "title": "vs Rojos", "start_at": START, "end_at": END, "all_day": False, "location": "Cancha 1",
        "description": "Traer peto", "color": "#00AB55", "participants": {"u1": "Ana"},
        "bookers": {"u1": {"id": "u1", "goals": 1}}, "scores": {"home": Decimal("2"), "away": Decimal("1")},
        "images": ["k/1.jpg"], "services": ["match"], "content": "<p>x</p>", "tags": ["a"], "publish": "draft",
        "staff": ["u9"], "opponent": "vs Rojos", "competition_id": "ct1", "lineup": {"entries": [], "saved_at": NOW},
        "calendar_event_id": "c1", "club_match_id": "m1", "has_details": True, "created_at": "2026-01-01T10:00:00",
        "updated_at": NOW,
        "migrated_at": NOW, "migration_digest": item["migration_digest"],
    }
    assert len(item["migration_digest"]) == 64


def test_the_calendar_wins_for_scheduling_and_the_tour_fills_gaps():
    item = build_event(Sources(cal(title="Calendario", event_location="", user_group="ws1"),
                               tour(tour_name="Tour", event_location="Sede", user_group="ws2")), NOW)
    assert item["title"] == "Calendario" and item["location"] == "Sede" and item["workspace_id"] == "ws1"
    assert not {"opponent", "competition_id", "club_match_id", "lineup"} & item.keys()


def test_a_detail_only_event_keeps_the_tour_id_and_has_no_calendar_id():
    item = build_event(Sources(tour=tour(calendar_event_id=None)), NOW)
    assert item["id"] == "t1" and item["all_day"] is False and item["start_at"] == START
    assert "calendar_event_id" not in item and "participants" not in item


def test_a_match_only_event_is_an_all_day_match_at_midnight_bogota():
    item = build_event(Sources(match=match(calendar_event_id=None)), NOW)
    assert {k: item[k] for k in ("id", "type", "category", "title", "start_at", "all_day", "opponent",
                                 "competition_id", "club_match_id", "workspace_id")} == {
        "id": "cm_m1", "type": "match", "category": "match", "title": "vs Rojos",
        "start_at": "2025-11-24T05:00:00+00:00", "all_day": True, "opponent": "vs Rojos", "competition_id": "ct1",
        "club_match_id": "m1", "workspace_id": "ws1"}
    assert "end_at" not in item and "scores" not in item and "lineup" not in item


def test_a_calendar_only_event_is_prefixed_and_keeps_its_legacy_id():
    item = build_event(Sources(calendar=cal(category="money", tour_id=None, club_match_id=None)), NOW)
    assert item["id"] == "cal_c1" and item["calendar_event_id"] == "c1"
    assert item["type"] == "other" and item["category"] == "other"  # money is other now


def test_absent_values_are_omitted_never_none_and_index_keys_never_empty():
    item = build_event(Sources(tour={"id": "t9", "account_id": "acc1", "user_group": "", "available": {
        "startDate": "garbage"}, "content": None, "bookers": "malformed"}), NOW)
    assert item == {"id": "t9", "account_id": "acc1", "type": "other", "category": "other", "all_day": False,
                    "has_details": True,
                    "created_at": NOW,
                    "updated_at": NOW, "migrated_at": NOW, "migration_digest": item["migration_digest"]}
    assert None not in item.values()
    assert build_event(Sources(), NOW) is None


def test_created_at_is_the_earliest_source_instant():
    item = build_event(Sources(cal(), tour(created_at="2026-01-05T10:00:00"),
                               match(created_at="2026-01-05T09:00:00+00:00")), NOW)
    assert item["created_at"] == "2026-01-05T09:00:00+00:00"


# ── digest ──

def test_digest_is_stable_across_decimal_int_and_key_order_and_changes_with_any_value():
    a = Sources(cal(), tour(), match())
    b = Sources(dict(reversed(list(cal().items()))), tour(scores={"away": 1, "home": 2}), match())
    assert digest(a) == digest(b)
    assert digest(a) != digest(Sources(cal(title="Otro"), tour(), match()))
    assert digest(a) != digest(Sources(cal(), tour(), None))


# ── invert and the round trip ──

def comparable(kind, item, group):
    """A source item minus what the Event drops on purpose: None-valued attributes (absent), the flags and stray
    keys of DROPPED, a pointer that does not point at a member of the group, the raw date formats (compared as UTC
    instants) and the per-source timestamps (one created_at and the migration time as updated_at)."""
    out = {k: v for k, v in (item or {}).items() if v is not None}
    members = {k: (v or {}).get("id") for k, v in group.items().items()}
    for key in DROPPED[kind]:
        target = {"tour_id": "tour", "club_match_id": "match", "calendar_event_id": "calendar"}.get(key)
        if target is None or out.get(key) != members[target]:
            out.pop(key, None)
    out.pop("updated_at", None)
    if sum(1 for v in group.items().values() if v) > 1:
        out.pop("created_at", None)
    from core.events import to_utc_iso
    for key in ("event_start", "event_end"):
        if key in out:
            out[key] = to_utc_iso(out[key])
    if isinstance(out.get("available"), dict):
        out["available"] = {k: to_utc_iso(v) for k, v in out["available"].items() if v is not None}
    return json.loads(json.dumps(out, default=lambda d: int(d) if d == int(d) else float(d)))


# What the owner decisions D14 and D15 change on purpose: a training's title is generated (its calendar title may
# move to the description), and money and unknown categories become other.
def decided(group):
    category = (group.calendar or {}).get("category") or (group.tour or {}).get("event_type")
    skip = ()
    if category == "training":
        skip += ("title", "tour_name", "description")
    if category not in (None, "match", "training", "friendly", "other"):
        skip += ("category", "event_type")
    return skip


def assert_round_trip(group, skip=()):
    skip = tuple(skip) + decided(group)
    back = invert(build_event(group, NOW))
    for kind, item in group.items().items():
        got = back.items()[kind]
        assert (got is None) == (item is None), kind
        if item is not None:
            expected, actual = comparable(kind, item, group), comparable(kind, got, group)
            for key in skip:
                expected.pop(key, None), actual.pop(key, None)
            assert actual == expected, kind


FIXTURE_GROUPS = [
    Sources(cal(description="d", color="#000", participants={"u1": "Ana"}),
            tour(images=["k"], services=["s"], content="c", tags=["t"], publish="draft", tour_guides=["u9"],
                 bookers={"u1": {"id": "u1"}}, created_at="2026-01-01T10:00:00"),
            match(lineup={"entries": [{"roster_entry_id": "r1", "called_up": True}], "saved_at": NOW},
                  created_at="2026-01-02T00:00:00+00:00", updated_at="2026-01-03T00:00:00+00:00")),
    Sources(cal(id="c2", tour_id="t2", club_match_id=None, category="training", all_day=True),
            tour(id="t2", calendar_event_id="c2", event_type="training")),
    Sources(tour=tour(id="t4", calendar_event_id=None, created_at="2026-01-01T10:00:00")),
    Sources(match=match(id="m5", calendar_event_id=None, created_at="2026-01-02T00:00:00+00:00")),
    Sources(calendar=cal(id="c7", tour_id="gone", club_match_id=None, category="money")),
    Sources(cal(id="c8", tour_id=None, club_match_id="m8"), None, match(id="m8", calendar_event_id="c8")),
]


@pytest.mark.parametrize("group", FIXTURE_GROUPS, ids=lambda g: event_id_for(g))
def test_invert_of_build_event_gives_back_every_non_dropped_attribute(group):
    assert_round_trip(group)


def golden_groups():
    stored = json.loads(GOLDEN.read_text(encoding="utf-8"))
    return group_all(stored["calendar"], stored["tour"], stored["club_match"])


def test_the_golden_sources_round_trip_except_what_the_dry_run_reports_as_divergent():
    stored = json.loads(GOLDEN.read_text(encoding="utf-8"))
    report = link_anomalies(stored["calendar"], stored["tour"], stored["club_match"])
    # The old CalendarService named every training's details "Entrenamiento <fecha>" while the calendar kept the
    # typed title: the title of a training is now always generated (owner decision 1), so it never diverges.
    assert report["divergent_title"] == []
    groups = golden_groups()
    assert sorted(origin(g) for g in groups) == ["calendar", "calendar", "calendar", "detail_only", "match_only"]
    for group in groups:
        assert_round_trip(group)


def test_invert_of_an_app_created_event_rebuilds_a_paired_calendar_tour_and_match():
    event = {"id": "e1", "account_id": "acc1", "workspace_id": "ws1", "type": "match", "category": "match",
             "title": "vs Azules", "start_at": START, "end_at": END, "all_day": False, "opponent": "Azules",
             "competition_id": "ct1", "club_match_id": "e1", "calendar_event_id": "e1", "has_details": True,
             "created_at": NOW, "updated_at": NOW}
    back = invert(event)
    assert back.calendar["id"] == "e1" and back.tour["id"] == "e1" and back.match["id"] == "e1"
    assert tour_paired(back.calendar, back.tour) and match_paired(back.calendar, back.match)
    assert back.calendar["event_start"] == START_MS and back.tour["available"] == {"startDate": START_MS,
                                                                                    "endDate": END_MS}
    assert back.match["date"] == "2025-11-24" and back.match["rival"] == "Azules"


def test_invert_never_invents_items_from_the_id():
    plain = {"id": "e2", "account_id": "acc1", "title": "x", "start_at": START}
    assert invert(plain) == Sources()  # an app event with no calendar id, no details, no match
    match_only = {**plain, "id": "e3", "club_match_id": "e3", "competition_id": "ct1", "opponent": "Azules"}
    back = invert(match_only)  # a competition match created after R2, never on the calendar
    assert back.calendar is None and back.tour is None and back.match["id"] == "e3"
    assert "calendar_event_id" not in back.match
    linked_cm = {**plain, "id": "cm_m9", "club_match_id": "m9", "calendar_event_id": "cm_m9", "has_details": True}
    back = invert(linked_cm)  # a migrated match put on the calendar after R2: the old code had all three
    assert back.calendar["id"] == "cm_m9" and back.tour["id"] == "cm_m9" and back.match["id"] == "m9"


def test_migrated_events_carry_the_details_marker():
    groups = {event_id_for(g): build_event(g, NOW) for g in FIXTURE_GROUPS}
    assert groups["t1"]["has_details"] is True and groups["t4"]["has_details"] is True
    assert groups["cm_m5"]["has_details"] is False and groups["cal_c7"]["has_details"] is False


def test_invert_of_a_migrated_detail_only_event_has_no_calendar():
    event = build_event(Sources(tour=tour(calendar_event_id=None)), NOW)
    back = invert(event)
    assert back.calendar is None and back.match is None and back.tour["id"] == "t1"
    assert "calendar_event_id" not in back.tour


# ── owner decisions D14 and D15: generated training titles, four categories, build version ──

TRAINING_START_MS = 1764172800000  # 2025-11-26 11:00 Bogota
GENERATED = "Entrenamiento Miércoles 26 de Noviembre de 2025 - 11:00 AM"


def training_group(title="Entreno", description=None):
    return Sources(cal(id="c4", tour_id="t9", club_match_id=None, category="training", title=title,
                       event_start=TRAINING_START_MS, event_end=None, description=description),
                   tour(id="t9", calendar_event_id="c4", event_type="training", tour_name=GENERATED,
                        available={"startDate": TRAINING_START_MS}))


def test_a_training_title_is_generated_and_a_typed_one_moves_to_an_empty_description():
    item = build_event(training_group(), NOW)
    assert item["title"] == GENERATED and item["description"] == "Entreno"
    assert migration_notes(training_group()) == ["description_from_title"]


def test_a_generic_or_already_generated_typed_title_is_not_copied():
    for typed in ("Entrenamiento", "  entrenamiento ", GENERATED):
        item = build_event(training_group(title=typed), NOW)
        assert item["title"] == GENERATED and "description" not in item, typed
        assert migration_notes(training_group(title=typed)) == []


def test_a_typed_title_is_not_preserved_when_the_description_is_taken():
    group = training_group(description="Traer peto")
    item = build_event(group, NOW)
    assert item["description"] == "Traer peto" and migration_notes(group) == ["title_not_preserved"]


def test_a_match_titled_amistoso_becomes_a_friendly_and_a_training_is_only_listed():
    group = Sources(cal(title="Amistoso vs Rojos"), tour(tour_name="Amistoso vs Rojos"), match())
    item = build_event(group, NOW)
    assert (item["category"], item["type"], item["title"]) == ("friendly", "match", "Amistoso vs Rojos")
    assert migration_notes(group) == ["friendly_reclassified"]
    training = training_group(title="Amistoso interno")
    item = build_event(training, NOW)
    assert item["category"] == "training" and "amistoso_in_training" in migration_notes(training)


def test_money_and_unknown_categories_become_other():
    for raw in ("money", "fiesta"):
        group = Sources(calendar=cal(category=raw, tour_id=None, club_match_id=None))
        item = build_event(group, NOW)
        assert item["category"] == "other" and "category_mapped" in migration_notes(group)


def test_divergent_title_is_not_reported_for_trainings():
    group = training_group()
    report = link_anomalies([group.calendar], [group.tour], [])
    assert report["divergent_title"] == []
    report = link_anomalies([cal(title="Cal")], [tour(tour_name="Tour")], [match()])
    assert report["divergent_title"] == ["c1"]


def test_the_digest_covers_the_build_version():
    group = Sources(cal(), tour(), match())
    payload = json.dumps(_canonical(group.items()), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    import hashlib
    assert digest(group) != hashlib.sha256(payload.encode()).hexdigest()  # a version-1 copy reads as changed
    assert BUILD_VERSION == 2


def test_invert_writes_what_the_old_code_understands():
    item = build_event(Sources(cal(title="Amistoso vs Rojos"), tour(tour_name="Amistoso vs Rojos"), match()), NOW)
    back = invert(item)
    assert back.calendar["category"] == "match" and back.tour["event_type"] == "match"


def test_a_detail_only_training_keeps_a_meaningful_tour_name_in_its_description():
    group = Sources(tour=tour(id="t6", calendar_event_id=None, event_type="training", tour_name="Físico en playa",
                              available={"startDate": TRAINING_START_MS}))
    item, notes = build_event_with_notes(group, NOW)
    assert item["title"] == GENERATED and item["description"] == "Físico en playa"
    assert notes == ["description_from_title"] == migration_notes(group)
    generated = Sources(tour=tour(id="t6", calendar_event_id=None, event_type="training", tour_name=GENERATED,
                                  available={"startDate": TRAINING_START_MS}))
    assert migration_notes(generated) == [] and "description" not in build_event(generated, NOW)
