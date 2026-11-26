# Fold the per-person event data into `Participation`: one stored copy, no "bookers"

**Status:** Plan for owner review | **Date:** 2026-11-25 | **Slug:** `participation-fold-in` | **Base:** `develop @ 2744acd` (clean; remove-tour-term R4 merged)

**Goal (spec `docs/superpowers/specs/2026-11-23-entity-rearchitecture-design.md` 4.2):** `Participation` (one row per event and person; a person is a user or a named guest) is the SINGLE stored copy of every per-person fact of a club event: RSVP, attendance, call-up (titular/suplente, minutes) and stats (goals, assists, yellow, red, MVP, late). The `ClubEvent` item no longer carries `participants`, `bookers` or `lineup`. The API and the web speak of participations and attendance ("Asistencia", "Convocado"); the word "booker(s)" (a leftover of the travel template) disappears from code, wire and UI.

**Unchanged:** the `ClubEvent` item's other attributes and ids, `/events` CRUD, images, competitions and roster (`ClubTournament`, `ClubRosterEntry`, their routes), the organizer product (`Tournament*`, `TournamentMatchEvent`), pillars (out of scope; the insights endpoints keep their numbers), the guided-tour onboarding, the old tables `Tour`/`Calendar`/`ClubMatch`/`Event` (not read, not touched; they go in remove-tour-term R5).

**Releases:** P0 (read-only tools: export, dry run, conflict report, run on prod for the owner's review) -> P1 (one API release: every per-person read and write on Participation, old wire names still served) -> **M-P** (the fold, dev then prod, inside a short `EVENT_WRITES` freeze; P1 is deployed inside it) -> W1 (web, right after M-P) -> P2 (remove the old wire names and routes) -> C (owner-confirmed cleanup: strip the three maps from `ClubEvent`, drop `Participation.match_index`). An opus review gates every release and the M-P runbook. No infra release is needed for the cutover.

---

## 0. Decision log

| # | Decision (recommended) | Rejected alternatives and why |
|---|---|---|
| D1 | **Row identity: one row per (event, person), id `{event_id}#{person_id}`.** `person_id` = the Cognito user id for a user, `guest#<roster_entry_id>` for a guest (today's lineup convention; Cognito ids never contain `#`). It is stored in the existing `user_id` attribute (the `user_index` and `event_index` keys stay valid) plus `guest: true` for guests. The 4,916 booker rows keep their id and are updated in place. The 231 `lineup#<club_match_id>#<roster entry>` rows are folded into the `{event_id}#{person_id}` row of the same event and person and then deleted. `source`, `club_match_id` and `competition_id` are no longer written on rows; `match_index` becomes empty and is dropped in C. Rows also carry `workspace_id` (the event's, immutable: an event never changes workspace) so a workspace index can be added later without a backfill. | (a) Keep both row kinds (`source` booker/lineup): two copies of the stats remain, the spec's goal fails. (b) A new id scheme (`{event}#u#{uid}` / `{event}#g#{entry}`): rewrites all 4,916 ids and every reader for no gain. (c) Person = roster entry for everyone: trainings have no roster. (d) Keep lineup rows keyed by match: they were keyed by match only because the old event id changed on calendar link/unlink; canonical event ids never change (remove-tour-term D3). |
| D2 | **RSVP is a field on the row: `rsvp` = `"yes"` or `"no"`; absent = never answered** (guests, a called-up user who never signed up). **Attendance record = the row has `attended`** (present: True, "dio aviso"/not present: False); a row without `attended` is not an attendance record and no reader counts it, exactly as today a person without a booker is not counted. Sign-up (`yes`) sets `rsvp`, `name`, `rsvp_at` and, only when the event `has_details`, `attended = if_not_exists(attended, true)` (today's `new_booker` gives `approved: True` and never resets an existing booker). Withdraw (`no`) keeps the old rule "a withdrawn user keeps a record with recorded data": with stats or `late` recorded -> `rsvp = "no"`, attendance kept (today: booker kept, removed from `participants`); else with a call-up (`roster_entry_id`/`called_up`) -> `rsvp = "no"` and REMOVE `attended` (today: booker deleted, lineup entry kept); else the row is deleted (today: both gone). Fold mapping: `participants[uid]` -> `rsvp: "yes"`; a booker whose user is not in `participants` -> `rsvp: "no"` (the withdrawn-with-data case, or older data); booker fields -> attendance and stats. | (a) A separate RSVP table or keeping `participants` on the event: two homes for one person's facts again. (b) Always keep a `no` row on withdraw: changes today's semantics (row counts, "who answered") with no screen that shows declines; the field already allows it later. (c) An `attendance` enum (`present`/`late`/`absent`): every reader and the insights core read the two booleans `attended`/`late`; an enum is a rename of 4,916 rows for no new fact. |
| D3 | **API.** New: `GET /events/{id}/participations`, `PATCH /events/{id}/participations/{person_id}` (partial body, snake_case fields), `include=participations` on `GET /events`; `GET /events/{id}` always embeds `participations` and `participation_summary`. Kept with the same path: `POST /events/{id}/participate` (RSVP; "participate" is not a template word) and `PUT /events/{id}/lineup` (call-up save). **Compatibility window (P1 -> P2):** when a request has no `include=participations`, event views also carry the OLD keys `participants`, `bookers`, `lineup` rendered from the rows (exact old shapes); `PATCH /events/{id}/bookers/{user_id}` and `PATCH /events/{id}/lineup/{roster_entry_id}` (`{name, value}`) stay as aliases of the new patch; the lineup body accepts `status: titular|suplente` and the new `lineup_status: starter|sub`. Every compat path logs at **WARNING** `legacy event wire served` (route template, account id; no PII), because the INFO line of remove-tour-term R4 was never emitted in prod and the gate could not be measured. | (a) A new `/participations` top-level family for lists: the web already pages `/events`; a join on the same call is simpler and keeps one cursor. (b) Renaming `/participate` to `/rsvp`: churn and a second compat window for no clarity gain. (c) Switching the wire in one step: the web (Vercel) and the Lambda deploy separately; an old bundle would break. |
| D4 | **Call-up lives on the row:** `roster_entry_id`, `called_up`, `lineup_status` (`starter`, `sub`, `""`; stored English codes like the categories, UI "Titular"/"Suplente"), `minutes`. The event keeps ONE event-level fact, `lineup_saved_at` (today's `lineup.saved_at`: a match "registrada" for the Compromiso numbers). A lineup save writes every sent entry's row (creating the row of a guest or of a user who never signed up), clears the call-up fields of rows whose roster entry is not in the body (a guest row with nothing else left is deleted, as today the entry and its stats went with it), and sets `lineup_saved_at`, all in ONE `TransactWriteItems` (body capped at 99 entries + the event = 100 actions; the largest prod roster is far below: 89 roster rows across 4 competitions). Stats survive a save because they are separate fields (today's carry-over rule becomes structural). **"Convocado" follows attendance on the server:** when a write sets `attended` on a user row of a competition match and the user has a roster entry in that competition, the same UpdateItem sets `called_up = attended`, `roster_entry_id` and, when false, `lineup_status = ""`, `minutes = 0` (the rule of `web/src/utils/club-event-view.js::calledUpChanges`/`withCalledUp`). It does not set `lineup_saved_at` (only a coach save registers a match). Roster entries keep linking by `roster_entry_id`; removing an entry clears the call-up fields of its rows (guest rows deleted), a guest rename updates `name` on its rows. | (a) Keep the client-side sync loop (`calledUpSyncPlan` in `matches-panel.jsx`): two writers of one fact, index-lag workarounds, and it only runs when a coach opens the panel. (b) Derive `called_up` from `attended` at read time: a hidden rule; stored and shown values would differ. (c) Keep `lineup` entries on the event for call-up only: the map the owner wants gone. |
| D5 | **Atomic per-field writes.** Every write is one conditional `UpdateItem` on one row (`account_id` must match; `SET` only the fields given; `created_at = if_not_exists`), or one transaction for a lineup save. A stat or attendance patch sets only its fields (today the booker patch rewrote the whole booker map entry, so two coaches editing different fields of one player could lose one). RSVP and withdraw read the row strongly consistent, decide in the pure core, and write with `ConditionExpression updated_at = :seen` (optimistic; up to 3 retries, then 409). Counters stay absolute SETs (the UI sends the new value), as today. Every per-person write first calls `EventWrites.check()` (the freeze covers them). | `ADD` increments: the UI and the old wire send absolute values; changing that is a separate change (deferred). Unconditioned writes: lose the withdraw rule under concurrency. |
| D6 | **Readers read rows directly.** `UserService` analytics, `VotationService`, `PublicClubService` and `InsightsService` compute from `rows_by_event` with the Participation field names (`attended`, `yellow_card`, ...), counting only attendance records (`"attended" in row`; guests never have one). Deleted: `services/participation_reads.py` (`PARTICIPATION_READS`, shadow and the fallback to event bookers), `services/participation_sync.py`, `services/event_lineup_sync.py`, `core/lineups.py`, the booker adapters of `core/participation.py` (`booker_core`, `from_booker`, `booker_changes`, `bookers_by_event`, `with_participation_bookers`, `is_booker_row`), and the step-1/step-3 scripts (`backfill_participation.py`, `reconcile_participation.py`, `backfill_lineups.py`, `reconcile_lineups.py`). A reader failure is now a 5xx (no second source), fixed forward. | Keep `ParticipationReads` with the event fallback: the fallback source disappears with the maps; a "way back" switch is exactly the mirror period the owner rejected. |
| D7 | **Cutover: direct, inside a freeze, no pre-copy.** Freeze (the current code already answers 503 on every event, RSVP, booker and lineup write), deploy P1, run the fold from the plan computed under the freeze (digest-checked), reconcile, verify, unfreeze. P1 ignores leftover `lineup#` rows (one filter, deleted in P2) so the minute between deploy and fold never double-counts a person. The maps stay, frozen and unread, on the `ClubEvent` items until C (additive first: they are the rollback source). | (a) Pre-copy before the freeze: the current readers treat every row without `source` as a booker, so new RSVP-only and guest rows would show up in insights, analytics and the public overview before the cutover (guests would enter the top-scorer rankings). (b) Dual-write then switch: rejected by the owner. (c) Fold before deploying P1, under the old code: same exposure as (a) for the minutes until the deploy. |
| D8 | **Conflict rule: the booker value wins** for every field where a called-up user's lineup stats and booker stats disagree (prod: 24 player-match pairs; fields goals, assists, yellow_card, mvp, late). Why: every report the club sees reads the booker copy (insights, the users' analytics, the votation preview, the public overview, the details page and season stats), and the current web edits a user's stats only through the bookers card (`patchLineupEntryStat` is called only by `club-event-details-manual-bookers.jsx`, which lists guests only), so the lineup copy of a user is an older UI's leftover that no screen shows; booker-wins changes no number on any screen. The owner reviews the full list BEFORE the cutover (P0), with pairs where the lineup holds data and the booker does not flagged "revisar", and can override per pair or per field (`lineup`). The fold refuses to run unless every conflict found under the freeze has a decision (default or override). After the cutover there is one copy, editable in the app. | Lineup wins: changes numbers the club already sees. Max/OR merge: invents values nobody entered. Leave unresolved: fails the single-copy goal. |
| D9 | **Names.** Code and wire: `participation(s)`, `attendance`, `call-up`/`lineup`, `rsvp`; never `booker(s)` or `tour`. Web files: `club-event-details-bookers.jsx` -> `club-event-attendance-card.jsx`, `club-event-details-manual-bookers.jsx` -> `club-event-guest-call-ups.jsx`. UI (es/en): "Asistencia y estadísticas"/"Attendance and stats", "Confirmados"/"Confirmed", "Convocados sin cuenta" (kept), "Titular"/"Suplente" (kept), "Asistió"/"Dio aviso"/"Ausente" (kept). Locale keys: unused `label_booker` deleted; `label_manual_bookers_title/subtitle` -> `label_guest_call_ups_title/subtitle` (values unchanged). Guard tests (`api/tests/test_no_booker_term.py`, a web grep) fail on `booker` outside the allowlist from P2 on. | Keep the internal name `bookers`: the owner's request. |
| D10 | **Release order and infra.** No new table or index (by event: `event_index`; by person: `user_index`; lists: `account_id_index` or per-event queries, chosen by size). Infra changes are only C (drop the empty `match_index`; dev seed copies Participation) and never run between freeze and unfreeze (a `cdk deploy` rewrites the Lambda env and drops `EVENT_WRITES`). | A `workspace_index` or a person+date index now: not needed at 5k rows; deferred with a measurable trigger (section 14). |
| D11 | **Remove-tour-term coupling.** The fold package does not import `api/migrations/event_migration/` and never reads `Tour`/`Calendar`/`ClubMatch`/`Event`. P1 ports `event_migration/merge_events.py` (it repoints Participation rows with `is_booker_row`) to the unified rows: repoint every row of B to `{A}#{person}`, refuse and list on a collision. C runs after remove-tour-term R5 (its `reconcile_event_migration.py` and `reverse_events.py` compare and rebuild the three maps; stripping them earlier would read as drift). | Delete `merge_events.py` now: it is the owner-OK fix-forward tool of M until R5. |

---

## 1. Facts verified in code (develop @ 2744acd, 2026-11-25)

**Where the names live** (`git grep -i -I -E 'booker|participants|lineup'`, archive excluded; `sections/tournament/public-match-detail-view.jsx` `LineupCard` is the organizer product, a false friend):

| Layer | Files | Lines | Heaviest |
|---|---|---|---|
| API code (`api/api`, `core`, `services`, `repositories`, `di.py`) | 19 | 330 | `core/events.py` (46), `services/event_service.py` (45), `core/lineups.py` (25), `core/participation.py` (22), `services/event_lineup_sync.py` (16), `api/events.py` (14), `services/user_service.py` (13), `repositories/event_repo_ddb.py` (13), `services/participation_reads.py` (8), `services/public_club_service.py` (7), `di.py` (7), `participation_sync.py` (6), `api/schemas/club_tournaments.py` (5), `votation_service.py` (4) |
| API migrations | 10 | 88 | `backfill_lineups.py`, `reconcile_lineups.py`, `reconcile_participation.py`, `backfill_participation.py`, `usage_report.py` (reads `participants`: the monthly invoice), `event_migration/{verify,legacy_model,merge,migrate}` |
| API tests | 26 | 468 | `test_events_core.py` (56), `finance/test_event_service.py` (49), `finance/test_event_repo.py` (31), `test_lineups_core.py`, `test_participation_*` (8 files), `finance/test_lineup_scripts.py`, `finance/test_club_tournament_cascade.py`, `finance/test_events_routes.py` |
| Web actions and utils | 6 | 117 | `utils/club-event-view.js` (+test), `actions/club-events-api.js` (+test), `actions/club-events.js`, `actions/engagement.js` |
| Web screens | 15 | 169 | `engagement/matches-panel.jsx`, `club-event/club-event-details-content.jsx`, `-manual-bookers.jsx`, `overview/app/next-events.jsx`, `engagement/view/my-tournaments-view.jsx`, `attendance/view/attendance-view.jsx`, `club-event/club-event-details-bookers.jsx`, `-details-view.jsx`, `calendar/calendar-form.jsx`, `-season-stats.jsx`, `-performance-chart.jsx`, `-list.jsx`, `compromiso-table.jsx`, `compromiso-charts.jsx` |
| Web locales | 2 | 14 | `label_booker` (unused), `label_manual_bookers_title/subtitle`, participants labels |
| Infra (dev seed) | 6 | 45 | `scrub.py` `club_event` rules for `participants`, `bookers.*`, lineup; `seed_test_data.py` writes `participants: {}`, `bookers: {}`, `lineup`; `seed_dev_from_prod.py` does NOT copy Participation |
| Living docs | 3 | 28 | `ARCHITECTURE.md` "Event (canonical)" and "Participation" |

**Storage today.** `ClubEvent` item: `participants` (user id -> name), `bookers` (user id -> `{id, name, avatarUrl, guests, approved, late, yellowCard, redCard, mvp, goals, assists}`), `lineup` (`{entries: [{roster_entry_id, called_up, status: titular|suplente|"", minutes, goals, assists, mvp, late, yellow_card, red_card}], saved_at}`). `Participation` (`club_table`, PITR on, RETAIN): GSIs `account_id_index (account_id, id)`, `event_index (event_id, user_id)`, `user_index (user_id, event_id)`, `match_index (club_match_id, id)` (lineup rows only). Booker rows (no `source`): `id {event_id}#{user_id}`, `attended late yellow_card red_card mvp goals assists name event_id calendar_event_id user_id account_id created_at updated_at`. Lineup rows (`source = "lineup"`): `lineup#<club_match_id>#<roster entry>`, `event_id club_match_id roster_entry_id competition_id user_id (guest#<entry> for guests) guest name called_up lineup_status (starter|sub|"") minutes` + six stats.

**Writers today.** `EventService.participate` (`apply_rsvp`: per-key `SET/REMOVE #m.#k` on `participants` and `bookers`), `patch_booker` (rewrites the whole booker entry), `save_lineup` (whole `lineup` attribute; stats carried over by `validate_lineup`), `patch_lineup_entry_stat` (`SET lineup.entries[i].field`, conditioned on the entry id), `remove_from_competition`, `strip_roster_entry`, `resync_lineups_of_entry`, `delete`. After each, the best-effort mirrors `ParticipationSync` (booker rows) and `EventLineupSync` (lineup rows). All call `EventWrites.check()` first.

**Readers today.** `UserService` (`get_assists_stats`, `get_workspace_assists_stats`, `get_top_goals_and_assists`), `VotationService.preview`, `PublicClubService._event_stats` take `bookers` through `ParticipationReads` (`PARTICIPATION_READS` default `on` = rows, fallback to event bookers). `InsightsService` reads rows directly with `is_booker_row`. Web: `GET /events` lists and items carry the three maps; `matches-panel.jsx` writes `called_up` from `booker.approved` (`calledUpSyncPlan`). `usage_report.py` counts `participants` of events with `calendar_event_id`.

**Routes today** (`api/api/events.py`): `POST /events/{id}/participate` (workspace user/coach/admin), `PATCH /events/{id}/bookers/{user_id}` (admin/coach), `PUT /events/{id}/lineup`, `PATCH /events/{id}/lineup/{roster_entry_id}` (admin/coach); `GET /events/{id}` (account admin/user) returns the maps to every account member.

**Prod (given by the owner, from the R2/M reports):** 279 events; about 5.1k Participation rows (4,916 booker rows, 231 lineup rows); 24 player-match pairs whose booker and lineup stats disagree (fields goals, assists, yellow_card, mvp, late; `reconcile_lineups.py`). Dev: 326 events. The RSVP-only count (participants without a booker) and the guest count are produced by the P0 dry run.

**Constraints found in code:** a user is at most once in a competition roster (`club_tournament_service.py:195`); `LineupIn.entries` max 100 (`schemas/club_tournaments.py:47`); `PermissionChecker`/`WorkspacePermissionChecker` in `auth.py`; `ddb_transactions.transact_write` exists; boto3 resources are not thread-safe (the fold uses one client per worker thread).

**Baselines:** API `pytest tests -q` = **1344 passed, 6 skipped** (102 s, run 2026-11-25). Web: 14 `*.test.js` files under `node --test`.

---

## 2. The unified Participation row

| Attribute | Meaning | From (fold) |
|---|---|---|
| `id` | `{event_id}#{person_id}` | booker row id kept; new rows built |
| `account_id`, `workspace_id`, `event_id` | tenant, the event's workspace (immutable), the event | the event |
| `user_id` | the person: user id, or `guest#<roster_entry_id>` | booker key / roster `user_id` / guest rule |
| `guest` | `true` for a guest (omitted for users) | roster entry without `user_id` |
| `name` | display snapshot (the web re-derives users' names and avatars from live users) | booker `name`, else `participants[uid]`, else roster `guest_name` |
| `rsvp`, `rsvp_at` | `"yes"`/`"no"`; absent = no answer | D2 |
| `attended`, `late` | attendance record (present / gave notice) and late | booker `approved`, `late` |
| `roster_entry_id`, `called_up`, `lineup_status`, `minutes` | call-up | lineup entry (`titular` -> `starter`, `suplente` -> `sub`) |
| `goals`, `assists`, `yellow_card`, `red_card`, `mvp` | stats (counters 0..99, flags) | booker; lineup when the person has no booker; conflicts by D8 |
| `created_at`, `updated_at` | `created_at` kept on existing rows; every write sets `updated_at` | fold time T for written rows |

Absent values are omitted (never None). Not written any more: `source`, `club_match_id`, `competition_id` (derive from the event), `calendar_event_id` (left on old rows until C removes it). **Reader rule:** attendance and stats count only on rows with `attended` present, on events that `has_details`, as today.

**Event item after C:** no `participants`, `bookers`, `lineup`; new `lineup_saved_at` (set by the fold from `lineup.saved_at`, and by every lineup save). Wire adds the computed `participations` (list of row views) and `participation_summary` `{going, attended, present, called_up}` (counts of `rsvp yes`, attendance records, `attended true`, `called_up true`).

**Row wire (snake_case):** `id, event_id, person_id, user_id (null for a guest), guest, roster_entry_id, name, rsvp, attended, late, called_up, lineup_status, minutes, goals, assists, yellow_card, red_card, mvp, updated_at` (missing flags render false, counters 0, `rsvp`/`attended` null).

---

## 3. Fold rules (pure, `api/migrations/participation_fold/fold_model.py`)

Per `ClubEvent` item E (strongly consistent scan), with the roster by id and E's stored rows:
1. `participants[uid]` -> row(uid): `rsvp yes`, `name`.
2. `bookers[uid]` (a dict; non-dicts are skipped and listed, as the mirror does) -> row(uid): `attended = approved`, `late`, the five stats, `name`; `rsvp = "yes"` if uid in `participants` else `"no"`.
3. `lineup.entries[*]` whose roster entry exists and belongs to E's competition (others are listed as `orphan_lineup_entry` and dropped, as the mirror drops them) -> row(person): `roster_entry_id`, `called_up`, `lineup_status`, `minutes`; stats: if the person has a booker and any of the six stats differs -> a **conflict** `(event_id, person_id, field, booker value, lineup value, called_up)` resolved by the decisions file (default booker, D8); if no booker -> the lineup stats. Guests: `guest: true`, `name = guest_name`.
4. `lineup_saved_at = lineup.saved_at` on E (event write, additive).
5. Stored rows of E that the target does not contain: `lineup#...` rows (always), booker rows of bookers that no longer exist (drift; expected 0) -> deleted. Rows whose event does not exist (`orphan_row`) -> deleted. Drift between stored booker rows and `E.bookers` (`booker_row_drift`, field names) is reported; the maps win (they are today's source of truth).
6. Reported, never guessed: `name_mismatch` (booker name differs from the participants name), `non_dict_booker`, `orphan_lineup_entry`, `orphan_row`, `duplicate_person` (two lineup entries resolving to one person: must be 0 by the roster rule), counts by kind (`rsvp_only`, `booker_only`, `rsvp_and_booker`, `lineup_merged_into_booker`, `lineup_user_without_booker`, `guest`).

Writes are additive on existing rows (`UpdateItem SET` of the target fields, `REMOVE` of nothing except the stat fields D8 overrides), `PutItem attribute_not_exists(id)` for new rows, `DeleteItem` for the rows of step 5. The plan digest is the sha256 of the canonical JSON of (target rows, deletes, event writes, decisions).

---

## 4. API surface

**Final (after P2):**

| Route | Permission | Body / answer |
|---|---|---|
| `GET /events?workspace_id=&...&include=participations` | workspace member (unchanged) | items gain `participations` and `participation_summary` only with `include` |
| `GET /events/{id}` | account admin/user (unchanged) | always with `participations`, `participation_summary`, `lineup_saved_at` |
| `GET /events/{id}/participations?workspace_id=` | account admin/user, event in the workspace | `{event_id, items, summary}` |
| `POST /events/{id}/participate?workspace_id=` | workspace user/coach/admin (unchanged) | `{value: bool}` -> the event view (with participations) |
| `PATCH /events/{id}/participations/{person_id}?workspace_id=` | workspace admin/coach | partial `{attended?, late?, goals?, assists?, yellow_card?, red_card?, mvp?}` -> the row view. A user row must hold an attendance record; a guest row must be called up (today's two rules). `person_id` is URL-encoded (`guest%23<entry>`) |
| `PUT /events/{id}/lineup?workspace_id=` | workspace admin/coach (unchanged) | `{entries: [{roster_entry_id, called_up, lineup_status: starter|sub|"", minutes}]}` (max 99) -> the event view |

**Compat (P1 to P2):** no `include` -> views also carry `participants` (rows with `rsvp yes`: `{uid: name}`), `bookers` (user rows with `attended` present: old booker shape, `approved = attended`, `avatarUrl: null`, `guests: 1`), `lineup` (rows with `roster_entry_id`, entries sorted by roster entry id, `status` titular/suplente, camel `yellow_card`/`red_card` as today's wire, `saved_at = lineup_saved_at`; only when `lineup_saved_at` exists). `PATCH /events/{id}/bookers/{user_id}` `{name, value}` (`approved` -> `attended`, `yellowCard` -> `yellow_card`, `redCard` -> `red_card`) answers `{bookers}`; `PATCH /events/{id}/lineup/{roster_entry_id}` `{name, value}` patches the row of that entry's person and answers the event view; the lineup body accepts `status`. All in `api/core/participation_compat.py` and `api/api/events_compat.py`, deleted in P2.

---

## 5. Global constraints

- Solo-dev git: commits on `develop` (API dev auto-deploys on push), release to `main` for prod; identity = the `juandavid9611` noreply email (Vercel); do not touch `marketing/`; commit only what the task names.
- Writes to existing tables (`Participation`, `ClubEvent`) only inside M-P (approved cutover) or with the owner's OK. P0 is read-only (on-demand backups are not table writes).
- No infra deploy between freeze and unfreeze. Lambda env changes: console, or read-merge-write of the whole map.
- Exports, the conflict report and the plan file hold PII: `~/sportsmanage-exports/<env>-<ts>/` (0700 folder, 0600 files), never in the repo; the owner opens the report with `cmux markdown open <path>`; delete after C + 30 days unless the owner says otherwise.
- Checks (run before claiming a task done; record counts in the commit/PR):
  - API: `cd /Users/juan.arevalo/repos/sportsmanage/api && .venv/bin/python -m pytest tests -q` (baseline 1344 passed, 6 skipped)
  - Web (project-wide): `cd /Users/juan.arevalo/repos/sportsmanage/web && npm run lint && npm run build && node --test`
  - Infra (C only): `cd /Users/juan.arevalo/repos/sportsmanage/infra && .venv/bin/python -m pytest tests/unit scripts/dev_seed/tests -q`; repo root `infra/.venv/bin/python tools/synth_diff.py --head .`
- Review gate: an opus review of each release's diff before it goes to `main`; for M-P also of the runbook and the dev run output.
- Implementer models: **opus** for tasks marked (J) judgment; **sonnet** for (M) mechanical.

---

## 6. P0: read-only tools and the owner's conflict review (ships alone)

**Owner OK:** none (read-only; the report is for the owner). **Rollback:** none needed.

### P0.1 (J) Package skeleton `api/migrations/participation_fold/`
`__init__.py`; `common.py`: copy (do not import) from `event_migration/common.py` `check_environment`, `check_pitr`, `scan_all`, `lambda_environment`, `show`, exit codes (`0 ok, 1 drift/conflict, 2 env, 3 PITR, 4 not frozen, 5 decisions incomplete`), with `TABLES = {"ClubEvent": "CLUB_EVENT_TABLE_NAME", "Participation": "PARTICIPATION_TABLE_NAME", "ClubRosterEntry": "CLUB_ROSTER_TABLE_NAME", "ClubTournament": "CLUB_TOURNAMENT_TABLE_NAME"}` (verify the env var names in `repositories/ddb_session.py`). `legacy_rows.py` (pure): verbatim copies of today's `core/participation.from_booker`/`booker_core` and `core/lineups.plan_lineup_rows`/`stat_conflicts`/`STATUS` (needed by the report, by `reverse_fold.py` and after P1 deletes the originals).

### P0.2 (J) `fold_model.py` (pure, section 3)
`build(events, roster_by_id, rows, decisions, now) -> FoldPlan(targets, creates, updates, deletes, event_writes, conflicts, notes, counts)`, `digest(plan)`, `conflict_key(event_id, person_id)`. Tests `api/tests/migrations/test_participation_fold_model.py`: one test per rule of section 3 and D2 (participants only; booker only = withdrawn with data -> `rsvp no`; both; lineup merged with equal stats -> no conflict; differing stats -> conflict, default booker, override `lineup` per pair and per field; lineup user without booker keeps lineup stats; guest; orphan entry; orphan row; non-dict booker; non-details event: rsvp rows only, no `attended`; `lineup_saved_at`; digest stable under key order; idempotence: building from the folded state yields no writes).

### P0.3 (M) `export_tables.py --env dev|prod [--out ~/sportsmanage-exports]`
Same structure as `event_migration/export_tables.py`: PITR ENABLED on the four tables or exit 3 before reading; `create_backup(BackupName="pre-participation-fold-<table>-<ts>")`; consistent scan to `<table>.jsonl.gz`; `manifest.json` (counts, sha256, backup ARNs). Moto test.

### P0.4 (J) `fold_participation.py --env dev|prod [--report <dir>]` (dry run only in P0)
Prints table names first (exit 2 on mismatch), PITR check (exit 3), scans, builds with the default decisions, prints counts and note lists (ids and field names only). With `--report <dir>` writes, 0600: `conflicts.md` (one table per pair: date (Bogota), event title, player name, field, "Reportes (asistencia)" value, "Convocatoria" value, default, a "revisar" mark when the lineup holds a non-zero/true value and the booker a zero/false one), `decisions.json` template `{"<event_id>#<person_id>": "booker"}` for every pair, `plan.json` (the full plan, for the dev rehearsal comparison). `--execute` is NOT accepted in P0 (exit 2 with "available from P1"). Tests: dry run writes nothing (moto), report files are 0600, PII never on stdout.

### P0.5 Run and review
On dev then prod (read-only; table names exported in the shell, from the main checkout):
```bash
cd /Users/juan.arevalo/repos/sportsmanage/api
.venv/bin/python -m migrations.participation_fold.fold_participation --env prod --report ~/sportsmanage-exports/prod-$(date +%Y%m%dT%H%M)
cmux markdown open ~/sportsmanage-exports/prod-<ts>/conflicts.md
```
Expect about 24 conflict pairs (more only if non-called-up entries also differ; they are listed with `called_up false`). The owner edits `decisions.json` (`"booker"`, `"lineup"`, or `{"goals": "lineup", "mvp": "booker"}`) or tells the implementer, who edits it and records the digest. Checks: API pytest. **Review gate:** opus review of the package and the dev report.

---

## 7. P1: one API release (every per-person read and write on Participation; old wire still served)

Built and reviewed as tasks on a branch; merged to `develop` only with `EVENT_WRITES=frozen` already on the dev Lambda (M-P dev), and to `main` at M-P prod step 6.

### P1.1 (J) Pure core `api/core/participation.py` (rewrite)
Row attributes (section 2), `person_id(user_id=None, roster_entry_id=None)`, `participation_id(event_id, person_id)`, `has_attendance(row)`, `RECORDED_STATS = ("goals","assists","yellow_card","red_card","mvp","late")`, `rsvp_change(row, event, user, value, now) -> Op` (D2: `upsert(fields)`, `remove(fields)`, `delete`, or nothing; plus the D4 call-up rule when `roster_entry` is given), `patch_change(row, body, roster_entry) -> Op` (validation: allowed fields, counters 0..99, flags bool; user rows need an attendance record; guest rows need `called_up`; D4 rule), `lineup_changes(rows, entries, roster_by_id, now) -> (ops per row, deletes)` (D4), `strip_entry_changes(rows, roster_entry_id)`, `rename_guest_changes(rows, roster_entry_id, name)`, `view(row)`, `summary(rows)`. `api/core/participation_compat.py`: `legacy_maps(event, rows)` and `legacy_patch(name, value)` (section 4 compat). `api/core/events.py`: remove `participants`, `bookers`, `lineup` from `EVENT_ATTRIBUTES` wire handling (`WIRE_FIELDS` no longer includes them; keep them in a `RETIRED_ATTRIBUTES` tuple so `public_view` never shows the stored frozen maps), add `lineup_saved_at`; delete `apply_rsvp`, `apply_map_ops`, `new_booker`, `booker_field`, `booker_has_recorded_data`, `validate_lineup`'s stat carry-over, `lineup_entry_index`; keep `parse_lineup_stat` logic as part of `patch_change`. `new_event` no longer creates `participants: {}` / `bookers: {}`. Tests: `tests/test_participation_core.py` rewritten (one test per rule, ported from the old `test_events_core.py` RSVP/booker/lineup cases with the same expectations), `tests/test_participation_compat.py` (golden: for fixed stored events captured from the CURRENT code into `tests/fixtures/participation_fold/legacy_views.json` BEFORE the old code is deleted, `legacy_maps(fold(event))` equals the old maps field by field, except the documented D8 overrides and entry order).

### P1.2 (J) `ParticipationRepo` (`api/repositories/participation_repo_ddb.py`)
Keep `get`, `list_by_event`, `list_by_user`, `list_by_account`; add `get_consistent`, `apply(pid, account_id, op, *, expect_updated_at=None)` (one conditional UpdateItem: `SET` fields, `REMOVE` fields, `created_at = if_not_exists`, `account_id` check, optional `updated_at = :seen`; or a conditional delete), `rows_for_events(event_ids, account_id)` (<= 25 events: one `event_index` query each; else one `account_id_index` read filtered in memory), `transact(ops, event_update)` (via `ddb_transactions.transact_write`, max 100 actions). Delete `upsert`, `create_if_absent`, `list_by_match`, `delete_by_event` (replaced by `delete_all_of_event`, which deletes every row of the event). Every read drops rows with `source == "lineup"` until P2 (`_LEGACY_FILTER`, one line, with a P2 TODO naming this plan). Tests: `tests/finance/test_participation_repo.py` rewritten (moto): conditions, tenant refusal, optimistic retry, transaction size limit, the legacy filter.

### P1.3 (J) `ParticipationService` (`api/services/participation_service.py`)
`for_event(event, account_id)`, `for_events(events, account_id)`, `rsvp(event, user, value)` (writes check, consistent read, core, conditional write, 3 retries then `ParticipationConflict` -> 409; looks up the user's roster entry in the event's competition through `ClubRosterRepo.list_by_user` for the D4 rule), `patch(event, person_id, body)`, `save_lineup(event, entries)` (roster ids from `ClubRosterRepo.list_by_tournament`; one transaction with the event's `lineup_saved_at` and `updated_at`/`app_written_at`), `strip_roster_entry(events, entry_id)`, `rename_guest(events, entry_id, name)`, `delete_event_rows(event)`. `EventService`: `participate`, `patch_booker`, `save_lineup`, `patch_lineup_entry_stat` delegate to it (names on EventService become `rsvp`, `patch_participation`, `save_lineup`); `delete` deletes the event first, then its rows (an orphan row is invisible to readers and listed by `reconcile_fold.py`; the reverse order could lose rows of a surviving event); `remove_from_competition` clears call-ups of the event's rows (guest rows deleted) and REMOVEs `lineup_saved_at`; `strip_roster_entry`/`resync_lineups_of_entry` call the participation service; `_mirror` and both sync dependencies are deleted. Tests: `tests/test_participation_service.py` (fake repo: every D2/D4/D5 rule, frozen -> `WritesFrozen`, optimistic retry) and `tests/finance/test_event_service.py` updated (same scenarios as today's RSVP, booker, lineup, cascade tests, asserting rows instead of maps).

### P1.4 (J) Routes `api/api/events.py` + `api/api/events_compat.py`
New routes of section 4 (permissions copied from the neighbours: `ACCOUNT_MEMBERS` + `_in_workspace` for the GET, `EDITORS` for the PATCH); `include: str | None = Query(None, pattern="^participations$")` on the list and item; the views add `participations`/`participation_summary` (item always, list only with `include`); `LineupEntryIn` gains `lineup_status` (status kept as an alias until P2), `LineupIn.entries max_length=99`. `events_compat.py`: the compat rendering when `include` is absent and the two alias PATCH routes, each logging WARNING `legacy event wire served route=<template> account=<id>`. 409 for `ParticipationConflict`. Tests `tests/test_events_api.py` and `tests/finance/test_events_routes.py`: auth matrix of the new routes, tenant isolation, 503 when frozen on every per-person write, URL-encoded guest ids, compat on/off by `include`, WARNING emitted.

### P1.5 (J) Readers
`UserService._read_events` -> `_rows_by_event(account_id, events)` via `ParticipationRepo.rows_for_events`; rewrite `_assists_stats_from`, `_workspace_assists_stats_from`, `_top_goals_from` on rows (`attended`, `late`, `goals`, `assists`; attendance records only; names from live users as today). `VotationService._candidates_from` on rows (`attended`, `goals`, `assists`, `mvp`). `PublicClubService._event_stats`: attendance % = `attended true` / attendance records. `InsightsService`: replace `is_booker_row` with `has_attendance`. Delete `services/participation_reads.py`, `get_participation_reads`, `_reset_participation_reads_for_tests`, `get_participation_sync`, `get_event_lineup_sync` in `di.py`; wire `get_participation_service`. Tests: the existing reader tests (`tests/services/test_public_club_service.py`, `test_insights_service.py`, the users and votation tests) ported to row fixtures with the SAME expected numbers; delete `test_participation_reads*.py`, `test_participation_reader_wiring.py`, `test_participation_sync.py`, `test_participation_sources.py`, `test_lineups_core.py` and update `test_participation_di.py`.

### P1.6 (M) Scripts and other readers
`api/migrations/usage_report.py`: "users with calendar event participation" from Participation rows with `rsvp == "yes"` on events with `calendar_event_id` (same counts; verified in M-P step 9). Delete `backfill_participation.py`, `reconcile_participation.py`, `backfill_lineups.py`, `reconcile_lineups.py` and `tests/test_participation_scripts.py`, `tests/finance/test_participation_scripts_moto.py`, `tests/finance/test_lineup_scripts.py`. Port `event_migration/merge_events.py` (D11) and its test. `api/CLAUDE.md` mentions: update.

### P1.7 (J) Fold package, execute side
- `fold_participation.py --execute --decisions <file> --function <API Lambda> --expect-digest <sha>`: refuses unless the Lambda has `EVENT_WRITES=frozen` and serves these tables (exit 4/2), every conflict has a decision (exit 5), and the fresh digest equals `--expect-digest` (exit 1). Writes with 8 worker threads (one boto3 client each): updates and creates first, event writes, deletes last; prints counts and a final `done digest=<sha>`. Rerun after success = 0 writes.
- `reconcile_fold.py --env [--decisions <file>] [--since <ISO>] [--repair-orphans --i-have-owner-ok]`: read-only by default; rebuilds the target from the frozen maps and compares with the stored rows (missing, extra, different: field names only); invariants: no `lineup#` rows, no `source`, every id = `{event_id}#{user_id}`, one row per (event, person), event exists, `account_id`/`workspace_id` equal the event's. Rows with `updated_at > --since` (app writes after the unfreeze) are listed apart, not drift. Exit 0/1/2.
- `verify_fold.py --base-url --account --workspaces [--snapshot f | --compare f] [--write-checks --workspace <test ws>] [--decisions f]`: admin id token from env `SM_ID_TOKEN` (never logged). Snapshot/compare: `GET /events?workspace_id=` (all pages, WITHOUT `include`, so after P1 the compat maps are compared with the old maps), 20 sampled `GET /events/{id}`, `GET /votations/preview` for the current and previous month, the users analytics endpoints, the public overview, `GET /insights/competitive` and `/insights/training`. Compare normalizes lineup entry order and ignores only the decided D8 overrides, `name_mismatch` ids and orphan lineup entries from the dry run. After P1 also checks `GET /events/{id}/participations` agrees with the compat maps. `--write-checks`: creates a test event and a test competition match in the test workspace, RSVP yes (row `rsvp yes`, `attended true`), patch goals 2, RSVP no (row kept, `rsvp no`), a one-guest lineup save and a guest stat patch, the D4 rule for a rostered test user, then deletes everything and checks no row is left. Exit 0 only if all pass.
- `reverse_fold.py --env --since <ISO> --i-have-owner-ok [--execute]`: rollback after the unfreeze: for events with rows written since `--since`, rebuild `participants`/`bookers`/`lineup` on the `ClubEvent` item from the current rows and restore the old row layout (booker rows via `legacy_rows.from_booker`, `lineup#` rows via `plan_lineup_rows`; delete RSVP-only and guest `{event}#...` rows the old readers would miscount). Dry run by default.
Tests `api/tests/migrations/test_participation_fold_scripts.py` (moto): not frozen -> 4, missing decision -> 5, digest changed -> 1, execute then rerun = 0 writes, reconcile clean after execute, reverse round trip (`reverse(fold(state)) == state` on the old attributes).

### P1.8 (M) Docs
`ARCHITECTURE.md`: "Event (canonical)" (item without the three maps, `lineup_saved_at`, new routes, compat window and its end), "Participation" rewritten (row, ids, D2/D4/D5 rules, reader rule, scripts), remove `PARTICIPATION_READS`. `docs/NAMING.md`: "Retired term: booker(s)" (decision, allowlist, until when).

Checks: API pytest (new count recorded), `git grep -n -i booker -- api/core api/services api/repositories api/di.py` only in the compat modules. **Review gate:** opus review of the full P1 diff, the golden fixtures, and the M-P runbook.

---

## 8. M-P: the cutover (dev rehearsal, then prod)

### M-P dev (full, with write checks)
Same steps as prod on `jmanage-api-dev`, with `--write-checks`; P1 reaches dev by merging to `develop` at step 6. Paste counts, notes, conflicts (ids only) and timings into the P1 PR for the opus review and the owner.

### M-P prod runbook (owner picks a low-traffic slot, e.g. 22:00 America/Bogota; announce about 20 minutes without RSVP, attendance or event edits)

| Step | Action | Writes allowed |
|---|---|---|
| 0 | Save the current prod Lambda zip (`aws lambda get-function --function-name jmanage-api-prod --query Code.Location`, download to the export folder) and the env map | yes |
| 1 | `export_tables.py --env prod` (PITR check, on-demand backups, export) | yes |
| 2 | `verify_fold.py --snapshot before.json` (old code); `usage_report.py` for the last full month -> `before-usage.log` | yes |
| 3 | `fold_participation.py --env prod --report <dir>`: compare with the P0 report; any NEW conflict pair goes to the owner now (decision recorded in `decisions.json`) | yes |
| 4 | Freeze: add `EVENT_WRITES=frozen` to the prod Lambda env (console, merge). Confirm `POST /events/{id}/participate` answers 503 | no (503) |
| 5 | Wait 3 minutes (containers drain; timeout 120 s). `fold_participation.py --env prod --report <dir2>` (frozen dry run): note `digest=<P>`; every conflict must be in `decisions.json` | no |
| 6 | Release P1 to `main` (`api-deploy.yml`, code only, env kept). Confirm live: `GET /events/{id}/participations` 200; a PATCH answers 503 | no |
| 7 | `fold_participation.py --env prod --execute --decisions decisions.json --function jmanage-api-prod --expect-digest <P>` | no |
| 8 | `reconcile_fold.py --env prod --decisions decisions.json`: exit 0 | no |
| 9 | `verify_fold.py --compare before.json --decisions decisions.json`: exit 0; `usage_report.py` same month -> identical counts to `before-usage.log` | no |
| 10 | Unfreeze: remove `EVENT_WRITES` (or `on`). Record the time T_unfreeze | yes |
| 11 | Owner: one RSVP, one attendance toggle, one stat edit, one lineup save in the app (old web, through the compat wire); `verify_fold.py --compare` again and `reconcile_fold.py --since <T_unfreeze>` | yes |
| 12 | Release W1 (section 9) | yes |

**Expected freeze:** steps 4-10, 15-20 minutes (scan of 279 events and about 5.4k rows in seconds; the fold writes about 5.2k updates/creates and 231+ deletes in under a minute with 8 workers; the rest is checks).

### Rollback
- **Before step 10 (frozen):** redeploy the step 0 zip (`aws lambda update-function-code --function-name jmanage-api-prod --zip-file fileb://...`) or re-run `api-deploy.yml` on the previous commit; then, if step 7 ran, `reverse_fold.py --env prod --since <step 7 start> --i-have-owner-ok --execute` (the maps were never changed, so it only restores the old row layout); unfreeze. Nothing the users wrote is lost (they could not write).
- **After step 10:** prefer fix forward. If rollback is required: freeze, `reverse_fold.py --since <T_unfreeze> --i-have-owner-ok --execute` (rebuilds the maps and the old rows of the events written since), old code, unfreeze. Participation and ClubEvent have PITR (35 days) and the step 1 backups.
- **A script damages data:** restore the backup or PITR into a NEW table, compare, copy back the affected items (owner OK).

---

## 9. W1: web release (right after M-P; Vercel)

**Owner OK:** none. **Rollback:** revert; the API still serves the old wire until P2.

### W1.1 (J) Actions and pure adapters
`web/src/actions/club-events-api.js`: `include=participations` on every list and item key that needs people (lists of the calendar, next-events, club-event list, attendance, competition matches); `patchParticipation(id, personId, fields, workspaceId)` (`PATCH /events/{id}/participations/{encodeURIComponent(personId)}`) replaces `patchBooker` and `patchLineupEntryStat`; `participateClubEvent` unchanged path; `saveLineup` sends `lineup_status`; `setCalledUp` deleted. `web/src/actions/club-events.js`: exports renamed; `useGetEventParticipations(id)` for the details page if needed. `web/src/utils/club-event-view.js` (+ test): `toCalendarItem` -> `going` (rows `rsvp yes`) instead of `participants`; `toClubEventView` -> `attendance` (user rows with `attended` != null, view fields `{personId, userId, name, attended, late, goals, assists, yellowCard, redCard, mvp}`) and `callUps`; `toLineup(rows, lineupSavedAt)` built from rows (`lineup_status` starter/sub); `toEngagementMatch` without `bookers`; delete `calledUpChanges`, `calledUpSyncPlan`, `withCalledUp`, `MAX_CALLED_UP_SYNC_ATTEMPTS`; `patchParticipation` (optimistic RSVP) edits `participations`. `actions/engagement.js` `getLineupsByMatch` reads the new lineup view (`lineup_saved_at` = "registrada").

### W1.2 (J) Screens
| Screen | Change |
|---|---|
| Calendar `sections/calendar/calendar-form.jsx` | "Voy" state from `going` (user's row `rsvp yes`); remove the comment about bookers |
| Next events `sections/overview/app/next-events.jsx` | count, names and "copy list" from `rsvp yes` rows; labels "Confirmados" |
| Event list `club-event/club-event-list.jsx` | confirmed count and "you are in" from attendance records |
| Event details `club-event/view/club-event-details-view.jsx`, `club-event-details-content.jsx`, `club-event-performance-chart.jsx` | read `attendance`; KPI "Confirmados" |
| Attendance card `club-event-details-bookers.jsx` -> `club-event-attendance-card.jsx` | title "Asistencia y estadísticas"; each toggle and counter sends ONE field to `patchParticipation` |
| Guest call-ups `club-event-details-manual-bookers.jsx` -> `club-event-guest-call-ups.jsx` | rows of guests called up; stat edits via `patchParticipation(guest#<entry>)` |
| Season stats `club-event-season-stats.jsx` | aggregates from `attendance` (keys by `personId`, not by name: today's name keying merges two players with one name) |
| Attendance view `attendance/view/attendance-view.jsx` | `getStatus(attendanceByPerson, id)`: no record -> Ausente, `attended` -> Asistió, false -> Dio aviso; the toggle patches `attended` |
| Matches panel `engagement/matches-panel.jsx` | `LineupForm` seeds from the rows; the sync `useEffect` and its refs deleted (D4 server rule); save sends `lineup_status`; `POSITION_OPTIONS` values `starter`/`sub`, labels Titular/Suplente |
| My tournaments, Compromiso `engagement/view/my-tournaments-view.jsx`, `compromiso-table.jsx`, `compromiso-charts.jsx` | `lineup_status` codes; "registrada" from `lineup_saved_at` |
| Votation wizard | only the hook name if renamed (it reads dates only) |

### W1.3 (M) Wording and guard
Locale keys per D9 in both `common.json`; `label_booker` deleted. Guard: `git grep -n -i booker -- web/src` prints nothing.

Checks: lint, build, `node --test` (club-event-view and club-events-api tests updated, new tests for `toLineup(rows)` and the attendance view model); manual smoke on dev then prod: calendar RSVP yes/no, next-events count and copy, details attendance toggles and stats, guest call-ups, attendance grid toggle, matches panel lineup save, my tournaments, Compromiso, votation preview. **Review gate:** opus review.

---

## 10. P2: remove the old wire (short window)

**Gate:** W1 live in prod 48 hours, and CloudWatch Logs Insights on the API log group `filter @message like "legacy event wire served" | stats count() by bin(1h)` shows 0 for the last 24 hours (WARNING level, so it is emitted). Owner informed; if the owner accepts removal without the gate, record it (accepted risk: stale tabs of the old bundle see empty lists of people and 404 on the two alias routes).
- API: delete `api/api/events_compat.py`, `api/core/participation_compat.py`, their tests and golden fixtures; the `status` alias of `LineupEntryIn`; the `lineup#` read filter in `ParticipationRepo`; `event_migration/verify_event_migration.py` write checks move to the new routes (or the file is gone if remove-tour-term R5 already ran). Guard `api/tests/test_no_booker_term.py` (copy of `test_no_tour_term.py`, `DETECT = (?i)booker`, allowlist: `migrations/participation_fold/` until C + 30 days, `migrations/event_migration/` and `tests/migrations/`/`tests/fixtures/` until their R5, `migrations/archive/`, `docs/`, the guard itself).
- Docs: ARCHITECTURE compat paragraph removed.
- P2 as built (2026-11-26): the list route ALWAYS embeds `participations` and `participation_summary` (unlike the "Final" table of section 4); `include=participations` is still accepted on every route, validated by the same pattern, and returns the same answer. Lineup entries refuse unknown fields (422), so an old bundle's `status` save writes nothing.
- Checks: API pytest, web checks, guards. **Review gate:** opus review.

---

## 11. C: data cleanup and infra (owner-confirmed; at least 14 days after M-P, and after remove-tour-term R5)

1. Fresh `export_tables.py --env prod`; restore one backup into a scratch table to prove it restores; delete the scratch table.
2. `strip_event_maps.py --env prod --i-have-owner-ok [--execute]` (new script in the fold package): REMOVE `participants`, `bookers`, `lineup` from every `ClubEvent` item that has a `lineup_saved_at` or folded rows, conditioned on the item's map digest equal to the export's; REMOVE `calendar_event_id` from Participation rows. Dry run first; dev then prod.
3. Infra release: remove `match_index` from Participation (one GSI change; `synth_diff.py` exits 1 for a removal: owner review); dev seed: `seed_dev_from_prod.py` copies Participation with new `scrub.py` rules (`name` -> fake, `user_id` -> the same fake mapping as users, guest names -> fake), drop the `participants`/`bookers.*`/lineup rules of `club_event`; `seed_test_data.py` writes rows and `lineup_saved_at` instead of the maps (+ `test_scrub.py`, `test_test_data.py`, README). Never inside a freeze.
4. Code release: delete `reverse_fold.py` (the maps are gone) and keep the rest of the package until C + 30 days, then delete it and its allowlist entry.

---

## 12. What can go wrong, and the fix forward

| Risk | How it shows | Fix forward |
|---|---|---|
| A new conflict pair appears between P0 and the freeze | step 5 exits 5 | owner decides it in the window (default booker), rerun step 5 |
| The owner's override was wrong | a player's number changes on screen | edit it in the app (one copy now) |
| Drift between booker rows and `Event.bookers` before the fold | dry-run `booker_row_drift` | expected 0; the maps win by rule; listed for the owner |
| Readers double-count between deploy (6) and fold (7) | none: P1 drops `lineup#` rows; RSVP-only rows do not exist yet | if the fold fails, the old copy still reads correctly; rerun 7 or roll back |
| Fold partly written (crash) | reconcile exit 1 | rerun step 7 (idempotent: digest of the remaining plan) while frozen |
| Compat render differs from the old maps | `verify --compare` diff; old web screen shows wrong people | fix `participation_compat.py`, redeploy (golden fixtures should catch it first) |
| A missed reader of `bookers`/`participants`/`lineup` | wire guard or a screen with empty people after P2 | port it to rows; the frozen maps are still there until C |
| `usage_report.py` counts differ (invoice) | step 9 diff | fix the port before unfreezing (frozen, no rush on data) |
| Concurrent RSVP and attendance edit on one row | 409 after 3 retries | user retries; the core rules are unchanged |
| Lineup save over 99 entries | 422 | no real roster is near it; raise via a chunked save if ever needed |
| D4 server rule surprises a coach (Convocado flips with attendance) | feedback | same converged result as today's web sync; documented in ARCHITECTURE |
| Orphan rows after an event delete fails half-way | `reconcile_fold.py` lists `orphan_row` | `--repair-orphans --i-have-owner-ok` |
| Lambda env reset by an infra deploy during the freeze | `EVENT_WRITES` gone | no infra deploys in the window; re-freeze and rerun step 7/8 |
| Reader latency grows with history (`list_by_account`) | p95 of analytics/insights | deferred `workspace_index`/person+date index (section 14) |
| Rollback needed after unfreeze | | `reverse_fold.py` (owner OK), old code, unfreeze |

---

## 13. Owner's OK needed

1. **The conflict decisions** (`decisions.json`) from the P0 report: default booker for every pair unless the owner overrides; and any new pair found at step 3/5.
2. **The M-P slot** and its writes to `Participation` and `ClubEvent` (`lineup_saved_at`) inside the freeze of about 15-20 minutes: about 5.2k row updates/creates and the deletion of the 231 `lineup#` rows (their data folded into the person rows, kept in the export).
3. Prod `--write-checks` workspace, if wanted in prod (otherwise dev plus the owner's step 11).
4. Any write outside the freeze: `reverse_fold.py`, `reconcile_fold.py --repair-orphans`, a re-fold, `merge_events.py`.
5. The P2 removal if the log gate cannot be met.
6. C: stripping the three maps from `ClubEvent` and `calendar_event_id` from rows, removing `match_index`, copying Participation into the dev seed.
7. Informed (no OK needed): D4 behavior ("Convocado" follows attendance immediately; a match counts as "registrada" only after a coach saves the call-up, while today opening the panel auto-saved it).
Not needing OK: P0 (read-only, backups), P1/W1/P2 code, freeze and unfreeze (operational, owner informed).

---

## 14. Deferred / open

1. **Index by person plus date** (spec 4.2): add `event_start_at` on rows + `user_start_index`, maintained on reschedule, when a pillar needs time-bounded per-person queries (trigger: insights or analytics p95 above 1 s).
2. `workspace_index (workspace_id, event_id)` for the list joins (rows already carry `workspace_id`; same trigger).
3. An explicit "No voy" without a previous yes, RSVP for guests, a coach marking attendance for a called-up user who never signed up (today impossible; the row shape allows it).
4. `ADD` increments for counters; an attendance enum.
5. Guests in insights rankings (today they never count).
6. `delete_workspace.py` does not delete Participation rows (pre-existing gap).
7. `User.user_metrics` and the organizer product's `TournamentMatchEvent`: untouched.
8. Showing the people list only to admins/coaches (today every account member reads them; kept for parity).

## 15. Review focus

- D2 withdraw rule and D4 call-up rule in `core/participation.py`, and that every reader counts only attendance records: this is what keeps every number identical.
- Golden fixtures captured from the CURRENT code before deletion; they prove the old web bundle keeps working through P1.
- The runbook order (freeze, deploy, digest-checked fold, reconcile, verify, unfreeze) and the fold's refusal conditions (not frozen, missing decision, digest changed).
- `reverse_fold.py` round trip: the only way back after the unfreeze until C.
- No infra deploy and no `infra/**` merge to `main` between steps 4 and 10.
