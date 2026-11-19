"""Expense `account_id` on create/update = the PLANNED bank account of payment (optional, validated like mark-paid)."""
import pytest
from fastapi import HTTPException

from api.schemas.expenses import UpdateExpense

from .test_expenses_support import (ACC, OTHER_WS, WS, approved_expense, build_client, env,  # noqa: F401
                                    make_bank, make_expense, pay)


def fails(status, call):
    with pytest.raises(HTTPException) as exc:
        call()
    assert exc.value.status_code == status, exc.value.detail
    return exc.value.detail


def count(env):
    return len(env.expense_repo._table.scan()["Items"])


def test_create_with_valid_account_stores_and_returns_it(env):
    bank = make_bank(env)
    exp = make_expense(env, account_id=bank["id"])
    assert exp["account_id"] == bank["id"]
    stored = env.expense_repo._table.get_item(Key={"id": exp["id"]})["Item"]
    assert stored["bank_account_id"] == bank["id"]
    assert env.expenses.get(exp["id"], WS, ACC)["account_id"] == bank["id"]
    assert env.expenses.list_expenses(WS, ACC)[0]["account_id"] == bank["id"]


def test_create_without_account_is_as_before(env):
    assert make_expense(env)["account_id"] is None
    assert make_expense(env, account_id=None)["account_id"] is None
    assert make_expense(env, account_id="  ")["account_id"] is None  # old clients may send a blank


def test_create_with_invalid_account_is_422_and_writes_nothing(env):
    other_ws_bank = make_bank(env, ws=OTHER_WS)
    inactive = make_bank(env, name="Vieja")
    env.banks.deactivate(inactive["id"], WS, ACC, "u1")
    foreign = make_bank(env, acct="acc2", name="Ajena")
    for bad in ("bac_missing", inactive["id"], foreign["id"]):
        fails(422, lambda bad=bad: make_expense(env, account_id=bad))
    assert count(env) == 0
    # Changed 2026-11-18 (finance is club-wide): a bank of another category of the club no longer needs admin of
    # THAT category (u2 is admin of WS only; this was a 403 before). Someone who admins no category is refused.
    fails(403, lambda: make_expense(env, account_id=other_ws_bank["id"], user="u_member"))
    assert count(env) == 0
    assert make_expense(env, account_id=other_ws_bank["id"], user="u2")["account_id"] == other_ws_bank["id"]


def test_update_sets_changes_and_clears_account_while_pending(env):
    first, second = make_bank(env, name="A"), make_bank(env, name="B")
    exp = make_expense(env)
    upd = env.expenses.update(exp["id"], UpdateExpense(account_id=first["id"]), WS, ACC, "u1")
    assert upd["account_id"] == first["id"] and upd["status"] == "pendiente"
    upd = env.expenses.update(exp["id"], UpdateExpense(account_id=second["id"]), WS, ACC, "u1")
    assert upd["account_id"] == second["id"]
    upd = env.expenses.update(exp["id"], UpdateExpense(detail="otro"), WS, ACC, "u1")  # not sent: untouched
    assert upd["account_id"] == second["id"]
    upd = env.expenses.update(exp["id"], UpdateExpense(account_id=None), WS, ACC, "u1")
    assert upd["account_id"] is None


def test_update_with_invalid_account_is_422_and_keeps_the_old_one(env):
    bank = make_bank(env)
    inactive = make_bank(env, name="Vieja")
    env.banks.deactivate(inactive["id"], WS, ACC, "u1")
    exp = make_expense(env, account_id=bank["id"])
    for bad in ("bac_missing", inactive["id"], make_bank(env, acct="acc2")["id"]):
        fails(422, lambda bad=bad: env.expenses.update(exp["id"], UpdateExpense(account_id=bad), WS, ACC, "u1"))
    assert env.expenses.get(exp["id"], WS, ACC)["account_id"] == bank["id"]


def test_update_resending_a_deactivated_planned_account_does_not_block_other_edits(env):
    bank = make_bank(env)
    exp = make_expense(env, account_id=bank["id"])
    env.banks.deactivate(bank["id"], WS, ACC, "u1")
    upd = env.expenses.update(exp["id"], UpdateExpense(detail="x", account_id=bank["id"]), WS, ACC, "u1")
    assert upd["detail"] == "x" and upd["account_id"] == bank["id"]


def test_account_change_on_approved_goes_back_to_pending(env):
    a, b = make_bank(env, name="A"), make_bank(env, name="B")
    exp = approved_expense(env, account_id=a["id"])
    upd = env.expenses.update(exp["id"], UpdateExpense(account_id=b["id"]), WS, ACC, "u1")
    assert upd["status"] == "pendiente" and upd["account_id"] == b["id"]
    assert "approved_by" not in upd and "approved_at" not in upd


def test_sending_back_the_same_account_on_approved_keeps_it_approved(env):
    a = make_bank(env, name="A")
    exp = approved_expense(env, account_id=a["id"])
    upd = env.expenses.update(exp["id"], UpdateExpense(account_id=a["id"], detail="otro"), WS, ACC, "u1")
    assert upd["status"] == "aprobado" and upd["account_id"] == a["id"]


def test_account_cannot_be_edited_once_there_are_payments(env):
    a, b = make_bank(env, name="A"), make_bank(env, name="B")
    exp = approved_expense(env, account_id=a["id"])
    pay(env, exp["id"], a["id"], amount=1000)
    fails(409, lambda: env.expenses.update(exp["id"], UpdateExpense(account_id=b["id"]), WS, ACC, "u1"))
    assert env.expenses.get(exp["id"], WS, ACC)["account_id"] == a["id"]


def test_payment_may_use_another_account_and_overwrites_the_planned_one(env):
    planned, used = make_bank(env, name="Plan"), make_bank(env, name="Real")
    exp = approved_expense(env, account_id=planned["id"])
    pay(env, exp["id"], used["id"], amount=1000)
    assert env.expenses.get(exp["id"], WS, ACC)["account_id"] == used["id"]


def test_router_accepts_account_id_and_returns_422_for_invalid(env):
    bank = make_bank(env)
    client = build_client(env)
    body = dict(team="general", category="Cancha", detail="x", expense_date="2026-05-10", total_amount=100)
    ok = client.post(f"/expenses?workspace_id={WS}", json={**body, "account_id": bank["id"]})
    assert ok.status_code == 200 and ok.json()["account_id"] == bank["id"]
    bad = client.post(f"/expenses?workspace_id={WS}", json={**body, "account_id": "bac_nope"})
    assert bad.status_code == 422
    put = client.put(f"/expenses/{ok.json()['id']}?workspace_id={WS}", json={"account_id": None})
    assert put.status_code == 200 and put.json()["account_id"] is None
