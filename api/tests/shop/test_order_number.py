"""Sequential shop order codes per club ("001", "002", ...) with real DynamoDB semantics (moto)."""
import boto3
import pytest
from moto import mock_aws

from repositories.order_repo_ddb import OrderRepo, format_order_number


@pytest.fixture
def repo(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("ORDER_TABLE_NAME", "test-Order")
    monkeypatch.setenv("PRODUCT_TABLE_NAME", "test-Product")  # OrderRepo also opens the product table
    with mock_aws():
        resource = boto3.resource("dynamodb", region_name="us-west-2")
        resource.create_table(
            TableName="test-Order",
            BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"},
                                  {"AttributeName": "account_id", "AttributeType": "S"}],
            GlobalSecondaryIndexes=[{
                "IndexName": "account_id_index",
                "KeySchema": [{"AttributeName": "account_id", "KeyType": "HASH"}],
                "Projection": {"ProjectionType": "ALL"},
            }],
        )
        monkeypatch.setattr("repositories.ddb_session.dynamodb", resource)
        yield OrderRepo()


def test_numbers_are_sequential_per_club(repo):
    assert [repo.new_order_number("acc1") for _ in range(3)] == ["001", "002", "003"]
    assert repo.new_order_number("acc2") == "001"  # each club has its own sequence
    assert repo.new_order_number("acc1") == "004"


def test_a_number_is_one_atomic_add_never_read_then_write(repo, monkeypatch):
    """Two orders at once never share a number because DynamoDB applies `ADD` atomically and returns the new value.
    moto is not thread-safe, so a threaded test here is flaky and proves nothing about DynamoDB; the guarantee is the
    shape of the call: a single update_item with ADD and UPDATED_NEW, and no separate read or put of the counter."""
    calls = []
    real = repo.table.update_item

    def spy(**kwargs):
        calls.append(kwargs)
        return real(**kwargs)

    monkeypatch.setattr(repo.table, "update_item", spy)
    monkeypatch.setattr(repo.table, "get_item", lambda **_: pytest.fail("the counter must not be read first"))
    monkeypatch.setattr(repo.table, "put_item", lambda **_: pytest.fail("the counter must not be overwritten"))
    numbers = [repo.new_order_number("acc1") for _ in range(40)]
    assert numbers == [format_order_number(n) for n in range(1, 41)]
    assert len(calls) == 40
    assert all(c["UpdateExpression"].startswith("ADD seq :one") and c["ReturnValues"] == "UPDATED_NEW" for c in calls)


def test_a_number_that_is_not_used_leaves_a_gap_and_is_never_reused(repo):
    """An order that fails after taking its number (stock conflict, charge failure) keeps the gap."""
    assert repo.new_order_number("acc1") == "001"
    # ... the order with 001 fails and is never written ...
    assert repo.new_order_number("acc1") == "002"


def test_the_counter_never_shows_as_an_order(repo):
    repo.new_order_number("acc1")
    assert repo.list_all("acc1") == []  # not in the account index (no account_id attribute)
    assert repo.get_by_id("order-counter#acc1", "acc1") is None  # nor through the tenant check


def test_format():
    assert [format_order_number(n) for n in (1, 42, 999, 1000)] == ["001", "042", "999", "1000"]
