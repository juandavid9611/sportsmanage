"""PaymentRequestService.debt_by_user: unpaid balance per user from the account's stored charges."""
from decimal import Decimal

from tests.finance.installments_support import ACC, make_service, put_pr


def _seed():
    put_pr("a1", user="u1", total="1000")
    put_pr("a2", user="u1", total="500", paid="100", status="partial")
    put_pr("a3", user="u1", total="900", status="paid")
    put_pr("b1", user="u2", total="7", status="overdue")
    put_pr("x1", user="u1", total="5000", account="acc2")  # another club


def test_debt_by_user_is_scoped_to_the_account(finance_db):
    _seed()
    assert make_service().debt_by_user(ACC) == {"u1": Decimal("1400"), "u2": Decimal("7")}
    assert make_service().debt_by_user("acc2") == {"u1": Decimal("5000")}


def test_debt_by_user_filters_by_user_ids(finance_db):
    _seed()
    svc = make_service()
    assert svc.debt_by_user(ACC, ["u2", "nobody"]) == {"u2": Decimal("7")}
    assert svc.debt_by_user(ACC, []) == {}
