"""verify_fold.py (plan participation-fold-in, P1.7): the compare ignores exactly the documented differences, the
participations agree with the old-wire maps, the write checks pass on the real routes on moto and clean up, the
token is never printed and an expired one is refused."""
import base64
import copy
import json
from unittest import mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from migrations.participation_fold import verify_fold as verify
from tests.finance.conftest import finance_db  # noqa: F401

ACC, WS, ME = "acc1", "ws1", "u-admin"


def entry(uid, name, **fields):
    return {"id": uid, "name": name, "avatarUrl": "https://dead/presigned", "guests": 1, "approved": True,
            "late": False, "yellowCard": False, "redCard": False, "mvp": False, "goals": 0, "assists": 0, **fields}


def lineup_entry(rid, **fields):
    return {"roster_entry_id": rid, "called_up": True, "status": "titular", "minutes": 90, **fields}


BEFORE_MATCH = {
    "id": "e1", "title": "Vs Rojos", "updated_at": "t0",
    "participants": {"u1": "Ana", "u2": "Beto B."},
    "bookers": {"u1": entry("u1", "Ana", goals=2), "u2": {"id": "u2", "name": "Beto", "approved": True},
                "u4": "garbage"},
    "lineup": {"saved_at": "s", "entries": [lineup_entry("r2", mvp=True), lineup_entry("r1", goals=3),
                                            lineup_entry("rx")]},
}
AFTER_MATCH = {
    "id": "e1", "title": "Vs Rojos", "updated_at": "t0", "lineup_saved_at": "s",
    "participants": {"u1": "Ana", "u2": "Beto"},
    "bookers": {"u1": {**entry("u1", "Ana", goals=2), "avatarUrl": None},
                "u2": {**entry("u2", "Beto"), "avatarUrl": None}},
    "lineup": {"saved_at": "s", "entries": [
        {**lineup_entry("r1", goals=2), "assists": 0, "mvp": False, "late": False, "yellow_card": False,
         "red_card": False},
        {**lineup_entry("r2", status="suplente"), "goals": 0, "assists": 0, "mvp": False, "late": False,
         "yellow_card": False, "red_card": False}]},
}
AFTER_MATCH["lineup"]["entries"][1]["status"] = "titular"
PLAN = {"targets": [{"id": "e1#u1", "event_id": "e1", "user_id": "u1", "roster_entry_id": "r1"},
                    {"id": "e1#u2", "event_id": "e1", "user_id": "u2", "roster_entry_id": "r2"}],
        "decisions": {"e1#u1": "booker", "e1#u2": "booker"},
        "notes": {"name_mismatch": ["e1#u2"], "non_dict_booker": ["e1#u4"], "orphan_lineup_entry": ["e1#rx"]}}


def reads(match, extra=None):
    out = {"events:ws1": {"status": 200, "body": [copy.deepcopy(match)]},
           "event:e1": {"status": 200, "body": copy.deepcopy(match)},
           "analytics:ws1:/top_goals_and_assists": {"status": 200, "body": [{"user": "u1", "goals": 2}]},
           "public_overview": {"status": 200, "body": {"matches": 0}}}
    out.update(extra or {})
    return out


def test_compare_ignores_exactly_the_dry_run_differences_and_the_p1_keys():
    before, after = reads(BEFORE_MATCH), reads(AFTER_MATCH)
    assert verify.compare(before, after, verify.DryRun(PLAN)) == []
    problems = verify.compare(before, after)  # without the dry run's lists, every difference shows
    assert "events:ws1: [0]/bookers/u4 (only in before)" in problems
    assert any("/participants/u2" in p for p in problems) and any("lineup" in p for p in problems)


def test_compare_still_reports_any_other_difference_without_values():
    after = reads(AFTER_MATCH)
    after["event:e1"]["body"]["bookers"]["u1"]["goals"] = 5
    after["event:e1"]["body"]["title"] = "secret title"
    after["analytics:ws1:/top_goals_and_assists"]["body"][0]["goals"] = 7
    after["public_overview"]["body"]["matches"] = 3
    problems = verify.compare(reads(BEFORE_MATCH), after, verify.DryRun(PLAN))
    assert problems == ["analytics:ws1:/top_goals_and_assists: [0]/goals", "event:e1: /bookers/u1/goals",
                        "event:e1: /title", "public_overview: /matches"]
    assert "secret" not in " ".join(problems)
    assert "public_overview: /matches" not in verify.compare(reads(BEFORE_MATCH), after, verify.DryRun(PLAN),
                                                             accept_public_overview=True)


def test_the_attendance_entry_id_is_compared():
    after = reads(AFTER_MATCH)
    after["event:e1"]["body"]["bookers"]["u1"]["id"] = "someone-else"
    assert verify.compare(reads(BEFORE_MATCH), after, verify.DryRun(PLAN)) == ["event:e1: /bookers/u1/id"]


def test_a_lineup_decision_moves_the_lineup_value_into_the_attendance_entry():
    plan = {**PLAN, "decisions": {"e1#u1": {"goals": "lineup"}, "e1#u2": "booker"}}
    after = reads(AFTER_MATCH)
    for body in (after["event:e1"]["body"], after["events:ws1"]["body"][0]):
        body["bookers"]["u1"]["goals"] = 3
        body["lineup"]["entries"][0]["goals"] = 3
    assert verify.compare(reads(BEFORE_MATCH), after, verify.DryRun(plan)) == []


def test_the_participations_must_agree_with_the_old_wire_maps():
    items = [{"person_id": "u1", "rsvp": "yes", "attended": True, "roster_entry_id": "r1"},
             {"person_id": "u2", "rsvp": "yes", "attended": True, "roster_entry_id": "r2"}]
    after = reads(AFTER_MATCH, {"participations:e1": {"status": 200, "body": {"items": items}}})
    before = reads(BEFORE_MATCH, {"participations:e1": {"status": 404, "body": None}})
    assert verify.compare(before, after, verify.DryRun(PLAN)) == []
    items[1]["rsvp"] = "no"
    assert verify.compare(before, after, verify.DryRun(PLAN)) == [
        "participations:e1: participants disagrees with GET /events/e1"]


def test_a_status_change_is_reported_and_failed_event_reads_are_failures():
    before = reads(BEFORE_MATCH)
    after = reads(AFTER_MATCH, {"event:e1": {"status": 500, "body": None}})
    assert "event:e1: status 200 != 500" in verify.compare(before, after, verify.DryRun(PLAN))
    assert verify.failed_reads(after) == ["event:e1"]
    assert verify.status_counts(after) == {200: 3, 500: 1}
    after["analytics:ws1:/top_goals_and_assists"]["status"] = 503
    after["public_overview"]["status"] = 404
    after["participations:e1"] = {"status": 404, "body": None}
    assert verify.failed_reads(after) == ["analytics:ws1:/top_goals_and_assists", "event:e1"]


def test_a_read_taken_on_one_side_only_is_a_difference():
    before, after = reads(BEFORE_MATCH), reads(AFTER_MATCH)
    before["votation_preview:ws1:2026-11"] = {"status": 200, "body": []}
    after["votation_preview:ws1:2026-12"] = {"status": 200, "body": []}
    assert verify.compare(before, after, verify.DryRun(PLAN)) == [
        "votation_preview:ws1:2026-11: read only before", "votation_preview:ws1:2026-12: read only after"]


def _jwt(claims: dict) -> str:
    payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return f"h.{payload}.s"


def test_token_rules():
    assert verify.token_expired(_jwt({"exp": 100}), now=200) is True
    assert verify.token_expired(_jwt({"exp": 300}), now=200) is False
    assert verify.token_expired(_jwt({"sub": "u"}), now=200) is True
    assert verify.token_expired("not-a-jwt") is True
    assert verify.clean_token("  Bearer abc ") == "abc" and verify.token_subject(_jwt({"sub": "u9"})) == "u9"


def test_main_refuses_an_expired_token_without_printing_it(monkeypatch, capsys, tmp_path):
    token = _jwt({"exp": 1, "sub": "secret-sub"})
    target = tmp_path / "never.json"
    monkeypatch.setattr("sys.argv", ["verify", "--base-url", "http://x", "--account", "a", "--snapshot",
                                     str(target)])
    monkeypatch.setenv("SM_ID_TOKEN", "Bearer " + token)
    with pytest.raises(SystemExit) as exit_info:
        verify.main()
    out = capsys.readouterr().out
    assert exit_info.value.code == 2 and "expired" in out and token not in out and not target.exists()


def test_main_refuses_write_checks_on_prod_without_the_owner_ok(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["verify", "--base-url", "http://x", "--account", "a", "--write-checks",
                                     "--env", "prod", "--workspace", "ws"])
    monkeypatch.setenv("SM_ID_TOKEN", _jwt({"exp": 9999999999, "sub": "u"}))
    with pytest.raises(SystemExit) as exit_info:
        verify.main()
    assert exit_info.value.code == 2 and "owner" in capsys.readouterr().out


@pytest.fixture
def api(finance_db, monkeypatch):  # noqa: F811
    monkeypatch.setenv("ENV", "dev")
    monkeypatch.delenv("EVENT_WRITES", raising=False)
    with mock.patch("requests.get") as fake_get:
        fake_get.return_value.json.return_value = {"keys": []}
        import auth
        import di
        from api import club_tournaments, events
    from repositories.club_roster_repo_ddb import ClubRosterRepo
    from repositories.club_tournament_repo_ddb import ClubTournamentRepo
    from repositories.event_repo_ddb import EventRepo
    from repositories.participation_repo_ddb import ParticipationRepo
    from repositories.s3_adapter import S3Adapter
    from services.club_tournament_service import ClubTournamentService
    from services.event_service import EventService
    from services.event_writes import EventWrites
    from services.participation_service import ParticipationService
    people = ParticipationService(ParticipationRepo(), roster=ClubRosterRepo(), writes=EventWrites())
    svc = EventService(EventRepo(), writes=EventWrites(), s3=S3Adapter(), competitions=ClubTournamentRepo(),
                       roster=ClubRosterRepo(), participations=people)
    app = FastAPI()
    for router in (events.router, club_tournaments.router):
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
    return verify.Api("", ACC, "secret-token", session=TestClient(app)), finance_db


def test_write_checks_pass_on_the_real_routes_and_leave_no_row(api, capsys):
    client, db = api
    assert verify.write_checks(client, WS, ME) == []
    out = capsys.readouterr().out
    assert "FAIL" not in out and "secret-token" not in out
    assert db.Table("test-Participation").scan()["Items"] == []
    assert db.Table("test-ClubEvent").scan()["Items"] == []
    assert db.Table("test-ClubRosterEntry").scan()["Items"] == []


def test_write_checks_report_a_failure_when_frozen(api, monkeypatch):
    client, _ = api
    monkeypatch.setenv("EVENT_WRITES", "frozen")
    assert verify.write_checks(client, WS, ME) == ["create event"]


def test_snapshot_reads_both_months_and_the_participations(api):
    client, _ = api
    status, event = client.call("POST", "/events", {"workspace_id": WS}, {"title": "x", "category": "training",
                                                                          "start_at": "2026-12-01T15:00:00+00:00"})
    assert status == 200
    taken = verify.snapshot(client, [WS], month="2026-01")
    for key in ("votation_preview:ws1:2026-01", "votation_preview:ws1:2025-12", "events:ws1",
                f"event:{event['id']}", f"participations:{event['id']}"):
        assert key in taken, key
    assert taken["events:ws1"]["status"] == 200 and taken[f"participations:{event['id']}"]["status"] == 200
    assert "participations" in taken["events:ws1"]["body"][0]  # since P2 every view carries the people
    assert "bookers" not in taken["events:ws1"]["body"][0]  # and the old-wire maps are gone


def test_an_attendance_id_the_dry_run_listed_is_not_compared():
    before = reads(BEFORE_MATCH)
    for body in (before["event:e1"]["body"], before["events:ws1"]["body"][0]):
        body["bookers"]["u1"]["id"] = "Ana"
    plan = {**PLAN, "notes": {**PLAN["notes"], "attendance_id_mismatch": ["e1#u1"]}}
    assert verify.compare(before, reads(AFTER_MATCH), verify.DryRun(plan)) == []
    assert "event:e1: /bookers/u1/id" in verify.compare(before, reads(AFTER_MATCH), verify.DryRun(PLAN))


def test_compare_refuses_a_snapshot_of_another_month(monkeypatch, capsys, tmp_path):
    saved = tmp_path / "before.json"
    saved.write_text(json.dumps({**reads(BEFORE_MATCH), "_meta": {"month": "2026-11"}}))
    monkeypatch.setattr("sys.argv", ["verify", "--base-url", "http://x", "--account", "a", "--compare", str(saved),
                                     "--month", "2026-12"])
    monkeypatch.setenv("SM_ID_TOKEN", _jwt({"exp": 9999999999, "sub": "u"}))
    monkeypatch.setattr(verify, "snapshot", lambda *a, **k: pytest.fail("must refuse before reading"))
    with pytest.raises(SystemExit) as exit_info:
        verify.main()
    assert exit_info.value.code == 2 and "same --month" in capsys.readouterr().out
    assert verify.compare({**reads(BEFORE_MATCH), "_meta": {"month": "2026-11"}}, reads(AFTER_MATCH),
                          verify.DryRun(PLAN)) == []  # the meta key is not a read


P2_MATCH = {"id": "e1", "title": "Vs Rojos", "updated_at": "t0", "lineup_saved_at": "s",
            "participations": [{"person_id": "u1", "rsvp": "yes"}], "participation_summary": {"going": 1}}


def test_new_wire_reads_finds_the_p2_views_only():
    assert verify.new_wire_reads(reads(P2_MATCH)) == ["event:e1", "events:ws1"]
    assert verify.new_wire_reads(reads(AFTER_MATCH)) == []  # P1: the maps are there
    assert verify.new_wire_reads(reads({**AFTER_MATCH, "participations": []})) == []  # P1 item: both
    assert verify.new_wire_reads(reads(BEFORE_MATCH)) == []  # pre-P1


def _compare_argv(monkeypatch, saved):
    monkeypatch.setattr("sys.argv", ["verify", "--base-url", "http://x", "--account", "a", "--compare", str(saved),
                                     "--month", "2026-11"])
    monkeypatch.setenv("SM_ID_TOKEN", _jwt({"exp": 9999999999, "sub": "u"}))


def test_compare_refuses_a_snapshot_of_a_p2_api(monkeypatch, capsys, tmp_path):
    saved = tmp_path / "before.json"
    saved.write_text(json.dumps({**reads(P2_MATCH), "_meta": {"month": "2026-11"}}))
    _compare_argv(monkeypatch, saved)
    monkeypatch.setattr(verify, "snapshot", lambda *a, **k: pytest.fail("must refuse before reading"))
    with pytest.raises(SystemExit) as exit_info:
        verify.main()
    assert exit_info.value.code == 2 and "P2 API" in capsys.readouterr().out


def test_compare_refuses_a_live_p2_api(monkeypatch, capsys, tmp_path):
    saved = tmp_path / "before.json"
    saved.write_text(json.dumps({**reads(BEFORE_MATCH), "_meta": {"month": "2026-11"}}))
    _compare_argv(monkeypatch, saved)
    monkeypatch.setattr(verify, "snapshot", lambda *a, **k: reads(P2_MATCH))
    monkeypatch.setattr(verify, "compare", lambda *a, **k: pytest.fail("must refuse before comparing"))
    with pytest.raises(SystemExit) as exit_info:
        verify.main()
    assert exit_info.value.code == 2 and "P2 wire" in capsys.readouterr().out
