"""Every Calendar, Tour and ClubMatch write that changes an event calls EventSync.refresh with the touched ids,
and a failing or missing mirror never changes what the request does."""
import copy
from unittest.mock import MagicMock

import pytest

from api.schemas.calendar import ParticipationRequest, PutCalendarEvent
from api.schemas.club_tournaments import MatchIn
from api.schemas.tours import PatchProperty, PutTour
from services.calendar_service import CalendarService
from services.club_tournament_service import ClubTournamentService
from services.tour_service import TourService
from tests.test_tour_participation_hooks import FakeTourRepo, S3Stub, booker, tour

ACC = "acc1"


class RecordingEventSync:
    def __init__(self, fail=False):
        self.calls, self.fail, self.lineup_flags, self.log = [], fail, [], None

    def refresh(self, account_id, *, calendar_ids=(), tour_ids=(), match_ids=(), lineups=True):
        self.lineup_flags.append(lineups)
        if self.log is not None:
            self.log.append("refresh")
        self.calls.append({"account_id": account_id, "calendar_ids": sorted(i for i in calendar_ids if i),
                           "tour_ids": sorted(i for i in tour_ids if i), "match_ids": sorted(i for i in match_ids if i)})
        if self.fail:
            raise RuntimeError("mirror exploded")


class FakeCalendarRepo:
    def __init__(self, items=()):
        self.items = {i["id"]: copy.deepcopy(i) for i in items}

    def get(self, event_id, account_id):
        item = self.items.get(event_id)
        return copy.deepcopy(item) if item and item["account_id"] == account_id else None

    def put(self, item):
        self.items[item["id"]] = copy.deepcopy(item)

    def update(self, event_id, account_id, updates):
        if getattr(self, "log", None) is not None:
            self.log.append("update")
        self.items[event_id].update(copy.deepcopy(updates))

    def delete(self, event_id, account_id):
        self.items.pop(event_id, None)


class FakeMatchRepo(FakeCalendarRepo):
    def list_by_tournament(self, tournament_id, account_id):
        return [copy.deepcopy(m) for m in self.items.values() if m["tournament_id"] == tournament_id]


class Users:
    def list_users(self, account_id, group=None, include_disabled=False):
        return []


class Notifier:
    def calendar_event_created(self, **kwargs):
        pass


def calendar_service(events=(), matches=(), tours=(), sync=None):
    sync = sync or RecordingEventSync()
    tour_svc = TourService(FakeTourRepo(list(tours)), S3Stub(), notifier=None, event_sync=sync)
    svc = CalendarService(FakeCalendarRepo(events), None, Notifier(), tour_svc, Users(),
                          club_match_repo=FakeMatchRepo(matches), event_sync=sync)
    return svc, sync


def put_event(**over):
    base = dict(id="ignored", description=None, start=1764000000000, end=1764007200000, title="vs Rojos",
                category="match", group="ws1")
    base.update(over)
    return PutCalendarEvent(**base)


# ── TourService ──────────────────────────────────────────────────────

def make_tours(items=(), sync=None):
    sync = sync if sync is not None else RecordingEventSync()
    return TourService(FakeTourRepo(list(items)), S3Stub(), notifier=None, event_sync=sync), sync


def test_tour_create_update_and_delete_refresh_the_tour_and_its_calendar_event():
    svc, sync = make_tours([tour(calendar_event_id="c1")])
    svc.create(PutTour(id="tour_9", name="Nuevo", images=[], calendarEventId="c9"), ACC)
    svc.update("tour_1", ACC, PutTour(name="Otro"))
    svc.update_attributes("tour_1", ACC, scores={"home": 2, "away": 0})
    svc.delete("tour_1", ACC)
    assert sync.calls == [
        {"account_id": ACC, "calendar_ids": ["c9"], "tour_ids": ["tour_9"], "match_ids": []},
        {"account_id": ACC, "calendar_ids": ["c1", "c1"], "tour_ids": ["tour_1", "tour_1"], "match_ids": []},
        {"account_id": ACC, "calendar_ids": ["c1", "c1"], "tour_ids": ["tour_1", "tour_1"], "match_ids": []},
        {"account_id": ACC, "calendar_ids": ["c1"], "tour_ids": ["tour_1"], "match_ids": []},
    ]


def test_bookers_and_images_writes_do_not_refresh_the_event():
    svc, sync = make_tours([tour({"u1": booker()})])
    svc.update_booker_property("tour_1", ACC, "u1", PatchProperty(name="goals", value="1"))
    svc.update_attributes("tour_1", ACC, bookers={})
    svc.add_images("tour_1", ACC, [])
    assert sync.calls == []


def test_a_failing_event_mirror_never_changes_tour_results():
    svc, _ = make_tours([tour(), tour(id="tour_2")], sync=RecordingEventSync(fail=True))
    assert svc.update_attributes("tour_1", ACC, name="Otro")["name"] == "Otro"
    assert svc.create(PutTour(id="tour_9", name="N", images=[]), ACC)["id"] == "tour_9"
    assert svc.delete("tour_2", ACC) is None


def test_without_an_event_mirror_delete_behaves_as_before():
    repo = FakeTourRepo([tour()])
    TourService(repo, S3Stub(), notifier=None).delete("tour_1", ACC)
    assert repo.items == {}


# ── CalendarService ──────────────────────────────────────────────────

def test_calendar_create_refreshes_the_new_event_its_tour_and_the_linked_match():
    match = {"id": "m1", "account_id": ACC, "workspace_id": "ws1", "tournament_id": "ct1", "calendar_event_id": "old"}
    old = {"id": "old", "account_id": ACC, "club_match_id": "m1", "user_group": "ws1"}
    svc, sync = calendar_service(events=[old], matches=[match])
    created = svc.create(put_event(clubMatchId="m1"), ACC)
    last = sync.calls[-1]
    assert last["calendar_ids"] == sorted([created["id"], "old"])
    assert last["tour_ids"] == [created["tourId"]] and last["match_ids"] == ["m1"]


def test_calendar_create_refreshes_even_when_a_later_step_fails():
    svc, sync = calendar_service()
    svc.notifier = MagicMock()
    svc.notifier.calendar_event_created.side_effect = RuntimeError("courier down")
    with pytest.raises(RuntimeError):
        svc.create(put_event(), ACC)
    assert len(sync.calls) == 1 and len(sync.calls[0]["calendar_ids"]) == 1


def test_calendar_update_refreshes_old_and_new_match_links():
    event = {"id": "c1", "account_id": ACC, "user_group": "ws1", "tour_id": "t1", "club_match_id": "m1",
             "title": "A", "event_start": 1, "event_end": 2, "category": "match"}
    m1 = {"id": "m1", "account_id": ACC, "workspace_id": "ws1", "tournament_id": "ct1", "calendar_event_id": "c1"}
    m2 = {"id": "m2", "account_id": ACC, "workspace_id": "ws1", "tournament_id": "ct1", "calendar_event_id": "c7"}
    c7 = {"id": "c7", "account_id": ACC, "club_match_id": "m2", "user_group": "ws1"}
    svc, sync = calendar_service(events=[event, c7], matches=[m1, m2])
    svc.update("c1", ACC, put_event(id="c1", title="B", clubMatchId="m2"))
    assert sync.calls[-1] == {"account_id": ACC, "calendar_ids": ["c1", "c7"], "tour_ids": ["t1"],
                              "match_ids": ["m1", "m2"]}


def test_calendar_delete_refreshes_its_tour_and_match():
    event = {"id": "c1", "account_id": ACC, "user_group": "ws1", "tour_id": "t1", "club_match_id": "m1"}
    m1 = {"id": "m1", "account_id": ACC, "workspace_id": "ws1", "tournament_id": "ct1", "calendar_event_id": "c1"}
    svc, sync = calendar_service(events=[event], matches=[m1])
    svc.delete("c1", ACC)
    assert sync.calls == [{"account_id": ACC, "calendar_ids": ["c1"], "tour_ids": ["t1"], "match_ids": ["m1"]}]


def test_participate_refreshes_its_calendar_event_only():
    event = {"id": "c1", "account_id": ACC, "participants": {}, "tour_id": "tour_1"}
    svc, sync = calendar_service(events=[event], tours=[tour()])
    svc.participate("c1", ACC, {"sub": "u1", "name": "Ana"}, ParticipationRequest(value=True))
    assert sync.calls == [{"account_id": ACC, "calendar_ids": ["c1"], "tour_ids": [], "match_ids": []}]


def test_a_failing_mirror_never_changes_participate():
    event = {"id": "c1", "account_id": ACC, "participants": {}, "tour_id": "tour_1"}
    svc, _ = calendar_service(events=[event], tours=[tour()], sync=RecordingEventSync(fail=True))
    svc.participate("c1", ACC, {"sub": "u1", "name": "Ana"}, ParticipationRequest(value=True))
    assert svc.repo.get("c1", ACC)["participants"] == {"u1": "Ana"}


def test_participate_on_a_missing_event_refreshes_nothing():
    svc, sync = calendar_service()
    assert svc.participate("nope", ACC, {"sub": "u1", "name": "Ana"}, ParticipationRequest(value=True)) is None
    assert sync.calls == []


# ── ClubTournamentService ────────────────────────────────────────────

def club_service(matches=(), sync=None):
    sync = sync or RecordingEventSync()
    tournaments = MagicMock()
    tournaments.get.return_value = {"id": "ct1", "account_id": ACC, "workspace_id": "ws1"}
    roster = MagicMock()
    roster.list_by_tournament.return_value = []
    match_repo = FakeMatchRepo(matches)
    svc = ClubTournamentService(tournaments, roster, match_repo, FakeCalendarRepo(), event_sync=sync)
    return svc, sync, match_repo


def test_match_create_update_delete_refresh_the_match_and_its_calendar_event():
    m = {"id": "m1", "account_id": ACC, "workspace_id": "ws1", "tournament_id": "ct1", "calendar_event_id": "c1"}
    svc, sync, _ = club_service([m])
    created = svc.create_match("ct1", "ws1", ACC, MatchIn(date="2026-01-10", rival="Azules"))
    svc.update_match("ct1", "m1", "ws1", ACC, MatchIn(date="2026-01-11", rival="Rojos"))
    svc.delete_match("ct1", "m1", "ws1", ACC)
    assert sync.calls == [
        {"account_id": ACC, "calendar_ids": [], "tour_ids": [], "match_ids": [created["id"]]},
        {"account_id": ACC, "calendar_ids": [], "tour_ids": [], "match_ids": ["m1"]},
        {"account_id": ACC, "calendar_ids": ["c1"], "tour_ids": [], "match_ids": ["m1"]},
    ]


def test_tournament_delete_refreshes_every_match_once():
    ms = [{"id": f"m{i}", "account_id": ACC, "workspace_id": "ws1", "tournament_id": "ct1",
           "calendar_event_id": None} for i in (1, 2)]
    svc, sync, _ = club_service(ms)
    svc.delete_tournament("ct1", "ws1", ACC)
    assert sync.calls == [{"account_id": ACC, "calendar_ids": [], "tour_ids": [], "match_ids": ["m1", "m2"]}]


def test_a_failing_event_mirror_never_blocks_match_writes():
    svc, _, repo = club_service(sync=RecordingEventSync(fail=True))
    created = svc.create_match("ct1", "ws1", ACC, MatchIn(date="2026-01-10", rival="Azules"))
    assert created["id"] in repo.items


# ── no mirror / failing mirror / DI ──────────────────────────────────

def plain_calendar_service(events=(), matches=()):
    tour_svc = TourService(FakeTourRepo([]), S3Stub(), notifier=None)
    return CalendarService(FakeCalendarRepo(events), None, Notifier(), tour_svc, Users(),
                           club_match_repo=FakeMatchRepo(matches), event_sync=None)


def test_calendar_service_without_a_mirror_behaves_as_before():
    event = {"id": "c1", "account_id": ACC, "user_group": "ws1", "tour_id": "t1", "title": "A",
             "event_start": 1, "event_end": 2, "category": "match"}
    svc = plain_calendar_service(events=[event])
    created = svc.create(put_event(), ACC)
    assert created["title"] == "vs Rojos" and created["tourId"]
    assert svc.update("c1", ACC, put_event(id="c1", title="B"))["title"] == "B"
    assert svc.delete("c1", ACC) is None and svc.repo.get("c1", ACC) is None


def test_club_service_without_a_mirror_behaves_as_before():
    svc = ClubTournamentService(MagicMock(get=MagicMock(return_value={"id": "ct1", "account_id": ACC,
                                                                        "workspace_id": "ws1"})),
                                MagicMock(), FakeMatchRepo(), FakeCalendarRepo())
    assert svc.create_match("ct1", "ws1", ACC, MatchIn(date="2026-01-10", rival="Azules"))["rival"] == "Azules"


def test_a_failing_mirror_never_changes_calendar_results():
    event = {"id": "c1", "account_id": ACC, "user_group": "ws1", "tour_id": "t1", "title": "A",
             "event_start": 1, "event_end": 2, "category": "match"}
    svc, sync = calendar_service(events=[event], sync=RecordingEventSync(fail=True))
    assert svc.create(put_event(), ACC)["title"] == "vs Rojos"
    assert svc.update("c1", ACC, put_event(id="c1", title="B"))["title"] == "B"
    assert svc.delete("c1", ACC) is None
    assert len(sync.calls) >= 3


def test_a_link_failure_still_refreshes_the_previously_linked_event():
    match = {"id": "m1", "account_id": ACC, "workspace_id": "ws1", "tournament_id": "ct1", "calendar_event_id": "old"}
    svc, sync = calendar_service(matches=[match])
    svc.club_match_repo.update = MagicMock(side_effect=RuntimeError("ddb down"))
    with pytest.raises(RuntimeError):
        svc.create(put_event(clubMatchId="m1"), ACC)
    assert "old" in sync.calls[-1]["calendar_ids"]


def test_get_event_sync_is_none_without_the_table(monkeypatch):
    import di
    monkeypatch.delenv("EVENT_TABLE_NAME", raising=False)
    assert di.get_event_sync() is None


def test_get_event_sync_alerts_when_it_cannot_be_built(monkeypatch):
    import di
    import repositories.event_repo_ddb as repo_module
    import utils.slack_alerts as slack
    alerts = []
    monkeypatch.setenv("EVENT_TABLE_NAME", "x-Event")
    monkeypatch.setattr(repo_module, "EventRepo", MagicMock(side_effect=RuntimeError("no table")))
    monkeypatch.setattr(slack, "alert_with_stack", lambda **kw: alerts.append(kw))
    assert di.get_event_sync() is None
    assert len(alerts) == 1 and alerts[0]["title"] == "Event mirror disabled"


def test_participate_skips_the_lineup_resync_and_other_writes_keep_it():
    event = {"id": "c1", "account_id": ACC, "participants": {}, "tour_id": "tour_1", "title": "x"}
    svc, sync = calendar_service(events=[event], tours=[tour()])
    svc.participate("c1", ACC, {"sub": "u1", "name": "Ana"}, ParticipationRequest(value=True))
    svc.update("c1", ACC, put_event(title="y"))
    assert sync.lineup_flags[0] is False and sync.lineup_flags[1:] and all(sync.lineup_flags[1:])


def test_participate_refreshes_after_the_calendar_write():
    event = {"id": "c1", "account_id": ACC, "participants": {}}
    svc, sync = calendar_service(events=[event])
    sync.log = svc.repo.log = []
    svc.participate("c1", ACC, {"sub": "u1", "name": "Ana"}, ParticipationRequest(value=True))
    assert sync.log == ["update", "refresh"]
