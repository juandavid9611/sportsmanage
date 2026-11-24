import pytest

from repositories.club_tournament_repo_ddb import ClubTournamentRepo
from services.competition_service import CompetitionService


@pytest.fixture
def svc(finance_db):
    repo = ClubTournamentRepo()
    for item in (
        {"id": "ct1", "account_id": "acc1", "workspace_id": "ws1", "name": "Liga", "created_at": "2026-01-01"},
        {"id": "ct2", "account_id": "acc1", "workspace_id": "ws2", "name": "Copa", "created_at": "2026-02-01"},
        {"id": "ct9", "account_id": "other", "workspace_id": "ws9", "name": "Ajena", "created_at": "2026-03-01"},
    ):
        repo.put(item)
    return CompetitionService(repo)


def test_get_is_account_wide_and_tenant_checked(svc):
    assert svc.get("ct2", "acc1")["name"] == "Copa"
    assert svc.get("ct9", "acc1") is None
    assert svc.get("", "acc1") is None


def test_list_is_every_workspace_newest_first_and_can_narrow(svc):
    assert [c["id"] for c in svc.list("acc1")] == ["ct2", "ct1"]
    assert [c["id"] for c in svc.list("acc1", workspace_id="ws1")] == ["ct1"]


def test_resolve_subject_only_resolves_competitions_of_the_account(svc):
    assert svc.resolve_subject("competition#ct1", "acc1")["subject"] == "competition#ct1"
    assert svc.resolve_subject("competition#ct9", "acc1") is None
    assert svc.resolve_subject("event#ct1", "acc1") is None
    assert svc.resolve_subject("garbage", "acc1") is None
