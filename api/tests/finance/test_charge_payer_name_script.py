"""Payer-name backfill: which charges get the user's name instead of their email (pure `plan`), and the script
end to end on moto (`run`/`main`): dry run, execute, concurrent edits, deleted rows, failures, reruns, scope."""
import importlib
from unittest import mock

import pytest

from repositories.ddb_session import payment_request_table
from tests.finance.installments_support import ACC, get_pr, put_pr

with mock.patch("dotenv.load_dotenv"):  # never load a developer's real env file
    from migrations.backfill_charge_payer_name import needs_name, plan

USERS = {
    "u1": {"id": "u1", "user_name": "Santiago Hincapie", "email": "santi@example.com"},
    "u2": {"id": "u2", "email": "noname@example.com"},
    "u3": {"id": "u3", "user_name": "MAIL@example.com", "email": "mail@example.com"},
}


def row(pr_id, user_id, name, email, payer_id=None):
    return {"id": pr_id, "user_id": user_id,
            "payment_request_to": {"id": payer_id or user_id, "name": name, "email": email}}


# ── pure planning ──────────────────────────────────────────────────────────────

def test_needs_name_only_when_missing_blank_or_equal_to_the_email():
    assert needs_name({"name": "santi@example.com", "email": "santi@example.com"})
    assert needs_name({"name": "SANTI@example.com ", "email": "santi@example.com"})
    assert needs_name({"name": "", "email": "santi@example.com"})
    assert needs_name({"name": "   ", "email": "santi@example.com"})
    assert needs_name({"email": "santi@example.com"})
    assert not needs_name({"name": "Santiago", "email": "santi@example.com"})
    assert not needs_name(None)


def test_plan_repairs_email_named_rows_and_skips_the_rest():
    charges = [
        row("a", "u1", "santi@example.com", "santi@example.com"),
        row("b", "u1", "Santiago Hincapie", "santi@example.com"),  # already fine: not even listed
        row("c", "u2", "noname@example.com", "noname@example.com"),  # user without a name
        row("d", "gone", "x@example.com", "x@example.com"),  # user deleted
        row("e", "u3", "mail@example.com", "mail@example.com"),  # user's name is their email: never rewritten
        row("f", "u1", "santi@example.com", "santi@example.com", payer_id="u2"),  # ids disagree
    ]
    to_update, skipped = plan(charges, USERS.get)
    assert to_update == [("a", "u1", "santi@example.com", "Santiago Hincapie")]
    assert dict(skipped) == {"c": "user not found or has no name", "d": "user not found or has no name",
                             "e": "user's name is their email", "f": "user_id and payer id differ"}


# ── the script on moto ─────────────────────────────────────────────────────────

@pytest.fixture
def script(finance_db, monkeypatch):
    mod = importlib.import_module("migrations.backfill_charge_payer_name")
    monkeypatch.setattr(mod, "table_names", lambda: ["PaymentRequest-test", "User-test"])
    monkeypatch.setattr(mod, "build_user_getter", lambda: USERS.get)  # the users table is not in this fixture
    return mod


def put_charge(item_id, *, user="u1", name="santi@example.com", email="santi@example.com", account=ACC):
    item = put_pr(item_id, user=user, account=account)
    item["payment_request_to"] = {"id": user, "name": name, "email": email}
    payment_request_table().put_item(Item=item)


def payer_name(item_id):
    return get_pr(item_id)["payment_request_to"]["name"]


def test_dry_run_writes_nothing(script):
    put_charge("a")
    assert script.run(ACC, execute=False) == 0
    assert payer_name("a") == "santi@example.com"


def test_execute_writes_only_the_name_and_a_rerun_finds_nothing(script, capsys):
    put_charge("a")
    put_charge("b", name="Santiago Hincapie")
    put_charge("e", user="u3", name="mail@example.com", email="mail@example.com")
    assert script.run(ACC, execute=True) == 0
    row_a = get_pr("a")
    assert row_a["payment_request_to"] == {"id": "u1", "name": "Santiago Hincapie", "email": "santi@example.com"}
    assert row_a["concept"] == "Mensualidad" and row_a["payment_status"] == "pending"  # nothing else touched
    assert payer_name("e") == "mail@example.com"
    out = capsys.readouterr().out
    assert "updated 1, kept (changed since the scan) 0, failed 0" in out
    assert "Santiago" not in out and "@example.com" not in out  # ids and counts only
    assert script.run(ACC, execute=True) == 0
    assert "0 to update" in capsys.readouterr().out


def test_a_name_edited_after_the_scan_is_kept(script, monkeypatch, capsys):
    put_charge("a")

    def rename_then_get(user_id):  # runs between the scan and the write
        item = get_pr("a")
        item["payment_request_to"]["name"] = "Santi (editado)"
        payment_request_table().put_item(Item=item)
        return USERS.get(user_id)

    monkeypatch.setattr(script, "build_user_getter", lambda: rename_then_get)
    assert script.run(ACC, execute=True) == 0
    assert payer_name("a") == "Santi (editado)"
    assert "kept (changed since the scan) 1" in capsys.readouterr().out


def test_a_deleted_row_does_not_stop_the_rest(script, monkeypatch, capsys):
    put_charge("a")
    put_charge("b")

    def delete_then_get(user_id):
        payment_request_table().delete_item(Key={"id": "a"})
        return USERS.get(user_id)

    monkeypatch.setattr(script, "build_user_getter", lambda: delete_then_get)
    assert script.run(ACC, execute=True) == 0
    assert "Item" not in payment_request_table().get_item(Key={"id": "a"})
    assert payer_name("b") == "Santiago Hincapie"
    assert "updated 1, kept (changed since the scan) 1, failed 0" in capsys.readouterr().out


def test_a_failed_write_is_counted_the_rest_continue_and_the_exit_code_is_1(script, monkeypatch, capsys):
    put_charge("a")
    put_charge("b")
    real_write = script.write_name

    def flaky(table, pr_id, *args):
        if pr_id == "a":
            raise RuntimeError("throttled")
        return real_write(table, pr_id, *args)

    monkeypatch.setattr(script, "write_name", flaky)
    assert script.run(ACC, execute=True) == 1
    assert payer_name("a") == "santi@example.com" and payer_name("b") == "Santiago Hincapie"
    assert "failed 1" in capsys.readouterr().out


def test_account_scope_leaves_other_accounts_alone(script):
    put_charge("a")
    put_charge("x", account="other")
    assert script.run(ACC, execute=True) == 0
    assert payer_name("a") == "Santiago Hincapie" and payer_name("x") == "santi@example.com"
    assert script.run(None, execute=True) == 0
    assert payer_name("x") == "Santiago Hincapie"


def test_mixed_dev_and_prod_tables_are_refused(script, monkeypatch):
    put_charge("a")
    monkeypatch.setattr(script, "table_names", lambda: ["PaymentRequest-dev-x", "User-prod-x"])
    assert script.run(ACC, execute=True) == 2
    assert payer_name("a") == "santi@example.com"


def test_execute_needs_confirm_and_a_scope(script):
    put_charge("a")
    assert script.main(["--account-id", ACC, "--execute"]) == 2
    assert payer_name("a") == "santi@example.com"
    with pytest.raises(SystemExit):
        script.main(["--execute", "--confirm"])  # no --account-id / --all-accounts
    assert script.main(["--account-id", ACC, "--execute", "--confirm"]) == 0
    assert payer_name("a") == "Santiago Hincapie"


def test_a_blank_account_id_is_refused_and_never_means_every_account(script, capsys):
    """An unset "$ACC" gives `--account-id ""`: it must not write anything, in any account."""
    put_charge("a")
    put_charge("x", account="other")
    for blank in ("", "   "):
        with pytest.raises(SystemExit) as exc:
            script.main(["--account-id", blank, "--execute", "--confirm"])
        assert exc.value.code == 2
        assert script.run(blank, execute=True) == 2  # run() refuses it too, before any scan
    assert payer_name("a") == "santi@example.com" and payer_name("x") == "santi@example.com"
    assert "ALL accounts" not in capsys.readouterr().out


def test_a_name_stored_as_null_is_repaired(script, capsys):
    put_charge("a", name=None)  # boto3 stores None as a DynamoDB NULL
    assert script.run(ACC, execute=True) == 0
    assert payer_name("a") == "Santiago Hincapie"
    assert "updated 1, kept (changed since the scan) 0, failed 0" in capsys.readouterr().out
