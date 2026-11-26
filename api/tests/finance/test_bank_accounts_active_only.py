"""list_accounts(active_only=True) drops inactive bank accounts BEFORE reading their balances (two reads each)."""
from decimal import Decimal

from services.bank_account_service import BankAccountService


class Accounts:
    def list_by_account(self, account_id):
        return [{"id": "b1", "name": "Caja", "account_id": account_id, "opening_balance": Decimal("10")},
                {"id": "b2", "name": "Cerrada", "account_id": account_id, "is_active": False,
                 "opening_balance": Decimal("5")},
                {"id": "b3", "name": "Banco", "account_id": account_id, "is_active": True,
                 "opening_balance": Decimal("1")}]


class Moves:
    def __init__(self):
        self.read = []

    def list_by_bank_account(self, bank_id, account_id):
        self.read.append(bank_id)
        return []


def svc():
    adjustments, payments = Moves(), Moves()
    return BankAccountService(Accounts(), adjustments, payments, None, None), adjustments, payments


def test_active_only_skips_inactive_accounts_before_their_balance_reads():
    service, adjustments, payments = svc()
    rows = service.list_accounts(None, "acc1", active_only=True)
    assert [r["id"] for r in rows] == ["b3", "b1"] and [r["balance"] for r in rows] == [1, 10]
    assert sorted(adjustments.read) == ["b1", "b3"] and sorted(payments.read) == ["b1", "b3"]


def test_default_still_lists_every_account():
    service, adjustments, _ = svc()
    assert [r["id"] for r in service.list_accounts(None, "acc1")] == ["b3", "b1", "b2"]
    assert sorted(adjustments.read) == ["b1", "b2", "b3"]
