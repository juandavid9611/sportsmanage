# api/tests/services/invitation_support.py
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from services.invitation_kinds import AdminKind, TeamOwnerKind
from services.invitation_service import InvitationAuthenticationRequired, InvitationService  # noqa: F401
from services.tournament_invitations import TeamInvitations


class Combined:
    """The tests exercise one surface; production splits it into InvitationService and TeamInvitations."""

    def __init__(self, platform, teams):
        self._platform = platform
        self._teams = teams

    def __getattr__(self, name):
        for target in (self._teams, self._platform):
            if hasattr(target, name):
                return getattr(target, name)
        raise AttributeError(name)


class FakeInvitationRepo:
    def __init__(self):
        self.rows = {}

    def create(self, inv):
        self.rows[inv["id"]] = dict(inv)
        return inv

    def get_by_id(self, invitation_id):
        row = self.rows.get(invitation_id)
        return dict(row) if row else None

    def get_by_token(self, token):
        return next((dict(r) for r in self.rows.values() if r["token"] == token), None)

    def list_by_account(self, account_id):
        return [dict(r) for r in self.rows.values() if r["account_id"] == account_id]

    def list_by_tournament(self, tournament_id):
        return [dict(r) for r in self.rows.values() if r.get("tournament_id") == tournament_id]

    def list_by_team_email(self, team_id, email):
        # Exact-match, case-sensitive, like the DynamoDB filter in the real repo.
        return [dict(r) for r in self.rows.values()
                if r.get("tournament_team_id") == team_id and r["email"] == email]

    def list_pending_for_team_email(self, team_id, email):
        return [r for r in self.list_by_team_email(team_id, email) if r["status"] == "pending"]

    def update_status(self, invitation_id, status, **extra):
        self.rows[invitation_id].update(status=status, **extra)
        return dict(self.rows[invitation_id])


class FakeTeams:
    def __init__(self):
        self.rows = {"team1": {"id": "team1", "name": "Los Tigres", "tournament_id": "t1",
                               "contact_email": "owner@x.com"}}

    def get(self, team_id):
        row = self.rows.get(team_id)
        return dict(row) if row else None

    def update(self, team_id, fields):
        self.rows[team_id].update(fields)


class FakeTournaments:
    def __init__(self):
        self.rows = {"t1": {"id": "t1", "name": "Copa", "account_id": "acc1"}}

    def get(self, tournament_id):
        return self.rows.get(tournament_id)


class FakeAccounts:
    def __init__(self, settings=None):
        self.account = {"id": "acc1", "name": "Liga Norte", "settings": settings if settings is not None
                        else {"default_workspace": "ws_main"}}

    def get(self, account_id):
        return self.account if account_id == "acc1" else None


class FakeMemberships:
    def __init__(self):
        self.existing = []
        self.created = []
        self.role_updates = []

    def get_user_account_memberships(self, user_id, account_id):
        return list(self.existing)

    def create_membership(self, **kwargs):
        self.created.append(kwargs)

    def update_role(self, **kwargs):
        self.role_updates.append(kwargs)


class FakeCognito:
    def __init__(self):
        self.created = []
        self.field_updates = []

    def admin_create_confirmed_user(self, **kwargs):
        self.created.append(kwargs)

    def get_user(self, user_name):
        return {"UserAttributes": [{"Name": "sub", "Value": f"sub-{user_name}"}]}

    def update_user_field(self, email, field_name, value):
        self.field_updates.append((email, field_name, value))


class FakeNotifications:
    def __init__(self):
        self.admin_invited_calls = []
        self.team_owner_invited_calls = []

    def admin_invited(self, **kwargs):
        self.admin_invited_calls.append(kwargs)

    def team_owner_invited(self, **kwargs):
        self.team_owner_invited_calls.append(kwargs)


class FakeUsers:
    def __init__(self):
        self.by_email = {}
        self.created = []

    def get_by_email(self, email):
        return self.by_email.get(email)

    def create(self, row):
        self.created.append(row)


@dataclass
class Fx:
    invitations: FakeInvitationRepo = field(default_factory=FakeInvitationRepo)
    teams: FakeTeams = field(default_factory=FakeTeams)
    tournaments: FakeTournaments = field(default_factory=FakeTournaments)
    accounts: FakeAccounts = field(default_factory=FakeAccounts)
    memberships: FakeMemberships = field(default_factory=FakeMemberships)
    cognito: FakeCognito = field(default_factory=FakeCognito)
    notifications: FakeNotifications = field(default_factory=FakeNotifications)
    users: FakeUsers = field(default_factory=FakeUsers)


def make_service(fx: Fx | None = None):
    fx = fx or Fx()
    kinds = {
        "admin": AdminKind(fx.accounts, fx.notifications),
        "team_owner": TeamOwnerKind(fx.tournaments, fx.teams, fx.notifications),
    }
    platform = InvitationService(
        invitation_repo=fx.invitations, account_repo=fx.accounts, membership_svc=fx.memberships,
        cognito_wrapper=fx.cognito, user_repo=fx.users, kinds=kinds,
    )
    teams = TeamInvitations(platform, fx.invitations, fx.tournaments, fx.teams)
    return Combined(platform, teams), fx


def past(days=1):
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
