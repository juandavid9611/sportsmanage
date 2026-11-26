"""DI of the per-person facts (plan participation-fold-in P1.5): one ParticipationService feeds the event service and
every reader (users analytics, votation preview, public overview); none without the Participation table. The old
mirrors and the read switch are gone."""
import di
import repositories.participation_repo_ddb as repo_module
from services.participation_service import ParticipationService


class StubRepo:
    pass


def test_no_participation_service_without_the_table(monkeypatch):
    monkeypatch.delenv("PARTICIPATION_TABLE_NAME", raising=False)
    assert di.get_participation_service() is None
    monkeypatch.setenv("PARTICIPATION_TABLE_NAME", "")
    assert di.get_participation_service() is None


def test_the_service_when_the_table_is_set(monkeypatch):
    monkeypatch.setenv("PARTICIPATION_TABLE_NAME", "dummy-participation")
    monkeypatch.setattr(repo_module, "ParticipationRepo", StubRepo)
    monkeypatch.setattr(di, "ClubRosterRepo", lambda: None)
    svc = di.get_participation_service()
    assert isinstance(svc, ParticipationService) and isinstance(svc.repo, StubRepo)


def test_the_readers_get_the_participation_service(monkeypatch):
    monkeypatch.setenv("PARTICIPATION_TABLE_NAME", "dummy-participation")
    monkeypatch.setattr(repo_module, "ParticipationRepo", StubRepo)
    for name in ("UserRepo", "S3Adapter", "VotationRepo", "AccountRepo", "MembershipRepo", "WorkspaceRepo",
                 "TournamentRepo", "ClubRosterRepo"):
        monkeypatch.setattr(di, name, lambda: None)
    for name in ("get_cognito_wrapper", "get_event_repo", "get_membership_service", "get_notification_orchestator",
                 "get_tournament_service"):
        monkeypatch.setattr(di, name, lambda: None)
    monkeypatch.setattr(di, "_public_club_service", None)
    assert isinstance(di.get_user_service()._participations, ParticipationService)
    assert isinstance(di.get_votation_service()._participations, ParticipationService)
    assert isinstance(di.get_public_club_service()._participations, ParticipationService)
    monkeypatch.setattr(di, "_public_club_service", None)


def test_the_retired_switches_are_gone():
    for name in ("get_participation_reads", "_reset_participation_reads_for_tests", "get_participation_sync",
                 "get_event_lineup_sync"):
        assert not hasattr(di, name), name
