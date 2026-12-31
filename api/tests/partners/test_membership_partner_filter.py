"""Partner users ("aliados") hold memberships in the club, but they are not its members: the club's listings (users
page, bulk charges, insights, public counts, workspace rosters) never see them. Real MembershipRepo on moto."""

import boto3
import pytest
from moto import mock_aws

from repositories.membership_repo_ddb import MembershipRepo
from services.membership_service import MembershipService


@pytest.fixture
def repo(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("MEMBERSHIPS_TABLE_NAME", "test-Memberships")
    with mock_aws():
        client = boto3.client("dynamodb", region_name="us-west-2")
        client.create_table(
            TableName="test-Memberships",
            BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": "PK", "KeyType": "HASH"}, {"AttributeName": "SK", "KeyType": "RANGE"}],
            AttributeDefinitions=[{"AttributeName": n, "AttributeType": "S"}
                                  for n in ("PK", "SK", "ACCOUNT_ID", "USER_ID", "WORKSPACE_ID")],
            GlobalSecondaryIndexes=[
                {"IndexName": "byAccount", "Projection": {"ProjectionType": "ALL"},
                 "KeySchema": [{"AttributeName": "ACCOUNT_ID", "KeyType": "HASH"},
                               {"AttributeName": "USER_ID", "KeyType": "RANGE"}]},
                {"IndexName": "byWorkspace", "Projection": {"ProjectionType": "ALL"},
                 "KeySchema": [{"AttributeName": "WORKSPACE_ID", "KeyType": "HASH"},
                               {"AttributeName": "USER_ID", "KeyType": "RANGE"}]},
            ],
        )
        monkeypatch.setattr("repositories.ddb_session.dynamodb", boto3.resource("dynamodb", region_name="us-west-2"))
        r = MembershipRepo()
        r.create("player1", "acc1", "ws1", "user")
        r.create("coach1", "acc1", "ws1", "coach")
        r.create("fisio1", "acc1", "ws1", "aliado_salud")
        r.create("shop1", "acc1", "ws1", "aliado_comercial", status="disabled")
        yield r


def test_account_listing_leaves_partners_out_unless_asked(repo):
    svc = MembershipService(repo)
    assert {m["user_id"] for m in svc.list_account_memberships("acc1")} == {"player1", "coach1"}
    assert {m["user_id"] for m in svc.list_account_memberships("acc1", include_workspaceless=True)} == {
        "player1", "coach1"}
    assert {m["user_id"] for m in svc.list_account_memberships("acc1", include_partners=True)} == {
        "player1", "coach1", "fisio1", "shop1"}


def test_workspace_listing_leaves_partners_out(repo):
    svc = MembershipService(repo)
    assert {m["user_id"] for m in svc.list_workspace_memberships("ws1")} == {"player1", "coach1"}


def test_all_memberships_of_a_user_include_disabled_ones(repo):
    rows = MembershipService(repo).get_all_user_memberships("shop1")
    assert rows == [{"account_id": "acc1", "workspace_id": "ws1", "role": "aliado_comercial", "status": "disabled"}]
