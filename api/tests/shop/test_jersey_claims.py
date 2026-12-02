"""Jersey number claims with real DynamoDB semantics (moto): conditional claims in the order transaction, the
release on cancel / refund / failed creation, reserved numbers and the read API."""
import boto3
import pytest
from moto import mock_aws

from api.schemas.orders import OrderCreate, OrderUpdate
from core.jersey_numbers import claim_id
from repositories.jersey_claims_ddb import JerseyClaimRepo, build_claim_update, build_reserved_put
from repositories.order_repo_ddb import JerseyConflictError, OrderRepo, build_create_transaction
from services.jersey_number_service import JerseyNumberService
from services.order_rules import ShopError
from services.order_service import OrderService
from tests.shop.test_combos import catalog, combo_product, full_selections
from tests.shop.test_order_service import BODY, FakeNotifier, FakePR, FakeS3

ACC, WS = "acc", "w1"
MEMBERS = {(ACC, WS): {"a", "b", "c", "c2"}, (ACC, "w2"): {"a"}, ("acc2", WS): {"z"}}


class Members:
    def is_active_member(self, user_id, account_id, workspace_id):
        return user_id in MEMBERS.get((account_id, workspace_id), set())


class Products:
    def __init__(self, items):
        self.items = items

    def get_by_id(self, pid, account_id):
        return self.items.get(pid)


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("ORDER_TABLE_NAME", "test-Order")
    monkeypatch.setenv("PRODUCT_TABLE_NAME", "test-Product")
    with mock_aws():
        resource = boto3.resource("dynamodb", region_name="us-west-2")
        resource.create_table(
            TableName="test-Order", BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"},
                                  {"AttributeName": "account_id", "AttributeType": "S"}],
            GlobalSecondaryIndexes=[{"IndexName": "account_id_index",
                                     "KeySchema": [{"AttributeName": "account_id", "KeyType": "HASH"}],
                                     "Projection": {"ProjectionType": "ALL"}}],
        )
        products = resource.create_table(
            TableName="test-Product", BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
            AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"},
                                  {"AttributeName": "sk", "AttributeType": "S"}],
        )
        for pid, available in (("full", 50), ("chaq", 5)):
            products.put_item(Item={"pk": f"PRODUCT#{pid}", "sk": "PRODUCT", "id": pid, "account_id": ACC,
                                    "publish": "published", "available": available, "total_sold": 0})
        monkeypatch.setattr("repositories.ddb_session.dynamodb", resource)
        yield resource


class Shop:
    def __init__(self, pr_fail=False):
        self.repo = OrderRepo()
        self.pr = FakePR(pr_fail)
        self.svc = OrderService(self.repo, self.pr, FakeNotifier(), Products({**catalog(), "full": combo_product()}),
                                Members(), FakeS3())
        self.claims = JerseyClaimRepo()
        self.reader = JerseyNumberService(self.claims, Members())

    def buy(self, user, *numbers, workspace=WS, account=ACC):
        lines = [{"productId": "full", "quantity": 1, "jerseyNumber": n,
                  "comboSelections": full_selections(uniforme={"size": "M", "color": "Manga larga", "name": "X"})}
                 for n in numbers]
        payload = OrderCreate.model_validate({**BODY, "workspaceId": workspace, "shipping": 0, "items": lines})
        return self.svc.create_order(payload, account, user)

    def claim(self, number, workspace=WS, account=ACC):
        return self.repo.table.get_item(Key={"id": claim_id(account, workspace, number)},
                                        ConsistentRead=True).get("Item")

    def statuses(self, user, workspace=WS, account=ACC):
        return {r["number"]: r["status"] for r in self.reader.numbers(account, workspace, user)}

    def reserve(self, number, *user_ids, workspace=WS):
        op = build_reserved_put(self.repo.table.name, ACC, workspace, number, list(user_ids))
        self.repo.table.put_item(Item=op["Item"], ConditionExpression=op["ConditionExpression"])

    def stock(self, pid="full"):
        return int(self.repo._product_table.get_item(Key={"pk": f"PRODUCT#{pid}", "sk": "PRODUCT"})["Item"]["available"])


def conflict(fn):
    with pytest.raises(ShopError) as exc:
        fn()
    assert exc.value.kind == "jersey_conflict"
    return exc.value


# ── claims ────────────────────────────────────────────────────────────────────

def test_a_free_number_goes_to_the_first_buyer_and_the_second_gets_a_conflict(db):
    shop = Shop()
    order = shop.buy("a", 7)
    claim = shop.claim(7)
    assert (claim["state"], claim["owner_user_id"], claim["order_ids"]) == ("taken", "a", {order.id})
    assert "account_id" not in claim and claim["account"] == ACC and claim["workspace"] == WS
    err = conflict(lambda: shop.buy("b", 7))
    assert "7" in err.message
    assert shop.claim(7)["order_ids"] == {order.id}
    assert shop.stock() == 49  # the refused order took nothing


def test_two_buyers_at_the_same_instant_only_one_gets_the_number(db):
    """Both buyers read the number as free (the pre-check passes for both); the conditional claim in the create
    transaction lets only the first one through and cancels the whole second transaction."""
    shop = Shop()
    shop.repo.jersey_claims = lambda *a: {}  # both saw it free
    first = shop.buy("a", 7)
    conflict(lambda: shop.buy("b", 7))
    assert shop.claim(7)["order_ids"] == {first.id}
    assert [o["customer"]["id"] for o in shop.repo.list_all(ACC)] == ["a"]  # no order for the loser
    assert shop.stock() == 49


def test_repo_level_race_two_transactions_built_from_the_same_state(db):
    repo = OrderRepo()
    tx_a = build_create_transaction(repo.table.name, repo._product_table.name,
                                    {"id": "oa", "account_id": ACC}, ACC, {"full": 1},
                                    {"workspace_id": WS, "user_id": "a", "numbers": [7, 8]})
    repo._transact(tx_a)
    with pytest.raises(JerseyConflictError) as exc:
        repo.create_with_stock({"id": "ob", "account_id": ACC}, ACC, {"full": 1},
                               {"workspace_id": WS, "user_id": "b", "numbers": [3, 8]})
    assert exc.value.numbers == [8]
    assert repo.get_by_id("ob", ACC) is None and repo.jersey_claims(ACC, WS, [3]) == {}  # nothing of B written


def test_the_same_player_keeps_the_number_for_a_second_combo(db):
    shop = Shop()
    first = shop.buy("a", 7)
    second = shop.buy("a", 7)
    both = shop.buy("a", 7, 7)  # two combos with the same number in one order: one claim
    assert shop.claim(7)["order_ids"] == {first.id, second.id, both.id}


def test_a_reserved_number_is_only_for_its_owners(db):
    shop = Shop()
    shop.reserve(9, "c", "c2")
    conflict(lambda: shop.buy("a", 9))
    assert shop.claim(9)["state"] == "reserved"
    order = shop.buy("c2", 9)  # the second account of the same person
    claim = shop.claim(9)
    assert (claim["state"], claim["owner_user_id"], claim["order_ids"]) == ("taken", "c", {order.id})
    again = shop.buy("c", 9)  # the first account may still claim it: one claim
    assert shop.claim(9)["order_ids"] == {order.id, again.id}
    conflict(lambda: shop.buy("b", 9))


def test_the_same_number_in_another_workspace_is_independent(db):
    shop = Shop()
    shop.buy("b", 7)
    shop.buy("a", 7, workspace="w2")
    assert shop.claim(7, workspace="w2")["owner_user_id"] == "a"
    assert shop.claim(7)["owner_user_id"] == "b"


# ── release ───────────────────────────────────────────────────────────────────

def test_cancel_releases_and_the_last_order_frees_the_number(db):
    shop = Shop()
    first, second = shop.buy("a", 7), shop.buy("a", 7)
    shop.svc.update_order(first.id, ACC, OrderUpdate(status="cancelled"))
    assert shop.claim(7)["order_ids"] == {second.id}
    assert shop.svc.delete_order(second.id, ACC)  # delete = soft cancel
    assert shop.claim(7) is None
    assert shop.stock() == 50
    assert shop.buy("b", 7)  # free again


def test_refund_releases_too(db):
    shop = Shop()
    order = shop.buy("a", 7)
    shop.svc.update_order(order.id, ACC, OrderUpdate(status="paid"))
    assert shop.claim(7) is not None  # paid keeps it
    shop.svc.update_order(order.id, ACC, OrderUpdate(status="refunded"))
    assert shop.claim(7) is None


def test_a_released_reserved_number_goes_back_to_its_owner(db):
    shop = Shop()
    shop.reserve(9, "c", "c2")
    order = shop.buy("c", 9)
    shop.svc.delete_order(order.id, ACC)
    claim = shop.claim(9)
    assert (claim["state"], claim["owner_user_ids"], claim.get("order_ids")) == ("reserved", ["c", "c2"], None)
    conflict(lambda: shop.buy("a", 9))
    assert shop.buy("c2", 9)


def test_a_failed_charge_cancels_the_order_and_releases_the_number(db):
    shop = Shop(pr_fail=True)
    with pytest.raises(ShopError) as exc:
        shop.buy("a", 7)
    assert exc.value.kind == "payment_failed"
    assert shop.claim(7) is None
    assert [o["status"] for o in shop.repo.list_all(ACC)] == ["cancelled"]


def test_a_stock_conflict_leaves_no_claim(db):
    shop = Shop()
    shop.repo._product_table.update_item(Key={"pk": "PRODUCT#full", "sk": "PRODUCT"},
                                         UpdateExpression="SET available = :z", ExpressionAttributeValues={":z": 0})
    # the service's product read still says 50: the stock condition in the transaction is what fails
    with pytest.raises(ShopError) as exc:
        shop.buy("a", 7)
    assert exc.value.kind == "out_of_stock"
    assert shop.claim(7) is None and shop.repo.list_all(ACC) == []


def test_a_release_that_loses_a_race_is_re_read_and_retried(db):
    """Between the read of the claim and the cancel transaction another order of the owner joins the number: the
    stale delete fails its condition, the repo re-reads and removes only this order (the other order keeps it)."""
    shop = Shop()
    first = shop.buy("a", 7)
    stale = shop.repo.jersey_claims(ACC, WS, [7])
    second = shop.buy("a", 7)
    real = shop.repo.jersey_claims
    calls = []

    def first_stale(*args):
        calls.append(args)
        return stale if len(calls) == 1 else real(*args)

    shop.repo.jersey_claims = first_stale
    shop.svc.update_order(first.id, ACC, OrderUpdate(status="cancelled"))
    assert len(calls) == 2
    assert shop.claim(7)["order_ids"] == {second.id}


def test_an_old_order_without_numbers_cancels_as_before(db):
    shop = Shop()
    order = shop.svc.create_order(OrderCreate.model_validate(
        {**BODY, "shipping": 0, "items": [{"productId": "chaq", "quantity": 1, "size": "M"}]}), ACC, "a")
    assert shop.svc.delete_order(order.id, ACC)
    assert shop.stock("chaq") == 5


# ── read API ──────────────────────────────────────────────────────────────────

def test_the_board_shows_free_taken_reserved_and_mine_in_one_batch_get(db):
    shop = Shop()
    shop.reserve(9, "c", "c2")
    shop.reserve(10, "a")
    shop.buy("a", 7)
    shop.buy("b", 0, 99)
    calls = []
    client = shop.claims.table.meta.client
    real = client.batch_get_item

    def spy(**kwargs):
        calls.append(kwargs)
        return real(**kwargs)

    client.batch_get_item = spy
    try:
        mine = shop.statuses("a")
    finally:
        client.batch_get_item = real
    assert len(calls) == 1 and len(calls[0]["RequestItems"]["test-Order"]["Keys"]) == 100
    assert calls[0]["RequestItems"]["test-Order"]["ConsistentRead"] is True
    assert len(mine) == 100
    assert (mine[7], mine[10], mine[9], mine[0], mine[99], mine[1]) == (
        "mine", "mine", "reserved", "taken", "taken", "free")
    assert shop.statuses("c2")[9] == "mine"
    assert shop.statuses("b")[7] == "taken"


def test_the_board_never_says_whose(db):
    shop = Shop()
    shop.buy("a", 7)
    rows = shop.reader.numbers(ACC, WS, "b")
    assert all(set(r) == {"number", "status"} for r in rows)


def test_tenant_isolation(db):
    shop = Shop()
    shop.buy("a", 7)
    other = shop.repo.table
    other.put_item(Item={"id": claim_id("acc2", WS, 8), "claim_for": "shop-jersey", "account": "acc2",
                         "workspace": WS, "number": 8, "state": "taken", "owner_user_ids": ["z"],
                         "owner_user_id": "z", "order_ids": {"oz"}})
    assert shop.statuses("a")[8] == "free"  # another club's claims are never visible
    assert shop.statuses("z", account="acc2")[7] == "free"
    assert shop.statuses("z", account="acc2")[8] == "mine"


def test_only_active_members_of_the_workspace_read_the_board(db):
    shop = Shop()
    for user, workspace in (("b", "w2"), ("nobody", WS), ("a", "")):
        with pytest.raises(ShopError) as exc:
            shop.reader.numbers(ACC, workspace, user)
        assert exc.value.kind == "forbidden"


def test_claims_never_show_as_orders(db):
    shop = Shop()
    shop.reserve(9, "c")
    order = shop.buy("a", 7)
    assert [o["id"] for o in shop.repo.list_all(ACC)] == [order.id]  # no claim in the account index
    assert shop.repo.get_by_id(claim_id(ACC, WS, 7), ACC) is None  # nor through the tenant check
    assert shop.repo.get_by_id(claim_id(ACC, WS, 9), ACC) is None


def test_is_active_member_ignores_disabled_memberships():
    from services.membership_service import MembershipService

    class Repo:
        def get_user_account_memberships(self, user_id, account_id):
            return [{"workspace_id": "w1", "status": "active"}, {"workspace_id": "w2", "status": "disabled"},
                    {"workspace_id": "w3"}]

    svc = MembershipService(Repo())
    assert svc.is_active_member("u", ACC, "w1") and svc.is_active_member("u", ACC, "w3")
    assert not svc.is_active_member("u", ACC, "w2") and not svc.is_active_member("u", ACC, "w4")
    assert "w2" in svc.get_user_workspaces("u", ACC)  # the old helper lists it: the shop no longer uses it


def test_claim_update_is_valid_for_the_dynamodb_model(db):
    op = build_claim_update("test-Order", ACC, WS, 7, "a", "o1")["Update"]
    assert op["ConditionExpression"].startswith("attribute_not_exists(id) OR (contains(#own, :u)")
