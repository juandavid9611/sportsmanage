"""migrations/load_reserved_jersey_numbers.py (moto): validation, dry run, create-only writes, idempotent rerun,
environment guards, and that a loaded reservation works in the shop."""
import importlib.util
import json
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

from core.jersey_numbers import claim_id

SCRIPT = Path(__file__).resolve().parents[2] / "migrations" / "load_reserved_jersey_numbers.py"
ACC = "vittoriacd"
ENV = {"ORDER_TABLE_NAME": "jmanage-dev-Order", "USER_TABLE_NAME": "jmanage-dev-User",
       "MEMBERSHIPS_TABLE_NAME": "jmanage-dev-Memberships", "WORKSPACE_TABLE_NAME": "jmanage-dev-Workspace"}


@pytest.fixture
def script():
    spec = importlib.util.spec_from_file_location("load_reserved_jersey_numbers", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    for key, value in ENV.items():
        monkeypatch.setenv(key, value)
    with mock_aws():
        resource = boto3.resource("dynamodb", region_name="us-west-2")
        for name in (ENV["ORDER_TABLE_NAME"], ENV["USER_TABLE_NAME"], ENV["WORKSPACE_TABLE_NAME"]):
            resource.create_table(TableName=name, BillingMode="PAY_PER_REQUEST",
                                  KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
                                  AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}])
        members = resource.create_table(
            TableName=ENV["MEMBERSHIPS_TABLE_NAME"], BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": "PK", "KeyType": "HASH"}, {"AttributeName": "SK", "KeyType": "RANGE"}],
            AttributeDefinitions=[{"AttributeName": "PK", "AttributeType": "S"},
                                  {"AttributeName": "SK", "AttributeType": "S"}])
        monkeypatch.setattr("repositories.ddb_session.dynamodb", resource)
        for ws in ("male", "master", "female"):
            resource.Table(ENV["WORKSPACE_TABLE_NAME"]).put_item(Item={"id": ws, "account_id": ACC})
        resource.Table(ENV["WORKSPACE_TABLE_NAME"]).put_item(Item={"id": "foreign", "account_id": "other"})
        for user, ws, status in (("ua", "male", "active"), ("ub", "male", "active"), ("cm", "male", "active"),
                                 ("cm", "master", "active"), ("cm2", "master", "active"),
                                 ("ud", "female", "active"), ("off", "male", "disabled")):
            resource.Table(ENV["USER_TABLE_NAME"]).put_item(Item={"id": user})
            members.put_item(Item={"PK": f"USER#{user}", "SK": f"ACCOUNT#{ACC}#WORKSPACE#{ws}",
                                   "ACCOUNT_ID": ACC, "WORKSPACE_ID": ws, "USER_ID": user, "status": status})
        yield resource


GOOD = {
    "male": [{"number": 2, "user_ids": ["ua"]}, {"number": 3, "user_ids": ["ub"]}, {"number": 9, "user_ids": ["cm"]}],
    "master": [{"number": 1, "user_ids": ["cm2"]}, {"number": 9, "user_ids": ["cm"]}],  # same person, two workspaces
    "female": [{"number": 10, "user_ids": ["ud"]}],
}


def write(tmp_path, data):
    path = tmp_path / "reserved.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def run(script, *argv):
    return script.main(["--account-id", ACC, *argv])


def claim(db, ws, number):
    return db.Table(ENV["ORDER_TABLE_NAME"]).get_item(Key={"id": claim_id(ACC, ws, number)}).get("Item")


def test_dry_run_prints_the_tables_first_and_writes_nothing(script, db, tmp_path, capsys):
    assert run(script, "--file", write(tmp_path, GOOD)) == 0
    out = capsys.readouterr().out
    assert out.index("ORDER_TABLE_NAME: jmanage-dev-Order") < out.index("[dry-run]")
    assert out.count("[dry-run] would reserve") == 6
    assert claim(db, "male", 2) is None


def test_execute_writes_reserved_claims_and_a_rerun_changes_nothing(script, db, tmp_path, capsys):
    path = write(tmp_path, GOOD)
    assert run(script, "--file", path, "--execute") == 0
    item = claim(db, "master", 9)
    assert (item["state"], item["reserved"], item["owner_user_ids"], item["number"]) == ("reserved", True, ["cm"], 9)
    assert "account_id" not in item and claim(db, "male", 9)["owner_user_id"] == "cm"
    capsys.readouterr()
    assert run(script, "--file", path, "--execute") == 0
    assert capsys.readouterr().out.count("already loaded") == 6


def test_an_existing_claim_of_another_player_is_never_overwritten(script, db, tmp_path, capsys):
    table = db.Table(ENV["ORDER_TABLE_NAME"])
    taken = {"id": claim_id(ACC, "male", 2), "claim_for": "shop-jersey", "account": ACC, "workspace": "male",
             "number": 2, "state": "taken", "owner_user_id": "ub", "owner_user_ids": ["ub"], "order_ids": {"o1"}}
    table.put_item(Item=taken)
    assert run(script, "--file", write(tmp_path, {"male": [{"number": 2, "user_ids": ["ua"]}]}), "--execute") == 1
    assert "CONFLICT" in capsys.readouterr().out
    assert claim(db, "male", 2)["owner_user_id"] == "ub"


def held(db, number, user, ws="male", orders=("o1",)):
    db.Table(ENV["ORDER_TABLE_NAME"]).put_item(Item={
        "id": claim_id(ACC, ws, number), "claim_for": "shop-jersey", "account": ACC, "workspace": ws,
        "number": number, "state": "taken", "owner_user_id": user, "owner_user_ids": [user],
        "order_ids": set(orders), "created_at": "2026-12-01T00:00:00", "updated_at": "2026-12-01T00:00:00"})


def release(db, number, order_id, ws="male"):
    """Cancel `order_id` the way OrderRepo does: the release item built from the claim as read."""
    from repositories.jersey_claims_ddb import build_release

    op = build_release(ENV["ORDER_TABLE_NAME"], claim(db, ws, number), order_id)
    db.meta.client.transact_write_items(TransactItems=[op])


def test_a_number_already_bought_by_its_reserved_player_is_upgraded(script, db, tmp_path, capsys):
    held(db, 2, "ua")
    assert run(script, "--file", write(tmp_path, {"male": [{"number": 2, "user_ids": ["ua"]}]})) == 0
    assert "would upgrade" in capsys.readouterr().out and "reserved" not in claim(db, "male", 2)  # dry run
    assert run(script, "--file", write(tmp_path, {"male": [{"number": 2, "user_ids": ["ua"]}]}), "--execute") == 0
    assert "UPGRADED" in capsys.readouterr().out
    item = claim(db, "male", 2)
    assert (item["state"], item["reserved"], item["owner_user_ids"], item["order_ids"]) == (
        "taken", True, ["ua"], {"o1"})  # state and orders kept
    release(db, 2, "o1")  # the order is cancelled: the number goes back to its owner, not free
    item = claim(db, "male", 2)
    assert (item["state"], item.get("order_ids")) == ("reserved", None)


def test_a_second_id_added_later_is_applied_and_reruns_are_idempotent(script, db, tmp_path, capsys):
    run(script, "--file", write(tmp_path, {"master": [{"number": 9, "user_ids": ["cm"]}]}), "--execute")
    held_reserved = claim(db, "master", 9)
    assert held_reserved["owner_user_ids"] == ["cm"]
    path = write(tmp_path, {"master": [{"number": 9, "user_ids": ["cm", "cm2"]}]})
    capsys.readouterr()
    assert run(script, "--file", path, "--execute") == 0
    assert "UPGRADED" in capsys.readouterr().out
    assert claim(db, "master", 9)["owner_user_ids"] == ["cm", "cm2"]
    assert run(script, "--file", path, "--execute") == 0
    assert "already loaded" in capsys.readouterr().out


def test_a_holder_missing_from_the_file_is_never_removed(script, db, tmp_path):
    held(db, 3, "ub")
    db.Table(ENV["ORDER_TABLE_NAME"]).update_item(
        Key={"id": claim_id(ACC, "male", 3)}, UpdateExpression="SET owner_user_ids = :o",
        ExpressionAttributeValues={":o": ["ub", "ua"]})
    assert run(script, "--file", write(tmp_path, {"male": [{"number": 3, "user_ids": ["ua"]}]}), "--execute") == 0
    assert claim(db, "male", 3)["owner_user_ids"] == ["ua", "ub"]


def test_an_upgrade_never_overwrites_a_claim_that_changed_meanwhile(script, db):
    from repositories.jersey_claims_ddb import build_reservation_upgrade

    held(db, 2, "ua")
    stale = claim(db, "male", 2)
    db.Table(ENV["ORDER_TABLE_NAME"]).update_item(
        Key={"id": stale["id"]}, UpdateExpression="SET updated_at = :n ADD order_ids :o",
        ExpressionAttributeValues={":n": "2026-12-02T00:00:00", ":o": {"o2"}})
    op = build_reservation_upgrade(ENV["ORDER_TABLE_NAME"], stale, ["ua"])
    with pytest.raises(Exception) as exc:
        db.Table(ENV["ORDER_TABLE_NAME"]).update_item(**{k: v for k, v in op.items() if k != "TableName"})
    assert "ConditionalCheckFailed" in str(exc.value)
    assert "reserved" not in claim(db, "male", 2)


@pytest.mark.parametrize("data, needle", [
    ({"male": [{"number": 100, "user_ids": ["ua"]}]}, "entre 0 y 99"),
    ({"male": [{"number": -1, "user_ids": ["ua"]}]}, "entre 0 y 99"),
    ({"male": [{"number": "7", "user_ids": ["ua"]}]}, "entero"),
    ({"male": [{"number": 7.0, "user_ids": ["ua"]}]}, "entero"),
    ({"male": [{"number": True, "user_ids": ["ua"]}]}, "entero"),
    ({"male": [{"number": 2, "user_ids": ["ua"]}, {"number": 2, "user_ids": ["ub"]}]}, "repeated"),
    ({"male": [{"number": 2, "user_ids": ["ua"]}, {"number": 4, "user_ids": ["ua"]}]}, "already reserves"),
    ({"male": [{"number": 2, "user_ids": []}]}, "user_ids"),
    ({"male": [{"number": 2, "user_ids": ["ua", "ua"]}]}, "user_ids"),
    ({"male": [{"number": 2, "user_ids": ["ua", "ub", "cm"]}]}, "user_ids"),
    ({"male": [{"number": 2, "user_ids": ["ghost"]}]}, "does not exist"),
    ({"male": [{"number": 2, "user_ids": ["off"]}]}, "not an active member"),
    ({"female": [{"number": 2, "user_ids": ["ua"]}]}, "not an active member"),
    ({"foreign": [{"number": 2, "user_ids": ["ua"]}]}, "not found in account"),
    ({"male": [{"number": 2, "user_ids": ["ua"], "name": "Ana"}]}, "only"),
    ([], "must be an object"),
])
def test_invalid_files_write_nothing(script, db, tmp_path, capsys, data, needle):
    assert run(script, "--file", write(tmp_path, data), "--execute") == 1
    out = capsys.readouterr().out
    assert needle in out and "nothing written" in out
    assert db.Table(ENV["ORDER_TABLE_NAME"]).scan()["Items"] == []


def test_refuses_mixed_environments_prod_without_ok_and_a_file_inside_the_repo(script, db, tmp_path, monkeypatch,
                                                                                capsys):
    path = write(tmp_path, GOOD)
    monkeypatch.setenv("USER_TABLE_NAME", "jmanage-prod-User")
    assert run(script, "--file", path) == 2
    assert "different environments" in capsys.readouterr().out
    for key, value in ENV.items():
        monkeypatch.setenv(key, value.replace("-dev-", "-prod-"))
    assert run(script, "--file", path) == 2
    assert "--i-have-owner-ok" in capsys.readouterr().out
    for key, value in ENV.items():
        monkeypatch.setenv(key, value)
    assert run(script, "--file", str(SCRIPT)) == 2  # any path inside the repo
    assert "inside the repo" in capsys.readouterr().out


def test_from_a_worktree_a_file_in_the_main_checkout_is_refused_too(script, tmp_path):
    main = tmp_path / "sportsmanage"
    (main / ".git" / "worktrees" / "jersey").mkdir(parents=True)
    worktree = main / ".claude" / "worktrees" / "jersey"
    worktree.mkdir(parents=True)
    (worktree / ".git").write_text(f"gitdir: {main / '.git' / 'worktrees' / 'jersey'}\n", encoding="utf-8")
    roots = script.protected_roots(worktree)
    assert roots == [worktree, main.resolve()]
    for inside in (main / "api" / "reserved.json", worktree / "reserved.json"):
        with pytest.raises(SystemExit):
            script.check_file_location(str(inside), roots)
    outside = tmp_path / "exports" / "reserved.json"
    assert script.check_file_location(str(outside), roots) == outside.resolve()
    assert script.protected_roots(main) == [main]  # the main checkout itself: .git is a directory


def test_prod_tables_pass_the_guard_with_the_owner_ok(script, db, tmp_path, monkeypatch, capsys):
    path = write(tmp_path, GOOD)
    for key, value in ENV.items():
        monkeypatch.setenv(key, value.replace("-dev-", "-prod-"))
    with pytest.raises(Exception):  # past the guard, the (absent) prod tables fail in moto: never real AWS
        run(script, "--file", path, "--i-have-owner-ok")
    assert "ABORT" not in capsys.readouterr().out


def test_a_loaded_reservation_is_claimable_only_by_its_owners(script, db, tmp_path):
    from repositories.jersey_claims_ddb import JerseyClaimRepo
    from core.jersey_numbers import can_claim, status_for

    run(script, "--file", write(tmp_path, GOOD), "--execute")
    stored = JerseyClaimRepo(db.Table(ENV["ORDER_TABLE_NAME"])).get_many(ACC, "master", [9, 1])
    assert can_claim(stored[9], "cm") and not can_claim(stored[9], "cm2")
    assert status_for(stored[1], "cm2") == "mine" and status_for(stored[1], "cm") == "reserved"
