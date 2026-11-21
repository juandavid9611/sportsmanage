"""Optional club tournament links: payment requests (`tournamentId`) and expenses (`tournament_id`,
`tournament_line_id`). Stored as plain attributes (no index); without them everything behaves as before."""
from decimal import Decimal

import pytest

from api.schemas.expenses import UpdateExpense
from api.schemas.payments import BulkPutPaymentRequest
from repositories.club_tournament_repo_ddb import ClubTournamentRepo
from services.bank_account_service import FinanceError
from tests.finance.installments_support import ACC, PAYEE, WS, get_pr, make_service, put_pr
from tests.finance.test_expenses_support import FOREIGN_WS, approved_expense, build_env, make_expense
from tests.finance.tournament_budget_support import TRN, put_tournament

LINE = {"id": "tbl_dt", "name": "DT", "category": "Entrenador", "amount": Decimal("1000000"), "per_player": False}


@pytest.fixture
def tournaments(finance_db):
    put_tournament(budget={"price_per_player": Decimal("200000"), "currency": "COP", "revision": 1,
                           "lines": [LINE]})
    put_tournament("trn2", name="Ascenso")
    put_tournament("foreign", account="acc2", workspace=FOREIGN_WS)
    return ClubTournamentRepo()


# ── payment requests ───────────────────────────────────────────────────────────

@pytest.fixture
def prs(tournaments):
    return make_service()


def _bulk(**overrides):
    data = dict(createDate="2026-11-20T10:00:00", dueDate="2026-12-15T23:59:59", concept="Torneo Lichi Cup",
                description="", category="Torneos", group=WS, userPrice=Decimal("200000"),
                paymentRequestTo=[{"id": PAYEE, "name": "Jugador", "email": "j@example.com"}])
    data.update(overrides)
    return BulkPutPaymentRequest(**data)


def test_create_with_tournament_stores_and_returns_it(prs):
    prs.tournaments = ClubTournamentRepo()
    [created] = prs.bulk_create(_bulk(tournamentId=TRN), ACC)
    assert created["tournamentId"] == TRN
    assert get_pr(created["id"])["tournament_id"] == TRN
    # the snake_case spelling is accepted too (like accountId / account_id)
    [other] = prs.bulk_create(BulkPutPaymentRequest(**{**_bulk().model_dump(exclude_none=True), "tournament_id": "trn2"}), ACC)
    assert other["tournamentId"] == "trn2"


def test_create_without_tournament_is_unchanged(prs):
    [created] = prs.bulk_create(_bulk(), ACC)  # works even without the tournaments collaborator wired
    assert created["tournamentId"] is None
    assert "tournament_id" not in get_pr(created["id"])


@pytest.mark.parametrize("tournament_id", ["missing", "foreign"])
def test_create_with_unknown_or_foreign_tournament_is_422_and_writes_nothing(prs, tournament_id):
    from fastapi import HTTPException

    prs.tournaments = ClubTournamentRepo()
    with pytest.raises(HTTPException) as err:
        prs.bulk_create(_bulk(tournamentId=tournament_id), ACC)
    assert err.value.status_code == 422
    assert prs.list_payment_requests(ACC) == []


def test_old_rows_answer_tournament_id_none_and_list_filters_by_tournament(prs):
    put_pr("old")
    prs.tournaments = ClubTournamentRepo()
    [linked] = prs.bulk_create(_bulk(tournamentId=TRN), ACC)
    put_pr("foreign_pr", account="acc2")
    assert prs.get("old", ACC)["tournamentId"] is None
    assert [r["id"] for r in prs.list_payment_requests(ACC, tournament_id=TRN)] == [linked["id"]]
    assert prs.list_payment_requests("acc2", tournament_id=TRN) == []
    assert prs.list_payment_requests(ACC, tournament_id=TRN, group="other_ws") == []


def test_put_sets_changes_and_unlinks_the_tournament(prs):
    from fastapi import HTTPException

    put_pr("pr1")
    prs.tournaments = ClubTournamentRepo()
    edit = _bulk(concept="Mensualidad", userPrice=Decimal("100000"), createDate="2026-01-01",
                 dueDate="2999-01-01T00:00:00", description="d", category="monthly")
    prs.update("pr1", ACC, edit.model_copy(update={"tournamentId": TRN}), updated_by="admin")
    assert get_pr("pr1")["tournament_id"] == TRN
    prs.update("pr1", ACC, edit, updated_by="admin")  # absent = keep
    assert get_pr("pr1")["tournament_id"] == TRN
    with pytest.raises(HTTPException) as err:
        prs.update("pr1", ACC, edit.model_copy(update={"tournamentId": "foreign"}), updated_by="admin")
    assert err.value.status_code == 422 and get_pr("pr1")["tournament_id"] == TRN
    prs.update("pr1", ACC, edit.model_copy(update={"tournamentId": ""}), updated_by="admin")
    assert "tournament_id" not in get_pr("pr1")


# ── expenses ───────────────────────────────────────────────────────────────────

@pytest.fixture
def env(tournaments):
    env = build_env()
    env.expenses.tournaments = tournaments
    return env


def test_expense_with_tournament_and_line(env):
    exp = make_expense(env, tournament_id=TRN, tournament_line_id="tbl_dt")
    assert exp["tournament_id"] == TRN and exp["tournament_line_id"] == "tbl_dt"
    stored = env.expense_repo.get(exp["id"], ACC)
    assert stored["tournament_id"] == TRN and stored["tournament_line_id"] == "tbl_dt"
    only_tournament = make_expense(env, tournament_id="trn2")
    assert only_tournament["tournament_line_id"] is None


def test_expense_without_tournament_is_unchanged(env):
    exp = make_expense(env, tournament_id="  ", tournament_line_id="")  # blank = not sent (old clients)
    assert exp["tournament_id"] is None and exp["tournament_line_id"] is None
    assert "tournament_id" not in env.expense_repo.get(exp["id"], ACC)


@pytest.mark.parametrize("tournament_id, line_id, fragment", [
    ("missing", None, "does not exist"),
    ("foreign", None, "does not exist"),  # a tournament of another club
    (TRN, "tbl_nope", "not a line"),
    ("trn2", "tbl_dt", "not a line"),  # line of another tournament
    (None, "tbl_dt", "requires a tournament_id"),
])
def test_expense_tournament_validation(env, tournament_id, line_id, fragment):
    with pytest.raises(FinanceError) as err:
        make_expense(env, tournament_id=tournament_id, tournament_line_id=line_id)
    assert err.value.status_code == 422 and fragment in err.value.detail
    assert env.expenses.list_expenses(None, ACC) == []


def test_update_links_moves_and_unlinks_without_reapproval(env):
    exp = approved_expense(env)
    out = env.expenses.update(exp["id"], UpdateExpense(tournament_id=TRN, tournament_line_id="tbl_dt"), WS, ACC, "u1")
    assert out["tournament_line_id"] == "tbl_dt" and out["status"] == "aprobado"  # a label: no new approval
    moved = env.expenses.update(exp["id"], UpdateExpense(tournament_id="trn2"), WS, ACC, "u1")
    assert moved["tournament_id"] == "trn2" and moved["tournament_line_id"] is None  # changing tournament clears it
    with pytest.raises(FinanceError):
        env.expenses.update(exp["id"], UpdateExpense(tournament_line_id="tbl_dt"), WS, ACC, "u1")
    cleared = env.expenses.update(exp["id"], UpdateExpense(tournament_id=None), WS, ACC, "u1")
    assert cleared["tournament_id"] is None and cleared["status"] == "aprobado"
    untouched = env.expenses.update(exp["id"], UpdateExpense(detail="Otro detalle"), WS, ACC, "u1")
    assert untouched["tournament_id"] is None


def test_list_expenses_filters_by_tournament(env):
    a = make_expense(env, tournament_id=TRN)
    make_expense(env, tournament_id="trn2")
    make_expense(env)
    assert [e["id"] for e in env.expenses.list_expenses(None, ACC, tournament_id=TRN)] == [a["id"]]
    assert len(env.expenses.list_expenses(None, ACC)) == 3


def test_resending_a_link_whose_line_was_removed_is_a_no_op(env):
    from repositories.ddb_session import club_tournament_table

    exp = make_expense(env, tournament_id=TRN, tournament_line_id="tbl_dt")
    club_tournament_table().update_item(Key={"id": TRN}, UpdateExpression="SET #b.#l = :l",
                                        ExpressionAttributeNames={"#b": "budget", "#l": "lines"},
                                        ExpressionAttributeValues={":l": []})
    same = UpdateExpense(tournament_id=TRN, tournament_line_id="tbl_dt", detail="Editado")
    assert env.expenses.update(exp["id"], same, WS, ACC, "u1")["detail"] == "Editado"
    with pytest.raises(FinanceError):  # a NEW link to a line that does not exist is still rejected
        make_expense(env, tournament_id=TRN, tournament_line_id="tbl_dt")
