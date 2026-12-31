"""Platform invitations: issue, rotate, revoke, public summary and accept. Kind-specific behavior (who the
invitee becomes, what the email says, what happens on accept) lives in services/invitation_kinds.py, and the
tournament-side operations live in services/tournament_invitations.py."""

import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from api.schemas.users import UserStatus
from services.invitation_kinds import InvitationKind

logger = logging.getLogger(__name__)

INVITATION_TTL_DAYS = 14
TOKEN_BYTES = 32  # 32-byte url-safe random ~ 43 chars
DEFAULT_KIND = "team_owner"  # rows written before invitation_type existed


class InvitationAuthenticationRequired(Exception):
    """Anonymous accept attempt for an email that already has a Cognito user.
    The client must retry with an id_token. The router maps this to HTTP 401."""


class InvitationService:
    def __init__(self, invitation_repo, account_repo, membership_svc, cognito_wrapper, user_repo,
                 kinds: dict[str, InvitationKind]):
        self._invitations = invitation_repo
        self._accounts = account_repo
        self._memberships = membership_svc
        self._cognito = cognito_wrapper
        self._users = user_repo
        self._kinds = kinds

    def _kind_of(self, inv: dict) -> InvitationKind:
        return self._kinds[inv.get("invitation_type") or DEFAULT_KIND]

    def issue(self, kind_name: str, *, account_id: str, email: str, target: dict, existing: list[dict]) -> dict:
        """Idempotent: a pending or accepted row in `existing` is returned without resending. Expired and
        revoked rows are legitimate retries and do not block. `target` holds the kind's own attributes
        (omit, never set to None, a key that is a GSI key: a NULL there fails PutItem)."""
        blocking = [r for r in existing if r.get("status") in ("pending", "accepted")]
        if blocking:
            pending = [r for r in blocking if r.get("status") == "pending"]
            return pending[0] if pending else blocking[0]

        now = self._now()
        invitation = {
            "id": str(uuid.uuid4()),
            "account_id": account_id,
            "invitation_type": kind_name,
            **target,
            "email": email,
            "token": self._new_token(),
            "status": "pending",
            "expires_at": (now + timedelta(days=INVITATION_TTL_DAYS)).isoformat(),
            "accepted_at": None,
            "accepted_by_user_id": None,
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
        }
        self._invitations.create(invitation)
        self._kinds[kind_name].send_email(invitation)
        return invitation

    def create_admin_invitation(self, *, account_id: str, email: str) -> dict:
        """Idempotent per (account, email). The membership gets role="admin" on accept()."""
        wanted = email.strip().lower()
        existing = [
            r for r in self._invitations.list_by_account(account_id)
            if r.get("invitation_type") == "admin" and r.get("email", "").strip().lower() == wanted
        ]
        return self.issue("admin", account_id=account_id, email=email, target={}, existing=existing)

    def rotate(self, invitation_id: str) -> dict:
        """Regenerate the token, extend the expiry and send again, keeping the same row id."""
        now = self._now()
        self._invitations.update_status(
            invitation_id, "pending",
            token=self._new_token(),
            expires_at=(now + timedelta(days=INVITATION_TTL_DAYS)).isoformat(),
            updated_at=now.isoformat(),
        )
        inv = self._invitations.get_by_id(invitation_id)
        self._kind_of(inv).send_email(inv)
        return inv

    def revoke(self, invitation_id: str) -> None:
        self._invitations.update_status(invitation_id, "revoked", updated_at=self._now().isoformat())

    def get_public_summary(self, *, token: str) -> Optional[dict]:
        """Returns the InvitationSummary dict or None if invalid/expired/revoked."""
        inv = self._invitations.get_by_token(token)
        if not inv:
            return None
        if inv["status"] in ("revoked",):
            return None
        # Lazy-expire: if expired_at < now and still pending, flip to expired and return None.
        if datetime.fromisoformat(inv["expires_at"]) < self._now() and inv["status"] == "pending":
            self._invitations.update_status(inv["id"], "expired", updated_at=self._now().isoformat())
            return None
        account = self._accounts.get(inv["account_id"]) or {}
        existing_user = self._users.get_by_email(inv["email"])
        kind = self._kind_of(inv)
        return {
            **kind.summary(inv),
            "invitation_type": kind.name,
            "organizer_account_name": account.get("name", ""),
            "email": inv["email"],
            "email_has_existing_user": bool(existing_user),
            "status": inv["status"],
            "expires_at": inv["expires_at"],
        }

    def accept(
        self,
        *,
        token: str,
        password: Optional[str],
        authenticated_user_id: Optional[str],
        authenticated_email: Optional[str],
    ) -> dict:
        """Accept an invitation.

        Two paths:
        - Authenticated: the caller provides their JWT; the email must match, and the existing user is linked
          to the account without creating new credentials.
        - Unauthenticated: a new Cognito user is created (confirmed, permanent password) and stored in the
          user table. The frontend signs the user in via Amplify (SRP) after this returns.
        """
        # NOTE: race condition: two concurrent accepts on the same pending invitation can both pass the status
        # check below. Acceptable for current low-concurrency usage. Proper fix: a conditional update
        # (status = "pending") so only one writer wins.
        inv = self._invitations.get_by_token(token)
        if not inv:
            raise ValueError("Invalid invitation token")
        if inv["status"] != "pending":
            raise ValueError(f"Invitation is {inv['status']}")
        if datetime.fromisoformat(inv["expires_at"]) < self._now():
            self._invitations.update_status(inv["id"], "expired", updated_at=self._now().isoformat())
            raise ValueError("Invitation expired")

        kind = self._kind_of(inv)
        # A kind may refuse the invitation itself before any user is created (partner kinds: a disabled link).
        check_open = getattr(kind, "check_open", None)
        if check_open:
            check_open(inv)
        user_id: str

        if authenticated_user_id and authenticated_email:
            if authenticated_email.strip().lower() != inv["email"].strip().lower():
                raise ValueError("Authenticated user's email does not match invitation email")
            user_id = authenticated_user_id
            if kind.promotes_existing:
                # custom:role is only set at user-creation time otherwise, so promoting needs an explicit update.
                self._cognito.update_user_field(authenticated_email, "custom:role", kind.cognito_role)
        else:
            if not password:
                raise ValueError("Password required for new user")
            if self._users.get_by_email(inv["email"]):
                raise InvitationAuthenticationRequired(
                    "Esta dirección de correo ya tiene una cuenta. Inicia sesión y vuelve a aceptar la invitación."
                )
            # Cognito requires a `name` attribute; derive it from the email local-part. Users can update later.
            resolved_name = inv["email"].split("@")[0]
            self._cognito.admin_create_confirmed_user(
                user_email=inv["email"], name=resolved_name, password=password, role=kind.cognito_role,
            )
            # Source of truth for sub: admin_get_user (UserAttributes always includes sub).
            get_resp = self._cognito.get_user(user_name=inv["email"])
            user_attrs = get_resp.get("UserAttributes") or []
            user_id = next((a["Value"] for a in user_attrs if a["Name"] == "sub"), None)
            if not user_id:
                raise ValueError("Could not resolve Cognito sub for newly created user")
            logger.info("accept: created Cognito user %s for invitation %s", user_id, inv["id"])
            self._users.create({
                "id": user_id,
                "email": inv["email"],
                "name": resolved_name,
                "user_status": UserStatus.ACTIVE,
            })

        # A kind may refuse the user before anything is written to the account (partner kinds do).
        before_accept = getattr(kind, "before_accept", None)
        if before_accept:
            before_accept(inv, user_id)

        # Fetch the account to resolve the default workspace (required by MembershipService).
        account = self._accounts.get(inv["account_id"]) or {}
        default_workspace = (account.get("settings") or {}).get("default_workspace")
        if not default_workspace:
            raise ValueError(
                "Account has no default workspace configured; configure one before accepting invitations"
            )

        existing_memberships = self._memberships.get_user_account_memberships(user_id, inv["account_id"])
        has_membership = any(m.get("workspace_id") == default_workspace for m in existing_memberships)
        if has_membership:
            if kind.promotes_existing:
                self._memberships.update_role(
                    user_id=user_id,
                    account_id=inv["account_id"],
                    workspace_id=default_workspace,
                    role=kind.membership_role,
                )
            else:
                logger.info(
                    "accept: user %s already has a membership on account %s / workspace %s, "
                    "skipping create_membership to preserve existing role",
                    user_id, inv["account_id"], default_workspace,
                )
        else:
            self._memberships.create_membership(
                user_id=user_id,
                account_id=inv["account_id"],
                workspace_id=default_workspace,
                role=kind.membership_role,
            )
        kind.on_accepted(inv, user_id)
        now = self._now()
        self._invitations.update_status(
            inv["id"], "accepted",
            accepted_at=now.isoformat(),
            accepted_by_user_id=user_id,
            updated_at=now.isoformat(),
        )
        return {
            "account_id": inv["account_id"],
            "invitation_type": kind.name,
            "tournament_id": inv.get("tournament_id"),
            "tournament_team_id": inv.get("tournament_team_id"),
        }

    @staticmethod
    def _new_token() -> str:
        return secrets.token_urlsafe(TOKEN_BYTES)

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)
