"""The participation fold scripts on moto (no AWS): environment and PITR guards, the export and the dry run
(plan participation-fold-in, P0.3 and P0.4)."""
import gzip
import hashlib
import json
import os
import stat
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from migrations.participation_fold import common, export_tables
from tests.finance.conftest import finance_db  # noqa: F401

STAMP = datetime(2026, 12, 1, tzinfo=timezone.utc)


def enable_pitr(resource, labels=tuple(common.TABLES)):
    for label in labels:
        resource.meta.client.update_continuous_backups(
            TableName=f"test-{label}", PointInTimeRecoverySpecification={"PointInTimeRecoveryEnabled": True})


def snapshot(resource):
    """Every item of the four tables (to prove a script wrote nothing)."""
    return {label: sorted(resource.Table(f"test-{label}").scan()["Items"], key=lambda i: i["id"])
            for label in common.TABLES}


@pytest.fixture
def db(finance_db):  # noqa: F811
    enable_pitr(finance_db)
    t = finance_db.Table
    t("test-ClubTournament").put_item(Item={"id": "ct1", "account_id": "acc1", "workspace_id": "ws1",
                                            "name": "Liga Bogotá"})
    t("test-ClubRosterEntry").put_item(Item={"id": "r1", "account_id": "acc1", "tournament_id": "ct1",
                                             "user_id": "u1"})
    t("test-ClubEvent").put_item(Item={"id": "e1", "account_id": "acc1", "workspace_id": "ws1", "title": "Práctica",
                                       "start_at": "2026-11-20T01:00:00+00:00", "has_details": True,
                                       "participants": {"u1": "Ana Pérez"}})
    t("test-Participation").put_item(Item={"id": "gone#u1", "account_id": "acc1", "event_id": "gone",
                                           "user_id": "u1", "goals": Decimal(1)})
    return finance_db


# ── export ──

def test_export_refuses_a_mismatched_environment(db, tmp_path, capsys):
    assert export_tables.run("dev", str(tmp_path)) == common.EXIT_ENV  # prod-like names with --env dev
    assert list(tmp_path.iterdir()) == []


def test_export_refuses_without_pitr_before_reading(finance_db, tmp_path):  # noqa: F811
    enable_pitr(finance_db, [label for label in common.TABLES if label != "Participation"])
    assert export_tables.run("prod", str(tmp_path)) == common.EXIT_PITR
    assert list(tmp_path.iterdir()) == []


def test_export_backs_up_and_writes_private_files_with_a_manifest(db, tmp_path, capsys):
    before = snapshot(db)
    assert export_tables.run("prod", str(tmp_path), now=STAMP) == common.EXIT_OK
    folder = tmp_path / "prod-20261201T000000Z"
    assert stat.S_IMODE(os.stat(folder).st_mode) == 0o700
    manifest = json.loads((folder / "manifest.json").read_text())
    assert set(manifest["tables"]) == set(common.TABLES)
    events = manifest["tables"]["ClubEvent"]
    assert events["items"] == 1 and events["backup_arn"] and events["table_name"] == "test-ClubEvent"
    assert hashlib.sha256((folder / "ClubEvent.jsonl.gz").read_bytes()).hexdigest() == events["sha256"]
    line = json.loads(gzip.open(folder / "ClubEvent.jsonl.gz", "rt").read().splitlines()[0])
    assert line["participants"] == {"M": {"u1": {"S": "Ana Pérez"}}}  # DynamoDB JSON
    for path in folder.iterdir():
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600, path.name
    backups = db.meta.client.list_backups(TableName="test-Participation")["BackupSummaries"]
    assert [b["BackupName"] for b in backups] == ["pre-participation-fold-Participation-20261201T000000Z"]
    assert snapshot(db) == before  # read-only
    assert "Ana" not in capsys.readouterr().out
