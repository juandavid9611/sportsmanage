"""submit_payment / review_payment on moto (real transactions, conditions and GSIs)."""
import threading
from decimal import Decimal

import pytest
from fastapi import HTTPException

from repositories.bank_adjustment_repo_ddb import BankAdjustmentRepo
from services import payment_request_service
from tests.finance.concurrency_support import interleave_before_commit
from tests.finance.installments_support import (
    ACC, ADMIN, PAYEE, WS, FakeAccounts, FakeMembership, FakeNotifier, FakeOrderRepo,
    get_pr, make_service, put_bank, put_pr, review, submit, upload,
)
from tests.finance.moto_threads import moto_threads


def code(exc_info):
    return exc_info.value.status_code


# ------------------------------------------------------------------ submit
def test_submit_creates_pending_submission_without_amount_and_moves_request_under_review(finance_db):
    put_pr(status="overdue", total="100000")
    svc = make_service()
    out = submit(svc)
    assert out["amount"] is None and out["remaining"] == 100000
    raw = get_pr()
    assert raw["payment_status"] == "approval_pending" and raw["status_before_review"] == "overdue"
    assert len(raw["images"]) == 1 and raw["images"][0].endswith("/r1.png")
    subs = svc.submissions.list_by_payment_request("pr1", ACC)
    assert [(s["status"], s["source"], s["amount"]) for s in subs] == [("pending_review", "player", None)]
    detail = svc.get_detail("pr1", ACC, viewer_is_admin=True)
    assert detail["status"] == "approval_pending" and detail["submissions"][0]["status"] == "pending_review"
    assert detail["submissions"][0]["amount"] is None  # pending: the admin has not set it yet
    assert detail["paidAmount"] == 0


def test_only_the_payee_can_submit(finance_db):
    put_pr()
    svc = make_service()
    upload(svc, "r1.png")
    with pytest.raises(HTTPException) as e:
        svc.submit_payment("pr1", ACC, user_id="someone_else", amount=None, file_names=["r1.png"])
    assert code(e) == 403
    assert get_pr()["payment_status"] == "pending"


def test_tenant_isolation_is_a_404(finance_db):
    put_pr()
    svc = make_service()
    with pytest.raises(HTTPException) as e:
        svc.submit_payment("pr1", "other_account", user_id=PAYEE, amount=None, file_names=["r1.png"])
    assert code(e) == 404
    with pytest.raises(HTTPException) as e:
        svc.review_payment("pr1", "other_account", reviewer_id=ADMIN, submission_id="sub_x", approve=True)
    assert code(e) == 404


@pytest.mark.parametrize("status", ["paid", "canceled"])
def test_closed_requests_do_not_accept_payments(finance_db, status):
    put_pr(status=status, paid="100000" if status == "paid" else None)
    with pytest.raises(HTTPException) as e:
        submit(make_service())
    assert code(e) == 409


def test_one_submission_under_review_at_a_time(finance_db):
    put_pr(allow=True, max_installments=3)
    svc = make_service()
    submit(svc, amount="1000")
    with pytest.raises(HTTPException) as e:
        submit(svc, amount="1000", files=("r2.png",))
    assert code(e) == 409 and "under review" in e.value.detail
    assert len(svc.submissions.list_by_payment_request("pr1", ACC)) == 1


def test_submit_that_lost_the_race_gets_a_409_and_writes_nothing(finance_db, monkeypatch):
    """Deterministic interleaving: A read the request as open, B submits and commits first, then A's transaction runs."""
    put_pr(allow=True, max_installments=3)
    svc = make_service()
    upload(svc, "a.png")
    interleave_before_commit(monkeypatch, payment_request_service, lambda: submit(svc, amount="1000", files=("b.png",)))
    with pytest.raises(HTTPException) as e:
        svc.submit_payment("pr1", ACC, user_id=PAYEE, amount=Decimal("1000"), file_names=["a.png"])
    assert code(e) == 409
    subs = svc.submissions.list_by_payment_request("pr1", ACC)
    assert [s["images"][0].rsplit("/", 1)[-1] for s in subs] == ["b.png"]  # only the winner's row exists
    assert get_pr()["payment_status"] == "approval_pending"


@moto_threads
def test_concurrent_submits_any_valid_outcome(finance_db):
    """Real threads. DynamoDB may let one win (the other gets a 409) or cancel both (two 409s, nothing written)."""
    put_pr(allow=True, max_installments=3)
    svc = make_service()
    for f in ("a.png", "b.png"):
        upload(svc, f)
    results, barrier = [], threading.Barrier(2)

    def go(name):
        barrier.wait()
        try:
            svc.submit_payment("pr1", ACC, user_id=PAYEE, amount=Decimal("1000"), file_names=[name])
            results.append("ok")
        except HTTPException as exc:
            results.append(exc.status_code)

    threads = [threading.Thread(target=go, args=(n,)) for n in ("a.png", "b.png")]
    [t.start() for t in threads]
    [t.join() for t in threads]
    wins = results.count("ok")
    assert wins in (0, 1) and results.count(409) == 2 - wins
    assert len(svc.submissions.list_by_payment_request("pr1", ACC)) == wins  # never two under review
    assert get_pr()["payment_status"] == ("approval_pending" if wins else "pending")


def test_submit_ignores_any_amount_the_client_sends(finance_db):
    """A stale web build may still send `amount` (the old form did): the player does not set amounts."""
    put_pr(total="100000", allow=True, max_installments=3)
    svc = make_service()
    upload(svc, "r1.png")
    out = svc.submit_payment("pr1", ACC, user_id=PAYEE, amount=Decimal("200000"), file_names=["r1.png"])
    assert out["amount"] is None
    assert svc.submissions.list_by_payment_request("pr1", ACC)[0]["amount"] is None


def test_overpay_and_underpay_boundaries_are_checked_by_the_admin_amount(finance_db):
    put_pr(total="100000", allow=True, max_installments=5)
    svc = make_service()
    sub = submit(svc)
    for bad in ("0", "-5", "100000.01", "abc", "1.234", "9999999999999999"):
        with pytest.raises(HTTPException) as e:
            review(svc, sub["submissionId"], amount=bad)
        assert code(e) == 422, bad
    with pytest.raises(HTTPException) as e:  # installments + no amount at all: the admin must say it
        review(svc, sub["submissionId"])
    assert code(e) == 422 and "amount is required" in e.value.detail
    assert get_pr()["payment_status"] == "approval_pending" and "paid_amount" not in get_pr()
    assert svc.submissions.get(sub["submissionId"], ACC)["status"] == "pending_review"
    out = review(svc, sub["submissionId"], amount="100000")  # exactly the balance is fine
    assert out["paymentRequest"]["status"] == "paid"


def test_decimal_amounts_are_exact(finance_db):
    put_pr(total="0.30", allow=True, max_installments=5)
    svc = make_service()
    submit(svc, amount="0.1")
    sub = svc.submissions.list_by_payment_request("pr1", ACC)[0]
    review(svc, sub["id"])
    submit(svc, amount="0.2", files=("r2.png",))
    sub2 = [s for s in svc.submissions.list_by_payment_request("pr1", ACC) if s["status"] == "pending_review"][0]
    review(svc, sub2["id"])
    assert get_pr()["paid_amount"] == Decimal("0.30") and get_pr()["payment_status"] == "paid"


def test_max_installments_and_the_last_one_must_cover_the_balance(finance_db):
    put_pr(total="90000", allow=True, max_installments=3)
    svc = make_service()
    first = submit(svc)
    review(svc, first["submissionId"], amount="30000")
    second = submit(svc, files=("r2.png",))
    review(svc, second["submissionId"], amount="30000")
    third = submit(svc, files=("r3.png",))  # the last allowed: the admin must close the 30000 that is left
    with pytest.raises(HTTPException) as e:
        review(svc, third["submissionId"], amount="10000")
    assert code(e) == 422 and "last allowed installment" in e.value.detail and "30000" in e.value.detail
    assert get_pr()["paid_amount"] == Decimal("60000") and get_pr()["payment_status"] == "approval_pending"
    review(svc, third["submissionId"], amount="30000")
    assert get_pr()["payment_status"] == "paid" and get_pr()["paid_amount"] == Decimal("90000")


def test_the_cap_is_not_the_last_installment_until_it_is_reached(finance_db):
    put_pr(total="90000", allow=True, max_installments=3)
    svc = make_service()
    first = submit(svc)
    review(svc, first["submissionId"], amount="10000")  # 1 of 3: any amount below the balance is fine
    second = submit(svc, files=("r2.png",))
    review(svc, second["submissionId"], amount="10000")  # 2 of 3 as well
    assert get_pr()["paid_amount"] == Decimal("20000") and get_pr()["payment_status"] == "partial"


def test_rejected_submissions_do_not_count_against_the_maximum(finance_db):
    put_pr(total="100000", allow=True, max_installments=2)
    svc = make_service()
    first = submit(svc)
    review(svc, first["submissionId"], approve=False)
    assert get_pr()["payment_status"] == "pending"
    again = submit(svc, files=("r2.png",))
    review(svc, again["submissionId"], amount="10000")  # 1 of 2 (the rejected one does not count)
    assert get_pr()["payment_status"] == "partial"
    last = submit(svc, files=("r3.png",))  # 2 of 2: must close the balance
    with pytest.raises(HTTPException) as e:
        review(svc, last["submissionId"], amount="1000")
    assert code(e) == 422


def test_max_reached_is_a_409(finance_db):
    put_pr(total="100000", allow=True, max_installments=2)
    svc = make_service()
    a = submit(svc)
    review(svc, a["submissionId"], amount="10000")
    b = submit(svc, files=("r2.png",))  # last: whole balance
    review(svc, b["submissionId"], amount="90000")
    assert get_pr()["payment_status"] == "paid"
    with pytest.raises(HTTPException) as e:
        submit(svc, files=("r3.png",))
    assert code(e) == 409


def test_max_reached_with_partial_money_blocks_a_new_receipt(finance_db):
    """2 non-rejected installments exist and 'partial' is open: a third receipt must not be accepted."""
    put_pr(total="100000", allow=True, max_installments=2, status="partial", paid="10000")
    svc = make_service()
    for sub_id in ("sub_a", "sub_b"):
        svc.submissions.table.put_item(Item={"id": sub_id, "account_id": ACC, "payment_request_id": "pr1",
                                             "amount": Decimal("5000"), "status": "approved", "source": "player"})
    with pytest.raises(HTTPException) as e:
        submit(svc)
    assert code(e) == 409 and "maximum number of installments" in e.value.detail


def test_without_installments_the_approval_defaults_to_the_remaining_balance(finance_db):
    put_pr(total="100000", allow=False, paid="40000", status="partial")
    svc = make_service()
    out = submit(svc)
    assert out["amount"] is None and out["remaining"] == 60000
    res = review(svc, out["submissionId"])  # no amount: a single payment of what is left
    assert res["paymentRequest"]["status"] == "paid" and get_pr()["paid_amount"] == Decimal("100000")
    assert svc.submissions.get(out["submissionId"], ACC)["amount"] == Decimal("60000")


def test_without_installments_a_partial_amount_is_rejected(finance_db):
    put_pr(total="100000")  # legacy-shaped row: no installment fields at all
    svc = make_service()
    out = submit(svc)
    with pytest.raises(HTTPException) as e:
        review(svc, out["submissionId"], amount="30000")
    assert code(e) == 422 and "no installments" in e.value.detail
    review(svc, out["submissionId"], amount="100000")  # confirming the full amount is fine
    assert get_pr()["payment_status"] == "paid"


def test_file_rules(finance_db):
    put_pr()
    svc = make_service()
    for bad in ([], ["../x.png"], ["a/b.png"], ["a.png", "a.png"], ["x" * 200]):
        with pytest.raises(HTTPException) as e:
            submit(svc, files=bad, upload_files=False)
        assert code(e) == 422
    with pytest.raises(HTTPException) as e:  # never uploaded
        submit(svc, files=("ghost.png",), upload_files=False)
    assert code(e) == 422 and "ghost.png" in e.value.detail
    assert get_pr()["payment_status"] == "pending"


def test_receipts_are_appended_never_overwritten(finance_db):
    put_pr(total="100000", allow=True, max_installments=4)
    svc = make_service()
    a = submit(svc, amount="10000", files=("r1.png",))
    # a file name used by a payment in review/approved cannot be reused
    review(svc, a["submissionId"])
    upload(svc, "r1.png")
    with pytest.raises(HTTPException) as e:
        svc.submit_payment("pr1", ACC, user_id=PAYEE, file_names=["r1.png"])
    assert code(e) == 422
    submit(svc, amount="10000", files=("r2.png",))
    assert [k.rsplit("/", 1)[-1] for k in get_pr()["images"]] == ["r1.png", "r2.png"]


# ------------------------------------------------------------------ account link
def test_account_validation_at_submit(finance_db):
    put_pr()
    put_bank(finance_db, "bac_ok")
    put_bank(finance_db, "bac_off", active=False)
    put_bank(finance_db, "bac_alien", account_id="other")
    svc = make_service()
    for bad in ("bac_missing", "bac_off", "bac_alien"):
        with pytest.raises(HTTPException) as e:
            submit(svc, bank=bad)
        assert code(e) == 422
    assert get_pr()["payment_status"] == "pending"
    submit(svc, bank="bac_ok")
    assert svc.submissions.list_by_payment_request("pr1", ACC)[0]["bank_account_id"] == "bac_ok"


def test_tournament_account_rejects_account_id_but_installments_work(finance_db):
    put_pr(total="100000", allow=True, max_installments=3)
    put_bank(finance_db)
    svc = make_service(accounts=FakeAccounts("tournament"))
    with pytest.raises(HTTPException) as e:
        submit(svc, amount="1000", bank="bac_1")
    assert code(e) == 422
    out = submit(svc, amount="1000")
    review(svc, out["submissionId"])
    assert get_pr()["payment_status"] == "partial"
    assert BankAdjustmentRepo().table.scan()["Items"] == []


# ------------------------------------------------------------------ review
def test_approve_full_amount_pays_the_request_and_creates_the_adjustment_atomically(finance_db):
    put_pr(total="100000", order_id="ord1")
    put_bank(finance_db)
    orders, notifier = FakeOrderRepo(), FakeNotifier()
    svc = make_service(order_repo=orders, notifier=notifier)
    sub = submit(svc, bank="bac_1")
    res = review(svc, sub["submissionId"])
    raw = get_pr()
    assert raw["payment_status"] == "paid" and raw["paid_amount"] == Decimal("100000")
    assert "status_before_review" not in raw
    adj = BankAdjustmentRepo().get(f"adj_pr_pr1_{sub['submissionId']}", ACC)
    assert adj["amount"] == Decimal("100000") and adj["bank_account_id"] == "bac_1"
    assert adj["source"] == "payment_request" and adj["payment_request_id"] == "pr1"
    assert adj["workspace_id"] == WS and len(adj["note"]) <= 280
    assert res["decision"] == "approved" and res["replayed"] is False
    assert res["paymentRequest"]["status"] == "paid" and res["paymentRequest"]["paidAmount"] == 100000
    assert orders.transitions == [("pending", "paid")]
    assert notifier.updated[-1]["changes"][0]["new_value"] == "paid"


def test_partial_then_overdue_stays_overdue_and_does_not_move_the_order(finance_db):
    put_pr(total="100000", allow=True, max_installments=3, order_id="ord1", status="overdue")
    orders = FakeOrderRepo()
    svc = make_service(order_repo=orders)
    a = submit(svc, amount="30000")
    review(svc, a["submissionId"])
    raw = get_pr()
    assert raw["payment_status"] == "overdue" and raw["paid_amount"] == Decimal("30000")
    assert orders.transitions == []  # abonos never move the order


def test_partial_status_after_an_abono_on_a_pending_request(finance_db):
    put_pr(total="100000", allow=True, max_installments=3, order_id="ord1")
    orders = FakeOrderRepo()
    svc = make_service(order_repo=orders)
    a = submit(svc, amount="30000")
    review(svc, a["submissionId"])
    assert get_pr()["payment_status"] == "partial"
    assert "payment_paid" not in orders.events and orders.transitions == []
    b = submit(svc, amount="70000", files=("r2.png",))
    review(svc, b["submissionId"])
    assert get_pr()["payment_status"] == "paid" and orders.transitions == [("pending", "paid")]


def test_reject_restores_the_previous_status_and_notifies(finance_db):
    put_pr(status="overdue", total="100000")
    notifier = FakeNotifier()
    svc = make_service(notifier=notifier)
    sub = submit(svc)
    notifier.updated.clear()
    res = review(svc, sub["submissionId"], approve=False)
    raw = get_pr()
    assert raw["payment_status"] == "overdue" and "status_before_review" not in raw
    assert raw.get("paid_amount", Decimal("0")) == 0
    assert res["decision"] == "rejected"
    assert len(notifier.updated) == 1 and notifier.updated[0]["email"] == "j@example.com"
    assert BankAdjustmentRepo().table.scan()["Items"] == []
    # the player can try again
    submit(svc, files=("r2.png",))
    assert get_pr()["payment_status"] == "approval_pending"


def test_replay_same_decision_is_idempotent_and_the_opposite_is_409(finance_db):
    put_pr(total="100000", allow=True, max_installments=3)
    put_bank(finance_db)
    svc = make_service()
    sub = submit(svc, amount="40000", bank="bac_1")
    review(svc, sub["submissionId"])
    again = review(svc, sub["submissionId"])
    assert again["replayed"] is True and again["paymentRequest"]["paidAmount"] == 40000
    assert get_pr()["paid_amount"] == Decimal("40000")
    assert len(BankAdjustmentRepo().table.scan()["Items"]) == 1
    with pytest.raises(HTTPException) as e:
        review(svc, sub["submissionId"], approve=False)
    assert code(e) == 409
    assert get_pr()["paid_amount"] == Decimal("40000")


def test_reject_replay_and_opposite(finance_db):
    put_pr()
    svc = make_service()
    sub = submit(svc)
    review(svc, sub["submissionId"], approve=False)
    assert review(svc, sub["submissionId"], approve=False)["replayed"] is True
    with pytest.raises(HTTPException) as e:
        review(svc, sub["submissionId"], approve=True)
    assert code(e) == 409
    assert get_pr()["payment_status"] == "pending"


def test_review_that_lost_the_race_is_a_replay_and_counts_once(finance_db, monkeypatch):
    """Deterministic interleaving: admin A read the submission as pending, admin B approves first, then A's
    transaction runs, is cancelled, re-reads (strongly consistent) and sees the same decision: replayed."""
    put_pr(total="100000", allow=True, max_installments=3)
    put_bank(finance_db)
    svc = make_service()
    sub = submit(svc, amount="40000", bank="bac_1")
    rival = {}
    interleave_before_commit(monkeypatch, payment_request_service,
                             lambda: rival.update(review(svc, sub["submissionId"])))
    late = review(svc, sub["submissionId"])
    assert rival["replayed"] is False and late["replayed"] is True
    assert late["paymentRequest"]["paidAmount"] == 40000
    assert get_pr()["paid_amount"] == Decimal("40000")
    assert len(BankAdjustmentRepo().table.scan()["Items"]) == 1


def test_review_that_lost_the_race_with_the_opposite_decision_is_a_409(finance_db, monkeypatch):
    put_pr(total="100000", allow=True, max_installments=3)
    put_bank(finance_db)
    svc = make_service()
    sub = submit(svc, amount="40000", bank="bac_1")
    interleave_before_commit(monkeypatch, payment_request_service, lambda: review(svc, sub["submissionId"]))
    with pytest.raises(HTTPException) as e:
        review(svc, sub["submissionId"], approve=False)
    assert code(e) == 409 and "already approved" in e.value.detail
    assert get_pr()["paid_amount"] == Decimal("40000")
    assert len(BankAdjustmentRepo().table.scan()["Items"]) == 1


@moto_threads
def test_two_concurrent_reviews_any_valid_outcome(finance_db):
    """Real threads. Valid on DynamoDB: one does the work and the other replays or gets a 409 ("changed meanwhile"
    when its cancelled transaction collided with one still in flight), or BOTH are cancelled with a 409 and nothing
    is written. Never: two approvals counted, paid over the total, two bank adjustments."""
    put_pr(total="100000", allow=True, max_installments=3)
    put_bank(finance_db)
    svc = make_service()
    sub = submit(svc, amount="40000", bank="bac_1")
    outcomes, barrier = [], threading.Barrier(2)

    def go():
        barrier.wait()
        try:
            outcomes.append(review(svc, sub["submissionId"])["replayed"])
        except HTTPException as exc:
            outcomes.append(exc.status_code)

    threads = [threading.Thread(target=go) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert all(o in (False, True, 409) for o in outcomes), outcomes
    did_the_work = outcomes.count(False)
    assert did_the_work in (0, 1) and (True not in outcomes or did_the_work == 1)
    expected_paid = Decimal("40000") if did_the_work else Decimal("0")
    assert get_pr().get("paid_amount", Decimal("0")) == expected_paid
    assert len(BankAdjustmentRepo().table.scan()["Items"]) == did_the_work
    stored = svc.submissions.get(sub["submissionId"], ACC)
    assert stored["status"] == ("approved" if did_the_work else "pending_review")


def test_stale_second_reviewer_conflicts_without_double_counting(finance_db, monkeypatch):
    """The second admin read request and submission before the first approval landed: its transaction fails."""
    put_pr(total="100000", allow=True, max_installments=3)
    svc = make_service()
    sub = submit(svc, amount="40000")
    stale_pr = svc.repo.get("pr1", ACC)
    stale_sub = svc.submissions.get(sub["submissionId"], ACC)
    review(svc, sub["submissionId"])  # the first admin wins

    real_pr_get, real_sub_get = svc.repo.get, svc.submissions.get
    served = {"pr": False, "sub": False}

    def pr_get(*args, **kwargs):
        if not served["pr"]:
            served["pr"] = True
            return dict(stale_pr)
        return real_pr_get(*args, **kwargs)

    def sub_get(*args, **kwargs):
        if not served["sub"]:
            served["sub"] = True
            return dict(stale_sub)
        return real_sub_get(*args, **kwargs)

    monkeypatch.setattr(svc.repo, "get", pr_get)
    monkeypatch.setattr(svc.submissions, "get", sub_get)
    out = review(svc, sub["submissionId"])
    assert out["replayed"] is True  # the transaction conflicted, the re-read showed the same decision
    assert get_pr()["paid_amount"] == Decimal("40000")

    # same stale view but the opposite decision: 409
    served.update(pr=False, sub=False)
    with pytest.raises(HTTPException) as e:
        review(svc, sub["submissionId"], approve=False)
    assert code(e) == 409


def test_review_when_the_total_dropped_below_the_paid_plus_abono_is_a_409(finance_db):
    """An OLD submission (it carries the player's amount) that no longer fits the balance: 409, reject instead."""
    put_pr(total="100000", allow=True, max_installments=3)
    svc = make_service()
    sub = submit(svc)
    svc.submissions.table.update_item(Key={"id": sub["submissionId"]}, UpdateExpression="SET amount = :a",
                                      ExpressionAttributeValues={":a": Decimal("90000")})
    from repositories.ddb_session import payment_request_table
    payment_request_table().update_item(Key={"id": "pr1"}, UpdateExpression="SET user_price = :p",
                                        ExpressionAttributeValues={":p": Decimal("50000")})
    with pytest.raises(HTTPException) as e:
        review(svc, sub["submissionId"])
    assert code(e) == 409
    with pytest.raises(HTTPException) as e:  # a typed amount that does not fit the balance is a 422
        review(svc, sub["submissionId"], amount="90000")
    assert code(e) == 422
    review(svc, sub["submissionId"], approve=False)  # rejecting is still possible
    assert get_pr()["payment_status"] == "pending"


def test_submission_must_belong_to_the_payment_request(finance_db):
    put_pr("pr1")
    put_pr("pr2", user=PAYEE)
    svc = make_service()
    sub = submit(svc, pr_id="pr2")
    with pytest.raises(HTTPException) as e:
        review(svc, sub["submissionId"], pr_id="pr1")
    assert code(e) == 404
    with pytest.raises(HTTPException) as e:
        review(svc, "sub_nope")
    assert code(e) == 404


def test_a_category_admin_can_credit_a_bank_account_of_another_category(finance_db):
    # Changed 2026-11-18 (finance is club-wide): crediting a bank account of another workspace needed admin of THAT
    # workspace (403). Now being admin of a category of the club is enough; a non-admin is still refused (403)
    # before anything is written.
    put_pr(total="100000")
    put_bank(finance_db, "bac_other_ws", workspace_id="ws_other")
    sub = submit(make_service(), bank="bac_other_ws")
    stranger = make_service(membership=FakeMembership({(ADMIN, WS): "user"}))
    with pytest.raises(HTTPException) as e:
        review(stranger, sub["submissionId"])
    assert code(e) == 403
    assert get_pr()["payment_status"] == "approval_pending" and "paid_amount" not in get_pr()
    assert stranger.submissions.get(sub["submissionId"], ACC)["status"] == "pending_review"
    assert BankAdjustmentRepo().table.scan()["Items"] == []

    review(make_service(), sub["submissionId"])  # ADMIN is admin of WS only: allowed now
    [adj] = BankAdjustmentRepo().table.scan()["Items"]
    assert adj["bank_account_id"] == "bac_other_ws"


def test_admin_can_choose_or_override_the_account_at_review(finance_db):
    put_pr(total="100000")
    put_bank(finance_db, "bac_1")
    put_bank(finance_db, "bac_2")
    svc = make_service()
    sub = submit(svc, bank="bac_1")
    review(svc, sub["submissionId"], bank="bac_2")
    adj = BankAdjustmentRepo().get(f"adj_pr_pr1_{sub['submissionId']}", ACC)
    assert adj["bank_account_id"] == "bac_2"
    assert svc.submissions.get(sub["submissionId"], ACC)["bank_account_id"] == "bac_2"


def test_approving_without_any_account_creates_no_adjustment(finance_db):
    put_pr(total="100000")
    svc = make_service()
    sub = submit(svc)
    review(svc, sub["submissionId"])
    assert get_pr()["payment_status"] == "paid"
    assert BankAdjustmentRepo().table.scan()["Items"] == []


def test_inactive_or_missing_account_at_review_is_422_and_writes_nothing(finance_db):
    put_pr(total="100000")
    put_bank(finance_db, "bac_1")
    svc = make_service()
    sub = submit(svc, bank="bac_1")
    from repositories.ddb_session import bank_account_table
    bank_account_table().update_item(Key={"id": "bac_1"}, UpdateExpression="SET is_active = :f",
                                     ExpressionAttributeValues={":f": False})
    with pytest.raises(HTTPException) as e:
        review(svc, sub["submissionId"])
    assert code(e) == 422
    assert get_pr()["payment_status"] == "approval_pending"
    review(svc, sub["submissionId"], approve=False)  # reject needs no account


def test_a_failing_adjustment_rolls_back_submission_and_counter(finance_db):
    put_pr(total="100000")
    put_bank(finance_db)
    svc = make_service()
    sub = submit(svc, bank="bac_1")
    # a stray adjustment already holds the deterministic id: the whole transaction must fail
    BankAdjustmentRepo().create({"id": f"adj_pr_pr1_{sub['submissionId']}", "account_id": ACC,
                                 "bank_account_id": "bac_1", "amount": Decimal("1")})
    with pytest.raises(HTTPException) as e:
        review(svc, sub["submissionId"])
    assert code(e) == 409
    assert svc.submissions.get(sub["submissionId"], ACC)["status"] == "pending_review"
    assert get_pr()["payment_status"] == "approval_pending" and "paid_amount" not in get_pr()


def test_notifier_failures_never_block_the_money_path(finance_db):
    class Boom(FakeNotifier):
        def payment_updated(self, **kw):
            raise RuntimeError("courier down")

    put_pr(total="100000")
    svc = make_service(notifier=Boom())
    sub = submit(svc)
    review(svc, sub["submissionId"])
    assert get_pr()["payment_status"] == "paid"


# ------------------------------------------------------------------ admin sets the amount (the production case)
def test_player_transfers_50k_of_a_200k_request_and_the_admin_approves_50k(finance_db):
    """The real case: 3 installments on 200000, the player paid 50000. The receipt carries no amount."""
    put_pr(total="200000", allow=True, max_installments=3, order_id="ord1")
    put_bank(finance_db)
    orders = FakeOrderRepo()
    svc = make_service(order_repo=orders)
    out = submit(svc, bank="bac_1")
    res = review(svc, out["submissionId"], amount="50000")
    raw = get_pr()
    assert raw["paid_amount"] == Decimal("50000") and raw["payment_status"] == "partial"
    assert raw["has_reviewed_payments"] is True and orders.transitions == []
    stored = svc.submissions.get(out["submissionId"], ACC)
    assert stored["status"] == "approved" and stored["amount"] == Decimal("50000")
    adj = BankAdjustmentRepo().get(f"adj_pr_pr1_{out['submissionId']}", ACC)
    assert adj["amount"] == Decimal("50000")  # the bank account is credited with what the admin confirmed
    assert res["paymentRequest"]["paidAmount"] == 50000
    assert res["paymentRequest"]["submissions"][0]["amount"] == 50000


def test_admin_amount_overrides_the_amount_of_an_old_submission(finance_db):
    put_pr(total="100000", allow=True, max_installments=3)
    svc = make_service()
    sub = submit(svc)
    svc.submissions.table.update_item(Key={"id": sub["submissionId"]}, UpdateExpression="SET amount = :a",
                                      ExpressionAttributeValues={":a": Decimal("100000")})  # what the old form sent
    review(svc, sub["submissionId"], amount="50000")
    assert get_pr()["paid_amount"] == Decimal("50000")
    assert svc.submissions.get(sub["submissionId"], ACC)["amount"] == Decimal("50000")


def test_old_submission_with_amount_still_approves_without_sending_one(finance_db):
    """Old web build / old rows: review without `amount` keeps using the stored amount."""
    put_pr(total="100000", allow=True, max_installments=3)
    svc = make_service()
    sub = submit(svc)
    svc.submissions.table.update_item(Key={"id": sub["submissionId"]}, UpdateExpression="SET amount = :a",
                                      ExpressionAttributeValues={":a": Decimal("40000")})
    detail = svc.get_detail("pr1", ACC, viewer_is_admin=True)
    assert detail["submissions"][0]["amount"] == 40000  # the admin form can preload it
    review(svc, sub["submissionId"])
    assert get_pr()["paid_amount"] == Decimal("40000") and get_pr()["payment_status"] == "partial"


def test_replay_with_another_amount_is_a_409_and_with_the_same_amount_is_a_noop(finance_db):
    put_pr(total="100000", allow=True, max_installments=3)
    put_bank(finance_db)
    svc = make_service()
    sub = submit(svc, bank="bac_1")
    review(svc, sub["submissionId"], amount="30000")
    assert review(svc, sub["submissionId"], amount="30000")["replayed"] is True
    assert review(svc, sub["submissionId"])["replayed"] is True  # no amount: the same decision
    with pytest.raises(HTTPException) as e:
        review(svc, sub["submissionId"], amount="40000")
    assert code(e) == 409 and "30000" in e.value.detail
    assert get_pr()["paid_amount"] == Decimal("30000")
    assert len(BankAdjustmentRepo().table.scan()["Items"]) == 1


def test_reject_ignores_an_amount_and_does_not_store_it(finance_db):
    put_pr(total="100000", allow=True, max_installments=3)
    svc = make_service()
    sub = submit(svc)
    res = svc.review_payment("pr1", ACC, reviewer_id=ADMIN, submission_id=sub["submissionId"], approve=False,
                             amount=Decimal("999999999"))
    assert res["decision"] == "rejected"
    assert svc.submissions.get(sub["submissionId"], ACC)["amount"] is None
    assert get_pr()["payment_status"] == "pending" and "paid_amount" not in get_pr()


def test_admin_that_lost_the_race_with_another_amount_is_a_409_and_counts_only_the_winner(finance_db, monkeypatch):
    """Deterministic interleaving (no threads): admin A (30000) read the submission as pending, admin B approves
    it for 40000 first, then A's transaction runs, is cancelled and its strongly-read-back state shows an approval
    for another amount: 409. Only B's amount is counted."""
    from services import payment_request_service

    put_pr(total="100000", allow=True, max_installments=3)
    svc = make_service()
    sub = submit(svc)
    real, state = payment_request_service.transact_write, {"fired": False}

    def transact_write(items):
        if not state["fired"]:
            state["fired"] = True  # disarm first: the rival's own transaction must go through
            review(svc, sub["submissionId"], amount="40000")
        return real(items)

    monkeypatch.setattr(payment_request_service, "transact_write", transact_write)
    with pytest.raises(HTTPException) as e:
        review(svc, sub["submissionId"], amount="30000")
    assert code(e) == 409
    stored = svc.submissions.get(sub["submissionId"], ACC)
    assert stored["status"] == "approved" and stored["amount"] == Decimal("40000")
    assert get_pr()["paid_amount"] == Decimal("40000")


@moto_threads
def test_two_admins_approving_different_amounts_any_valid_outcome(finance_db):
    """Real threads. DynamoDB may let one admin win (the other is told it was approved for another amount, or that
    the request changed meanwhile) or cancel BOTH (two 409s, nothing written). Never two amounts counted."""
    put_pr(total="100000", allow=True, max_installments=3)
    svc = make_service()
    sub = submit(svc)
    outcomes, barrier = [], threading.Barrier(2)

    def go(amount):
        barrier.wait()
        try:
            outcomes.append(review(svc, sub["submissionId"], amount=amount)["replayed"])
        except HTTPException as exc:
            outcomes.append(exc.status_code)

    threads = [threading.Thread(target=go, args=(a,)) for a in ("30000", "40000")]
    [t.start() for t in threads]
    [t.join() for t in threads]
    wins = outcomes.count(False)
    assert wins in (0, 1) and outcomes.count(409) == 2 - wins  # the amounts differ: nobody can "replay"
    stored = svc.submissions.get(sub["submissionId"], ACC)
    if wins:
        assert stored["status"] == "approved" and stored["amount"] in (Decimal("30000"), Decimal("40000"))
        assert get_pr()["paid_amount"] == stored["amount"]
    else:  # both cancelled: nothing written at all
        assert stored["status"] == "pending_review" and "paid_amount" not in get_pr()


def test_admin_amount_decimal_is_exact(finance_db):
    put_pr(total="0.30", allow=True, max_installments=5)
    svc = make_service()
    a = submit(svc)
    review(svc, a["submissionId"], amount=0.1)  # JSON numbers arrive as floats
    b = submit(svc, files=("r2.png",))
    review(svc, b["submissionId"], amount=0.2)
    assert get_pr()["paid_amount"] == Decimal("0.30") and get_pr()["payment_status"] == "paid"


def test_overdue_request_stays_overdue_after_the_admin_sets_a_partial_amount(finance_db):
    put_pr(total="100000", allow=True, max_installments=3, status="overdue")
    svc = make_service()
    a = submit(svc)
    review(svc, a["submissionId"], amount="50000")
    assert get_pr()["payment_status"] == "overdue" and get_pr()["paid_amount"] == Decimal("50000")


def test_admin_amount_with_more_than_two_decimals_is_a_specific_422_and_writes_nothing(finance_db):
    put_pr(total="100000", allow=True, max_installments=3)
    svc = make_service()
    a = submit(svc)
    with pytest.raises(HTTPException) as err:
        review(svc, a["submissionId"], amount="1000.505")
    assert err.value.status_code == 422
    assert err.value.detail == "amount can have at most 2 decimals"
    assert get_pr()["payment_status"] == "approval_pending" and get_pr().get("paid_amount") in (None, Decimal("0"))
    review(svc, a["submissionId"], amount="1000.50")  # the submission is still pending and can be approved
    assert get_pr()["paid_amount"] == Decimal("1000.50")
