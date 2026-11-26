"""The pure fold of the per-person event data into one Participation row per (event, person) (plan
participation-fold-in, section 3 and D2, D8): one test per rule."""
import copy
import random
from decimal import Decimal

import pytest

from migrations.participation_fold import fold_model as fm

NOW = "2026-12-01T03:00:00+00:00"


def booker(name, **fields):
    """A stored legacy attendance entry (the old wire shape of the event's `bookers` map)."""
    base = {"id": name.lower(), "name": name, "avatarUrl": None, "guests": 1, "approved": True, "late": False,
            "yellowCard": False, "redCard": False, "mvp": False, "goals": Decimal(0), "assists": Decimal(0)}
    return {**base, **fields}


def event(event_id, **fields):
    return {"id": event_id, "account_id": "acc1", "workspace_id": "ws1", "title": f"Evento {event_id}",
            "start_at": "2026-11-20T01:00:00+00:00", "has_details": True, **fields}


def entry(roster_entry_id, **fields):
    return {"roster_entry_id": roster_entry_id, "called_up": True, "status": "titular", "minutes": Decimal(90),
            **fields}


ROSTER = {
    "r1": {"id": "r1", "tournament_id": "ct1", "user_id": "u1"},
    "r2": {"id": "r2", "tournament_id": "ct1", "user_id": "u2"},
    "r3": {"id": "r3", "tournament_id": "ct1", "user_id": "u3"},
    "r4": {"id": "r4", "tournament_id": "ct1", "guest_name": "Invitado"},
    "rx": {"id": "rx", "tournament_id": "ct2", "user_id": "u4"},
}


def stored_booker_row(event_id, user_id, b):
    """The row the step-1 mirror stored for a legacy attendance entry."""
    from migrations.participation_fold.legacy_rows import from_booker
    return from_booker({"id": event_id, "account_id": "acc1"}, user_id, b, "2026-01-01T00:00:00+00:00")


def match(**fields):
    defaults = dict(type="match", competition_id="ct1", club_match_id="m1",
                    participants={"u1": "Ana", "u2": "Beto"},
                    bookers={"u1": booker("Ana", goals=Decimal(1)), "u2": booker("Beto")},
                    lineup={"entries": [entry("r1", goals=Decimal(1)), entry("r2", status="suplente", mvp=True),
                                        entry("r3", goals=Decimal(2), called_up=False, status=""),
                                        entry("r4", goals=Decimal(1)), entry("rx"), entry("r_gone")],
                            "saved_at": "2026-11-20T03:00:00+00:00"})
    return event("e_match", **{**defaults, **fields})


def build(events, rows=(), decisions=None, roster=ROSTER):
    return fm.build(events, roster, list(rows), decisions or {}, NOW)


# ── rule 1: participants ──

def test_participants_only_is_an_rsvp_row_without_attendance():
    plan = build([event("e1", participants={"u1": "Ana"})])
    assert plan.targets == {"e1#u1": {"id": "e1#u1", "account_id": "acc1", "workspace_id": "ws1", "event_id": "e1",
                                      "user_id": "u1", "name": "Ana", "rsvp": "yes"}}
    assert plan.counts["rsvp_only"] == 1
    assert [c["id"] for c in plan.creates] == ["e1#u1"]
    assert plan.creates[0]["created_at"] == plan.creates[0]["updated_at"] == NOW


# ── rule 2: legacy attendance entries ──

def test_an_attendance_entry_without_participants_is_a_withdrawn_user_with_data():
    b = booker("Beto", goals=Decimal(2), late=True)
    plan = build([event("e1", participants={}, bookers={"u2": b})], [stored_booker_row("e1", "u2", b)])
    row = plan.targets["e1#u2"]
    assert row["rsvp"] == "no" and row["attended"] is True and row["late"] is True and row["goals"] == 2
    assert plan.counts["booker_only"] == 1
    assert [u["id"] for u in plan.updates] == ["e1#u2"]
    assert set(plan.updates[0]["set"]) == {"rsvp", "workspace_id", "updated_at"}  # the rest is already stored
    assert plan.updates[0]["remove"] == []


def test_participants_and_attendance_entry_make_one_row():
    b = booker("Ana", approved=False, assists=Decimal(1))
    plan = build([event("e1", participants={"u1": "Ana"}, bookers={"u1": b})])
    row = plan.targets["e1#u1"]
    assert (row["rsvp"], row["attended"], row["assists"], row["name"]) == ("yes", False, 1, "Ana")
    assert plan.counts["rsvp_and_booker"] == 1 and plan.counts["rsvp_only"] == 0


def test_non_dict_attendance_entry_is_listed_and_skipped():
    plan = build([event("e1", participants={"u1": "Ana"}, bookers={"u1": "garbage", "u2": None})])
    assert plan.notes["non_dict_booker"] == ["e1#u1", "e1#u2"]
    assert plan.targets["e1#u1"]["rsvp"] == "yes" and "attended" not in plan.targets["e1#u1"]
    assert "e1#u2" not in plan.targets


def test_name_mismatch_is_reported_and_the_attendance_name_wins():
    plan = build([event("e1", participants={"u1": "Ana M"}, bookers={"u1": booker("Ana")})])
    assert plan.notes["name_mismatch"] == ["e1#u1"] and plan.targets["e1#u1"]["name"] == "Ana"


def test_non_details_event_gets_rsvp_rows_only():
    plan = build([event("e1", has_details=False, participants={"u1": "Ana", "u2": "Beto"})])
    assert {r["rsvp"] for r in plan.targets.values()} == {"yes"}
    assert not any("attended" in r for r in plan.targets.values())


def test_attendance_entry_on_an_event_without_details_is_kept_and_listed():
    plan = build([event("e1", has_details=False, bookers={"u1": booker("Ana")})])
    assert plan.targets["e1#u1"]["attended"] is True and plan.notes["booker_without_details"] == ["e1#u1"]


# ── rule 3: lineup ──

def test_lineup_merged_with_equal_stats_has_no_conflict():
    plan = build([match()])
    row = plan.targets["e_match#u1"]
    assert (row["roster_entry_id"], row["called_up"], row["lineup_status"], row["minutes"]) == ("r1", True,
                                                                                                "starter", 90)
    assert row["goals"] == 1 and row["attended"] is True and row["rsvp"] == "yes"
    assert "e_match#u1" not in {c["key"] for c in plan.conflicts}
    assert plan.counts["lineup_merged_into_booker"] == 2


def test_differing_stats_are_a_conflict_and_the_attendance_value_wins_by_default():
    plan = build([match()])
    assert plan.conflicts == [{"key": "e_match#u2", "event_id": "e_match", "person_id": "u2", "field": "mvp",
                               "booker": False, "lineup": True, "called_up": True, "decision": "booker",
                               "explicit": False, "review": True}]
    row = plan.targets["e_match#u2"]
    assert row["mvp"] is False and row["lineup_status"] == "sub"
    assert plan.missing_decisions == ["e_match#u2"]


def test_a_decision_can_take_the_lineup_value_per_pair_or_per_field():
    two = match(bookers={"u1": booker("Ana"), "u2": booker("Beto")})  # u1: goals 0 vs 1; u2: mvp False vs True
    plan = build([two], decisions={"e_match#u1": "lineup", "e_match#u2": {"mvp": "booker"}})
    assert plan.targets["e_match#u1"]["goals"] == 1 and plan.targets["e_match#u2"]["mvp"] is False
    assert plan.missing_decisions == []
    plan = build([two], decisions={"e_match#u2": {"mvp": "lineup"}})
    assert plan.targets["e_match#u2"]["mvp"] is True and plan.targets["e_match#u1"]["goals"] == 0
    assert {c["key"]: c["explicit"] for c in plan.conflicts} == {"e_match#u1": False, "e_match#u2": True}


def test_invalid_or_unused_decisions():
    with pytest.raises(ValueError):
        build([match()], decisions={"e_match#u2": "max"})
    with pytest.raises(ValueError):
        build([match()], decisions={"e_match#u2": {"mvp": "both"}})
    plan = build([match()], decisions={"e_match#u2": "booker", "e_old#u9": "lineup"})
    assert plan.notes["unused_decision"] == ["e_old#u9"]


def test_review_mark_only_when_the_lineup_has_data_and_the_attendance_entry_does_not():
    plan = build([match(bookers={"u1": booker("Ana", goals=Decimal(3)), "u2": booker("Beto")})])
    review = {(c["key"], c["field"]): c["review"] for c in plan.conflicts}
    assert review == {("e_match#u1", "goals"): False, ("e_match#u2", "mvp"): True}


def test_a_lineup_user_without_attendance_entry_keeps_the_lineup_stats():
    plan = build([match()])
    row = plan.targets["e_match#u3"]
    assert row["goals"] == 2 and row["called_up"] is False and row["lineup_status"] == ""
    assert "attended" not in row and "rsvp" not in row and "name" not in row
    assert plan.counts["lineup_user_without_booker"] == 1


def test_guest_row():
    plan = build([match()])
    assert plan.targets["e_match#guest#r4"] == {
        "id": "e_match#guest#r4", "account_id": "acc1", "workspace_id": "ws1", "event_id": "e_match",
        "user_id": "guest#r4", "guest": True, "name": "Invitado", "roster_entry_id": "r4", "called_up": True,
        "lineup_status": "starter", "minutes": 90, "goals": 1, "assists": 0, "mvp": False, "late": False,
        "yellow_card": False, "red_card": False}
    assert plan.counts["guest"] == 1


def test_orphan_lineup_entries_are_listed_and_dropped():
    plan = build([match(lineup={"entries": [entry("rx"), entry("r_gone"), "junk", {"called_up": True}]})])
    assert plan.notes["orphan_lineup_entry"] == ["e_match#entry2", "e_match#entry3", "e_match#r_gone", "e_match#rx"]
    assert "e_match#u4" not in plan.targets


def test_two_entries_resolving_to_one_person_are_listed():
    roster = {**ROSTER, "r1b": {"id": "r1b", "tournament_id": "ct1", "user_id": "u1"}}
    plan = build([match(lineup={"entries": [entry("r1", goals=Decimal(1)), entry("r1b")]})], roster=roster)
    assert plan.notes["duplicate_person"] == ["e_match#u1"] and plan.targets["e_match#u1"]["roster_entry_id"] == "r1"


# ── rule 4: lineup_saved_at ──

def test_lineup_saved_at_is_an_event_write():
    plan = build([match(), event("e1")])
    assert plan.event_writes == [{"id": "e_match", "account_id": "acc1",
                                  "set": {"lineup_saved_at": "2026-11-20T03:00:00+00:00"}}]
    assert build([match(lineup_saved_at="2026-11-20T03:00:00+00:00")]).event_writes == []


# ── rule 5: stored rows ──

def test_stored_rows_lineup_orphan_and_stale_are_deleted_and_drift_is_reported():
    m = match()
    rows = [
        stored_booker_row("e_match", "u1", booker("Ana", goals=Decimal(5))),  # drift: the map wins
        stored_booker_row("e_match", "u2", m["bookers"]["u2"]),
        {"id": "lineup#m1#r1", "source": "lineup", "account_id": "acc1", "event_id": "e_match", "user_id": "u1"},
        {"id": "gone#u1", "account_id": "acc1", "event_id": "gone", "user_id": "u1"},
        {"id": "e_match#u9", "account_id": "acc1", "event_id": "e_match", "user_id": "u9", "attended": True},
    ]
    plan = build([m], rows)
    assert {d["id"]: d["reason"] for d in plan.deletes} == {"lineup#m1#r1": "lineup_row", "gone#u1": "orphan_row",
                                                           "e_match#u9": "stale_row"}
    assert plan.notes["orphan_row"] == ["gone#u1"] and plan.notes["stale_row"] == ["e_match#u9"]
    assert plan.notes["booker_row_drift"] == ["e_match#u1 fields=['goals']"]
    update = next(u for u in plan.updates if u["id"] == "e_match#u1")
    assert update["set"]["goals"] == 1


def test_retired_attributes_on_a_kept_row_are_removed():
    rows = [{**stored_booker_row("e1", "u1", booker("Ana")), "source": "booker", "club_match_id": "m1"}]
    plan = build([event("e1", bookers={"u1": booker("Ana")})], rows)
    assert plan.updates[0]["remove"] == ["club_match_id", "source"]


def test_a_stored_row_of_another_account_is_listed():
    rows = [{**stored_booker_row("e1", "u1", booker("Ana")), "account_id": "acc2"}]
    plan = build([event("e1", bookers={"u1": booker("Ana")})], rows)
    assert plan.notes["account_mismatch"] == ["e1#u1"] and plan.updates[0]["set"]["account_id"] == "acc1"


def test_rows_of_an_event_without_account_are_left_alone():
    plan = build([{**event("e1", participants={"u1": "Ana"}), "account_id": None}],
                 [{"id": "e1#u1", "event_id": "e1", "user_id": "u1"}])
    assert plan.notes["event_without_account"] == ["e1"] and plan.deletes == [] and plan.targets == {}


# ── digest and idempotence ──

def _shuffled(value, rng):
    if isinstance(value, dict):
        keys = list(value)
        rng.shuffle(keys)
        return {k: _shuffled(value[k], rng) for k in keys}
    if isinstance(value, list):
        return [_shuffled(v, rng) for v in value]
    return value


def test_digest_is_stable_under_key_order_and_time_and_changes_with_decisions():
    events, rows = [match(), event("e1", participants={"u1": "Ana"})], [stored_booker_row("e_match", "u1",
                                                                                         booker("Ana"))]
    first = fm.digest(build(events, rows))
    rng = random.Random(7)
    shuffled = [_shuffled(e, rng) for e in reversed(events)]
    assert fm.digest(fm.build(shuffled, _shuffled(ROSTER, rng), rows, {}, "2027-01-01T00:00:00+00:00")) == first
    assert fm.digest(build(events, rows, decisions={"e_match#u2": "lineup"})) != first
    assert len(first) == 64


def _apply(plan, events, rows):
    """The stored state after the plan's writes (what the P1 executor does), for the idempotence test."""
    by_id = {r["id"]: copy.deepcopy(r) for r in rows}
    for item in plan.creates:
        by_id[item["id"]] = dict(item)
    for update in plan.updates:
        row = by_id[update["id"]]
        row.update(update["set"])
        for field in update["remove"]:
            row.pop(field, None)
    for delete in plan.deletes:
        by_id.pop(delete["id"])
    writes = {w["id"]: w["set"] for w in plan.event_writes}
    return [{**e, **writes.get(e["id"], {})} for e in events], list(by_id.values())


def test_building_from_the_folded_state_yields_no_writes():
    m = match()
    events = [m, event("e1", participants={"u1": "Ana"}), event("e2", bookers={"u2": booker("Beto")})]
    rows = [stored_booker_row("e_match", u, b) for u, b in m["bookers"].items()]
    rows += [{"id": "lineup#m1#r1", "source": "lineup", "account_id": "acc1", "event_id": "e_match"},
             {"id": "gone#u1", "account_id": "acc1", "event_id": "gone"}]
    decisions = {"e_match#u2": "lineup"}
    plan = build(events, rows, decisions)
    assert plan.creates and plan.updates and plan.deletes and plan.event_writes
    events2, rows2 = _apply(plan, events, rows)
    again = build(events2, rows2, decisions)
    assert (again.creates, again.updates, again.deletes, again.event_writes) == ([], [], [], [])
    assert again.targets == plan.targets and fm.digest(again) != fm.digest(plan)  # nothing left to delete


def test_conflict_key_and_counts():
    assert fm.conflict_key("e1", "guest#r4") == "e1#guest#r4"
    plan = build([match()])
    assert plan.counts["conflict_pairs"] == 1 and plan.counts["conflict_fields"] == 1
    assert plan.counts["review_fields"] == 1 and plan.counts["events"] == 1


# ── what the fold deletes or renders differently, listed for the owner ──

def test_a_lineup_row_that_drifted_from_its_map_entry_is_listed():
    from migrations.participation_fold.legacy_rows import plan_lineup_rows
    item = match()
    mirrored = plan_lineup_rows({"id": "m1", "account_id": "acc1", "lineup": item["lineup"], "tournament_id": "ct1"},
                                ROSTER, "e_match", "2026-01-01T00:00:00+00:00")
    clean = build([item], mirrored)
    assert clean.notes["lineup_row_drift"] == []
    drifted = [dict(r) for r in mirrored]
    drifted[0]["goals"] = 7
    drifted[1]["note"] = "only here"  # an attribute the old mirror never wrote
    stray = {**mirrored[1], "id": "lineup#m1#r_old", "roster_entry_id": "r_old"}
    plan = build([item], drifted + [stray])
    assert plan.notes["lineup_row_drift"] == [f"{drifted[0]['id']} fields=['goals']",
                                              f"{drifted[1]['id']} fields=['extra:note']",
                                              "lineup#m1#r_old fields=['no_lineup_entry']"]
    assert fm.digest(build([item], drifted)) == fm.digest(clean)  # a note only: the plan and its digest are the same


def test_an_attendance_entry_whose_id_is_not_its_user_is_listed():
    plan = build([event("e1", bookers={"u1": booker("Ana", id="u1"), "u2": booker("Beto", id="someone")})])
    assert plan.notes["attendance_id_mismatch"] == ["e1#u2"]
