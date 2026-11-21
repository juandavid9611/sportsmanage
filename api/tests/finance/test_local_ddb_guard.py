"""FINANCE_TOURNAMENT_DDB_ENDPOINT (local-only DynamoDB for the finance tournaments table): only this machine,
never inside Lambda, dummy credentials, and without it the table uses the normal resource."""
import pytest

from repositories import ddb_session


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setattr(ddb_session, "_local_resources", {})
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    monkeypatch.setenv("FINANCE_TOURNAMENT_TABLE_NAME", "local-FinanceTournament")


@pytest.mark.parametrize("endpoint", ["http://localhost:8010", "http://127.0.0.1:8010", "http://[::1]:8010"])
def test_local_endpoints_get_their_own_resource_with_dummy_credentials(monkeypatch, endpoint):
    calls = []
    monkeypatch.setattr(ddb_session.boto3, "resource", lambda *a, **kw: calls.append(kw) or object())
    first = ddb_session.local_dynamodb(endpoint)
    assert ddb_session.local_dynamodb(endpoint) is first  # cached
    assert calls == [{"endpoint_url": endpoint, "region_name": "us-west-2",
                      "aws_access_key_id": "local", "aws_secret_access_key": "local"}]


@pytest.mark.parametrize("endpoint", ["https://dynamodb.us-west-2.amazonaws.com", "http://10.0.0.5:8010",
                                      "http://localhost.evil.com:8010", "ftp://localhost:8010"])
def test_non_local_endpoints_are_refused(endpoint):
    with pytest.raises(RuntimeError):
        ddb_session.local_dynamodb(endpoint)


def test_refused_inside_lambda(monkeypatch):
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "jmanage-api-dev")
    with pytest.raises(RuntimeError):
        ddb_session.local_dynamodb("http://127.0.0.1:8010")


def test_table_uses_the_local_resource_only_when_the_variable_is_set(monkeypatch):
    class Resource:
        def __init__(self, label):
            self.label = label

        def Table(self, name):
            return (self.label, name)

    monkeypatch.setattr(ddb_session, "dynamodb", Resource("aws"))
    monkeypatch.setattr(ddb_session, "local_dynamodb", lambda endpoint: Resource(endpoint))
    monkeypatch.delenv("FINANCE_TOURNAMENT_DDB_ENDPOINT", raising=False)
    assert ddb_session.finance_tournament_table() == ("aws", "local-FinanceTournament")
    monkeypatch.setenv("FINANCE_TOURNAMENT_DDB_ENDPOINT", "http://127.0.0.1:8010")
    assert ddb_session.finance_tournament_table() == ("http://127.0.0.1:8010", "local-FinanceTournament")
