"""`month=YYYY-MM` on GET /expenses (by expense_date) and GET /payment_requests/club (by due_date, else create_date).

Without the parameter both answer exactly what they always did; an invalid value is a 422.
"""
import pytest

from core.finance_month import month_bounds, month_key_of
from tests.finance.installments_support import put_pr
from tests.finance.test_club_payment_requests import FEM, MASTER, ids, make_client  # noqa: F401
from tests.finance.test_expenses_support import OTHER_WS, WS, build_client, env, make_expense  # noqa: F401

BAD_MONTHS = ["2026-13", "2026-00", "2026-5", "26-05", "2026-05-01", "may", " 2026-05", "2026-05\n", "2026-1a"]


# ------------------------------------------------------------------ helpers

@pytest.mark.parametrize("month,bounds", [
    ("2026-01", ("2026-01-01", "2026-01-31")),
    ("2026-02", ("2026-02-01", "2026-02-28")),
    ("2028-02", ("2028-02-01", "2028-02-29")),  # leap year
    ("2026-04", ("2026-04-01", "2026-04-30")),
    ("2026-12", ("2026-12-01", "2026-12-31")),
])
def test_month_bounds(month, bounds):
    assert month_bounds(month) == bounds


@pytest.mark.parametrize("bad", BAD_MONTHS + ["", None, 202605])
def test_month_bounds_rejects_garbage(bad):
    with pytest.raises(ValueError):
        month_bounds(bad)


def test_month_key_of():
    assert month_key_of("2026-05-10") == "2026-05"
    assert month_key_of("2026-05-31T23:59:59") == "2026-05"
    for unusable in (None, "", "garbage", "2026-13-01", 20260510):
        assert month_key_of(unusable) is None


# ------------------------------------------------------------------ expenses

def seed_expenses(env):
    rows = {}
    for key, day, ws in [("apr_last", "2026-04-30", WS), ("may_first", "2026-05-01", WS), ("may_mid", "2026-05-15", OTHER_WS),
                         ("may_last", "2026-05-31", WS), ("jun_first", "2026-06-01", WS), ("feb_leap", "2028-02-29", WS)]:
        rows[key] = make_expense(env, ws=ws, expense_date=day)["id"]
    return rows


def expense_ids(response):
    assert response.status_code == 200, response.text
    return {row["id"] for row in response.json()}


def test_expenses_only_the_requested_month_with_both_boundaries(env):
    rows = seed_expenses(env)
    client = build_client(env, user="u1")
    assert expense_ids(client.get("/expenses?month=2026-05")) == {rows["may_first"], rows["may_mid"], rows["may_last"]}
    assert expense_ids(client.get("/expenses?month=2026-04")) == {rows["apr_last"]}
    assert expense_ids(client.get("/expenses?month=2026-06")) == {rows["jun_first"]}
    assert expense_ids(client.get("/expenses?month=2028-02")) == {rows["feb_leap"]}
    assert expense_ids(client.get("/expenses?month=2026-07")) == set()


def test_expenses_month_combines_with_workspace_and_the_other_filters(env):
    rows = seed_expenses(env)
    client = build_client(env, user="u1")
    assert expense_ids(client.get(f"/expenses?month=2026-05&workspace_id={WS}")) == {rows["may_first"], rows["may_last"]}
    assert expense_ids(client.get(f"/expenses?month=2026-05&workspace_id={OTHER_WS}")) == {rows["may_mid"]}
    # the month is intersected with date_from / date_to, never widened by them
    assert expense_ids(client.get("/expenses?month=2026-05&date_from=2026-05-10")) == {rows["may_mid"], rows["may_last"]}
    assert expense_ids(client.get("/expenses?month=2026-05&date_to=2026-05-10")) == {rows["may_first"]}
    assert expense_ids(client.get("/expenses?month=2026-05&date_from=2026-06-01")) == set()


def test_expenses_month_keeps_rejected_where_they_were_and_the_tenant_check(env):
    rows = seed_expenses(env)
    foreign = make_expense(env, acct="acc2", expense_date="2026-05-10")["id"]
    client = build_client(env, user="u2")
    client.post(f"/expenses/{rows['may_mid']}/reject?workspace_id={OTHER_WS}", json={"reason": "no"})
    got = client.get("/expenses?month=2026-05").json()
    assert {r["id"] for r in got} == {rows["may_first"], rows["may_mid"], rows["may_last"]}  # rejected still listed, as today
    assert foreign not in {r["id"] for r in got}


def test_expenses_without_month_is_the_whole_history(env):
    rows = seed_expenses(env)
    assert expense_ids(build_client(env, user="u1").get("/expenses")) == set(rows.values())


@pytest.mark.parametrize("bad", BAD_MONTHS)
def test_expenses_invalid_month_is_422(env, bad):
    seed_expenses(env)
    assert build_client(env, user="u1").get("/expenses", params={"month": bad}).status_code == 422


def test_expenses_service_rejects_a_bad_month_too(env):
    from services.bank_account_service import FinanceError
    with pytest.raises(FinanceError) as err:
        env.expenses.list_expenses(None, "acc1", month="2026-13")
    assert err.value.status_code == 422


# ------------------------------------------------------------------ club payment requests

def seed_payments():
    put_pr("due_may_first", group=FEM, due="2026-05-01T00:00:00", created="2026-01-01")
    put_pr("due_may_last", group=MASTER, due="2026-05-31T23:59:59", created="2026-01-01")
    put_pr("due_apr_last", group=FEM, due="2026-04-30T00:00:00", created="2026-05-10")  # created in May, due in April
    put_pr("due_jun_first", group=FEM, due="2026-06-01", created="2026-05-10")
    put_pr("no_due_created_may", group=FEM, due=None, created="2026-05-12")
    put_pr("no_due_created_jun", group=FEM, due=None, created="2026-06-12")
    put_pr("junk_due_created_may", group=MASTER, due="garbage", created="2026-05-20")
    put_pr("no_dates", group=FEM, due=None, created="")
    put_pr("foreign", group="ws_acc2", account="acc2", due="2026-05-10T00:00:00")


def test_payments_only_the_requested_month_by_due_date_then_created(make_client):
    seed_payments()
    client = make_client("u_fem")
    assert ids(client.get("/payment_requests/club", params={"month": "2026-05"})) == [
        "due_may_first", "due_may_last", "junk_due_created_may", "no_due_created_may"]
    assert ids(client.get("/payment_requests/club", params={"month": "2026-04"})) == ["due_apr_last"]
    assert ids(client.get("/payment_requests/club", params={"month": "2026-06"})) == ["due_jun_first", "no_due_created_jun"]
    assert ids(client.get("/payment_requests/club", params={"month": "2026-07"})) == []


def test_payments_a_row_without_any_date_is_in_no_month_but_in_the_full_list(make_client):
    seed_payments()
    client = make_client("u_fem")
    assert "no_dates" in ids(client.get("/payment_requests/club"))
    for month in ("2026-01", "2026-05", "2026-06"):
        assert "no_dates" not in ids(client.get("/payment_requests/club", params={"month": month}))


def test_payments_month_combines_with_workspace_and_tournament(make_client):
    seed_payments()
    client = make_client("u_fem")
    assert ids(client.get("/payment_requests/club", params={"month": "2026-05", "workspace_id": MASTER})) == [
        "due_may_last", "junk_due_created_may"]
    assert ids(client.get("/payment_requests/club", params={"month": "2026-05", "workspace_id": FEM})) == [
        "due_may_first", "no_due_created_may"]
    assert ids(client.get("/payment_requests/club", params={"month": "2026-04", "workspace_id": MASTER})) == []
    # tenant: never rows of the other club, with or without the month
    assert "foreign" not in ids(client.get("/payment_requests/club", params={"month": "2026-05"}))
    assert ids(make_client("other_club", account="acc2").get("/payment_requests/club", params={"month": "2026-05"})) == ["foreign"]


def test_payments_month_keeps_the_response_shape_and_amounts(make_client):
    seed_payments()
    full = {r["id"]: r for r in make_client("u_fem").get("/payment_requests/club").json()}
    monthly = make_client("u_fem").get("/payment_requests/club", params={"month": "2026-05"}).json()
    assert monthly and all(row == full[row["id"]] for row in monthly)
    assert all(isinstance(row["totalAmount"], int) for row in monthly)


def test_payments_without_month_is_everything_of_the_club(make_client):
    seed_payments()
    assert len(ids(make_client("u_fem").get("/payment_requests/club"))) == 8  # all but the other club's


@pytest.mark.parametrize("bad", BAD_MONTHS)
def test_payments_invalid_month_is_422(make_client, bad):
    seed_payments()
    assert make_client("u_fem").get("/payment_requests/club", params={"month": bad}).status_code == 422
