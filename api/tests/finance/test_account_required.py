"""Daniel, 2026-12-01: in a club with an active bank account, collected money must say which account it entered.
Approving a payment and marking a charge paid by hand without an account answer 422 and write nothing. Tournament
accounts, clubs without an active account and rejections keep working as before."""
from decimal import Decimal

import pytest
from fastapi import HTTPException

from repositories.bank_adjustment_repo_ddb import BankAdjustmentRepo
from tests.finance.installments_support import (ACC, ADMIN, FakeAccounts, get_pr, make_service, put_bank, put_pr,
                                                 review, submit)
from tests.finance.test_invoice_form_account import body


def adjustments():
    return BankAdjustmentRepo().table.scan()["Items"]


def test_approving_without_an_account_is_refused_in_a_club_with_accounts(finance_db):
    put_pr(total="100000", allow=True, max_installments=3)
    put_bank(finance_db, "bac_1")
    svc = make_service()
    sub = submit(svc)
    with pytest.raises(HTTPException) as err:
        review(svc, sub["submissionId"], amount="40000")
    assert err.value.status_code == 422 and "bank account" in err.value.detail
    assert adjustments() == [] and get_pr()["payment_status"] == "approval_pending"
    assert svc.submissions.get(sub["submissionId"], ACC)["status"] == "pending_review"
    review(svc, sub["submissionId"], bank="bac_1", amount="40000")  # with the account it goes through
    assert get_pr()["paid_amount"] == Decimal("40000") and len(adjustments()) == 1


def test_marking_paid_by_hand_without_an_account_is_refused(finance_db):
    put_bank(finance_db, "bac_1")
    put_pr("pr1", total="100000")
    svc = make_service()
    with pytest.raises(HTTPException) as err:
        svc.update("pr1", ACC, body(status="paid"), updated_by=ADMIN)
    assert err.value.status_code == 422
    assert get_pr("pr1")["payment_status"] == "pending" and adjustments() == []


def test_approving_by_editing_without_an_account_is_refused(finance_db):
    put_bank(finance_db, "bac_1")
    put_pr("pr1", total="100000")
    svc = make_service()
    submit(svc, pr_id="pr1")
    with pytest.raises(HTTPException) as err:
        svc.update("pr1", ACC, body(status="paid"), updated_by=ADMIN)
    assert err.value.status_code == 422 and get_pr("pr1")["payment_status"] == "approval_pending"


def test_only_inactive_accounts_or_none_keep_the_old_behaviour(finance_db):
    put_bank(finance_db, "bac_old", active=False)
    put_pr("pr1", total="100000")
    make_service().update("pr1", ACC, body(status="paid"), updated_by=ADMIN)
    assert get_pr("pr1")["payment_status"] == "paid" and adjustments() == []


def test_tournament_accounts_never_need_one(finance_db):
    put_bank(finance_db, "bac_1")  # even if a stray account row existed
    put_pr("pr1", total="100000")
    make_service(accounts=FakeAccounts("tournament")).update("pr1", ACC, body(status="paid"), updated_by=ADMIN)
    assert get_pr("pr1")["payment_status"] == "paid"


def test_rejecting_or_editing_other_fields_never_needs_one(finance_db):
    put_pr(total="100000", allow=True, max_installments=3)
    put_bank(finance_db, "bac_1")
    svc = make_service()
    sub = submit(svc)
    review(svc, sub["submissionId"], approve=False)
    assert get_pr()["payment_status"] == "pending"
    svc.update("pr1", ACC, body(concept="Otro concepto", status="pending"), updated_by=ADMIN)
    assert get_pr()["concept"] == "Otro concepto"


def test_a_legacy_account_without_is_active_counts_as_active(finance_db):
    """Review of #116: same rule as the bank-account and summary services (`is_active is not False`)."""
    from repositories.ddb_session import bank_account_table

    bank_account_table().put_item(Item={"id": "bac_legacy", "account_id": ACC, "workspace_id": "ws1",
                                        "name": "Caja", "currency": "COP"})
    put_pr("pr1", total="100000")
    svc = make_service()
    with pytest.raises(HTTPException) as err:
        svc.update("pr1", ACC, body(status="paid"), updated_by=ADMIN)
    assert err.value.status_code == 422
    svc.update("pr1", ACC, body(status="paid", account_id="bac_legacy"), updated_by=ADMIN)  # and it can be used
    assert get_pr("pr1")["payment_status"] == "paid" and len(adjustments()) == 1
