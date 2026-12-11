"""Builders for the finance tournament tests (no tests in here). Real repos on moto (`finance_db`)."""
from decimal import Decimal

from repositories.ddb_session import finance_tournament_table
from repositories.expense_repo_ddb import ExpenseRepo
from repositories.finance_tournament_repo_ddb import FinanceTournamentRepo
from services.finance_tournament_service import FinanceTournamentService
from tests.finance.installments_support import FakeNotifier, make_service
from tests.finance.test_expenses_support import (ACC, FOREIGN_WS, OTHER_WS, WS, FakeAccountSvc, FakeMembership,
                                                 FakeWorkspaces)

TRN = "ftn_lichi"


def put_tournament(tournament_id=TRN, *, account=ACC, workspace=WS, name="Lichi Cup", lines=None, price="200000",
                   players=30, status="planeado", revision=1, **extra):
    """A finance tournament exactly as the API stores it."""
    item = {"id": tournament_id, "account_id": account, "name": name, "status": status,
            "expected_players": players, "price_per_player": Decimal(price), "currency": "COP",
            "lines": lines or [], "revision": revision, "created_at": "2026-11-01T00:00:00+00:00",
            "created_by": "u1", "updated_at": "2026-11-01T00:00:00+00:00", "updated_by": "u1", **extra}
    if workspace:
        item["workspace_id"] = workspace
    finance_tournament_table().put_item(Item=item)
    return item


def get_tournament(tournament_id=TRN):
    return finance_tournament_table().get_item(Key={"id": tournament_id}).get("Item")


class FakeUsers:
    """UserRepo.get contract (no tenant check, like the real one); `missing` ids do not exist any more."""

    def __init__(self, missing=()):
        self.missing = set(missing)

    def get(self, user_id, account_id):
        if user_id in self.missing:
            return None
        # stored like the real table: the name lives in `user_name`, not `name`
        return {"id": user_id, "user_name": f"Jugador {user_id}", "email": f"{user_id}@example.com"}


def club_members(*user_ids, foreign=(), disabled=()):
    """Memberships: `user_ids` active players of WS, `foreign` members of another club only, `disabled` ones
    with a disabled membership; u1 and u2 are admins."""
    roles = {("u1", WS): "admin", ("u2", WS): "admin"}
    roles.update({(u, WS): "user" for u in user_ids})
    roles.update({(u, FOREIGN_WS): "user" for u in foreign})
    roles.update({(u, WS): "user:disabled" for u in disabled})
    return FakeMembership(roles)


def make_tournament_service(*, notifier=None, membership=None, users=None) -> FinanceTournamentService:
    payments = make_service(notifier=notifier or FakeNotifier())
    payments.tournaments = FinanceTournamentRepo()
    return FinanceTournamentService(
        FinanceTournamentRepo(), FakeAccountSvc(), FakeWorkspaces(),
        payment_requests=payments, expenses=ExpenseRepo(), users=users or FakeUsers(missing={"gone"}),
        membership=membership or club_members(*(f"p{i}" for i in range(40)), "gone", foreign=("intruder",),
                                              disabled=("left",)),
    )


def daniel_lines():
    """Daniel's example: registration 5,000,000 + coach 1,000,000 + kits 50,000 per player."""
    return [
        {"name": "Inscripción", "category": "Torneos", "amount": 5000000},
        {"name": "DT", "category": "Entrenador", "amount": 1000000},
        {"name": "Uniformes", "category": "Indumentaria", "amount": 50000, "per_player": True},
    ]


def daniel_body(**overrides):
    body = {"name": "Lichi Cup", "workspace_id": WS, "expected_players": 30, "price_per_player": 200000,
            "lines": daniel_lines()}
    body.update(overrides)
    return body


def build_tournament_client(svc, *, user="u1", workspace_roles=None, club=True, account=ACC):
    """FastAPI app with the finance tournaments router; Cognito/membership dependencies are overridden."""
    import os
    from unittest import mock

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    os.environ.setdefault("USER_POOL_ID", "test-pool")
    os.environ.setdefault("USER_POOL_API_CLIENT_ID", "test-client")
    with mock.patch("requests.get") as fake_get:  # auth.py downloads the JWKS at import time
        fake_get.return_value.json.return_value = {"keys": []}
        import auth
    import di
    from api.finance_tournaments import router

    roles = workspace_roles if workspace_roles is not None else {WS: "admin", OTHER_WS: "admin"}
    app = FastAPI()
    app.include_router(router)

    class ClubSvc:
        def get(self, account_id):
            return {"id": account_id, "settings": {"account_type": "club" if club else "tournament",
                                                   "currency": "COP"}}

    app.dependency_overrides[auth.get_account_id] = lambda: account
    app.dependency_overrides[di.get_membership_service] = lambda: FakeMembership(
        {(user, ws): role for ws, role in roles.items()})
    app.dependency_overrides[auth.get_current_user] = lambda: {"sub": user}
    app.dependency_overrides[di.get_account_service] = lambda: ClubSvc()
    app.dependency_overrides[di.get_finance_tournament_service] = lambda: svc
    return TestClient(app)
