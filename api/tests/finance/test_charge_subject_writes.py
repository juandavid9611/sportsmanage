"""Every new charge carries its subject; relinking moves it; responses do not change; the kill switch works."""
from decimal import Decimal

import pytest

from api.schemas.payments import BulkPutPaymentRequest
from core.charge_subject import SUBJECT_FIELDS
from repositories.finance_tournament_repo_ddb import FinanceTournamentRepo
from tests.finance.finance_tournament_support import put_tournament
from tests.finance.installments_support import ACC, PAYEE, WS, get_pr, make_service, put_pr


def bulk(**overrides):
    base = dict(createDate="2026-11-24", dueDate="2026-12-24", concept="Mensualidad", description="d",
                category="monthly", group=WS, userPrice=Decimal("1000"),
                paymentRequestTo=[{"id": PAYEE, "name": "Jugador", "email": "j@example.com"}])
    base.update(overrides)
    return BulkPutPaymentRequest(**base)


@pytest.fixture
def svc(finance_db, monkeypatch):
    monkeypatch.delenv("CHARGE_SUBJECT_WRITES", raising=False)
    service = make_service()
    service.tournaments = FinanceTournamentRepo()
    put_tournament("ftn_a")
    put_tournament("ftn_b")
    return service


def created(svc, **kw):
    subject = kw.pop("subject", None)
    out = svc.bulk_create(bulk(**kw), ACC, subject=subject)
    return out[0], get_pr(out[0]["id"])


def test_manual_charge(svc):
    out, row = created(svc)
    assert row["subject_type"] == "manual" and "subject_key" not in row
    assert not set(SUBJECT_FIELDS) & set(out)  # the response is unchanged


def test_finance_tournament_charge(svc):
    _, row = created(svc, tournamentId="ftn_a")
    assert (row["subject_type"], row["subject_id"], row["subject_key"]) == (
        "finance_tournament", "ftn_a", "finance_tournament#ftn_a")
    assert row["tournament_id"] == "ftn_a"  # still written


def test_order_charge(svc):
    _, row = created(svc, orderId="o1", category="order")
    assert row["subject_key"] == "order#o1" and row["order_id"] == "o1"


def test_explicit_subject_for_card_fines(svc):
    _, row = created(svc, category="tournament_fine", reference="ev1", subject=("tournament", "t9"))
    assert row["subject_key"] == "tournament#t9"


def test_deterministic_item_id_path_also_writes_the_subject(svc):
    out = svc.bulk_create(bulk(tournamentId="ftn_a"), ACC, item_id="fixed1")
    assert get_pr("fixed1")["subject_key"] == "finance_tournament#ftn_a" and out


def test_get_and_list_do_not_expose_subject_fields(svc):
    out, _ = created(svc, tournamentId="ftn_a")
    assert not set(SUBJECT_FIELDS) & set(svc.get(out["id"], ACC))
    for row in svc.list_payment_requests(ACC):
        assert not set(SUBJECT_FIELDS) & set(row)


def test_relink_unlink_and_keep(svc):
    out, _ = created(svc, tournamentId="ftn_a")
    pid = out["id"]
    svc.update(pid, ACC, bulk(tournamentId="ftn_b"), updated_by="admin")
    assert get_pr(pid)["subject_key"] == "finance_tournament#ftn_b"
    svc.update(pid, ACC, bulk(concept="Otro"), updated_by="admin")  # tournamentId absent: keep
    assert get_pr(pid)["subject_key"] == "finance_tournament#ftn_b"
    svc.update(pid, ACC, bulk(tournamentId=""), updated_by="admin")  # unlink
    row = get_pr(pid)
    assert row["subject_type"] == "manual" and "subject_key" not in row and "tournament_id" not in row


def test_update_of_a_row_without_subject_and_without_link_change_writes_nothing_new(svc):
    put_pr("legacy")
    svc.update("legacy", ACC, bulk(concept="Otro"), updated_by="admin")
    assert "subject_type" not in get_pr("legacy")  # the backfill owns old rows


def test_kill_switch(svc, monkeypatch):
    """With writes off the stored row is exactly what the code stored before the subject existed: the row written
    with writes on, minus the subject attributes (ids and timestamps aside)."""
    volatile = {"id", "created_time", "createdAt", "updated_time", "updated_at"}

    def comparable(row, drop_subject=False):
        return {k: v for k, v in row.items()
                if k not in volatile and not (drop_subject and k in SUBJECT_FIELDS)}

    _, with_subject = created(svc, tournamentId="ftn_a")
    monkeypatch.setenv("CHARGE_SUBJECT_WRITES", "off")
    out, row = created(svc, tournamentId="ftn_a")
    assert not set(SUBJECT_FIELDS) & set(row)
    assert comparable(row) == comparable(with_subject, drop_subject=True)
    svc.update(out["id"], ACC, bulk(tournamentId="ftn_b"), updated_by="admin")
    after = get_pr(out["id"])
    assert not set(SUBJECT_FIELDS) & set(after)
    assert after["tournament_id"] == "ftn_b"



def test_unknown_subject_type_on_create_still_creates_the_charge(svc):
    out, row = created(svc, subject=("bogus", "x1"))
    assert out["id"] == row["id"]
    assert not set(SUBJECT_FIELDS) & set(row)


def test_stored_unknown_subject_type_on_unlink_still_updates(svc):
    from repositories.ddb_session import payment_request_table

    out, _ = created(svc, tournamentId="ftn_a")
    payment_request_table().update_item(
        Key={"id": out["id"]}, UpdateExpression="SET subject_type = :t, subject_id = :i",
        ExpressionAttributeValues={":t": "bogus", ":i": "x1"})
    svc.update(out["id"], ACC, bulk(tournamentId=""), updated_by="admin")
    row = get_pr(out["id"])
    assert "tournament_id" not in row
    assert row["subject_type"] == "bogus"  # untouched: the subject was skipped, the reconcile reports it
