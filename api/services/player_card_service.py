"""Digital player card (carnet): what the member sees, and the public check a sponsor runs.

The card is identified by (account_id, user_id, token). The token is random, PER CLUB (stored on the user record as
`card_token_<account_id>`, so a club A QR never verifies under club B and rotating in one club leaves the other),
and compared in constant time; rotating it voids every QR printed or screenshotted before. The first token is issued
with a conditional write, so two simultaneous first requests return the same token. No new table and no signing
secret are needed.

PRIVACY (hard rule): the public verification response is built from an explicit allowlist (name, photo, club,
category names, shirt number, active flag). The ID document, roles, RH, EPS, phone, email, address and emergency
contacts never leave `get_my_card`. An external (non S3) photo URL is not returned publicly.
"""

import hmac
import re
import secrets
from datetime import datetime, timezone
from typing import Any, Callable

TOKEN_BYTES = 18
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


class PlayerCardNotFound(Exception):
    """The member has no card in this account (no membership, or unknown user)."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _token_field(account_id: str) -> str:
    return f"card_token_{account_id}"


def _issued_field(account_id: str) -> str:
    return f"card_issued_at_{account_id}"


def _shirt_number(value: Any) -> str | None:
    text = str(value or "").strip()
    return text if text and text != "0" else None


class PlayerCardService:
    def __init__(
        self,
        user_repo,
        membership_repo,
        account_repo,
        workspace_repo,
        s3=None,
        token_factory: Callable[[], str] = lambda: secrets.token_urlsafe(TOKEN_BYTES),
        clock: Callable[[], str] = _now_iso,
    ):
        self.user_repo = user_repo
        self.membership_repo = membership_repo
        self.account_repo = account_repo
        self.workspace_repo = workspace_repo
        self.s3 = s3
        self._token_factory = token_factory
        self._clock = clock

    # ── member side ─────────────────────────────────────────────────────────

    def get_my_card(self, user_id: str, account_id: str) -> dict[str, Any]:
        user, memberships = self._load(user_id, account_id)
        token = user.get(_token_field(account_id))
        if not token:
            token = self._issue_first_token(user_id, account_id)
            user = self.user_repo.get(user_id, account_id) or user
        card = self._card(user, memberships, account_id, public=False)
        card.update(
            {
                "token": token,
                "identityCardNumber": user.get("identity_card_number") or None,
                "rh": user.get("rh") or None,
                "eps": user.get("eps") or None,
                "email": user.get("email") or None,
                "phoneNumber": user.get("phone_number") or None,
            }
        )
        return card

    def rotate_token(self, user_id: str, account_id: str) -> dict[str, Any]:
        self._load(user_id, account_id)
        self._issue_token(user_id, account_id)
        return self.get_my_card(user_id, account_id)

    # ── public side (sponsor scans the QR) ──────────────────────────────────

    def verify(self, account_id: str, user_id: str, token: str) -> dict[str, Any] | None:
        """None for every reason not to answer (bad format, unknown user, wrong token, no
        membership), so the endpoint can turn all of them into the same 404."""
        if not (_ID_RE.match(account_id or "") and _ID_RE.match(user_id or "") and _TOKEN_RE.match(token or "")):
            return None
        user = self.user_repo.get(user_id, account_id)
        stored = (user or {}).get(_token_field(account_id))
        if not stored or not hmac.compare_digest(str(stored), token):
            return None
        memberships = self.membership_repo.get_user_account_memberships(user_id, account_id)
        if not memberships:
            return None
        card = self._card(user, memberships, account_id, public=True)
        card["verifiedAt"] = self._clock()
        return card

    # ── internals ───────────────────────────────────────────────────────────

    def _load(self, user_id: str, account_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        if not _ID_RE.match(account_id or ""):
            raise PlayerCardNotFound()
        user = self.user_repo.get(user_id, account_id)
        memberships = self.membership_repo.get_user_account_memberships(user_id, account_id) if user else []
        if not user or not memberships:
            raise PlayerCardNotFound()
        return user, memberships

    def _issue_token(self, user_id: str, account_id: str) -> str:
        """Rotation: a new token replaces the stored one unconditionally."""
        token = self._token_factory()
        self.user_repo.update(user_id, account_id,
                              {_token_field(account_id): token, _issued_field(account_id): self._clock()})
        return token

    def _issue_first_token(self, user_id: str, account_id: str) -> str:
        """The first token, written only if none exists; a request that lost the race returns the stored one."""
        token = self._token_factory()
        if self.user_repo.set_if_absent(user_id, _token_field(account_id), token,
                                        {_issued_field(account_id): self._clock()}):
            return token
        stored = (self.user_repo.get(user_id, account_id) or {}).get(_token_field(account_id))
        if not stored:
            raise PlayerCardNotFound()
        return stored

    def _card(self, user: dict[str, Any], memberships: list[dict[str, Any]], account_id: str, *,
              public: bool) -> dict[str, Any]:
        account = self.account_repo.get(account_id) or {}
        branding = account.get("branding") or {}
        categories = []
        for m in memberships:
            if m.get("status", "active") != "active" or not m.get("workspace_id"):
                continue
            ws = self.workspace_repo.get(m["workspace_id"], account_id)
            if ws and ws.get("name"):
                category = {"id": ws["id"], "name": ws["name"]}
                if not public:
                    category["role"] = m.get("role", "user")
                categories.append(category)
        # Active = an active membership in at least one category that still exists, and the user not disabled.
        is_active = bool(categories) and user.get("user_status", "active") != "disabled"
        return {
            "userId": user["id"],
            "accountId": account_id,
            "name": user.get("user_name") or "",
            "avatarUrl": self._avatar_url(user.get("avatar_url"), allow_external=not public),
            "shirtNumber": _shirt_number(user.get("shirt_number")),
            "categories": categories,
            "active": is_active,
            "issuedAt": user.get(_issued_field(account_id)),
            "club": {
                "name": account.get("name") or "",
                "logoUrl": self._public_url(branding.get("logo_url")),
                "primaryColor": branding.get("primary_color") or None,
                "secondaryColor": branding.get("secondary_color") or None,
            },
        }

    def _avatar_url(self, key: Any, *, allow_external: bool) -> str | None:
        key = str(key or "").strip()
        if not key:
            return None
        if key.startswith("http"):
            # A third-party host would see the sponsor's IP and Referer: only the member's own view loads it.
            return key if allow_external else None
        if not self.s3:
            return None
        try:
            return self.s3.presign_get_from_explicit_key(key=key, content_type="image/png")
        except Exception:
            return None

    def _public_url(self, key: Any) -> str | None:
        key = str(key or "").strip()
        if not key:
            return None
        if key.startswith("http"):
            return key
        if not self.s3:
            return None
        try:
            return self.s3.get_s3_public_url(key)
        except Exception:
            return None
