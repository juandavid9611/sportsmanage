# Tournament: Team Owner Invitation + Read-Only View

**Status:** Draft 2026-05-26 | **Slug:** `tournament-team-owner-invite` | **Created:** 2026-05-26

## Goal
Open the tournament domain to a second user persona — the **team owner** — by inviting them via email when a team is added, letting them complete sign-up via an invite link, and dropping them into a read-only tournament view scoped to their team. Payments and additional team-owner capabilities are explicitly out of scope for this slice.

## Approach
Three cooperating pieces wired through the existing multi-tenancy and Cognito auth:

1. **Invitation entity** — a new `TournamentInvitation` DynamoDB table holding the token, the target tournament + team, the email, status, and expiry. Created automatically on team-create (and team-patch) when `contact_email` is present; resendable from the organizer's UI.
2. **Accept-invite flow** — two unauthenticated endpoints (`GET /public/invites/{token}`, `POST /public/invites/{token}/accept`) on the API. The frontend gets a new `/invite/[token]` page that shows the tournament + team, then runs either a Cognito sign-up (new email) or sign-in attach (existing email). On accept the API creates a `Membership` in the organizer's account with role `team_owner`, sets `TournamentTeam.owner_user_id`, and marks the invitation accepted.
3. **Team owner shell** — when the resolved membership role is `team_owner`, the web app renders a slim team-owner shell with a single dashboard: the tournament read-only (standings, fixture, bracket, players) with **their team highlighted and a "My team" header strip pinned at the top**. No edit affordances, no admin tabs.

The flow reuses every piece already in the stack: Cognito for auth, Courier for the invitation email, presigned-URL-style public endpoints, the camelCase Pydantic conventions, and the existing tournament read endpoints (no new read-data shapes — the team-owner view consumes the same `GET /tournaments/{id}` payload, just rendered differently).

## Affected subprojects
- `jmanage-api` (base branch: `develop`) — new invitation domain (router/service/repo/schemas), new `owner_user_id` on `TournamentTeam`, new `team_owner` role accepted by `PermissionChecker`, hook from team-create/patch to invitation create + Courier send.
- `jmanage-web` (base branch: `develop`) — `/invite/[token]` page (unauthenticated route), role-aware shell switch in the dashboard layout, new "team owner dashboard" view, organizer-side invitation status badges + resend action on the team list.
- `jmanage-infra` (base branch: `main`) — new `TournamentInvitation` DDB table with `account_id_index` and `token_index` GSIs; CDK env var injection for the new table name. No schema changes to existing tables (the `owner_user_id` column is a new DDB attribute, no GSI needed for Phase 1).

## Original prompt
> Tournament owners are going to add some teams and they are going to fill the team owner email (this is already done), as soon as they added a team, an email should be send with the invitation, this should allow user (team owner) to finish the inscription by setting a password having a code or something like that in the invite link identifying account (tournament owner account). Once they finish the sign up flow, they should be able to see team owner view (should be a read only version of tournament, maybe something more refined to the scope of the team).

## Lay of the land

### What already exists (reused as-is)
- **`contact_email` on TournamentTeam** — already a settable string via `CreateTeam` / `PatchTeam` (`jmanage-api/api/schemas/tournaments.py:133,144`). This is the trigger we wire the invitation off of. No schema change to existing `CreateTeam`/`PatchTeam` payloads.
- **Multi-tenancy auth** (`jmanage-api/auth.py`):
  - `get_current_user` — Cognito JWT validation.
  - `get_user_accounts` — DynamoDB-backed Membership lookup (source of truth).
  - `PermissionChecker(["admin"])` / `WorkspacePermissionChecker(["admin"])` — role guards used as `Depends()`.
- **Courier integration** — already used by `PaymentRequestService` for transactional emails; same pattern reused for the invitation email template.
- **Public router pattern** (`jmanage-api/api/public_tournaments.py`) — the unauthenticated invitation endpoints follow the same shape: separate router, no auth dependencies, narrow surface.
- **DI wiring** (`jmanage-api/di.py`) — factory pattern for service + repo construction; the new invitation service slots in alongside `get_tournament_team_service`.
- **Frontend dashboard shell** (`jmanage-web/src/layouts/dashboard/*`, role guards via memberships from `get_user_accounts`) — already conditional on roles, so a new role only needs a new branch.

### What's net new
- **`TournamentInvitation` table** (DDB) — fields below. Token is a 32-byte URL-safe random string; opaque to clients.
- **`TournamentTeam.owner_user_id`** (nullable DDB attribute, no GSI in Phase 1).
- **`team_owner` membership role** — added to the allowed-roles set in `auth.py` and to `PermissionChecker` call sites that need it; explicitly *not* granted admin or write powers anywhere.
- **API router** `api/invitations.py` (authenticated: organizer list/resend) + public endpoints on `api/public_invitations.py` (unauthenticated: get-by-token, accept).
- **Service** `services/tournament_invitation_service.py` — create-on-team-add, send-via-courier, accept logic, expiry checks.
- **Repo** `repositories/tournament_invitation_repo_ddb.py` — token-index lookup, account-scoped list, status updates.
- **Frontend** — `/invite/[token]` route (handles signed-out users), team-owner shell + dashboard, organizer "invitation badge" UI on the team list.

### Schema — `TournamentInvitation`

| Field                  | Type          | Notes                                                        |
| ---------------------- | ------------- | ------------------------------------------------------------ |
| `id`                   | string (PK)   | UUIDv4.                                                      |
| `account_id`           | string        | Organizer's account; GSI for org-side listing.               |
| `tournament_id`        | string        | Denormalized for org-side filtering.                         |
| `tournament_team_id`   | string        | The team this invitation is for.                             |
| `email`                | string        | The invited email; copied from `TournamentTeam.contact_email` at create time. |
| `token`                | string        | 32-byte URL-safe random; GSI for the public lookup.          |
| `status`               | enum          | `pending` \| `accepted` \| `expired` \| `revoked`.            |
| `expires_at`           | ISO8601       | `created_at + 14 days`.                                      |
| `accepted_at`          | ISO8601 \| nil |                                                              |
| `accepted_by_user_id`  | string \| nil  | Cognito sub of the user who accepted.                        |
| `created_at`           | ISO8601       |                                                              |
| `updated_at`           | ISO8601       |                                                              |

**Indexes:** `account_id_index` (organizer listing), `token_index` (public accept-flow lookup).

### API surface

**Authenticated (organizer-side, admin only):**
- `GET /tournaments/{tournament_id}/invitations` — list invitations for a tournament.
- `POST /tournaments/{tournament_id}/teams/{team_id}/invitations/resend` — regenerates token, extends expiry, re-sends email.
- `DELETE /tournaments/{tournament_id}/teams/{team_id}/invitations` — revokes pending invitation (sets status `revoked`).

**Triggered (internal, not a direct endpoint):**
- On `POST /tournaments/{tournament_id}/teams` and `PATCH /tournaments/{tournament_id}/teams/{team_id}` — if `contact_email` is set and no pending invitation exists for that (team, email) pair, create one and send the Courier email.

**Public (mounted on a router that does NOT enforce auth — auth is optional and inspected per-request):**
- `GET /public/invites/{token}` — returns `{ tournamentName, teamName, organizerAccountName, email, emailHasExistingUser: bool, status, expiresAt }`. 404 on invalid/expired/revoked. `emailHasExistingUser` lets the frontend pick the right path (sign-in vs sign-up) without a separate roundtrip.
- `POST /public/invites/{token}/accept` — auth is optional; the token itself is the authorization. Two valid request shapes:
  - **Unauthenticated (new user path)** — body `{ password: string }`. The API creates a Cognito user with the invited email (verified, since the magic link proves email ownership) and the given password, then proceeds with attach.
  - **Authenticated (existing user path)** — body `{}`. The frontend has already signed the user in via Cognito before calling this. The API verifies the authenticated user's email matches the invitation email; on mismatch, 403.
  - Common logic after the auth branch:
    1. Re-validate invitation status + expiry; reject if not `pending`.
    2. Create `Membership` in `account_id` with role `team_owner`. Phase 1: account-scoped, no workspace association.
    3. Set `TournamentTeam.owner_user_id = <user id>`.
    4. Mark invitation `accepted`, set `accepted_at` and `accepted_by_user_id`.
  - Response: `{ accountId, tournamentId, tournamentTeamId }` plus — only on the unauthenticated path — fresh Cognito `{ accessToken, refreshToken }` so the new user lands signed in. The authenticated path returns no tokens (the caller already has them).

### Permissions
- New role string `"team_owner"` is added to the membership role enum.
- `PermissionChecker(["admin", "team_owner"])` is **not** used anywhere admin-or-write — team owners get a narrow allowlist:
  - `GET /tournaments/{id}` — full read.
  - `GET /tournaments/{id}/teams`, `GET /tournaments/{id}/players`, `GET /tournaments/{id}/matches`, `GET /tournaments/{id}/standings`, `GET /tournaments/{id}/bracket`, `GET /tournaments/{id}/stats` — full reads.
  - Anything mutating: rejected via the role guard.
- The team-owner view is **multi-tenant safe** because the team owner's membership only exists on the organizer's account; switching to that account is the only way they see the tournament.

### Frontend pieces

- **`/invite/[token]` page** — unauthenticated, fetches `GET /public/invites/{token}`:
  - Shows organizer + tournament + team name + invited email.
  - Two branches:
    - **Email matches an existing user** → "Sign in to accept" → on success, calls `POST /public/invites/{token}/accept` with no password and lands on the team-owner dashboard.
    - **New email** → "Set a password to accept" → calls accept with password, immediately signs in on the returned tokens.
  - Hardened against re-accept (idempotent on `accepted`), bad/expired token (clean error state with a "request a new invite" CTA pointing the user back to the organizer).

- **Role-aware dashboard shell** — in the existing dashboard layout, switch on `currentMembership.role`:
  - `admin` / `coach` / `user` → existing nav (unchanged).
  - `team_owner` → minimal nav: just "Mi torneo" (the team-owner dashboard). No torneos tab, no other sections.

- **Team-owner dashboard** — new route `/dashboard/team-owner/tournament/[id]`:
  - **"Mi equipo"** strip pinned at the top: team logo, team name, organizer name, link to roster.
  - Reuses the existing `BracketView`, `StandingsTable`, `MatchEventTimeline`, `StatTile`, `TournamentDetailView` pieces with edit affordances hidden.
  - Highlights "their team" rows in standings + fixtures (subtle background or border, not a separate filtered list — full tournament visibility per the design call).
  - No invite/admin/payment UI surfaces here.

- **Organizer-side invitation status** on the existing team list (in the auth tournament view):
  - Each team row with `contact_email` shows a small badge: `Pendiente` (yellow) / `Aceptada` (green) / `Expirada` (gray) / `Sin invitación` (no badge if no email).
  - Hover/click reveals "Reenviar invitación" action.

### Design calls already locked in (Auto Mode)
- **Existing-user attach**: if the invited email already belongs to a Cognito user, skip sign-up; the accept-flow just attaches the new `team_owner` membership and the team link. No password change.
- **Invitation expiry**: 14 days. Resendable.
- **Single owner per team**: `TournamentTeam.owner_user_id` is scalar. Multi-owner is a clean follow-up if needed.
- **Team owner view scope**: full tournament read (standings, fixtures, players, bracket all visible) with the user's team highlighted and pinned. Refinement (e.g., filtering down to only their matches) is a Phase 2 call once we see real usage.
- **Idempotency**: re-creating a team with the same `contact_email` while a `pending` invitation exists is a no-op (does not regenerate token, does not re-send). Resend is an explicit organizer action.
- **Role scope**: `team_owner` is an account-level membership for now (not workspace-scoped). This matches how tournaments are read account-scoped today.

### Out of scope for this slice
- Payments (deferred to next slice; design doc remains in head — voucher upload extending `PaymentRequest`).
- Multiple owners per team.
- Team-owner write actions (roster edits, score reporting, etc.).
- Refined "only my team's matches" filtering — view is full tournament with highlighting only.
- Team-owner-initiated tournament browsing / joining — Phase 1 is invite-only.

## Tasks

> Each task is self-contained: exact file paths, the substantive code or shape it introduces where the decision is non-obvious, and manual verification steps. **There is no test framework in this monorepo** — verification is `npm run lint` + `npm run build` + a hands-on click-through per the project's `develop-new-work` workflow. Commit after each task.

### 1. Infra — `TournamentInvitation` DDB table — jmanage-infra

**Files:**
- Modify: `jmanage-infra/jmanage_infra/jmanage_infra_stack.py` — add table block alongside `tournament_match_event_table` (~line 356). Add env var injection on the API Lambda (~line 472). Add grant + CfnOutput.

**Snippet to add (after the match-event table, before product GSIs):**
```python
tournament_invitation_table = dynamodb.Table(
    self, "TournamentInvitation",
    partition_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
    billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
    removal_policy=RemovalPolicy.RETAIN,
    point_in_time_recovery=True,
)
tournament_invitation_table.add_global_secondary_index(
    index_name="account_id_index",
    partition_key=dynamodb.Attribute(name="account_id", type=dynamodb.AttributeType.STRING),
    sort_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
    projection_type=dynamodb.ProjectionType.ALL,
)
tournament_invitation_table.add_global_secondary_index(
    index_name="token_index",
    partition_key=dynamodb.Attribute(name="token", type=dynamodb.AttributeType.STRING),
    projection_type=dynamodb.ProjectionType.ALL,
)
tournament_invitation_table.add_global_secondary_index(
    index_name="tournament_index",
    partition_key=dynamodb.Attribute(name="tournament_id", type=dynamodb.AttributeType.STRING),
    sort_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
    projection_type=dynamodb.ProjectionType.ALL,
)
```

**Wire into API Lambda env:**
```python
"TOURNAMENT_INVITATION_TABLE_NAME": tournament_invitation_table.table_name,
```

**Grant + Output** (near line 628 and ~573):
```python
tournament_invitation_table.grant_read_write_data(api)
CfnOutput(self, "TournamentInvitationTableName",
    value=tournament_invitation_table.table_name,
    description="Name of the TournamentInvitation table")
```

**Verification:**
- `source .venv/bin/activate && cdk diff` — expect a single new DDB resource `TournamentInvitation` with 3 GSIs, one new env var on the API Lambda, one new grant statement. No drift on existing tables.
- `cdk deploy` to dev — confirm CfnOutput prints the new table name.
- Open the AWS console (dev account) → DynamoDB → confirm `TournamentInvitation` is empty + GSIs are `ACTIVE`.

**Commit:** `cd jmanage-infra && git add jmanage_infra/jmanage_infra_stack.py && git commit -m "infra(tournament-invitation): add DDB table + GSIs"`

---

### 2. API — `team_owner` role + allowlist-aware `_meets_required_tier` — jmanage-api

**Why:** Today `_meets_required_tier` uses a strict hierarchy (admin > coach > user). A new `team_owner` role must NOT inherit `user`'s permissions (e.g., calendar/payments). It needs to be an explicit-allowlist role: only the endpoints that name `team_owner` accept it.

**Files:**
- Modify: `jmanage-api/auth.py:170-184` — leave `ROLE_HIERARCHY` unchanged; rewrite `_meets_required_tier` to short-circuit on direct allowlist membership.

**Replace lines 173-183 (function body) with:**
```python
def _meets_required_tier(actual_role: Optional[str], required_permissions: list[str]) -> bool:
    """Whether `actual_role` satisfies `required_permissions`.

    Two-stage check:
      1. Direct allowlist — if `actual_role` is named in `required_permissions`, allow.
         This is what lets non-hierarchical roles (e.g. `team_owner`) gate specific
         endpoints without granting access to anything else.
      2. Hierarchy fallback — for roles in ROLE_HIERARCHY, the minimum-ranked role in
         `required_permissions` defines the threshold; higher-ranked roles pass too.
    """
    if actual_role and actual_role in required_permissions:
        return True
    actual_tier = ROLE_HIERARCHY.get(actual_role or '', 0)
    required_tiers = [ROLE_HIERARCHY[r] for r in required_permissions if r in ROLE_HIERARCHY]
    if not required_tiers:
        return False
    return actual_tier >= min(required_tiers)
```

**Add new module-level constants in `api/tournaments.py` after line 64 (`ALL_ROLES = ...`):**
```python
ALL_ROLES_INCL_TEAM_OWNER = PermissionChecker(required_permissions=["admin", "user", "team_owner"])
```

**Then replace the `dependencies=[Depends(ALL_ROLES)]` on these read endpoints with `ALL_ROLES_INCL_TEAM_OWNER`** (verify exact line numbers when editing; based on grep at planning time):
- `GET /tournaments` (line 74) — list visible to team owners on their account.
- `GET /tournaments/{tournament_id}` (line 92).
- `GET /tournaments/{tournament_id}/groups` (line 145).
- `GET /tournaments/{tournament_id}/teams` (find via grep).
- `GET /tournaments/{tournament_id}/teams/{team_id}` (find via grep).
- `GET /tournaments/{tournament_id}/players` (find via grep).
- `GET /tournaments/{tournament_id}/matches` and `/{match_id}` (find via grep).
- `GET /tournaments/{tournament_id}/standings`.
- `GET /tournaments/{tournament_id}/bracket`.
- `GET /tournaments/{tournament_id}/stats`.

All POST/PATCH/DELETE remain `ADMIN` (no team_owner write access).

**Verification:**
- Add a fake `team_owner` membership in dev DDB for your own user (one-shot manual write or AWS console), then `source .venv/bin/activate && python app.py` and:
  - `curl -H "Authorization: Bearer <token>" -H "x-account-id: <dev-account>" localhost:8085/tournaments` returns 200 with the list.
  - `curl -X POST -H "..." localhost:8085/tournaments -d '{"name":"x","type":"league","sport":"futbol"}'` returns **401** (admin required, team_owner blocked).
  - `curl -H "..." localhost:8085/calendar/events` returns **401** (calendar requires `user`+, team_owner blocked because calendar's `PermissionChecker` doesn't list it).
- For the existing `admin`/`user`/`coach` roles, re-hit any endpoint touched and confirm no regression.

**Commit:** `cd jmanage-api && git add auth.py api/tournaments.py && git commit -m "auth(team-owner): add explicit-allowlist role + open tournament reads"`

---

### 3. API — Cognito `admin_create_confirmed_user` helper — jmanage-api

**Why:** Cognito's default `sign_up` triggers an email-confirmation code flow. For invited team owners, the magic link in the invitation email already proves email ownership, so the user should be created `CONFIRMED` with `email_verified=true` and a permanent password.

**Files:**
- Modify: `jmanage-api/repositories/cognito_idp_actions.py` — add a new method on `CognitoIdentityProviderWrapper` next to `sign_up_user` (~line 101).

**Method to add:**
```python
def admin_create_confirmed_user(self, *, user_email: str, name: str, password: str) -> dict:
    """Create a Cognito user already confirmed and email-verified, with a permanent
    password. Used by the invitation-accept flow where the magic link proves email
    ownership and we don't want the standard sign-up confirmation roundtrip.

    Returns the admin_create_user response dict (which includes the User object with Sub).
    Raises ClientError on failure; caller should catch UsernameExistsException.
    """
    try:
        # Step 1: create the user, suppress the welcome email (we send our own context via Courier).
        create_response = self.cognito_idp_client.admin_create_user(
            UserPoolId=self.user_pool_id,
            Username=user_email,
            UserAttributes=[
                {"Name": "email", "Value": user_email},
                {"Name": "email_verified", "Value": "true"},
                {"Name": "name", "Value": name},
                {"Name": "custom:role", "Value": "user"},
            ],
            MessageAction="SUPPRESS",
        )
        # Step 2: set permanent password — bypasses FORCE_CHANGE_PASSWORD state.
        self.cognito_idp_client.admin_set_user_password(
            UserPoolId=self.user_pool_id,
            Username=user_email,
            Password=password,
            Permanent=True,
        )
        return create_response
    except ClientError as err:
        logger.error(
            "Couldn't admin-create user %s. Code=%s Msg=%s",
            user_email,
            err.response["Error"]["Code"],
            err.response["Error"]["Message"],
        )
        raise
```

**Verification:**
- Open a Python shell against the dev pool: `python -c "from di import get_cognito_wrapper; w = get_cognito_wrapper(); print(w.admin_create_confirmed_user(user_email='test+invite@example.com', name='Invite Test', password='TempPass123!'))"`.
- Confirm the response contains a `User` with `UserStatus: CONFIRMED` and `email_verified: true`.
- Sign in with the temp password via Amplify in the web app → expect direct sign-in (no force-change-password challenge).
- Delete the test user (`w.delete_user('test+invite@example.com')`) to clean up.

**Commit:** `cd jmanage-api && git add repositories/cognito_idp_actions.py && git commit -m "cognito: add admin_create_confirmed_user for invite-accept flow"`

---

### 4. API — Invitation domain (schema + repo + service skeleton) — jmanage-api

**Files:**
- Create: `jmanage-api/api/schemas/invitations.py`
- Create: `jmanage-api/repositories/tournament_invitation_repo_ddb.py`
- Create: `jmanage-api/services/tournament_invitation_service.py`
- Modify: `jmanage-api/di.py` — add `get_tournament_invitation_service()` factory and import.

**`api/schemas/invitations.py`** (use existing camelCase helper from `core/casing.py` — search any other schema in `api/schemas/` for the `camel_alias` import line; copy it verbatim):
```python
from enum import Enum
from datetime import datetime
from pydantic import BaseModel, Field
from core.casing import camel_alias  # match the import other schemas use


class InvitationStatus(str, Enum):
    pending = "pending"
    accepted = "accepted"
    expired = "expired"
    revoked = "revoked"


class TournamentInvitation(BaseModel):
    model_config = camel_alias

    id: str
    account_id: str
    tournament_id: str
    tournament_team_id: str
    email: str
    token: str
    status: InvitationStatus
    expires_at: datetime
    accepted_at: datetime | None = None
    accepted_by_user_id: str | None = None
    created_at: datetime
    updated_at: datetime


class InvitationSummary(BaseModel):
    """Public projection returned by GET /public/invites/{token} — strips token,
    drops org-only fields, adds derived booleans for the frontend."""
    model_config = camel_alias

    tournament_id: str
    tournament_name: str
    tournament_team_id: str
    team_name: str
    organizer_account_name: str
    email: str
    email_has_existing_user: bool
    status: InvitationStatus
    expires_at: datetime


class AcceptInvitationRequest(BaseModel):
    model_config = camel_alias

    password: str | None = None  # required only on the unauthenticated path


class AcceptInvitationResponse(BaseModel):
    model_config = camel_alias

    account_id: str
    tournament_id: str
    tournament_team_id: str
    access_token: str | None = None    # only set on new-user path
    refresh_token: str | None = None   # only set on new-user path
    id_token: str | None = None        # only set on new-user path
```

**`repositories/tournament_invitation_repo_ddb.py`** — model after `repositories/tournament_team_repo_ddb.py` (same boto3 patterns, same `_pk` style). Key methods to implement:
- `create(invitation: dict) -> dict` — `put_item`.
- `get_by_id(invitation_id: str) -> dict | None`.
- `get_by_token(token: str) -> dict | None` — uses `token_index` GSI; expects 0 or 1 result.
- `list_by_account(account_id: str) -> list[dict]` — uses `account_id_index`.
- `list_by_tournament(tournament_id: str) -> list[dict]` — uses `tournament_index`.
- `list_pending_for_team_email(tournament_team_id: str, email: str) -> list[dict]` — scan-and-filter is acceptable here (low row count per team); used for idempotency in Task 5.
- `update_status(invitation_id: str, status: str, **extra_fields) -> dict` — `update_item` with `status`, `updated_at`, and any extra fields (e.g. `accepted_at`, `accepted_by_user_id`).
- Table name from `os.environ["TOURNAMENT_INVITATION_TABLE_NAME"]`.

**`services/tournament_invitation_service.py`** — skeleton with method stubs (bodies filled in Task 5 / Task 7):
```python
import os
import secrets
import uuid
from datetime import datetime, timezone, timedelta
from typing import Optional

INVITATION_TTL_DAYS = 14
TOKEN_BYTES = 32  # 32-byte url-safe random ~ 43 chars


class TournamentInvitationService:
    def __init__(
        self,
        invitation_repo,
        tournament_repo,
        tournament_team_repo,
        account_repo,
        membership_svc,
        cognito_wrapper,
        notifications,
        user_repo,
    ):
        self._invitations = invitation_repo
        self._tournaments = tournament_repo
        self._teams = tournament_team_repo
        self._accounts = account_repo
        self._memberships = membership_svc
        self._cognito = cognito_wrapper
        self._notifications = notifications
        self._users = user_repo

    def create_for_team(self, *, account_id: str, tournament_id: str, tournament_team_id: str, email: str) -> dict:
        """Idempotent: if a pending invitation already exists for this (team, email),
        returns it without resending. Otherwise creates + sends. See Task 5."""
        raise NotImplementedError  # Task 5

    def resend(self, *, account_id: str, tournament_team_id: str) -> dict:
        """Regenerate token, extend expiry, re-send. See Task 5."""
        raise NotImplementedError  # Task 5

    def revoke(self, *, account_id: str, tournament_team_id: str) -> None:
        """Mark the pending invitation revoked. See Task 5."""
        raise NotImplementedError  # Task 5

    def get_public_summary(self, *, token: str) -> Optional[dict]:
        """Returns InvitationSummary dict or None if invalid/expired/revoked. See Task 7."""
        raise NotImplementedError  # Task 7

    def accept(self, *, token: str, password: Optional[str], authenticated_user_id: Optional[str], authenticated_email: Optional[str]) -> dict:
        """See Task 7."""
        raise NotImplementedError  # Task 7

    def list_for_tournament(self, *, account_id: str, tournament_id: str) -> list[dict]:
        invitations = self._invitations.list_by_tournament(tournament_id)
        return [i for i in invitations if i.get("account_id") == account_id]

    @staticmethod
    def _new_token() -> str:
        return secrets.token_urlsafe(TOKEN_BYTES)

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)
```

**`di.py` — wire it up** (after `get_payment_request_service`, ~line 67):
```python
from services.tournament_invitation_service import TournamentInvitationService
from repositories.tournament_invitation_repo_ddb import TournamentInvitationRepo

def get_tournament_invitation_service() -> TournamentInvitationService:
    return TournamentInvitationService(
        invitation_repo=TournamentInvitationRepo(),
        tournament_repo=TournamentRepo(),
        tournament_team_repo=TournamentTeamRepo(),
        account_repo=AccountRepo(),
        membership_svc=get_membership_service(),
        cognito_wrapper=get_cognito_wrapper(),
        notifications=get_notification_orchestator(),
        user_repo=UserRepo(),
    )
```

**Verification:**
- `python app.py` boots without import errors.
- `python -c "from di import get_tournament_invitation_service; s = get_tournament_invitation_service(); print(s.list_for_tournament(account_id='x', tournament_id='y'))"` returns `[]` (empty list, no exceptions).

**Commit:** `cd jmanage-api && git add api/schemas/invitations.py repositories/tournament_invitation_repo_ddb.py services/tournament_invitation_service.py di.py && git commit -m "invitations: scaffold schema + repo + service + DI wiring"`

---

### 5. API — Create / resend / revoke invitation logic + Courier hook — jmanage-api

**Files:**
- Modify: `jmanage-api/services/tournament_invitation_service.py` — implement the three stubs from Task 4 (`create_for_team`, `resend`, `revoke`).
- Modify: `jmanage-api/services/notification_orchestator.py` — add the new template id constant and a new method `team_owner_invited(...)`.
- Modify: `jmanage-api/services/tournament_team_service.py` — call the invitation service after a successful team create or patch when `contact_email` is set.
- Modify: `jmanage-api/di.py` — `get_tournament_team_service()` must accept the new invitation service.

**`notification_orchestator.py` changes** (around line 22, alongside `COURIER_TEMPLATE_TEAM_REGISTERED`):
```python
COURIER_TEMPLATE_TEAM_OWNER_INVITE: str | None = None  # set this to the Courier template ID once created
```
And add a method (alongside `send_user_welcome`, ~line 85):
```python
def team_owner_invited(
    self,
    *,
    email: str,
    organizer_name: str,
    tournament_name: str,
    team_name: str,
    invite_url: str,
) -> dict[str, str | Exception]:
    """Send invitation email. If the Courier template ID isn't configured,
    no-op (returns empty dict) so dev doesn't 500 — but logs a warning."""
    if not self.COURIER_TEMPLATE_TEAM_OWNER_INVITE:
        logger.warning("COURIER_TEMPLATE_TEAM_OWNER_INVITE not configured; skipping email for %s", email)
        return {}
    results: dict[str, str | Exception] = {}
    try:
        results["email"] = self._send_email(
            template_id=self.COURIER_TEMPLATE_TEAM_OWNER_INVITE,
            to_email=email,
            data={
                "organizerName": organizer_name,
                "tournamentName": tournament_name,
                "teamName": team_name,
                "inviteUrl": invite_url,
            },
        )
    except Exception as e:
        results["email"] = e
    return results
```

**`tournament_invitation_service.py` — `create_for_team` implementation:**
```python
def create_for_team(self, *, account_id: str, tournament_id: str, tournament_team_id: str, email: str) -> dict:
    # Idempotency: skip if a pending invitation already exists for this (team, email).
    existing = self._invitations.list_pending_for_team_email(tournament_team_id, email)
    if existing:
        return existing[0]

    now = self._now()
    invitation = {
        "id": str(uuid.uuid4()),
        "account_id": account_id,
        "tournament_id": tournament_id,
        "tournament_team_id": tournament_team_id,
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
    self._send_invitation_email(invitation)
    return invitation


def _send_invitation_email(self, invitation: dict) -> None:
    tournament = self._tournaments.get_by_id(invitation["tournament_id"])
    team = self._teams.get_by_id(invitation["tournament_team_id"])
    account = self._accounts.get_by_id(invitation["account_id"])
    base = os.environ.get("BASE_ACTION_URL", "https://jmanage.app").rstrip("/")
    invite_url = f"{base}/invite/{invitation['token']}"
    self._notifications.team_owner_invited(
        email=invitation["email"],
        organizer_name=(account or {}).get("name", "Organizador"),
        tournament_name=(tournament or {}).get("name", "Torneo"),
        team_name=(team or {}).get("name", "Equipo"),
        invite_url=invite_url,
    )
```

**`resend` implementation:**
```python
def resend(self, *, account_id: str, tournament_team_id: str) -> dict:
    # Find latest pending invitation for the team. If none, look at the team's current
    # contact_email and create one fresh — covers the case where the org first added
    # the team WITHOUT an email, then added it later via PATCH.
    team = self._teams.get_by_id(tournament_team_id)
    if not team or team.get("account_id") != account_id:
        raise ValueError("Team not found in account")
    email = team.get("contact_email")
    if not email:
        raise ValueError("Team has no contact_email; set it before resending")

    existing = self._invitations.list_pending_for_team_email(tournament_team_id, email)
    if existing:
        inv = existing[0]
        # Rotate the token and extend expiry, but keep the same row id.
        now = self._now()
        self._invitations.update_status(
            inv["id"], "pending",
            token=self._new_token(),
            expires_at=(now + timedelta(days=INVITATION_TTL_DAYS)).isoformat(),
            updated_at=now.isoformat(),
        )
        inv = self._invitations.get_by_id(inv["id"])
        self._send_invitation_email(inv)
        return inv
    # No pending row exists → make one.
    return self.create_for_team(
        account_id=account_id,
        tournament_id=team["tournament_id"],
        tournament_team_id=tournament_team_id,
        email=email,
    )
```

**`revoke` implementation:**
```python
def revoke(self, *, account_id: str, tournament_team_id: str) -> None:
    team = self._teams.get_by_id(tournament_team_id)
    if not team or team.get("account_id") != account_id:
        raise ValueError("Team not found in account")
    email = team.get("contact_email")
    if not email:
        return
    for inv in self._invitations.list_pending_for_team_email(tournament_team_id, email):
        self._invitations.update_status(inv["id"], "revoked", updated_at=self._now().isoformat())
```

**`tournament_team_service.py` hook** — after the existing `create_team`/`patch_team` calls successfully persist the team and `contact_email` is set, call:
```python
if (created_team.get("contact_email") or "").strip():
    self._invitation_svc.create_for_team(
        account_id=account_id,
        tournament_id=created_team["tournament_id"],
        tournament_team_id=created_team["id"],
        email=created_team["contact_email"].strip(),
    )
```
Add `invitation_svc` as a constructor arg on `TournamentTeamService`. Update `di.py:get_tournament_team_service` to pass `invitation_svc=get_tournament_invitation_service()`.

**Verification:**
- `python app.py` boots. POST a new tournament team via curl with `contactEmail` set:
  ```
  curl -X POST -H "Authorization: Bearer <admin token>" -H "x-account-id: <id>" \
    localhost:8085/tournaments/<id>/teams \
    -d '{"name":"Test FC","contactEmail":"<your email>"}' -H "Content-Type: application/json"
  ```
  Expect 200; the response is the team; in the DDB console a new `TournamentInvitation` row exists with `status=pending` and a populated `token`.
- POST the same payload again with the same email → DDB shows still **one** invitation row (idempotency works).
- Without `COURIER_TEMPLATE_TEAM_OWNER_INVITE` set, app logs a warning and does not 500.
- Set the template ID, repeat, observe the email arriving with the invite link.

**Commit:** `cd jmanage-api && git add services/tournament_invitation_service.py services/notification_orchestator.py services/tournament_team_service.py di.py && git commit -m "invitations: create-on-team-add + resend + revoke + Courier hook"`

---

### 6. API — Organizer-side invitation router — jmanage-api

**Files:**
- Create: `jmanage-api/api/invitations.py`
- Modify: `jmanage-api/app.py` — register the router.

**`api/invitations.py`:**
```python
from fastapi import APIRouter, Depends, HTTPException
from auth import PermissionChecker, get_account_id
from di import get_tournament_invitation_service
from services.tournament_invitation_service import TournamentInvitationService

router = APIRouter(prefix="/tournaments", tags=["invitations"])
ADMIN = PermissionChecker(required_permissions=["admin"])


@router.get("/{tournament_id}/invitations", dependencies=[Depends(ADMIN)])
def list_invitations(
    tournament_id: str,
    account_id: str = Depends(get_account_id),
    svc: TournamentInvitationService = Depends(get_tournament_invitation_service),
):
    return svc.list_for_tournament(account_id=account_id, tournament_id=tournament_id)


@router.post("/{tournament_id}/teams/{team_id}/invitations/resend", dependencies=[Depends(ADMIN)])
def resend_invitation(
    tournament_id: str,
    team_id: str,
    account_id: str = Depends(get_account_id),
    svc: TournamentInvitationService = Depends(get_tournament_invitation_service),
):
    try:
        return svc.resend(account_id=account_id, tournament_team_id=team_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/{tournament_id}/teams/{team_id}/invitations", dependencies=[Depends(ADMIN)])
def revoke_invitation(
    tournament_id: str,
    team_id: str,
    account_id: str = Depends(get_account_id),
    svc: TournamentInvitationService = Depends(get_tournament_invitation_service),
):
    svc.revoke(account_id=account_id, tournament_team_id=team_id)
    return {"status": "ok"}
```

**`app.py` — register:**
```python
from api.invitations import router as invitations_router
# ...
app.include_router(invitations_router)
```

**Verification:**
- `curl -H "Authorization: Bearer <admin>" -H "x-account-id: <id>" localhost:8085/tournaments/<tid>/invitations` returns the list of invitations created in Task 5.
- `curl -X POST -H "..." localhost:8085/tournaments/<tid>/teams/<team_id>/invitations/resend` rotates the token (verify in DDB).
- `curl -X DELETE -H "..." localhost:8085/tournaments/<tid>/teams/<team_id>/invitations` flips status to `revoked`.
- Repeat each with a `user`-role token → expect 401.

**Commit:** `cd jmanage-api && git add api/invitations.py app.py && git commit -m "invitations: organizer-side router (list/resend/revoke)"`

---

### 7. API — Public invitation router (get summary + accept) — jmanage-api

**Files:**
- Create: `jmanage-api/api/public_invitations.py`
- Modify: `jmanage-api/services/tournament_invitation_service.py` — fill in `get_public_summary` and `accept` (the Task 4 stubs).
- Modify: `jmanage-api/repositories/tournament_team_repo_ddb.py` — add `set_owner(team_id, owner_user_id)` if not already present (small `update_item` setting `owner_user_id`).
- Modify: `jmanage-api/services/membership_service.py` — confirm/expose a `create_membership(user_id, account_id, role)` API; if not present, add it (mirror existing membership write methods).
- Modify: `jmanage-api/app.py` — register the new public router.

**`get_public_summary` implementation:**
```python
def get_public_summary(self, *, token: str) -> Optional[dict]:
    inv = self._invitations.get_by_token(token)
    if not inv:
        return None
    if inv["status"] in ("revoked",):
        return None
    # Lazy-expire: if expired_at < now and still pending, flip to expired and return None.
    if datetime.fromisoformat(inv["expires_at"]) < self._now() and inv["status"] == "pending":
        self._invitations.update_status(inv["id"], "expired", updated_at=self._now().isoformat())
        return None
    tournament = self._tournaments.get_by_id(inv["tournament_id"]) or {}
    team = self._teams.get_by_id(inv["tournament_team_id"]) or {}
    account = self._accounts.get_by_id(inv["account_id"]) or {}
    existing_user = self._users.get_by_email(inv["email"])  # add this if not already on UserRepo

    return {
        "tournament_id": inv["tournament_id"],
        "tournament_name": tournament.get("name", ""),
        "tournament_team_id": inv["tournament_team_id"],
        "team_name": team.get("name", ""),
        "organizer_account_name": account.get("name", ""),
        "email": inv["email"],
        "email_has_existing_user": bool(existing_user),
        "status": inv["status"],
        "expires_at": inv["expires_at"],
    }
```
If `UserRepo.get_by_email` doesn't exist, add it (scan or GSI lookup — verify which by reading `repositories/user_repo_ddb.py`; user table has an `email_index` GSI in most setups; if not, add one in Task 1 — re-check during implementation).

**`accept` implementation:**
```python
def accept(self, *, token: str, password: Optional[str], authenticated_user_id: Optional[str], authenticated_email: Optional[str]) -> dict:
    inv = self._invitations.get_by_token(token)
    if not inv:
        raise ValueError("Invalid invitation token")
    if inv["status"] != "pending":
        raise ValueError(f"Invitation is {inv['status']}")
    if datetime.fromisoformat(inv["expires_at"]) < self._now():
        self._invitations.update_status(inv["id"], "expired", updated_at=self._now().isoformat())
        raise ValueError("Invitation expired")

    user_id: str
    tokens: dict = {}

    if authenticated_user_id and authenticated_email:
        # Authenticated path: enforce email match.
        if authenticated_email.strip().lower() != inv["email"].strip().lower():
            raise ValueError("Authenticated user's email does not match invitation email")
        user_id = authenticated_user_id
    else:
        # Unauthenticated path: must create a new Cognito user.
        if not password:
            raise ValueError("Password required for new user")
        if self._users.get_by_email(inv["email"]):
            raise ValueError("A user with this email already exists; sign in first and retry")
        cognito_resp = self._cognito.admin_create_confirmed_user(
            user_email=inv["email"], name=inv["email"].split("@")[0], password=password,
        )
        # Pull the `sub` (UUID) attribute from the created user.
        user = cognito_resp["User"]
        user_id = next(a["Value"] for a in user["Attributes"] if a["Name"] == "sub")
        # Mirror user into the UserRepo (existing pattern — sign_up_user_flow on UserService does this for new signups).
        self._users.create({"id": user_id, "email": inv["email"], "name": inv["email"].split("@")[0]})
        # Sign in to get tokens.
        sign_in = self._cognito.start_sign_in(user_name=inv["email"], password=password)
        # start_sign_in returns AuthenticationResult on success.
        auth = sign_in.get("AuthenticationResult") or {}
        tokens = {
            "access_token": auth.get("AccessToken"),
            "id_token": auth.get("IdToken"),
            "refresh_token": auth.get("RefreshToken"),
        }

    # Attach membership.
    self._memberships.create_membership(
        user_id=user_id, account_id=inv["account_id"], role="team_owner",
    )
    # Link the team.
    self._teams.set_owner(inv["tournament_team_id"], user_id)
    # Mark accepted.
    now = self._now()
    self._invitations.update_status(
        inv["id"], "accepted",
        accepted_at=now.isoformat(),
        accepted_by_user_id=user_id,
        updated_at=now.isoformat(),
    )
    return {
        "account_id": inv["account_id"],
        "tournament_id": inv["tournament_id"],
        "tournament_team_id": inv["tournament_team_id"],
        **tokens,
    }
```

**`api/public_invitations.py`:**
```python
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Header
from JWTBearer import JWTAuthorizationCredentials
from auth import auth as jwt_bearer  # the JWTBearer instance from auth.py
from di import get_tournament_invitation_service
from services.tournament_invitation_service import TournamentInvitationService
from api.schemas.invitations import (
    InvitationSummary, AcceptInvitationRequest, AcceptInvitationResponse,
)

router = APIRouter(prefix="/public/invites", tags=["public-invitations"])


@router.get("/{token}", response_model=InvitationSummary)
def get_invite(
    token: str,
    svc: TournamentInvitationService = Depends(get_tournament_invitation_service),
):
    summary = svc.get_public_summary(token=token)
    if not summary:
        raise HTTPException(status_code=404, detail="Invitation not found or expired")
    return summary


@router.post("/{token}/accept", response_model=AcceptInvitationResponse)
def accept_invite(
    token: str,
    body: AcceptInvitationRequest,
    svc: TournamentInvitationService = Depends(get_tournament_invitation_service),
    authorization: Optional[str] = Header(None),
):
    """Optional auth. The token itself is the authorization; an attached JWT (when present)
    is verified to confirm the email matches the invitation."""
    user_id: Optional[str] = None
    user_email: Optional[str] = None
    if authorization and authorization.lower().startswith("bearer "):
        try:
            creds: JWTAuthorizationCredentials = jwt_bearer.verify_token(authorization.split(" ", 1)[1])
            user_id = creds.claims.get("sub")
            user_email = creds.claims.get("email")
        except Exception as e:
            raise HTTPException(status_code=401, detail=f"Invalid bearer token: {e}")
    try:
        result = svc.accept(
            token=token, password=body.password,
            authenticated_user_id=user_id, authenticated_email=user_email,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return result
```
> **Note:** `JWTBearer.verify_token` may be named differently in your local `JWTBearer.py` — confirm the method on `auth.py`'s `JWTBearer` import and adapt the call. If verification helpers are not exposed, the cleanest alternative is to make the dependency `auth` optional (FastAPI's `Security(..., auto_error=False)`) and use that on this one endpoint. Verify during implementation.

**Register in `app.py`:**
```python
from api.public_invitations import router as public_invitations_router
# ...
app.include_router(public_invitations_router)
```

**Verification:**
- Create an invitation by adding a team with a brand-new email (via Task 5 path). Grab the `token` value from DDB.
- `curl localhost:8085/public/invites/<token>` (no auth) → returns 200 with `tournamentName`, `teamName`, `organizerAccountName`, `email`, `emailHasExistingUser: false`, `status: pending`.
- `curl -X POST localhost:8085/public/invites/<token>/accept -d '{"password":"TempPass123!"}' -H "Content-Type: application/json"` → returns 200 with `accountId`, tournament IDs, and Cognito `accessToken`/`refreshToken`/`idToken`. DDB shows: invitation `status=accepted`, team has `owner_user_id` set, a new Membership row for the new user with role `team_owner`.
- Re-POST same token → 400 ("Invitation is accepted").
- Tamper token → 404.
- Existing-user path: create another invitation; sign in as that existing user in another tab; `curl -X POST -H "Authorization: Bearer <existing token>" localhost:8085/public/invites/<token>/accept -d '{}' -H "Content-Type: application/json"` → 200, membership attached.

**Commit:** `cd jmanage-api && git add api/public_invitations.py services/tournament_invitation_service.py repositories/tournament_team_repo_ddb.py services/membership_service.py app.py && git commit -m "invitations: public accept flow + team owner link"`

---

### 8. Web — Invitation actions (SWR + axios) — jmanage-web

**Files:**
- Create: `jmanage-web/src/actions/invitation.js`
- Modify: `jmanage-web/src/utils/axios.js` — add `endpoints.invitation.publicGet`, `endpoints.invitation.publicAccept`, `endpoints.invitation.list`, `endpoints.invitation.resend`, `endpoints.invitation.revoke` strings.

**`actions/invitation.js` shape:**
```js
import useSWR from 'swr';
import { fetcher, publicFetcher, endpoints } from 'src/utils/axios';
import axiosInstance from 'src/utils/axios';

export function useGetPublicInvitation(token) {
  const url = token ? endpoints.invitation.publicGet(token) : null;
  const { data, error, isLoading, isValidating, mutate } = useSWR(url, publicFetcher);
  return { invitation: data, invitationLoading: isLoading, invitationError: error, invitationValidating: isValidating, refetch: mutate };
}

export async function acceptInvitation({ token, password }) {
  const url = endpoints.invitation.publicAccept(token);
  // No Authorization header forced — axiosInstance carries it automatically if user is signed in
  // (existing-user path). For new-user path, sign-out before navigating to /invite is the cleanest.
  const res = await axiosInstance.post(url, { password });
  return res.data;
}

export function useGetTournamentInvitations(tournamentId) {
  const url = tournamentId ? endpoints.invitation.list(tournamentId) : null;
  const { data, error, isLoading, mutate } = useSWR(url, fetcher);
  return { invitations: data ?? [], invitationsLoading: isLoading, invitationsError: error, refetch: mutate };
}

export async function resendInvitation({ tournamentId, teamId }) {
  return axiosInstance.post(endpoints.invitation.resend(tournamentId, teamId));
}

export async function revokeInvitation({ tournamentId, teamId }) {
  return axiosInstance.delete(endpoints.invitation.revoke(tournamentId, teamId));
}
```

`publicFetcher` already exists (used by public tournament hooks) — reuse it.

**Verification:**
- From the browser devtools on `npm run dev` (port 3031), `await window.fetch('http://localhost:8085/public/invites/<token>').then(r => r.json())` returns the summary.
- `npm run lint` clean on the new file.

**Commit:** `cd jmanage-web && git add src/actions/invitation.js src/utils/axios.js && git commit -m "invitations(web): action layer (SWR + axios endpoints)"`

---

### 9. Web — `/invite/[token]` unauthenticated page — jmanage-web

**Files:**
- Create: `jmanage-web/src/sections/invitation/invitation-accept-view.jsx`
- Create: `jmanage-web/src/pages/invitation/accept.jsx` (thin page wrapper)
- Modify: `jmanage-web/src/routes/sections/auth.jsx` (or `main.jsx` — confirm which file holds unauthenticated routes by inspecting both) to add the `/invite/:token` route outside the `AuthGuard`.
- Modify: `jmanage-web/src/routes/paths.js` — add `paths.invitation.accept(token)` for typed reference.

**`invitation-accept-view.jsx` outline:**
- Read `token` from `useParams()`.
- `useGetPublicInvitation(token)` → render skeleton, error, or content.
- If `invitation.status !== 'pending'` → terminal screen ("This invitation is <status>. Contact the tournament organizer for a new one.").
- If `invitation.emailHasExistingUser === true`:
  - Show "Sign in to join Team X in Tournament Y".
  - Email input is **prefilled and disabled** with `invitation.email`.
  - Password input + submit. On submit: call Amplify `signIn`, then `acceptInvitation({ token, password: undefined })` (the axios bearer header will be on the request). On success → call `auth.checkUserSession()` to refresh memberships, then `switchAccount(result.accountId)` if available, then `navigate('/dashboard')` → role-aware shell will route to the team-owner dashboard.
- If `invitation.emailHasExistingUser === false`:
  - Show "Set a password to accept your invitation to Team X in Tournament Y".
  - Email input prefilled+disabled, password+confirm-password inputs, submit.
  - On submit: call `acceptInvitation({ token, password })` directly (no Amplify signIn first). The API will create the Cognito user and return tokens.
  - After receiving tokens: hand them off to Amplify (`Amplify.Auth.signIn(email, password)` works — we have a real password now) and then `checkUserSession()` → navigate.

Form validation uses the existing `react-hook-form` + `zod` patterns; copy the structure from `jmanage-web/src/sections/auth/amplify/amplify-sign-up-view.jsx` (or wherever the sign-up form lives — search `react-hook-form` for the closest analog).

**Verification:**
- `npm run dev` → open `http://localhost:3031/invite/<token>` for a real pending invitation (token from Task 5 verification).
- Page shows the right tournament + team + organizer text, prefilled email.
- Submit with a new password → land on `/dashboard`, see team owner shell (rendered in Task 10).
- Open another browser session, sign in as an existing user with the **same email** as another pending invitation → page shows "Sign in to join" flow → submit → success.
- Sign-out, try the same accepted token → terminal "accepted" screen.
- Tamper token (e.g. add `x` to the end) → terminal "not found" screen.
- `npm run lint` and `npm run build` both clean.

**Commit:** `cd jmanage-web && git add src/sections/invitation src/pages/invitation src/routes/sections/auth.jsx src/routes/paths.js && git commit -m "invitations(web): /invite/:token accept page"`

---

### 10. Web — Role-aware shell + team-owner dashboard — jmanage-web

**Files:**
- Modify: `jmanage-web/src/layouts/config-nav-dashboard.jsx` — add a per-item `roles` value `['admin', 'user', 'team_owner']` to whatever you want team owners to also see (probably nothing in the existing list — the team owner shell is a wholly different nav). Better: gate the nav by activeAccountRole at the layout level (next bullet).
- Modify: `jmanage-web/src/layouts/dashboard/main.jsx` (or `layout.jsx` — check which receives `data`) — pick the nav config dynamically: if `user.accountsRoles[user.activeAccountId] === 'team_owner'`, pass a new `teamOwnerNavData` instead.
- Create: `jmanage-web/src/layouts/config-nav-team-owner.jsx` — minimal nav:
  ```js
  export const teamOwnerNavData = [
    {
      subheader: 'Mi torneo',
      items: [
        { title: 'Resumen', path: '/dashboard/team-owner', icon: ICONS.dashboard },
      ],
    },
  ];
  ```
- Create: `jmanage-web/src/sections/team-owner/team-owner-tournament-view.jsx` — the read-only dashboard. Composes existing components without their edit affordances:
  - Top strip: team logo + name, organizer name, tournament name + dates, "My team" label.
  - Tabs/sections: `Standings`, `Fixtures`, `Bracket` (if applicable), `Players` (their team's roster). Reuses `StandingsTable`, `BracketView` (passing the `readOnly` prop introduced in `tournament-parity-cards`), `MatchEventTimeline`, etc.
  - **Highlight their team** in standings + fixtures by passing a `highlightTeamId={team.id}` prop or by checking `row.teamId === team.id` and applying a subtle MUI `sx={{ bgcolor: 'action.hover' }}`.
- Create: `jmanage-web/src/pages/team-owner/index.jsx` — thin page wrapper.
- Modify: `jmanage-web/src/routes/sections/dashboard.jsx` — add `/dashboard/team-owner` route under the existing `AuthGuard`. No `RoleBasedGuard` needed at the route level since the shell switch already filters; but add `RoleBasedGuard` allowing only `team_owner` as belt-and-suspenders.
- **Resolve "their tournament"**: a team owner can in principle own teams in multiple tournaments. Phase 1: fetch the list of `TournamentTeam`s where `ownerUserId === currentUser.id` via a new lightweight endpoint OR query the account's tournaments and find ones where the user is owner of a team. Simplest: new endpoint `GET /me/team-owner/teams` returning `[{tournamentId, tournamentName, tournamentTeamId, teamName}]`. Add this in this task to `api/users.py` (or a new `api/me.py`), and a corresponding hook `useGetMyTeamOwnerTeams()`. If the list has one entry, redirect straight into that tournament view; otherwise show a picker.

**Backend hook for "my teams as owner":**
- Modify: `jmanage-api/api/users.py` (or wherever `/me` endpoints live) — add:
  ```python
  @router.get("/me/team-owner/teams", dependencies=[Depends(PermissionChecker(["team_owner", "admin", "user"]))])
  def my_team_owner_teams(
      user: dict = Depends(get_current_user),
      account_id: str = Depends(get_account_id),
      tt_repo: TournamentTeamRepo = Depends(lambda: TournamentTeamRepo()),
      t_repo: TournamentRepo = Depends(lambda: TournamentRepo()),
  ):
      user_id = user["sub"]
      teams = [t for t in tt_repo.list_by_account(account_id) if t.get("owner_user_id") == user_id]
      result = []
      for team in teams:
          tournament = t_repo.get_by_id(team["tournament_id"])
          if tournament:
              result.append({
                  "tournament_id": team["tournament_id"],
                  "tournament_name": tournament.get("name"),
                  "tournament_team_id": team["id"],
                  "team_name": team.get("name"),
              })
      return result
  ```
- If `tt_repo.list_by_account` doesn't exist, add it (uses the existing `account_id_index` GSI on the `TournamentTeam` table per the infra stack).

**Verification:**
- Sign in as a fresh team owner created via Task 9.
- After sign-in, you land on `/dashboard/team-owner`. The vertical nav shows only "Mi torneo".
- You see your team strip, standings (your team highlighted), fixtures, and players.
- No "create / edit / delete" buttons visible anywhere.
- `npm run lint` + `npm run build` clean. Visually inspect on Chrome.
- Sign in again as an `admin` for the same account → standard nav intact, no regression.

**Commit:** `cd jmanage-web && git add src/layouts/config-nav-team-owner.jsx src/layouts/dashboard/main.jsx src/sections/team-owner src/pages/team-owner src/routes/sections/dashboard.jsx && cd ../jmanage-api && git add api/users.py repositories/tournament_team_repo_ddb.py && git commit -m "team-owner: role-aware shell + read-only dashboard view"`

> **Note:** Two-repo commit. Do them as two separate commits — one in `jmanage-api`, one in `jmanage-web` — per the project's `jmanage solo dev workflow` memory.

---

### 11. Web — Organizer-side invitation badges + resend UI — jmanage-web

**Files:**
- Modify: `jmanage-web/src/sections/tournament/team-card.jsx` (or wherever each team renders in the tournament-detail view — search for `contact_email` to locate).
- Optionally: a small `<InvitationBadge invitation={inv}/>` subcomponent under `src/sections/tournament/invitation-badge.jsx` to keep the row clean.

**Behavior:**
- In the team row/card, when the team has a `contactEmail` set:
  - Fetch the tournament's invitations via `useGetTournamentInvitations(tournamentId)` (from Task 8) at the parent level, pass to each card.
  - Find the latest invitation for this team (`invitations.find(i => i.tournamentTeamId === team.id)`).
  - Render a small chip:
    - `pending` → yellow "Pendiente"
    - `accepted` → green "Aceptada"
    - `expired` → gray "Expirada"
    - `revoked` → red "Revocada"
    - none → no chip (or "Sin invitación").
  - Add a small "Reenviar invitación" menu item (admin only) that calls `resendInvitation({ tournamentId, teamId: team.id })`. After success: `refetch()` from the hook to update the badge. Show a toast.
  - Add "Revocar invitación" alongside resend; calls `revokeInvitation`.

**Verification:**
- Open the auth tournament detail view as admin → each team with a contactEmail shows a status chip.
- Click "Reenviar invitación" → toast confirms, chip stays "Pendiente", DB shows rotated token, email re-sent.
- Click "Revocar invitación" → chip flips to "Revocada".
- Accept the invitation in another browser → reload the org view → chip flips to "Aceptada".
- `npm run lint` + `npm run build` clean.

**Commit:** `cd jmanage-web && git add src/sections/tournament && git commit -m "invitations(web): organizer-side status badges + resend/revoke"`

---

## Verification gate (apply at end, before declaring done)

Per `jmanage verification gates` memory — these run **project-wide**, not just on touched files:

- `cd jmanage-api && source .venv/bin/activate && python -c "import app"` — confirms no import errors on the wired-up DI graph.
- `cd jmanage-web && npm run lint && npm run build` — full lint + production build pass.
- `cd jmanage-infra && source .venv/bin/activate && cdk synth` — synth has no diagnostics.

End-to-end smoke test:
1. As an org admin, create a tournament + a team with a never-seen-before email. Confirm an invitation row appears, email arrives (or warning logs if Courier template not yet configured).
2. In a private window, open `/invite/<token>`. Set a password. Land in team-owner shell.
3. Verify the team-owner can read tournament data but cannot mutate (try `POST /tournaments/.../teams` — 401).
4. Back as org admin, "Reenviar" works on a pending row; "Revocar" works.
5. Try expired path: manually edit `expires_at` in DDB to a past date and re-hit `/invite/<token>` — page shows terminal "expired" state.
