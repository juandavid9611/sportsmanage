from repositories import ddb_session
from repositories.payment_requests_repo_ddb import PaymentRequestsRepo


class _Table:
    name = "PaymentRequests"


class _Client:
    """BatchGetItem fake: answers from `items`, leaves the first call's last key unprocessed once."""

    def __init__(self, items):
        self.items = items
        self.calls = []
        self.unprocessed_once = True

    def batch_get_item(self, RequestItems):
        req = RequestItems["PaymentRequests"]
        self.calls.append(len(req["Keys"]))
        keys = [k["id"] for k in req["Keys"]]
        unprocessed = {}
        if self.unprocessed_once and len(keys) > 1:
            self.unprocessed_once = False
            unprocessed = {"PaymentRequests": {**req, "Keys": [{"id": keys[-1]}]}}
            keys = keys[:-1]
        found = [self.items[k] for k in keys if k in self.items]
        return {"Responses": {"PaymentRequests": found}, "UnprocessedKeys": unprocessed}


class _Resource:
    def __init__(self, client):
        self.meta = type("M", (), {"client": client})()


def _repo(monkeypatch, items):
    client = _Client(items)
    monkeypatch.setattr(ddb_session, "dynamodb", _Resource(client))
    repo = PaymentRequestsRepo.__new__(PaymentRequestsRepo)
    repo._table = _Table()
    return repo, client


def test_statuses_only_for_the_account_and_retries_unprocessed(monkeypatch):
    items = {
        "a": {"id": "a", "payment_status": "approval_pending", "account_id": "acc"},
        "b": {"id": "b", "payment_status": "paid", "account_id": "acc"},
        "x": {"id": "x", "payment_status": "pending", "account_id": "other"},
    }
    repo, _ = _repo(monkeypatch, items)
    assert repo.get_statuses(["a", "x", "missing", "a", None, "b"], "acc") == {"a": "approval_pending", "b": "paid"}


def test_statuses_are_read_in_pages_of_100(monkeypatch):
    items = {str(i): {"id": str(i), "payment_status": "pending", "account_id": "acc"} for i in range(250)}
    repo, client = _repo(monkeypatch, items)
    client.unprocessed_once = False
    assert len(repo.get_statuses(list(items), "acc")) == 250
    assert client.calls == [100, 100, 50]


def test_no_ids_no_call(monkeypatch):
    repo, client = _repo(monkeypatch, {})
    assert repo.get_statuses([], "acc") == {}
    assert client.calls == []
