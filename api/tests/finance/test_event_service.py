"""EventService on moto: writes, the freeze, the per-person facts on the Participation rows (one row per event and
person, plan participation-fold-in P1.3) on the event views, tenant isolation, lists and cursors.
Behaviour tests ported from the old participation and event hook tests, the calendar participate tests and the club
match tests: the same scenarios, asserting the rows instead of the event maps."""
import pytest

from api.schemas.files import FileSpec, MediaFileSpec
from repositories.event_repo_ddb import EventRepo
from repositories.club_roster_repo_ddb import ClubRosterRepo
from repositories.club_tournament_repo_ddb import ClubTournamentRepo
from repositories.ddb_session import club_roster_table, club_tournament_table
from repositories.participation_repo_ddb import ParticipationRepo
from repositories.s3_adapter import S3Adapter
from services.event_service import EventService, InvalidQuery
from services.event_writes import EventWrites, WritesFrozen
from services.participation_service import ParticipationService
from core.events import RETIRED_ATTRIBUTES, EventValidationError
from core.participation import ParticipationError

ACC, OTHER = "acc1", "acc2"
NOW = "2026-11-24T10:00:00+00:00"
START_MS, END_MS = 1764000000000, 1764007200000
ANA = {"sub": "u1", "name": "Ana"}
BETO = {"sub": "u2", "name": "Beto"}


def people(svc, item):
    """`{person id: participation}` of an event view."""
    return {p["person_id"]: p for p in svc.view(item)["participations"]}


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
    people = ParticipationService(participations, roster=ClubRosterRepo(), writes=EventWrites(), clock=lambda: NOW)
    svc = EventService(
        EventRepo(), writes=EventWrites(), s3=S3Adapter(), notifier=notifier, user_svc=Users(),
        competitions=ClubTournamentRepo(), roster=ClubRosterRepo(), participations=people,
        clock=lambda: NOW, new_id=Ids())
    return svc, notifier, participations


def body(**over):
    base = {"workspace_id": "ws1", "title": "vs Rojos", "category": "match", "start_at": START_MS, "end_at": END_MS}
    base.update(over)
    return base


def rows(participations, event_id):
    """Every stored row of the event (read from the table: the repo's reads hide nothing here, but scans are
    strongly consistent)."""
    from repositories.ddb_session import participation_table
    return {r["id"]: r for r in participation_table().scan(ConsistentRead=True)["Items"]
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


def test_delete_removes_the_event_and_every_row_of_it_only_for_this_account(env):
    svc, _, participations = env
    svc.create(body(competition_id="ct1"), ACC)
    svc.rsvp("ev1", ACC, ANA, True)
    svc.save_lineup("ev1", ACC, [{"roster_entry_id": "r1", "called_up": True},
                                 {"roster_entry_id": "r2", "called_up": True}])
    assert set(rows(participations, "ev1")) == {"ev1#u1", "ev1#guest#r2"}
    assert svc.delete("ev1", OTHER) is False and svc.repo.get("ev1", ACC)
    assert svc.delete("ev1", ACC) is True and svc.repo.get("ev1", ACC) is None
    assert rows(participations, "ev1") == {}


# ── sign-up (the old calendar participate rules, end to end) ──

def test_sign_up_writes_one_row_with_the_answer_and_an_attendance_record(env):
    svc, _, participations = env
    svc.create(body(), ACC)
    after = svc.rsvp("ev1", ACC, ANA, True)
    row = rows(participations, "ev1")["ev1#u1"]
    assert row["rsvp"] == "yes" and row["attended"] is True and row["name"] == "Ana" and row["rsvp_at"] == NOW
    assert row["event_id"] == "ev1" and row["user_id"] == "u1" and row["workspace_id"] == "ws1"
    assert row["created_at"] == row["updated_at"] == NOW and "source" not in row
    view = people(svc, after)
    assert view["u1"]["rsvp"] == "yes" and view["u1"]["name"] == "Ana" and view["u1"]["attended"] is True
    assert "participants" not in svc.repo.get("ev1", ACC)  # the event item is not written


def test_two_sign_ups_never_lose_each_other(env):
    svc, _, participations = env
    svc.create(body(), ACC)
    svc.rsvp("ev1", ACC, ANA, True)
    after = people(svc, svc.rsvp("ev1", ACC, BETO, True))
    assert {u: p["rsvp"] for u, p in after.items()} == {"u1": "yes", "u2": "yes"}
    assert set(rows(participations, "ev1")) == {"ev1#u1", "ev1#u2"}


def test_withdrawal_deletes_an_untouched_row(env):
    svc, _, participations = env
    svc.create(body(), ACC)
    svc.rsvp("ev1", ACC, ANA, True)
    assert people(svc, svc.rsvp("ev1", ACC, ANA, False)) == {}
    assert rows(participations, "ev1") == {}


def test_a_withdrawn_user_keeps_the_record_with_recorded_data(env):
    svc, _, participations = env
    svc.create(body(), ACC)
    svc.rsvp("ev1", ACC, ANA, True)
    svc.patch_participation("ev1", ACC, "u1", {"goals": 2})
    after = people(svc, svc.rsvp("ev1", ACC, ANA, False))
    assert after["u1"]["rsvp"] == "no" and after["u1"]["goals"] == 2 and after["u1"]["attended"] is True
    row = rows(participations, "ev1")["ev1#u1"]
    assert row["rsvp"] == "no" and row["goals"] == 2 and row["attended"] is True


def test_a_calendar_only_event_records_the_answer_only(env):
    svc, _, participations = env
    svc.repo.create({"id": "cal_c1", "account_id": ACC, "workspace_id": "ws1", "type": "other",
                     "calendar_event_id": "c1"})
    after = people(svc, svc.rsvp("c1", ACC, ANA, True))
    assert after["u1"]["rsvp"] == "yes" and after["u1"]["attended"] is None
    assert "attended" not in rows(participations, "cal_c1")["cal_c1#u1"]


def test_a_sign_up_to_a_missing_or_foreign_event_is_none(env):
    svc, _, participations = env
    svc.create(body(), ACC)
    assert svc.rsvp("nope", ACC, ANA, True) is None
    assert svc.rsvp("ev1", OTHER, ANA, True) is None
    assert rows(participations, "ev1") == {}


def test_a_sign_up_of_a_rostered_player_of_a_competition_match_calls_him_up(env):
    svc, _, participations = env
    svc.create(body(competition_id="ct1"), ACC)
    svc.rsvp("ev1", ACC, ANA, True)  # u1 is roster entry r1 of ct1
    row = rows(participations, "ev1")["ev1#u1"]
    assert row["called_up"] is True and row["roster_entry_id"] == "r1"
    svc.patch_participation("ev1", ACC, "u1", {"attended": False})
    row = rows(participations, "ev1")["ev1#u1"]
    assert row["called_up"] is False and row["lineup_status"] == "" and row["minutes"] == 0
    assert "lineup_saved_at" not in svc.repo.get("ev1", ACC)  # only a coach save registers the match


def test_a_lost_sign_up_race_is_retried_then_a_conflict(env, monkeypatch):
    from services.participation_service import ParticipationConflict
    svc, _, participations = env
    svc.create(body(), ACC)
    calls = []
    real = participations.apply

    def flaky(*args, **kwargs):
        calls.append(1)
        return False if len(calls) < 3 else real(*args, **kwargs)

    monkeypatch.setattr(participations, "apply", flaky)
    svc.rsvp("ev1", ACC, ANA, True)
    assert len(calls) == 3 and rows(participations, "ev1")["ev1#u1"]["rsvp"] == "yes"
    monkeypatch.setattr(participations, "apply", lambda *a, **k: False)
    with pytest.raises(ParticipationConflict):
        svc.rsvp("ev1", ACC, BETO, True)


# ── attendance and stats ──

def test_patch_sets_only_the_given_fields(env):
    svc, _, participations = env
    svc.create(body(), ACC)
    svc.rsvp("ev1", ACC, ANA, True)
    _, row = svc.patch_participation("ev1", ACC, "u1", {"yellow_card": True})
    assert row["yellow_card"] is True and row["attended"] is True and "goals" not in row
    with pytest.raises(ParticipationError):
        svc.patch_participation("ev1", ACC, "u9", {"goals": 1})
    assert svc.patch_participation("ev1", OTHER, "u1", {"goals": 1}) is None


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


# ── gallery of a match ──

def media_spec(name="gol.mp4", ctype="video/mp4", size=1000):
    return MediaFileSpec(file_name=name, content_type=ctype, size=size)


def test_the_gallery_appends_and_never_touches_the_event_images(env):
    svc, _, _ = env
    svc.create(body(), ACC)
    svc.add_images("ev1", ACC, ["portada.jpg"])
    [up] = svc.presign_media("ev1", ACC, [media_spec("mi gol.mp4")])
    assert up["key"].startswith("dev/accounts/acc1/events/ev1/media/") and up["key"].endswith("-mi_gol.mp4")
    first = svc.add_media("ev1", ACC, [up["key"]])
    [up2] = svc.presign_media("ev1", ACC, [media_spec("mi gol.mp4")])
    assert up2["key"] != up["key"]  # the same file name twice gets two keys
    after = svc.add_media("ev1", ACC, [up2["key"]])
    assert [m["key"] for m in after] == [first[0]["key"], up2["key"]] and after[0]["kind"] == "video"
    # the event form replaces `images`; the gallery survives it, and vice versa
    svc.add_images("ev1", ACC, ["otra.jpg"])
    view = svc.view(svc.repo.get("ev1", ACC))
    assert [m["key"] for m in view["media"]] == [up["key"], up2["key"]]
    assert view["images"][0].endswith("/events/ev1/otra.jpg")
    assert view["media"][0]["url"].startswith("https://") and view["media"][0]["url"].endswith(up["key"])


def test_removing_from_the_gallery_deletes_the_file_and_is_idempotent(env, monkeypatch):
    svc, _, _ = env
    svc.create(body(), ACC)
    keys = [u["key"] for u in svc.presign_media("ev1", ACC, [media_spec("a.jpg", "image/jpeg"),
                                                            media_spec("b.webm", "video/webm")])]
    svc.add_media("ev1", ACC, keys)
    deleted = []
    monkeypatch.setattr(svc.s3, "delete_file", deleted.append)
    assert [m["key"] for m in svc.remove_media("ev1", ACC, keys[0])] == [keys[1]]
    assert [m["key"] for m in svc.remove_media("ev1", ACC, keys[0])] == [keys[1]]
    assert deleted == [keys[0]]


def test_the_gallery_of_another_account_or_a_missing_event_is_none(env):
    svc, _, _ = env
    svc.create(body(), ACC)
    assert svc.presign_media("ev1", OTHER, [media_spec()]) is None
    assert svc.add_media("nope", ACC, []) is None and svc.remove_media("ev1", OTHER, "k") is None


def test_the_gallery_cap_is_checked_on_presign_and_held_by_the_write(env, monkeypatch):
    import services.event_service as module
    svc, _, _ = env
    svc.create(body(), ACC)
    monkeypatch.setattr(module, "MAX_MEDIA_PER_EVENT", 2)
    keys = [u["key"] for u in svc.presign_media("ev1", ACC, [media_spec("a.jpg", "image/jpeg"),
                                                            media_spec("b.jpg", "image/jpeg")])]
    with pytest.raises(EventValidationError):
        svc.presign_media("ev1", ACC, [media_spec("a.jpg", "image/jpeg")] * 3)
    svc.add_media("ev1", ACC, keys)
    from services.event_service import EventConflict
    with pytest.raises(EventConflict):
        svc.add_media("ev1", ACC, [keys[0].replace("-a.jpg", "-c.jpg")])
    assert len(svc.repo.get("ev1", ACC)["media"]) == 2


# ── call-up ──

def test_a_lineup_save_writes_the_rows_and_the_saved_mark_in_one_go_and_stats_survive(env):
    svc, _, participations = env
    svc.create(body(competition_id="ct1"), ACC)
    after = svc.save_lineup("ev1", ACC, [{"roster_entry_id": "r1", "called_up": True, "lineup_status": "starter",
                                          "minutes": 90},
                                         {"roster_entry_id": "r2", "called_up": False}])
    assert after["lineup_saved_at"] == NOW and svc.repo.get("ev1", ACC)["lineup_saved_at"] == NOW
    stored = rows(participations, "ev1")
    assert stored["ev1#u1"]["lineup_status"] == "starter" and "rsvp" not in stored["ev1#u1"]
    assert stored["ev1#guest#r2"]["guest"] is True and stored["ev1#guest#r2"]["name"] == "Invitado"
    svc.save_lineup("ev1", ACC, [{"roster_entry_id": "r2", "called_up": True, "lineup_status": "sub"}])
    svc.patch_participation("ev1", ACC, "guest#r2", {"goals": 2})
    after = svc.save_lineup("ev1", ACC, [{"roster_entry_id": "r2", "called_up": True, "minutes": 80}])
    guest = people(svc, after)["guest#r2"]
    assert (guest["roster_entry_id"], guest["called_up"], guest["lineup_status"], guest["minutes"], guest["goals"]) == (
        "r2", True, "", 80, 2)
    assert set(rows(participations, "ev1")) == {"ev1#guest#r2"}  # u1 had nothing else: gone


def test_lineup_rules(env):
    svc, _, _ = env
    svc.create(body(competition_id="ct1"), ACC)
    svc.create(body(), ACC)
    with pytest.raises(ParticipationError):
        svc.save_lineup("ev1", ACC, [{"roster_entry_id": "r-nobody", "called_up": True}])
    with pytest.raises(ParticipationError):
        svc.save_lineup("ev2", ACC, [])  # not a competition match
    svc.save_lineup("ev1", ACC, [{"roster_entry_id": "r2", "called_up": False}])
    with pytest.raises(ParticipationError):
        svc.patch_participation("ev1", ACC, "guest#r2", {"goals": 1})  # not called up
    with pytest.raises(ParticipationError):
        svc.patch_participation("ev1", ACC, "guest#r-nobody", {"goals": 1})
    assert svc.save_lineup("ev1", OTHER, []) is None


def test_a_lineup_save_on_an_event_deleted_meanwhile_writes_nothing(env, monkeypatch):
    from services.participation_service import ParticipationConflict
    svc, _, participations = env
    svc.create(body(competition_id="ct1"), ACC)
    event = svc.repo.get("ev1", ACC)
    svc.repo.delete("ev1", ACC)
    monkeypatch.setattr(svc.repo, "resolve", lambda *a: event)
    with pytest.raises(ParticipationConflict):
        svc.save_lineup("ev1", ACC, [{"roster_entry_id": "r1", "called_up": True}])
    assert rows(participations, "ev1") == {}


def test_leaving_the_competition_clears_the_call_ups_and_the_saved_mark(env):
    svc, _, participations = env
    svc.create(body(competition_id="ct1"), ACC)
    svc.rsvp("ev1", ACC, ANA, True)
    svc.save_lineup("ev1", ACC, [{"roster_entry_id": "r1", "called_up": True},
                                 {"roster_entry_id": "r2", "called_up": True}])
    assert svc.remove_from_competition("ev1", ACC) is True
    item = svc.repo.get("ev1", ACC)
    assert not {"competition_id", "club_match_id", "lineup_saved_at"} & item.keys()
    stored = rows(participations, "ev1")
    assert set(stored) == {"ev1#u1"} and "called_up" not in stored["ev1#u1"] and stored["ev1#u1"]["rsvp"] == "yes"


# ── the freeze ──

def test_every_write_is_refused_while_frozen_and_nothing_is_written(env, monkeypatch):
    svc, notifier, _ = env
    svc.create(body(competition_id="ct1"), ACC)
    before = svc.repo.get("ev1", ACC)
    monkeypatch.setenv("EVENT_WRITES", "frozen")
    writes = [lambda: svc.create(body(), ACC), lambda: svc.update("ev1", ACC, {"title": "x"}),
              lambda: svc.delete("ev1", ACC), lambda: svc.presign_images("ev1", ACC, []),
              lambda: svc.add_images("ev1", ACC, ["x"]), lambda: svc.save_lineup("ev1", ACC, []),
              lambda: svc.presign_media("ev1", ACC, []), lambda: svc.add_media("ev1", ACC, []),
              lambda: svc.remove_media("ev1", ACC, "k"),
              lambda: svc.rsvp("ev1", ACC, ANA, True), lambda: svc.patch_participation("ev1", ACC, "u1", {"goals": 1}),
              lambda: svc.remove_from_competition("ev1", ACC), lambda: svc.strip_roster_entry("ct1", "r1", ACC),
              lambda: svc.participations.rsvp(before, ANA, True),
              lambda: svc.participations.save_lineup(before, []),
              lambda: svc.participations.delete_event_rows(before)]
    for write in writes:
        with pytest.raises(WritesFrozen):
            write()
    assert svc.repo.get("ev1", ACC) == before and len(notifier.calls) == 1
    assert rows(svc.participations.repo, "ev1") == {}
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
    svc.rsvp("ev1", ACC, ANA, True)
    items = svc.list_events(ACC, "ws1", competition_id="ct1")["items"]
    assert [i["id"] for i in items] == ["ev1"]
    assert not {"account_id", "app_written_at", "migrated_at", "migration_digest"} & items[0].keys()
    assert [p["person_id"] for p in items[0]["participations"]] == ["u1"]  # the people, from the rows
    assert items[0]["participation_summary"] == {"going": 1, "attended": 1, "present": 1, "called_up": 1}  # D4
    assert svc.list_events(ACC, "ws1")["items"][1]["participations"] == []
    assert not set(RETIRED_ATTRIBUTES) & items[0].keys()  # the old maps are never on the wire
    _, rows, _ = svc.list_page(ACC, "ws1", competition_id="ct1")
    assert [r["id"] for r in rows["ev1"]] == ["ev1#u1"]


def test_per_person_and_lineup_writes_leave_a_training_title_alone_and_an_empty_edit_normalizes_it(env):
    svc, _, _ = env
    svc.repo.create({"id": "tr1", "account_id": ACC, "workspace_id": "ws1", "type": "training",
                     "category": "training", "title": "Entreno", "start_at": "2025-11-26T16:00:00+00:00",
                     "has_details": True})
    svc.rsvp("tr1", ACC, ANA, True)
    svc.patch_participation("tr1", ACC, "u1", {"goals": 1})
    assert svc.repo.get("tr1", ACC)["title"] == "Entreno"
    assert svc.update("tr1", ACC, {})["title"] == "Entrenamiento Miércoles 26 de Noviembre de 2025 - 11:00 AM"
    svc.create(body(competition_id="ct1"), ACC)
    svc.repo.update("ev1", ACC, {"title": "Entreno", "category": "training", "type": "training"}, now=NOW)
    svc.save_lineup("ev1", ACC, [{"roster_entry_id": "r1", "called_up": True}])
    assert svc.repo.get("ev1", ACC)["title"] == "Entreno"


def test_leaving_the_competition_clears_the_call_ups_before_touching_the_event(env, monkeypatch):
    svc, _, participations = env
    svc.create(body(competition_id="ct1"), ACC)
    svc.save_lineup("ev1", ACC, [{"roster_entry_id": "r2", "called_up": True}])

    def broken(*a, **k):
        raise RuntimeError("dynamo down")

    clear = svc.participations.clear_call_ups
    svc.participations.clear_call_ups = broken
    with pytest.raises(RuntimeError):
        svc.remove_from_competition("ev1", ACC)
    assert svc.repo.get("ev1", ACC)["competition_id"] == "ct1" and "ev1#guest#r2" in rows(participations, "ev1")
    svc.participations.clear_call_ups = clear
    monkeypatch.setattr(svc.repo, "update", broken)
    with pytest.raises(RuntimeError):
        svc.remove_from_competition("ev1", ACC)
    assert svc.repo.get("ev1", ACC)["competition_id"] == "ct1" and rows(participations, "ev1") == {}


def test_a_lineup_body_holds_at_most_99_entries():
    from pydantic import ValidationError
    from api.schemas.club_tournaments import LineupIn
    entry = {"rosterEntryId": "r1", "calledUp": True}
    assert len(LineupIn(entries=[entry] * 99).entries) == 99
    with pytest.raises(ValidationError):
        LineupIn(entries=[entry] * 100)
