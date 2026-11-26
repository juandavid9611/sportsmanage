"""Sequential shop order codes per club ("001", "002", ...) with real DynamoDB semantics (moto)."""
from concurrent.futures import ThreadPoolExecutor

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


def test_concurrent_orders_never_share_a_number(repo):
    """Atomic `ADD`, not read-then-write: 40 orders taking a number at once get 40 different consecutive ones."""
    with ThreadPoolExecutor(max_workers=8) as pool:
        numbers = list(pool.map(lambda _: repo.new_order_number("acc1"), range(40)))
    assert len(set(numbers)) == 40
    assert sorted(numbers) == [format_order_number(n) for n in range(1, 41)]
    assert repo.new_order_number("acc1") == "041"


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
