# Step 2: Event unification (Event read model: mirror, backfill, reconcile, shadow reads, read switch)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One `Event` record per club event (training, match, other) with a stable `event_id`, derived from today's three sources (`Calendar`, `Tour`, `ClubMatch`) by a best-effort mirror, kept honest by an idempotent backfill and a read-only/repair reconcile, and adopted first by the one server-side reader that needs only event metadata (the pillar insights), behind a shadow-compare switch. The web keeps calling `/calendar`, `/tours` and `/club-tournaments` unchanged.

**Architecture:** `Event` is a derived read model, exactly like `Participation` in step 1. The sources stay canonical: Calendar for scheduling (title, start, end, workspace, location, type), Tour for results (scores; per-person facts already live in `Participation`), ClubMatch for the opponent and the competition. Every service write that changes an event calls `EventSync.refresh(account_id, calendar_ids=..., tour_ids=..., match_ids=...)` with the ids it touched (before and after the write). The refresh re-reads those sources with strongly consistent reads, regroups them with ONE pairing rule (both pointers must agree), rebuilds each event from scratch and deletes the event ids that no longer exist. That makes the mirror idempotent and immune to what the caller happened to see (the lost-update problem step 1 documented for `bookers` does not apply). A failure is logged and alerted, never raised. `reconcile_events.py` recomputes everything from fresh scans, reports drift and the link anomalies (orphans, dangling and one-sided pointers, paired sources that disagree), and `--repair` rebuilds drifted events through the same `refresh`.

**Identity (the cross-entity key):** an event backed by a tour has the **tour id** (`Participation.event_id` already is the tour id, so nothing in step 1 changes). A calendar event with no paired tour is `cal_<calendar id>`; a club match with no paired calendar event is `cm_<match id>`. Tour-backed ids never change. `cal_`/`cm_` ids change when the source gets paired later (for example a match linked to a calendar event); nothing may store a reference to a `cal_`/`cm_` id until Event becomes canonical (deferred, see "Deferred / open").

**Tech Stack:** Python 3.12, FastAPI, boto3 DynamoDB resource, moto (the `finance_db` fixture), AWS CDK (infra), pytest. Tests run from `api/` with `/Users/juan.arevalo/repos/sportsmanage/api/.venv/bin/python -m pytest tests -q`.

**Spec:** `docs/superpowers/specs/2026-11-23-entity-rearchitecture-design.md`, sections 4.2 (`Event`), 6 (migration step 2), 7 (risks: "Step 2 is the riskiest"). Predecessors: `docs/superpowers/plans/2026-11-24-step1-participation-mirror.md` and `...-step1c-participation-shadow-reads.md` (same pattern, live in prod).

**Verification of this plan:** every code block below was applied to a scratch copy of `develop` at `189cc98` and run: the API suite went from 969 to 1039 passed (6 skipped), `infra/tests/unit/test_api_fixture_sync.py` passes, and `tools/synth_diff.py` reports for dev and prod "Added 1 (`Event`), Changed 2 (API Lambda environment, API IAM policy), Result: OK".

## Facts verified in code (develop @ 189cc98, 2026-11-24)

1. **Three linked entities in two pointer pairs, TrainingSession links to nothing.** `Calendar.tour_id` ↔ `Tour.calendar_event_id` and `Calendar.club_match_id` ↔ `ClubMatch.calendar_event_id`. There is no Tour ↔ ClubMatch pointer: the web joins them through the calendar event (`matches-panel.jsx`: `events.find(e => e.id === match.calendar_event_id)` then `useGetTour(linkedEvent.tourId)`; `tour-details-manual-bookers.jsx`: `events.find(e => e.tourId === tourId).clubMatchId`). `TrainingSession` (`services/training_session_service.py`) stores `title, date, location, team_group, objective, exercises, status...` and no event or calendar id.
2. **The pairs are written non-atomically.** `CalendarService.create` puts the calendar item (with a pre-generated `tour_id`), then links the match (two `update_item`s), then notifies users, then creates the tour. If the notification raises, the calendar event points at a tour that never exists. `CalendarService._sync_club_link`/`_link_match`/`_clear_event_link` update up to three items separately.
3. **Deleting a calendar event leaves its tour behind.** `CalendarService.delete` clears the linked match's `calendar_event_id` and deletes the calendar item; it never touches the tour, which keeps its `bookers`, `scores` and a dangling `calendar_event_id`, stays in `/tours` lists and keeps counting in every analytics reader. `TourService.delete` (`DELETE /tours/{id}`) never touches the calendar event (its `tour_id` dangles; `CalendarService.participate` logs a warning for that case). `ClubTournamentService.delete_match`/`delete_tournament` clear `Calendar.club_match_id` (`_unlink_calendar_event`).
4. **Tours without a calendar event exist by construction:** `POST /tours` (web `tour-new-edit-form.jsx` `createTour`) creates a tour with no `calendarEventId`; `DELETE /calendar/{id}` orphans the tour (fact 3); `migrations/delete_2025_calendar_events.py` deleted calendar items without their tours. The "about 15" count is from the audit; this plan's dry-run backfill and reconcile print the exact prod number (`tour_only` origin, and the `tour_without_calendar` / `tour_dangling_calendar` / `tour_calendar_one_sided` anomaly lists).
5. **Tour is canonical for results, Calendar for scheduling.** Only `Tour.scores` holds a score (ClubMatch has `date, rival, tournament_id, calendar_event_id, lineup` and no score). Per-person stats: `Tour.bookers` (mirrored into Participation) and a second copy in `ClubMatch.lineup.entries` (goals, assists, mvp, late, cards per roster entry). `CalendarService.update` pushes title/start/end/location/category/group to the tour (`_tour_attrs_from_event`) only when one of those changed, and pushes date and title (as rival) to the linked match (`_sync_match_from_event`); a tour edited directly (`PUT /tours/{id}`) can drift from its calendar event.
6. **Date formats are mixed.** `Calendar.event_start/event_end` and calendar-created `Tour.available.startDate` are epoch milliseconds (web `fTimestamp`); tours created directly carry ISO strings; `ClubMatch.date` is `YYYY-MM-DD`. Every reader parses them itself (`core/insights.tour_start`, `votation_service._parse_start`, `public_club_service._parse_start`); naive values are read as America/Bogota.
7. **Categories:** the calendar form offers `match`, `training`, `money`, `other` (`calendar-form.jsx`); every calendar event creates a tour, including `money` and `other`. Readers only use `match` and `training`.
8. **Server-side readers of event lists** all read Tour: `InsightsService.get` (`list_tours`, then `window_tours`), `UserService.get_assists_stats`/`get_workspace_assists_stats`/`get_top_goals_and_assists`/the match-results reader (`list_tours`), `VotationService.preview_candidates` (`TourRepo.list_filtered`), `PublicClubService._build` (`list_for_public_overview`), `WorkspaceService.check_deletable` (calendar and tour by group). The insights use only `id`, `eventType`, `group`, `available.startDate`, `scores` of each tour (`core/insights.py`), and their per-person numbers already come from Participation.
9. **Pre-existing truncation risk:** `TourRepo.list_all` and `CalendarRepo.list_all` run ONE `query` on `account_id_index` without following `LastEvaluatedKey` (1 MB page). An account whose tours exceed 1 MB (bookers maps make tours large) gets a silently truncated list in insights and analytics. `CalendarRepo.list_by_group` and `TourRepo.list_filtered` are full-table scans. The new `EventRepo` paginates and has an index by start date.
10. **Web shapes that must not change before a read switch:** `GET /calendar` items (`allDay, start, end, group, tourId, location, createTour, clubMatchId, participants, title, category, color, description`), `GET /tours[/{id}]` (`name, createdAt, tourGuides, location, calendarEventId, eventType, group, images, bookers, scores, available, services, publish, content, tags`) and `/club-tournaments/{id}/matches` (`id, tournamentId, date, rival, calendarEventId, lineup`). `Calendar.participants` is read by the web (`calendar-form.jsx`, `next-events.jsx`), not only written.
11. **Infra:** `Calendar` and `Tour` tables have key `id` and one `account_id_index` (PITR on); `ClubMatch` is a `club_table` with `tournament_index (tournament_id, date)`. A NEW table can be created with several GSIs at once (Participation was); the one-GSI-per-update limit applies to existing tables. `infra/tests/unit/test_api_fixture_sync.py` requires every `TABLES` entry of `api/tests/finance/conftest.py` to match the stack (key `id`, same GSIs, env var on the API Lambda). The infra venv has no pytest (CI installs it): run `infra/.venv/bin/pip install pytest` once, or call the test function directly.

## Design decisions (smallest safe design)

- **Event is a mirror, not a rewrite.** No source table, attribute, route or response shape changes. The web is untouched. The only behavior change before the read switch is extra writes to a new table.
- **One pairing rule, both pointers must agree.** `calendar.tour_id == tour.id AND tour.calendar_event_id == calendar.id` (same for calendar ↔ match). A one-sided pointer does not pair; both sources then get their own event and the reconcile lists the anomaly. This makes the grouping the same whichever source a write starts from (`resolve` == `group_all`, tested).
- **Field precedence:** scheduling from Calendar, falling back to Tour, then ClubMatch; scores only from Tour; opponent and `competition_id` only from ClubMatch (`competition_id` = `ClubMatch.tournament_id`, which step 3 names Competition without changing ids). `type` is `training`, `match` or `other` (money and other become `other`; the raw value is kept in `category`). `start_at`/`end_at` are normalized to ISO-8601 UTC with whole seconds; a match-only event is all-day at midnight America/Bogota. Absent values are omitted, never `None` (they key sparse indexes).
- **Not mirrored (deferred):** `Calendar.participants` (an RSVP list: it belongs in Participation), tour presentation fields (`images`, `services`, `content`, `tags`, `publish`, `tour_guides`), calendar `color`/`description`/`create_tour`, ClubMatch `lineup` (per-person: step 3), and a `status` (no source has one).
- **Orphan tours (spec open question 2): import.** Every tour becomes an event (`origin = "tour_only"` when it has no paired calendar event). Today every analytics reader already counts them, so importing keeps the numbers; archiving would change them. If the owner later wants some archived, an `archived` attribute can be set on those Event rows only (the mirror's upsert preserves attributes it does not own, tested), and Event readers can skip them as an explicit, separate change.
- **First read switch = the insights event list only.** It needs only event metadata, already reads per-person data from Participation, and gains the paginated, date-bounded `account_start_index` query (fixes fact 9 for that reader). Under `on` it serves only tour-backed events, so the event set is the same as today; including match-only matches or skipping archived events is a later, explicit change.

## Global Constraints

- **Additive only.** A new table and new code paths. No existing table, attribute, route or API response changes. `Calendar`, `Tour`, `ClubMatch` keep being written exactly as today (the only edit to old code paths is calling the mirror and returning the previously linked calendar id from two private helpers).
- **A mirror failure never fails or changes a request.** `EventSync.refresh` never raises; each service also wraps the call. Failures log `event sync failed`, alert Slack (`Event sync failed`, suppressed 15 min) and are repaired by `reconcile_events.py --repair`.
- **Kill switches (no code deploy):** mirror off = remove `EVENT_TABLE_NAME` from the API Lambda environment (then `get_event_sync`, `get_event_reads` and the insights event path are all inactive). Reads = `EVENT_READS=off|shadow|on` (unset or unknown = `shadow`). Never use `aws lambda update-function-configuration --environment Variables={...}` with only one variable: it REPLACES the whole map. Use the console, or read, merge and write back all variables. The CDK value returns on the next infra deploy.
- **Tenant isolation:** every Event carries `account_id`; source reads are tenant-checked; upsert refuses another account's row; deletes are conditional on the account; sources of different accounts never pair.
- **Infra ships as its own release** (Phase 2A) before any API code uses the table.
- **Prod data (owner authorized 2026-11-24):** the backfill and the repair read `Calendar`, `Tour`, `ClubMatch` and write ONLY the new `Event` table. Dry run first; the scripts print every table name and exit 2 when they belong to different environments; the source tables are never modified (the reconcile only reports link anomalies).
- **Commit rules:** repo-local git identity is the `juandavid9611` noreply address (do not change it); every commit message ends with a blank line and a `Co-Authored-By:` line naming the model that wrote it; PR descriptions end with `🤖 Generated with [Claude Code](https://claude.com/claude-code)`; code and comments in English; Daniel-facing text in Spanish.

## Review Focus

1. The pairing rule: a one-sided pointer never pairs, and `resolve` from any source returns the same group as `group_all` (Task 2).
2. Stale ids: linking a match deletes its `cm_` event; deleting a calendar event keeps the tour as a `tour_only` event and deletes `cal_`; deleting a tour leaves a `cal_` event and deletes the tour-id event; nothing of another account is touched (Task 4).
3. Every Calendar/Tour/ClubMatch write that changes an event refreshes it, including the previously linked calendar event when a match moves (Task 4); bookers-only and image-only writes and `participate` refresh nothing.
4. `CalendarService.create` refreshes even when notification or tour creation fails (`try/finally`), and the request's outcome (exception or result) is unchanged (Task 4).
5. `EventRepo.upsert` removes optional fields the event no longer has (opponent after an unlink) and keeps `created_at` and attributes it does not own (`archived`) (Task 3).
6. Absent values are omitted, never `None`, so the sparse indexes never see a NULL key (Tasks 2, 3).
7. The backfill is create-only; the repair goes through fresh reads; the scripts never write a source table (Task 5, tested by comparing source scans before and after).
8. `EVENT_READS`: `off` never touches Event, `on` never loads tours unless it falls back, `shadow` serves tours and alerts only on a mismatch confirmed by a second check, and the alert carries no names or values (Task 6).
9. With `EVENT_TABLE_NAME` unset, every service and the insights behave exactly as before (Tasks 4, 7).

## File Structure

| File | Responsibility |
|---|---|
| `infra/sportsmanage_infra/sportsmanage_infra_stack.py` (modify) | `Event` table via `club_table` (3 extra GSIs), `EVENT_TABLE_NAME`, grant |
| `api/tests/finance/conftest.py` (modify) | `Calendar`, `Tour`, `ClubMatch`, `Event` in `TABLES` |
| `api/repositories/ddb_session.py` (modify) | `event_table()` |
| `api/core/events.py` (create) | pure: identity, pairing, `resolve`, `group_all`, `build_event`, `compare`, `link_anomalies` |
| `api/repositories/event_repo_ddb.py` (create) | `EventRepo` (upsert, create-if-absent, delete, lists) and `EventSources` (fresh source reads) |
| `api/services/event_sync.py` (create) | best-effort `refresh` |
| `api/services/tour_service.py`, `calendar_service.py`, `club_tournament_service.py`, `api/di.py` (modify) | call the mirror after each event-changing write |
| `api/migrations/backfill_events.py`, `reconcile_events.py` (create) | create-only backfill; report and `--repair` |
| `api/services/event_reads.py` (create) | `EVENT_READS` modes, `tour_view`, shadow compare |
| `api/services/insights_service.py`, `api/di.py` (modify) | insights event list through `EventReads` |
| `ARCHITECTURE.md` (modify) | document Event, the mirror, the scripts and the switch |
| `api/tests/test_events_core.py`, `tests/finance/test_event_repo.py`, `tests/test_event_sync.py`, `tests/test_event_hooks.py`, `tests/finance/test_event_scripts.py`, `tests/test_event_reads.py` (create) | tests |

## Phases (each ships alone and can stop there)

| Phase | Ships | Tasks | Reversible by |
|---|---|---|---|
| 2A | Infra release: the empty `Event` table | 1 | leave it (RETAIN, unused) |
| 2B | API: the mirror writes Events on every change; nothing reads them | 2, 3, 4 | remove `EVENT_TABLE_NAME` (or revert) |
| 2C | Ops: backfill and reconcile scripts; run on dev then prod; orphan report to the owner | 5 | Event-only writes; re-run repair or drop rows |
| 2D | API: insights event list in `shadow` by default | 6, 7, 8 | `EVENT_READS=off` |
| 2E | Switch: default `on` after a quiet shadow and a clean reconcile | 9 | `EVENT_READS=shadow` or `off` |

---

## Phase 2A: infra release

### Task 1: The `Event` table (infra, fixture, session getter)

**Files:**
- Modify: `infra/sportsmanage_infra/sportsmanage_infra_stack.py`, `api/tests/finance/conftest.py`, `api/repositories/ddb_session.py`
- Test: `infra/tests/unit/test_api_fixture_sync.py` (existing; must keep passing)

**Interfaces:**
- Produces: table construct `Event` (key `id`; GSIs `account_id_index (account_id, id)` from `club_table`, `account_start_index (account_id, start_at)`, `workspace_start_index (workspace_id, start_at)`, `competition_index (competition_id, start_at)`, all projection ALL, PITR and RETAIN); Lambda env var `EVENT_TABLE_NAME`; `ddb_session.event_table()`. The fixture also gains the three source tables so the source reader can be tested with moto.

- [ ] **Step 1: Add the table, env var and grant to the stack.** In `sportsmanage_infra_stack.py`, right after the closing `])` of `participation_table = club_table("Participation", [...])`, add:

```python
        # Unified club event (training, match, other). Step 2 mirrors Calendar, Tour and ClubMatch into it; the id is the
        # tour id when a tour backs the event, else "cal_<calendar id>" or "cm_<match id>" (api/core/events.py).
        event_table = club_table("Event", [
            ("account_start_index", "account_id", "start_at"),
            ("workspace_start_index", "workspace_id", "start_at"),
            ("competition_index", "competition_id", "start_at"),
        ])
```

In the API Lambda `environment` dict, right after `"PARTICIPATION_TABLE_NAME": participation_table.table_name,` add `"EVENT_TABLE_NAME": event_table.table_name,`. Right after `participation_table.grant_read_write_data(api)` add `event_table.grant_read_write_data(api)`.

- [ ] **Step 2: Add the fixture entries** (`TABLES` must mirror the stack exactly; `Calendar` and `Tour` have only `account_id_index`):

```diff
--- a/api/tests/finance/conftest.py
+++ b/api/tests/finance/conftest.py
@@ -54,6 +54,19 @@
         ("event_index", "event_id", "user_id", S),
         ("user_index", "user_id", "event_id", S),
     ]),
+    # The three event sources (step 2 reads them fresh to derive Event) and the Event read model itself.
+    "Calendar": ("CALENDAR_TABLE_NAME", [("account_id_index", "account_id", "id", S)]),
+    "Tour": ("TOUR_TABLE_NAME", [("account_id_index", "account_id", "id", S)]),
+    "ClubMatch": ("CLUB_MATCH_TABLE_NAME", [
+        ("account_id_index", "account_id", "id", S),
+        ("tournament_index", "tournament_id", "date", S),
+    ]),
+    "Event": ("EVENT_TABLE_NAME", [
+        ("account_id_index", "account_id", "id", S),
+        ("account_start_index", "account_id", "start_at", S),
+        ("workspace_start_index", "workspace_id", "start_at", S),
+        ("competition_index", "competition_id", "start_at", S),
+    ]),
 }
```

- [ ] **Step 3: Add the session getter:**

```diff
--- a/api/repositories/ddb_session.py
+++ b/api/repositories/ddb_session.py
@@ -127,6 +127,10 @@
     return dynamodb.Table(os.getenv("PARTICIPATION_TABLE_NAME"))
 
 
+def event_table():
+    return dynamodb.Table(os.getenv("EVENT_TABLE_NAME"))
+
+
 def finance_tournament_table():
     endpoint = os.getenv("FINANCE_TOURNAMENT_DDB_ENDPOINT")
     resource = local_dynamodb(endpoint) if endpoint else dynamodb
```

- [ ] **Step 4: Verify.** From the repo root: `make infra-venv` if `infra/.venv` is missing, then `infra/.venv/bin/pip install pytest` (once) and `infra/.venv/bin/python -m pytest infra/tests/unit/test_api_fixture_sync.py -q`; then `make infra-synth`; then `make synth-diff BASE=<a clean checkout of origin/develop>` (for example `git worktree add --detach .claude/worktrees/base origin/develop`, removed afterwards).
Expected: the sync test passes; synth OK; the diff for dev and prod shows exactly `ADDED Event... (AWS::DynamoDB::Table)`, `CHANGED API... Environment`, `CHANGED APIServiceRoleOverflowPolicy... PolicyDocument`, "Result: OK". Then the whole API suite from `api/` (green, 969 passed).

- [ ] **Step 5: Commit**

```bash
git add infra/sportsmanage_infra/sportsmanage_infra_stack.py api/tests/finance/conftest.py api/repositories/ddb_session.py
git commit -m "feat(infra): Event table (unified club event read model) with start-date indexes"
```

**Ship 2A:** PR to `develop`, CI green (infra-ci synth diff "one new table"), merge, watch Deploy Infra on dev (stack `UPDATE_COMPLETE`, `Event` `ACTIVE` with 4 GSIs, `EVENT_TABLE_NAME` on the Lambda). Release `develop` → `main` and watch prod the same way. Nothing uses the table yet.

---

## Phase 2B: the mirror

### Task 2: Pure core (`core/events.py`)

**Files:**
- Create: `api/core/events.py`
- Test: `api/tests/test_events_core.py`

**Interfaces:**
- Produces: `Sources(calendar, tour, match)`; `to_utc_iso(raw) -> str | None`; `event_type(category) -> str`; `tour_paired(c, t)`, `match_paired(c, m) -> bool`; `event_id_for(sources) -> str | None`; `candidate_ids(*, calendar_ids, tour_ids, match_ids) -> set[str]`; `build_event(sources, now) -> dict | None`; `resolve(get, *, calendar_id | tour_id | match_id) -> Sources` with `get(kind, id)` where kind is `calendar`, `tour` or `match`; `group_all(calendars, tours, matches) -> list[Sources]`; `derive_all(...) -> list[dict]`; `event_core(item)`, `compare(expected, stored) -> {"missing", "extra", "different"}`; `source_ids(item) -> {"calendar_ids", "tour_ids", "match_ids"}`; `link_anomalies(calendars, tours, matches) -> dict[str, list[str]]`; `same_environment(*table_names) -> bool`; constants `CAL_PREFIX = "cal_"`, `MATCH_PREFIX = "cm_"`, `EVENT_FIELDS`, `OPTIONAL_FIELDS`. Items are sources in STORED form (snake_case attributes, as the repos return them).

- [ ] **Step 1: Write the failing tests**

```python
# api/tests/test_events_core.py
from decimal import Decimal

from core.events import (
    EVENT_FIELDS, Sources, build_event, candidate_ids, compare, event_id_for, event_type, group_all, link_anomalies,
    match_paired, resolve, source_ids, to_utc_iso, tour_paired,
)

NOW = "2026-11-24T10:00:00+00:00"
START_MS, END_MS = 1764000000000, 1764007200000  # 2025-11-24 16:00 and 18:00 UTC
START, END = "2025-11-24T16:00:00+00:00", "2025-11-24T18:00:00+00:00"


def cal(**over):
    base = {"id": "c1", "account_id": "acc1", "title": "vs Rojos", "category": "match", "event_start": START_MS,
            "event_end": END_MS, "user_group": "ws1", "event_location": "Cancha 1", "all_day": False,
            "tour_id": "t1", "club_match_id": "m1", "participants": {}}
    base.update(over)
    return base


def tour(**over):
    base = {"id": "t1", "account_id": "acc1", "tour_name": "vs Rojos", "event_type": "match", "user_group": "ws1",
            "available": {"startDate": START_MS, "endDate": END_MS}, "scores": {"home": Decimal("2"), "away": Decimal("1")},
            "event_location": "Cancha 1", "calendar_event_id": "c1", "bookers": {}}
    base.update(over)
    return base


def match(**over):
    base = {"id": "m1", "account_id": "acc1", "workspace_id": "ws1", "tournament_id": "ct1", "date": "2025-11-24",
            "rival": "vs Rojos", "calendar_event_id": "c1", "lineup": None}
    base.update(over)
    return base


def getter(*items_by_kind):
    store = {}
    for kind, items in items_by_kind:
        for item in items:
            store[(kind, item["id"])] = item
    return lambda kind, item_id: store.get((kind, item_id))


# ── to_utc_iso ───────────────────────────────────────────────────────

def test_to_utc_iso_reads_every_stored_form():
    assert to_utc_iso(START_MS) == START
    assert to_utc_iso(START_MS // 1000) == START
    assert to_utc_iso(str(START_MS)) == START
    assert to_utc_iso(Decimal(START_MS)) == START
    assert to_utc_iso(START_MS + 123) == START  # whole seconds
    assert to_utc_iso("2025-11-24T11:00:00-05:00") == START
    assert to_utc_iso("2025-11-24T16:00:00Z") == START
    assert to_utc_iso("2025-11-24T11:00:00") == START  # naive = Bogota
    assert to_utc_iso("2025-11-24") == "2025-11-24T05:00:00+00:00"  # midnight Bogota


def test_to_utc_iso_is_none_for_absent_or_garbage():
    for raw in (None, "", True, "garbage", "nan", float("inf"), {"x": 1}):
        assert to_utc_iso(raw) is None


def test_event_type_keeps_training_and_match_only():
    assert [event_type(c) for c in ("training", "match", "money", "other", None)] == [
        "training", "match", "other", "other", "other"]


# ── pairing and identity ─────────────────────────────────────────────

def test_pairing_needs_both_pointers_and_the_same_account():
    assert tour_paired(cal(), tour()) and match_paired(cal(), match())
    assert not tour_paired(cal(), tour(calendar_event_id="other"))
    assert not tour_paired(cal(tour_id="other"), tour())
    assert not tour_paired(cal(), tour(account_id="acc2"))
    assert not match_paired(cal(), match(calendar_event_id=None))
    assert not tour_paired(None, tour()) and not match_paired(cal(), None)


def test_event_id_prefers_the_tour_then_the_calendar_then_the_match():
    assert event_id_for(Sources(cal(), tour(), match())) == "t1"
    assert event_id_for(Sources(calendar=cal())) == "cal_c1"
    assert event_id_for(Sources(match=match())) == "cm_m1"
    assert event_id_for(Sources()) is None


def test_candidate_ids_cover_every_form_and_skip_empty():
    assert candidate_ids(calendar_ids=["c1", None], tour_ids=["t1", ""], match_ids=["m1"]) == {"t1", "cal_c1", "cm_m1"}


# ── build_event ──────────────────────────────────────────────────────

def test_a_full_group_merges_the_three_sources():
    assert build_event(Sources(cal(), tour(), match()), NOW) == {
        "id": "t1", "account_id": "acc1", "origin": "calendar", "type": "match", "category": "match",
        "title": "vs Rojos", "start_at": START, "end_at": END, "all_day": False, "workspace_id": "ws1",
        "location": "Cancha 1", "scores": {"home": 2, "away": 1}, "opponent": "vs Rojos", "competition_id": "ct1",
        "tour_id": "t1", "calendar_event_id": "c1", "club_match_id": "m1", "synced_at": NOW,
    }


def test_the_calendar_wins_for_scheduling_and_the_tour_fills_gaps():
    item = build_event(Sources(cal(title="Calendario", event_location=""), tour(tour_name="Tour",
                                                                                 event_location="Sede")), NOW)
    assert item["title"] == "Calendario" and item["location"] == "Sede"
    assert "opponent" not in item and "competition_id" not in item and "club_match_id" not in item


def test_a_tour_only_event():
    item = build_event(Sources(tour=tour(calendar_event_id=None)), NOW)
    assert item["id"] == "t1" and item["origin"] == "tour_only" and item["all_day"] is False
    assert item["start_at"] == START and item["scores"] == {"home": 2, "away": 1}
    assert "calendar_event_id" not in item


def test_a_match_only_event_is_an_all_day_match_without_scores():
    item = build_event(Sources(match=match(calendar_event_id=None)), NOW)
    assert item == {
        "id": "cm_m1", "account_id": "acc1", "origin": "match_only", "type": "match", "category": "match",
        "title": "vs Rojos", "start_at": "2025-11-24T05:00:00+00:00", "all_day": True, "workspace_id": "ws1",
        "opponent": "vs Rojos", "competition_id": "ct1", "club_match_id": "m1", "synced_at": NOW,
    }


def test_a_money_calendar_event_is_other_and_keeps_its_category():
    item = build_event(Sources(calendar=cal(category="money", tour_id=None, club_match_id=None)), NOW)
    assert item["type"] == "other" and item["category"] == "money" and item["id"] == "cal_c1"


def test_absent_values_are_omitted_never_none():
    item = build_event(Sources(tour={"id": "t9", "account_id": "acc1"}), NOW)
    assert item == {"id": "t9", "account_id": "acc1", "origin": "tour_only", "type": "other", "all_day": False,
                    "tour_id": "t9", "synced_at": NOW}
    assert build_event(Sources(), NOW) is None


# ── grouping ─────────────────────────────────────────────────────────

CALS = [cal(), cal(id="c2", tour_id="t2", club_match_id=None), cal(id="c3", tour_id="t3", club_match_id="m3")]
TOURS = [tour(), tour(id="t2", calendar_event_id="c2"), tour(id="t3", calendar_event_id="cX"),
         tour(id="t4", calendar_event_id=None)]
MATCHES = [match(), match(id="m3", calendar_event_id="c3"), match(id="m5", calendar_event_id=None)]


def test_group_all_puts_every_source_in_exactly_one_group():
    groups = {event_id_for(g): g for g in group_all(CALS, TOURS, MATCHES)}
    assert sorted(groups) == ["cal_c3", "cm_m5", "t1", "t2", "t3", "t4"]
    assert groups["t1"].match["id"] == "m1"
    assert groups["cal_c3"].tour is None and groups["cal_c3"].match["id"] == "m3"  # t3 points elsewhere
    assert groups["t3"].calendar is None


def test_resolve_from_any_source_finds_the_same_group_as_group_all():
    get = getter(("calendar", CALS), ("tour", TOURS), ("match", MATCHES))
    expected = {event_id_for(g): g for g in group_all(CALS, TOURS, MATCHES)}
    starts = [{"calendar_id": c["id"]} for c in CALS] + [{"tour_id": t["id"]} for t in TOURS] + \
             [{"match_id": m["id"]} for m in MATCHES]
    for start in starts:
        found = resolve(get, **start)
        assert found == expected[event_id_for(found)], start


def test_resolve_of_a_missing_source_is_empty():
    get = getter(("calendar", []), ("tour", []), ("match", []))
    assert resolve(get, tour_id="nope") == Sources() == resolve(get, calendar_id="x") == resolve(get, match_id="y")
    assert resolve(get) == Sources()


def test_resolve_never_pairs_across_accounts():
    get = getter(("calendar", [cal()]), ("tour", [tour(account_id="acc2")]), ("match", []))
    assert resolve(get, calendar_id="c1") == Sources(calendar=cal())


# ── reconcile helpers ────────────────────────────────────────────────

def test_compare_reports_missing_extra_and_different_ignoring_decimal_and_sync_time():
    expected = [build_event(Sources(cal(), tour(), match()), NOW), build_event(Sources(tour=tour(id="t4")), NOW)]
    stored = [dict(expected[0], synced_at="older", scores={"home": Decimal("2"), "away": Decimal("1")}),
              {"id": "cm_gone", "account_id": "acc1"}]
    assert compare(expected, stored) == {"missing": ["t4"], "extra": ["cm_gone"], "different": []}
    stored[0]["title"] = "Otro"
    assert compare(expected, stored)["different"] == [("t1", {"title": ("vs Rojos", "Otro")})]


def test_event_fields_do_not_include_sync_time():
    assert "synced_at" not in EVENT_FIELDS and "id" not in EVENT_FIELDS


def test_source_ids_include_the_id_encoded_source():
    assert source_ids({"id": "cal_c1"}) == {"calendar_ids": ["c1"], "tour_ids": [], "match_ids": []}
    assert source_ids({"id": "cm_m1", "calendar_event_id": "c9"}) == {
        "calendar_ids": ["c9"], "tour_ids": [], "match_ids": ["m1"]}
    assert source_ids({"id": "t1", "tour_id": "t1", "club_match_id": "m1"}) == {
        "calendar_ids": [], "tour_ids": ["t1"], "match_ids": ["m1"]}


def test_link_anomalies_list_every_broken_or_one_sided_link():
    cals = CALS + [cal(id="c6", tour_id="gone", club_match_id="gone"), cal(id="c7", tour_id=None, club_match_id=None)]
    tours = TOURS + [tour(id="t8", calendar_event_id="missing")]
    report = link_anomalies(cals, tours, MATCHES + [match(id="m9", calendar_event_id="missing")])
    assert report["tour_without_calendar"] == ["t4"]
    assert report["tour_dangling_calendar"] == ["t3", "t8"]
    assert report["calendar_tour_one_sided"] == ["c3"]
    assert report["calendar_dangling_tour"] == ["c6"] and report["calendar_dangling_match"] == ["c6"]
    assert report["calendar_without_tour"] == ["c7"]
    assert report["match_dangling_calendar"] == ["m9"]
    assert report["divergent_start"] == [] and report["divergent_type"] == []


def test_link_anomalies_report_paired_sources_that_disagree():
    report = link_anomalies([cal(event_start=START_MS + 3_600_000, category="training")], [tour()], [match()])
    assert report["divergent_start"] == ["c1"] and report["divergent_type"] == ["c1"]
    assert report["divergent_workspace"] == []


def test_derive_all_builds_one_event_per_group():
    from core.events import derive_all
    assert sorted(e["id"] for e in derive_all(CALS, TOURS, MATCHES, NOW)) == ["cal_c3", "cm_m5", "t1", "t2", "t3", "t4"]


def test_same_environment_needs_every_table_in_the_same_stack():
    from core.events import same_environment
    assert same_environment("jmanage-dev-Tour", "jmanage-dev-Event", "jmanage-dev-Calendar")
    assert same_environment("jmanage-Tour", "jmanage-Event")
    assert not same_environment("jmanage-dev-Tour", "jmanage-Event")
```

- [ ] **Step 2: Run to verify it fails**

Run (from `api/`): `/Users/juan.arevalo/repos/sportsmanage/api/.venv/bin/python -m pytest tests/test_events_core.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'core.events'`.

- [ ] **Step 3: Implement**

```python
# api/core/events.py
"""Event: one record per club event (training, match, other), the unified read model of Calendar, Tour and ClubMatch.

Step 2 of the entity re-architecture mirrors the three source tables into the `Event` table. They stay the source of
truth until a read switch: Calendar for scheduling (title, start, end, workspace, location, type), Tour for results
(scores; per-person facts are in Participation), ClubMatch for the opponent and the competition. Pure functions only.

Identity: an event backed by a tour has the TOUR id (Participation already uses the tour id as `event_id`). A calendar
event with no paired tour is "cal_<calendar id>"; a club match with no paired calendar event is "cm_<match id>".
Sources pair only when BOTH pointers agree (calendar.tour_id == tour.id and tour.calendar_event_id == calendar.id;
calendar.club_match_id == match.id and match.calendar_event_id == calendar.id), so the grouping is the same whichever
source a change starts from.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Callable, Iterable
from zoneinfo import ZoneInfo

BOGOTA = ZoneInfo("America/Bogota")  # naive dates are club-local, as in the insights and votation readers
CAL_PREFIX = "cal_"
MATCH_PREFIX = "cm_"

# Everything the mirror derives, compared by the reconcile (not `synced_at` or `created_at`).
EVENT_FIELDS = (
    "account_id", "origin", "type", "category", "title", "start_at", "end_at", "all_day", "workspace_id", "location",
    "scores", "opponent", "competition_id", "tour_id", "calendar_event_id", "club_match_id",
)
# Removed from the stored item when a refresh no longer derives them (for example the opponent after an unlink).
OPTIONAL_FIELDS = tuple(f for f in EVENT_FIELDS if f not in ("account_id", "origin", "type", "all_day"))

# (kind, id) -> the stored source item of the caller's account, or None. kind is "calendar", "tour" or "match".
Getter = Callable[[str, str], "dict[str, Any] | None"]


@dataclass(frozen=True)
class Sources:
    """The source items that make one event (any of them may be None)."""
    calendar: dict | None = None
    tour: dict | None = None
    match: dict | None = None


def to_utc_iso(raw: Any) -> str | None:
    """An instant as an ISO-8601 UTC string with whole seconds, from what the sources store: epoch seconds or
    milliseconds (number, Decimal or numeric string), an ISO string (naive = America/Bogota) or a date "YYYY-MM-DD"
    (midnight America/Bogota). None when absent or unreadable."""
    if raw is None or isinstance(raw, bool) or raw == "":
        return None
    try:
        number = float(raw)
        if number > 1e10:
            number /= 1000.0
        return datetime.fromtimestamp(number, tz=timezone.utc).replace(microsecond=0).isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        pass
    try:
        parsed = datetime.fromisoformat(str(raw).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=BOGOTA)
    return parsed.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def event_type(category: Any) -> str:
    """`training` and `match` are kept; everything else (money, other, missing) is `other`."""
    return category if category in ("training", "match") else "other"


def _same_account(a: dict, b: dict) -> bool:
    return a.get("account_id") == b.get("account_id")


def tour_paired(calendar: dict | None, tour: dict | None) -> bool:
    return bool(
        calendar and tour and _same_account(calendar, tour)
        and calendar.get("tour_id") == tour.get("id") and tour.get("calendar_event_id") == calendar.get("id")
    )


def match_paired(calendar: dict | None, match: dict | None) -> bool:
    return bool(
        calendar and match and _same_account(calendar, match)
        and calendar.get("club_match_id") == match.get("id") and match.get("calendar_event_id") == calendar.get("id")
    )


def event_id_for(sources: Sources) -> str | None:
    if sources.tour:
        return sources.tour["id"]
    if sources.calendar:
        return CAL_PREFIX + sources.calendar["id"]
    if sources.match:
        return MATCH_PREFIX + sources.match["id"]
    return None


def candidate_ids(*, calendar_ids: Iterable[str | None] = (), tour_ids: Iterable[str | None] = (),
                  match_ids: Iterable[str | None] = ()) -> set[str]:
    """Every event id that a set of touched sources may have had (the refresh deletes the ones no longer derived)."""
    ids = {t for t in tour_ids if t}
    ids |= {CAL_PREFIX + c for c in calendar_ids if c}
    ids |= {MATCH_PREFIX + m for m in match_ids if m}
    return ids


def _first(*values: Any) -> Any:
    for value in values:
        if value is not None and value != "":
            return value
    return None


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError, ArithmeticError):
        return 0


def _scores(tour: dict) -> dict[str, int] | None:
    scores = tour.get("scores")
    if not isinstance(scores, dict):
        return None
    return {"home": _int(scores.get("home")), "away": _int(scores.get("away"))}


def build_event(sources: Sources, now: str) -> dict[str, Any] | None:
    """The Event of a group of paired sources (None when the group is empty). Calendar wins for scheduling, then
    Tour, then ClubMatch; scores come from Tour; opponent and competition from ClubMatch. Absent values are omitted,
    never stored as None (they key sparse indexes)."""
    event_id = event_id_for(sources)
    if event_id is None:
        return None
    c, t, m = sources.calendar or {}, sources.tour or {}, sources.match or {}
    available = t.get("available") if isinstance(t.get("available"), dict) else {}
    category = _first(c.get("category"), t.get("event_type"), "match" if m else None)
    item = {
        "id": event_id,
        "account_id": (c or t or m)["account_id"],
        "origin": "calendar" if c else "tour_only" if t else "match_only",
        "type": event_type(category),
        "category": category,
        "title": _first(c.get("title"), t.get("tour_name"), m.get("rival")),
        "start_at": to_utc_iso(_first(c.get("event_start"), available.get("startDate"), m.get("date"))),
        "end_at": to_utc_iso(_first(c.get("event_end"), available.get("endDate"))),
        "all_day": bool(c.get("all_day")) if c else not t,  # a match-only event has a date, no time
        "workspace_id": _first(c.get("user_group"), t.get("user_group"), m.get("workspace_id")),
        "location": _first(c.get("event_location"), t.get("event_location")),
        "scores": _scores(t) if t else None,
        "opponent": _first(m.get("rival")),
        "competition_id": _first(m.get("tournament_id")),
        "tour_id": t.get("id"),
        "calendar_event_id": c.get("id"),
        "club_match_id": m.get("id"),
        "synced_at": now,
    }
    return {k: v for k, v in item.items() if v is not None and v != ""}


def _from_calendar(get: Getter, calendar: dict | None) -> Sources:
    if not calendar:
        return Sources()
    tour = get("tour", calendar["tour_id"]) if calendar.get("tour_id") else None
    match = get("match", calendar["club_match_id"]) if calendar.get("club_match_id") else None
    return Sources(
        calendar,
        tour if tour_paired(calendar, tour) else None,
        match if match_paired(calendar, match) else None,
    )


def resolve(get: Getter, *, calendar_id: str | None = None, tour_id: str | None = None,
            match_id: str | None = None) -> Sources:
    """The group one source belongs to, from fresh reads (pass exactly one id). Empty when the source is gone."""
    if calendar_id:
        return _from_calendar(get, get("calendar", calendar_id))
    if tour_id:
        tour = get("tour", tour_id)
        if not tour:
            return Sources()
        calendar = get("calendar", tour["calendar_event_id"]) if tour.get("calendar_event_id") else None
        return _from_calendar(get, calendar) if tour_paired(calendar, tour) else Sources(tour=tour)
    if match_id:
        match = get("match", match_id)
        if not match:
            return Sources()
        calendar = get("calendar", match["calendar_event_id"]) if match.get("calendar_event_id") else None
        return _from_calendar(get, calendar) if match_paired(calendar, match) else Sources(match=match)
    return Sources()


def group_all(calendars: Iterable[dict], tours: Iterable[dict], matches: Iterable[dict]) -> list[Sources]:
    """Every source in exactly one group, with the same pairing rule as `resolve` (backfill and reconcile)."""
    tours_by_id = {t["id"]: t for t in tours if t.get("id")}
    matches_by_id = {m["id"]: m for m in matches if m.get("id")}
    used_tours: set[str] = set()
    used_matches: set[str] = set()
    groups: list[Sources] = []
    for calendar in calendars:
        if not calendar.get("id"):
            continue
        tour = tours_by_id.get(calendar.get("tour_id"))
        tour = tour if tour_paired(calendar, tour) else None
        match = matches_by_id.get(calendar.get("club_match_id"))
        match = match if match_paired(calendar, match) else None
        groups.append(Sources(calendar, tour, match))
        if tour:
            used_tours.add(tour["id"])
        if match:
            used_matches.add(match["id"])
    groups += [Sources(tour=t) for tid, t in tours_by_id.items() if tid not in used_tours]
    groups += [Sources(match=m) for mid, m in matches_by_id.items() if mid not in used_matches]
    return groups


def _plain(value: Any) -> Any:
    if isinstance(value, bool):
        return value
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    return value


def event_core(item: dict[str, Any]) -> dict[str, Any]:
    return {f: _plain(item.get(f)) for f in EVENT_FIELDS}


def compare(expected: Iterable[dict[str, Any]], stored: Iterable[dict[str, Any]]) -> dict[str, list]:
    """Drift between the events derived from the sources and the stored Event rows."""
    exp = {e["id"]: event_core(e) for e in expected}
    act = {s["id"]: event_core(s) for s in stored}
    different = []
    for event_id in sorted(exp.keys() & act.keys()):
        diff = {f: (exp[event_id][f], act[event_id][f]) for f in EVENT_FIELDS if exp[event_id][f] != act[event_id][f]}
        if diff:
            different.append((event_id, diff))
    return {
        "missing": sorted(exp.keys() - act.keys()),
        "extra": sorted(act.keys() - exp.keys()),
        "different": different,
    }


def source_ids(item: dict[str, Any]) -> dict[str, list[str]]:
    """The source ids an event (stored or derived) names, plus the one its id encodes: what a repair refreshes."""
    calendar_ids = [item["calendar_event_id"]] if item.get("calendar_event_id") else []
    tour_ids = [item["tour_id"]] if item.get("tour_id") else []
    match_ids = [item["club_match_id"]] if item.get("club_match_id") else []
    event_id = item.get("id") or ""
    if event_id.startswith(CAL_PREFIX):
        calendar_ids.append(event_id[len(CAL_PREFIX):])
    elif event_id.startswith(MATCH_PREFIX):
        match_ids.append(event_id[len(MATCH_PREFIX):])
    elif event_id:
        tour_ids.append(event_id)
    return {"calendar_ids": sorted(set(calendar_ids)), "tour_ids": sorted(set(tour_ids)),
            "match_ids": sorted(set(match_ids))}


def link_anomalies(calendars: Iterable[dict], tours: Iterable[dict], matches: Iterable[dict]) -> dict[str, list[str]]:
    """The broken or one-sided links between the sources, and paired sources that disagree. Report only."""
    calendars, tours, matches = list(calendars), list(tours), list(matches)
    cal_by_id = {c["id"]: c for c in calendars if c.get("id")}
    tour_by_id = {t["id"]: t for t in tours if t.get("id")}
    match_by_id = {m["id"]: m for m in matches if m.get("id")}
    out: dict[str, list[str]] = {key: [] for key in (
        "tour_without_calendar", "tour_dangling_calendar", "tour_calendar_one_sided",
        "calendar_without_tour", "calendar_dangling_tour", "calendar_tour_one_sided",
        "match_dangling_calendar", "match_calendar_one_sided", "calendar_dangling_match", "calendar_match_one_sided",
        "divergent_start", "divergent_workspace", "divergent_type",
    )}
    for tour in tour_by_id.values():
        ref = tour.get("calendar_event_id")
        if not ref:
            out["tour_without_calendar"].append(tour["id"])
        elif ref not in cal_by_id:
            out["tour_dangling_calendar"].append(tour["id"])
        elif not tour_paired(cal_by_id[ref], tour):
            out["tour_calendar_one_sided"].append(tour["id"])
    for match in match_by_id.values():
        ref = match.get("calendar_event_id")
        if ref and ref not in cal_by_id:
            out["match_dangling_calendar"].append(match["id"])
        elif ref and not match_paired(cal_by_id[ref], match):
            out["match_calendar_one_sided"].append(match["id"])
    for cal in cal_by_id.values():
        tour_ref, match_ref = cal.get("tour_id"), cal.get("club_match_id")
        if not tour_ref:
            out["calendar_without_tour"].append(cal["id"])
        elif tour_ref not in tour_by_id:
            out["calendar_dangling_tour"].append(cal["id"])
        elif not tour_paired(cal, tour_by_id[tour_ref]):
            out["calendar_tour_one_sided"].append(cal["id"])
        else:
            tour = tour_by_id[tour_ref]
            available = tour.get("available") if isinstance(tour.get("available"), dict) else {}
            if to_utc_iso(cal.get("event_start")) != to_utc_iso(available.get("startDate")):
                out["divergent_start"].append(cal["id"])
            if cal.get("user_group") != tour.get("user_group"):
                out["divergent_workspace"].append(cal["id"])
            if event_type(cal.get("category")) != event_type(tour.get("event_type")):
                out["divergent_type"].append(cal["id"])
        if match_ref and match_ref not in match_by_id:
            out["calendar_dangling_match"].append(cal["id"])
        elif match_ref and not match_paired(cal, match_by_id[match_ref]):
            out["calendar_match_one_sided"].append(cal["id"])
    return {key: sorted(ids) for key, ids in out.items()}


def derive_all(calendars: Iterable[dict], tours: Iterable[dict], matches: Iterable[dict], now: str) -> list[dict]:
    """Every event the sources imply (backfill and reconcile)."""
    return [build_event(group, now) for group in group_all(calendars, tours, matches)]


def same_environment(*table_names: str | None) -> bool:
    """All tables belong to the same stack: either every name is dev (`-dev-`) or none is."""
    flags = {"-dev-" in (name or "") for name in table_names}
    return len(flags) <= 1
```

- [ ] **Step 4: Run to verify it passes.** Same command. Expected: 23 passed.

- [ ] **Step 5: Commit**

```bash
git add api/core/events.py api/tests/test_events_core.py
git commit -m "feat(api): pure Event core (identity, pairing, build, regroup, drift, link anomalies)"
```

### Task 3: `EventRepo` and `EventSources`

**Files:**
- Create: `api/repositories/event_repo_ddb.py`
- Test: `api/tests/finance/test_event_repo.py`

**Interfaces:**
- Consumes: `ddb_session.event_table/calendar_table/tour_table/club_match_table`, `ddb_transactions.query_all`, `core.events.OPTIONAL_FIELDS`, the `finance_db` fixture (Task 1).
- Produces: `EventRepo()` with `get(event_id, account_id)`, `upsert(item)`, `create_if_absent(item) -> bool`, `delete(event_id, account_id)`, `list_by_account(account_id)`, `list_by_account_window(account_id, since_iso, until_iso)`; `EventSources()` with `get(kind, item_id, account_id)` (strongly consistent, tenant-checked).

- [ ] **Step 1: Write the failing tests**

```python
# api/tests/finance/test_event_repo.py
import pytest

from core.events import Sources, build_event
from repositories.ddb_session import calendar_table, tour_table
from repositories.event_repo_ddb import EventRepo, EventSources

NOW = "2026-11-24T10:00:00+00:00"
LATER = "2026-11-24T11:00:00+00:00"


def match_event(event_id="t1", account_id="acc1", start="2026-11-20T15:00:00+00:00", **extra):
    item = {"id": event_id, "account_id": account_id, "origin": "calendar", "type": "match", "all_day": False,
            "title": "vs Rojos", "start_at": start, "opponent": "Rojos", "competition_id": "ct1", "synced_at": NOW}
    item.update(extra)
    return item


@pytest.fixture
def repo(finance_db):
    return EventRepo()


def test_upsert_creates_then_replaces_and_removes_dropped_optional_fields(repo):
    repo.upsert(match_event())
    unlinked = match_event(synced_at=LATER, title="Partido")
    del unlinked["opponent"], unlinked["competition_id"]
    repo.upsert(unlinked)
    stored = repo.get("t1", "acc1")
    assert stored["title"] == "Partido" and "opponent" not in stored and "competition_id" not in stored
    assert stored["created_at"] == NOW and stored["synced_at"] == LATER


def test_upsert_keeps_attributes_the_mirror_does_not_own(repo, finance_db):
    repo.upsert(match_event())
    finance_db.Table("test-Event").update_item(Key={"id": "t1"}, UpdateExpression="SET archived = :t",
                                               ExpressionAttributeValues={":t": True})
    repo.upsert(match_event(title="Otro"))
    assert repo.get("t1", "acc1")["archived"] is True


def test_upsert_cannot_take_over_another_accounts_row(repo):
    repo.upsert(match_event(account_id="acc1"))
    with pytest.raises(Exception):
        repo.upsert(match_event(account_id="other", title="hijack"))
    assert repo.get("t1", "acc1")["title"] == "vs Rojos"
    assert repo.get("t1", "other") is None


def test_create_if_absent_never_overwrites(repo):
    assert repo.create_if_absent(match_event(title="A")) is True
    assert repo.create_if_absent(match_event(title="B")) is False
    assert repo.get("t1", "acc1")["title"] == "A"


def test_delete_is_idempotent_and_tenant_scoped(repo):
    repo.upsert(match_event())
    repo.delete("t1", "other")
    assert repo.get("t1", "acc1") is not None
    repo.delete("t1", "acc1")
    repo.delete("t1", "acc1")
    assert repo.get("t1", "acc1") is None


def test_lists_by_account_and_by_window(repo):
    repo.upsert(match_event("t1", start="2026-11-01T15:00:00+00:00"))
    repo.upsert(match_event("t2", start="2026-11-20T15:00:00+00:00"))
    no_start = match_event("cm_m1")
    del no_start["start_at"]
    repo.upsert(no_start)
    repo.upsert(match_event("t9", account_id="other"))
    assert sorted(e["id"] for e in repo.list_by_account("acc1")) == ["cm_m1", "t1", "t2"]
    window = repo.list_by_account_window("acc1", "2026-11-10T00:00:00+00:00", "2026-11-24T00:00:00+00:00")
    assert [e["id"] for e in window] == ["t2"]


def test_a_built_event_round_trips(repo):
    item = build_event(Sources(tour={"id": "t5", "account_id": "acc1", "event_type": "training",
                                     "available": {"startDate": 1764000000000}}), NOW)
    repo.upsert(item)
    stored = repo.get("t5", "acc1")
    assert stored["type"] == "training" and stored["start_at"] == "2025-11-24T16:00:00+00:00"


def test_sources_read_fresh_and_tenant_checked(finance_db):
    calendar_table().put_item(Item={"id": "c1", "account_id": "acc1", "tour_id": "t1"})
    tour_table().put_item(Item={"id": "t1", "account_id": "acc2"})
    sources = EventSources()
    assert sources.get("calendar", "c1", "acc1")["tour_id"] == "t1"
    assert sources.get("tour", "t1", "acc1") is None
    assert sources.get("match", "nope", "acc1") is None
```

- [ ] **Step 2: Run to verify it fails** (`ModuleNotFoundError: repositories.event_repo_ddb`): `/Users/juan.arevalo/repos/sportsmanage/api/.venv/bin/python -m pytest tests/finance/test_event_repo.py -q`

- [ ] **Step 3: Implement**

```python
# api/repositories/event_repo_ddb.py
"""DynamoDB access for Event (the unified read model of Calendar, Tour and ClubMatch) and fresh reads of its sources.

No business rules here: what an event contains is decided in core/events.py."""
from typing import Any

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from core.events import OPTIONAL_FIELDS
from .ddb_session import calendar_table, club_match_table, event_table, tour_table
from .ddb_transactions import query_all


class EventRepo:
    def __init__(self):
        self._table = event_table()

    def get(self, event_id: str, account_id: str) -> dict[str, Any] | None:
        item = self._table.get_item(Key={"id": event_id}).get("Item")
        return item if item and item.get("account_id") == account_id else None

    def upsert(self, item: dict[str, Any]) -> None:
        """Make the stored event equal to `item`: set its fields, remove the optional fields it no longer has, keep
        `created_at` (set once) and any attribute the mirror does not own. Refuses another account's row."""
        fields = {k: v for k, v in item.items() if k != "id"}
        names = {f"#f{i}": key for i, key in enumerate(fields)}
        values = {f":v{i}": value for i, value in enumerate(fields.values())}
        sets = [f"#f{i} = :v{i}" for i in range(len(fields))]
        names["#ca"] = "created_at"
        values[":ca"] = item.get("synced_at") or ""
        sets.append("#ca = if_not_exists(#ca, :ca)")
        expression = "SET " + ", ".join(sets)
        removes = [f for f in OPTIONAL_FIELDS if f not in fields]
        if removes:
            names.update({f"#r{i}": key for i, key in enumerate(removes)})
            expression += " REMOVE " + ", ".join(f"#r{i}" for i in range(len(removes)))
        names["#acc"] = "account_id"
        values[":acc"] = item["account_id"]
        self._table.update_item(
            Key={"id": item["id"]},
            UpdateExpression=expression,
            ConditionExpression="attribute_not_exists(#acc) OR #acc = :acc",
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
        )

    def create_if_absent(self, item: dict[str, Any]) -> bool:
        """Create-only write (the backfill): True when created, False when the row already existed."""
        try:
            self._table.put_item(Item={**item, "created_at": item.get("synced_at") or ""},
                                 ConditionExpression="attribute_not_exists(id)")
            return True
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return False
            raise

    def delete(self, event_id: str, account_id: str) -> None:
        """Delete one event; a missing row or another account's row is a no-op."""
        try:
            self._table.delete_item(
                Key={"id": event_id},
                ConditionExpression="attribute_not_exists(account_id) OR account_id = :acc",
                ExpressionAttributeValues={":acc": account_id},
            )
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise

    def list_by_account(self, account_id: str) -> list[dict[str, Any]]:
        return query_all(
            self._table, IndexName="account_id_index", KeyConditionExpression=Key("account_id").eq(account_id),
        )

    def list_by_account_window(self, account_id: str, since: str, until: str) -> list[dict[str, Any]]:
        """Events whose `start_at` (ISO UTC) is in [since, until]. Events without a start are not indexed."""
        return query_all(
            self._table, IndexName="account_start_index",
            KeyConditionExpression=Key("account_id").eq(account_id) & Key("start_at").between(since, until),
        )


class EventSources:
    """Strongly consistent, tenant-checked reads of the three source tables: `get(kind, id, account_id)`."""

    def __init__(self):
        self._tables = {"calendar": calendar_table(), "tour": tour_table(), "match": club_match_table()}

    def get(self, kind: str, item_id: str, account_id: str) -> dict[str, Any] | None:
        item = self._tables[kind].get_item(Key={"id": item_id}, ConsistentRead=True).get("Item")
        return item if item and item.get("account_id") == account_id else None
```

- [ ] **Step 4: Run to verify it passes.** Expected: 8 passed.

- [ ] **Step 5: Commit**

```bash
git add api/repositories/event_repo_ddb.py api/tests/finance/test_event_repo.py
git commit -m "feat(api): EventRepo (full-replace upsert, create-only, tenant-scoped) and fresh source reads"
```

### Task 4: The mirror (`EventSync`), the service hooks and DI

**Files:**
- Create: `api/services/event_sync.py`
- Modify: `api/services/tour_service.py`, `api/services/calendar_service.py`, `api/services/club_tournament_service.py`, `api/di.py`
- Test: `api/tests/test_event_sync.py`, `api/tests/test_event_hooks.py`

**Interfaces:**
- Consumes: `core.events` (Task 2), `EventRepo`/`EventSources` (Task 3), `utils.slack_alerts.alert_with_stack`.
- Produces: `EventSync(repo, sources, *, alert, clock)` with `refresh(account_id, *, calendar_ids=(), tour_ids=(), match_ids=()) -> None` (never raises; ignores empty ids); `TourService(..., participation_sync=None, event_sync=None)`; `CalendarService(..., account_svc=None, event_sync=None)`; `ClubTournamentService(..., calendar_repo, event_sync=None)`; `di.get_event_sync() -> EventSync | None` (None when `EVENT_TABLE_NAME` is unset or the build fails). `CalendarService._link_match` and `_sync_club_link` now return the calendar event id the match was linked to before (or None), so the refresh also rebuilds that event.

- [ ] **Step 1: Write the failing mirror tests**

```python
# api/tests/test_event_sync.py
from services.event_sync import EventSync

NOW = "2026-11-24T10:00:00+00:00"


class FakeSources:
    def __init__(self, calendars=(), tours=(), matches=()):
        self.items = {("calendar", c["id"]): c for c in calendars}
        self.items.update({("tour", t["id"]): t for t in tours})
        self.items.update({("match", m["id"]): m for m in matches})
        self.reads = []

    def get(self, kind, item_id, account_id):
        self.reads.append((kind, item_id))
        item = self.items.get((kind, item_id))
        return item if item and item["account_id"] == account_id else None


class RecordingRepo:
    def __init__(self, fail=False):
        self.upserts, self.deletes, self.fail = [], [], fail

    def upsert(self, item):
        if self.fail:
            raise RuntimeError("dynamo is down")
        self.upserts.append(item)

    def delete(self, event_id, account_id):
        self.deletes.append((event_id, account_id))


def cal(**over):
    return {"id": "c1", "account_id": "acc1", "title": "vs Rojos", "category": "match", "event_start": 1764000000000,
            "user_group": "ws1", "tour_id": "t1", **over}


def tour(**over):
    return {"id": "t1", "account_id": "acc1", "event_type": "match", "calendar_event_id": "c1",
            "scores": {"home": 1, "away": 0}, **over}


def match(**over):
    return {"id": "m1", "account_id": "acc1", "workspace_id": "ws1", "tournament_id": "ct1", "date": "2025-11-24",
            "rival": "Rojos", "calendar_event_id": None, **over}


def make(sources, repo=None, alerts=None):
    repo = repo or RecordingRepo()
    alerts = alerts if alerts is not None else []
    return EventSync(repo, sources, alert=lambda **kw: alerts.append(kw), clock=lambda: NOW), repo, alerts


def test_a_calendar_change_rebuilds_its_tour_backed_event_and_drops_the_calendar_only_id():
    sync, repo, _ = make(FakeSources([cal()], [tour()]))
    sync.refresh("acc1", calendar_ids=["c1"], tour_ids=["t1"])
    assert [e["id"] for e in repo.upserts] == ["t1"]
    assert repo.upserts[0]["scores"] == {"home": 1, "away": 0} and repo.upserts[0]["calendar_event_id"] == "c1"
    assert repo.deletes == [("cal_c1", "acc1")]


def test_linking_a_match_merges_it_and_deletes_the_match_only_event():
    linked = FakeSources([cal(club_match_id="m1")], [tour()], [match(calendar_event_id="c1")])
    sync, repo, _ = make(linked)
    sync.refresh("acc1", calendar_ids=["c1"], match_ids=["m1"])
    assert [e["id"] for e in repo.upserts] == ["t1"]
    assert repo.upserts[0]["opponent"] == "Rojos" and repo.upserts[0]["competition_id"] == "ct1"
    assert ("cm_m1", "acc1") in repo.deletes and ("t1", "acc1") not in repo.deletes


def test_unlinking_a_match_gives_it_back_its_own_event():
    sync, repo, _ = make(FakeSources([cal(club_match_id=None)], [tour()], [match()]))
    sync.refresh("acc1", calendar_ids=["c1"], match_ids=["m1"])
    assert sorted(e["id"] for e in repo.upserts) == ["cm_m1", "t1"]
    assert "opponent" not in next(e for e in repo.upserts if e["id"] == "t1")


def test_deleting_the_calendar_keeps_the_tour_as_a_tour_only_event():
    sync, repo, _ = make(FakeSources([], [tour()]))
    sync.refresh("acc1", calendar_ids=["c1"], tour_ids=["t1"])
    assert [(e["id"], e["origin"]) for e in repo.upserts] == [("t1", "tour_only")]
    assert repo.deletes == [("cal_c1", "acc1")]


def test_deleting_the_tour_leaves_a_calendar_only_event():
    sync, repo, _ = make(FakeSources([cal()], []))
    sync.refresh("acc1", calendar_ids=["c1"], tour_ids=["t1"])
    assert [e["id"] for e in repo.upserts] == ["cal_c1"]
    assert repo.deletes == [("t1", "acc1")]


def test_deleting_everything_deletes_every_candidate_id():
    sync, repo, _ = make(FakeSources())
    sync.refresh("acc1", calendar_ids=["c1"], tour_ids=["t1"], match_ids=["m1"])
    assert repo.upserts == []
    assert sorted(repo.deletes) == [("cal_c1", "acc1"), ("cm_m1", "acc1"), ("t1", "acc1")]


def test_another_accounts_sources_are_invisible():
    sync, repo, _ = make(FakeSources([cal(account_id="acc2")], [tour(account_id="acc2")]))
    sync.refresh("acc1", calendar_ids=["c1"], tour_ids=["t1"])
    assert repo.upserts == []
    assert all(account == "acc1" for _, account in repo.deletes)


def test_nothing_to_do_without_ids_or_account():
    sources = FakeSources([cal()], [tour()])
    sync, repo, _ = make(sources)
    sync.refresh("acc1")
    sync.refresh("acc1", calendar_ids=[None, ""])
    sync.refresh("", calendar_ids=["c1"])
    assert repo.upserts == repo.deletes == [] and sources.reads == []


def test_a_failure_never_raises_and_alerts_once_per_call():
    sync, repo, alerts = make(FakeSources([cal()], [tour()]), RecordingRepo(fail=True))
    sync.refresh("acc1", calendar_ids=["c1"])  # must not raise
    assert len(alerts) == 1
    assert alerts[0]["title"] == "Event sync failed" and alerts[0]["level"] == "error"
    assert alerts[0]["detail_fields"]["calendar_ids"] == "c1" and alerts[0]["suppress_sec"] == 900


def test_a_failing_alert_never_raises_either():
    def broken(**kw):
        raise RuntimeError("slack is down")
    EventSync(RecordingRepo(fail=True), FakeSources([cal()], [tour()]), alert=broken,
              clock=lambda: NOW).refresh("acc1", calendar_ids=["c1"])
```

- [ ] **Step 2: Run to verify it fails** (`ModuleNotFoundError: services.event_sync`).

- [ ] **Step 3: Implement the mirror**

```python
# api/services/event_sync.py
"""Best-effort mirror of Calendar, Tour and ClubMatch into Event (step 2 of the entity re-architecture).

The three source tables stay the source of truth. After a write, the service that made it calls `refresh` with the
ids of every source it touched (before and after the write). The refresh re-reads those sources FRESH (strongly
consistent), rebuilds each affected event from scratch and deletes the event ids that no longer exist, so it is
idempotent and never depends on what the caller saw. A failure never reaches the request: it logs, alerts Slack
(rate-limited) and `reconcile_events.py --repair` fixes the drift."""
import logging
import traceback
from datetime import datetime, timezone
from typing import Any, Callable, Iterable

from core.events import build_event, candidate_ids, event_id_for, resolve
from utils.slack_alerts import alert_with_stack

logger = logging.getLogger(__name__)

_ALERT_SUPPRESS_SEC = 900


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class EventSync:
    def __init__(self, repo, sources, *, alert: Callable[..., Any] = alert_with_stack,
                 clock: Callable[[], str] = _utc_now) -> None:
        self._repo = repo
        self._sources = sources
        self._alert = alert
        self._clock = clock

    def refresh(self, account_id: str, *, calendar_ids: Iterable[str | None] = (),
                tour_ids: Iterable[str | None] = (), match_ids: Iterable[str | None] = ()) -> None:
        """Rebuild the events of the touched sources. Never raises."""
        calendar_ids, tour_ids, match_ids = (sorted({i for i in ids if i}) for ids in (calendar_ids, tour_ids, match_ids))
        if not account_id or not (calendar_ids or tour_ids or match_ids):
            return
        try:
            self._apply(account_id, calendar_ids, tour_ids, match_ids)
        except Exception as exc:  # noqa: BLE001 - the mirror must never break the request
            logger.warning("event sync failed for account %s (calendar %s, tour %s, match %s)",
                           account_id, calendar_ids, tour_ids, match_ids, exc_info=True)
            self._safe_alert(account_id, calendar_ids, tour_ids, match_ids, exc)

    def _apply(self, account_id: str, calendar_ids: list[str], tour_ids: list[str], match_ids: list[str]) -> None:
        def get(kind: str, item_id: str):
            return self._sources.get(kind, item_id, account_id)

        groups = {}
        for key, ids in (("calendar_id", calendar_ids), ("tour_id", tour_ids), ("match_id", match_ids)):
            for item_id in ids:
                sources = resolve(get, **{key: item_id})
                event_id = event_id_for(sources)
                if event_id:
                    groups[event_id] = sources
        now = self._clock()
        for sources in groups.values():
            self._repo.upsert(build_event(sources, now))
        stale = candidate_ids(calendar_ids=calendar_ids, tour_ids=tour_ids, match_ids=match_ids) - groups.keys()
        for event_id in sorted(stale):
            self._repo.delete(event_id, account_id)

    def _safe_alert(self, account_id, calendar_ids, tour_ids, match_ids, exc: Exception) -> None:
        try:
            self._alert(
                title="Event sync failed",
                detail_fields={
                    "account_id": account_id,
                    "calendar_ids": ",".join(calendar_ids),
                    "tour_ids": ",".join(tour_ids),
                    "match_ids": ",".join(match_ids),
                    "error": f"{type(exc).__name__}: {exc}",
                },
                stack=traceback.format_exc(),
                level="error",
                suppress_sec=_ALERT_SUPPRESS_SEC,
            )
        except Exception:  # noqa: BLE001
            logger.warning("event sync Slack alert failed", exc_info=True)
```

- [ ] **Step 4: Run** `tests/test_event_sync.py`. Expected: 10 passed.

- [ ] **Step 5: Write the failing hook tests** (they import the tour fakes from `tests/test_tour_participation_hooks.py`; do not copy them):

```python
# api/tests/test_event_hooks.py
"""Every Calendar, Tour and ClubMatch write that changes an event calls EventSync.refresh with the touched ids,
and a failing or missing mirror never changes what the request does."""
import copy
from unittest.mock import MagicMock

from api.schemas.calendar import ParticipationRequest, PutCalendarEvent
from api.schemas.club_tournaments import MatchIn
from api.schemas.tours import PatchProperty, PutTour
from services.calendar_service import CalendarService
from services.club_tournament_service import ClubTournamentService
from services.tour_service import TourService
from tests.test_tour_participation_hooks import FakeTourRepo, S3Stub, booker, tour

ACC = "acc1"


class RecordingEventSync:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def refresh(self, account_id, *, calendar_ids=(), tour_ids=(), match_ids=()):
        self.calls.append({"account_id": account_id, "calendar_ids": sorted(i for i in calendar_ids if i),
                           "tour_ids": sorted(i for i in tour_ids if i), "match_ids": sorted(i for i in match_ids if i)})
        if self.fail:
            raise RuntimeError("mirror exploded")


class FakeCalendarRepo:
    def __init__(self, items=()):
        self.items = {i["id"]: copy.deepcopy(i) for i in items}

    def get(self, event_id, account_id):
        item = self.items.get(event_id)
        return copy.deepcopy(item) if item and item["account_id"] == account_id else None

    def put(self, item):
        self.items[item["id"]] = copy.deepcopy(item)

    def update(self, event_id, account_id, updates):
        self.items[event_id].update(copy.deepcopy(updates))

    def delete(self, event_id, account_id):
        self.items.pop(event_id, None)


class FakeMatchRepo(FakeCalendarRepo):
    def list_by_tournament(self, tournament_id, account_id):
        return [copy.deepcopy(m) for m in self.items.values() if m["tournament_id"] == tournament_id]


class Users:
    def list_users(self, account_id, group=None, include_disabled=False):
        return []


class Notifier:
    def calendar_event_created(self, **kwargs):
        pass


def calendar_service(events=(), matches=(), tours=(), sync=None):
    sync = sync or RecordingEventSync()
    tour_svc = TourService(FakeTourRepo(list(tours)), S3Stub(), notifier=None, event_sync=sync)
    svc = CalendarService(FakeCalendarRepo(events), None, Notifier(), tour_svc, Users(),
                          club_match_repo=FakeMatchRepo(matches), event_sync=sync)
    return svc, sync


def put_event(**over):
    base = dict(id="ignored", description=None, start=1764000000000, end=1764007200000, title="vs Rojos",
                category="match", group="ws1")
    base.update(over)
    return PutCalendarEvent(**base)


# ── TourService ──────────────────────────────────────────────────────

def make_tours(items=(), sync=None):
    sync = sync if sync is not None else RecordingEventSync()
    return TourService(FakeTourRepo(list(items)), S3Stub(), notifier=None, event_sync=sync), sync


def test_tour_create_update_and_delete_refresh_the_tour_and_its_calendar_event():
    svc, sync = make_tours([tour(calendar_event_id="c1")])
    svc.create(PutTour(id="tour_9", name="Nuevo", images=[], calendarEventId="c9"), ACC)
    svc.update("tour_1", ACC, PutTour(name="Otro"))
    svc.update_attributes("tour_1", ACC, scores={"home": 2, "away": 0})
    svc.delete("tour_1", ACC)
    assert sync.calls == [
        {"account_id": ACC, "calendar_ids": ["c9"], "tour_ids": ["tour_9"], "match_ids": []},
        {"account_id": ACC, "calendar_ids": ["c1", "c1"], "tour_ids": ["tour_1", "tour_1"], "match_ids": []},
        {"account_id": ACC, "calendar_ids": ["c1", "c1"], "tour_ids": ["tour_1", "tour_1"], "match_ids": []},
        {"account_id": ACC, "calendar_ids": ["c1"], "tour_ids": ["tour_1"], "match_ids": []},
    ]


def test_bookers_and_images_writes_do_not_refresh_the_event():
    svc, sync = make_tours([tour({"u1": booker()})])
    svc.update_booker_property("tour_1", ACC, "u1", PatchProperty(name="goals", value="1"))
    svc.update_attributes("tour_1", ACC, bookers={})
    svc.add_images("tour_1", ACC, [])
    assert sync.calls == []


def test_a_failing_event_mirror_never_changes_tour_results():
    svc, _ = make_tours([tour(), tour(id="tour_2")], sync=RecordingEventSync(fail=True))
    assert svc.update_attributes("tour_1", ACC, name="Otro")["name"] == "Otro"
    assert svc.create(PutTour(id="tour_9", name="N", images=[]), ACC)["id"] == "tour_9"
    assert svc.delete("tour_2", ACC) is None


def test_without_an_event_mirror_delete_behaves_as_before():
    repo = FakeTourRepo([tour()])
    TourService(repo, S3Stub(), notifier=None).delete("tour_1", ACC)
    assert repo.items == {}


# ── CalendarService ──────────────────────────────────────────────────

def test_calendar_create_refreshes_the_new_event_its_tour_and_the_linked_match():
    match = {"id": "m1", "account_id": ACC, "workspace_id": "ws1", "tournament_id": "ct1", "calendar_event_id": "old"}
    old = {"id": "old", "account_id": ACC, "club_match_id": "m1", "user_group": "ws1"}
    svc, sync = calendar_service(events=[old], matches=[match])
    created = svc.create(put_event(clubMatchId="m1"), ACC)
    last = sync.calls[-1]
    assert last["calendar_ids"] == sorted([created["id"], "old"])
    assert last["tour_ids"] == [created["tourId"]] and last["match_ids"] == ["m1"]


def test_calendar_create_refreshes_even_when_a_later_step_fails():
    svc, sync = calendar_service()
    svc.notifier = MagicMock()
    svc.notifier.calendar_event_created.side_effect = RuntimeError("courier down")
    try:
        svc.create(put_event(), ACC)
    except RuntimeError:
        pass
    assert len(sync.calls) == 1 and len(sync.calls[0]["calendar_ids"]) == 1


def test_calendar_update_refreshes_old_and_new_match_links():
    event = {"id": "c1", "account_id": ACC, "user_group": "ws1", "tour_id": "t1", "club_match_id": "m1",
             "title": "A", "event_start": 1, "event_end": 2, "category": "match"}
    m1 = {"id": "m1", "account_id": ACC, "workspace_id": "ws1", "tournament_id": "ct1", "calendar_event_id": "c1"}
    m2 = {"id": "m2", "account_id": ACC, "workspace_id": "ws1", "tournament_id": "ct1", "calendar_event_id": "c7"}
    c7 = {"id": "c7", "account_id": ACC, "club_match_id": "m2", "user_group": "ws1"}
    svc, sync = calendar_service(events=[event, c7], matches=[m1, m2])
    svc.update("c1", ACC, put_event(id="c1", title="B", clubMatchId="m2"))
    assert sync.calls[-1] == {"account_id": ACC, "calendar_ids": ["c1", "c7"], "tour_ids": ["t1"],
                              "match_ids": ["m1", "m2"]}


def test_calendar_delete_refreshes_its_tour_and_match():
    event = {"id": "c1", "account_id": ACC, "user_group": "ws1", "tour_id": "t1", "club_match_id": "m1"}
    m1 = {"id": "m1", "account_id": ACC, "workspace_id": "ws1", "tournament_id": "ct1", "calendar_event_id": "c1"}
    svc, sync = calendar_service(events=[event], matches=[m1])
    svc.delete("c1", ACC)
    assert sync.calls == [{"account_id": ACC, "calendar_ids": ["c1"], "tour_ids": ["t1"], "match_ids": ["m1"]}]


def test_participate_does_not_refresh_the_event():
    event = {"id": "c1", "account_id": ACC, "participants": {}, "tour_id": "tour_1"}
    svc, sync = calendar_service(events=[event], tours=[tour()])
    svc.participate("c1", ACC, {"sub": "u1", "name": "Ana"}, ParticipationRequest(value=True))
    assert sync.calls == []


# ── ClubTournamentService ────────────────────────────────────────────

def club_service(matches=(), sync=None):
    sync = sync or RecordingEventSync()
    tournaments = MagicMock()
    tournaments.get.return_value = {"id": "ct1", "account_id": ACC, "workspace_id": "ws1"}
    roster = MagicMock()
    roster.list_by_tournament.return_value = []
    match_repo = FakeMatchRepo(matches)
    svc = ClubTournamentService(tournaments, roster, match_repo, FakeCalendarRepo(), event_sync=sync)
    return svc, sync, match_repo


def test_match_create_update_delete_refresh_the_match_and_its_calendar_event():
    m = {"id": "m1", "account_id": ACC, "workspace_id": "ws1", "tournament_id": "ct1", "calendar_event_id": "c1"}
    svc, sync, _ = club_service([m])
    created = svc.create_match("ct1", "ws1", ACC, MatchIn(date="2026-01-10", rival="Azules"))
    svc.update_match("ct1", "m1", "ws1", ACC, MatchIn(date="2026-01-11", rival="Rojos"))
    svc.delete_match("ct1", "m1", "ws1", ACC)
    assert sync.calls == [
        {"account_id": ACC, "calendar_ids": [], "tour_ids": [], "match_ids": [created["id"]]},
        {"account_id": ACC, "calendar_ids": [], "tour_ids": [], "match_ids": ["m1"]},
        {"account_id": ACC, "calendar_ids": ["c1"], "tour_ids": [], "match_ids": ["m1"]},
    ]


def test_tournament_delete_refreshes_every_match_once():
    ms = [{"id": f"m{i}", "account_id": ACC, "workspace_id": "ws1", "tournament_id": "ct1",
           "calendar_event_id": None} for i in (1, 2)]
    svc, sync, _ = club_service(ms)
    svc.delete_tournament("ct1", "ws1", ACC)
    assert sync.calls == [{"account_id": ACC, "calendar_ids": [], "tour_ids": [], "match_ids": ["m1", "m2"]}]


def test_a_failing_event_mirror_never_blocks_match_writes():
    svc, _, repo = club_service(sync=RecordingEventSync(fail=True))
    created = svc.create_match("ct1", "ws1", ACC, MatchIn(date="2026-01-10", rival="Azules"))
    assert created["id"] in repo.items
```

- [ ] **Step 6: Run to verify they fail** (`TypeError: ... unexpected keyword argument 'event_sync'`).

- [ ] **Step 7: Hook `TourService`.** Read `api/services/tour_service.py` first; apply exactly:

```diff
--- a/api/services/tour_service.py
+++ b/api/services/tour_service.py
@@ -14,11 +14,16 @@
 
 logger = logging.getLogger(__name__)
 
+# Stored tour attributes that do not feed the Event read model: a write that touches only these refreshes nothing.
+_NOT_EVENT_FIELDS = {"bookers", "images"}
+
 
 class TourService:
-    def __init__(self, repo: TourRepo, s3: S3Adapter, notifier: Notifications, participation_sync=None):
+    def __init__(self, repo: TourRepo, s3: S3Adapter, notifier: Notifications, participation_sync=None,
+                 event_sync=None):
         self.repo = repo
         self._participation_sync = participation_sync
+        self._event_sync = event_sync
         self.notifier = notifier
         self.s3 = s3
         self._excluded_fields = ["id"]
@@ -43,6 +48,7 @@
         new_tour = self._get_new_tour(item, account_id)
         self.repo.put(new_tour)
         self._mirror(None, copy.deepcopy(new_tour))
+        self._refresh_event(account_id, new_tour)
         return self._map_tour(new_tour)
 
     def update(self, tour_id: str, account_id: str, item: PutTour) -> dict[str, Any] | None:
@@ -58,6 +64,8 @@
             raise ValueError(f"Tour {tour_id} not found after update.")
         # `updated` is the strongly consistent post-write state; the re-read may still be the pre-write item.
         self._mirror(existing, copy.deepcopy(updated or new_item))
+        if set(updates) - _NOT_EVENT_FIELDS:
+            self._refresh_event(account_id, existing, updated or new_item)
         return self._map_tour(new_item)
 
     def update_attributes(self, tour_id: str, account_id: str, **attrs) -> dict[str, Any] | None:
@@ -79,16 +87,19 @@
             raise ValueError(f"Tour {tour_id} not found after update.")
         # `updated` is the strongly consistent post-write state; the re-read may still be the pre-write item.
         self._mirror(existing, copy.deepcopy(updated or new_item))
+        if set(updates) - _NOT_EVENT_FIELDS:
+            self._refresh_event(account_id, existing, updated or new_item)
         return self._map_tour(new_item)
 
     def delete(self, tour_id: str, account_id: str) -> None:
-        if self._participation_sync is None:
+        if self._participation_sync is None and self._event_sync is None:
             self.repo.delete(tour_id, account_id)
             return
         existing = self.repo.get(tour_id, account_id)
         self.repo.delete(tour_id, account_id)
         if existing:
             self._mirror(existing, None)
+            self._refresh_event(account_id, existing)
 
     def generate_put_presigned_urls(self, tour_id: str, account_id: str, files: list[FileSpec]) -> dict[str, dict[str, str]]:
         # TODO failing with multiple files in different calls - check why
@@ -165,6 +176,18 @@
             self._participation_sync.sync(before, after)
         except Exception:  # noqa: BLE001 - the mirror must never break the request
             logger.warning("participation mirror failed", exc_info=True)
+
+    def _refresh_event(self, account_id: str, *tours: dict[str, Any] | None) -> None:
+        """Rebuild the Event of these STORED-form tours and of the calendar events they point at. Best-effort:
+        whatever happens here never reaches the request."""
+        if self._event_sync is None:
+            return
+        tours = [t for t in tours if t]
+        try:
+            self._event_sync.refresh(account_id, tour_ids=[t.get("id") for t in tours],
+                                     calendar_ids=[t.get("calendar_event_id") for t in tours])
+        except Exception:  # noqa: BLE001 - the mirror must never break the request
+            logger.warning("event mirror failed", exc_info=True)
 
     def _get_new_tour(self, item: PutTour, account_id: str) -> dict[str, Any]:
         return {
```

- [ ] **Step 8: Hook `CalendarService`.** Read `api/services/calendar_service.py` first; apply exactly (note the `try/finally` in `create`, and the two private helpers that now return the previously linked event id):

```diff
--- a/api/services/calendar_service.py
+++ b/api/services/calendar_service.py
@@ -29,8 +29,9 @@
 
 
 class CalendarService:
-    def __init__(self, repo: CalendarRepo, s3: S3Adapter, notifier: Notifications, tour_svc: TourService, user_svc: UserService, club_match_repo: ClubMatchRepo | None = None, account_svc: AccountService | None = None):
+    def __init__(self, repo: CalendarRepo, s3: S3Adapter, notifier: Notifications, tour_svc: TourService, user_svc: UserService, club_match_repo: ClubMatchRepo | None = None, account_svc: AccountService | None = None, event_sync=None):
         self.repo = repo
+        self.event_sync = event_sync
         self.club_match_repo = club_match_repo
         self.account_svc = account_svc
         self.notifier = notifier
@@ -60,17 +61,23 @@
         club_match = self._get_linkable_match(calendar_item.clubMatchId, calendar_item.group, account_id)
         new_calendar_event = self._get_new_calendar_event(calendar_item, account_id)
         self.repo.put(new_calendar_event)
-        if club_match:
-            self._link_match(club_match, new_calendar_event["id"], account_id)
-            self._sync_match_from_event(club_match, calendar_item, account_id)
-
-        users = self.user_svc.list_users(account_id, group=calendar_item.group, include_disabled=False)
-        user_emails = [user["email"] for user in users]
-        self.notifier.calendar_event_created(user_emails=user_emails, calendar_event=calendar_item)
-        
-        put_tour.calendarEventId = new_calendar_event["id"]
-        self.tour_svc.create(put_tour, account_id)
-        
+        previous_event_id = None
+        try:
+            if club_match:
+                previous_event_id = self._link_match(club_match, new_calendar_event["id"], account_id)
+                self._sync_match_from_event(club_match, calendar_item, account_id)
+
+            users = self.user_svc.list_users(account_id, group=calendar_item.group, include_disabled=False)
+            user_emails = [user["email"] for user in users]
+            self.notifier.calendar_event_created(user_emails=user_emails, calendar_event=calendar_item)
+
+            put_tour.calendarEventId = new_calendar_event["id"]
+            self.tour_svc.create(put_tour, account_id)
+        finally:
+            # Also when a step above failed: the Event then reflects what was really written.
+            self._refresh_event(account_id, calendar_ids=[new_calendar_event["id"], previous_event_id],
+                                tour_ids=[put_tour.id], match_ids=[(club_match or {}).get("id")])
+
         return self._map_calendar_event(new_calendar_event)
 
     def update(self, calendar_event_id: str, account_id: str, item: PutCalendarEvent) -> dict[str, Any] | None:
@@ -78,9 +85,10 @@
         if not existing:
             return None
         updates = self._get_needed_updates(item)
+        previous_event_id = None
         # clubMatchId: "" unlinks, an id links, None leaves the link as is.
         if item.clubMatchId is not None:
-            self._sync_club_link(existing, calendar_event_id, item, account_id, updates)
+            previous_event_id = self._sync_club_link(existing, calendar_event_id, item, account_id, updates)
         if not updates:
             return self._map_calendar_event(existing)
         self.repo.update(calendar_event_id, account_id, updates)
@@ -99,6 +107,9 @@
             if match:
                 self._sync_match_from_event(match, item, account_id)
 
+        self._refresh_event(account_id, calendar_ids=[calendar_event_id, previous_event_id],
+                            tour_ids=[new_item.get("tour_id")],
+                            match_ids=[existing.get("club_match_id"), linked_match_id])
         return self._map_calendar_event(new_item)
     
     def delete(self, calendar_event_id: str, account_id: str) -> None:
@@ -108,6 +119,9 @@
         if match and match.get("calendar_event_id") == calendar_event_id:
             self.club_match_repo.update(match["id"], account_id, {"calendar_event_id": None})
         self.repo.delete(calendar_event_id, account_id)
+        # The tour (and its results) stays, as before: its Event becomes a tour-only event.
+        self._refresh_event(account_id, calendar_ids=[calendar_event_id],
+                            tour_ids=[(existing or {}).get("tour_id")], match_ids=[match_id])
 
 
     def participate(self, calendar_event_id: str, account_id: str, user, participate_data: ParticipationRequest) -> dict[str, Any] | None:
@@ -241,10 +255,13 @@
             },
         )
 
-    def _link_match(self, match: dict[str, Any], event_id: str, account_id: str) -> None:
-        if match.get("calendar_event_id") and match["calendar_event_id"] != event_id:
-            self._clear_event_link(match["calendar_event_id"], match["id"], account_id)
+    def _link_match(self, match: dict[str, Any], event_id: str, account_id: str) -> str | None:
+        """Point the match at `event_id`; returns the event it was linked to before (now unlinked), if any."""
+        previous = match.get("calendar_event_id")
+        if previous and previous != event_id:
+            self._clear_event_link(previous, match["id"], account_id)
         self.club_match_repo.update(match["id"], account_id, {"calendar_event_id": event_id})
+        return previous if previous != event_id else None
 
     def _clear_event_link(self, event_id: str, match_id: str, account_id: str) -> None:
         """Unlink a (previous) event that still points at this match."""
@@ -254,12 +271,13 @@
 
     def _sync_club_link(
         self, existing: dict[str, Any], event_id: str, item: PutCalendarEvent, account_id: str, updates: dict[str, Any]
-    ) -> None:
-        """Apply an explicit clubMatchId on update ("" = unlink), adding the event-side change to `updates`."""
+    ) -> str | None:
+        """Apply an explicit clubMatchId on update ("" = unlink), adding the event-side change to `updates`.
+        Returns the other event the new match was linked to before, if any."""
         old_match_id = existing.get("club_match_id")
         new_match_id = item.clubMatchId or None
         if new_match_id == old_match_id:
-            return
+            return None
         # Validate the new match first so a bad id can't leave the old link half-cleared.
         new_match = self._get_linkable_match(new_match_id, existing.get("user_group") or item.group, account_id)
         if old_match_id:
@@ -268,8 +286,18 @@
                 self.club_match_repo.update(old_match_id, account_id, {"calendar_event_id": None})
         updates["club_match_id"] = new_match_id
         if new_match:
-            self._link_match(new_match, event_id, account_id)  # date/rival sync happens after the update
+            return self._link_match(new_match, event_id, account_id)  # date/rival sync happens after the update
+        return None
     
+    def _refresh_event(self, account_id: str, *, calendar_ids=(), tour_ids=(), match_ids=()) -> None:
+        """Rebuild the Events of the touched sources. Best-effort: never reaches the request."""
+        if self.event_sync is None:
+            return
+        try:
+            self.event_sync.refresh(account_id, calendar_ids=calendar_ids, tour_ids=tour_ids, match_ids=match_ids)
+        except Exception:  # noqa: BLE001 - the mirror must never break the request
+            logger.warning("event mirror failed", exc_info=True)
+
     def _map_attribute_key(self, key: str) -> str:
         if key in self._custom_mapping_keys:
             return self._custom_mapping_keys[key]
```

- [ ] **Step 9: Hook `ClubTournamentService`.** Lineup and roster writes do NOT refresh the event (lineups are step 3):

```diff
--- a/api/services/club_tournament_service.py
+++ b/api/services/club_tournament_service.py
@@ -1,3 +1,4 @@
+import logging
 from datetime import date, datetime, timezone
 from typing import Any
 from uuid import uuid4
@@ -15,6 +16,8 @@
 from repositories.club_match_repo_ddb import ClubMatchRepo
 from repositories.club_roster_repo_ddb import ClubRosterRepo
 from repositories.club_tournament_repo_ddb import ClubTournamentRepo
+
+logger = logging.getLogger(__name__)
 
 LINEUP_STATUSES = ("titular", "suplente", "")
 
@@ -108,11 +111,13 @@
         roster_repo: ClubRosterRepo,
         match_repo: ClubMatchRepo,
         calendar_repo: CalendarRepo,
+        event_sync=None,
     ):
         self.tournament_repo = tournament_repo
         self.roster_repo = roster_repo
         self.match_repo = match_repo
         self.calendar_repo = calendar_repo
+        self.event_sync = event_sync
 
     # ── Tournaments ──────────────────────────────────────────────────
 
@@ -155,9 +160,14 @@
         """Cascade: matches (clearing calendar links) and roster first, the tournament last so a retry still works."""
         if not self._tournament(tournament_id, workspace_id, account_id):
             return False
-        for match in self.match_repo.list_by_tournament(tournament_id, account_id):
-            self._unlink_calendar_event(match, account_id)
-            self.match_repo.delete(match["id"], account_id)
+        matches = self.match_repo.list_by_tournament(tournament_id, account_id)
+        try:
+            for match in matches:
+                self._unlink_calendar_event(match, account_id)
+                self.match_repo.delete(match["id"], account_id)
+        finally:
+            self._refresh_event(account_id, match_ids=[m["id"] for m in matches],
+                                calendar_ids=[m.get("calendar_event_id") for m in matches])
         for entry in self.roster_repo.list_by_tournament(tournament_id, account_id):
             self.roster_repo.delete(entry["id"], account_id)
         self.tournament_repo.delete(tournament_id, account_id)
@@ -270,6 +280,7 @@
             "updated_at": now,
         }
         self.match_repo.put(item)
+        self._refresh_event(account_id, match_ids=[item["id"]])
         return self._map_match(item)
 
     def update_match(
@@ -282,6 +293,7 @@
             account_id,
             {"date": validate_match_date(body.date), "rival": body.rival.strip(), "updated_at": _now()},
         )
+        self._refresh_event(account_id, match_ids=[match_id])
         return self._map_match(self.match_repo.get(match_id, account_id))
 
     def delete_match(self, tournament_id: str, match_id: str, workspace_id: str, account_id: str) -> bool:
@@ -290,6 +302,7 @@
             return False
         self._unlink_calendar_event(match, account_id)
         self.match_repo.delete(match_id, account_id)
+        self._refresh_event(account_id, match_ids=[match_id], calendar_ids=[match.get("calendar_event_id")])
         return True
 
     def save_lineup(
@@ -382,6 +395,15 @@
         if user_id:
             taken_user_ids.add(user_id)
         return self._map_roster(item)
+
+    def _refresh_event(self, account_id: str, *, match_ids=(), calendar_ids=()) -> None:
+        """Rebuild the Events of the touched matches and calendar events. Best-effort: never reaches the request."""
+        if self.event_sync is None:
+            return
+        try:
+            self.event_sync.refresh(account_id, match_ids=match_ids, calendar_ids=calendar_ids)
+        except Exception:  # noqa: BLE001 - the mirror must never break the request
+            logger.warning("event mirror failed", exc_info=True)
 
     def _unlink_calendar_event(self, match: dict[str, Any], account_id: str) -> None:
         """Clear the calendar event's pointer to this match so it doesn't dangle."""
```

- [ ] **Step 10: Wire DI** (`get_event_sync`, and `event_sync=` for the three services):

```diff
--- a/api/di.py
+++ b/api/di.py
@@ -171,7 +171,22 @@
         user_svc=user_svc,
         club_match_repo=ClubMatchRepo() if os.environ.get("CLUB_MATCH_TABLE_NAME") else None,
         account_svc=get_account_service(),
-    )
+        event_sync=get_event_sync(),
+    )
+
+
+def get_event_sync():
+    """The Event mirror, or None when the table is not configured (the API then behaves as before)."""
+    if not os.environ.get("EVENT_TABLE_NAME"):
+        return None
+    try:
+        from repositories.event_repo_ddb import EventRepo, EventSources
+        from services.event_sync import EventSync
+        return EventSync(EventRepo(), EventSources())
+    except Exception:  # noqa: BLE001 - the mirror must never break a request
+        logging.getLogger(__name__).warning("event mirror disabled: could not be built", exc_info=True)
+        return None
+
 
 def get_participation_sync():
     """The Participation mirror, or None when the table is not configured (the API then behaves as before)."""
@@ -227,7 +242,8 @@
 def get_tour_service() -> TourService:
     repo = TourRepo()
     s3 = S3Adapter()
-    return TourService(repo, s3, get_notification_orchestator(), participation_sync=get_participation_sync())
+    return TourService(repo, s3, get_notification_orchestator(), participation_sync=get_participation_sync(),
+                       event_sync=get_event_sync())
 
 def get_user_service() -> UserService:
     repo = UserRepo()
@@ -395,6 +411,7 @@
         ClubRosterRepo(),
         ClubMatchRepo(),
         calendar_repo=CalendarRepo(),
+        event_sync=get_event_sync(),
     )
```

- [ ] **Step 11: Run** `tests/test_event_sync.py tests/test_event_hooks.py tests/test_tour_participation_hooks.py tests/services/test_calendar_participate.py tests/services/test_club_tournament_service.py`, then the whole suite. Expected: all green (existing tests construct the services positionally without `event_sync`, which still works).

- [ ] **Step 12: Commit**

```bash
git add api/services/event_sync.py api/services/tour_service.py api/services/calendar_service.py api/services/club_tournament_service.py api/di.py api/tests/test_event_sync.py api/tests/test_event_hooks.py
git commit -m "feat(api): mirror Calendar, Tour and ClubMatch into Event (fresh-read refresh, best-effort, alerts)"
```

---

## Phase 2C: backfill and reconcile

### Task 5: `backfill_events.py` and `reconcile_events.py`

**Files:**
- Create: `api/migrations/backfill_events.py`, `api/migrations/reconcile_events.py`
- Test: `api/tests/finance/test_event_scripts.py` (moto; the scripts are imported with `load_dotenv` patched so a developer's real `api/.env` is never read)

**Interfaces:**
- `backfill_events.run(execute: bool) -> int`: prints the four table names, exits 2 on mixed environments, prints counts by origin; with `--execute` only `create_if_absent`.
- `reconcile_events.run(do_repair: bool) -> int`: fresh consistent scans, drift and link anomalies; `--repair` refreshes each drifted event through `EventSync` (fresh reads), then re-scans. Exit 0 clean, 1 drift/failure, 2 mixed environments. Never writes a source table.

- [ ] **Step 1: Write the failing tests**

```python
# api/tests/finance/test_event_scripts.py
"""backfill_events.py and reconcile_events.py against the moto tables (no AWS)."""
import importlib
from unittest import mock

import pytest

from repositories.ddb_session import calendar_table, club_match_table, event_table, tour_table

with mock.patch("dotenv.load_dotenv"):  # never read a developer's real api/.env
    backfill = importlib.import_module("migrations.backfill_events")
    reconcile = importlib.import_module("migrations.reconcile_events")


@pytest.fixture
def sources(finance_db):
    calendar_table().put_item(Item={"id": "c1", "account_id": "acc1", "title": "vs Rojos", "category": "match",
                                    "event_start": 1764000000000, "user_group": "ws1", "tour_id": "t1",
                                    "club_match_id": "m1"})
    tour_table().put_item(Item={"id": "t1", "account_id": "acc1", "event_type": "match", "calendar_event_id": "c1",
                                "scores": {"home": 2, "away": 1}})
    tour_table().put_item(Item={"id": "t2", "account_id": "acc1", "event_type": "training"})  # no calendar event
    club_match_table().put_item(Item={"id": "m1", "account_id": "acc1", "workspace_id": "ws1",
                                      "tournament_id": "ct1", "date": "2025-11-24", "calendar_event_id": "c1"})
    club_match_table().put_item(Item={"id": "m2", "account_id": "acc1", "workspace_id": "ws1",
                                      "tournament_id": "ct1", "date": "2025-12-01"})
    return finance_db


def stored_ids():
    return sorted(i["id"] for i in event_table().scan()["Items"])


def test_dry_run_writes_nothing(sources):
    assert backfill.run(execute=False) == 0
    assert stored_ids() == []


def test_backfill_then_reconcile_is_clean(sources):
    assert backfill.run(execute=True) == 0
    assert stored_ids() == ["cm_m2", "t1", "t2"]
    assert reconcile.run(do_repair=False) == 0


def test_backfill_is_create_only(sources):
    event_table().put_item(Item={"id": "t1", "account_id": "acc1", "title": "newer, from the live mirror"})
    backfill.run(execute=True)
    assert event_table().get_item(Key={"id": "t1"})["Item"]["title"] == "newer, from the live mirror"


def test_reconcile_reports_then_repairs_only_the_event_table(sources):
    backfill.run(execute=True)
    event_table().update_item(Key={"id": "t1"}, UpdateExpression="SET title = :t",
                              ExpressionAttributeValues={":t": "drifted"})
    event_table().put_item(Item={"id": "cm_m1", "account_id": "acc1", "type": "match"})  # stale match-only row
    event_table().delete_item(Key={"id": "t2"})
    before = {t: table().scan()["Items"] for t, table in (("cal", calendar_table), ("tour", tour_table),
                                                          ("match", club_match_table))}
    assert reconcile.run(do_repair=False) == 1
    assert reconcile.run(do_repair=True) == 0
    assert stored_ids() == ["cm_m2", "t1", "t2"]
    assert event_table().get_item(Key={"id": "t1"})["Item"]["title"] == "vs Rojos"
    after = {t: table().scan()["Items"] for t, table in (("cal", calendar_table), ("tour", tour_table),
                                                         ("match", club_match_table))}
    assert after == before


def test_scripts_refuse_mixed_environments(sources, monkeypatch):
    monkeypatch.setenv("EVENT_TABLE_NAME", "jmanage-dev-Event")
    assert backfill.run(execute=True) == 2
    assert reconcile.run(do_repair=True) == 2
```

- [ ] **Step 2: Run to verify they fail** (`ModuleNotFoundError: migrations.backfill_events`).

- [ ] **Step 3: Write the backfill**

```python
# api/migrations/backfill_events.py
#!/usr/bin/env python3
"""
Script: Backfill Event from Calendar, Tour and ClubMatch

Derives one Event per group of paired sources (core/events.py: tour-backed events keep the tour id, a calendar event
with no paired tour is "cal_<id>", a match with no paired calendar event is "cm_<id>") and creates the missing ones.
Create-only: an Event that already exists (written by the live mirror) is never overwritten; run
reconcile_events.py afterwards. Reads Calendar, Tour and ClubMatch; writes only Event.

Usage:
    python migrations/backfill_events.py            # dry run
    python migrations/backfill_events.py --execute  # apply
"""
import argparse
import os
import sys
from collections import Counter
from datetime import datetime, timezone

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.events import derive_all, same_environment  # noqa: E402
from repositories.ddb_session import calendar_table, club_match_table, event_table, tour_table  # noqa: E402
from repositories.event_repo_ddb import EventRepo  # noqa: E402


def scan_all(table, **scan_kwargs) -> list[dict]:
    """Every item of the table: a scan returns at most 1 MB per page, so follow LastEvaluatedKey."""
    items, start = [], None
    while True:
        kwargs = {**scan_kwargs, **({"ExclusiveStartKey": start} if start else {})}
        resp = table.scan(**kwargs)
        items.extend(resp.get("Items", []))
        start = resp.get("LastEvaluatedKey")
        if not start:
            return items


def run(execute: bool) -> int:
    tables = {"Calendar": calendar_table(), "Tour": tour_table(), "ClubMatch": club_match_table(),
              "Event": event_table()}
    for label, table in tables.items():
        print(f"{label} table: {table.name}")
    if not same_environment(*(t.name for t in tables.values())):
        print("ABORT: the tables do not all belong to the same environment. Check the environment variables.")
        return 2
    calendars = scan_all(tables["Calendar"], ConsistentRead=True)
    tours = scan_all(tables["Tour"], ConsistentRead=True)
    matches = scan_all(tables["ClubMatch"], ConsistentRead=True)
    events = derive_all(calendars, tours, matches, datetime.now(timezone.utc).isoformat())
    print(f"{len(calendars)} calendar events, {len(tours)} tours, {len(matches)} club matches -> {len(events)} events")
    print("by origin: " + ", ".join(f"{k} {v}" for k, v in sorted(Counter(e["origin"] for e in events).items())))
    if not execute:
        print("[DRY RUN] Nothing written. Run with --execute to apply.")
        return 0
    repo = EventRepo()
    created = sum(1 for event in events if repo.create_if_absent(event))
    print(f"created {created}, already existed {len(events) - created}")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill Event from Calendar, Tour and ClubMatch (create-only)")
    parser.add_argument("--execute", action="store_true", help="Apply the change (default: dry run)")
    sys.exit(run(parser.parse_args().execute))


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Write the reconcile**

```python
# api/migrations/reconcile_events.py
#!/usr/bin/env python3
"""
Script: Reconcile Event with Calendar, Tour and ClubMatch

Derives every event from fresh, strongly consistent scans of the three source tables, compares it with the Event
table (missing, extra and different rows) and prints the link anomalies between the sources (tours with no calendar
event, dangling or one-sided pointers, paired sources that disagree). Read-only by default. With --repair it writes
ONLY the Event table: every drifted event is rebuilt through EventSync.refresh, which re-reads its sources fresh, so a
write made since the scan is never undone. The sources are never modified; the anomalies are only reported.

Exit codes: 0 clean (or clean after a repair), 1 drift found and not repaired / drift remains / an item failed,
2 the tables belong to different environments.

Usage:
    python migrations/reconcile_events.py            # report
    python migrations/reconcile_events.py --repair   # fix Event to match the sources
"""
import argparse
import os
import sys
from datetime import datetime, timezone

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.events import compare, derive_all, link_anomalies, same_environment, source_ids  # noqa: E402
from repositories.ddb_session import calendar_table, club_match_table, event_table, tour_table  # noqa: E402
from repositories.event_repo_ddb import EventRepo, EventSources  # noqa: E402
from services.event_sync import EventSync  # noqa: E402

SHOWN = 20


def scan_all(table, **scan_kwargs) -> list[dict]:
    items, start = [], None
    while True:
        kwargs = {**scan_kwargs, **({"ExclusiveStartKey": start} if start else {})}
        resp = table.scan(**kwargs)
        items.extend(resp.get("Items", []))
        start = resp.get("LastEvaluatedKey")
        if not start:
            return items


def load(tables):
    calendars = scan_all(tables["Calendar"], ConsistentRead=True)
    tours = scan_all(tables["Tour"], ConsistentRead=True)
    matches = scan_all(tables["ClubMatch"], ConsistentRead=True)
    stored = scan_all(tables["Event"], ConsistentRead=True)
    expected = derive_all(calendars, tours, matches, datetime.now(timezone.utc).isoformat())
    print(f"{len(calendars)} calendar events, {len(tours)} tours, {len(matches)} club matches, "
          f"{len(expected)} expected events, {len(stored)} stored events")
    return calendars, tours, matches, expected, stored, compare(expected, stored)


def print_rows(label: str, rows: list) -> None:
    for row in rows[:SHOWN]:
        print(f"  {label} {row}")
    if len(rows) > SHOWN:
        print(f"  {label} ... and {len(rows) - SHOWN} more")


def print_drift(drift: dict) -> None:
    print(f"missing {len(drift['missing'])}, extra {len(drift['extra'])}, different {len(drift['different'])}")
    print_rows("MISSING  ", drift["missing"])
    print_rows("EXTRA    ", drift["extra"])
    print_rows("DIFFERENT", [f"{eid} fields={sorted(diff)}" for eid, diff in drift["different"]])


def print_anomalies(report: dict) -> None:
    print("Link anomalies (report only; the sources are never modified):")
    for key, ids in report.items():
        print(f"  {key}: {len(ids)}")
        print_rows(f"    {key}", ids)


def is_clean(drift: dict) -> bool:
    return not (drift["missing"] or drift["extra"] or drift["different"])


def repair(account_ids: dict[str, str], drifted: dict[str, dict]) -> int:
    """Refresh every drifted event through EventSync (fresh reads). Returns the failure count."""
    failures: list[str] = []
    sync = EventSync(EventRepo(), EventSources(),
                     alert=lambda **kw: failures.append(kw.get("detail_fields", {}).get("error", "?")))
    for event_id, item in drifted.items():
        sync.refresh(account_ids[event_id], **source_ids(item))
    for error in failures:
        print(f"  FAILED {error}")
    print(f"Repair: refreshed {len(drifted)} events, failed {len(failures)}")
    return len(failures)


def run(do_repair: bool) -> int:
    tables = {"Calendar": calendar_table(), "Tour": tour_table(), "ClubMatch": club_match_table(),
              "Event": event_table()}
    for label, table in tables.items():
        print(f"{label} table: {table.name}")
    if not same_environment(*(t.name for t in tables.values())):
        print("ABORT: the tables do not all belong to the same environment. Check the environment variables.")
        return 2
    calendars, tours, matches, expected, stored, drift = load(tables)
    print_drift(drift)
    print_anomalies(link_anomalies(calendars, tours, matches))
    if is_clean(drift):
        print("No drift.")
        return 0
    if not do_repair:
        print("Drift found. Re-run with --repair to fix the Event table (the sources are never modified).")
        return 1

    print(f"[REPAIR] writing to {tables['Event'].name} only")
    by_id = {e["id"]: e for e in stored}
    by_id.update({e["id"]: e for e in expected})  # prefer the derived ids, keep the stored ones for extras
    ids = set(drift["missing"]) | set(drift["extra"]) | {eid for eid, _ in drift["different"]}
    drifted = {eid: by_id[eid] for eid in sorted(ids)}
    failed = repair({eid: item["account_id"] for eid, item in drifted.items()}, drifted)
    print("Re-checking with fresh scans:")
    *_, remaining = load(tables)
    print_drift(remaining)
    if is_clean(remaining) and not failed:
        print("No drift.")
        return 0
    print("Drift remains or items failed. Writes made while the repair ran can leave small drift: re-run.")
    return 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare Event with Calendar, Tour and ClubMatch")
    parser.add_argument("--repair", action="store_true", help="Fix Event to match the sources")
    sys.exit(run(parser.parse_args().repair))


if __name__ == "__main__":
    main()
```

- [ ] **Step 5: Run** `tests/finance/test_event_scripts.py` (5 passed), `/Users/juan.arevalo/repos/sportsmanage/api/.venv/bin/python -m py_compile migrations/backfill_events.py migrations/reconcile_events.py`, then the whole suite (1027 passed after Tasks 1 to 5). Do NOT run the scripts against AWS in this task.

- [ ] **Step 6: Commit**

```bash
git add api/migrations/backfill_events.py api/migrations/reconcile_events.py api/tests/finance/test_event_scripts.py
git commit -m "feat(api): Event backfill (create-only) and reconcile (drift, link anomalies, repair through fresh reads)"
```

**Ship 2B + 2C** (one PR is fine: Tasks 2 to 5; it can also be split at Task 4). Rollout in "Rollout" below, steps 1 to 6.

---

## Phase 2D: shadow reads for the insights event list

### Task 6: `EventReads`

**Files:**
- Create: `api/services/event_reads.py`
- Test: `api/tests/test_event_reads.py` (its last three tests need Task 7; write the file now, they fail until Task 7)

**Interfaces:**
- Consumes: `core.events.to_utc_iso`, `core.insights.tour_kind`, `services.participation_reads.canonical`/`describe_difference` (reused, unchanged), `alert_with_stack`.
- Produces: `event_reads_mode() -> "off"|"shadow"|"on"`; `tour_view(event) -> dict`; `tour_views(events)` (tour-backed only); `projection(tours) -> list[dict]` (`id, kind, group, start, home, away`); `EventReads(*, mode, alert, clock, shadow_interval_sec=120)` with `read(label, account_id, *, load_tours, load_events, compute) -> list[dict]`. Same throttle, confirm-on-second-sighting and alert gating as `ParticipationReads` (duplicated on purpose: step 1c's proven class is not refactored in this step).

- [ ] **Step 1: Write the tests**

```python
# api/tests/test_event_reads.py
from datetime import datetime, timezone

import pytest

from services.event_reads import EventReads, event_reads_mode, projection, tour_view, tour_views
from services.insights_service import InsightsService
from tests.test_insights_service import FakeMemberships, FakeParticipations, FakeTours, FakeUsers, USERS, membership, row

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)
START_MS = int(datetime(2026, 11, 20, 15, 0, tzinfo=timezone.utc).timestamp() * 1000)


def a_tour(tid="t1", kind="match", group="ws1", start=START_MS, scores=None):
    return {"id": tid, "eventType": kind, "group": group, "available": {"startDate": start},
            "scores": scores if scores is not None else {"home": 1, "away": 0}, "images": ["x"], "bookers": {}}


def an_event(eid="t1", kind="match", group="ws1", start="2026-11-20T15:00:00+00:00", **over):
    base = {"id": eid, "tour_id": eid, "account_id": "acc1", "type": kind, "workspace_id": group, "start_at": start,
            "scores": {"home": 1, "away": 0}, "title": "vs Rojos"}
    base.update(over)
    return base


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def reads(mode, clock=None, alerts=None):
    alerts = alerts if alerts is not None else []
    return EventReads(mode=lambda: mode, alert=lambda **kw: alerts.append(kw), clock=clock or Clock()), alerts


def identity(tours):
    return tours


def test_mode_parsing(monkeypatch):
    for raw, expected in (("off", "off"), ("ON", "on"), (" shadow ", "shadow"), ("", "shadow"), ("x", "shadow")):
        monkeypatch.setenv("EVENT_READS", raw)
        assert event_reads_mode() == expected
    monkeypatch.delenv("EVENT_READS")
    assert event_reads_mode() == "shadow"


def test_tour_view_and_projection_line_up_with_a_tour():
    assert projection([tour_view(an_event())]) == projection([a_tour()]) == [
        {"id": "t1", "kind": "match", "group": "ws1", "start": "2026-11-20T15:00:00+00:00", "home": 1, "away": 0}]


def test_only_tour_backed_events_are_served():
    events = [an_event(), {"id": "cm_m1", "type": "match", "club_match_id": "m1"}, {"id": "cal_c1", "type": "other"}]
    assert [v["id"] for v in tour_views(events)] == ["t1"]


def test_off_never_loads_events():
    svc, _ = reads("off")
    out = svc.read("l", "acc1", load_tours=lambda: [a_tour()], load_events=pytest.fail, compute=identity)
    assert [t["id"] for t in out] == ["t1"]


def test_on_serves_the_events_and_never_loads_tours():
    svc, _ = reads("on")
    out = svc.read("l", "acc1", load_tours=pytest.fail, load_events=lambda: [an_event(title="X")], compute=identity)
    assert out == [tour_view(an_event(title="X"))]


def test_on_falls_back_to_tours_and_alerts_when_events_fail():
    svc, alerts = reads("on")

    def boom():
        raise RuntimeError("ddb down")
    out = svc.read("l", "acc1", load_tours=lambda: [a_tour()], load_events=boom, compute=identity)
    assert out[0]["images"] == ["x"]
    assert alerts[0]["title"] == "Event read failed" and alerts[0]["detail_fields"]["error_type"] == "RuntimeError"


def test_shadow_serves_tours_and_alerts_only_on_a_confirmed_mismatch():
    clock = Clock()
    svc, alerts = reads("shadow", clock)
    differ = dict(load_tours=lambda: [a_tour()], load_events=lambda: [an_event(scores={"home": 5, "away": 0})],
                  compute=identity)
    assert svc.read("l", "acc1", **differ)[0]["images"] == ["x"]
    assert alerts == []                      # first sighting
    clock.now += 60
    svc.read("l", "acc1", **differ)
    assert alerts == []                      # throttled: no second check within 120 s
    clock.now += 120
    svc.read("l", "acc1", **differ)
    assert len(alerts) == 1 and alerts[0]["title"] == "Event read mismatch"
    assert alerts[0]["detail_fields"]["differing_items"] == 2 and "home" in alerts[0]["detail_fields"]["differing_fields"]


def test_shadow_match_is_quiet_and_ignores_fields_the_reader_does_not_use():
    svc, alerts = reads("shadow")
    svc.read("l", "acc1", load_tours=lambda: [a_tour()], load_events=lambda: [an_event(title="Other title")],
             compute=identity)
    assert alerts == []


def test_shadow_failure_never_breaks_the_request():
    svc, alerts = reads("shadow")

    def boom():
        raise RuntimeError("ddb down")
    assert svc.read("l", "acc1", load_tours=lambda: [a_tour()], load_events=boom, compute=identity)[0]["id"] == "t1"
    assert alerts[0]["title"] == "Event read failed"


# ── InsightsService wiring ───────────────────────────────────────────

class FakeEventRepo:
    def __init__(self, events):
        self.events, self.calls = events, []

    def list_by_account_window(self, account_id, since, until):
        self.calls.append((account_id, since, until))
        return self.events


def insights(mode, tours, events):
    repo = FakeEventRepo(events)
    svc = InsightsService(FakeTours(tours), FakeParticipations([row("t1", "u1", goals=2)]), FakeUsers(USERS),
                          FakeMemberships([membership("admin")]), clock=lambda: NOW,
                          event_reads=reads(mode)[0], event_repo=repo)
    return svc, repo


def team_record(out):
    return next(c for c in out["cards"] if c["id"] == "team_record")["stats"]


def test_insights_on_reads_the_event_window():
    svc, repo = insights("on", tours=[], events=[an_event(scores={"home": 3, "away": 1})])
    out = svc.get("competitive", user_id="admin", account_id="acc1")
    assert team_record(out)["wins"] == 1 and team_record(out)["goalsFor"] == 3
    assert repo.calls == [("acc1", "2026-08-26T12:00:00+00:00", "2026-11-24T12:00:01+00:00")]


def test_insights_shadow_serves_the_tours():
    svc, _ = insights("shadow", tours=[a_tour(scores={"home": 0, "away": 2})], events=[an_event()])
    assert team_record(svc.get("competitive", user_id="admin", account_id="acc1"))["losses"] == 1


def test_insights_without_event_reads_behave_as_before():
    svc = InsightsService(FakeTours([a_tour()]), FakeParticipations([]), FakeUsers(USERS),
                          FakeMemberships([membership("admin")]), clock=lambda: NOW)
    assert team_record(svc.get("competitive", user_id="admin", account_id="acc1"))["played"] == 1
```

- [ ] **Step 2: Run to verify they fail** (`ModuleNotFoundError: services.event_reads`).

- [ ] **Step 3: Implement**

```python
# api/services/event_reads.py
"""Where the pillar insights read their list of events from: Tour (today), the Event mirror, or both compared (shadow).

EVENT_READS = off | shadow | on (unset or anything else means shadow).
  off     list tours only (the Event table is not touched)
  shadow  compute from both, SERVE the tours, alert Slack when the two persistently disagree
  on      serve the events (falls back to the tours if that path fails)
Only the source of the event list changes; the reader's computation is the same. Events are turned into the
tour shape the reader uses (`tour_view`), and only tour-backed events are served, so `on` keeps today's event set.
"""
import logging
import os
import time
from typing import Any, Callable

from core.events import to_utc_iso
from core.insights import tour_kind
from services.participation_reads import canonical, describe_difference
from utils.slack_alerts import alert_with_stack

logger = logging.getLogger(__name__)

MODES = ("off", "shadow", "on")
DEFAULT_MODE = "shadow"
_MISMATCH_SUPPRESS_SEC = 3600
_ERROR_SUPPRESS_SEC = 900
_SUSPECT_TTL_FACTOR = 10


def event_reads_mode() -> str:
    raw = os.environ.get("EVENT_READS", "").strip().lower()
    return raw if raw in MODES else DEFAULT_MODE


def tour_view(event: dict[str, Any]) -> dict[str, Any]:
    """The fields of a mapped tour that the insights read (id, eventType, group, available, scores, name)."""
    return {
        "id": event.get("tour_id") or event.get("id"),
        "eventType": event.get("type"),
        "group": event.get("workspace_id"),
        "available": {"startDate": event.get("start_at"), "endDate": event.get("end_at")},
        "scores": event.get("scores") or {},
        "name": event.get("title"),
    }


def tour_views(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Tour-backed events only: the same event set the tour list has today."""
    return [tour_view(e) for e in events if e.get("tour_id")]


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError, ArithmeticError):
        return 0


def projection(tours: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What the comparison looks at: the fields the insights use, normalized (start as UTC ISO, scores as ints)."""
    out = []
    for tour in tours:
        scores = tour.get("scores") if isinstance(tour.get("scores"), dict) else {}
        out.append({
            "id": tour.get("id"),
            "kind": tour_kind(tour),
            "group": tour.get("group"),
            "start": to_utc_iso((tour.get("available") or {}).get("startDate")),
            "home": _int(scores.get("home")),
            "away": _int(scores.get("away")),
        })
    return out


class EventReads:
    def __init__(self, *, mode: Callable[[], str] = event_reads_mode, alert: Callable[..., Any] = alert_with_stack,
                 clock: Callable[[], float] = time.time, shadow_interval_sec: int = 120) -> None:
        self._mode = mode
        self._alert = alert
        self._clock = clock
        self._interval = shadow_interval_sec
        self._last_check: dict[tuple[str, str], float] = {}
        self._suspect: dict[tuple[str, str], float] = {}
        self._last_alert: dict[tuple[str, str, str], float] = {}

    def read(self, label: str, account_id: str, *, load_tours: Callable[[], list[dict[str, Any]]],
             load_events: Callable[[], list[dict[str, Any]]],
             compute: Callable[[list[dict[str, Any]]], list[dict[str, Any]]]) -> list[dict[str, Any]]:
        mode = self._mode()
        if mode == "off":
            return compute(load_tours())
        if mode == "on":
            try:
                return compute(tour_views(load_events()))
            except Exception as exc:  # noqa: BLE001 - never break the reader
                self._report_error(label, account_id, exc)
                return compute(load_tours())
        primary = compute(load_tours())
        self._shadow(label, account_id, primary, lambda: compute(tour_views(load_events())))
        return primary

    def _shadow(self, label, account_id, primary, alternative_fn) -> None:
        key = (label, account_id)
        now = self._clock()
        if now - self._last_check.get(key, float("-inf")) < self._interval:
            return
        self._last_check[key] = now
        try:
            left, right = projection(primary), projection(alternative_fn())
            same = canonical(left) == canonical(right)
        except Exception as exc:  # noqa: BLE001 - the shadow path must never break the request
            self._suspect.pop(key, None)
            self._report_error(label, account_id, exc)
            return
        if same:
            self._suspect.pop(key, None)
            logger.info("event read matches label=%s account=%s", label, account_id)
            return
        first_seen = self._suspect.get(key)
        if first_seen is None or now - first_seen > _SUSPECT_TTL_FACTOR * self._interval:
            # The account index is eventually consistent: one mismatch right after an edit is expected.
            self._suspect[key] = now
            logger.info("event read differs (first sighting) label=%s account=%s", label, account_id)
            return
        diff = describe_difference(left, right)
        fields = ",".join(diff["differing_fields"])
        logger.warning("event read mismatch label=%s account=%s differing_items=%s differing_fields=%s",
                       label, account_id, diff["differing_items"], fields)
        self._safe_alert(
            "mismatch", label, account_id, _MISMATCH_SUPPRESS_SEC,
            title="Event read mismatch",
            detail_fields={"label": label, "account_id": account_id, "tours_size": len(left),
                           "events_size": len(right), "differing_items": diff["differing_items"],
                           "differing_fields": fields},
            stack="", level="warning",
        )

    def _report_error(self, label: str, account_id: str, exc: Exception) -> None:
        logger.warning("event read failed label=%s account=%s", label, account_id, exc_info=True)
        self._safe_alert(
            "error", label, account_id, _ERROR_SUPPRESS_SEC,
            title="Event read failed",
            detail_fields={"label": label, "account_id": account_id, "error_type": type(exc).__name__},
            stack="", level="error",
        )

    def _safe_alert(self, kind: str, label: str, account_id: str, window: int, **kwargs: Any) -> None:
        """At most one alert of `kind` per (label, account) per `window` seconds; never raises."""
        try:
            now = self._clock()
            gate = (kind, label, account_id)
            if now - self._last_alert.get(gate, float("-inf")) < window:
                return
            self._last_alert[gate] = now
            self._alert(suppress_sec=window, **kwargs)
        except Exception:  # noqa: BLE001
            logger.warning("event reads Slack alert failed", exc_info=True)
```

- [ ] **Step 4: Run.** Expected: the first 9 tests pass; the 3 `insights_*` tests fail with `TypeError: ... unexpected keyword argument 'event_reads'` until Task 7.

- [ ] **Step 5: Commit** `git add api/services/event_reads.py api/tests/test_event_reads.py && git commit -m "feat(api): EventReads (off, shadow, on) for event lists, shadow compare on the fields readers use"`

### Task 7: Insights read their window through `EventReads`

**Files:** Modify `api/services/insights_service.py` and `api/di.py`.

- [ ] **Step 1: Apply to `insights_service.py`:**

```diff
--- a/api/services/insights_service.py
+++ b/api/services/insights_service.py
@@ -1,7 +1,7 @@
 """Role-scoped pillar insights. Scope comes ONLY from the caller's memberships (read from DynamoDB).
 
 Notes: `clock` must return an aware datetime; team rankings include ex-members who still have rows in the matches."""
-from datetime import datetime, timezone
+from datetime import datetime, timedelta, timezone
 from decimal import Decimal
 from typing import Any, Callable
 
@@ -30,8 +30,11 @@
 
 class InsightsService:
     def __init__(self, tour_svc, participation_repo, user_svc, membership_svc,
-                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
+                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc), *,
+                 event_reads=None, event_repo=None) -> None:
         self._tours = tour_svc
+        self._event_reads = event_reads
+        self._event_repo = event_repo
         self._participations = participation_repo
         self._users = user_svc
         self._memberships = membership_svc
@@ -43,8 +46,7 @@
             raise UnknownPillar(pillar)
         scope = resolve_scope(self._memberships.get_user_account_memberships(user_id, account_id), account_id, workspace_id)
         now = self._clock()
-        tours = window_tours(self._tours.list_tours(account_id), now=now, days=days, kind=KIND[pillar],
-                             workspace_ids=scope.workspace_ids)
+        tours = self._window_tours(pillar, account_id, now, days, scope)
         if scope.kind == "self":
             rows = self._participations.list_by_user(user_id, account_id)
             cards = self._self_cards(pillar, user_id, tours, rows)
@@ -58,6 +60,22 @@
             "generatedAt": now.isoformat(),
             "cards": cards,
         })
+
+    def _window_tours(self, pillar: str, account_id: str, now: datetime, days: int, scope: Scope):
+        """The pillar's events in the window, from Tour or (EVENT_READS) from the Event mirror."""
+        def window(tours):
+            return window_tours(tours, now=now, days=days, kind=KIND[pillar], workspace_ids=scope.workspace_ids)
+
+        if self._event_reads is None or self._event_repo is None:
+            return window(self._tours.list_tours(account_id))
+        since = (now - timedelta(days=days)).astimezone(timezone.utc).replace(microsecond=0).isoformat()
+        until = (now + timedelta(seconds=1)).astimezone(timezone.utc).replace(microsecond=0).isoformat()
+        return self._event_reads.read(
+            f"insights_{pillar}", account_id,
+            load_tours=lambda: self._tours.list_tours(account_id),
+            load_events=lambda: self._event_repo.list_by_account_window(account_id, since, until),
+            compute=window,
+        )
 
     @staticmethod
     def _self_cards(pillar, user_id, tours, rows):
```

- [ ] **Step 2: Apply to `di.py`** (process-wide `get_event_reads`, like `get_participation_reads`):

```diff
--- a/api/di.py
+++ b/api/di.py
@@ -226,6 +226,41 @@
     _participation_reads = None
 
 
+_event_reads = None
+
+
+def get_event_reads():
+    """Process-wide event-list reads (shadow by default), or None when the Event table is not configured. One shared
+    instance so the throttle and mismatch state survive across requests."""
+    global _event_reads
+    if not os.environ.get("EVENT_TABLE_NAME"):
+        return None
+    if _event_reads is None:
+        try:
+            from services.event_reads import EventReads
+            _event_reads = EventReads()
+        except Exception:  # noqa: BLE001 - the reads must never break a request
+            logging.getLogger(__name__).warning("event reads disabled: could not be built", exc_info=True)
+            return None
+    return _event_reads
+
+
+def _reset_event_reads_for_tests() -> None:
+    global _event_reads
+    _event_reads = None
+
+
+def _event_repo_or_none():
+    if not os.environ.get("EVENT_TABLE_NAME"):
+        return None
+    try:
+        from repositories.event_repo_ddb import EventRepo
+        return EventRepo()
+    except Exception:  # noqa: BLE001
+        logging.getLogger(__name__).warning("event repo unavailable", exc_info=True)
+        return None
+
+
 def get_insights_service():
     """Pillar insights over Participation, or None when the table is not configured or cannot be built."""
     if not os.environ.get("PARTICIPATION_TABLE_NAME"):
@@ -233,7 +268,8 @@
     try:
         from repositories.participation_repo_ddb import ParticipationRepo
         from services.insights_service import InsightsService
-        return InsightsService(get_tour_service(), ParticipationRepo(), get_user_service(), get_membership_service())
+        return InsightsService(get_tour_service(), ParticipationRepo(), get_user_service(), get_membership_service(),
+                               event_reads=get_event_reads(), event_repo=_event_repo_or_none())
     except Exception:  # noqa: BLE001 - insights must never break a request
         logging.getLogger(__name__).warning("insights disabled: could not be built", exc_info=True)
         return None
```

- [ ] **Step 3: Run** `tests/test_event_reads.py tests/test_insights_service.py tests/test_insights_api.py`, then the whole suite. Expected: all green (1039 passed with Tasks 1 to 7).

- [ ] **Step 4: Commit** `git add api/services/insights_service.py api/di.py && git commit -m "feat(api): insights event window through EventReads (shadow by default, date-bounded Event query)"`

### Task 8: Docs

**Files:** Modify `ARCHITECTURE.md`

- [ ] **Step 1:** Add a subsection **"Event (step 2: mirror of Calendar, Tour and ClubMatch)"** right after "Reads (step 1c)" in the Participation section. Cover, verifying every name against the code: what Event is and that the sources stay canonical (Calendar scheduling, Tour results, ClubMatch opponent and competition); the identity rule (tour id, `cal_`, `cm_`, and that only tour-backed ids are stable); the pairing rule (both pointers); fields and precedence; what is not mirrored; `EventSync.refresh` (fresh reads, idempotent, never raises, Slack `Event sync failed`); the kill switch (`EVENT_TABLE_NAME`; the warning about `update-function-configuration`); the scripts (`backfill_events.py` create-only, `reconcile_events.py` report/anomalies/`--repair` writes only Event, exit codes); scripts that write sources directly bypass the mirror (run the reconcile after them); `EVENT_READS` modes for the insights and the known differences under `on` (scheduling from the calendar event when a tour was edited directly; date-bounded query; tour-backed events only). Also add a row to the "Data sources" paragraph of "Pillar insights (v1)": events come from Tour, or from Event under `EVENT_READS=on`. Change nothing else.
- [ ] **Step 2: Commit** `git add ARCHITECTURE.md && git commit -m "docs: document the Event mirror, its scripts and EVENT_READS"`

**Ship 2D:** PR, CI, merge, dev then prod. Default is `shadow`, so prod serves the same numbers and compares.

---

## Phase 2E: the switch

### Task 9: Default `EVENT_READS` to `on` (only after the gate below)

**Gate:** `reconcile_events.py` on prod reports "No drift" (anomalies may remain: they are reported, not drift); CloudWatch shows `event read matches` lines for the insights labels and no `Event read mismatch` alert for at least a week of real traffic; no `Event sync failed` alert open.

- [ ] **Step 1:** In `api/services/event_reads.py` set `DEFAULT_MODE = "on"`; in `tests/test_event_reads.py::test_mode_parsing` change the expected value for `""`, `"x"` and the unset case to `"on"`.
- [ ] **Step 2:** Run the suite; commit `feat(api): insights event list reads Event by default (EVENT_READS=on)`; update the ARCHITECTURE.md sentence about the default.
- [ ] **Step 3 (later, separate PR, optional):** once `on` has run quietly for a while, remove the Tour path from `InsightsService._window_tours` (keep the fallback inside `EventReads`). This is the "remove the old path" for this reader.

---

## Rollout (controller, after review; prod access authorized by the owner)

1. Ship 2A (infra) to dev and prod first (see Task 1). Confirm `Event` is `ACTIVE` with 4 GSIs on both.
2. Merge 2B + 2C to `develop`; watch the API deploy on dev; make a few calendar edits on dev and check CloudWatch for `event sync failed` (expect 0) and the Event table for rows.
3. Dev: export ALL table names in the shell (`CALENDAR_TABLE_NAME`, `TOUR_TABLE_NAME`, `CLUB_MATCH_TABLE_NAME`, `EVENT_TABLE_NAME`; do not rely on a `.env` found by walking up from a worktree), run `backfill_events.py` (dry run: read the printed names, all must contain `-dev-`; then `--execute`), then `reconcile_events.py` (expect "No drift").
4. Release to `main`; watch prod deploy.
5. Prod: confirm PITR is `ENABLED` on `Calendar`, `Tour`, `ClubMatch`; dry run (no name may contain `-dev-`; note the counts by origin); `--execute` (create-only); `reconcile_events.py` (expect "No drift"; if live writes during the backfill left drift, `--repair`, which writes only Event, then re-run).
6. **Orphan report to the owner:** paste the `tour_only` count and the anomaly counts (`tour_without_calendar`, `tour_dangling_calendar`, `tour_calendar_one_sided`, `calendar_dangling_tour`, `divergent_*`). Recommendation: keep them imported (today's numbers already include them). Any archive decision is a later, Event-only change.
7. Ship 2D; after the gate, ship 2E.

## Risks and rollback

| Risk | Mitigation | Rollback |
|---|---|---|
| Extra latency on calendar/tour/match writes (up to 3 consistent reads + 1 update + up to 3 deletes per refresh; a calendar update can refresh twice) | small items, single-digit ms each; bookers/images/participate writes refresh nothing | remove `EVENT_TABLE_NAME` |
| A mirror bug writes wrong Events | nothing reads Event before 2D; shadow compares before `on`; reconcile repairs from the sources | `EVENT_TABLE_NAME` removal, `reconcile --repair`, or delete the Event rows (the table is derived) |
| Scripts that write sources directly (`create_missing_calendars_tours.py`, `delete_2025_*.py`) bypass the mirror | documented; run `reconcile_events.py --repair` after any of them | same |
| `cal_`/`cm_` ids change on pairing | nothing may reference them until Event is canonical; Participation only uses tour ids | n/a |
| Under `on`, a tour edited directly (`PUT /tours`) shows the calendar's date/workspace/type instead of the tour's | reconcile lists `divergent_*`; the shadow alert shows `start`/`group`/`kind` field names before the switch | `EVENT_READS=shadow` |
| Two concurrent writes to the same event refresh it at the same time | each refresh rebuilds from fresh reads, so the last refresh wins; a stale result is possible only in a race window | `reconcile_events.py --repair` fixes it |
| Wrong environment in the scripts | names printed, exit 2 on mixed environments, dry run by default | n/a (Event-only writes) |

## Deferred / open (and why)

1. **Rewriting the web screens** (calendar, tours, club matches, one event screen for the coach as in spec section 5): needs a new `/events` API with its own shape and auth, and it is UI work best done with the pillar navigation. Deferred so this step ships with zero web risk. The `workspace_start_index` and `competition_index` exist for that API.
2. **Writes switch (Event canonical) and removing `Calendar`/`Tour`/`ClubMatch`:** only after the web reads Event. Then the old tables become projections written from Event (or are dropped), the non-atomic pointer pairs disappear because there is one record, and `cal_`/`cm_` ids become stable. This is where the spec's "remove the old path" for step 2 really happens; it needs its own plan.
3. **Other server readers** (`UserService` analytics, `VotationService`, `PublicClubService`, workspace delete check): they also need `bookers`, so their switch depends on `PARTICIPATION_READS=on` and is cheap to add with `EventReads` later. Deferred to keep the first switch to one reader.
4. **`Calendar.participants` → Participation RSVP:** per-person data; needs its own mirror and the RSVP field. Deferred.
5. **TrainingSession → TrainingPlan attached to a training Event:** nothing to migrate (no session links to anything today). Linking is a new feature (UI to pick the event). Deferred to the TrainingPlan plan; it will add an `event_id` on the session (one pointer, owned by the session).
6. **Event `status`** (scheduled, played, cancelled): no source has it. Deferred.
7. **Archive of orphan tours:** recommended import; archive would be an `archived` flag on Event rows only, plus a reader change. Owner's call after the prod report.
8. **Fixing `TourRepo.list_all`/`CalendarRepo.list_all` pagination** (fact 9): a pre-existing bug outside this step; the insights stop depending on it under `on`. Worth a small separate fix.
9. **Match-only matches in the competitive pillar:** they become events (`cm_`) but have no Participation rows until step 3 (lineups); including them in the pillar is an explicit later change.

## Self-Review (done while writing)

- **Spec coverage (step 2: "merge Calendar, Tour, ClubMatch and TrainingSession into Event, including the roughly 15 tours with no event"):** Event table (Task 1), derived merge with one identity and pairing rule (Tasks 2 to 4), backfill and reconcile with an orphan report and a recommendation (Task 5), shadow and switch for the first reader (Tasks 6, 7, 9). TrainingSession: nothing to merge (fact 1), deferred with reason. The writes switch and old-table removal are explicitly the next plan.
- **Placeholder scan:** none; every code step embeds the tested code. Task 8 (docs) is prose by nature and lists what to cover.
- **Type consistency:** `EventSync.refresh(account_id, *, calendar_ids, tour_ids, match_ids)`, `EventRepo` and `EventSources.get(kind, id, account_id)`, `resolve(get, ...)` with `get(kind, id)`, `EventReads.read(label, account_id, *, load_tours, load_events, compute)` match across tasks, tests and scripts.
