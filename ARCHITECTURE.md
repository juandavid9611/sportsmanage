# SportsManage — Architecture & Core Concepts

A guide for working across the three parts of the **SportsManage** monorepo
(formerly *jmanage*, see `docs/NAMING.md`). Each part has its own `CLAUDE.md` with
local commands and conventions; this document ties them together so a new
feature can be reasoned about end-to-end.

```
sportsmanage/
├── api/      # FastAPI backend (Python 3.12) — runs on AWS Lambda
├── web/      # React 18 + Vite SPA — deployed on Vercel
├── infra/    # AWS CDK (Python) — provisions everything
├── docs/     # shared docs, plans, MIGRATION.md
├── tools/    # helper scripts
└── .github/workflows/   # CI on every PR (api, infra, web); deploys are path-filtered
```

The three parts are deployed independently (path-filtered deploy workflows) but
share the AWS resources provisioned by `infra/` (DynamoDB tables, Cognito
User Pool, S3 bucket). The api zip is read by CDK from
`../api/lambda_function.zip` (relative to `infra/`), so `api/` and `infra/`
must stay side by side at the repository root.

---

## 1. Product domain

SportsManage is a multi-tenant SaaS for managing sports clubs / academies.
The domain hierarchy is:

```
Account                       (a club / organization, top-level tenant)
└── Workspace                 (a team or division within the account)
    └── User memberships      (a User has a role per Workspace)
```

Major sub-domains (one folder per domain on both api and web):

| Domain          | What it represents                                                   |
|-----------------|----------------------------------------------------------------------|
| **Event**       | A club event (training, match, other): schedule, results, details, and for a match its competition. One record (`ClubEvent` table); see "Event (canonical)". Its people (RSVP, attendance, call-up, stats) are Participations |
| **Tournament**  | Tournaments → Groups → Teams → Players → Matches → Match events      |
| **Competition / RosterEntry** | The club's record of a tournament it plays in and its players. Stored in `ClubTournament` and `ClubRosterEntry` (names kept on purpose, ids unchanged); served to the web by `/club-tournaments`; `CompetitionService` (`services/competition_service.py`) is the account-wide reader for other modules; `core/competition.py` defines the subject key `competition#<id>` that finance uses from step 4. |
| **PaymentRequest** | Invoicing — fees, dues, late penalties; processed nightly        |
| **Order / Product** | E-commerce shop (club store)                                    |
| **Votation**    | Monthly player-of-the-month voting                                   |
| **File**        | File manager (S3-backed)                                             |
| **Notification**| Multi-channel (in-app, email via Courier, push via OneSignal)        |

---

## 2. Multi-tenancy model

Every entity in the system is scoped to an `account_id`. This is the
fundamental tenancy boundary.

### Account → Workspace → Membership

- **Account**: top-level tenant. `Account` table keyed by `id`. Has
  `settings` (timezone, language, currency), `subscription` (plan, status),
  `branding` (logo, colors).
- **Workspace**: a sub-grouping inside an account (often a team).
  `Workspace` table keyed by `id`, with `account_id_index` GSI.
- **Membership**: the user-to-account-and-workspace link, with a per-membership
  role. **Memberships are the source of truth**, not Cognito custom attributes
  (those are stale by design).
  - PK = `USER#{user_sub}`
  - SK = `ACCOUNT#{account_id}#WORKSPACE#{workspace_id}`
  - GSI `byAccount` (`ACCOUNT_ID` PK, `USER_ID` SK)
  - GSI `byWorkspace` (`WORKSPACE_ID` PK, `USER_ID` SK)
  - Status: `active` / `disabled`. Roles: `admin`, `user` (account-level);
    `admin`, `coach`, etc. (workspace-level)

### How tenancy is enforced

**On every request**, the API resolves a tuple `(user_sub, account_id, role)`:

1. `get_current_user` — validates the Cognito JWT, returns `claims`.
2. `get_user_accounts` — queries the Memberships table for `USER#{sub}` and
   returns `{account_ids, accounts_roles, user_id}`. **This is a real-time
   lookup, not from JWT claims**, to avoid stale data after role changes.
3. `get_account_id` — picks the active account from the `X-Account-Id`
   header, then falls back to the `account_id` query param, then to the
   first membership. Rejects if the user has no membership for it.
4. `PermissionChecker(["admin"])` — account-level role guard, used as
   `Depends()`.
5. `WorkspacePermissionChecker(["admin"])` — workspace-level role guard
   (resolves `workspace_id` from query param, looks up role via
   MembershipService).

Everything that follows in the request handler **must** filter or write
with `account_id` — this is the bug-prone seam, so always:

- Repos accept `account_id` and reject cross-tenant reads (e.g.
  `event_repo.get(event_id, account_id)` returns `None` if the item's
  `account_id` doesn't match).
- Each entity table has an `account_id_index` GSI so list-by-account is a
  query, not a scan.
- S3 keys are prefixed with `{env}/accounts/{account_id}/...` (see
  `repositories/s3_keys.py`).

### Product, guards, capabilities and invitations

**Product.** Every account runs one product, `club` or `tournament`
(`Account.product`, constants in `api/core/product.py`). It is fixed at
creation: `AccountService.create` writes it, and `AccountService.update`
refuses a `settings.account_type` that differs from the account's current
product (`ProductChangeError`, returned as HTTP 400 by `PUT /accounts/me`). `account_product(account)` is the single resolver: the
top-level `product` wins; accounts created before it existed fall back to the
legacy `settings.account_type` (still written for compatibility), and a missing
value counts as `club`. `api/migrations/backfill_account_product.py` fills the
top-level field on old rows (dry run by default, `--execute` to write).

**Guards** (`api/auth.py`).
- `RequireProduct(product, soft=False)` answers 403 when the current account
  runs the other product. `api/app.py` attaches soft guards per router
  (`CLUB_ONLY`, `TOURNAMENT_ONLY`). A soft guard honours
  `PRODUCT_ENFORCEMENT`: in `enforce` (the default, also for an unset, empty
  or mistyped value, which also alerts) it answers 403; in `warn` it logs
  `product mismatch` and lets the request through. `PRODUCT_ENFORCEMENT=warn`
  is the documented way back. Changing a Lambda environment variable with
  `aws lambda update-function-configuration --environment` REPLACES the whole
  variable map: read the current map, merge and write it back, or use the
  console. Warn mode lets
  through only a known product that differs from the route's: a missing
  account, an unknown product value, and the hard guard are always 403 (an
  account with no product at all resolves to `club`, see above).
  `account_product(None)` is `club`, so a caller must check that the account
  exists itself.
  `ClubAccountChecker` is a hard guard and always enforces.
- `api/tests/test_product_routes.py` fails when a router prefix is not
  listed in one of its sets (club, tournament, hard-guarded club, platform,
  public), so a new route cannot ship unclassified by accident. Add the prefix
  there and, if it is product-specific, a guard in `app.py`.

**Capabilities** (`api/core/capabilities.py`). New code checks a capability,
not a role. `capabilities_for(product, memberships, account_id)` maps
memberships (never JWT claims) to a set. Today there is one,
`finance:manage`: club-wide, held by any active workspace admin of a club
account. `RequireCapability(capability, product, missing_detail)` is the
guard; `ClubFinanceAdminChecker` is its finance instance.

**Invitations.** `InvitationService` (`api/services/invitation_service.py`)
is the platform service: it issues, rotates, revokes, summarises and accepts
invitations, and delegates what differs to an `InvitationKind`
(`api/services/invitation_kinds.py`): `membership_role`, `cognito_role`,
`promotes_existing`, `summary`, `on_accepted`, `send_email`. Kinds today are
`AdminKind` (`admin`) and `TeamOwnerKind` (`team_owner`, also the default for
rows written before `invitation_type` existed). `TeamInvitations`
(`api/services/tournament_invitations.py`) is the tournament-side facade
(create, resend, revoke, list per team). Rows are still stored in the
`TournamentInvitation` table with unchanged attributes. To add a kind:
implement `InvitationKind`, register it in the `kinds` map in `api/di.py`, and
call `InvitationService.issue(kind_name, account_id=..., email=..., target=...,
existing=...)` from the new feature's service.

### Partners ("aliados")

Companies with an agreement with a club (shops and a physiotherapy lab) get their own users and portal, separate
from the club's users. Phase 1 (roles, auth, club management); plan and the open decisions in
`docs/superpowers/plans/2026-12-21-portal-aliados.md`.

- **Storage** (three `club_table`s): `Partner` (the company; `account_id` = the club that created it, the only one
  that edits its data), `PartnerLink` (one row per (partner, club), id `{partner_id}#{account_id}`, `status`
  `active`/`disabled`, GSI `partner_index`), `PartnerUser` (one row per partner user, id = Cognito sub,
  `partner_id`, GSI `partner_index`). Rules in `api/core/partners.py`, service `api/services/partner_service.py`.
- **Roles.** A partner user has a Membership in each club it works with, in the club's default workspace, with role
  `aliado_comercial` or `aliado_salud` (from the partner's type). These roles are tier 0 (outside
  admin > coach > user, like `team_owner`): they pass only guards that name them. `api/tests/partners/
  test_partner_route_gates.py` walks every route and fails if a partner role reaches anything outside its allowlist
  (`/accounts/my-accounts`, its own `/users/{id}` through `RolesOrSelf`, its own notifications and memberships,
  `/partner-portal/*`). The membership listings (`list_by_account`, `get_workspace_memberships`) leave partner rows
  out, so partners never show up as club members (users page, charges, insights, public counts); only
  `PartnerService` asks for them (`include_partners=True`).
- **Separate users.** An email with any club membership (any status) cannot be invited or accept as a partner user,
  and a user belongs to one partner.
- **Invitations.** `PartnerKind` (one per partner role) on the platform `InvitationService`; the row carries
  `partner_id`. `check_open` refuses before any user is created when the link is not active; `before_accept`
  refuses a club user before any membership is written. Email template `COURIER_TEMPLATE_PARTNER_INVITE` (unset:
  no email); the admin screen shows the link to copy or send by WhatsApp.
- **Routes.** `/partners` (club admin, `ClubAccountChecker`): list, create, edit, `PUT /{id}/link` (deactivating
  disables every membership of its users in that club, so they lose access at once), invitations (create, resend,
  revoke), `PUT /{id}/users/{user_id}/status`. `/partner-portal/me` (partner roles): its company and active clubs;
  every portal route resolves the partner from `PartnerUser` and refuses an inactive link (second lock).
- **Web.** Admin: `/dashboard/aliados`. Portal: `/aliados` (same layout, own menu `layouts/config-nav-partner.jsx`),
  `/aliados/login` (the regular sign-in with `?portal=aliados`). `PartnerRedirectGuard` sends partner users from
  `/dashboard` to `/aliados`; `PartnerOnlyGuard` keeps everybody else out of `/aliados`.
- **Seeds.** `api/migrations/seed_partners.py --account-id <id> [--execute]`: the four partners of CD Vittoria,
  idempotent, refuses production.

### Event (canonical)

A club event (training, match or other) is ONE record, an **Event**, in the `ClubEvent` table (env
`CLUB_EVENT_TABLE_NAME`). It holds scheduling, scores and the detail fields, and for a match the opponent, the
competition and `lineup_saved_at`. Every per-person fact of the event (RSVP, attendance, call-up, stats) is a
Participation row (see "Participation").
The pure rules are in `api/core/events.py`, storage in `api/repositories/event_repo_ddb.py` (`EventRepo`), every
read and write in `api/services/event_service.py` (`EventService`). History of the term change: `docs/NAMING.md`.

**The item** (absent values are omitted, never stored as None; index keys are never empty strings):
`id`, `account_id`, `workspace_id`, `type` (`training`, `match`, `other`, derived from `category`), `category`
(exactly `match`, `training`, `friendly`, `other`; the web labels them Partido, Entrenamiento, Amistoso, Otro; a
`friendly` is of type `match` and counts wherever a match counts, because readers filter by `type`; any other value
is a 400), `title` (typed for a match, friendly or other; for a training ALWAYS generated from its start,
"Entrenamiento <Weekday> <d> de <Month> de <yyyy> - <h:mm AM/PM>" in America/Bogota, and a typed one is ignored),
`start_at`/`end_at` (ISO-8601 UTC, whole seconds; a match-only event is all day at midnight
America/Bogota), `all_day`, `location`, `description`, `color`, `scores`, `images`, `services`, `content`, `tags`,
`publish`, `staff`, `opponent`, `competition_id`, `lineup_saved_at` (when a coach last saved the call-up: the match
counts as "registrada"; set by every lineup save, removed when the event leaves its competition),
`calendar_event_id`, `club_match_id`, `created_at`, `updated_at`; the copy sets `migrated_at` and
`migration_digest`, every app write sets `app_written_at`. GSIs: `account_id_index`, `account_start_index`,
`workspace_start_index`, `competition_index`, `calendar_index`, `match_index`. Events created before the
participation fold carried the retired maps `participants`, `bookers` and `lineup`. On 2026-11-26, in the cleanup
(release C of the fold-in plan), a one-off script stripped them from the stored items; the script was deleted
afterwards (it is kept on the unmerged branch `feat/strip-event-maps`). `core.events.RETIRED_ATTRIBUTES` still keeps
any leftover off the wire and out of the bodies.

**Details marker.** `has_details` (stored, on the wire, never in a body) says whether the event has what the old
details record held (attendance, results, images): the copy sets it when the old group had one; events created on
the calendar or as details have it; a competition match created off the calendar does not, until it is put on the
calendar. A sign-up records attendance only when it is True, and the readers count the event only when it is True;
the id never decides.

**Ids (D3, D4).** Migrated events keep the id the read model used (the old details id, else `cal_<calendar id>`,
else `cm_<match id>`); new events get a uuid4 hex. `calendar_event_id` is the legacy calendar id (an event created
on the calendar gets its own id), `club_match_id` the legacy match id (a new competition match: its own id).
`EventRepo.resolve(id)` tries the event id, then `calendar_index`, then `match_index`, so every old id keeps
working. Every read checks `account_id` (also per GSI row) and every write is conditioned on it.

**`/events` (`api/api/events.py`, `CLUB_ONLY`, snake_case wire):**

| Route | Permission |
|---|---|
| `GET /events?workspace_id=&since=&until=&type=&competition_id=&limit=&cursor=` | workspace member (`user`+); `since` optional (without it the whole history is paged); with it the window is at most 366 days; cursors are checked against the workspace and window |
| `GET /events/{id}` | account `admin`/`user` |
| `POST /events?workspace_id=`, `PUT /events/{id}?workspace_id=`, `DELETE /events/{id}?workspace_id=` | workspace `admin`/`coach`; 400 when the event is in another workspace; the workspace never changes |
| `POST /events?workspace_id=&competition_only=true` | workspace `admin`/`coach`; creates a competition match as the old club-tournament match create (not on the calendar, no notice, no details, `club_match_id` = its id); 400 without `competition_id`; without the flag the create is unchanged |
| `DELETE /events/{id}/competition?workspace_id=` | workspace `admin`/`coach`; `EventService.remove_from_competition`: an event on the calendar or with details only leaves its competition (answers `{"event_id", "outcome": "removed_from_competition"}`), a bare match is deleted (`"outcome": "deleted"`); 404 when missing, 400 in another workspace, 503 while frozen |
| `POST /events/{id}/participate?workspace_id=` | workspace `user`/`coach`/`admin`; `{value: bool}`, the caller's RSVP (rules in "Participation") |
| `GET /events/{id}/participations?workspace_id=` | account `admin`/`user`, the event in that workspace; `{event_id, items, summary}` |
| `PATCH /events/{id}/participations/{person_id}?workspace_id=` | workspace `admin`/`coach`; partial `{attended?, late?, goals?, assists?, yellow_card?, red_card?, mvp?}`, answers the row view; `person_id` is a user id or the URL-encoded `guest%23<roster entry id>`; 409 after a lost race |
| `PUT /events/{id}/lineup?workspace_id=` | workspace `admin`/`coach`; `{entries: [{roster_entry_id, called_up, lineup_status: starter, sub or "", minutes}]}`, at most 99 entries (one transaction) |
| `POST /events/{id}/images/presign`, `POST /events/{id}/images` | workspace `admin`/`coach`; keys `{env}/accounts/{a}/events/{id}/{file}` (older images keep their stored keys) |

**People on the wire.** Every event view (the list, `GET /events/{id}` and every write answer) carries
`participations` (the row views) and `participation_summary` (`going`, `attended`, `present`, `called_up`).
`include=participations` is still accepted on the list, the item and every write answer and changes nothing (the
web sends it). The old per-person wire (the `participants`/attendance/`lineup` maps on the views, the two
`{name, value}` patch routes, the lineup `status` alias) was removed in P2 of the fold-in plan: an old bundle gets
the new wire and 404 on the old patch routes.

**Write freeze.** Every write first calls `EventWrites.check()` (`api/services/event_writes.py`): with
`EVENT_WRITES=frozen` on the Lambda every event write answers 503 `{"detail": "Mantenimiento: los eventos no se
pueden editar por unos minutos."}`; `on`, unset or anything else allows writes. Reads keep working. Change it in the
console or by read-merge-write of the whole env map (a `cdk deploy` rewrites the map).

**People writes.** Every per-person write goes through `ParticipationService` (`api/services/
participation_service.py`), called by `EventService`; there are no mirrors. Deleting an event deletes the event
first, then its rows (an orphan row is invisible). Leaving a competition clears
the call-ups of the event's rows (guest rows deleted) and removes `lineup_saved_at`. Deleting a competition takes
its matches out of it (an event on the calendar stays; the others are deleted); removing a roster entry clears its
call-ups, and a guest rename updates the guest's rows.

**Legacy routes (removed in R4).** The old calendar, details and `/club-tournaments/{id}/matches*` routes were
served from the same Events by adapters during R2-R3 and are gone: `/events` is the only event API. Old ids still
resolve through `/events/{id}` (D4). A stored legacy category (`money`, unknown) is normalized to `other` by the
next write.

**Migration history.** The one-off copy into `ClubEvent` (`api/migrations/event_migration/`) and the four old
event tables (listed in `docs/NAMING.md`) were removed in R5: the stack orphaned the tables (RETAIN) and the owner
deletes them by hand. The tooling stays in git history; the runbook is section 8 of the plan in
`docs/superpowers/plans/` dated 2026-11-25.

### Participation

A **Participation** is the single stored copy of every per-person fact of an event: one row per event and person in
the `Participation` table (env `PARTICIPATION_TABLE_NAME`; PITR on, RETAIN). A person is a user (the Cognito id) or
a named guest of a competition roster (`guest#<roster entry id>`). Pure rules in `api/core/participation.py`,
storage in `api/repositories/participation_repo_ddb.py`, every write in `api/services/participation_service.py`.

**The row** (absent values are omitted, never None): `id` = `{event_id}#{person_id}`, `account_id`,
`workspace_id` and `event_id` (the event's; an event never changes workspace), `user_id` (the person id, also for a
guest), `guest: true` for a guest, `name` (a display snapshot; the web re-derives users' names and avatars from live
users), `rsvp` (`"yes"`/`"no"`, absent = never answered) and `rsvp_at`, `attended` and `late` (the attendance
record), `roster_entry_id`, `called_up`, `lineup_status` (`starter`, `sub` or `""`; the UI says Titular/Suplente)
and `minutes` (the call-up), `goals`, `assists`, `yellow_card`, `red_card`, `mvp` (counters 0 to 99, flags),
`created_at`, `updated_at`. Not written any more: `source`, `club_match_id`, `competition_id`, `calendar_event_id`
(the same one-off script removed `calendar_event_id` from the old rows on 2026-11-26). Indexes: `event_index (event_id, user_id)`,
`user_index (user_id, event_id)` and `account_id_index` (the old `match_index`, empty since the fold, was dropped in C).

**RSVP and withdrawal (D2).** A sign-up sets `rsvp = "yes"`, `name`, `rsvp_at` and, only when the event
`has_details`, `attended = true` if the row had no attendance record yet (an existing record is never reset). A
withdrawal keeps what was recorded: with stats or `late` recorded the row keeps its attendance and gets
`rsvp = "no"`; else with a call-up the row gets `rsvp = "no"` and loses `attended`; else the row is deleted. A
withdrawal never writes an answer on a row that had none.

**Call-up (D4).** A lineup save writes every sent entry's row (creating the row of a guest or of a user who never
signed up), clears the call-up fields of rows whose roster entry is not in the body (a row left with nothing is
deleted), and sets the event's `lineup_saved_at`, all in one `TransactWriteItems` (at most 99 entries plus the
event). Stats survive a save: they are separate fields. "Convocado" follows attendance on the server: when a write
sets `attended` on a user's row of a competition match and the user has a roster entry in that competition, the
same write sets `called_up = attended` and `roster_entry_id` (and, when false, `lineup_status = ""` and
`minutes = 0`). It never sets `lineup_saved_at`: only a coach's save registers a match.

**Writes (D5).** Every write first calls `EventWrites.check()` (the freeze covers them) and is one conditional
`UpdateItem` on one row (`account_id` must match; only the given fields are set) or one transaction for a lineup
save or a cascade. RSVP, withdrawal, the call-up and the cascades read the rows strongly consistent and condition
each write on the row as read (`updated_at`); a lost race is retried, then answers 409. Counters are absolute values.

**Reader rule.** Attendance and stats count only on attendance records: a user's row with `attended` present
(`core.participation.is_attendance_record`), on events that `has_details`. Sign-up-only, call-up-only and guest rows
are never counted (guests never have an attendance record). The analytics (`user_service`), the votation preview
and the public overview read the rows through `ParticipationService.attendance_by_event`, the insights through the
repo with the same rule; there is no second source, so a read failure is a 5xx. The fold deleted every `lineup#`
row of the old mirror and no code writes them.
`api/migrations/usage_report.py` counts the users with `rsvp` "yes" on calendar events.

**Fold history.** The fold and its cutover tooling (`api/migrations/participation_fold/`, plan
`docs/superpowers/plans/2026-11-25-participation-fold-in.md`, runbook `docs/runbooks/participation-fold-cutover.md`)
were deleted in the cleanup release (C4); git history keeps them.

### Pillar insights (v1)

`GET /insights/{pillar}` (`api/api/insights.py`, `InsightsService` in
`services/insights_service.py`, pure card functions in `core/insights.py`) returns
role-shaped cards for one pillar. It is read-only. Pillars available: `competitive`,
`training` and `financial` (its own service, see "Financial pillar" below); any
other pillar answers 404.

**Parameters:** `workspace_id` (optional) and `days` (default 90, 7 to 365). The
route gate accepts `admin`, `coach` and `user`; any other account role (for
example `team_owner`) is rejected at the gate with 401. The real scope is
decided inside the service from the caller's ACTIVE memberships in the account
(read from DynamoDB, never from the request).

**Scope rules (`resolve_scope`):**

| Caller | Scope kind | Sees |
| --- | --- | --- |
| admin in any active membership | `account` | the whole club (every workspace) |
| coach (and not admin) | `workspace` | the workspaces they coach (team cards, even if they are also a player) |
| player (everyone else) | `self` | their own numbers, in their workspaces |

`workspace_id` can only narrow the scope: for an admin it picks one workspace;
for a coach or player a workspace outside their own is a 403, as is a caller with
no active membership. The response carries `pillar`, `scope` (`kind`,
`workspaceIds`, null meaning every workspace), `windowDays`, `generatedAt` and
`cards`. Each card has an `id`, a `kind` (`stats` or `ranking`) and either
`stats` or `rows`.

**Cards per pillar and role:**

| Pillar | Role | Card ids and fields |
| --- | --- | --- |
| `competitive` | player | `player` (stats): `matchesTotal`, `matchesPlayed`, `goals`, `assists`, `mvp`, `yellowCards`, `redCards`, `goalsPerMatch` |
| `competitive` | coach, admin | `team_record` (stats): `played`, `wins`, `draws`, `losses`, `goalsFor`, `goalsAgainst`; rankings (top 5, rows carry `userId`, `name`): `top_scorers` (`goals`, `assists`), `top_assists` (`assists`, `goals`), `discipline` (`yellowCards`, `redCards`), `mvp` (`mvp`) |
| `training` | player | `attendance` (stats): `sessionsTotal`, `sessionsAttended`, `attendancePct`, `late` |
| `training` | coach, admin | `attendance_summary` (stats): `sessionsTotal`, `membersTracked`, `averageAttendancePct`; rankings (top 5) `lowest_attendance` and `highest_attendance`, rows with `userId`, `name`, `attended`, `total`, `pct` |

**Data sources:** events (`match` and `training`) come from `EventRepo.list_by_account_window`
(events with details only; see "Event (canonical)" above); per-player
numbers come from Participation (`list_by_user` for a player, `list_by_account`
for coach and admin). Only attendance records count (see "Participation"), and of those only rows with `attended`
true. The training roster
comes from one `list_users` call (active members whose active memberships fall in
scope), and each member is measured against the training sessions of their own
workspaces only; attendance at sessions outside those workspaces, or at sessions
with no workspace, does not count. Members with no sessions in their workspaces
in the window are not tracked: they are left out of `membersTracked`,
`averageAttendancePct` and the rankings. Each member is measured against all
in-window sessions of their own workspaces, even those before they joined. `get_insights_service`
(`api/di.py`) returns None when `PARTICIPATION_TABLE_NAME` is unset or the
service cannot be built, and the route then answers 503.

**Window rule:** only past events of the pillar's kind (`match` for competitive,
`training` for training) whose start falls in the last `days` days, in the
workspaces of the scope. Naive ISO dates are read as `America/Bogota`.

**Win/draw/loss:** `scores.home` is the club. Home above away is a win, below is a
loss, equal is a draw; a past match left at the default 0-0 therefore counts as a
draw, as in the existing dashboards.

**Known limits:** compute-on-read reads the full account Participation history
plus the events of the window and filters in memory, and `list_users` does a Cognito scan, so
cost grows with club history (mitigation later: time-bounded queries, caching).
Rankings include ex-members who still have rows in the matches, and the service
`clock` must return an aware datetime.

**Consistency:** the numbers come from the Participation rows, the single copy the
event screens also show, so the insights and the screens cannot drift apart.

### Sporting career ("Trayectoria")

`GET /career/{user_id}` (`api/api/career.py`, `CLUB_ONLY`; `CareerService` in `services/career_service.py`, pure
rules in `core/career.py`) returns one person's whole history in the club: as a **player** (tournaments, matches
played, call-ups, starts, subs, minutes, goals, assists, MVP, cards, and the W/D/L of the matches they played) and as a
**coach** (matches where they are in the event's `staff`, W/D/L, goals for/against, win and points %), each grouped
by competition (matches without one are grouped under `competitionId` null). Read-only and computed on read; nothing
new is stored. `user_id` = `me` is the caller.

**Access and scope:** the person and an active admin of the account see the whole history (every workspace). A
coach sees only the workspaces where they are an ACTIVE coach today: a coach can coach one or several categories,
and the scope follows the role and status of each membership (Usuarios > Gestionar membresías), while their own
record as a coach keeps every match they directed (it comes from `staff`, not from memberships). A coach reads a
person who has a membership row in one of those workspaces (active or not) or any record there, so deleting a
membership does not hide shared history. Anyone else gets 403; the route gate accepts `admin`, `coach` and `user`
(`team_owner` gets 401). The answer carries `scope` (`kind` `all` or `workspaces`, `workspaceIds`). An admin passes
for any user id; for one outside the account the career is empty, because every repo filters by account.

**Rules:** past events of type `match` (friendlies included), account-wide (every workspace). A player's row counts
when `called_up` or `attended` is True, and the match counts as played when they attended, had minutes or started.
Unlike the insights (a window, attendance records only), the career also reads call-ups, because minutes and
Titular/Suplente live there. A result is read only on events that `has_details` (`scores.home` is the club); a
competition match created off the calendar has no result until it gets details. Competitions also include every
roster entry of the person (a tournament they were registered in with no match yet).

**Web:** `/dashboard/career` (own) and `/dashboard/career/:userId`, a summary card on the profile, a link from the
users list and from the competition roster; PDF (lazy `@react-pdf/renderer`) and CSV export. A new match defaults
its "Cuerpo técnico" to its creator when they are an active coach of that workspace (editable). The coach's numbers
count only the staff listed on each event, so matches created before this release without staff do not count. The
CSV neutralises cells that start with `= + - @`, a tab or a CR (formula injection).

**Known limits:** same as the insights: it reads every event of the account and filters in memory, but only the
fields it uses (`EventRepo.list_career_events`, a `ProjectionExpression`).

#### Financial pillar

`GET /insights/financial` is served by `FinancialInsightsService`
(`services/financial_insights_service.py`, pure rules in `core/financial_insights.py`).
It does not read Participation: the router dispatches it before the Participation
503 check, and it answers 503 only when `get_financial_insights_service` cannot be
built. Same gate (`admin|coach|user`) and the CLUB_ONLY soft guard; on top of it the
service reads the account and refuses (403) a missing account, a tournament account or
an unknown product even when `PRODUCT_ENFORCEMENT=warn` lets the guard pass, as the hard
`ClubFinanceAdminChecker` of the finance routes does (no stored product counts as club).
Any other error inside the service is a 500 whose log carries the exception type and
frames, never its message.

**Parameters:** `period` (`YYYY-MM`, default the current month in America/Bogota;
anything else is 422 from the route pattern), `workspace_id` (optional, narrows), `days`
accepted and ignored for this pillar but still validated (7 to 365, else 422).

**Scope (`resolve_financial_scope`, memberships from DynamoDB only):** `finance:manage`
(`core/capabilities.capabilities_for` on the account's real product: any ACTIVE
workspace admin of a club) ->
`account`, the whole club; any other active member (coach included) -> `self`, only
their own charges; no active membership -> 403. For an admin, `workspace_id` narrows
the per-category cards (charges by `user_group`, expenses by `workspace_id`) and the
club-wide cards (`budget`, `month_balance`, `cash`) are omitted
(`scope.clubWideOmitted: true`). For a player, `workspace_id` must be one of their
workspaces (else 403) and keeps only that workspace's charges.

**Response:** `pillar`, `scope` (`kind` `self` or `account`, `workspaceIds`,
`clubWideOmitted`), `period`, `currency` (account `settings.currency`, default COP),
`generatedAt`, `cards`. Money is a plain number (int when integral). Cards:

| Scope | Card id (kind) | Fields |
| --- | --- | --- |
| self | `my_payments` (stats) | `outstanding`, `openCharges`, `overdueCharges`, `overdueAmount`, `nextDueDate` (YYYY-MM-DD or null), `nextDueAmount` (or null) |
| account | `collection` (stats) | `billed`, `collected`, `pending`, `charges`, `paidFull`, `collectionPct` |
| account | `receivables` (stats) | `outstanding`, `overdueAmount`, `overdueCharges`, `openCharges`, `debtors` |
| account | `top_debtors` (ranking, top 5) | rows `userId`, `name`, `outstanding`, `hasOverdue` (never the e-mail) |
| account, club-wide | `budget` (stats) | `budgeted`, `spentInBudget`, `outOfBudget`, `outOfBudgetCount`, `spentAll`, `remaining`, `progressPct`, `over` |
| account, club-wide | `month_balance` (stats) | `expected`, `actual` |
| account, club-wide | `cash` (list) | stats `total`; rows `id`, `name`, `balance` (active bank accounts, by name) |
| account | `expenses_pending` (stats) | `pendingApprovalCount`, `pendingApprovalAmount`, `approvedUnpaidCount`, `approvedUnpaidAmount` |

**Rules (reused, not re-implemented):** debt and open states from `core/finance_debt`
(`outstanding`, `debt_by_user`); paid = `finance_debt.paid_amount` (legacy paid rows
count in full); `billed` and debt use the stored `user_price`, which the overdue job
raises to the `overdue_price` once a charge goes overdue (`original_amount` keeps the
first price), so an overdue surcharge is included; a charge's month = due date, else
creation date (same as
`GET /payment_requests/club?month=`); `collection` skips `canceled`; an expense's month
is its `expense_date` (as `GET /expenses?month=`), `rechazado` never counts, and an
expense is in budget when it links a budget item with a positive quantity that month
(lines from `core/budget_model.monthly_budget`); percentages follow the web's
`progressPercent` (0 to 100, a zero base with something on it is 100), rounded half up;
`month_balance` = billed - budgeted and collected - everything spent; `expenses_pending`
is all time (`pendiente`, and `aprobado` with `paid_amount < total_amount`, by the
remainder). Parity tests copy the fixtures of the web's `income-budget.test.js` and
`budget-logic.test.js`.

**Sources:** both scopes read the account once (`AccountService.get`: product and
currency) and the caller's memberships (`get_user_account_memberships`, keyed by user
and account). Self: `PaymentRequestsRepo.list_by_user`, keyed by `user_id` on
`user_index` (not by account): the account is a server-side filter AND re-checked on
every row, with the user id. When `user_index` is missing it reads the account's rows
from `account_id_index` (paginated, never a table scan) and filters by user in Python;
the WARNING is logged once per process. Account: `list_all` (`account_id_index`, keyed by
account), `ExpenseRepo.list_filtered(account, workspace)` once (`account_id_index`), and
when not narrowed `BudgetItemRepo.list_by_account` (`account_id_index`),
`BudgetQuantityRepo.list_for_month` (`account_month_index`) and
`BankAccountService.list_accounts(active_only=True)` (`account_id_index`, then two reads
per ACTIVE bank account, by bank account id and filtered by account). Charges and
expenses are also re-checked per row against the account (and the narrowed workspace)
in the service; budget items, quantities and bank accounts are trusted to the
account-keyed index queries. No Cognito call.

**Cost and limits:** one INFO line `financial insights scope=<kind> rows=<n> ms=<t>`
(no PII). Target p95 under 1.5 s for an admin and 300 ms for a player. Out of v1:
finance tournaments, monthly trends, the per-concept breakdown, the tournament
product, a coach's view of their team's debts. `user_index`
is sparse on `created_time`: a charge stored without it would not appear in a
player's card (every current write path sets it).

### Charge subject (step 4)

Every charge (a `PaymentRequest` row) records what the money is for. The logic is
pure, in `api/core/charge_subject.py`.

| `subject_type` | `subject_id` | Written by |
|---|---|---|
| `finance_tournament` | `ftn_*` | `bulk_create` / `update` when `tournament_id` is set |
| `tournament` | organizer `Tournament.id` | both card-fine paths (explicit subject) |
| `order` | `Order.id` | `bulk_create` when `order_id` is set |
| `manual` | none | everything else |

`competition`, `event` and `team_fee` are reserved and have no writer yet.
Precedence (one subject per charge): `tournament_id`, then the caller's explicit
subject, then `order_id`, then `manual`.

Three attributes are stored: `subject_type`, `subject_id` and `subject_key`
(`"{type}#{id}"`, absent for `manual`). The sparse GSI `subject_index` is keyed on
`subject_key`; `PaymentRequestsRepo.list_by_subject` reads it (tenant checked per
row). `tournament_id` is still written (the account-GSI fallback and the
tournaments-list totals filter on it); `tournament_id_index` is no longer read
(dropped in R5). `update()` moves `subject_key` in the same write as a relink or
unlink.

The subject is always written when a charge is created or relinked (there is no
kill switch: the tournament charge list and the tournament-delete guard read
`subject_index` only, so a charge without a subject would vanish from both). A charge
that has `tournament_id` but no subject attributes is not listed; the reconcile
script (`reconcile_charge_subject.py --repair`) is the gate for such rows.

Scripts (`api/migrations/`, both abort with exit 2 when the tables belong to
different environments):
- `backfill_charge_subject.py`: dry run by default, `--execute` writes. Create-only
  (never overwrites a stored subject) and writes only the three subject attributes.
- `reconcile_charge_subject.py`: read-only; exit 0 clean, 1 drift. `--repair`
  rewrites only the subject of missing/different rows, and each write is
  conditional on `tournament_id`/`order_id` still being what it just re-read (a
  concurrent relink is reported as "NOT WRITTEN", never overwritten). A missing
  fine that cannot be resolved is written as `manual`, like the backfill.

A card fine whose match event was deleted cannot be resolved: the backfill writes
it as `manual` (listed as unresolved) and the reconcile reports it as
"unverifiable", not as drift. Linking a fine to a finance tournament replaces its
subject (the finance link wins), so link-then-unlink leaves it `manual`. The
reconcile then reports it as different and `--repair` heals it back to
`tournament#<id>` from its `reference`.

The subject fields are stored only: `_map_payment_request` removes them, so no
API response or request schema changes.

**Charge subject reads.** `PaymentRequestsRepo.list_by_tournament` (the finance-tournament charge list and the
tournaments-list totals) reads the sparse `subject_index` (`finance_tournament#<id>`) only, tenant checked on every
row. When the index is missing it falls back to the account GSI filtered by `tournament_id` (same rows, same order:
both indexes sort by id); through the shared `ChargeSubjectReads` (`api/services/charge_subject_reads.py`, wired by
`di.py`) any failure of the subject read falls back the same way and alerts Slack (deduped 900 s, synchronous, up
to about 5 s on the request thread, never fails the request). The superseded `tournament_id_index` read path, the
`CHARGE_SUBJECT_READS` switch (`off` / `shadow`) and `PAYMENT_REQUEST_TOURNAMENT_GSI` were removed in R4 of the
event-model plan (`docs/NAMING.md`); the index itself is dropped from the stack in R5. Prerequisite (owner check before release):
`api/migrations/reconcile_charge_subject.py` exits 0, because a tournament-linked charge without subject attributes
is no longer listed. `Expense.tournament_id_index` is unrelated and stays.

### Debt from charges

A person's debt is computed, not stored: `api/core/finance_debt.py` sums, per
`user_id`, `user_price - paid_amount` (never below zero) over the charges in an
open state (`pending`, `overdue`, `partial`, `approval_pending`); paid and
canceled charges count 0. `PaymentRequestService.debt_by_user(account_id,
user_ids=None)` reads the account's charges once (tenant scoped) and optionally
keeps only the given users. The first route that exposes it is
`GET /insights/financial` (`my_payments`, `receivables`, `top_debtors`, see
"Financial pillar"); the hand-typed `user_metrics.deuda_acumulada` is untouched.

### Budget read model

`GET /budgets` serves ONE `Budget` shape over the two budget models that exist
today, read-only and without moving data (guard: `ClubFinanceAdminChecker`, like
`/budget-items`). Exactly one selector is required, otherwise 422:
`?period=YYYY-MM` returns the monthly budget (one line per `BudgetItem` that has a
`BudgetQuantity` row for that month; `amount = unit_cost * quantity`), and
`?subject_type=finance_tournament&subject_id=ftn_*` returns the budget of a
`FinanceTournament` (one line per cost line, `quantity = expected_players` when
`per_player`; `expected_income = expected_players * price_per_player`; another
club's tournament is 404). The mapping is pure (`api/core/budget_model.py`) and
the read service is `api/services/budget_read_service.py`. Writes stay on
`/budget-items`, `/budget-quantities` and `/finance-tournaments`.

### Shop jersey numbers

Every combo line of a shop order carries `jersey_number` (0..99), unique per workspace (category). A claim is one
item per (account, workspace, number) in the Order table, id `jersey#<account>#<workspace>#<n>`, without
`account_id` (never in order lists, never through `get_by_id`); rules in `api/core/jersey_numbers.py`, transaction
items in `api/repositories/jersey_claims_ddb.py`. Claims are conditional updates inside the order's create
transaction (free, or the buyer is an owner); cancel, delete and refund release them in the status transaction (a
reserved number goes back to `reserved`). `GET /shop/jersey-numbers?workspace_id=` answers free / taken / reserved /
mine from one BatchGetItem of the 100 keys. Reserved numbers are loaded by
`api/migrations/load_reserved_jersey_numbers.py`. Design: `docs/superpowers/plans/2026-12-02-shop-jersey-numbers.md`.

### How the frontend selects the account

`AuthProvider` (`src/auth/context/amplify/auth-provider.jsx`):

1. Fetches Cognito session → user attributes.
2. Calls `GET /accounts/my-accounts` to list memberships.
3. Picks `activeAccountId` from `localStorage.activeAccountId` (validated
   against current memberships) or the first one.
4. Sets `axiosInstance.defaults.headers.common['x-account-id']` so every
   subsequent request carries the active account.

`WorkspaceProvider` (`src/workspace/workspace-provider.jsx`) does the
analogous thing for the active workspace, persisting selection to
`localStorage.selectedWorkspaceId` and (via `changeWorkspaceMembership`)
calling `PUT /memberships/my-workspace` to persist server-side.

---

## 3. Backend (`api/`)

FastAPI 0.115+ on Python 3.12, deployed as a single AWS Lambda via
`Mangum(app)`. See `api/CLAUDE.md` for run/package commands.

### Layered structure

```
api/           routers + Pydantic schemas (one file per domain)
api/schemas/   request/response DTOs
services/      business logic — no HTTP, no DB
repositories/  DynamoDB (one file per entity) + S3 adapter
core/          cross-cutting: logging, error handlers, middleware, casing
utils/         helpers (datetime, env, slack alerts)
migrations/    one-off scripts run manually (NOT auto-applied)
di.py          manual factory functions, the only place that wires services
auth.py        JWT validation + permission dependencies
app.py         FastAPI app factory + router registration
```

When adding a new domain: create the router in `api/`, schemas in
`api/schemas/`, service in `services/`, repo in `repositories/`, wire them
together in `di.py`, register the router in `app.py`, add the DynamoDB
table + GSIs in `infra/sportsmanage_infra/sportsmanage_infra_stack.py`.

### Dependency injection (`di.py`)

Plain factory functions, no IoC framework. Each service gets its repo(s)
via constructor injection. Routers reference factories via `Depends()`:

```python
@router.get("")
async def list_tournaments(
    account_id: str = Depends(get_account_id),
    svc: TournamentService = Depends(get_tournament_service),
):
    return svc.list_tournaments(account_id)
```

Circular deps are broken by passing **getter functions** instead of
instances — see `UserService(... get_account_svc=get_account_service)`.

### API conventions

- **Routers** declare permissions with `dependencies=[Depends(ADMIN)]` or
  `dependencies=[Depends(WorkspacePermissionChecker([...]))]`.
- **Account scope** is always `Depends(get_account_id)`; workspace scope is
  passed as an explicit `workspace_id: str = Query(...)` parameter where
  needed.
- **camelCase ↔ snake_case**: Pydantic models (especially newer ones like
  `ProductOut`, `FileOut`) use `camel_alias` from `core/casing.py` so the
  API speaks camelCase to the frontend while Python stays snake_case
  internally. Older schemas hard-code camelCase field names; `/events` speaks snake_case (D7).
- **Errors** are normalized by `core/error_handlers.py`. Every response
  includes a `request_id`. 5xx responses and validation errors page Slack
  via `utils/slack_alerts.alert_with_stack`.
- **Request context** (`core/request_context.py`): every request gets a UUID
  request id and `request.state` is populated with `user_id` and
  `account_id` for structured logging.

### Storage conventions (DynamoDB)

Most tables follow the simple `{ id: PK }` shape with an
`account_id_index` GSI. Two notable exceptions:

- **Memberships** uses composite `PK = USER#{sub}, SK = ACCOUNT#{a}#WORKSPACE#{w}`.
- **Product** uses composite `pk/sk` plus four GSIs (`GSI1_CategoryNewest`,
  `GSI2_Featured`, `GSI3_Price`, `GSI5_TagSearch`) for shop search/sort.

### S3 conventions

`KeyBuilder` in `repositories/s3_keys.py` is the single source of truth
for S3 paths. All keys are prefixed `{env}/accounts/{account_id}/...`. The
adapter generates presigned PUT URLs (client uploads directly) and
presigned GET URLs (returned in API responses).

### Background work

`scheduled_handler.py` is a **second Lambda entry point** wired by CDK to
an EventBridge cron (06:00 UTC = 1am US Eastern). It runs
`payment_request_service.process_overdue_payments()` and Slack-alerts on
failure.

---

## 4. Frontend (`web/`)

React 18 + Vite SPA based on **Minimal UI Kit v6.0.1**. The kit conventions
shape the folder layout — keep them.

### Source layout

```
src/config-global.js   global config from VITE_* env vars
src/auth/              Amplify auth context + route guards
  context/amplify/auth-provider.jsx   the AuthProvider (Cognito session, account bootstrap)
  guard/auth-guard.jsx                redirect guard
  guard/role-based-guard.jsx          role-gated UI
src/workspace/         WorkspaceProvider (active workspace persisted in localStorage)
src/actions/           SWR hooks + mutation functions, one file per domain
src/utils/axios.js     axiosInstance + endpoints map (single base URL)
src/sections/          feature UI organized by domain
src/pages/             thin route-level wrappers around sections
src/routes/sections/   route trees (auth, dashboard, main)
src/routes/paths.js    path constants — always reference, never hard-code URLs
src/components/        shared UI primitives
src/layouts/           layout shells (dashboard, auth, main)
src/theme/             MUI theme customization
src/hooks/             cross-cutting hooks
```

### Path alias

`src/` resolves to `./src/` via `vite.config.js`. **Always** import as
`src/utils/...`, never relative paths.

### Data flow pattern

Each domain in `src/actions/` follows this shape:

```js
// useGetX — SWR read hook
export function useGetTournaments(status) {
  const { data, isLoading, error } = useSWR(`${URL}${params}`, fetcher);
  return useMemo(() => ({ tournaments: data?.items || [], ... }), [...]);
}

// createX/updateX/deleteX — async mutation + SWR cache invalidation
export async function createTournament(data) {
  const res = await axiosInstance.post(URL, data);
  mutate((key) => typeof key === 'string' && key.startsWith(URL));
  return res.data;
}
```

Forms use **react-hook-form + Zod** for validation. The dashboard layout
lazy-loads page chunks via `React.lazy` + `Suspense`.

### Auth bootstrap

On app load:

1. `AuthProvider.checkUserSession` — calls `fetchAuthSession()` from
   Amplify; sets `Authorization: Bearer <idToken>` on `axiosInstance`.
2. Calls `getMyAccounts()` (i.e. `GET /accounts/my-accounts`) to load
   memberships and pick `activeAccountId` (validated against
   `localStorage`).
3. Sets `axiosInstance.defaults.headers.common['x-account-id']`.
4. Stashes `{accountIds, accountsRoles, accounts, activeAccountId}` on the
   user context for the rest of the app.

`WorkspaceProvider` is mounted inside `AuthProvider` so it can react to
`authenticated` and load workspaces lazily.

### Notifications

In-app notifications use **MagicBell** (key in
`VITE_MAGICBELL_API_KEY`). Push uses **OneSignal**
(`VITE_ONESIGNAL_APP_ID`, `VITE_ONESIGNAL_SAFARI_WEB_ID`).

---

## 5. Infrastructure (`infra/`)

Single CDK stack: `sportsmanage_infra/sportsmanage_infra_stack.py`. Stack takes an
`env_name` (`dev` | `prod`) which controls the Slack webhook, OneSignal
keys, base action URL, and log level.

### What it provisions

- **DynamoDB** — one table per entity, all `PAY_PER_REQUEST`. Most tables
  use `RemovalPolicy.RETAIN` and `point_in_time_recovery=True` for prod
  data safety. GSI naming convention: `account_id_index` for tenant-scoped
  list queries; entity-specific GSIs as needed (see Tournament Match table
  with `tournament_index`, `matchweek_index`, `status_index`).
- **Cognito** — one User Pool, two clients (`jmanage-web`, `jmanage-api`).
  Custom attributes `role`, `account_ids`, `accounts_roles` exist but
  **are not authoritative** — Memberships table is.
- **Lambda** — two functions:
  - `jmanage-api-{env}` — main API, handler `app.handler`, 120s, 512MB,
    Function URL with `AUTH_TYPE=NONE` (the API does its own JWT auth).
  - `jmanage-payment-scheduler-{env}` — scheduled handler, EventBridge
    cron at 06:00 UTC.
- **S3** — bucket `jmanage-bucket` (referenced by env var `BUCKET_NAME`,
  not provisioned in this stack — confirm it exists out-of-band).

### Deployment flow

1. Make code changes in `api/`.
2. `cd api && ./package_for_lambda.sh` (requires Docker — uses
   the `lambci/lambda-base` image to compile native deps for AL2).
3. `cd infra && cdk deploy`.

In CI (GitHub Actions) a push to `develop` / `main` does this per part:
`api-deploy.yml` builds the zip and updates the Lambda code, and
`infra-deploy.yml` builds the zip from `api/` in the same checkout and runs
`cdk deploy` (`develop` -> dev, `main` -> prod).

The web app is deployed separately (Vercel), so its release cycle is
independent.

---

## 6. Cross-cutting concerns / where things live

| Concern               | Backend                              | Frontend                          |
|-----------------------|--------------------------------------|-----------------------------------|
| Auth                  | `auth.py` + Cognito JWT              | `src/auth/` + Amplify             |
| Tenancy: account      | `get_account_id` dependency          | `axios x-account-id` header       |
| Tenancy: workspace    | `WorkspacePermissionChecker`         | `WorkspaceProvider`               |
| Casing translation    | `core/casing.py` (`camel_alias`)     | natural camelCase in JS           |
| Errors / 5xx alerts   | `core/error_handlers.py` → Slack     | axios interceptor, Sonner toasts  |
| Logging               | `core/logging_config.py` + middleware| `console` only                    |
| File uploads          | Presigned PUT URLs (`s3_adapter`)    | direct browser upload to S3       |
| In-app notifications  | `notification_orchestator` + DDB     | MagicBell client                  |
| Email                 | Courier (`courier_email_impl`)       | —                                 |
| Push                  | OneSignal (`onesignal_impl`)         | `react-onesignal`                 |
| Background jobs       | `scheduled_handler.py` + EventBridge | —                                 |

---

## 7. Adding a new feature — checklist

When the new feature is a new domain entity (most common case):

1. **Infra** (`infra/sportsmanage_infra/sportsmanage_infra_stack.py`)
   - Add the DynamoDB table + `account_id_index` GSI.
   - Add the table name to the `api` Lambda's `environment` dict.
   - Add a `grant_read_write_data(api)` line.
   - Add a `CfnOutput` for the table name.

2. **Backend** (`api/`)
   - `repositories/<entity>_repo_ddb.py` — DynamoDB-only, account-scoped reads.
   - `repositories/ddb_session.py` — add `<entity>_table()` getter.
   - `services/<entity>_service.py` — business logic, takes the repo.
   - `api/schemas/<entity>.py` — Pydantic Create/Update/Out models (use
     `CamelModel` if the schema is new — see `api/schemas/products.py`).
   - `api/<entity>.py` — FastAPI router with `PermissionChecker` and
     `Depends(get_account_id)` on every endpoint.
   - `di.py` — add `get_<entity>_service()` factory.
   - `app.py` — `app.include_router(<entity>_router)`.
   - If using S3, add a `KeyBuilder` method in `repositories/s3_keys.py`.

3. **Frontend** (`web/`)
   - `src/utils/axios.js` — add `<entity>: '/<entity>'` to `endpoints`.
   - `src/actions/<entity>.js` — SWR hooks + mutation functions.
   - `src/sections/<entity>/` — UI components.
   - `src/pages/dashboard/<entity>/` — page wrappers.
   - `src/routes/sections/dashboard.jsx` — register lazy-loaded routes.
   - `src/routes/paths.js` — add path constants.

4. **Deploy**
   - `cd api && ./package_for_lambda.sh`
   - `cd infra && cdk diff && cdk deploy`
   - Push web changes (Vercel auto-deploys).

---

## 8. Conventions worth knowing

- **Tenancy is non-negotiable.** Every read/write must filter by
  `account_id`. The repo layer is the last line of defense; don't bypass it.
- **Memberships > JWT claims.** Roles change at runtime; always re-query
  Memberships, never trust `cognito:groups` or custom attributes for
  authorization.
- **Don't instantiate repos in routers.** Always go through `di.py`.
- **camelCase on the wire.** New schemas should use `CamelModel` so
  Pydantic generates camelCase aliases. Older schemas with hardcoded
  camelCase field names are the exception, not the
  pattern to copy.
- **S3 paths via `KeyBuilder`.** Never concatenate S3 keys by hand —
  the path-traversal scrubbing and `{env}/accounts/...` prefix matter.
- **Migrations are manual.** `migrations/*.py` are run by hand; nothing
  in the deploy pipeline applies them.
- **Front-end imports use `src/...` alias.** Never relative.
- **Presigned URLs for uploads.** Files don't flow through the API; the
  client uploads to S3 directly.
