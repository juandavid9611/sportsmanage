# Step 0: Platform Foundations Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the club/tournament product boundary real in the API (one `product` per account, enforced and immutable), add a capability layer that replaces the implicit "finance admin" rule, and split the tournament-specific invitation service into a platform invitation service plus per-kind handlers, without moving any data.

**Architecture:** Three small, independent layers on top of today's flat API. (1) `core/product.py` resolves an account's product (new top-level `product`, falling back to the legacy `settings.account_type`). (2) `RequireProduct` is a FastAPI dependency attached once per router in `app.py`, in a *soft* mode (log, then enforce after a dev soak). (3) `core/capabilities.py` derives capabilities from product plus memberships, and `InvitationService` knows only an `InvitationKind` interface while tournament specifics live in `TeamInvitations`.

**Tech Stack:** Python 3.12, FastAPI 0.120, pydantic 2.12, pytest (plain functions, fakes for repos, `moto` where a table is needed), DynamoDB, boto3. Tests run from `api/` with `api/.venv/bin/python -m pytest tests -q`.

**Spec:** `docs/superpowers/specs/2026-11-23-entity-rearchitecture-design.md`, section 4.1 and migration step 0.

## Global Constraints

- **No data move.** The only data write is backfilling a top-level `product` attribute on existing `Account` rows (2 rows in prod), with a dry-run default. No table is created, renamed or dropped. `infra/` is not touched, so only the API deploys.
- **API paths, request and response shapes do not change.** The web is not edited in this plan. `settings.account_type` stays written and readable because the web reads it (`user-list-view.jsx`, `file-manager-grid-view.jsx`, `overview-app-view.jsx`).
- **Stored attribute names stay.** The invitation row keeps `invitation_type`, `tournament_id`, `tournament_team_id`. The table stays `TournamentInvitation` and `TournamentInvitationRepo` is not renamed (`tournament_audience.py` and `tournament_match_notification_service.py` use it).
- **Finance stays club-wide for any active workspace admin** (Daniel, 2026-11-18). The capability layer reproduces that rule exactly; it does not narrow it.
- **Existing hard guards stay hard.** `ClubAccountChecker` and `ClubFinanceAdminChecker` keep returning 403 immediately. Only the new router-level guards have a warn mode.
- **Roles:** `admin`, `coach`, `user` are platform roles; `team_owner` is tournament-only (as in `auth.ROLE_HIERARCHY` and the tournaments router today).
- **Commit rules for this repo:** the repo-local git identity is the `juandavid9611` noreply address (do not change it); every commit message ends with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`; PR descriptions end with `🤖 Generated with [Claude Code](https://claude.com/claude-code)`; use English closing keywords (`Closes #N`); code and comments in English, text for Daniel in Spanish.
- **Verification before merge:** `api/.venv/bin/python -m pytest tests -q` green from `api/`, gitleaks scan clean, and the dev soak in Task 7 before enforcement is switched on.

## Review Focus

The spec implies these but no task's happy path exercises them. Each has a test in the task that owns the code.

1. **An account with no `product` and no `settings.account_type`** (legacy rows) must behave as a club, never as "no product" (Task 1).
2. **A partial settings update** (`PUT /accounts/me` with only `timezone`) currently replaces the whole `settings` map and drops `default_workspace` and `account_type`; invitation accept then fails with "Account has no default workspace configured" (Task 2).
3. **A `PUT` that resends `account_type` unchanged** (a form that always posts every field) must still succeed, while a real change must be refused (Task 2).
4. **Unknown product values** (for example `federation`) must be rejected at the API boundary and must not pass a product guard (Tasks 1, 2, 3).
5. **A request for an account that does not exist** must be 403 even in warn mode (Task 3).
6. **A new router prefix added later with no product classification** must fail a test instead of being silently open (Task 3).
7. **A membership row with no `workspace_id`, a disabled admin, or a row from another account** must not grant `finance:manage` (Task 4).
8. **Re-inviting the same email** (pending or accepted) must return the existing row and send no second email; an **expired or revoked** token must never accept (Tasks 5, 6).
9. **An existing user accepting an admin invite** must be promoted even when they already hold another membership (Tasks 5, 6).

## File Structure

| File | Responsibility |
|---|---|
| `api/core/product.py` (create) | `CLUB`, `TOURNAMENT`, `PRODUCTS`, `account_product()`, `product_backfill_updates()` |
| `api/core/account_type.py` (modify) | `is_club()` delegates to `account_product()` |
| `api/core/capabilities.py` (create) | `FINANCE_MANAGE`, `is_active_workspace_admin()`, `capabilities_for()` |
| `api/services/account_service.py` (modify) | writes `product` on create; merges nested settings; refuses a product change |
| `api/api/schemas/accounts.py` (modify) | `account_type` is `Literal["club", "tournament"]` |
| `api/api/accounts.py` (modify) | maps `ProductChangeError` to 400 |
| `api/migrations/backfill_account_product.py` (create) | dry-run-by-default backfill of `Account.product` |
| `api/auth.py` (modify) | `RequireProduct`, `RequireCapability`; the two club checkers become subclasses |
| `api/app.py` (modify) | attaches the soft product guards per router |
| `api/services/finance_access.py` (modify) | uses `capabilities_for()` as the single rule |
| `api/services/invitation_kinds.py` (create) | `InvitationKind` protocol, `AdminKind`, `TeamOwnerKind` |
| `api/services/invitation_service.py` (create) | platform `InvitationService` (issue, rotate, revoke, summary, accept) |
| `api/services/tournament_invitations.py` (create) | `TeamInvitations` (tournament-side create, resend, revoke, list) |
| `api/services/tournament_invitation_service.py` (delete) | replaced by the three files above |
| `api/di.py`, `api/api/invitations.py`, `api/api/admin_invitations.py`, `api/api/public_invitations.py` (modify) | wiring and imports |
| `api/tests/test_product.py`, `test_require_product.py`, `test_product_routes.py`, `test_capabilities.py` (create) | product, guards, route classification, capabilities |
| `api/tests/services/test_account_service.py` (create) | account create and update behavior |
| `api/tests/services/invitation_support.py`, `test_invitation_service.py` (create) | fakes and behavior-pinning tests for invitations |
| `ARCHITECTURE.md` (modify) | document product, capabilities, invitation kinds |

---

### Task 1: Product helper

**Files:**
- Create: `api/core/product.py`
- Modify: `api/core/account_type.py`
- Test: `api/tests/test_product.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `CLUB: str`, `TOURNAMENT: str`, `PRODUCTS: tuple[str, str]`, `DEFAULT_PRODUCT: str`, `account_product(account: dict | None) -> str`, `product_backfill_updates(accounts: list[dict]) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]` (updates, skipped). `is_club(account)` keeps its signature.

- [ ] **Step 1: Write the failing tests**

```python
# api/tests/test_product.py
from core.product import CLUB, PRODUCTS, TOURNAMENT, account_product, product_backfill_updates


def test_top_level_product_wins_over_the_legacy_setting():
    assert account_product({"product": TOURNAMENT, "settings": {"account_type": CLUB}}) == TOURNAMENT


def test_legacy_account_falls_back_to_settings_account_type():
    assert account_product({"settings": {"account_type": TOURNAMENT}}) == TOURNAMENT


def test_missing_everything_counts_as_club():
    for account in (None, {}, {"settings": None}, {"settings": {}}):
        assert account_product(account) == CLUB


def test_empty_product_string_falls_back():
    assert account_product({"product": "", "settings": {"account_type": TOURNAMENT}}) == TOURNAMENT


def test_unknown_value_is_returned_as_is_so_callers_can_reject_it():
    assert account_product({"settings": {"account_type": "federation"}}) == "federation"


def test_products_are_club_and_tournament():
    assert PRODUCTS == (CLUB, TOURNAMENT)


def test_backfill_sets_product_only_where_missing():
    accounts = [
        {"id": "a1", "settings": {"account_type": "tournament"}},
        {"id": "a2", "settings": {}},
        {"id": "a3", "product": "club", "settings": {"account_type": "club"}},
        {"id": "a4", "settings": {"account_type": "federation"}},
    ]
    updates, skipped = product_backfill_updates(accounts)
    assert updates == [("a1", "tournament"), ("a2", "club")]
    assert skipped == [("a4", "federation")]
```

- [ ] **Step 2: Run to verify it fails**

Run (from `api/`): `.venv/bin/python -m pytest tests/test_product.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'core.product'`.

- [ ] **Step 3: Implement**

```python
# api/core/product.py
"""Account product helpers. Pure, so they can be unit-tested without importing auth."""

from typing import Any

CLUB = "club"
TOURNAMENT = "tournament"
PRODUCTS = (CLUB, TOURNAMENT)
DEFAULT_PRODUCT = CLUB


def account_product(account: dict[str, Any] | None) -> str:
    """The product of an account.

    The stored top-level `product` wins. Accounts created before it existed fall back to
    `settings.account_type`, and a missing value counts as club (the web default). An unknown value is
    returned as is, so a caller can reject it instead of silently treating it as a club.
    """
    account = account or {}
    product = account.get("product")
    if product:
        return product
    settings = account.get("settings") or {}
    return settings.get("account_type") or DEFAULT_PRODUCT


def product_backfill_updates(
    accounts: list[dict[str, Any]],
) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """`(updates, skipped)` for the backfill of the top-level `product`.

    `updates` are `(account_id, product)` for accounts that have no `product` yet. Accounts whose legacy
    value is not a known product are returned in `skipped` so a human decides, never guessed.
    """
    updates: list[tuple[str, str]] = []
    skipped: list[tuple[str, str]] = []
    for account in accounts:
        if account.get("product"):
            continue
        product = account_product(account)
        if product in PRODUCTS:
            updates.append((account["id"], product))
        else:
            skipped.append((account["id"], product))
    return updates, skipped
```

```python
# api/core/account_type.py  (replace the file)
"""Account type helpers. Kept for existing callers; the logic lives in core.product."""

from typing import Any

from core.product import CLUB, DEFAULT_PRODUCT, account_product

DEFAULT_ACCOUNT_TYPE = DEFAULT_PRODUCT


def is_club(account: dict[str, Any] | None) -> bool:
    """True when the account is a club. A missing setting counts as club, like the web default."""
    return account_product(account) == CLUB
```

- [ ] **Step 4: Run to verify it passes, including the existing `is_club` tests**

Run: `.venv/bin/python -m pytest tests/test_product.py tests/test_account_type.py -q`
Expected: PASS (all).

- [ ] **Step 5: Commit**

```bash
git add api/core/product.py api/core/account_type.py api/tests/test_product.py
git commit -m "feat(api): resolve an account's product (product, then legacy account_type)"
```

---

### Task 2: Account integrity (product written, immutable, settings merged)

**Files:**
- Modify: `api/services/account_service.py`, `api/api/schemas/accounts.py`, `api/api/accounts.py`
- Create: `api/migrations/backfill_account_product.py`
- Test: `api/tests/services/test_account_service.py`

**Interfaces:**
- Consumes: `account_product`, `PRODUCTS`, `CLUB`, `DEFAULT_PRODUCT` from Task 1.
- Produces: `AccountService.create` now stores a top-level `product` (and keeps `settings.account_type`); `AccountService.update` raises `ProductChangeError(ValueError)` when `settings.account_type` differs from the current product, and merges `settings`, `subscription`, `branding` instead of replacing them; `AccountSettings.account_type` is `Literal["club", "tournament"] | None`.

- [ ] **Step 1: Write the failing tests**

```python
# api/tests/services/test_account_service.py
import pytest
from pydantic import ValidationError

from api.schemas.accounts import (
    AccountBranding, AccountSettings, CreateAccount, UpdateAccount,
)
from services.account_service import AccountService, ProductChangeError


class FakeAccountRepo:
    """DynamoDB `SET field = value` semantics: each top-level field is replaced as a whole."""

    def __init__(self, items):
        self.items = {i["id"]: dict(i) for i in items}

    def get(self, account_id):
        return self.items.get(account_id)

    def put(self, item):
        self.items[item["id"]] = item

    def update(self, account_id, updates):
        self.items[account_id].update(updates)


class FakeMemberships:
    def __init__(self):
        self.created = []

    def create_membership(self, **kwargs):
        self.created.append(kwargs)


def tournament_account(**overrides):
    base = {
        "id": "a1", "name": "Liga", "product": "tournament",
        "settings": {"default_workspace": "ws_main", "timezone": "America/Bogota", "account_type": "tournament"},
        "subscription": {"plan": "free"},
        "branding": {"logo_url": "logo.png", "primary_color": "#fff"},
    }
    base.update(overrides)
    return base


def service(account=None):
    repo = FakeAccountRepo([account or tournament_account()])
    return AccountService(repo, FakeMemberships()), repo


def test_create_writes_product_and_keeps_the_legacy_account_type():
    repo = FakeAccountRepo([])
    svc = AccountService(repo, FakeMemberships())
    account = svc.create(
        CreateAccount(id="a9", name="Liga", settings=AccountSettings(account_type="tournament", default_workspace="ws_x")),
        owner_user_id="u1",
    )
    assert account["product"] == "tournament"
    assert account["settings"]["account_type"] == "tournament"
    assert repo.items["a9"]["product"] == "tournament"


def test_create_without_settings_is_a_club():
    svc = AccountService(FakeAccountRepo([]), FakeMemberships())
    account = svc.create(CreateAccount(id="a9", name="Club"))
    assert account["product"] == "club"
    assert account["settings"]["account_type"] == "club"


def test_partial_settings_update_keeps_the_other_settings():
    svc, repo = service()
    svc.update("a1", UpdateAccount(settings=AccountSettings(timezone="America/Lima")))
    assert repo.items["a1"]["settings"] == {
        "default_workspace": "ws_main", "timezone": "America/Lima", "account_type": "tournament",
    }


def test_partial_branding_update_keeps_the_other_branding_fields():
    svc, repo = service()
    svc.update("a1", UpdateAccount(branding=AccountBranding(primary_color="#000")))
    assert repo.items["a1"]["branding"] == {"logo_url": "logo.png", "primary_color": "#000"}


def test_changing_the_product_is_refused_and_nothing_is_written():
    svc, repo = service()
    with pytest.raises(ProductChangeError):
        svc.update("a1", UpdateAccount(settings=AccountSettings(account_type="club")))
    assert repo.items["a1"]["settings"]["account_type"] == "tournament"


def test_resending_the_same_product_is_accepted():
    svc, repo = service()
    svc.update("a1", UpdateAccount(settings=AccountSettings(account_type="tournament", timezone="America/Lima")))
    assert repo.items["a1"]["settings"]["timezone"] == "America/Lima"


def test_legacy_account_without_product_accepts_its_own_type():
    legacy = tournament_account()
    del legacy["product"]
    legacy["settings"]["account_type"] = "club"
    svc, repo = service(legacy)
    svc.update("a1", UpdateAccount(settings=AccountSettings(account_type="club", currency="USD")))
    assert repo.items["a1"]["settings"]["currency"] == "USD"


def test_unknown_account_type_is_rejected_by_the_schema():
    with pytest.raises(ValidationError):
        AccountSettings(account_type="federation")
```

- [ ] **Step 2: Run to verify it fails**

Run: `.venv/bin/python -m pytest tests/services/test_account_service.py -q`
Expected: FAIL with `ImportError: cannot import name 'ProductChangeError'`.

- [ ] **Step 3: Implement the schema, service, router and backfill script**

```python
# api/api/schemas/accounts.py  (change only the imports and the account_type line)
from typing import Literal

from pydantic import BaseModel


class AccountSettings(BaseModel):
    default_workspace: str | None = "main"
    timezone: str | None = "America/Bogota"
    language: str | None = "es"
    currency: str | None = "COP"
    # The product of the account ("club" full feature set, "tournament" organizer). Mirrors Account.product.
    account_type: Literal["club", "tournament"] | None = "club"
    # Opt-in for the unauthenticated GET /public/clubs/{id}/overview (3D club world). Off unless true.
    public_world_enabled: bool | None = None
```

```python
# api/services/account_service.py  (add the import, the exception, and replace create's settings block and update)
from core.product import DEFAULT_PRODUCT, account_product


class ProductChangeError(ValueError):
    """The product of an account is fixed at creation."""
```

In `create`, build the settings first, then derive the product:

```python
        settings = item.settings.dict() if item.settings else {
            "default_workspace": default_workspace_id,
            "timezone": "America/Bogota",
            "language": "es",
            "currency": "COP",
            "account_type": DEFAULT_PRODUCT,
        }
        # Ensure default_workspace is set if settings were provided
        if "default_workspace" not in settings:
            settings["default_workspace"] = default_workspace_id
        product = settings.get("account_type") or DEFAULT_PRODUCT
        settings["account_type"] = product  # the web still reads this legacy field

        new_account = {
            "id": item.id,
            "name": item.name,
            "created_at": now,
            "updated_at": now,
            "product": product,
            "settings": settings,
            "subscription": item.subscription.dict() if item.subscription else {
                "plan": "free",
                "status": "active",
                "trial_end": None
            },
            "branding": item.branding.dict() if item.branding else {}
        }
```

(delete the old `if "default_workspace" not in new_account["settings"]` block that this replaces), and replace `update`:

```python
    def update(self, account_id: str, item: UpdateAccount) -> dict[str, Any] | None:
        """Update account. `settings`, `subscription` and `branding` are merged into the stored maps (a partial
        update must not drop the other fields), and the product can never change."""
        existing = self.repo.get(account_id)
        if not existing:
            return None

        updates = item.dict(exclude_unset=True, exclude_none=True)
        if not updates:
            return existing

        requested = (updates.get("settings") or {}).get("account_type")
        if requested is not None and requested != account_product(existing):
            raise ProductChangeError("The product of an account cannot be changed.")

        for key in ("settings", "subscription", "branding"):
            if key in updates:
                updates[key] = {**(existing.get(key) or {}), **updates[key]}

        updates["updated_at"] = datetime.now().isoformat()
        self.repo.update(account_id, updates)

        return self.repo.get(account_id)
```

```python
# api/api/accounts.py  (update_current_account: map the error to 400; add the import)
from services.account_service import AccountService, ProductChangeError

    try:
        account = svc.update(account_id, update_account)
    except ProductChangeError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    return account
```

```python
# api/migrations/backfill_account_product.py
#!/usr/bin/env python3
"""
Script: Backfill Account.product

Sets the top-level `product` attribute from the legacy `settings.account_type` (a missing value counts as club)
on every account that does not have it yet. Accounts with an unknown legacy value are listed and skipped.
Never touches any other attribute.

Usage:
    python migrations/backfill_account_product.py            # dry run
    python migrations/backfill_account_product.py --execute  # apply
"""

import argparse
import os
import sys

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.product import product_backfill_updates  # noqa: E402
from repositories.ddb_session import account_table  # noqa: E402


def run(execute: bool) -> None:
    table = account_table()
    accounts = table.scan().get("Items", [])
    updates, skipped = product_backfill_updates(accounts)
    print(f"{len(accounts)} accounts, {len(updates)} to backfill, {len(skipped)} skipped")
    for account_id, product in updates:
        print(f"  {account_id}: product = {product}")
        if execute:
            table.update_item(
                Key={"id": account_id},
                UpdateExpression="SET #p = :v",
                ConditionExpression="attribute_not_exists(#p)",
                ExpressionAttributeNames={"#p": "product"},
                ExpressionAttributeValues={":v": product},
            )
    for account_id, value in skipped:
        print(f"  SKIPPED {account_id}: unknown account_type {value!r}, decide by hand")
    if not execute:
        print("[DRY RUN] Nothing written. Run with --execute to apply.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill Account.product from settings.account_type")
    parser.add_argument("--execute", action="store_true", help="Apply the change (default: dry run)")
    run(parser.parse_args().execute)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run to verify it passes, then the whole suite**

Run: `.venv/bin/python -m pytest tests/services/test_account_service.py -q` then `.venv/bin/python -m pytest tests -q`
Expected: PASS; whole suite green.

- [ ] **Step 5: Commit**

```bash
git add api/services/account_service.py api/api/schemas/accounts.py api/api/accounts.py api/migrations/backfill_account_product.py api/tests/services/test_account_service.py
git commit -m "feat(api): write Account.product, keep it immutable, merge partial account updates"
```

---

### Task 3: Product guards per router (soft first)

**Files:**
- Modify: `api/auth.py`, `api/app.py`
- Test: `api/tests/test_require_product.py`, `api/tests/test_product_routes.py`

**Interfaces:**
- Consumes: `account_product`, `CLUB`, `TOURNAMENT`, `PRODUCTS` (Task 1).
- Produces: `auth.RequireProduct(product: str, *, soft: bool = False)` (callable dependency returning `True` or raising `HTTPException(403)`), `auth.product_enforcement() -> str` (`"warn"` unless env `PRODUCT_ENFORCEMENT=enforce`), and `ClubAccountChecker` as a hard `RequireProduct(CLUB)` subclass. `app.py` attaches `Depends(RequireProduct(..., soft=True))` through `include_router(..., dependencies=...)`.

- [ ] **Step 1: Write the failing tests**

```python
# api/tests/test_require_product.py
import logging

import pytest
from fastapi import HTTPException

from auth import ClubAccountChecker, RequireProduct, product_enforcement
from core.product import CLUB, TOURNAMENT


class FakeAccountSvc:
    def __init__(self, account):
        self.account = account

    def get(self, account_id):
        return self.account


def call(checker, account):
    return checker(account_id="a1", account_svc=FakeAccountSvc(account))


def test_matching_product_passes():
    assert call(RequireProduct(CLUB), {"id": "a1", "product": CLUB}) is True


def test_legacy_account_matches_through_settings_account_type():
    assert call(RequireProduct(TOURNAMENT), {"id": "a1", "settings": {"account_type": TOURNAMENT}}) is True


def test_hard_guard_refuses_the_other_product():
    with pytest.raises(HTTPException) as exc:
        call(RequireProduct(CLUB), {"id": "a1", "product": TOURNAMENT})
    assert exc.value.status_code == 403
    assert exc.value.detail == "This feature is only available for club accounts."


def test_soft_guard_warns_and_lets_the_request_through(monkeypatch, caplog):
    monkeypatch.delenv("PRODUCT_ENFORCEMENT", raising=False)
    with caplog.at_level(logging.WARNING):
        assert call(RequireProduct(CLUB, soft=True), {"id": "a1", "product": TOURNAMENT}) is True
    assert "product mismatch" in caplog.text


def test_soft_guard_enforces_when_the_switch_is_on(monkeypatch):
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "enforce")
    with pytest.raises(HTTPException) as exc:
        call(RequireProduct(CLUB, soft=True), {"id": "a1", "product": TOURNAMENT})
    assert exc.value.status_code == 403


def test_unknown_account_is_refused_even_in_warn_mode(monkeypatch):
    monkeypatch.delenv("PRODUCT_ENFORCEMENT", raising=False)
    with pytest.raises(HTTPException) as exc:
        call(RequireProduct(CLUB, soft=True), None)
    assert exc.value.status_code == 403


def test_unknown_product_value_never_matches(monkeypatch):
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "enforce")
    with pytest.raises(HTTPException):
        call(RequireProduct(CLUB, soft=True), {"id": "a1", "settings": {"account_type": "federation"}})


def test_existing_club_checker_stays_a_hard_guard(monkeypatch):
    monkeypatch.delenv("PRODUCT_ENFORCEMENT", raising=False)
    with pytest.raises(HTTPException):
        call(ClubAccountChecker(), {"id": "a1", "product": TOURNAMENT})
    assert call(ClubAccountChecker(), {"id": "a1", "product": CLUB}) is True


def test_enforcement_mode_defaults_to_warn(monkeypatch):
    monkeypatch.delenv("PRODUCT_ENFORCEMENT", raising=False)
    assert product_enforcement() == "warn"
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "ENFORCE")
    assert product_enforcement() == "enforce"
```

```python
# api/tests/test_product_routes.py
"""Every route prefix of the API must be classified. A new prefix with no classification fails here."""
from fastapi.routing import APIRoute

import app as app_module
from auth import RequireProduct
from core.product import CLUB, TOURNAMENT

# Routers that get a router-level soft guard in app.py.
CLUB_GUARDED = {"/calendar", "/tours", "/votations", "/orders", "/products", "/products_search"}
TOURNAMENT_GUARDED = {"/tournaments"}
# Club prefixes that already carry hard per-route guards (ClubAccountChecker / ClubFinanceAdminChecker).
CLUB_HARD_GUARDED = {
    "/bank-accounts", "/budget-items", "/budget-quantities", "/expenses", "/finance-tournaments",
    "/training-sessions", "/club-tournaments",
}
# Shared by both products or mixed (guarded per route), and unauthenticated routes.
PLATFORM = {
    "/accounts", "/admin-invitations", "/files", "/memberships", "/notifications", "/users",
    "/payment_requests", "/workspaces",
    "/assists_stats", "/top_goals_and_assists", "/wins_draws_loses", "/workspace_assists_stats",
    "/health_check", "/raise_error", "/send_christmas_greetings", "/process_overdue_request_payments",
}
PUBLIC = {"/public"}


def _routes():
    return [r for r in app_module.app.routes if isinstance(r, APIRoute)]


def _segment(route):
    return "/" + route.path.strip("/").split("/")[0]


def _soft_guards(route):
    return {d.dependency.product for d in route.dependencies if isinstance(d.dependency, RequireProduct) and d.dependency.soft}


def test_every_route_prefix_is_classified():
    known = CLUB_GUARDED | TOURNAMENT_GUARDED | CLUB_HARD_GUARDED | PLATFORM | PUBLIC
    unclassified = sorted({_segment(r) for r in _routes()} - known)
    assert not unclassified, f"Classify these prefixes in tests/test_product_routes.py and app.py: {unclassified}"


def test_club_routers_carry_the_club_guard():
    bad = [r.path for r in _routes() if _segment(r) in CLUB_GUARDED and _soft_guards(r) != {CLUB}]
    assert not bad, bad


def test_tournament_router_carries_the_tournament_guard():
    bad = [r.path for r in _routes() if _segment(r) in TOURNAMENT_GUARDED and _soft_guards(r) != {TOURNAMENT}]
    assert not bad, bad


def test_platform_and_public_routes_have_no_soft_product_guard():
    bad = [r.path for r in _routes() if _segment(r) in (PLATFORM | PUBLIC) and _soft_guards(r)]
    assert not bad, bad
```

- [ ] **Step 2: Run to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_require_product.py tests/test_product_routes.py -q`
Expected: FAIL with `ImportError: cannot import name 'RequireProduct' from 'auth'`.

- [ ] **Step 3: Implement**

In `api/auth.py`, add near the other imports:

```python
import logging
import os

from core.product import CLUB, account_product

logger = logging.getLogger(__name__)
```

(`core.account_type.is_club` stays imported for the finance checker until Task 4), then add above `ClubAccountChecker` and replace that class:

```python
def product_enforcement() -> str:
    """'warn' logs a request that reaches the other product's route and lets it through; 'enforce' answers 403.
    Only the router-level guards (soft) honour this switch; ClubAccountChecker always enforces."""
    return "enforce" if os.environ.get("PRODUCT_ENFORCEMENT", "warn").strip().lower() == "enforce" else "warn"


class RequireProduct:
    """Allow the request only when the current account runs `product` (club or tournament).

    `soft=True` is for the router-level guards added in app.py: a mismatch is logged and let through until
    PRODUCT_ENFORCEMENT=enforce. A missing account is always 403."""

    def __init__(self, product: str, *, soft: bool = False) -> None:
        self.product = product
        self.soft = soft

    def __call__(
        self,
        account_id: str = Depends(get_account_id),
        account_svc: AccountService = Depends(get_account_service),
    ) -> bool:
        account = account_svc.get(account_id)
        if account is not None:
            actual = account_product(account)
            if actual == self.product:
                return True
            if self.soft and product_enforcement() == "warn":
                logger.warning(
                    "product mismatch: account %s is %r, the route needs %r", account_id, actual, self.product
                )
                return True
        raise HTTPException(
            status_code=HTTP_403_FORBIDDEN,
            detail=f'This feature is only available for {self.product} accounts.',
        )


class ClubAccountChecker(RequireProduct):
    """Allow the request only when the current account is a club (not a tournament account)."""

    def __init__(self) -> None:
        super().__init__(CLUB)
```

In `api/app.py`, add the imports and the two guard lists, then attach them (club routers that already have hard per-route guards are left as they are, so no extra account read is added):

```python
from fastapi import Depends  # add to the existing fastapi import if it is not there
from auth import RequireProduct
from core.product import CLUB, TOURNAMENT

CLUB_ONLY = [Depends(RequireProduct(CLUB, soft=True))]
TOURNAMENT_ONLY = [Depends(RequireProduct(TOURNAMENT, soft=True))]
```

```python
    app.include_router(calendar_router, dependencies=CLUB_ONLY)
    app.include_router(tours_router, dependencies=CLUB_ONLY)
    app.include_router(products_router, dependencies=CLUB_ONLY)
    app.include_router(search_product_router, dependencies=CLUB_ONLY)
    app.include_router(orders_router, dependencies=CLUB_ONLY)
    app.include_router(votations_router, dependencies=CLUB_ONLY)
    app.include_router(tournaments_router, dependencies=TOURNAMENT_ONLY)
    app.include_router(invitations_router, dependencies=TOURNAMENT_ONLY)
```

(the other `include_router` lines stay unchanged.) Note that `invitations_router` is mounted under `/tournaments`, so it is covered by the same prefix check.

- [ ] **Step 4: Run to verify it passes, then the whole suite**

Run: `.venv/bin/python -m pytest tests/test_require_product.py tests/test_product_routes.py -q` then `.venv/bin/python -m pytest tests -q`
Expected: PASS; whole suite green (existing tests that call routes through `TestClient` use `dependency_overrides` for auth, and `RequireProduct` resolves `get_account_service`; if one of them fails with a 403, give its fake account service an `account_type` or `product` of the right kind, as `FakeAccounts` in `tests/finance/installments_support.py` already does).

- [ ] **Step 5: Commit**

```bash
git add api/auth.py api/app.py api/tests/test_require_product.py api/tests/test_product_routes.py
git commit -m "feat(api): router-level product guards (warn first), every route prefix classified"
```

---

### Task 4: Capability layer, `finance:manage`

**Files:**
- Create: `api/core/capabilities.py`
- Modify: `api/services/finance_access.py`, `api/auth.py`
- Test: `api/tests/test_capabilities.py`

**Interfaces:**
- Consumes: `CLUB`, `account_product` (Task 1).
- Produces: `FINANCE_MANAGE = "finance:manage"`, `is_active_workspace_admin(membership: dict, account_id: str) -> bool`, `capabilities_for(product: str, memberships: Iterable[dict], account_id: str) -> frozenset[str]`, `auth.RequireCapability(capability: str, product: str, missing_detail: str)`. `ClubFinanceAdminChecker` becomes a `RequireCapability` subclass with unchanged behavior and messages. `finance_access.is_club_finance_admin` keeps its signature and now delegates to `capabilities_for`.

- [ ] **Step 1: Write the failing tests**

```python
# api/tests/test_capabilities.py
import pytest
from fastapi import HTTPException

from auth import ClubFinanceAdminChecker
from core.capabilities import FINANCE_MANAGE, capabilities_for, is_active_workspace_admin
from core.product import CLUB, TOURNAMENT
from services.finance_access import is_club_finance_admin

ACC = "a1"


def m(role="admin", status="active", workspace_id="ws1", account_id=ACC):
    row = {"role": role, "status": status, "workspace_id": workspace_id}
    if account_id is not None:
        row["account_id"] = account_id
    return row


def test_active_admin_of_one_workspace_manages_finance_in_a_club():
    assert FINANCE_MANAGE in capabilities_for(CLUB, [m()], ACC)


def test_coach_and_user_do_not():
    assert capabilities_for(CLUB, [m(role="coach")], ACC) == frozenset()
    assert capabilities_for(CLUB, [m(role="user")], ACC) == frozenset()


def test_disabled_admin_does_not():
    assert capabilities_for(CLUB, [m(status="disabled")], ACC) == frozenset()


def test_membership_without_workspace_does_not():
    assert capabilities_for(CLUB, [m(workspace_id=None)], ACC) == frozenset()


def test_membership_of_another_account_does_not():
    assert capabilities_for(CLUB, [m(account_id="other")], ACC) == frozenset()


def test_legacy_row_without_account_id_still_counts():
    assert is_active_workspace_admin(m(account_id=None), ACC) is True


def test_tournament_product_never_manages_club_finance():
    assert capabilities_for(TOURNAMENT, [m()], ACC) == frozenset()


class FakeMembershipService:
    def __init__(self, rows):
        self.rows = rows

    def get_user_account_memberships(self, user_id, account_id):
        return self.rows


@pytest.mark.parametrize("rows", [
    [m()], [m(role="coach")], [m(status="disabled")], [m(workspace_id=None)], [m(account_id="other")],
    [], [m(role="user"), m()],
])
def test_is_club_finance_admin_matches_the_capability(rows):
    svc = FakeMembershipService(rows)
    assert is_club_finance_admin(svc, "u1", ACC) == (FINANCE_MANAGE in capabilities_for(CLUB, rows, ACC))


class FakeAccountSvc:
    def __init__(self, account):
        self.account = account

    def get(self, account_id):
        return self.account


def call(account, rows, sub="u1"):
    return ClubFinanceAdminChecker()(
        account_id=ACC, user={"sub": sub}, account_svc=FakeAccountSvc(account),
        membership_service=FakeMembershipService(rows),
    )


def test_checker_allows_a_club_finance_admin():
    assert call({"id": ACC, "product": CLUB}, [m()]) is True


def test_checker_refuses_a_tournament_account_with_the_club_message():
    with pytest.raises(HTTPException) as exc:
        call({"id": ACC, "product": TOURNAMENT}, [m()])
    assert exc.value.status_code == 403
    assert exc.value.detail == "This feature is only available for club accounts."


def test_checker_refuses_a_non_admin_with_the_finance_message():
    with pytest.raises(HTTPException) as exc:
        call({"id": ACC, "product": CLUB}, [m(role="coach")])
    assert exc.value.status_code == 403
    assert exc.value.detail == "Finance is only available to admins of at least one category of the club."


def test_checker_refuses_an_unknown_account():
    with pytest.raises(HTTPException) as exc:
        call(None, [m()])
    assert exc.value.status_code == 403
```

- [ ] **Step 2: Run to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_capabilities.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'core.capabilities'`.

- [ ] **Step 3: Implement**

```python
# api/core/capabilities.py
"""Capabilities: what a user may do on an account, derived from the account's product and the user's memberships.

Pure, so it can be tested without FastAPI. Roles are never checked directly by new code; they are mapped here.
Memberships are the only source (never JWT claims), and "role" here is the per-workspace membership role.
"""

from typing import Any, Iterable

from core.product import CLUB

FINANCE_MANAGE = "finance:manage"


def is_active_workspace_admin(membership: dict[str, Any], account_id: str) -> bool:
    return (
        membership.get("role") == "admin"
        and membership.get("status", "active") == "active"
        and bool(membership.get("workspace_id"))
        # the membership queries are already scoped by account; old rows may lack the ACCOUNT_ID attribute
        and membership.get("account_id") in (None, account_id)
    )


def capabilities_for(product: str, memberships: Iterable[dict[str, Any]], account_id: str) -> frozenset[str]:
    """Finance is club-wide (Daniel, 2026-11-18): an active admin of at least one workspace of a club account
    manages every bank account, expense and budget item of that account."""
    capabilities: set[str] = set()
    if product == CLUB and any(is_active_workspace_admin(m, account_id) for m in memberships):
        capabilities.add(FINANCE_MANAGE)
    return frozenset(capabilities)
```

In `api/services/finance_access.py`, replace the `_active_admin` helper and `is_club_finance_admin`:

```python
from core.capabilities import FINANCE_MANAGE, capabilities_for, is_active_workspace_admin
from core.product import CLUB

_active_admin = is_active_workspace_admin  # kept for club_admin_ids below


def is_club_finance_admin(membership_service, user_id: str, account_id: str) -> bool:
    """True when the user is an active admin of at least one workspace of the account."""
    if not user_id:
        return False
    memberships = membership_service.get_user_account_memberships(user_id, account_id)
    return FINANCE_MANAGE in capabilities_for(CLUB, memberships, account_id)
```

In `api/auth.py`, add `RequireCapability`, replace `ClubFinanceAdminChecker`, and drop the now-unused `is_club` and `is_club_finance_admin` imports (keep `MembershipService`, `get_membership_service`, `get_current_user` imports as they are):

```python
from core.capabilities import FINANCE_MANAGE, capabilities_for


class RequireCapability:
    """403 unless the account runs `product` and the caller holds `capability` on it (memberships read from
    DynamoDB, never from the JWT). There is no account-admin bypass."""

    def __init__(self, capability: str, product: str, missing_detail: str) -> None:
        self.capability = capability
        self.product = product
        self.missing_detail = missing_detail

    def __call__(
        self,
        account_id: str = Depends(get_account_id),
        user: dict = Depends(get_current_user),
        account_svc: AccountService = Depends(get_account_service),
        membership_service: MembershipService = Depends(get_membership_service),
    ) -> bool:
        account = account_svc.get(account_id)
        if account is None or account_product(account) != self.product:
            raise HTTPException(
                status_code=HTTP_403_FORBIDDEN,
                detail=f'This feature is only available for {self.product} accounts.',
            )
        user_id = user.get("sub")
        memberships = membership_service.get_user_account_memberships(user_id, account_id) if user_id else []
        if self.capability not in capabilities_for(self.product, memberships, account_id):
            raise HTTPException(status_code=HTTP_403_FORBIDDEN, detail=self.missing_detail)
        return True


class ClubFinanceAdminChecker(RequireCapability):
    """Finance is club-wide (Daniel, 2026-11-18): the account must be a club AND the caller an active admin of at
    least one workspace (category) of it. The `workspace_id` query parameter is not used for access."""

    def __init__(self) -> None:
        super().__init__(
            FINANCE_MANAGE,
            CLUB,
            "Finance is only available to admins of at least one category of the club.",
        )
```

- [ ] **Step 4: Run to verify it passes, then the whole suite**

Run: `.venv/bin/python -m pytest tests/test_capabilities.py -q` then `.venv/bin/python -m pytest tests -q`
Expected: PASS; whole suite green (the many finance tests exercise the old rule through the new code).

- [ ] **Step 5: Commit**

```bash
git add api/core/capabilities.py api/services/finance_access.py api/auth.py api/tests/test_capabilities.py
git commit -m "feat(api): capability layer, finance:manage replaces the implicit finance-admin rule"
```

---

### Task 5: Pin the invitation behavior before refactoring

**Files:**
- Create: `api/tests/services/invitation_support.py`, `api/tests/services/test_invitation_service.py`

**Interfaces:**
- Consumes: the current `TournamentInvitationService` (`services/tournament_invitation_service.py`).
- Produces: `make_service() -> tuple[service, Fx]` where `service` exposes `create_admin_invitation`, `create_for_team`, `resend`, `revoke`, `get_public_summary`, `accept`, `list_for_tournament`, and `Fx` holds the fakes (`invitations`, `teams`, `tournaments`, `accounts`, `memberships`, `cognito`, `notifications`, `users`). Task 6 changes only `make_service`, so these tests keep pinning the same behavior through the refactor.

- [ ] **Step 1: Write the support module and the tests**

```python
# api/tests/services/invitation_support.py
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from services.tournament_invitation_service import TournamentInvitationService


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
        return [dict(r) for r in self.rows.values()
                if r.get("tournament_team_id") == team_id and r["email"].lower() == email.lower()]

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
    service = TournamentInvitationService(
        invitation_repo=fx.invitations,
        tournament_repo=fx.tournaments,
        tournament_team_repo=fx.teams,
        account_repo=fx.accounts,
        membership_svc=fx.memberships,
        cognito_wrapper=fx.cognito,
        notifications=fx.notifications,
        user_repo=fx.users,
    )
    return service, fx


def past(days=1):
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
```

```python
# api/tests/services/test_invitation_service.py
from datetime import datetime, timedelta, timezone

import pytest

from tests.services.invitation_support import Fx, FakeAccounts, make_service, past
from services.tournament_invitation_service import InvitationAuthenticationRequired


def team_invite(svc, email="owner@x.com"):
    return svc.create_for_team(account_id="acc1", tournament_id="t1", tournament_team_id="team1", email=email)


def test_admin_invitation_row_and_idempotency():
    svc, fx = make_service()
    first = svc.create_admin_invitation(account_id="acc1", email="Boss@Club.com")
    again = svc.create_admin_invitation(account_id="acc1", email="boss@club.com")
    assert again["id"] == first["id"]
    assert first["invitation_type"] == "admin"
    assert first["status"] == "pending"
    assert "tournament_id" not in first and "tournament_team_id" not in first
    assert len(fx.notifications.admin_invited_calls) == 1


def test_team_invitation_row_expiry_and_idempotency():
    svc, fx = make_service()
    first = team_invite(svc)
    again = team_invite(svc)
    assert again["id"] == first["id"]
    assert first["invitation_type"] == "team_owner"
    assert first["tournament_id"] == "t1" and first["tournament_team_id"] == "team1"
    assert len(first["token"]) >= 40
    days = (datetime.fromisoformat(first["expires_at"]) - datetime.now(timezone.utc)).days
    assert 13 <= days <= 14
    assert len(fx.notifications.team_owner_invited_calls) == 1


def test_public_summary_for_admin_and_team_owner():
    svc, fx = make_service()
    admin = svc.create_admin_invitation(account_id="acc1", email="boss@club.com")
    team = team_invite(svc)
    s_admin = svc.get_public_summary(token=admin["token"])
    s_team = svc.get_public_summary(token=team["token"])
    assert s_admin["invitation_type"] == "admin" and s_admin["tournament_id"] is None
    assert s_admin["organizer_account_name"] == "Liga Norte" and s_admin["email_has_existing_user"] is False
    assert s_team["invitation_type"] == "team_owner"
    assert s_team["tournament_name"] == "Copa" and s_team["team_name"] == "Los Tigres"


def test_expired_pending_invitation_flips_to_expired_and_never_accepts():
    svc, fx = make_service()
    inv = team_invite(svc)
    fx.invitations.rows[inv["id"]]["expires_at"] = past()
    assert svc.get_public_summary(token=inv["token"]) is None
    assert fx.invitations.rows[inv["id"]]["status"] == "expired"
    with pytest.raises(ValueError, match="is expired"):
        svc.accept(token=inv["token"], password="Pw123456!", authenticated_user_id=None, authenticated_email=None)


def test_revoked_invitation_has_no_summary_and_never_accepts():
    svc, fx = make_service()
    inv = team_invite(svc)
    svc.revoke(account_id="acc1", tournament_team_id="team1")
    assert svc.get_public_summary(token=inv["token"]) is None
    with pytest.raises(ValueError, match="is revoked"):
        svc.accept(token=inv["token"], password="Pw123456!", authenticated_user_id=None, authenticated_email=None)


def test_unknown_token_is_invalid():
    svc, fx = make_service()
    with pytest.raises(ValueError, match="Invalid invitation token"):
        svc.accept(token="nope", password="x", authenticated_user_id=None, authenticated_email=None)


def test_accepting_a_team_owner_invitation_as_a_new_user():
    svc, fx = make_service()
    inv = team_invite(svc)
    out = svc.accept(token=inv["token"], password="Pw123456!", authenticated_user_id=None, authenticated_email=None)
    assert out == {"account_id": "acc1", "invitation_type": "team_owner",
                   "tournament_id": "t1", "tournament_team_id": "team1"}
    assert fx.cognito.created[0]["role"] == "user"
    assert fx.users.created[0]["email"] == "owner@x.com"
    assert fx.memberships.created == [
        {"user_id": "sub-owner@x.com", "account_id": "acc1", "workspace_id": "ws_main", "role": "team_owner"}]
    assert fx.teams.rows["team1"]["owner_user_id"] == "sub-owner@x.com"
    assert fx.invitations.rows[inv["id"]]["status"] == "accepted"
    assert fx.invitations.rows[inv["id"]]["accepted_by_user_id"] == "sub-owner@x.com"


def test_accepting_as_a_new_user_needs_a_password():
    svc, fx = make_service()
    inv = team_invite(svc)
    with pytest.raises(ValueError, match="Password required"):
        svc.accept(token=inv["token"], password=None, authenticated_user_id=None, authenticated_email=None)


def test_existing_email_must_authenticate():
    svc, fx = make_service()
    fx.users.by_email["owner@x.com"] = {"id": "u1"}
    inv = team_invite(svc)
    with pytest.raises(InvitationAuthenticationRequired):
        svc.accept(token=inv["token"], password="Pw123456!", authenticated_user_id=None, authenticated_email=None)


def test_authenticated_email_must_match_the_invitation():
    svc, fx = make_service()
    inv = team_invite(svc)
    with pytest.raises(ValueError, match="email does not match"):
        svc.accept(token=inv["token"], password=None, authenticated_user_id="u1", authenticated_email="other@x.com")


def test_admin_invite_promotes_an_existing_user_who_already_has_a_membership():
    svc, fx = make_service()
    fx.memberships.existing = [{"workspace_id": "ws_main", "role": "team_owner"}]
    inv = svc.create_admin_invitation(account_id="acc1", email="owner@x.com")
    out = svc.accept(token=inv["token"], password=None, authenticated_user_id="u1", authenticated_email="owner@x.com")
    assert out["invitation_type"] == "admin"
    assert fx.cognito.field_updates == [("owner@x.com", "custom:role", "admin")]
    assert fx.memberships.role_updates == [
        {"user_id": "u1", "account_id": "acc1", "workspace_id": "ws_main", "role": "admin"}]
    assert fx.memberships.created == []


def test_team_owner_invite_keeps_an_existing_membership_role():
    svc, fx = make_service()
    fx.memberships.existing = [{"workspace_id": "ws_main", "role": "admin"}]
    inv = team_invite(svc)
    svc.accept(token=inv["token"], password=None, authenticated_user_id="u1", authenticated_email="owner@x.com")
    assert fx.memberships.role_updates == [] and fx.memberships.created == []
    assert fx.teams.rows["team1"]["owner_user_id"] == "u1"


def test_accept_needs_a_default_workspace_on_the_account():
    fx = Fx(accounts=FakeAccounts(settings={}))
    svc, fx = make_service(fx)
    inv = team_invite(svc)
    with pytest.raises(ValueError, match="no default workspace"):
        svc.accept(token=inv["token"], password=None, authenticated_user_id="u1", authenticated_email="owner@x.com")


def test_resend_rotates_the_token_on_the_same_row_and_sends_again():
    svc, fx = make_service()
    inv = team_invite(svc)
    again = svc.resend(account_id="acc1", tournament_team_id="team1")
    assert again["id"] == inv["id"] and again["token"] != inv["token"]
    assert len(fx.notifications.team_owner_invited_calls) == 2


def test_resend_without_a_pending_row_creates_one():
    svc, fx = make_service()
    created = svc.resend(account_id="acc1", tournament_team_id="team1")
    assert created["status"] == "pending" and len(fx.invitations.rows) == 1


def test_resend_needs_a_contact_email_and_a_team_of_the_account():
    svc, fx = make_service()
    fx.teams.rows["team1"]["contact_email"] = None
    with pytest.raises(ValueError, match="no contact_email"):
        svc.resend(account_id="acc1", tournament_team_id="team1")
    fx.teams.rows["team1"]["contact_email"] = "owner@x.com"
    fx.tournaments.rows["t1"]["account_id"] = "someone-else"
    with pytest.raises(ValueError, match="not found in account"):
        svc.resend(account_id="acc1", tournament_team_id="team1")


def test_list_for_tournament_is_scoped_to_the_account():
    svc, fx = make_service()
    team_invite(svc)
    fx.invitations.rows["foreign"] = {"id": "foreign", "account_id": "other", "tournament_id": "t1",
                                      "token": "tk", "email": "z@z.com", "status": "pending"}
    listed = svc.list_for_tournament(account_id="acc1", tournament_id="t1")
    assert len(listed) == 1 and listed[0]["account_id"] == "acc1"
```

- [ ] **Step 2: Run against the CURRENT code to verify the tests describe today's behavior**

Run: `.venv/bin/python -m pytest tests/services/test_invitation_service.py -q`
Expected: PASS (every test). These tests describe existing behavior, so they must pass before any refactor. If one fails, the failure is a mismatch between the test and the current code: fix the test (the code is the reference), and if the code looks wrong, note it for the owner instead of changing it here.

- [ ] **Step 3: Commit**

```bash
git add api/tests/services/invitation_support.py api/tests/services/test_invitation_service.py
git commit -m "test(api): pin the current invitation behavior before splitting the service"
```

---

### Task 6: Platform `InvitationService`, kinds and `TeamInvitations`

**Files:**
- Create: `api/services/invitation_kinds.py`, `api/services/invitation_service.py`, `api/services/tournament_invitations.py`
- Delete: `api/services/tournament_invitation_service.py`
- Modify: `api/di.py`, `api/api/invitations.py`, `api/api/admin_invitations.py`, `api/api/public_invitations.py`, `api/tests/services/invitation_support.py`

**Interfaces:**
- Consumes: the repository, account, membership, Cognito, notification and user dependencies already used by the old service; Task 5's tests as the specification.
- Produces:
  - `InvitationKind` protocol: `name: str`, `membership_role: str`, `cognito_role: str`, `promotes_existing: bool`, `summary(inv: dict) -> dict`, `on_accepted(inv: dict, user_id: str) -> None`, `send_email(inv: dict) -> None`.
  - `InvitationService(invitation_repo, account_repo, membership_svc, cognito_wrapper, user_repo, kinds: dict[str, InvitationKind])` with `issue(kind_name, *, account_id, email, target, existing) -> dict`, `create_admin_invitation(*, account_id, email) -> dict`, `rotate(invitation_id) -> dict`, `revoke(invitation_id) -> None`, `get_public_summary(*, token) -> dict | None`, `accept(*, token, password, authenticated_user_id, authenticated_email) -> dict`, and `InvitationAuthenticationRequired`.
  - `TeamInvitations(invitations: InvitationService, invitation_repo, tournament_repo, tournament_team_repo)` with `create_for_team`, `resend`, `revoke`, `list_for_tournament` (same keyword signatures as today).
  - DI: `get_invitation_service() -> InvitationService | None`, `get_team_invitations() -> TeamInvitations | None` (both `None` when `TOURNAMENT_INVITATION_TABLE_NAME` is unset, as today).

- [ ] **Step 1: Create the kinds**

```python
# api/services/invitation_kinds.py
"""What differs between invitation kinds. The platform InvitationService knows only this interface."""

import os
from typing import Protocol


class InvitationKind(Protocol):
    name: str
    membership_role: str
    cognito_role: str
    # An explicit invite always grants the role, even to a user who already has some other membership.
    promotes_existing: bool

    def summary(self, inv: dict) -> dict: ...

    def on_accepted(self, inv: dict, user_id: str) -> None: ...

    def send_email(self, inv: dict) -> None: ...


def _invite_url(inv: dict) -> str:
    base = os.environ.get("BASE_ACTION_URL", "https://jmanage.app").rstrip("/")
    return f"{base}/invite/{inv['token']}"


class AdminKind:
    """Join the account as an admin. Not tied to a tournament or a team."""

    name = "admin"
    membership_role = "admin"
    cognito_role = "admin"
    promotes_existing = True

    def __init__(self, account_repo, notifications):
        self._accounts = account_repo
        self._notifications = notifications

    def summary(self, inv: dict) -> dict:
        return {"tournament_id": None, "tournament_name": None, "tournament_team_id": None, "team_name": None}

    def on_accepted(self, inv: dict, user_id: str) -> None:
        return None

    def send_email(self, inv: dict) -> None:
        account = self._accounts.get(inv["account_id"]) or {}
        self._notifications.admin_invited(
            email=inv["email"],
            organization_name=account.get("name", "tu organización"),
            redirect_url=_invite_url(inv),
        )


class TeamOwnerKind:
    """Join a tournament as the owner of a team (tournament product)."""

    name = "team_owner"
    membership_role = "team_owner"
    # Team-owner invitees keep custom:role="user" in Cognito (unchanged prior behavior).
    cognito_role = "user"
    promotes_existing = False

    def __init__(self, tournament_repo, tournament_team_repo, notifications):
        self._tournaments = tournament_repo
        self._teams = tournament_team_repo
        self._notifications = notifications

    def summary(self, inv: dict) -> dict:
        tournament = self._tournaments.get(inv["tournament_id"]) or {}
        team = self._teams.get(inv["tournament_team_id"]) or {}
        return {
            "tournament_id": inv["tournament_id"],
            "tournament_name": tournament.get("name", ""),
            "tournament_team_id": inv["tournament_team_id"],
            "team_name": team.get("name", ""),
        }

    def on_accepted(self, inv: dict, user_id: str) -> None:
        self._teams.update(inv["tournament_team_id"], {"owner_user_id": user_id})

    def send_email(self, inv: dict) -> None:
        team = self._teams.get(inv["tournament_team_id"])
        self._notifications.team_owner_invited(
            email=inv["email"],
            club_name=(team or {}).get("name", "Equipo"),
            redirect_url=_invite_url(inv),
        )
```

- [ ] **Step 2: Create the platform service**

```python
# api/services/invitation_service.py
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
        return self._kinds[inv.get("invitation_type", DEFAULT_KIND)]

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
```

- [ ] **Step 3: Create the tournament-side facade**

```python
# api/services/tournament_invitations.py
"""Tournament-side invitation operations (team owners). Everything generic is delegated to InvitationService."""

from services.invitation_service import InvitationService


class TeamInvitations:
    def __init__(self, invitations: InvitationService, invitation_repo, tournament_repo, tournament_team_repo):
        self._invitations = invitations
        self._repo = invitation_repo
        self._tournaments = tournament_repo
        self._teams = tournament_team_repo

    def create_for_team(self, *, account_id: str, tournament_id: str, tournament_team_id: str, email: str) -> dict:
        """Idempotent: a pending or accepted invitation for this (team, email) is returned without resending."""
        existing = self._repo.list_by_team_email(tournament_team_id, email)
        return self._invitations.issue(
            "team_owner",
            account_id=account_id,
            email=email,
            target={"tournament_id": tournament_id, "tournament_team_id": tournament_team_id},
            existing=existing,
        )

    def _assert_team_belongs_to_account(self, team: dict | None, account_id: str) -> None:
        """Team items don't store account_id directly; the tournament row does."""
        if not team:
            raise ValueError("Team not found")
        tournament = self._tournaments.get(team.get("tournament_id", ""))
        if not tournament or tournament.get("account_id") != account_id:
            raise ValueError("Team not found in account")

    def resend(self, *, account_id: str, tournament_team_id: str) -> dict:
        """Rotate the token and re-send; covers a team that was first added without an email."""
        team = self._teams.get(tournament_team_id)
        self._assert_team_belongs_to_account(team, account_id)
        email = team.get("contact_email")
        if not email:
            raise ValueError("Team has no contact_email; set it before resending")

        pending = self._repo.list_pending_for_team_email(tournament_team_id, email)
        if pending:
            return self._invitations.rotate(pending[0]["id"])
        return self.create_for_team(
            account_id=account_id,
            tournament_id=team["tournament_id"],
            tournament_team_id=tournament_team_id,
            email=email,
        )

    def revoke(self, *, account_id: str, tournament_team_id: str) -> None:
        """Mark the pending invitation revoked."""
        team = self._teams.get(tournament_team_id)
        self._assert_team_belongs_to_account(team, account_id)
        email = team.get("contact_email")
        if not email:
            return
        for inv in self._repo.list_pending_for_team_email(tournament_team_id, email):
            self._invitations.revoke(inv["id"])

    def list_for_tournament(self, *, account_id: str, tournament_id: str) -> list[dict]:
        invitations = self._repo.list_by_tournament(tournament_id)
        return [i for i in invitations if i.get("account_id") == account_id]
```

- [ ] **Step 4: Point the tests at the new classes (the tests themselves do not change)**

In `api/tests/services/invitation_support.py`, replace the old import and `make_service`:

```python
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
```

and in `api/tests/services/test_invitation_service.py` change the exception import to `from services.invitation_service import InvitationAuthenticationRequired`.

- [ ] **Step 5: Run to verify the pinned behavior still passes**

Run: `.venv/bin/python -m pytest tests/services/test_invitation_service.py -q`
Expected: PASS (every test from Task 5, unchanged).

- [ ] **Step 6: Wire DI and the routers, delete the old service**

In `api/di.py`: replace the import `from services.tournament_invitation_service import TournamentInvitationService` with

```python
from services.invitation_kinds import AdminKind, TeamOwnerKind
from services.invitation_service import InvitationService
from services.tournament_invitations import TeamInvitations
```

and replace `get_tournament_invitation_service` with:

```python
def get_invitation_service() -> InvitationService | None:
    if not os.environ.get("TOURNAMENT_INVITATION_TABLE_NAME"):
        return None
    notifications = get_notification_orchestator()
    account_repo = AccountRepo()
    kinds = {
        "admin": AdminKind(account_repo, notifications),
        "team_owner": TeamOwnerKind(TournamentRepo(), TournamentTeamRepo(), notifications),
    }
    return InvitationService(
        invitation_repo=TournamentInvitationRepo(),
        account_repo=account_repo,
        membership_svc=get_membership_service(),
        cognito_wrapper=get_cognito_wrapper(),
        user_repo=UserRepo(),
        kinds=kinds,
    )


def get_team_invitations() -> TeamInvitations | None:
    platform = get_invitation_service()
    if platform is None:
        return None
    return TeamInvitations(platform, TournamentInvitationRepo(), TournamentRepo(), TournamentTeamRepo())
```

In `get_tournament_team_service`, change `invitation_svc=get_tournament_invitation_service()` to `invitation_svc=get_team_invitations()`. (`TournamentTeamService` only calls `create_for_team`, which `TeamInvitations` provides with the same keywords.)

In `api/api/invitations.py`: import `get_team_invitations` from `di` and `TeamInvitations` from `services.tournament_invitations`, and change the three `svc: TournamentInvitationService = Depends(get_tournament_invitation_service)` parameters to `svc: TeamInvitations = Depends(get_team_invitations)`.

In `api/api/admin_invitations.py`: import `get_invitation_service` and `InvitationService`, and use `svc: InvitationService = Depends(get_invitation_service)`.

In `api/api/public_invitations.py`: import `from services.invitation_service import InvitationAuthenticationRequired, InvitationService` and `get_invitation_service`, and change the two `svc` parameters to `svc: InvitationService = Depends(get_invitation_service)`.

Then delete the old service: `git rm api/services/tournament_invitation_service.py`. Update the comment in `api/migrations/backfill_missing_user_status.py` line 6 and `api/api/payments.py` line 339 from `tournament_invitation_service` to `invitation_service` (comments only).

- [ ] **Step 7: Run the whole suite and check nothing still imports the old module**

Run: `.venv/bin/python -m pytest tests -q` and `grep -rn "tournament_invitation_service\|get_tournament_invitation_service" --include='*.py' . | grep -v .venv`
Expected: suite green; the grep prints nothing.

- [ ] **Step 8: Commit**

```bash
git add -A api
git commit -m "refactor(api): platform InvitationService with kinds, tournament side in TeamInvitations"
```

---

### Task 7: Rollout, enforcement and docs

This task changes no behavior by itself. It ships the work safely and records it. Steps marked **owner OK** write to AWS or flip enforcement, so wait for the owner's go-ahead.

**Files:**
- Modify: `ARCHITECTURE.md`; later `api/auth.py` (the default), `api/tests/test_require_product.py`

- [ ] **Step 1: Document the model**

Add to `ARCHITECTURE.md` (in the tenancy section) a short subsection: *Product* (`Account.product`, `club` or `tournament`, fixed at creation, `core/product.py`), *Guards* (`RequireProduct` soft router guards, `PRODUCT_ENFORCEMENT`, `app.py` lists, `tests/test_product_routes.py`), *Capabilities* (`core/capabilities.py`, `finance:manage`), and *Invitations* (`InvitationService`, kinds, `TeamInvitations`; how to add a kind). Replace the sentence that says account type is "not enforced anywhere".

- [ ] **Step 2: Release to dev, check logs for mismatches**

Run `.venv/bin/python -m pytest tests -q`, scan with gitleaks, push to `develop` (deploys the API to dev; no infra change). Then exercise the dev web as a club account and as a tournament account (home, calendar, tournaments, users, files, invitations accept). Read the dev Lambda logs for `product mismatch`:

```python
# /tmp/product-mismatch-logs.py
import boto3, time
logs = boto3.client("logs", region_name="us-west-2")
start = int((time.time() - 3 * 24 * 3600) * 1000)
pages = logs.get_paginator("filter_log_events").paginate(
    logGroupName="/aws/lambda/jmanage-api-dev", startTime=start, filterPattern='"product mismatch"')
hits = [e["message"].strip() for p in pages for e in p["events"]]
print(len(hits), "mismatches")
for line in sorted(set(hits)):
    print(line)
```

Expected: zero lines, or only lines the owner recognises as a real wrong-product call (for those, decide per route whether the web screen or the classification is wrong; fix before enforcing).

- [ ] **Step 3: Backfill `product` (owner OK for any write)**

Dry-run on dev, then `--execute` on dev: `cd api && .venv/bin/python migrations/backfill_account_product.py` then with `--execute`. For prod, a dry run is a read-only scan of the 2 `Account` rows and needs the owner's OK to run; `--execute` writes and needs a separate OK. Prod has point-in-time recovery on `Account`; check with `describe_continuous_backups` before executing.

- [ ] **Step 4: Release to prod in warn mode**

Open the `develop` → `main` release PR (merge commit, English closing keywords), merge when CI is green, confirm the prod Deploy API ran (the gate only skips it when `infra/` also changed), the Lambda is `Successful`, and read the prod logs for `product mismatch` after real use. Wait at least a few days of normal use.

- [ ] **Step 5: Flip to enforce (owner OK)**

When both dev and prod logs show no unexpected mismatch, change the default in `product_enforcement()` to `"enforce"` (`os.environ.get("PRODUCT_ENFORCEMENT", "enforce")`) and update `test_enforcement_mode_defaults_to_warn` to expect `"enforce"`, with a test that `PRODUCT_ENFORCEMENT=warn` still logs and passes. Commit, release as in step 4, and watch the first day's 403s on the guarded prefixes.

- [ ] **Step 6: Commit**

```bash
git add ARCHITECTURE.md api/auth.py api/tests/test_require_product.py
git commit -m "docs(api): document product, capabilities and invitation kinds; enforce product guards"
```

---

## Self-Review (done while writing)

- **Spec coverage (step 0 of the spec):** `Account.product` enforced and fixed at creation (Tasks 1, 2, 3, 7); API rejects the other product (Task 3, soft then enforced); generic `Invitation` with a kind and a target (Task 6, stored attributes unchanged); capability layer with an explicit finance permission (Task 4); no data move (only the `product` backfill). Out of step 0 on purpose: `Participation`, events, finance model, pillar endpoints.
- **Gap found while planning, needs the owner:** the spec's role table gives a *workspace admin* Financial "for their workspace" and a *club account admin* all workspaces. The data has no account-level admin distinct from a workspace admin (`accounts_roles` is one membership role per account), and finance is club-wide for any active workspace admin by Daniel's 2026-11-18 decision. Task 4 reproduces the current rule and defines no `insights:*` capabilities; those need that decision first (see the open question in the hand-off).
- **Finding fixed here:** `PUT /accounts/me` replaced the whole `settings` map, so a partial update dropped `account_type` and `default_workspace` (Task 2). The web never calls it, so the exposure was API-only.
- **Placeholder scan:** no TBD or TODO; every code step has the code.
- **Type consistency:** `RequireProduct(product, *, soft)`, `RequireCapability(capability, product, missing_detail)`, `capabilities_for(product, memberships, account_id)`, `InvitationService.issue(kind_name, *, account_id, email, target, existing)` and the `TeamInvitations` method names match across tasks, tests and DI.
- **Known limits:** the invitation `accept` race condition (documented in the code) is unchanged; `PaymentRequest` and `workspaces` stay mixed (guarded per route) and are not reclassified; `friendly_scripts` club stats endpoints are left as platform because they are not part of the product boundary decision yet.
