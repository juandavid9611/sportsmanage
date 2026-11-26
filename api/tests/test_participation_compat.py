"""core/participation_compat.py: the old per-person wire rendered from the rows (plan participation-fold-in, section
4 "Compat"), against the golden record of the legacy views (tests/fixtures/participation_fold/legacy_views.json,
captured from the code before the fold-in).

The golden check folds each stored event with the P0 fold (migrations/participation_fold/fold_model.py) and
renders the maps back: they must equal the legacy maps field by field, after `normalize_legacy`, which applies only
the documented differences:
  - a missing map is empty, and a legacy entry missing a key reads as the default every reader assumes (0 / false);
  - lineup entries are ordered by roster entry id and always carry the six stats;
  - D8 (one copy): a user's lineup entry shows the stats of the user's attendance record when the user has one.
"""
import copy

import pytest

from core.participation import ParticipationError
from core.participation_compat import legacy_lineup_entry, legacy_lineup_patch, legacy_maps, legacy_patch
from migrations.participation_fold import fold_model
from tests.fixtures.participation_fold.capture_legacy_views import load_fixture

GOLDEN = load_fixture()
_ENTRY_DEFAULTS = {"avatarUrl": None, "guests": 1, "approved": False, "late": False, "yellowCard": False,
                   "redCard": False, "mvp": False, "goals": 0, "assists": 0}
_STAT_DEFAULTS = {"goals": 0, "assists": 0, "mvp": False, "late": False, "yellow_card": False, "red_card": False}
_FROM_ATTENDANCE = {"goals": "goals", "assists": "assists", "mvp": "mvp", "late": "late", "yellow_card": "yellowCard",
                    "red_card": "redCard"}


def normalize_legacy(maps: dict | None, roster_by_id: dict) -> dict | None:
    """The legacy maps with only the documented differences applied (see the module docstring)."""
    if maps is None:
        return None
    attendance = {uid: {**_ENTRY_DEFAULTS, "id": uid, "name": "", **entry}
                  for uid, entry in (maps.get("bookers") or {}).items()}
    out = {"participants": dict(maps.get("participants") or {}), "bookers": attendance}
    lineup = maps.get("lineup")
    if lineup is not None:
        entries = []
        for entry in lineup.get("entries") or []:
            entry = {**_STAT_DEFAULTS, **entry}
            user_id = (roster_by_id.get(entry["roster_entry_id"]) or {}).get("user_id")
            if user_id in attendance:
                entry.update({stat: attendance[user_id][key] for stat, key in _FROM_ATTENDANCE.items()})
            entries.append(entry)
        out["lineup"] = {"entries": sorted(entries, key=lambda e: e["roster_entry_id"]),
                         "saved_at": lineup.get("saved_at")}
    return out


def folded(events: list[dict], roster: list[dict]) -> tuple[dict[str, dict], dict[str, list[dict]]]:
    """The events and rows after the P0 fold (default decisions: the attendance value wins)."""
    plan = fold_model.build(copy.deepcopy(events), {r["id"]: r for r in roster}, [], {}, GOLDEN["now"])
    by_id = {e["id"]: dict(e) for e in events}
    for write in plan.event_writes:
        by_id[write["id"]].update(write["set"])
    rows: dict[str, list[dict]] = {event_id: [] for event_id in by_id}
    for target in plan.targets.values():
        rows[target["event_id"]].append(target)
    return by_id, rows


ROSTER_BY_ID = {r["id"]: r for r in GOLDEN["roster"]}


@pytest.mark.parametrize("event_id", sorted(GOLDEN["views"]))
def test_the_compat_maps_of_a_folded_event_equal_the_legacy_view(event_id):
    events, rows = folded(GOLDEN["events"], GOLDEN["roster"])
    expected = normalize_legacy(GOLDEN["views"][event_id], ROSTER_BY_ID)
    assert legacy_maps(events[event_id], rows[event_id]) == expected


def test_the_golden_record_holds_the_cases_the_plan_names():
    m1 = GOLDEN["views"]["m1"]
    assert "u3" in m1["bookers"] and "u3" not in m1["participants"]  # withdrawn, keeps recorded data
    rosters = {e["roster_entry_id"] for e in m1["lineup"]["entries"]}
    assert {"r1", "r2"} <= rosters and "guest_name" in ROSTER_BY_ID["r2"]  # a user and a guest called up
    assert m1["lineup"]["entries"][0]["goals"] != m1["bookers"]["u1"]["goals"]  # a D8 conflict, attendance wins


def test_no_lineup_until_a_call_up_is_saved_and_guests_never_have_an_attendance_entry():
    rows = [{"id": "e#guest#r2", "event_id": "e", "user_id": "guest#r2", "guest": True, "roster_entry_id": "r2",
             "called_up": True, "attended": True}]
    assert legacy_maps({"id": "e"}, rows) == {"participants": {}, "bookers": {}}
    out = legacy_maps({"id": "e", "lineup_saved_at": "t"}, rows)
    assert out["lineup"] == {"saved_at": "t", "entries": [{
        "roster_entry_id": "r2", "called_up": True, "status": "", "minutes": 0, "goals": 0, "assists": 0,
        "mvp": False, "late": False, "yellow_card": False, "red_card": False}]}


def test_a_user_row_renders_the_old_attendance_entry_shape():
    rows = [{"id": "e#u1", "user_id": "u1", "name": "Ana", "rsvp": "no", "attended": False, "goals": 2,
             "lineup_status": "starter", "roster_entry_id": "r1"}]
    out = legacy_maps({"id": "e", "lineup_saved_at": "t"}, rows)
    assert out["participants"] == {}
    assert out["bookers"] == {"u1": {"id": "u1", "name": "Ana", "avatarUrl": None, "guests": 1, "approved": False,
                                     "late": False, "yellowCard": False, "redCard": False, "mvp": False, "goals": 2,
                                     "assists": 0}}
    assert out["lineup"]["entries"][0]["status"] == "titular" and out["lineup"]["entries"][0]["goals"] == 2


def test_the_old_patches_translate_to_row_fields_with_the_old_parsing():
    assert legacy_patch("approved", "nope") == {"attended": False}
    assert legacy_patch("yellowCard", "true") == {"yellow_card": True}
    assert legacy_patch("redCard", "False") == {"red_card": False}
    assert legacy_patch("late", "Yes") == {"late": True}
    assert legacy_patch("goals", " 2 ") == {"goals": 2}
    for name, value in (("assists", "dos"), ("goals", "1.5"), ("name", "x"), ("yellow_card", "true")):
        with pytest.raises(ParticipationError):
            legacy_patch(name, value)


def test_the_old_lineup_status_translates_and_the_new_one_wins():
    assert legacy_lineup_entry({"roster_entry_id": "r1", "status": "titular"})["lineup_status"] == "starter"
    assert legacy_lineup_entry({"roster_entry_id": "r1", "status": "suplente"})["lineup_status"] == "sub"
    assert legacy_lineup_entry({"roster_entry_id": "r1", "status": ""})["lineup_status"] == ""
    assert legacy_lineup_entry({"roster_entry_id": "r1", "status": "", "lineup_status": "sub"}) == {
        "roster_entry_id": "r1", "lineup_status": "sub"}
    with pytest.raises(ParticipationError):
        legacy_lineup_entry({"roster_entry_id": "r1", "status": "capitan"})


def test_the_old_lineup_stat_patch_takes_the_stats_only():
    assert legacy_lineup_patch("yellowCard", "true") == {"yellow_card": True}
    assert legacy_lineup_patch("goals", "2") == {"goals": 2}
    for name in ("approved", "yellow_card", "minutes", ""):
        with pytest.raises(ParticipationError):
            legacy_lineup_patch(name, "1")
