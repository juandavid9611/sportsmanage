"""EventRepo.list_career_events: only the career fields, only the account's events (moto)."""
from repositories.event_repo_ddb import EventRepo


def test_projects_the_career_fields_and_filters_the_account(finance_db):
    repo = EventRepo()
    base = {"type": "match", "category": "match", "start_at": "2026-11-20T00:00:00+00:00", "workspace_id": "ws1",
            "scores": {"home": 2, "away": 1}, "has_details": True, "staff": ["c1"], "opponent": "Rival",
            "title": "Rival", "images": ["k.png"], "content": "long text", "services": ["x"]}
    repo._table.put_item(Item={**base, "id": "e1", "account_id": "acc1", "competition_id": "comp1"})
    repo._table.put_item(Item={**base, "id": "e2", "account_id": "acc2"})
    items = repo.list_career_events("acc1")
    assert [i["id"] for i in items] == ["e1"]
    assert set(items[0]) == set(EventRepo.CAREER_FIELDS)
