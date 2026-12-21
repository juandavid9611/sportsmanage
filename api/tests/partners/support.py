"""In-memory fakes around the real partner tables (moto): memberships, users, accounts, Cognito, notifications."""

from dataclasses import dataclass, field

from repositories.partner_repo_ddb import PartnerLinkRepo, PartnerRepo, PartnerUserRepo
from services.invitation_kinds import AdminKind, PartnerKind
from services.invitation_service import InvitationService
from services.partner_service import PartnerService
from tests.services.invitation_support import FakeCognito, FakeInvitationRepo

CLUB = "acc_vittoria"
OTHER_CLUB = "acc_other"
WS = {CLUB: "ws_main", OTHER_CLUB: "ws_other"}


class Memberships:
    """Rows keyed by (user, account, workspace), like the Memberships table."""

    def __init__(self):
        self.rows = {}

    def add(self, user_id, account_id, role, status="active", workspace_id=None):
        ws = workspace_id or WS[account_id]
        self.rows[(user_id, account_id, ws)] = {"user_id": user_id, "account_id": account_id,
                                                "workspace_id": ws, "role": role, "status": status}

    def get_all_user_memberships(self, user_id):
        return [dict(r) for (u, _, _), r in self.rows.items() if u == user_id]

    def get_user_memberships(self, user_id):
        return [r for r in self.get_all_user_memberships(user_id) if r["status"] == "active"]

    def get_user_account_memberships(self, user_id, account_id):
        return [r for r in self.get_all_user_memberships(user_id) if r["account_id"] == account_id]

    def list_account_memberships(self, account_id, include_workspaceless=False, include_partners=False):
        from core.partners import PARTNER_ROLES
        return [dict(r) for r in self.rows.values() if r["account_id"] == account_id
                and (include_partners or r["role"] not in PARTNER_ROLES)]

    def create_membership(self, user_id, account_id, workspace_id, role="user", status="active"):
        self.add(user_id, account_id, role, status, workspace_id)

    def update_role(self, user_id, account_id, workspace_id, role):
        self.rows[(user_id, account_id, workspace_id)]["role"] = role

    def enable_membership(self, user_id, account_id, workspace_id):
        self.rows[(user_id, account_id, workspace_id)]["status"] = "active"

    def disable_membership(self, user_id, account_id, workspace_id):
        self.rows[(user_id, account_id, workspace_id)]["status"] = "disabled"

    def is_active_member(self, user_id, account_id, workspace_id):
        row = self.rows.get((user_id, account_id, workspace_id))
        return bool(row) and row["status"] == "active"

    def role(self, user_id, account_id):
        rows = [r for r in self.get_user_memberships(user_id) if r["account_id"] == account_id]
        return rows[0]["role"] if rows else None


class Accounts:
    rows = {
        CLUB: {"id": CLUB, "name": "CD Vittoria", "settings": {"default_workspace": WS[CLUB]}},
        OTHER_CLUB: {"id": OTHER_CLUB, "name": "Otro Club", "settings": {"default_workspace": WS[OTHER_CLUB]}},
    }

    def get(self, account_id):
        return self.rows.get(account_id)


class Users:
    def __init__(self):
        self.rows = {}

    def add(self, user_id, email, name=None):
        self.rows[user_id] = {"id": user_id, "email": email, "name": name or email.split("@")[0]}

    def get(self, user_id, account_id=None):
        return self.rows.get(user_id)

    def get_by_email(self, email):
        return next((r for r in self.rows.values() if r["email"] == email), None)

    def create(self, row):
        self.rows[row["id"]] = dict(row)


class Notifications:
    def __init__(self):
        self.partner_invited_calls = []

    def partner_invited(self, **kwargs):
        self.partner_invited_calls.append(kwargs)

    def admin_invited(self, **kwargs):
        pass


@dataclass
class World:
    svc: PartnerService
    invitations: InvitationService
    invitation_rows: FakeInvitationRepo
    memberships: Memberships
    users: Users
    cognito: FakeCognito
    notifications: Notifications
    partner_users: PartnerUserRepo
    links: PartnerLinkRepo
    extra: dict = field(default_factory=dict)


def make_world() -> World:
    """Needs the finance_db fixture active (moto tables + env)."""
    partners, links, partner_users = PartnerRepo(), PartnerLinkRepo(), PartnerUserRepo()
    memberships, users, accounts = Memberships(), Users(), Accounts()
    cognito, notifications, rows = FakeCognito(), Notifications(), FakeInvitationRepo()
    kinds = {"admin": AdminKind(accounts, notifications)}
    for role in ("aliado_comercial", "aliado_salud"):
        kinds[role] = PartnerKind(role, partners, links, partner_users, memberships, accounts, notifications)
    invitations = InvitationService(
        invitation_repo=rows, account_repo=accounts, membership_svc=memberships,
        cognito_wrapper=cognito, user_repo=users, kinds=kinds,
    )
    svc = PartnerService(partners, links, partner_users, memberships, accounts, users, invitations, rows)
    return World(svc, invitations, rows, memberships, users, cognito, notifications, partner_users, links)


def new_partner(world: World, name="Elite Motion Lab", type_="salud", account_id=CLUB) -> dict:
    return world.svc.create(account_id, {"name": name, "type": type_}, actor_id="admin1")


def invite_and_accept(world: World, partner_id: str, email: str, account_id=CLUB) -> str:
    """A brand-new user accepts; returns the Cognito sub the fake assigns."""
    view = world.svc.invite(account_id, partner_id, email)
    inv = next(i for i in world.invitation_rows.rows.values() if i["email"] == email and i["status"] == "pending")
    world.invitations.accept(token=inv["token"], password="Clave123!", authenticated_user_id=None,
                             authenticated_email=None)
    assert view["invitations"]
    return f"sub-{email}"
