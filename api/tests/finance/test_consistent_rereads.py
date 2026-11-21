"""After a TransactionConflict the re-read must be strongly consistent; the normal path must stay as it was.

DynamoDB `get_item` is eventually consistent by default: right after another transaction commits it can still
return the old row, which would turn a replay into a misleading 409. moto always answers consistently, so these
tests spy on `get_item` and check the `ConsistentRead` flag instead of the (unobservable) staleness.

Note: the interleaving tests here would pass even without the fix (moto never returns stale data); only the
spy tests detect a missing `consistent=True`.
"""
from decimal import Decimal

import pytest
from fastapi import HTTPException

from services import expense_service, payment_request_service
from tests.finance.concurrency_support import interleave_before_commit, reads_after_conflict, spy_get_item
from tests.finance.installments_support import (
    ACC, make_service, put_bank, put_pr, review, submit, upload,
)
from tests.finance.test_expenses_support import approved_expense, env, make_bank, pay  # noqa: F401


# ------------------------------------------------------------------ payment requests / submissions
def _spy_payment_tables(monkeypatch, svc, log):
    spy_get_item(monkeypatch, svc.submissions.table, "submission", log)
    spy_get_item(monkeypatch, svc.repo._table, "payment_request", log)


def test_review_reread_after_conflict_is_consistent_and_the_normal_path_is_not(finance_db, monkeypatch):
    put_pr(total="100000", allow=True, max_installments=3)
    put_bank(finance_db)
    svc = make_service()
    sub = submit(svc, amount="40000", bank="bac_1")
    log: list = []
    _spy_payment_tables(monkeypatch, svc, log)

    def rival():
        log.append(("rival",))  # the winner's own (consistent) success-path reads are not the late review's
        review(svc, sub["submissionId"])

    interleave_before_commit(monkeypatch, payment_request_service, rival, log)
    log.clear()  # only what the late review does from here on

    assert review(svc, sub["submissionId"])["replayed"] is True

    after = reads_after_conflict(log)
    assert ("submission", sub["submissionId"], True) in after
    assert ("payment_request", "pr1", True) in after  # the replay answer shows the request as the winner left it
    assert after and all(consistent for _, _, consistent in after)
    # before the conflict nothing asked for a consistent read: no behaviour change on the normal path
    before = log[: log.index(("rival",))]
    assert before and not any(consistent for _, _, consistent in before)


def test_review_without_conflict_never_asks_for_consistent_reads(finance_db, monkeypatch):
    put_pr(total="100000", allow=True, max_installments=3)
    svc = make_service()
    sub = submit(svc, amount="40000")
    review(svc, sub["submissionId"])
    log: list = []
    _spy_payment_tables(monkeypatch, svc, log)
    review(svc, sub["submissionId"])  # a plain replay (no transaction at all)
    assert log and not any(consistent for _, _, consistent in log)


def test_review_success_path_reads_back_consistently_after_its_own_commit(finance_db, monkeypatch):
    """After the review's own transaction commits, the reads that feed `decision`, the notifications and the order
    event must be strongly consistent; the reads before the commit keep the default (cheaper) mode."""
    put_pr(total="100000", allow=True, max_installments=3)
    put_bank(finance_db)
    svc = make_service()
    sub = submit(svc, amount="40000", bank="bac_1")
    log: list = []
    _spy_payment_tables(monkeypatch, svc, log)
    real = payment_request_service.transact_write

    def transact_write(items):
        result = real(items)
        log.append(("commit",))
        return result

    monkeypatch.setattr(payment_request_service, "transact_write", transact_write)

    result = review(svc, sub["submissionId"])

    assert result["replayed"] is False and result["decision"] == "approved"
    idx = log.index(("commit",))
    before, after = log[:idx], log[idx + 1:]
    assert before and not any(consistent for _, _, consistent in before)
    assert ("submission", sub["submissionId"], True) in after
    assert ("payment_request", "pr1", True) in after
    assert after and all(consistent for _, _, consistent in after)


def test_legacy_submission_reread_after_conflict_is_consistent(finance_db, monkeypatch):
    """Two admins open the same pre-installments receipt: the loser's `tx_create` of the legacy row conflicts and
    it reads the row the winner persisted back, strongly consistent."""
    put_pr(status="approval_pending", total="100000", images=["acc1/user_payee/pr1/legacy.png"])
    svc = make_service()
    legacy_id = "sub_legacy_pr1"
    log: list = []
    spy_get_item(monkeypatch, svc.submissions.table, "submission", log)

    def rival():
        svc.submissions.table.put_item(Item={
            "id": legacy_id, "account_id": ACC, "payment_request_id": "pr1", "user_id": "user_payee",
            "amount": Decimal("100000"), "file_names": ["legacy.png"], "images": ["acc1/user_payee/pr1/legacy.png"],
            "bank_account_id": None, "status": "pending_review", "source": "legacy",
        })

    interleave_before_commit(monkeypatch, payment_request_service, rival, log)
    persisted = svc._resolve_submission(svc.repo.get("pr1", ACC), ACC, "legacy")
    assert persisted["id"] == legacy_id
    assert reads_after_conflict(log) == [("submission", legacy_id, True)]
    assert not any(consistent for _, _, consistent in log[: log.index(("conflict",))])


def test_submit_conflict_does_not_reread_and_is_a_409(finance_db, monkeypatch):
    """submit_payment answers its conflict from the failed transaction alone: no read needs to be consistent."""
    put_pr(allow=True, max_installments=3)
    svc = make_service()
    upload(svc, "a.png")
    log: list = []
    _spy_payment_tables(monkeypatch, svc, log)
    interleave_before_commit(monkeypatch, payment_request_service,
                             lambda: submit(svc, amount="1000", files=("b.png",)), log)
    with pytest.raises(HTTPException) as e:
        svc.submit_payment("pr1", ACC, user_id="user_payee", amount=Decimal("1000"), file_names=["a.png"])
    assert e.value.status_code == 409
    assert reads_after_conflict(log) == []


# ------------------------------------------------------------------ expenses
def _spy_expense_tables(monkeypatch, env, log):
    spy_get_item(monkeypatch, env.payment_repo.table, "expense_payment", log)
    spy_get_item(monkeypatch, env.expense_repo._table, "expense", log)


def test_expense_replay_after_conflict_reads_the_payment_consistently(env, monkeypatch):
    bank = make_bank(env)
    exp = approved_expense(env, total=100)
    log: list = []
    _spy_expense_tables(monkeypatch, env, log)
    interleave_before_commit(monkeypatch, expense_service,
                             lambda: pay(env, exp["id"], bank["id"], key="key-double-01"), log)
    pay(env, exp["id"], bank["id"], key="key-double-01")

    payment_id = f"epy_{exp['id']}_key-double-01"
    assert reads_after_conflict(log) == [("expense_payment", payment_id, True)]
    before = log[: log.index(("conflict",))]
    assert before and not any(consistent for _, _, consistent in before)


def test_expense_overpay_after_conflict_reads_payment_and_expense_consistently(env, monkeypatch):
    bank = make_bank(env)
    exp = approved_expense(env, total=100)
    log: list = []
    _spy_expense_tables(monkeypatch, env, log)
    interleave_before_commit(monkeypatch, expense_service,
                             lambda: pay(env, exp["id"], bank["id"], amount=60, key="key-winner-01"), log)
    with pytest.raises(HTTPException) as e:
        pay(env, exp["id"], bank["id"], amount=60, key="key-late-0001")
    assert e.value.status_code == 409
    assert reads_after_conflict(log) == [
        ("expense_payment", f"epy_{exp['id']}_key-late-0001", True),
        ("expense", exp["id"], True),
    ]


def test_expense_payment_without_conflict_never_asks_for_consistent_reads(env, monkeypatch):
    bank = make_bank(env)
    exp = approved_expense(env, total=100)
    log: list = []
    _spy_expense_tables(monkeypatch, env, log)
    pay(env, exp["id"], bank["id"], amount=40, key="key-plain-001")
    pay(env, exp["id"], bank["id"], amount=40, key="key-plain-001")  # replay before any transaction
    assert log and not any(consistent for _, _, consistent in log)
