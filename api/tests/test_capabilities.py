import pytest
from fastapi import HTTPException

from auth import ClubFinanceAdminChecker
from core.capabilities import FINANCE_MANAGE, capabilities_for, is_active_workspace_admin
from core.product import CLUB, TOURNAMENT
from services.finance_access import is_club_finance_admin

ACC = "a1"


def m(role="admin", status="active", workspace_id="ws1", account_id=ACC):
    row = {"role": role, "status": status, "workspace_id": workspace_id}
    if account_id is not None:
        row["account_id"] = account_id
    return row


def test_active_admin_of_one_workspace_manages_finance_in_a_club():
    assert FINANCE_MANAGE in capabilities_for(CLUB, [m()], ACC)


def test_coach_and_user_do_not():
    assert capabilities_for(CLUB, [m(role="coach")], ACC) == frozenset()
    assert capabilities_for(CLUB, [m(role="user")], ACC) == frozenset()


def test_disabled_admin_does_not():
    assert capabilities_for(CLUB, [m(status="disabled")], ACC) == frozenset()


def test_membership_without_workspace_does_not():
    assert capabilities_for(CLUB, [m(workspace_id=None)], ACC) == frozenset()


def test_membership_of_another_account_does_not():
    assert capabilities_for(CLUB, [m(account_id="other")], ACC) == frozenset()


def test_legacy_row_without_account_id_still_counts():
    assert is_active_workspace_admin(m(account_id=None), ACC) is True


def test_tournament_product_never_manages_club_finance():
    assert capabilities_for(TOURNAMENT, [m()], ACC) == frozenset()


class FakeMembershipService:
    def __init__(self, rows):
        self.rows = rows

    def get_user_account_memberships(self, user_id, account_id):
        return self.rows


@pytest.mark.parametrize("rows", [
    [m()], [m(role="coach")], [m(status="disabled")], [m(workspace_id=None)], [m(account_id="other")],
    [], [m(role="user"), m()],
])
def test_is_club_finance_admin_matches_the_capability(rows):
    svc = FakeMembershipService(rows)
    assert is_club_finance_admin(svc, "u1", ACC) == (FINANCE_MANAGE in capabilities_for(CLUB, rows, ACC))


class FakeAccountSvc:
    def __init__(self, account):
        self.account = account

    def get(self, account_id):
        return self.account


def call(account, rows, sub="u1"):
    return ClubFinanceAdminChecker()(
        account_id=ACC, user={"sub": sub}, account_svc=FakeAccountSvc(account),
        membership_service=FakeMembershipService(rows),
    )


def test_checker_allows_a_club_finance_admin():
    assert call({"id": ACC, "product": CLUB}, [m()]) is True


def test_checker_refuses_a_tournament_account_with_the_club_message():
    with pytest.raises(HTTPException) as exc:
        call({"id": ACC, "product": TOURNAMENT}, [m()])
    assert exc.value.status_code == 403
    assert exc.value.detail == "This feature is only available for club accounts."


def test_checker_refuses_a_non_admin_with_the_finance_message():
    with pytest.raises(HTTPException) as exc:
        call({"id": ACC, "product": CLUB}, [m(role="coach")])
    assert exc.value.status_code == 403
    assert exc.value.detail == "Finance is only available to admins of at least one category of the club."


def test_checker_refuses_an_unknown_account():
    with pytest.raises(HTTPException) as exc:
        call(None, [m()])
    assert exc.value.status_code == 403


def test_membership_row_without_status_counts_as_active():
    assert "finance:manage" in capabilities_for(CLUB, [{"role": "admin", "workspace_id": "ws1"}], "a1")


def test_membership_row_with_disabled_status_grants_nothing():
    rows = [{"role": "admin", "workspace_id": "ws1", "status": "disabled"}]
    assert "finance:manage" not in capabilities_for(CLUB, rows, "a1")
