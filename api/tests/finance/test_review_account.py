"""The admin picks the club bank account at review: the approved amount lands in it, atomically.

The web sends `accountId` in the review body (the player no longer sends one), so every case here
submits WITHOUT an account and chooses it while reviewing.
"""
from decimal import Decimal
from unittest import mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastapi import HTTPException

from repositories.bank_adjustment_repo_ddb import BankAdjustmentRepo
from tests.finance.installments_support import (
    ACC, ADMIN, PAYEE, WS, FakeMembership, get_pr, make_service, put_bank, put_pr, review, submit, upload,
)


def adjustments():
    return BankAdjustmentRepo().table.scan()["Items"]


def code(exc_info):
    return exc_info.value.status_code


def test_installment_approved_with_the_account_chosen_at_review_credits_that_account(finance_db):
    put_pr(total="100000", allow=True, max_installments=3)
    put_bank(finance_db, "bac_1")
    svc = make_service()
    sub = submit(svc)  # the player sends no account
    res = review(svc, sub["submissionId"], bank="bac_1", amount="40000.50")

    (adj,) = adjustments()
    assert adj["id"] == f"adj_pr_pr1_{sub['submissionId']}"
    assert adj["amount"] == Decimal("40000.50")  # what the admin approved, not the total
    assert adj["bank_account_id"] == "bac_1" and adj["workspace_id"] == WS and adj["account_id"] == ACC
    assert adj["source"] == "payment_request" and adj["payment_request_id"] == "pr1"
    assert adj["submission_id"] == sub["submissionId"] and adj["created_by"] == ADMIN

    raw = get_pr()
    assert raw["payment_status"] == "partial" and raw["paid_amount"] == Decimal("40000.50")
    assert raw["has_reviewed_payments"] is True  # money tracked in an account: not editable by hand
    assert svc.submissions.get(sub["submissionId"], ACC)["bank_account_id"] == "bac_1"
    # the admin's detail offers the account as the default for the next abono; the payee never sees it
    assert res["paymentRequest"]["accountId"] == "bac_1"
    assert svc.get_detail("pr1", ACC, viewer_id=PAYEE)["accountId"] is None


def test_each_abono_can_go_to_a_different_account_and_the_last_one_is_the_default(finance_db):
    put_pr(total="100000", allow=True, max_installments=3)
    put_bank(finance_db, "bac_1")
    put_bank(finance_db, "bac_2")
    svc = make_service()
    first = submit(svc)
    review(svc, first["submissionId"], bank="bac_1", amount="30000")
    second = submit(svc, files=("r2.png",))
    res = review(svc, second["submissionId"], bank="bac_2", amount="20000")

    by_account = {a["bank_account_id"]: a["amount"] for a in adjustments()}
    assert by_account == {"bac_1": Decimal("30000"), "bac_2": Decimal("20000")}
    assert get_pr()["paid_amount"] == Decimal("50000")
    assert res["paymentRequest"]["accountId"] == "bac_2"


def test_account_of_another_tenant_at_review_is_422_and_writes_nothing(finance_db):
    put_pr(total="100000", allow=True, max_installments=3)
    put_bank(finance_db, "bac_alien", account_id="other_tenant")
    svc = make_service()
    sub = submit(svc)
    with pytest.raises(HTTPException) as e:
        review(svc, sub["submissionId"], bank="bac_alien", amount="40000")
    assert code(e) == 422
    assert adjustments() == []
    assert get_pr()["payment_status"] == "approval_pending" and "paid_amount" not in get_pr()
    assert svc.submissions.get(sub["submissionId"], ACC)["status"] == "pending_review"


def test_inactive_account_at_review_is_422_and_writes_nothing(finance_db):
    put_pr(total="100000", allow=True, max_installments=3)
    put_bank(finance_db, "bac_off", active=False)
    svc = make_service()
    sub = submit(svc)
    with pytest.raises(HTTPException) as e:
        review(svc, sub["submissionId"], bank="bac_off", amount="40000")
    assert code(e) == 422
    assert adjustments() == []
    assert get_pr()["payment_status"] == "approval_pending"


def test_unknown_account_at_review_is_422(finance_db):
    put_pr(total="100000", allow=True, max_installments=3)
    svc = make_service()
    sub = submit(svc)
    with pytest.raises(HTTPException) as e:
        review(svc, sub["submissionId"], bank="bac_nope", amount="40000")
    assert code(e) == 422 and adjustments() == []


def test_club_without_accounts_still_approves_without_an_adjustment(finance_db):
    put_pr(total="100000", allow=True, max_installments=3)  # no bank account exists at all
    svc = make_service()
    sub = submit(svc)
    res = review(svc, sub["submissionId"], amount="40000")  # the web sends no accountId in this case
    assert adjustments() == []
    assert get_pr()["payment_status"] == "partial" and get_pr()["paid_amount"] == Decimal("40000")
    assert res["paymentRequest"]["accountId"] is None


def test_rejecting_never_needs_or_uses_an_account(finance_db):
    put_pr(total="100000", allow=True, max_installments=3)
    put_bank(finance_db, "bac_1")
    svc = make_service()
    sub = submit(svc)
    review(svc, sub["submissionId"], approve=False)
    assert adjustments() == []
    assert get_pr()["payment_status"] == "pending"


@pytest.fixture
def api(finance_db):
    with mock.patch("requests.get") as fake_get:
        fake_get.return_value.json.return_value = {"keys": []}
        import auth
        import di
        from api import payments
    svc = make_service(membership=FakeMembership({(ADMIN, WS): "admin", (PAYEE, WS): "user"}))
    app = FastAPI()
    app.include_router(payments.router)
    app.dependency_overrides[auth.get_current_user] = lambda: {"sub": ADMIN}
    app.dependency_overrides[auth.get_account_id] = lambda: ACC
    app.dependency_overrides[auth.get_account_role] = lambda: "admin"
    app.dependency_overrides[auth.get_workspace_role] = lambda: "admin"
    app.dependency_overrides[di.get_payment_request_service] = lambda: svc
    client = TestClient(app)
    client.svc = svc
    return client


def test_review_endpoint_accepts_accountId_in_the_body(api):
    put_pr(total="100000", allow=True, max_installments=3)
    put_bank(None, "bac_1")
    upload(api.svc, "r1.png")
    sub = api.svc.submit_payment("pr1", ACC, user_id=PAYEE, file_names=["r1.png"])
    url = "/payment_requests/pr1/review_payment"

    bad = api.post(url, params={"workspace_id": WS},
                   json={"submissionId": sub["submissionId"], "approve": True, "amount": 25000, "accountId": "bac_nope"})
    assert bad.status_code == 422 and adjustments() == []

    ok = api.post(url, params={"workspace_id": WS},
                  json={"submissionId": sub["submissionId"], "approve": True, "amount": 25000, "accountId": "bac_1"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["paymentRequest"]["accountId"] == "bac_1"
    (adj,) = adjustments()
    assert adj["bank_account_id"] == "bac_1" and adj["amount"] == Decimal("25000")
