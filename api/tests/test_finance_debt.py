from decimal import Decimal

from core.finance_debt import OPEN_STATES, debt_by_user, outstanding


def row(status, total, paid=None, user="u1"):
    r = {"id": f"{status}{total}", "user_id": user, "payment_status": status, "user_price": Decimal(total)}
    if paid is not None:
        r["paid_amount"] = Decimal(paid)
    return r


def test_open_states():
    assert set(OPEN_STATES) == {"pending", "overdue", "partial", "approval_pending"}


def test_outstanding_subtracts_paid_and_ignores_closed():
    assert outstanding(row("pending", "1000")) == Decimal("1000")
    assert outstanding(row("partial", "1000", "400")) == Decimal("600")
    assert outstanding(row("overdue", "1000", "1200")) == Decimal("0")
    assert outstanding(row("paid", "1000")) == 0 and outstanding(row("canceled", "1000")) == 0


def test_debt_by_user_sums_and_skips_rows_without_user():
    rows = [row("pending", "1000"), row("partial", "500", "100"), row("pending", "7", user="u2"),
            {"id": "x", "payment_status": "pending", "user_price": Decimal("9")}]
    assert debt_by_user(rows) == {"u1": Decimal("1400"), "u2": Decimal("7")}
