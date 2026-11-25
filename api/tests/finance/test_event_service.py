"""EventService on moto: writes, the freeze, the Participation mirrors (booker rows `{event_id}#{user_id}`, lineup
rows `lineup#<club_match_id>#<entry>`), tenant isolation, lists and cursors. Behaviour tests ported from
the old participation and event hook tests, the calendar participate tests and the club match tests."""
import pytest

from api.schemas.files import FileSpec
from repositories.event_repo_ddb import EventRepo
from repositories.club_roster_repo_ddb import ClubRosterRepo
from repositories.club_tournament_repo_ddb import ClubTournamentRepo
from repositories.ddb_session import club_roster_table, club_tournament_table
from repositories.participation_repo_ddb import ParticipationRepo
from repositories.s3_adapter import S3Adapter
from services.event_service import EventService, InvalidQuery, LineupConflict
from services.event_lineup_sync import EventLineupSync
from services.event_writes import EventWrites, WritesFrozen
from services.participation_sync import ParticipationSync
from core.events import EventValidationError

ACC, OTHER = "acc1", "acc2"
NOW = "2026-11-24T10:00:00+00:00"
START_MS, END_MS = 1764000000000, 1764007200000
ANA = {"sub": "u1", "name": "Ana"}
BETO = {"sub": "u2", "name": "Beto"}


class Notifier:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def calendar_event_created(self, *, user_emails, calendar_event):
        if self.fail:
            raise RuntimeError("courier down")
        self.calls.append((user_emails, calendar_event))


class Users:
    def list_users(self, account_id, group=None, include_disabled=False):
        return [{"email": "a@example.test"}, {"email": None}]


class Ids:
    def __init__(self):
        self.n = 0

    def __call__(self):
        self.n += 1
        return f"ev{self.n}"


@pytest.fixture
def env(finance_db, monkeypatch):
    monkeypatch.setenv("ENV", "dev")
    monkeypatch.delenv("EVENT_WRITES", raising=False)
    club_tournament_table().put_item(Item={"id": "ct1", "account_id": ACC, "workspace_id": "ws1", "name": "Liga"})
    club_tournament_table().put_item(Item={"id": "ct9", "account_id": ACC, "workspace_id": "ws9", "name": "Otra"})
    for rid, extra in (("r1", {"user_id": "u1"}), ("r2", {"guest_name": "Invitado"})):
        club_roster_table().put_item(Item={"id": rid, "account_id": ACC, "workspace_id": "ws1",
                                           "tournament_id": "ct1", **extra})
    notifier = Notifier()
    participations = ParticipationRepo()
    svc = EventService(
        EventRepo(), writes=EventWrites(), s3=S3Adapter(), notifier=notifier, user_svc=Users(),
        competitions=ClubTournamentRepo(), roster=ClubRosterRepo(),
        participation_sync=ParticipationSync(participations, clock=lambda: NOW, alert=lambda **k: None),
        lineup_sync=EventLineupSync(participations, ClubRosterRepo(), clock=lambda: NOW, alert=lambda **k: None),
        clock=lambda: NOW, new_id=Ids())
    return svc, notifier, participations


def body(**over):
    base = {"workspace_id": "ws1", "title": "vs Rojos", "category": "match", "start_at": START_MS, "end_at": END_MS}
    base.update(over)
    return base


def rows(participations, event_id):
    """Every stored row of the event, the old mirror's call-up rows included (the repo's reads hide those)."""
    from repositories.ddb_session import participation_table
    return {r["id"]: r for r in participation_table().scan()["Items"]
            if r.get("event_id") == event_id and r.get("account_id") == ACC}


# ── create ──

def test_create_stores_one_item_on_the_calendar_with_the_old_defaults_and_notifies(env):
    svc, notifier, _ = env
    item = svc.create(body(), ACC)
    assert item["id"] == "ev1" and item["calendar_event_id"] == "ev1" and "club_match_id" not in item
    assert item["publish"] == "draft" and item["scores"] == {"home": 0, "away": 0} and item["services"] == ["match"]
    assert svc.repo.get("ev1", ACC)["app_written_at"] == NOW
    emails, notice = notifier.calls[0]
    assert emails == ["a@example.test"] and notice.title == "vs Rojos" and notice.start == START_MS


def test_a_match_in_a_competition_is_its_own_club_match_and_the_competition_must_be_of_the_workspace(env):
    svc, _, _ = env
    item = svc.create(body(competition_id="ct1", opponent="Rojos"), ACC, on_calendar=False, notify=False)
    assert item["club_match_id"] == item["id"] and "calendar_event_id" not in item
    for competition in ("ct9", "nope"):
        with pytest.raises(EventValidationError):
            svc.create(body(competition_id=competition), ACC)


def test_a_failing_notifier_never_fails_the_create(env):
    svc, _, _ = env
    svc.notifier = Notifier(fail=True)
    assert svc.create(body(), ACC)["id"] == "ev1" and svc.repo.get("ev1", ACC)


# ── update / delete ──

def test_update_writes_the_fields_and_refuses_other_accounts_and_workspace_moves(env):
    svc, _, _ = env
    svc.create(body(), ACC)
    after = svc.update("ev1", ACC, {"title": "Final", "scores": {"home": 2, "away": 1}})
    assert after["title"] == "Final" and after["scores"] == {"home": 2, "away": 1}
    assert svc.update("ev1", OTHER, {"title": "hijack"}) is None
    with pytest.raises(EventValidationError):
        svc.update("ev1", ACC, {"workspace_id": "ws2"})
    assert svc.repo.get("ev1", ACC)["title"] == "Final"


def test_update_to_a_competition_match_gives_it_a_club_match_id(env):
    svc, _, _ = env
    svc.create(body(), ACC)
    assert svc.update("ev1", ACC, {"competition_id": "ct1"})["club_match_id"] == "ev1"


def test_update_resolves_legacy_ids(env):
    svc, _, _ = env
    svc.repo.create({"id": "t1", "account_id": ACC, "workspace_id": "ws1", "type": "match", "title": "x",
                     "calendar_event_id": "c1", "club_match_id": "m1"})
    assert svc.update("c1", ACC, {"title": "por calendario"})["title"] == "por calendario"
    assert svc.update("m1", ACC, {"title": "por partido"})["id"] == "t1"


def test_delete_removes_the_event_and_its_booker_and_lineup_rows_only_for_this_account(env):
    svc, _, participations = env
    svc.create(body(competition_id="ct1"), ACC)
    svc.participate("ev1", ACC, ANA, True)
    svc.save_lineup("ev1", ACC, [{"roster_entry_id": "r1", "called_up": True}])
    assert set(rows(participations, "ev1")) == {"ev1#u1", "lineup#ev1#r1"}
    assert svc.delete("ev1", OTHER) is False and svc.repo.get("ev1", ACC)
    assert svc.delete("ev1", ACC) is True and svc.repo.get("ev1", ACC) is None
    assert rows(participations, "ev1") == {}


# ── participate (the old calendar participate rules, end to end) ──

def test_sign_up_records_the_participant_the_default_booker_and_its_participation_row(env):
    svc, _, participations = env
    svc.create(body(), ACC)
    after = svc.participate("ev1", ACC, ANA, True)
    assert after["participants"] == {"u1": "Ana"} and after["bookers"]["u1"]["approved"] is True
    row = rows(participations, "ev1")["ev1#u1"]
    assert row["event_id"] == "ev1" and row["user_id"] == "u1" and row["calendar_event_id"] == "ev1"


def test_two_sign_ups_never_lose_each_other(env):
    svc, _, _ = env
    svc.create(body(), ACC)
    svc.participate("ev1", ACC, ANA, True)
    after = svc.participate("ev1", ACC, BETO, True)
    assert set(after["participants"]) == {"u1", "u2"} and set(after["bookers"]) == {"u1", "u2"}


def test_withdrawal_removes_an_untouched_booker_and_its_row(env):
    svc, _, participations = env
    svc.create(body(), ACC)
    svc.participate("ev1", ACC, ANA, True)
    after = svc.participate("ev1", ACC, ANA, False)
    assert after["participants"] == {} and after["bookers"] == {}
    assert rows(participations, "ev1") == {}


def test_a_withdrawn_user_keeps_a_booker_with_recorded_data_and_its_row(env):
    svc, _, participations = env
    svc.create(body(), ACC)
    svc.participate("ev1", ACC, ANA, True)
    svc.patch_booker("ev1", ACC, "u1", "goals", "2")
    after = svc.participate("ev1", ACC, ANA, False)
    assert after["participants"] == {} and after["bookers"]["u1"]["goals"] == 2
    assert rows(participations, "ev1")["ev1#u1"]["goals"] == 2


def test_a_calendar_only_event_records_the_participant_only(env):
    svc, _, participations = env
    svc.repo.create({"id": "cal_c1", "account_id": ACC, "workspace_id": "ws1", "type": "other",
                     "calendar_event_id": "c1", "participants": {}})
    after = svc.participate("c1", ACC, ANA, True)
    assert after["participants"] == {"u1": "Ana"} and "bookers" not in after
    assert rows(participations, "cal_c1") == {}


def test_participate_of_a_missing_or_foreign_event_is_none(env):
    svc, _, _ = env
    svc.create(body(), ACC)
    assert svc.participate("nope", ACC, ANA, True) is None
    assert svc.participate("ev1", OTHER, ANA, True) is None
    assert svc.repo.get("ev1", ACC)["participants"] == {}


class RecordingLineups:
    def __init__(self):
        self.calls = []

    def sync(self, before, after):
        self.calls.append((before or {}).get("id") or (after or {}).get("id"))


def test_map_only_writes_skip_the_lineup_mirror(env):
    svc, _, _ = env
    svc.create(body(competition_id="ct1"), ACC)
    lineups = svc._lineup_sync = RecordingLineups()
    svc.participate("ev1", ACC, ANA, True)
    svc.patch_booker("ev1", ACC, "u1", "goals", "1")
    assert lineups.calls == []
    svc.save_lineup("ev1", ACC, [{"roster_entry_id": "r1", "called_up": True}])
    assert lineups.calls == ["ev1"]


# ── bookers ──

def test_patch_booker_sets_one_field_and_mirrors_it(env):
    svc, _, participations = env
    svc.create(body(), ACC)
    svc.participate("ev1", ACC, ANA, True)
    bookers = svc.patch_booker("ev1", ACC, "u1", "yellowCard", "true")
    assert bookers["u1"]["yellowCard"] is True and bookers["u1"]["goals"] == 0
    assert rows(participations, "ev1")["ev1#u1"]["yellow_card"] is True
    with pytest.raises(EventValidationError):
        svc.patch_booker("ev1", ACC, "u9", "goals", "1")
    assert svc.patch_booker("ev1", OTHER, "u1", "goals", "1") is None


# ── images (D13) ──

def test_images_use_the_events_prefix_and_replace_the_list(env):
    svc, _, _ = env
    svc.create(body(), ACC)
    urls = svc.presign_images("ev1", ACC, [FileSpec(file_name="foto 1.jpg", content_type="image/jpeg")])
    assert "dev/accounts/acc1/events/ev1/foto_1.jpg" in urls["foto 1.jpg"]
    assert svc.add_images("ev1", ACC, ["foto 1.jpg"]) == ["dev/accounts/acc1/events/ev1/foto_1.jpg"]
    assert svc.view(svc.repo.get("ev1", ACC))["images"] == [
        "https://jmanage-test-bucket.s3.us-west-2.amazonaws.com/dev/accounts/acc1/events/ev1/foto_1.jpg"]
    assert svc.presign_images("ev1", OTHER, []) is None and svc.add_images("ev1", OTHER, ["x"]) is None


# ── lineup ──

def test_lineup_save_and_stat_patch_keep_stats_and_mirror_lineup_rows(env):
    svc, _, participations = env
    svc.create(body(competition_id="ct1"), ACC)
    svc.save_lineup("ev1", ACC, [{"roster_entry_id": "r1", "called_up": True, "status": "titular", "minutes": 90},
                                 {"roster_entry_id": "r2", "called_up": False}])
    after = svc.patch_lineup_entry_stat("ev1", ACC, "r1", "goals", "2")
    assert after["lineup"]["entries"][0]["goals"] == 2
    after = svc.save_lineup("ev1", ACC, [{"roster_entry_id": "r1", "called_up": True, "minutes": 80}])
    assert after["lineup"]["entries"] == [{"roster_entry_id": "r1", "called_up": True, "status": "", "minutes": 80,
                                           "goals": 2}]
    lineup_rows = {k: v for k, v in rows(participations, "ev1").items() if k.startswith("lineup#")}
    assert set(lineup_rows) == {"lineup#ev1#r1"} and lineup_rows["lineup#ev1#r1"]["goals"] == 2


def test_lineup_rules(env):
    svc, _, _ = env
    svc.create(body(competition_id="ct1"), ACC)
    svc.create(body(), ACC)
    with pytest.raises(EventValidationError):
        svc.save_lineup("ev1", ACC, [{"roster_entry_id": "r-nobody", "called_up": True}])
    with pytest.raises(EventValidationError):
        svc.save_lineup("ev2", ACC, [])  # not a competition match
    svc.save_lineup("ev1", ACC, [{"roster_entry_id": "r2", "called_up": False}])
    with pytest.raises(EventValidationError):
        svc.patch_lineup_entry_stat("ev1", ACC, "r2", "goals", "1")
    assert svc.save_lineup("ev1", OTHER, []) is None


def test_a_lost_lineup_race_is_reported(env, monkeypatch):
    svc, _, _ = env
    svc.create(body(competition_id="ct1"), ACC)
    svc.save_lineup("ev1", ACC, [{"roster_entry_id": "r1", "called_up": True}])
    monkeypatch.setattr(svc.repo, "set_lineup_entry_field", lambda *a, **k: False)
    with pytest.raises(LineupConflict):
        svc.patch_lineup_entry_stat("ev1", ACC, "r1", "goals", "1")


# ── the freeze ──

def test_every_write_is_refused_while_frozen_and_nothing_is_written(env, monkeypatch):
    svc, notifier, _ = env
    svc.create(body(competition_id="ct1"), ACC)
    before = svc.repo.get("ev1", ACC)
    monkeypatch.setenv("EVENT_WRITES", "frozen")
    writes = [lambda: svc.create(body(), ACC), lambda: svc.update("ev1", ACC, {"title": "x"}),
              lambda: svc.delete("ev1", ACC), lambda: svc.participate("ev1", ACC, ANA, True),
              lambda: svc.patch_booker("ev1", ACC, "u1", "goals", "1"), lambda: svc.presign_images("ev1", ACC, []),
              lambda: svc.add_images("ev1", ACC, ["x"]), lambda: svc.save_lineup("ev1", ACC, []),
              lambda: svc.patch_lineup_entry_stat("ev1", ACC, "r1", "goals", "1")]
    for write in writes:
        with pytest.raises(WritesFrozen):
            write()
    assert svc.repo.get("ev1", ACC) == before and len(notifier.calls) == 1
    assert svc.list_events(ACC, "ws1")["items"]  # reads keep working


# ── lists ──

def test_list_pages_by_cursor_filters_type_and_refuses_tampered_cursors(env):
    svc, _, _ = env
    for day in range(3):
        svc.create(body(start_at=START_MS + day * 86_400_000, end_at=None), ACC)
    svc.create(body(category="training", start_at=START_MS + 5 * 86_400_000, end_at=None), ACC)
    seen, cursor = [], None
    for _ in range(10):
        page = svc.list_events(ACC, "ws1", limit=1, cursor=cursor)
        seen += [i["id"] for i in page["items"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert seen == ["ev1", "ev2", "ev3", "ev4"]
    assert [i["id"] for i in svc.list_events(ACC, "ws1", type="training")["items"]] == ["ev4"]
    assert [i["id"] for i in svc.list_events(ACC, "ws1", since="2025-11-25", until="2025-11-27")["items"]] == ["ev2", "ev3"]
    assert svc.list_events(OTHER, "ws1")["items"] == []
    page = svc.list_events(ACC, "ws1", limit=1)
    from services.event_service import encode_cursor
    for bad in ("garbage!", encode_cursor({"id": "ev1", "workspace_id": "ws2", "start_at": "2025-11-24T16:00:00+00:00"})):
        with pytest.raises(InvalidQuery):
            svc.list_events(ACC, "ws1", cursor=bad)
    with pytest.raises(InvalidQuery):
        svc.list_events(ACC, "ws1", since="2025-11-25", cursor=page["next_cursor"])  # cursor outside the window
    with pytest.raises(InvalidQuery):
        svc.list_events(ACC, "ws1", since="garbage")


def test_list_by_competition_and_the_wire_view(env):
    svc, _, _ = env
    svc.create(body(competition_id="ct1"), ACC)
    svc.create(body(), ACC)
    items = svc.list_events(ACC, "ws1", competition_id="ct1")["items"]
    assert [i["id"] for i in items] == ["ev1"]
    assert not {"account_id", "app_written_at", "migrated_at", "migration_digest"} & items[0].keys()


def test_map_and_lineup_writes_leave_a_training_title_alone_and_an_empty_edit_normalizes_it(env):
    svc, _, _ = env
    svc.repo.create({"id": "tr1", "account_id": ACC, "workspace_id": "ws1", "type": "training",
                     "category": "training", "title": "Entreno", "start_at": "2025-11-26T16:00:00+00:00",
                     "participants": {}, "bookers": {}, "has_details": True})
    svc.participate("tr1", ACC, ANA, True)
    svc.patch_booker("tr1", ACC, "u1", "goals", "1")
    assert svc.repo.get("tr1", ACC)["title"] == "Entreno"
    assert svc.update("tr1", ACC, {})["title"] == "Entrenamiento Miércoles 26 de Noviembre de 2025 - 11:00 AM"
    svc.create(body(competition_id="ct1"), ACC)
    svc.repo.update("ev1", ACC, {"title": "Entreno", "category": "training", "type": "training"}, now=NOW)
    svc.save_lineup("ev1", ACC, [{"roster_entry_id": "r1", "called_up": True}])
    assert svc.repo.get("ev1", ACC)["title"] == "Entreno"
