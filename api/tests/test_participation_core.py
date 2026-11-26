"""core/participation.py: the unified row rules (plan participation-fold-in D2, D4, D5), one test per rule. The
sign-up, attendance and call-up cases are ported from the old core/events.py tests with the same expectations,
asserted on the one row instead of the three event maps."""
from decimal import Decimal

import pytest

from core.participation import (
    RECORDED_STATS, Op, ParticipationError, call_up_clear_changes, has_attendance, is_guest, lineup_changes,
    participation_id, patch_change, person_id, rename_guest_changes, rsvp_change, strip_entry_changes, summary, view,
)

NOW = "2026-11-25T10:00:00+00:00"
USER = {"sub": "user-1", "name": "Franco Test"}
EVENT = {"id": "e1", "account_id": "acc1", "workspace_id": "ws1", "has_details": True}
NO_DETAILS = {"id": "c1", "account_id": "acc1", "workspace_id": "ws1", "has_details": False}
ENTRY = {"id": "r1", "tournament_id": "ct1", "user_id": "user-1"}


def row(**over):
    base = {"id": "e1#user-1", "account_id": "acc1", "workspace_id": "ws1", "event_id": "e1", "user_id": "user-1",
            "name": "Franco Test", "rsvp": "yes", "attended": True, "updated_at": "t0"}
    base.update(over)
    return {k: v for k, v in base.items() if v is not None}


def guest(**over):
    base = {"id": "e1#guest#r2", "account_id": "acc1", "event_id": "e1", "user_id": "guest#r2", "guest": True,
            "name": "Invitado", "roster_entry_id": "r2", "called_up": True, "lineup_status": "sub", "minutes": 10}
    base.update(over)
    return {k: v for k, v in base.items() if v is not None}


# ── identity ──

def test_a_person_is_a_user_or_a_guest_of_a_roster_entry_and_the_id_is_event_and_person():
    assert person_id("u1") == "u1" and person_id(None, "r2") == "guest#r2" and person_id("u1", "r1") == "u1"
    with pytest.raises(ParticipationError):
        person_id()
    assert participation_id("e1", "guest#r2") == "e1#guest#r2"
    assert is_guest(guest()) and is_guest({"user_id": "guest#r9"}) and not is_guest(row())


def test_only_a_row_with_attended_is_an_attendance_record():
    assert has_attendance(row()) and has_attendance(row(attended=False))
    assert not has_attendance(row(attended=None)) and not has_attendance(guest())
    assert RECORDED_STATS == ("goals", "assists", "yellow_card", "red_card", "mvp", "late")


# ── sign-up ──

def test_sign_up_creates_the_row_with_the_answer_and_an_attendance_record():
    op = rsvp_change(None, EVENT, USER, True, NOW)
    assert op == Op(set={"account_id": "acc1", "event_id": "e1", "user_id": "user-1", "workspace_id": "ws1",
                         "rsvp": "yes", "rsvp_at": NOW, "name": "Franco Test", "attended": True, "updated_at": NOW})


def test_signing_up_twice_does_not_duplicate_or_reset_stats():
    assert rsvp_change(row(goals=2, assists=1, mvp=True), EVENT, USER, True, NOW) is None


def test_an_event_without_details_only_records_the_answer():
    op = rsvp_change(None, NO_DETAILS, USER, True, NOW)
    assert "attended" not in op.set and op.set["rsvp"] == "yes"
    assert rsvp_change(row(id="c1#user-1", attended=None), NO_DETAILS, USER, False, NOW) == Op(delete=True)


def test_a_sign_up_without_an_attendance_record_gets_one():
    op = rsvp_change(row(attended=None), EVENT, USER, True, NOW)
    assert op == Op(set={"attended": True, "updated_at": NOW})


def test_a_user_without_id_or_name_is_rejected():
    for user in ({"sub": "user-1"}, {"name": "x"}, {}, None):
        with pytest.raises(ParticipationError):
            rsvp_change(None, EVENT, user, True, NOW)


def test_withdrawing_deletes_an_untouched_row():
    assert rsvp_change(row(), EVENT, USER, False, NOW) == Op(delete=True)


@pytest.mark.parametrize("field,value", [("goals", 1), ("assists", 3), ("yellow_card", True), ("red_card", True),
                                         ("mvp", True), ("late", True)])
def test_a_withdrawn_user_keeps_the_attendance_record_with_recorded_data(field, value):
    op = rsvp_change(row(**{field: value}), EVENT, USER, False, NOW)
    assert op == Op(set={"rsvp": "no", "rsvp_at": NOW, "updated_at": NOW})


def test_a_withdrawn_called_up_user_keeps_the_call_up_and_loses_the_attendance_record():
    op = rsvp_change(row(roster_entry_id="r1", called_up=True), EVENT, USER, False, NOW)
    assert op == Op(set={"rsvp": "no", "rsvp_at": NOW, "updated_at": NOW}, remove=("attended",))


def test_withdrawing_when_not_signed_up_changes_nothing():
    assert rsvp_change(None, EVENT, USER, False, NOW) is None
    assert rsvp_change(row(rsvp="no", goals=1), EVENT, USER, False, NOW) is None
    assert rsvp_change(row(rsvp=None, attended=None, roster_entry_id="r1", called_up=True), EVENT, USER, False,
                       NOW) is None


def test_signing_up_again_after_a_kept_withdrawal_keeps_the_stats_and_the_record():
    op = rsvp_change(row(rsvp="no", goals=4), EVENT, USER, True, NOW)
    assert op == Op(set={"rsvp": "yes", "rsvp_at": NOW, "updated_at": NOW})


def test_a_sign_up_keeps_the_stored_name():
    op = rsvp_change(row(name="Franco", attended=None), EVENT, {"sub": "user-1", "name": "Otro"}, True, NOW)
    assert "name" not in op.set


def test_the_answer_must_be_a_boolean():
    with pytest.raises(ParticipationError):
        rsvp_change(None, EVENT, USER, "yes", NOW)


# ── D4: "Convocado" follows attendance ──

def test_a_sign_up_of_a_rostered_user_calls_him_up():
    op = rsvp_change(None, EVENT, USER, True, NOW, roster_entry=ENTRY)
    assert op.set["called_up"] is True and op.set["roster_entry_id"] == "r1" and "lineup_status" not in op.set


def test_a_sign_up_that_keeps_an_existing_record_does_not_touch_the_call_up():
    op = rsvp_change(row(rsvp="no", goals=1, called_up=False), EVENT, USER, True, NOW, roster_entry=ENTRY)
    assert "called_up" not in op.set


def test_marking_absent_uncalls_a_rostered_user_and_clears_status_and_minutes():
    op = patch_change(row(), {"attended": False}, ENTRY, now=NOW)
    assert op.set == {"attended": False, "called_up": False, "roster_entry_id": "r1", "lineup_status": "",
                      "minutes": 0, "updated_at": NOW}
    op = patch_change(row(attended=False), {"attended": True}, ENTRY, now=NOW)
    assert op.set == {"attended": True, "called_up": True, "roster_entry_id": "r1", "updated_at": NOW}


def test_a_stat_patch_or_a_user_without_roster_entry_never_touches_the_call_up():
    assert patch_change(row(), {"goals": 2}, ENTRY, now=NOW).set == {"goals": 2, "updated_at": NOW}
    assert patch_change(row(), {"attended": False}, None, now=NOW).set == {"attended": False, "updated_at": NOW}


# ── attendance and stats patch ──

def test_a_patch_sets_only_the_given_fields():
    op = patch_change(row(), {"yellow_card": True, "goals": 3}, now=NOW)
    assert op == Op(set={"yellow_card": True, "goals": 3, "updated_at": NOW})
    assert patch_change(row(), {"goals": Decimal("2")}, now=NOW).set["goals"] == 2


def test_a_patch_validates_counters_flags_and_names():
    for bad in ({"goals": -1}, {"goals": 100}, {"goals": 1.5}, {"goals": True}, {"goals": "2"}, {"mvp": "true"},
                {"name": "x"}, {"minutes": 3}, {}):
        with pytest.raises(ParticipationError):
            patch_change(row(), bad, now=NOW)


def test_a_users_patch_needs_an_attendance_record():
    for stored in (None, row(attended=None)):
        with pytest.raises(ParticipationError):
            patch_change(stored, {"goals": 1}, now=NOW)


def test_a_guests_patch_needs_a_call_up_and_a_guest_has_no_attendance_record():
    assert patch_change(guest(), {"goals": 2}, now=NOW).set == {"goals": 2, "updated_at": NOW}
    with pytest.raises(ParticipationError, match="not called up"):
        patch_change(guest(called_up=False), {"goals": 1}, now=NOW)
    with pytest.raises(ParticipationError):
        patch_change(guest(), {"attended": True}, now=NOW)


# ── call-up save ──

ROSTER = {"r1": {"id": "r1", "tournament_id": "ct1", "user_id": "user-1"},
          "r2": {"id": "r2", "tournament_id": "ct1", "guest_name": "Invitado"},
          "r3": {"id": "r3", "tournament_id": "ct1", "user_id": "user-3"}}
MATCH = {**EVENT, "competition_id": "ct1"}


def test_a_lineup_save_creates_the_rows_of_guests_and_of_users_who_never_signed_up():
    ops = dict(lineup_changes(MATCH, [], [
        {"roster_entry_id": "r1", "called_up": True, "lineup_status": "starter", "minutes": 90},
        {"roster_entry_id": "r2", "called_up": False}], ROSTER, NOW))
    assert ops["e1#user-1"] == Op(set={"account_id": "acc1", "event_id": "e1", "user_id": "user-1",
                                       "workspace_id": "ws1", "roster_entry_id": "r1", "called_up": True,
                                       "lineup_status": "starter", "minutes": 90, "updated_at": NOW})
    assert ops["e1#guest#r2"].set["guest"] is True and ops["e1#guest#r2"].set["name"] == "Invitado"
    assert ops["e1#guest#r2"].set["lineup_status"] == "" and ops["e1#guest#r2"].set["minutes"] == 0


def test_a_lineup_save_never_touches_stats_and_skips_unchanged_rows():
    stored = row(roster_entry_id="r1", called_up=True, lineup_status="starter", minutes=Decimal("90"), goals=2)
    assert lineup_changes(MATCH, [stored], [{"roster_entry_id": "r1", "called_up": True, "lineup_status": "starter",
                                             "minutes": 90}], ROSTER, NOW) == []
    ops = lineup_changes(MATCH, [stored], [{"roster_entry_id": "r1", "called_up": True, "minutes": 80}], ROSTER, NOW)
    assert ops == [("e1#user-1", Op(set={"lineup_status": "", "minutes": 80, "updated_at": NOW}))]


def test_entries_not_sent_lose_the_call_up_and_a_row_with_nothing_left_is_deleted():
    stored = [row(roster_entry_id="r1", called_up=True, minutes=90),
              guest(goals=3),
              row(id="e1#user-3", user_id="user-3", rsvp=None, attended=None, roster_entry_id="r3", called_up=True)]
    ops = dict(lineup_changes(MATCH, stored, [], ROSTER, NOW))
    assert ops["e1#user-1"] == Op(set={"updated_at": NOW}, remove=("roster_entry_id", "called_up", "minutes"))
    assert ops["e1#guest#r2"] == Op(delete=True) and ops["e1#user-3"] == Op(delete=True)


def test_lineup_rules():
    for entries in ([{"roster_entry_id": "zzz", "called_up": True}],
                    [{"roster_entry_id": "r1", "called_up": True}, {"roster_entry_id": "r1", "called_up": True}],
                    [{"roster_entry_id": "r1", "called_up": True, "lineup_status": "titular"}],
                    [{"roster_entry_id": "r1", "called_up": True, "minutes": -1}],
                    [{"roster_entry_id": f"r{i}", "called_up": True} for i in range(100)]):
        with pytest.raises(ParticipationError):
            lineup_changes(MATCH, [], entries, ROSTER, NOW)


def test_a_guest_rename_in_the_roster_follows_on_the_row():
    ops = lineup_changes(MATCH, [guest(name="Viejo")], [{"roster_entry_id": "r2", "called_up": True,
                                                         "lineup_status": "sub", "minutes": 10}], ROSTER, NOW)
    assert ops == [("e1#guest#r2", Op(set={"name": "Invitado", "updated_at": NOW}))]


# ── roster cascades ──

def test_removing_a_roster_entry_clears_its_call_ups_and_deletes_its_guest_rows():
    rows = [row(roster_entry_id="r1", called_up=True), guest(), row(id="e1#user-3", user_id="user-3")]
    assert strip_entry_changes(rows, "r2", NOW) == [("e1#guest#r2", Op(delete=True))]
    assert strip_entry_changes(rows, "r1", NOW) == [
        ("e1#user-1", Op(set={"updated_at": NOW}, remove=("roster_entry_id", "called_up")))]


def test_leaving_the_competition_clears_every_call_up():
    rows = [row(roster_entry_id="r1", called_up=True), guest(), row(id="e1#user-3", user_id="user-3")]
    assert [pid for pid, _ in call_up_clear_changes(rows, NOW)] == ["e1#guest#r2", "e1#user-1"]


def test_a_guest_rename_updates_the_name_of_its_rows_only():
    rows = [guest(), guest(id="e2#guest#r2", event_id="e2", name="Nuevo"), row(roster_entry_id="r2")]
    assert rename_guest_changes(rows, "r2", "Nuevo", NOW) == [("e1#guest#r2", Op(set={"name": "Nuevo",
                                                                                     "updated_at": NOW}))]


# ── reads ──

def test_the_row_view_has_every_field_with_defaults():
    assert view(row(goals=Decimal("2"))) == {
        "id": "e1#user-1", "event_id": "e1", "person_id": "user-1", "user_id": "user-1", "guest": False,
        "roster_entry_id": None, "name": "Franco Test", "rsvp": "yes", "attended": True, "late": False,
        "called_up": False, "lineup_status": "", "minutes": 0, "goals": 2, "assists": 0, "yellow_card": False,
        "red_card": False, "mvp": False, "updated_at": "t0"}
    out = view(guest())
    assert out["user_id"] is None and out["person_id"] == "guest#r2" and out["guest"] is True
    assert out["rsvp"] is None and out["attended"] is None and out["lineup_status"] == "sub"


def test_the_summary_counts_answers_records_present_and_called_up():
    rows = [row(), row(attended=False), row(rsvp="no", attended=None), guest()]
    assert summary(rows) == {"going": 2, "attended": 2, "present": 1, "called_up": 1}


# ── Part A fix wave ──

def test_a_withdrawal_never_writes_an_answer_on_a_row_that_never_answered():
    for stored in (row(rsvp=None, goals=2), row(rsvp=None, roster_entry_id="r1", called_up=True),
                   row(rsvp=None, attended=None, roster_entry_id="r1", called_up=True, assists=1), row(rsvp=None)):
        assert rsvp_change(stored, EVENT, USER, False, NOW) is None


def test_a_withdrawal_already_answered_no_keeps_the_answer_and_still_drops_the_record_of_a_call_up():
    op = rsvp_change(row(rsvp="no", roster_entry_id="r1", called_up=True), EVENT, USER, False, NOW)
    assert op == Op(set={"updated_at": NOW}, remove=("attended",))


def test_a_stat_on_a_call_up_needs_the_call_up_but_no_attendance_record():
    called = row(rsvp=None, attended=None, roster_entry_id="r1", called_up=True)
    assert patch_change(called, {"goals": 2}, now=NOW, call_up_stat=True) == Op(set={"goals": 2, "updated_at": NOW})
    assert patch_change(guest(), {"mvp": True}, now=NOW, call_up_stat=True).set["mvp"] is True
    for stored in (row(), row(called_up=False), guest(called_up=False)):
        with pytest.raises(ParticipationError, match="not called up"):
            patch_change(stored, {"goals": 1}, now=NOW, call_up_stat=True)
    with pytest.raises(ParticipationError):
        patch_change(called, {"attended": True}, now=NOW, call_up_stat=True)
    with pytest.raises(ParticipationError):
        patch_change(called, {"goals": 1}, now=NOW)  # the attendance patch still needs the record
