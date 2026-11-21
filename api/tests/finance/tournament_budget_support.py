"""Builders for the club tournament budget tests (no tests in here). Real repos on moto (`finance_db`)."""
from repositories.club_roster_repo_ddb import ClubRosterRepo
from repositories.club_tournament_repo_ddb import ClubTournamentRepo
from repositories.ddb_session import club_roster_table, club_tournament_table
from services.club_tournament_budget_service import TournamentBudgetService
from tests.finance.test_expenses_support import ACC, OTHER_WS, WS, FakeAccountSvc, FakeMembership

TRN = "trn1"


def put_tournament(tournament_id=TRN, *, account=ACC, workspace=WS, name="Lichi Cup", budget=None, **extra):
    """A club tournament exactly as the club tournaments API stores it (no `budget` unless given)."""
    item = {"id": tournament_id, "account_id": account, "workspace_id": workspace, "name": name,
            "category": "", "created_at": "2026-11-01T00:00:00+00:00", "updated_at": "2026-11-01T00:00:00+00:00",
            **extra}
    if budget is not None:
        item["budget"] = budget
    club_tournament_table().put_item(Item=item)
    return item


def get_tournament(tournament_id=TRN):
    return club_tournament_table().get_item(Key={"id": tournament_id})["Item"]


def put_roster(n_users=0, n_guests=0, *, tournament_id=TRN, account=ACC, workspace=WS, prefix="p"):
    """`n_users` rostered users (ids p0, p1, ...) and `n_guests` guests without an account."""
    table = club_roster_table()
    rows = []
    for i in range(n_users):
        rows.append({"id": f"{tournament_id}_{prefix}{i}", "user_id": f"{prefix}{i}"})
    for i in range(n_guests):
        rows.append({"id": f"{tournament_id}_g{i}", "guest_name": f"Invitado {i}"})
    for i, row in enumerate(rows):
        table.put_item(Item={**row, "account_id": account, "workspace_id": workspace, "tournament_id": tournament_id,
                             "number": i + 1, "position": "", "created_at": f"2026-11-01T00:00:{i:02d}"})
    return rows


def make_budget_service(**kwargs) -> TournamentBudgetService:
    return TournamentBudgetService(ClubTournamentRepo(), ClubRosterRepo(), FakeAccountSvc(), **kwargs)


def daniel_body(**overrides):
    """Daniel's example: 30 x 200,000; registration 5,000,000 + coach 1,000,000 + kits 50,000 per player."""
    body = {
        "price_per_player": 200000,
        "lines": [
            {"name": "Inscripción", "category": "Torneos", "amount": 5000000},
            {"name": "DT", "category": "Entrenador", "amount": 1000000},
            {"name": "Uniformes", "category": "Indumentaria", "amount": 50000, "per_player": True},
        ],
    }
    body.update(overrides)
    return body


def build_budget_client(svc, *, user="u1", workspace_roles=None, club=True, account=ACC):
    """FastAPI app with the tournament budget router; Cognito/membership dependencies are overridden."""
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
    from api.club_tournament_budget import router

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
    app.dependency_overrides[di.get_tournament_budget_service] = lambda: svc
    return TestClient(app)
