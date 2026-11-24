import pytest

import di
import repositories.event_repo_ddb as event_module
import repositories.participation_repo_ddb as repo_module
from services.lineup_sync import LineupSync


class Stub:
    pass


@pytest.fixture
def tables(monkeypatch):
    monkeypatch.setenv("PARTICIPATION_TABLE_NAME", "dummy-participation")
    monkeypatch.setenv("EVENT_TABLE_NAME", "dummy-event")
    monkeypatch.setattr(repo_module, "ParticipationRepo", Stub)
    monkeypatch.setattr(event_module, "EventSources", Stub)
    monkeypatch.setattr(di, "ClubRosterRepo", Stub)


def test_off_by_default_even_with_both_tables(monkeypatch, tables):
    monkeypatch.delenv("LINEUP_MIRROR", raising=False)
    assert di.get_lineup_sync() is None


@pytest.mark.parametrize("raw", ["off", "shadow", "1", ""])
def test_off_unless_exactly_on(monkeypatch, tables, raw):
    monkeypatch.setenv("LINEUP_MIRROR", raw)
    assert di.get_lineup_sync() is None


def test_on_needs_both_tables(monkeypatch, tables):
    monkeypatch.setenv("LINEUP_MIRROR", "on")
    assert isinstance(di.get_lineup_sync(), LineupSync)
    monkeypatch.delenv("EVENT_TABLE_NAME")
    assert di.get_lineup_sync() is None
    monkeypatch.setenv("EVENT_TABLE_NAME", "dummy-event")
    monkeypatch.delenv("PARTICIPATION_TABLE_NAME")
    assert di.get_lineup_sync() is None


def test_a_build_failure_disables_the_mirror_without_raising(monkeypatch, tables):
    def boom():
        raise RuntimeError("cannot build")

    monkeypatch.setenv("LINEUP_MIRROR", "on")
    monkeypatch.setattr(repo_module, "ParticipationRepo", boom)
    assert di.get_lineup_sync() is None


def test_with_the_switch_off_the_services_get_no_lineup_mirror(monkeypatch):
    monkeypatch.delenv("LINEUP_MIRROR", raising=False)
    monkeypatch.setenv("EVENT_TABLE_NAME", "dummy-event")
    monkeypatch.setattr(event_module, "EventRepo", Stub)
    monkeypatch.setattr(event_module, "EventSources", Stub)
    assert di.get_event_sync()._lineup_sync is None
