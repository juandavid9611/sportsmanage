"""UserRepo.set_if_absent: the first writer wins, nothing else on the user changes (moto)."""
from repositories.user_repo_ddb import UserRepo


def test_first_writer_wins_and_other_fields_stay(finance_db, monkeypatch):
    # The User table is not in the shared finance fixture: create it in the same fake AWS.
    finance_db.create_table(TableName="test-User", KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
                            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
                            BillingMode="PAY_PER_REQUEST")
    monkeypatch.setenv("USER_TABLE_NAME", "test-User")
    repo = UserRepo()
    repo._table.put_item(Item={"id": "u1", "user_name": "Ana", "rh": "O+"})
    assert repo.set_if_absent("u1", "card_token_club1", "first", {"card_issued_at_club1": "t1"}) is True
    assert repo.set_if_absent("u1", "card_token_club1", "second", {"card_issued_at_club1": "t2"}) is False
    item = repo.get("u1", "club1")
    assert (item["card_token_club1"], item["card_issued_at_club1"], item["user_name"], item["rh"]) == (
        "first", "t1", "Ana", "O+")
    assert repo.set_if_absent("ghost", "card_token_club1", "x") is False
    assert repo.get("ghost", "club1") is None
