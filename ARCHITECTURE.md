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
| **Tour**        | Trips / outings / activities the club organizes                      |
| **Calendar**    | Calendar events (training, matches, etc.) — can spawn a Tour         |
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
  `tour_repo.get(tour_id, account_id)` returns `None` if the item's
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

### Participation (step 1: mirror of Tour.bookers)

A Participation is one record per event and person, in the `Participation`
table. Its id is `{tour_id}#{user_id}` (`participation_id` in
`api/core/participation.py`), so every write is idempotent. It holds the
mirrored fields `attended` (booker `approved`), `late`, `yellow_card`
(`yellowCard`), `red_card` (`redCard`), `mvp`, `goals` and `assists`, plus
`name`, `account_id`, `event_id` (the tour id), `calendar_event_id`, `user_id`
and `created_at`/`updated_at`. Indexes: `event_index` (`event_id`),
`user_index` (`user_id`) and `account_id_index`. The `user_index` is keyed by
(`user_id`, `event_id`), not by date as "person plus date" in the spec suggests;
a date index can be added later, additively.

**In step 1 `Tour.bookers` stays the source of truth and every read still uses
it.** Participation is only a mirror. In the API, every write to `bookers` goes
through `TourService`, which calls `ParticipationSync` (`api/services/participation_sync.py`)
after the write with the stored-form tour before and after. The mirror is
best-effort: a failure is logged, alerted to Slack and never fails the request.
`get_participation_sync` (`api/di.py`) returns None when `PARTICIPATION_TABLE_NAME`
is unset, and the feature is then a no-op.

**Kill switch:** the mirror is off when `PARTICIPATION_TABLE_NAME` is unset. To
turn it off without a code deploy, remove that variable from the API Lambda
environment (the next CDK deploy restores it; for a durable off, ship an infra
release).

**Known limits:** `Tour.bookers` is rewritten as a whole map by its writers, so
concurrent edits can lose an update there (pre-existing). The mirror reproduces
what each caller saw, so such races show up as reconcile drift: they are
detectable and repairable (`reconcile_participation.py --repair`), and must be
fixed (per-booker updates or a fresh-read mirror) before reads move to
Participation. "No drift" can fail occasionally on live traffic.

**Operator note:** run the prod scripts from the main checkout with BOTH table
names exported in the shell (do not rely on a `.env` found by walking up from a
worktree), read the two printed names, and for prod neither may contain `-dev-`.

**Operator scripts** (`api/migrations/`), both print the Tour and Participation
table names first and exit with code 2 when the two belong to different
environments. Bookers that are not a dict (malformed) are skipped: the backfill
lists them as skipped, the reconcile ignores them.
- `backfill_participation.py`: dry run by default, `--execute` to write.
  Create-only: an existing Participation is never overwritten.
- `reconcile_participation.py`: read-only by default, it reports missing, extra
  and different rows. `--repair` writes ONLY the Participation table: it
  re-verifies each row against a fresh consistent read of its tour before
  writing, reports per-item errors, and re-compares after the repair. Exit
  code 0 when clean (or clean after a repair), 1 when drift is found and not
  repaired, drift remains after a repair or any item failed, 2 for the
  environment mismatch above.
- Scripts that write or delete tours directly, bypassing `TourService`, bypass
  the mirror. `create_missing_calendars_tours.py` (raw `put_item` of tours that
  carry bookers) leaves Participations missing. `delete_2025_tours.py` (raw
  `delete_item` of whole tours) leaves orphan Participations whose tour no
  longer exists: the reconcile reports them as "extra" and only
  `reconcile_participation.py --repair` removes them. Run the reconcile (with
  `--repair` if it reports drift) after any such script.

**Not in step 1:** ClubMatch lineups and guests, `Calendar.participants` and
`User.user_metrics`. Reads moved to Participation in step 1c (see "Reads (step
1c)" below); `Calendar.participants` and `user_metrics` are still not covered.
Lineups are mirrored separately in step 3 (see "Lineup rows (step 3)").

**Reads (step 1c):** five readers can take their `bookers` from Participation
instead of `Tour.bookers`: `get_assists_stats`, `get_workspace_assists_stats` and
`get_top_goals_and_assists` (`api/services/user_service.py`), `preview_candidates`
(`api/services/votation_service.py`) and `_build` (`api/services/public_club_service.py`,
the public overview). Their computation is unchanged; only the source of
`bookers` differs (`with_participation_bookers` in `api/core/participation.py`).
The env var `PARTICIPATION_READS` (`api/services/participation_reads.py`) is
`off`, `shadow` or `on`, case-insensitive; unset or any other value means
`on`.
- `off`: reads `Tour.bookers` only; Participation is not touched.
- `shadow`: computes from both, serves `Tour.bookers` and compares
  the two results order-insensitively. At most one comparison per label and
  account per 120 s per warm container. A mismatch alerts Slack only when the
  same label and account mismatches again on a later check (the account index is
  eventually consistent, so one mismatch right after an edit is expected), and
  alerts are gated to once per hour per label and account. Alerts carry no
  player names or values: only the label, the account id, the result sizes, the
  number of differing items and the differing FIELD NAMES. A successful
  comparison writes an INFO log line `participation read matches`, so a quiet
  shadow can be told apart from one that is not running. A failing
  Participation path alerts too (once per 15 min per label and account), with the
  exception type only, and never breaks the request.
- `on` (the default): serves Participation, and falls back to `Tour.bookers` (with the same
  error alert) if that path fails.

The alert state lives in the warm Lambda container, so an account whose analytics
are requested less often than every ~20 minutes will not confirm a mismatch:
verify those with `reconcile_participation.py`. `get_participation_reads`
(`api/di.py`) is a process-wide singleton and returns None when
`PARTICIPATION_TABLE_NAME` is unset; the readers then behave exactly as before.

**Way back:** set `PARTICIPATION_READS=shadow` (or `off`) on the API Lambda
environment, with no code deploy. Do NOT use
`aws lambda update-function-configuration --environment Variables={...}` with
only that variable: it REPLACES the whole variable map and would remove the
table names. Change it in the AWS console, or read the current variables, merge
`PARTICIPATION_READS` and write them all back. The code default is `on`, so
an unset variable means `on`.

**Known differences under `on`:** ties in sorted outputs are ordered by user id
instead of sign-up order; a booker with no name appears with an empty name; keys
missing from a stored booker read as false/0 instead of raising; stored booker
avatar snapshots (`avatarUrl`/`avatar_url`) are not carried (Participation has
none), so the votation `avatar_url` reads null under `on` (the frontend
re-derives avatars from live users); a booker whose inner `id` differs from its
map key is keyed by the user id. A persistent `votation_preview` mismatch can be
caused by these two, not only by drift: check the diff field names in the alert
and run the reconcile.

**Before flipping the default to `on`:** the reconcile shows no drift and the
shadow has been quiet with real traffic.

#### Lineup rows (step 3)

The call-up of a club match (called up, starter or sub, minutes) and the stats
recorded on it are mirrored into `Participation`, one row per lineup entry, with
`source = "lineup"` (`api/core/lineups.py`). The id is
`lineup#<match id>#<roster entry id>`, keyed by the MATCH so it never changes.
Fields: `event_id` (re-derived on every sync with the Event rule: the tour id
when the match is linked to a calendar event that has a tour, else `cm_<match
id>`; it follows the match when it is linked or unlinked), `club_match_id`,
`roster_entry_id`, `competition_id`, `user_id` (or `guest#<roster entry id>` for
a guest, so the row stays in the event and user indexes), `guest`, `name` (guests
only), `called_up`, `lineup_status` (`starter`, `sub` or empty), `minutes` and
the six stats `goals`, `assists`, `mvp`, `late`, `yellow_card`, `red_card`.

**`ClubMatch.lineup` stays the source of truth.** The rows are a mirror that
nothing reads yet. Booker readers, the step 1 reconcile and the tour-delete
cascade ignore them (`is_booker_row`); the lineup mirror never writes, updates
or deletes a row without `source = "lineup"`. A called-up user of a linked match
has two rows (their booker row and a lineup row) because the two stat copies can
disagree today; `reconcile_lineups.py` reports those `stat conflicts` and never
"fixes" them.

`LineupSync` (`api/services/lineup_sync.py`) re-reads a match fresh, rebuilds its
rows and deletes the rows of entries or matches that are gone. It is best-effort
(never raises, one Slack alert per failing match, suppressed 15 min). It runs
after `save_lineup`, `patch_lineup_entry_stat`, a guest rename and
`remove_roster_entry` in `ClubTournamentService`, and `EventSync` calls it for
every match it rebuilt (match create, edit, delete, link, unlink, calendar and
tour deletes).

**Kill switch:** `LINEUP_MIRROR=on` turns the mirror on; unset or any other value
is off (the default), and every service then behaves as before. It also needs
`PARTICIPATION_TABLE_NAME` and `EVENT_TABLE_NAME` (`get_lineup_sync` in
`api/di.py` returns None otherwise). Turning it off freezes the rows, which is
harmless because nothing reads them; turning it back on needs a
`backfill_lineups.py --execute` to catch up.

**Index:** `match_index` on `Participation` (`club_match_id`, `id`), sparse: only
lineup rows carry `club_match_id`. `ParticipationRepo.list_by_match` queries it.

**Operator scripts** (`api/migrations/`), both print the five table names first
and exit with code 2 when they belong to different environments:
- `backfill_lineups.py`: dry run by default (counts only), `--execute` to write.
  Runs `LineupSync` for every club match; writes only lineup rows. Run it after
  `backfill_events.py`.
- `reconcile_lineups.py`: read-only by default, reports missing, extra and
  different lineup rows and the stat conflicts. `--repair` re-syncs the drifted
  matches through fresh reads, writes only lineup rows and re-checks. Exit code
  0 clean (or clean after a repair), 1 drift found and not repaired, drift
  remains or a match failed, 2 for the environment mismatch.

### Event (step 2: mirror of Calendar, Tour and ClubMatch)

An Event is one record per club event (training, match or other) in the `Event`
table, derived from up to three sources. **The sources stay canonical**: Calendar
for scheduling (title, start, end, workspace, location, type), Tour for results
(`scores`), ClubMatch for the opponent and the competition. Nothing the web calls
(`/calendar`, `/tours`, `/club-tournaments`) changes. The pure logic is in
`api/core/events.py`.

`GET /events?workspace_id=&since=[&until=&limit=&cursor=]` lists a workspace's events
(workspace members only, club accounts only, 503 when `EVENTS_API=off`). A date-only
`since` or `until` (`2026-12-01`) means midnight America/Bogota, so a date-only `until`
excludes that whole day; use a full instant (`2026-12-01T23:59:59-05:00`) to include it.
The window is at most 366 days. `GET /calendar` is shadow-compared with Event on real
traffic (`EVENTS_API_SHADOW=off` disables it); the alert's `tours_size` is the calendar
list size for `calendar_list:` labels.

**Identity:** an event backed by a tour has the tour id (the same value as
`Participation.event_id`, so those never change). A calendar event with no paired
tour is `cal_<calendar id>`, and a club match with no paired calendar event is
`cm_<match id>`. Only the tour-backed ids are stable: a `cal_`/`cm_` id changes
when its source is later paired, so nothing may store a reference to one.

**Pairing rule:** two sources pair only when BOTH pointers agree
(`Calendar.tour_id` and `Tour.calendar_event_id`; `Calendar.club_match_id` and
`ClubMatch.calendar_event_id`), and sources of different accounts never pair. A
one-sided pointer does not pair: each source then gets its own event and the
reconcile lists the anomaly.

**Fields and precedence:** scheduling comes from Calendar, falling back to Tour
and then ClubMatch; `scores` only from Tour; `opponent` and `competition_id`
(`ClubMatch.tournament_id`) only from ClubMatch. `type` is `training`, `match` or
`other` (the raw calendar category is kept in `category`). `start_at`/`end_at` are
ISO-8601 UTC; a match-only event is all-day at midnight America/Bogota. Absent
values are omitted, never null, because they key the sparse indexes. Indexes:
`account_id_index` and `account_start_index` (`account_id`, `start_at`), plus the
other GSIs defined in the infra stack. Calendar alone also supplies `color`,
`description` and `participants` (the RSVP list, user id to name; omitted when
empty). The RSVP snapshot is a derived copy: `Calendar.participants` stays
canonical, and `CalendarService.participate` refreshes the Event after its write
(best-effort, never changes the RSVP result). **Not mirrored:** tour presentation
fields (`images`, `services`, `content`, `tags`, `publish`, `tour_guides`),
calendar `create_tour`, ClubMatch `lineup`, and any status.

**The mirror:** `TourService`, `CalendarService` and `ClubTournamentService` call
`EventSync.refresh` (`api/services/event_sync.py`) with the calendar, tour and
match ids a write touched (before and after it). The refresh re-reads those
sources with strongly consistent reads, regroups them with the pairing rule,
rebuilds each event from scratch, upserts it and deletes the ids that no longer
exist, so it is idempotent and independent of what the caller saw. It never
raises: a failure is logged and alerted to Slack as `Event sync failed` (once per
15 min), and the reconcile repairs it. `get_event_sync` (`api/di.py`) returns None
when `EVENT_TABLE_NAME` is unset, and every service then behaves as before.

**Kill switch:** remove `EVENT_TABLE_NAME` from the API Lambda environment (the
mirror, `get_event_reads` and the insights event path are all then inactive). Do
NOT use `aws lambda update-function-configuration --environment Variables={...}`
with only one variable: it REPLACES the whole variable map. Use the console, or
read, merge and write back every variable. The CDK value returns on the next
infra deploy.

**Known limits:** the Event also carries the Calendar RSVP list (`participants`),
refreshed after every `participate`. Two near-simultaneous RSVPs on the same
event can leave an older list on Event: the refresh reads the Calendar item and
then upserts without a condition, and Calendar's own read-modify-write of
`participants` has the same race (pre-existing). It shows as reconcile drift on
the field name `participants` and `reconcile_events.py --repair` fixes it. Any
read that switches to Event must be gated on the shadow comparison being quiet.

**Web reads (`GET /events`):** the overview "Proximos eventos" card
(`web/src/sections/overview/app/next-events.jsx`) is the only screen that reads
Event; the calendar page, tours and club matches keep their endpoints (they edit,
or need `bookers`, `lineup` or presentation fields) and every write keeps going to
the sources.
- Route: `GET /events?workspace_id=&since=[&until=&limit=&cursor=]`, `limit` 1-200
  (default 100), answer `{items, next_cursor}` ascending by `start_at`, all origins
  (the web keeps the calendar-backed ones).
- Auth: workspace member (user, coach, admin of THAT workspace; `team_owner` and
  non-members get 403, tournament accounts are refused by the club guard). The
  account comes only from auth and every query filters it (`workspace_start_index`
  is keyed by workspace only).
- Cursor: opaque, must name the requested workspace and lie inside the window,
  otherwise 400. The window is at most 366 days (default and maximum
  `since + 366 days`).
- Switch: 503 when `EVENT_TABLE_NAME` is unset or `EVENTS_API=off`; the web then
  falls back to `/calendar`.
- Shadow: `GET /calendar?workspace_id=` also compares its served items with the
  workspace's Events (label `calendar_list:<workspace>`, `tours_size` is the
  calendar size there), through the `EventReads` gate. `EVENTS_API_SHADOW=off`
  disables it; the served data never changes.
- `api/migrations/compare_events_api.py`: read-only comparison for every workspace
  at once, the automated gate before the web flag flips.
- Web flag `VITE_EVENTS_READS` (`on` | `off`, code default `off` until Phase D),
  with a per-browser override `localStorage['sm:events-reads']` (`on`/`off`) that
  wins over the env var. `useGetUpcomingEvents` (`web/src/actions/events.js`)
  follows `next_cursor` (at most 10 pages) and, with the flag on, falls back to
  `/calendar` on ANY `/events` error. The pure adapter is
  `web/src/utils/event-view.js` (`node --test`).
- Index lag: a GSI read can trail a write. After `participateEvent` the cached
  Event lists are patched optimistically and revalidated 1.5 s later; every other
  calendar write revalidates them 1.5 s later.
- Known differences from `/calendar`: only calendar-backed events with a start are
  listed; the window starts at local midnight today (the card hides older events
  anyway); `tourId`/`clubMatchId` are the paired ids only; `createTour` is not
  carried; `start`/`end` are always epoch ms.
- Events more than 366 days ahead are dropped by `/events` but shown by `/calendar`.
- `/calendar` items whose `start` is an ISO string are hidden on the card today (the
  card compares `start >= Date`, which is false for a string) but appear via
  `/events` because `start` is now numeric: a visible bug fix.

**Operator scripts** (`api/migrations/`), both print the Calendar, Tour,
ClubMatch and Event table names first and exit with code 2 when they belong to
different environments:
- `backfill_events.py`: dry run by default, `--execute` to write. Create-only: an
  existing Event is never overwritten. Prints the counts by origin.
- `reconcile_events.py`: read-only by default. It derives every event from fresh
  consistent scans, reports missing, extra and different rows, and lists the link
  anomalies (tours with no calendar event, dangling and one-sided pointers, paired
  sources that disagree). `--repair` writes ONLY the Event table, rebuilding each
  drifted event through `EventSync.refresh` (fresh reads), then re-scans. The
  source tables are never modified. Exit code 0 clean (or clean after a repair), 1
  drift found and not repaired, drift remains or an item failed, 2 environment
  mismatch.
- Scripts that write or delete Calendar, Tour or ClubMatch items directly bypass
  the mirror (for example `delete_2025_calendar_events.py`): run the reconcile
  (with `--repair` if it reports drift) after any of them.

**Reads (`EVENT_READS`):** only the pillar insights use the Event list
(`InsightsService`, through `EventReads` in `api/services/event_reads.py`).
`EVENT_READS` is `off`, `shadow` or `on`, case-insensitive; unset or any other
value means `on`.
- `off`: lists tours only; the Event table is not touched.
- `shadow`: computes from both, serves the tours and compares the
  fields the insights use (id, kind, group, start, home and away score). At most
  one check per label and account per 120 s per warm container; a mismatch alerts
  Slack (`Event read mismatch`) only when it is seen again on a later check, at
  most once per hour per label and account. Alerts carry no names or values. A
  failing Event path alerts as `Event read failed` and never breaks the request.
- `on` (the default): serves the events (falling back to the tours, with the same alert, if that
  path fails) and never loads the tours otherwise.

The way back is the same as for Participation: set `EVENT_READS=shadow` or `off`
in the console, with no code deploy. `on` is the default, so the
backfill must have run and the reconcile be clean: an empty but healthy Event table
serves an empty list, with no fallback to the tours.

**Known differences under `on`:** scheduling comes from the calendar event, so a
tour edited directly (`PUT /tours/{id}`) can differ; the window is a date-bounded,
paginated query on `account_start_index` instead of an unpaginated tour list; only
tour-backed events are served, so match-only and calendar-only events are not
included and the event set stays the same as today.

### Pillar insights (v1)

`GET /insights/{pillar}` (`api/api/insights.py`, `InsightsService` in
`services/insights_service.py`, pure card functions in `core/insights.py`) returns
role-shaped cards for one pillar. It is read-only. Pillars available: `competitive`
and `training`. `financial` is not available yet: any unknown pillar, `financial`
included, answers 404.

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

**Data sources:** events (`match` and `training`) come from Tour, or from Event
under `EVENT_READS=on` (see "Event (step 2...)" above); per-player
numbers come from Participation (`list_by_user` for a player, `list_by_account`
for coach and admin). Only rows with `attended` true count. The training roster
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
plus all tours and filters in memory, and `list_users` does a Cognito scan, so
cost grows with club history (mitigation later: time-bounded queries, caching).
Rankings include ex-members who still have rows in the matches, and the service
`clock` must return an aware datetime.

**Consistency:** the numbers come from the Participation mirror, not from
`Tour.bookers`. If the mirror drifts (see `reconcile_participation.py`), the
insights will differ from the tour screens until the reconcile is run.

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
row). `tournament_id` and `tournament_id_index` are still written and still the
ones read by the finance tournament screens. `update()` moves `subject_key` in the
same write as a relink or unlink.

`CHARGE_SUBJECT_WRITES=off` stops writing the subject (unset or any other value
means on); afterwards run `reconcile_charge_subject.py --repair`.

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

`CHARGE_SUBJECT_READS` (`api/services/charge_subject_reads.py`) picks where
`PaymentRequestsRepo.list_by_tournament` reads: `off` = `tournament_id_index` only;
`shadow` = serve `tournament_id_index`,
also read `subject_index` and compare the id sets (at most once per label,
account and subject per 120 s per warm container; one mismatch is only a suspect because GSIs are
eventually consistent, two consecutive ones alert Slack with counts only, no
PII; any error in the subject path is swallowed and alerted, never reaches the
request); `on` (default, also for unset or unknown values) = serve `subject_index`, falling back to the legacy query (and
alerting) on error. Way back: set `CHARGE_SUBJECT_READS=shadow` (or `off`); change it from the
console or merge the whole variable map, because
`aws lambda update-function-configuration --environment` replaces it. Gate for `on`:
the reconcile reports no drift and shadow has stayed quiet (the log line
`charge subject read matches`, no `Charge subject read mismatch`) over real traffic
for at least a week. The Slack alert is synchronous (up to about 5 s on the
request thread), bounded by the 900 s / 3600 s dedupe. Only then flip it, and later change `DEFAULT_MODE` so deploys
keep it.

### Debt from charges

A person's debt is computed, not stored: `api/core/finance_debt.py` sums, per
`user_id`, `user_price - paid_amount` (never below zero) over the charges in an
open state (`pending`, `overdue`, `partial`, `approval_pending`); paid and
canceled charges count 0. `PaymentRequestService.debt_by_user(account_id,
user_ids=None)` reads the account's charges once (tenant scoped) and optionally
keeps only the given users. No route exposes it yet, and the hand-typed
`user_metrics.deuda_acumulada` is untouched.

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
builders/      complex object construction (e.g., tour_builder.py)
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
  internally. Older schemas (e.g. tours) hard-code camelCase field names.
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
  camelCase field names (e.g. `tours.py`) are the exception, not the
  pattern to copy.
- **S3 paths via `KeyBuilder`.** Never concatenate S3 keys by hand —
  the path-traversal scrubbing and `{env}/accounts/...` prefix matter.
- **Migrations are manual.** `migrations/*.py` are run by hand; nothing
  in the deploy pipeline applies them.
- **Front-end imports use `src/...` alias.** Never relative.
- **Presigned URLs for uploads.** Files don't flow through the API; the
  client uploads to S3 directly.
