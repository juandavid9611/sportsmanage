"""Digital player card (carnet): what the member sees, and the public check a sponsor runs.

The card is identified by (account_id, user_id, card_token). The token is random, stored on
the user record (`card_token`), and compared in constant time; rotating it voids every QR
printed or screenshotted before. No new table and no signing secret are needed.

PRIVACY (hard rule): the public verification response is built from an explicit allowlist
(name, photo, club, categories, shirt number, last digits of the ID document, active flag).
RH, EPS, phone, email, address and emergency contacts never leave `get_my_card`.
"""

import hmac
import re
import secrets
from datetime import datetime, timezone
from typing import Any, Callable

TOKEN_BYTES = 18
DOCUMENT_VISIBLE_DIGITS = 4
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


class PlayerCardNotFound(Exception):
    """The member has no card in this account (no membership, or unknown user)."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _mask_document(value: Any) -> str | None:
    digits = re.sub(r"\s", "", str(value or ""))
    if not digits:
        return None
    visible = digits[-DOCUMENT_VISIBLE_DIGITS:]
    return "•" * max(len(digits) - len(visible), 0) + visible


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
        token = user.get("card_token")
        if not token:
            token = self._issue_token(user_id, account_id)
        card = self._card(user, memberships, account_id)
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
        stored = (user or {}).get("card_token")
        if not stored or not hmac.compare_digest(str(stored), token):
            return None
        memberships = self.membership_repo.get_user_account_memberships(user_id, account_id)
        if not memberships:
            return None
        card = self._card(user, memberships, account_id)
        card["identityCardNumber"] = _mask_document(user.get("identity_card_number"))
        card["verifiedAt"] = self._clock()
        return card

    # ── internals ───────────────────────────────────────────────────────────

    def _load(self, user_id: str, account_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        user = self.user_repo.get(user_id, account_id)
        memberships = self.membership_repo.get_user_account_memberships(user_id, account_id) if user else []
        if not user or not memberships:
            raise PlayerCardNotFound()
        return user, memberships

    def _issue_token(self, user_id: str, account_id: str) -> str:
        token = self._token_factory()
        self.user_repo.update(user_id, account_id, {"card_token": token, "card_issued_at": self._clock()})
        return token

    def _card(self, user: dict[str, Any], memberships: list[dict[str, Any]], account_id: str) -> dict[str, Any]:
        account = self.account_repo.get(account_id) or {}
        branding = account.get("branding") or {}
        active = [m for m in memberships if m.get("status", "active") == "active"]
        categories = []
        for m in active:
            ws = self.workspace_repo.get(m["workspace_id"], account_id) if m.get("workspace_id") else None
            if ws and ws.get("name"):
                categories.append({"id": ws["id"], "name": ws["name"], "role": m.get("role", "user")})
        is_active = bool(active) and user.get("user_status", "active") != "disabled"
        return {
            "userId": user["id"],
            "accountId": account_id,
            "name": user.get("user_name") or "",
            "avatarUrl": self._avatar_url(user.get("avatar_url")),
            "shirtNumber": _shirt_number(user.get("shirt_number")),
            "categories": categories,
            "active": is_active,
            "issuedAt": user.get("card_issued_at"),
            "club": {
                "name": account.get("name") or "",
                "logoUrl": self._public_url(branding.get("logo_url")),
                "primaryColor": branding.get("primary_color") or None,
                "secondaryColor": branding.get("secondary_color") or None,
            },
        }

    def _avatar_url(self, key: Any) -> str | None:
        key = str(key or "").strip()
        if not key:
            return None
        if key.startswith("http"):
            return key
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
