"""Bursts: a transaction cancelled only by TransactionConflict (another one in flight on the same product or claim
item) is resent, never reported as out of stock. moto never produces TransactionConflict, so the client call is
replaced by a script that raises TransactionCanceledException with the given reasons, then the real call."""
import pytest
from botocore.exceptions import ClientError

from api.schemas.orders import OrderUpdate
from repositories.order_repo_ddb import TRANSIENT_RETRIES, is_transient
from services.order_rules import ShopError
from tests.shop.test_jersey_claims import ACC, Shop, db  # noqa: F401  (db is the moto fixture)


def cancelled(*codes):
    return ClientError({"Error": {"Code": "TransactionCanceledException", "Message": "cancelled"},
                        "CancellationReasons": [{"Code": c} for c in codes]}, "TransactWriteItems")


def scripted(shop, *failures):
    """The first calls raise `failures` in order; the next ones go to DynamoDB (moto). Returns the call log."""
    real = shop.repo._transact
    calls, pending = [], list(failures)

    def transact(items):
        calls.append(items)
        if pending:
            raise pending.pop(0)
        return real(items)

    shop.repo._transact = transact
    shop.repo._sleep = lambda seconds: calls.append(("sleep", seconds))
    return calls


def tx_calls(calls):
    return [c for c in calls if not (isinstance(c, tuple) and c[0] == "sleep")]


def test_409_details_carry_a_stable_marker_for_the_web():
    from api.orders import _http_error

    taken = _http_error(ShopError("jersey_conflict", "El número de camiseta 7 ya no está disponible"))
    busy = _http_error(ShopError("busy", "Hay mucha demanda"))
    stock = _http_error(ShopError("out_of_stock", "Stock insuficiente"))
    assert (taken.status_code, taken.detail.split(":")[0]) == (409, "JERSEY_TAKEN")
    assert (busy.status_code, busy.detail.split(":")[0]) == (409, "SHOP_BUSY")
    assert (stock.status_code, stock.detail) == (409, "Stock insuficiente")


def test_transient_codes():
    assert is_transient(["None", "TransactionConflict"])
    assert not is_transient(["None", "ConditionalCheckFailed", "TransactionConflict"])
    assert not is_transient(["None", "None"]) and not is_transient([])


def test_a_conflict_then_success_creates_the_order_once(db):
    shop = Shop()
    calls = scripted(shop, cancelled("None", "TransactionConflict", "None"))
    order = shop.buy("a", 7)
    assert len(tx_calls(calls)) == 2 and tx_calls(calls)[0] == tx_calls(calls)[1]  # the SAME transaction
    sleeps = [c[1] for c in calls if isinstance(c, tuple)]
    assert len(sleeps) == 1 and 0.02 <= sleeps[0] <= 0.08
    assert [o["id"] for o in shop.repo.list_all(ACC)] == [order.id]
    assert shop.claim(7)["order_ids"] == {order.id}


def test_repeated_conflicts_answer_the_retryable_message_not_out_of_stock(db):
    shop = Shop()
    calls = scripted(shop, *[cancelled("TransactionConflict", "None", "None")] * (TRANSIENT_RETRIES + 1))
    with pytest.raises(ShopError) as exc:
        shop.buy("a", 7)
    assert exc.value.kind == "busy" and "intenta de nuevo" in exc.value.message
    assert "Stock" not in exc.value.message
    assert len(tx_calls(calls)) == TRANSIENT_RETRIES + 1
    assert shop.repo.list_all(ACC) == [] and shop.claim(7) is None


def test_a_real_condition_failure_is_never_retried(db):
    shop = Shop()
    calls = scripted(shop, cancelled("None", "None", "ConditionalCheckFailed"))
    with pytest.raises(ShopError) as exc:
        shop.buy("a", 7)
    assert exc.value.kind == "jersey_conflict"
    assert len(tx_calls(calls)) == 1


def test_a_stock_failure_is_still_the_stock_message(db):
    shop = Shop()
    calls = scripted(shop, cancelled("None", "ConditionalCheckFailed", "TransactionConflict"))
    with pytest.raises(ShopError) as exc:
        shop.buy("a", 7)
    assert exc.value.kind == "out_of_stock" and "Stock" in exc.value.message
    assert len(tx_calls(calls)) == 1


def test_a_cancel_that_collides_on_a_claim_is_retried(db):
    shop = Shop()
    order = shop.buy("a", 7)
    calls = scripted(shop, cancelled("None", "None", "TransactionConflict"))
    shop.svc.update_order(order.id, ACC, OrderUpdate(status="cancelled"))
    assert len(tx_calls(calls)) == 2
    assert shop.claim(7) is None
    assert shop.repo.get_by_id(order.id, ACC)["status"] == "cancelled"


def test_a_cancel_that_keeps_colliding_answers_busy_not_status_changed(db):
    shop = Shop()
    order = shop.buy("a", 7)
    scripted(shop, *[cancelled("None", "None", "TransactionConflict")] * 3)
    with pytest.raises(ShopError) as exc:
        shop.svc.update_order(order.id, ACC, OrderUpdate(status="cancelled"))
    assert exc.value.kind == "busy"
    assert shop.claim(7)["order_ids"] == {order.id}  # nothing released, the order still pending
    assert shop.repo.get_by_id(order.id, ACC)["status"] == "pending"


def test_a_status_condition_failure_on_cancel_is_not_retried(db):
    shop = Shop()
    order = shop.buy("a", 7)
    calls = scripted(shop, cancelled("ConditionalCheckFailed", "None", "None"))
    with pytest.raises(ShopError) as exc:
        shop.svc.update_order(order.id, ACC, OrderUpdate(status="cancelled"))
    assert exc.value.kind == "conflict"
    assert len(tx_calls(calls)) == 1
