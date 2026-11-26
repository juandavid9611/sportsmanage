"""verify_event_migration.py: the documented differences are ignored and nothing else; the write checks pass
against the real routes on moto and clean up after themselves; the token is never printed."""
import base64
import json
from unittest import mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from migrations.event_migration import verify_event_migration as verify
from tests.finance.conftest import finance_db  # noqa: F401

ACC, WS, ME = "acc1", "ws1", "u-admin"


def test_normalize_ignores_exactly_the_documented_differences():
    before = {"status": 200, "body": [
        {"id": "t1", "eventType": "training", "name": "Entrenamiento Lunes", "createdAt": "2026-11-20T09:00:00",
         "calendarEventId": "c1", "available": {"startDate": 1764000000000, "endDate": None},
         "images": ["https://b/dev/accounts/acc1/tours/t1/a.jpg"]},
        {"id": "c1", "start": 1764000000000, "createTour": True}]}
    after = {"status": 200, "body": [
        {"id": "c1", "start": "2025-11-24T16:00:00+00:00"},
        {"id": "t1", "eventType": "training", "name": "Entreno", "createdAt": "2026-11-20T14:00:00+00:00",
         "calendarEventId": "c1", "available": {"startDate": "2025-11-24T16:00:00+00:00", "endDate": None},
         "images": ["https://b/dev/accounts/acc1/events/t1/a.jpg"]}]}
    assert verify.compare({"k": before}, {"k": after}, divergent_titles={"c1"}) == []
    assert verify.compare({"k": before}, {"k": after}) == ["k: [1]/name"]  # only the dry run's divergent ids
    after["body"][1]["bookers"] = {"u1": {"goals": 1}}
    after["body"][0]["title"] = "secret value"
    problems = verify.compare({"k": before}, {"k": after}, divergent_titles={"c1"})
    assert problems == ["k: [0]/title (only in after)", "k: [1]/bookers (only in after)"]
    assert "secret" not in " ".join(problems)


def test_the_image_rule_touches_paths_only():
    assert verify.normalize({"name": "tours/ and /tours/ tours"}) == {"name": "tours/ and /tours/ tours"}
    assert verify.normalize({"images": ["dev/accounts/a1/tours/t1/x.jpg"]}) == {
        "images": ["dev/accounts/a1/events/t1/x.jpg"]}


def test_a_failing_events_page_is_a_failure(api, monkeypatch):
    client, svc = api
    real = client.call
    monkeypatch.setattr(client, "call", lambda m, p, params=None, body=None: (503, None) if p == "/events"
                        else real(m, p, params, body))
    reads = verify.snapshot(client, [WS], month="2026-12", events=True)
    assert reads["events:ws1"]["status"] == 503 and verify.failed_reads(reads) == ["events:ws1"]


def test_status_changes_and_missing_reads_are_reported_and_new_reads_skipped():
    before = {"a": {"status": 200, "body": {}}, "b": {"status": 200, "body": {}}}
    after = {"a": {"status": 503, "body": {}}, "b": {"status": 200, "body": {}}, "events:ws1": {"status": 200}}
    assert verify.compare(before, after) == ["a: status 200 != 503"]


def test_token_subject_reads_the_sub_claim_without_verifying():
    payload = base64.urlsafe_b64encode(json.dumps({"sub": "u9"}).encode()).decode().rstrip("=")
    assert verify.token_subject(f"h.{payload}.s") == "u9" and verify.token_subject("garbage") is None


@pytest.fixture
def api(finance_db, monkeypatch):  # noqa: F811
    monkeypatch.setenv("ENV", "dev")
    monkeypatch.delenv("EVENT_WRITES", raising=False)
    with mock.patch("requests.get") as fake_get:
        fake_get.return_value.json.return_value = {"keys": []}
        import auth
        import di
        from api import club_tournaments, events, events_compat
    from repositories.club_roster_repo_ddb import ClubRosterRepo
    from repositories.club_tournament_repo_ddb import ClubTournamentRepo
    from repositories.event_repo_ddb import EventRepo
    from repositories.s3_adapter import S3Adapter
    from services.club_tournament_service import ClubTournamentService
    from services.event_service import EventService
    from services.event_writes import EventWrites

    from repositories.participation_repo_ddb import ParticipationRepo
    from services.participation_service import ParticipationService
    people = ParticipationService(ParticipationRepo(), roster=ClubRosterRepo(), writes=EventWrites())
    svc = EventService(EventRepo(), writes=EventWrites(), s3=S3Adapter(), competitions=ClubTournamentRepo(),
                       roster=ClubRosterRepo(), participations=people)
    app = FastAPI()
    for router in (events.router, events_compat.router, club_tournaments.router):
        app.include_router(router)

    class Accounts:
        def get(self, account_id):
            return {"id": account_id, "product": "club"}

    app.dependency_overrides.update({
        di.get_event_service: lambda: svc,
        di.get_club_tournament_service: lambda: ClubTournamentService(ClubTournamentRepo(), ClubRosterRepo(),
                                                                      events=svc),
        di.get_account_service: Accounts,
        auth.get_current_user: lambda: {"sub": ME, "name": "Admin"},
        auth.get_account_id: lambda: ACC,
        auth.get_account_role: lambda: "admin",
        auth.get_workspace_role: lambda: "admin",
    })
    return verify.Api("", ACC, "secret-token", session=TestClient(app)), svc


def test_write_checks_pass_on_the_real_routes_and_clean_up(api, capsys):
    client, svc = api
    assert verify.write_checks(client, WS, ME, insights=False) == []
    out = capsys.readouterr().out
    assert "FAIL" not in out and "secret-token" not in out
    assert svc.repo.list_by_account(ACC) == []
    assert ClubTournamentRepoList(ACC) == []


def ClubTournamentRepoList(account_id):
    from repositories.club_tournament_repo_ddb import ClubTournamentRepo
    return ClubTournamentRepo().list_by_account(account_id)


def test_write_checks_report_a_failure(api, monkeypatch):
    client, svc = api
    monkeypatch.setenv("EVENT_WRITES", "frozen")
    assert verify.write_checks(client, WS, ME, insights=False) == ["create event"]


def test_snapshot_reads_every_screen_and_the_events(api):
    client, svc = api
    svc.create({"workspace_id": WS, "title": "x", "start_at": "2026-12-01T15:00:00+00:00"}, ACC, notify=False)
    reads = verify.snapshot(client, [WS], month="2026-12", events=True)
    for key in ("competitions:ws1", "events:ws1"):
        assert key in reads, key
    # R4: the legacy routes are gone, so their reads are no longer taken.
    assert not any(k.startswith(("calendar:", "tours:", "matches:")) for k in reads)
    assert reads["competitions:ws1"]["status"] == 200 and len(reads["events:ws1"]["body"]) == 1
    assert any(k.startswith("event:") for k in reads)


GEN = "Entrenamiento Miércoles 26 de Noviembre de 2025 - 11:00 AM"


def test_compare_accepts_exactly_the_d14_d15_changes():
    before = {"cal": {"status": 200, "body": [
        {"id": "c4", "title": "Entreno de porteros", "description": None, "category": "training",
         "start": 1764172800000, "tourId": "t4", "allDay": False},
        {"id": "c5", "title": "Cuota", "description": "x", "category": "money", "start": 1764172800000,
         "tourId": None, "allDay": False},
        {"id": "c6", "title": "vs Rojos", "description": None, "category": "match", "start": 1764172800000,
         "tourId": "t6", "allDay": False}]},
        "tours": {"status": 200, "body": [
            {"id": "t4", "name": GEN, "eventType": "training", "available": {"startDate": 1764172800000}},
            {"id": "t7", "name": "Cuota", "eventType": "money", "available": {"startDate": 1764172800000}}]}}
    after = {"cal": {"status": 200, "body": [
        {"id": "c4", "title": GEN, "description": "Entreno de porteros", "category": "training",
         "start": "2025-11-26T16:00:00+00:00", "tourId": "t4", "allDay": False},
        {"id": "c5", "title": "Cuota", "description": "x", "category": "other", "start": "2025-11-26T16:00:00+00:00",
         "tourId": None, "allDay": False},
        {"id": "c6", "title": "vs Rojos", "description": None, "category": "match",
         "start": "2025-11-26T16:00:00+00:00", "tourId": "t6", "allDay": False}]},
        "tours": {"status": 200, "body": [
            {"id": "t4", "name": GEN, "eventType": "training", "available": {"startDate": "2025-11-26T16:00:00+00:00"}},
            {"id": "t7", "name": "Cuota", "eventType": "other", "available": {"startDate": "2025-11-26T16:00:00+00:00"}}]}}
    assert verify.compare(before, after) == []
    after["cal"]["body"][0]["title"] = "Entreno"  # a training title that is not the generated one
    after["cal"]["body"][2]["title"] = "vs Azules"  # a match title change is still a difference
    after["tours"]["body"][0]["name"] = "Entrenamiento"
    after["cal"]["body"][1]["description"] = "y"
    # (the moved description is accepted only together with a generated title)
    assert verify.compare(before, after) == ["cal: [0]/description", "cal: [0]/title", "cal: [1]/description",
                                             "cal: [2]/title", "tours: [0]/name"]


def test_a_friendly_rendered_as_a_match_is_no_difference():
    before = {"k": {"status": 200, "body": [{"id": "c1", "category": "match", "tourId": "c1", "title": "x"}]}}
    after = {"k": {"status": 200, "body": [{"id": "c1", "category": "friendly", "tourId": "c1", "title": "x"}]}}
    assert verify.compare(before, after) == []


def _jwt(claims: dict) -> str:
    payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return f"h.{payload}.s"


def test_token_expired_reads_the_exp_claim_and_fails_closed():
    assert verify.token_expired(_jwt({"exp": 100}), now=200) is True
    assert verify.token_expired(_jwt({"exp": 300}), now=200) is False
    assert verify.token_expired(_jwt({"sub": "u"}), now=200) is True  # no exp
    assert verify.token_expired("not-a-jwt") is True


def test_main_refuses_an_expired_token_and_strips_a_bearer_prefix(monkeypatch, capsys):
    argv = ["verify", "--base-url", "http://x", "--account", "a", "--snapshot", "/tmp/never-written.json"]
    monkeypatch.setattr("sys.argv", argv)
    monkeypatch.setenv("SM_ID_TOKEN", "Bearer " + _jwt({"exp": 1}))
    with pytest.raises(SystemExit) as exit_info:
        verify.main()
    assert exit_info.value.code == 2
    assert "expired" in capsys.readouterr().out


def test_a_failed_competition_list_is_a_failure_not_a_crash():
    class Api:
        account_id = "a"

        def call(self, method, path, params=None):
            if path == "/club-tournaments":
                return 403, {"detail": "no"}
            return 200, []

    reads = verify.snapshot(Api(), ["ws"], month="2026-11")
    assert reads["competitions:ws"]["status"] == 403
    assert "competitions:ws" in verify.non_ok_reads(reads)
    assert not any(key.startswith("matches:") for key in reads)
