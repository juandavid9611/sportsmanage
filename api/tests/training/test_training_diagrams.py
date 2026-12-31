"""Diagrams of a session in their own table: stored with it, old embedded ones still readable (moto)."""
import json
import random

import pytest

from api.schemas.training_sessions import SessionIn
from repositories.ddb_session import training_diagram_table, training_session_table
from repositories.microcycle_repo_ddb import MicrocycleRepo
from repositories.training_diagram_repo_ddb import DiagramTooLarge, TrainingDiagramRepo, diagram_row
from repositories.training_session_repo_ddb import StatusConflict, TrainingSessionRepo
from services.training_session_service import MAX_DIAGRAMS_BYTES, TrainingSessionService

BOARD = {"schemaVersion": 1, "pitchMode": "half", "tokens": [{"id": "t", "x": 12.35, "y": 7, "nuevo": True}]}


@pytest.fixture
def svc(finance_db):
    return TrainingSessionService(TrainingSessionRepo(), TrainingDiagramRepo(), MicrocycleRepo())


def body(*exercises):
    return SessionIn(title="T", date="2027-01-12", exercises=[{"name": "E", **e} for e in exercises])


def create(svc, *exercises):
    return svc.create_session("ws", body(*exercises), "u", "acc")


def update(svc, sid, *exercises):
    return svc.update_session(sid, "ws", "acc", body(*exercises), "u")


def rows():
    return {r["id"]: r for r in training_diagram_table().scan()["Items"]}


def test_diagrams_live_outside_the_session_and_come_back_equal(svc):
    s = create(svc, {"id": "a", "diagram": BOARD}, {"id": "b"})
    raw = training_session_table().get_item(Key={"id": s["id"]})["Item"]
    assert all("diagram" not in e for e in raw["exercises"])
    assert set(rows()) == {f"{s['id']}#a"}
    read = svc.get_session(s["id"], "ws", "acc")["exercises"]
    assert [e["diagram"] for e in read] == [BOARD, None]
    assert [e["hasDiagram"] for e in read] == [True, False]
    assert s["exercises"] == read


def test_a_session_far_over_the_old_limit_is_stored(svc):
    random.seed(1)
    big = {"frames": [{"drawings": [{"points": [{"x": round(random.random() * 100, 2), "y": 1.5}] * 900}]}
                      for _ in range(20)]}
    assert len(json.dumps(big)) > 400_000
    s = create(svc, {"id": "a", "diagram": big})
    assert svc.get_session(s["id"], "ws", "acc")["exercises"][0]["diagram"] == big


def test_too_large_is_a_value_error_and_nothing_is_stored(svc):
    noise = random.Random(2).randbytes(400_000).hex()
    with pytest.raises(DiagramTooLarge):
        create(svc, {"id": "a", "diagram": {"x": noise}})
    with pytest.raises(ValueError):
        create(svc, {"id": "a", "diagram": {"x": "y" * MAX_DIAGRAMS_BYTES}})
    assert rows() == {} and training_session_table().scan()["Items"] == []


def test_saving_writes_only_what_changed_and_drops_removed_exercises(svc, monkeypatch):
    s = create(svc, {"id": "a", "diagram": BOARD}, {"id": "b", "diagram": BOARD}, {"id": "c", "diagram": BOARD})
    written = []
    monkeypatch.setattr("services.training_session_service.diagram_row",
                        lambda *a: written.append(a[1]) or diagram_row(*a))
    other = {**BOARD, "pitchMode": "full"}
    saved = update(svc, s["id"], {"id": "a", "diagram": BOARD}, {"id": "b", "diagram": other}, {"id": "c"})
    assert written == ["b"]
    assert [e["diagram"] for e in saved["exercises"]] == [BOARD, other, None]
    assert set(rows()) == {f"{s['id']}#a", f"{s['id']}#b"}


def test_repeated_exercise_ids_do_not_share_a_diagram(svc):
    other = {**BOARD, "pitchMode": "full"}
    exercises = create(svc, {"id": "a", "diagram": BOARD}, {"id": "a", "diagram": other})["exercises"]
    assert exercises[0]["id"] != exercises[1]["id"]
    assert [e["diagram"] for e in exercises] == [BOARD, other]


def test_an_old_session_with_embedded_diagrams_reads_equal_and_moves_out_when_saved(svc):
    s = create(svc, {"id": "a"})
    old = {"id": "a", "name": "Viejo", "duration_minutes": 10, "instructions": "", "diagram": {"pitchMode": "half",
           "tokens": [{"id": "t", "x": 5, "y": 7}]}}
    training_session_table().update_item(
        Key={"id": s["id"]}, UpdateExpression="SET exercises = :e", ExpressionAttributeValues={":e": [old]})
    assert svc.get_session(s["id"], "ws", "acc")["exercises"][0]["diagram"] == old["diagram"]
    assert svc.list_sessions("ws", "acc")[0]["exercises"][0]["diagram"] == old["diagram"]
    assert rows() == {}
    saved = update(svc, s["id"], {"id": "a", "diagram": old["diagram"]})
    assert saved["exercises"][0]["diagram"] == old["diagram"] and set(rows()) == {f"{s['id']}#a"}


def test_deleting_a_session_deletes_its_diagrams_only(svc):
    s, kept = create(svc, {"id": "a", "diagram": BOARD}), create(svc, {"id": "a", "diagram": BOARD})
    svc.delete_session(s["id"], "ws", "acc", "u")
    assert set(rows()) == {f"{kept['id']}#a"}


def test_a_save_that_lost_the_race_changes_neither_the_session_nor_the_diagrams(svc, monkeypatch):
    s = create(svc, {"id": "a", "diagram": BOARD})
    first, second = {**BOARD, "pitchMode": "full"}, {**BOARD, "pitchMode": "third"}
    stale = svc.repo.get(s["id"], "acc")
    update(svc, s["id"], {"id": "a", "diagram": first})
    with monkeypatch.context() as m:
        m.setattr(svc.repo, "get", lambda *a: stale)
        with pytest.raises(StatusConflict):
            update(svc, s["id"], {"id": "a", "diagram": second})
    assert TrainingDiagramRepo().get_for_session(s["id"], ["a"], "acc") == {"a": first}


def test_another_account_never_reads_a_diagram(svc):
    s = create(svc, {"id": "a", "diagram": BOARD})
    assert TrainingDiagramRepo().get_for_session(s["id"], ["a"], "other") == {}
