import pytest

import di
import repositories.participation_repo_ddb as repo_module
from services.participation_sync import ParticipationSync


class StubRepo:
    pass


def test_no_mirror_when_the_table_is_unset(monkeypatch):
    monkeypatch.delenv("PARTICIPATION_TABLE_NAME", raising=False)
    assert di.get_participation_sync() is None


def test_no_mirror_when_the_table_is_empty(monkeypatch):
    monkeypatch.setenv("PARTICIPATION_TABLE_NAME", "")
    assert di.get_participation_sync() is None


def test_mirror_when_the_table_is_set(monkeypatch):
    monkeypatch.setenv("PARTICIPATION_TABLE_NAME", "dummy-participation")
    monkeypatch.setattr(repo_module, "ParticipationRepo", StubRepo)
    assert isinstance(di.get_participation_sync(), ParticipationSync)


def test_no_mirror_and_no_raise_when_building_the_repo_fails(monkeypatch):
    def boom():
        raise RuntimeError("cannot build repo")

    monkeypatch.setenv("PARTICIPATION_TABLE_NAME", "dummy-participation")
    monkeypatch.setattr(repo_module, "ParticipationRepo", boom)
    assert di.get_participation_sync() is None
