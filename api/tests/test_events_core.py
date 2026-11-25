from decimal import Decimal

from core.events import (
    EVENT_FIELDS, Sources, build_event, calendar_view, candidate_ids, compare, diff_by_id, event_id_for, event_type,
    group_all, link_anomalies, match_paired, next_events_projection, public_event, resolve, source_ids, to_utc_iso,
    tour_paired,
)

NOW = "2026-11-24T10:00:00+00:00"
START_MS, END_MS = 1764000000000, 1764007200000  # 2025-11-24 16:00 and 18:00 UTC
START, END = "2025-11-24T16:00:00+00:00", "2025-11-24T18:00:00+00:00"


def cal(**over):
    base = {"id": "c1", "account_id": "acc1", "title": "vs Rojos", "category": "match", "event_start": START_MS,
            "event_end": END_MS, "user_group": "ws1", "event_location": "Cancha 1", "all_day": False,
            "tour_id": "t1", "club_match_id": "m1", "participants": {}}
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


def getter(*items_by_kind):
    store = {}
    for kind, items in items_by_kind:
        for item in items:
            store[(kind, item["id"])] = item
    return lambda kind, item_id: store.get((kind, item_id))


# ── to_utc_iso ───────────────────────────────────────────────────────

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


def test_to_utc_iso_is_none_for_absent_or_garbage():
    for raw in (None, "", True, "garbage", "nan", float("inf"), {"x": 1}):
        assert to_utc_iso(raw) is None


def test_event_type_keeps_training_and_match_only():
    assert [event_type(c) for c in ("training", "match", "money", "other", None)] == [
        "training", "match", "other", "other", "other"]


# ── pairing and identity ─────────────────────────────────────────────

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


def test_candidate_ids_cover_every_form_and_skip_empty():
    assert candidate_ids(calendar_ids=["c1", None], tour_ids=["t1", ""], match_ids=["m1"]) == {"t1", "cal_c1", "cm_m1"}


# ── build_event ──────────────────────────────────────────────────────

def test_a_full_group_merges_the_three_sources():
    assert build_event(Sources(cal(), tour(), match()), NOW) == {
        "id": "t1", "account_id": "acc1", "origin": "calendar", "type": "match", "category": "match",
        "title": "vs Rojos", "start_at": START, "end_at": END, "all_day": False, "workspace_id": "ws1",
        "location": "Cancha 1", "scores": {"home": 2, "away": 1}, "opponent": "vs Rojos", "competition_id": "ct1",
        "tour_id": "t1", "calendar_event_id": "c1", "club_match_id": "m1", "synced_at": NOW,
    }


def test_the_calendar_wins_for_scheduling_and_the_tour_fills_gaps():
    item = build_event(Sources(cal(title="Calendario", event_location=""), tour(tour_name="Tour",
                                                                                 event_location="Sede")), NOW)
    assert item["title"] == "Calendario" and item["location"] == "Sede"
    assert "opponent" not in item and "competition_id" not in item and "club_match_id" not in item


def test_a_tour_only_event():
    item = build_event(Sources(tour=tour(calendar_event_id=None)), NOW)
    assert item["id"] == "t1" and item["origin"] == "tour_only" and item["all_day"] is False
    assert item["start_at"] == START and item["scores"] == {"home": 2, "away": 1}
    assert "calendar_event_id" not in item


def test_a_match_only_event_is_an_all_day_match_without_scores():
    item = build_event(Sources(match=match(calendar_event_id=None)), NOW)
    assert item == {
        "id": "cm_m1", "account_id": "acc1", "origin": "match_only", "type": "match", "category": "match",
        "title": "vs Rojos", "start_at": "2025-11-24T05:00:00+00:00", "all_day": True, "workspace_id": "ws1",
        "opponent": "vs Rojos", "competition_id": "ct1", "club_match_id": "m1", "synced_at": NOW,
    }


def test_a_money_calendar_event_is_other_and_keeps_its_category():
    item = build_event(Sources(calendar=cal(category="money", tour_id=None, club_match_id=None)), NOW)
    assert item["type"] == "other" and item["category"] == "money" and item["id"] == "cal_c1"


def test_absent_values_are_omitted_never_none():
    item = build_event(Sources(tour={"id": "t9", "account_id": "acc1"}), NOW)
    assert item == {"id": "t9", "account_id": "acc1", "origin": "tour_only", "type": "other", "all_day": False,
                    "tour_id": "t9", "synced_at": NOW}
    assert build_event(Sources(), NOW) is None


# ── grouping ─────────────────────────────────────────────────────────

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


def test_resolve_from_any_source_finds_the_same_group_as_group_all():
    get = getter(("calendar", CALS), ("tour", TOURS), ("match", MATCHES))
    expected = {event_id_for(g): g for g in group_all(CALS, TOURS, MATCHES)}
    starts = [{"calendar_id": c["id"]} for c in CALS] + [{"tour_id": t["id"]} for t in TOURS] + \
             [{"match_id": m["id"]} for m in MATCHES]
    for start in starts:
        found = resolve(get, **start)
        assert found == expected[event_id_for(found)], start


def test_resolve_of_a_missing_source_is_empty():
    get = getter(("calendar", []), ("tour", []), ("match", []))
    assert resolve(get, tour_id="nope") == Sources() == resolve(get, calendar_id="x") == resolve(get, match_id="y")
    assert resolve(get) == Sources()


def test_resolve_never_pairs_across_accounts():
    get = getter(("calendar", [cal()]), ("tour", [tour(account_id="acc2")]), ("match", []))
    assert resolve(get, calendar_id="c1") == Sources(calendar=cal())


# ── reconcile helpers ────────────────────────────────────────────────

def test_compare_reports_missing_extra_and_different_ignoring_decimal_and_sync_time():
    expected = [build_event(Sources(cal(), tour(), match()), NOW), build_event(Sources(tour=tour(id="t4")), NOW)]
    stored = [dict(expected[0], synced_at="older", scores={"home": Decimal("2"), "away": Decimal("1")}),
              {"id": "cm_gone", "account_id": "acc1"}]
    assert compare(expected, stored) == {"missing": ["t4"], "extra": ["cm_gone"], "different": []}
    stored[0]["title"] = "Otro"
    assert compare(expected, stored)["different"] == [("t1", {"title": ("vs Rojos", "Otro")})]


def test_event_fields_do_not_include_sync_time():
    assert "synced_at" not in EVENT_FIELDS and "id" not in EVENT_FIELDS


def test_source_ids_include_the_id_encoded_source():
    assert source_ids({"id": "cal_c1"}) == {"calendar_ids": ["c1"], "tour_ids": [], "match_ids": []}
    assert source_ids({"id": "cm_m1", "calendar_event_id": "c9"}) == {
        "calendar_ids": ["c9"], "tour_ids": [], "match_ids": ["m1"]}
    assert source_ids({"id": "t1", "tour_id": "t1", "club_match_id": "m1"}) == {
        "calendar_ids": [], "tour_ids": ["t1"], "match_ids": ["m1"]}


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
    assert report["divergent_start"] == [] and report["divergent_type"] == []


def test_link_anomalies_report_paired_sources_that_disagree():
    report = link_anomalies([cal(event_start=START_MS + 3_600_000, category="training")], [tour()], [match()])
    assert report["divergent_start"] == ["c1"] and report["divergent_type"] == ["c1"]
    assert report["divergent_workspace"] == []


def test_derive_all_builds_one_event_per_group():
    from core.events import derive_all
    assert sorted(e["id"] for e in derive_all(CALS, TOURS, MATCHES, NOW)) == ["cal_c3", "cm_m5", "t1", "t2", "t3", "t4"]


def test_same_environment_needs_every_table_in_the_same_stack():
    from core.events import same_environment
    assert same_environment("jmanage-dev-Tour", "jmanage-dev-Event", "jmanage-dev-Calendar")
    assert same_environment("jmanage-Tour", "jmanage-Event")
    assert not same_environment("jmanage-dev-Tour", "jmanage-Event")


# ── step 2 web reads: description, color, RSVP list (Calendar only) ──

def test_description_color_and_participants_come_from_the_calendar_only():
    item = build_event(Sources(cal(description="Traer peto", color="#00AB55", participants={"u1": "Ana", "u2": "Luis"}),
                               tour(description="tour text", color="#FF0000"), match()), NOW)
    assert item["description"] == "Traer peto" and item["color"] == "#00AB55"
    assert item["participants"] == {"u1": "Ana", "u2": "Luis"}


def test_empty_or_malformed_participants_and_blank_texts_are_omitted():
    for raw in ({}, None, ["u1"], "u1"):
        item = build_event(Sources(cal(participants=raw, description="", color=None)), NOW)
        assert not {"participants", "description", "color"} & item.keys()


def test_participant_names_are_kept_as_strings():
    item = build_event(Sources(cal(participants={"u1": None, "u2": "Luis"})), NOW)
    assert item["participants"] == {"u1": "", "u2": "Luis"}


def test_tour_only_and_match_only_events_have_no_rsvp_fields():
    for sources in (Sources(tour=tour(calendar_event_id=None)), Sources(match=match(calendar_event_id=None))):
        assert not {"participants", "description", "color"} & build_event(sources, NOW).keys()


def test_the_new_fields_are_compared_by_the_reconcile():
    assert {"description", "color", "participants"} <= set(EVENT_FIELDS)
    expected = [build_event(Sources(cal(participants={"u1": "Ana"})), NOW)]
    stored = [build_event(Sources(cal(participants={})), NOW)]
    assert compare(expected, stored)["different"] == [("cal_c1", {"participants": ({"u1": "Ana"}, None)})]


def test_non_string_participant_names_and_non_string_texts_are_dropped():
    item = build_event(Sources(cal(participants={"u1": {"x": 1}, "u2": Decimal("3"), "u3": "Luis"},
                                   description={"a": 1}, color=Decimal("5"))), NOW)
    assert item["participants"] == {"u3": "Luis"}
    assert "description" not in item and "color" not in item


def test_blank_whitespace_texts_are_omitted():
    item = build_event(Sources(cal(description="   ", color="\n")), NOW)
    assert "description" not in item and "color" not in item


# ── GET /events views ────────────────────────────────────────────────

def test_public_event_hides_the_tenant_sync_fields_and_foreign_attributes():
    item = {**build_event(Sources(cal(participants={"u1": "Ana"}), tour(), match()), NOW),
            "created_at": NOW, "archived": True}
    out = public_event(item)
    assert not {"account_id", "synced_at", "created_at", "archived"} & out.keys()
    assert out["id"] == "t1" and out["calendar_event_id"] == "c1" and out["participants"] == {"u1": "Ana"}


def test_public_event_turns_decimals_into_numbers():
    out = public_event({"id": "t1", "scores": {"home": Decimal("2"), "away": Decimal("0")}})
    assert out == {"id": "t1", "scores": {"home": 2, "away": 0}}


def test_an_event_and_its_calendar_item_project_the_same_for_next_events():
    calendar_item = {"id": "c1", "title": "vs Rojos", "start": Decimal(START_MS), "end": Decimal(END_MS),
                     "location": "Cancha 1", "description": "Traer peto", "color": "#00AB55",
                     "participants": {"u1": "Ana"}, "group": "ws1", "tourId": "t1"}
    event = build_event(Sources(cal(description="Traer peto", color="#00AB55", participants={"u1": "Ana"}),
                                tour(), match()), NOW)
    assert next_events_projection([calendar_item]) == next_events_projection([calendar_view(event)])


def test_calendar_view_carries_only_paired_ids():
    view = calendar_view(build_event(Sources(cal()), NOW))  # cal() points at t1/m1, which are not paired here
    assert view["id"] == "c1" and view["tourId"] is None and view["clubMatchId"] is None
    assert view["participants"] == {}


def test_next_events_projection_normalizes_blanks_and_drops_items_without_a_start():
    rows = next_events_projection([{"id": "c1", "start": "2025-11-24T11:00:00", "description": "", "participants": None},
                                   {"id": "c2", "start": None}])
    assert rows == [{"id": "c1", "title": None, "start": "2025-11-24T16:00:00+00:00", "location": None,
                     "description": None, "color": None, "participants": {}}]


def test_diff_by_id_reports_ids_and_field_names_only():
    left = [{"id": "a", "title": "x", "color": "1"}, {"id": "b", "title": "y"}]
    right = [{"id": "a", "title": "x", "color": "2"}, {"id": "c", "title": "z"}]
    assert diff_by_id(left, right) == {"missing": ["b"], "extra": ["c"], "different": [("a", ["color"])]}


def test_to_utc_iso_is_none_for_instants_outside_the_representable_range():
    for raw in ("9999-12-31T23:00:00", "0001-01-01T00:00:00+14:00", "9999-12-31T23:59:59"):
        assert to_utc_iso(raw) is None


def test_next_events_projection_normalizes_like_build_event():
    row = {"id": "c1", "start": START_MS, "title": "vs Rojos", "location": "Cancha 1", "description": "   ", "color": " \n",
           "participants": {"u1": "Ana", "u2": 5, "u3": None}}
    out = next_events_projection([row])[0]
    assert out["description"] is None and out["color"] is None
    assert out["participants"] == {"u1": "Ana", "u3": ""}
    event = build_event(Sources(cal(description="   ", color=" \n", participants=row["participants"])), NOW)
    assert next_events_projection([row]) == next_events_projection([calendar_view(event)])
