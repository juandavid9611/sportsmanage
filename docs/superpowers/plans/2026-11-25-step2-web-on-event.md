# Step 2 (web phase): the overview's next-events list reads `GET /events` (Event) behind a flag

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move one real, user-visible read path onto the `Event` read model: the overview "Próximos eventos" card (`web/src/sections/overview/app/next-events.jsx`, fed by `overview-app-view.jsx`) stops reading the whole-workspace `GET /calendar` (a full-table scan today) and reads a new, date-bounded, paginated `GET /events?workspace_id=&since=` built on the existing `workspace_start_index`. Everything else (calendar page, tours, club matches, every write) keeps using today's endpoints. The switch is a web flag (`VITE_EVENTS_READS`), with an automatic fallback to `/calendar` on any `/events` error, a per-browser override, and a server-side shadow compare of `/calendar` against Event that runs on real traffic before the flag flips.

**Architecture:** Event stays a derived mirror (sources canonical, as in `docs/superpowers/plans/2026-11-24-step2-event-unification.md`). The mirror additionally carries the three Calendar fields the card reads (`description`, `color`, `participants`), derived in `core/events.build_event` from Calendar only, so nothing about the sources changes; `CalendarService.participate` (an RSVP write) now also calls the existing best-effort `EventSync.refresh`. Existing Event rows get the new fields from `reconcile_events.py --repair` (writes ONLY the Event table). `GET /events` returns the Event-native shape; the web maps it to the calendar-item shape the card already renders (`src/utils/event-view.js`, pure, unit-tested with `node --test`).

**Tech Stack:** Python 3.12, FastAPI, boto3, moto (`finance_db` fixture), pytest. React 18 + Vite, SWR 2, `node --test` (the repo's only JS test runner; there is no vitest or Playwright dependency in `web/package.json`).

**Spec:** `docs/superpowers/specs/2026-11-23-entity-rearchitecture-design.md` 4.2 (Event, Participation), 5 (player "one RSVP"), 6 step 2 ("switch reads"), 7 ("Step 2 is the riskiest... reversible switches").

**Commands.** API, from `api/`: `/Users/juan.arevalo/repos/sportsmanage/api/.venv/bin/python -m pytest tests -q` (single file: append the path). Web, from `web/`: `npm run lint`, `npm run build`, `node --test src/utils/event-view.test.js` (all JS unit tests: `npm test`).

---

## Facts verified in code (develop @ 58100f8, 2026-11-25)

1. **Event already exists and is live** (`api/core/events.py`, `services/event_sync.py`, `repositories/event_repo_ddb.py`): id = tour id, or `cal_<calendar id>`, or `cm_<match id>`; `EVENT_FIELDS` = account_id, origin, type, category, title, start_at, end_at, all_day, workspace_id, location, scores, opponent, competition_id, tour_id, calendar_event_id, club_match_id. Absent values are omitted. `EventRepo.upsert` REMOVEs any `OPTIONAL_FIELDS` the new item lacks and keeps attributes it does not own.
2. **Indexes exist** (`infra/.../sportsmanage_infra_stack.py` lines 365-368, `club_table` with `ProjectionType.ALL`): `account_start_index (account_id, start_at)`, `workspace_start_index (workspace_id, start_at)`, `competition_index (competition_id, start_at)`. **No infra change is needed**: new attributes are projected automatically. `workspace_start_index` is keyed by workspace only, so every query on it must also filter `account_id` (tenant defense in depth). Only `account_start_index` is used today (`list_by_account_window`, insights).
3. **Not mirrored today:** `Calendar.participants`, `color`, `description`, `create_tour`, tour presentation fields, ClubMatch `lineup`, any status (ARCHITECTURE.md "Event", step 2 plan "Design decisions").
4. **`CalendarService.participate` does not refresh the Event** (`services/calendar_service.py` ~line 128; pinned by `tests/test_event_hooks.py::test_participate_does_not_refresh_the_event`). It writes `Calendar.participants` (map user id -> name) then the tour's `bookers`. `CalendarService.update` always refreshes after any change, so `color`/`description` edits already reach the mirror; `participate` is the only Calendar write that would leave the new fields stale.
5. **`GET /calendar`** (`api/api/calendar.py`): gate `PermissionChecker(['admin','user'])` (account role only, no workspace membership check); with `workspace_id` it calls `CalendarRepo.list_by_group`, a **full-table scan** with a filter; without it, `list_all` (one unpaginated query, fact 9 of the step 2 plan). Items go through `_map_calendar_event`: `allDay, start, end, group, tourId, location, createTour, clubMatchId` renamed, plus raw `id, account_id, title, category, color, description, participants`. `start`/`end` are epoch milliseconds (web `fTimestamp`), sometimes ISO strings (`PutCalendarEvent.start: int | str`).
6. **Who reads `/calendar` (web, `useGetEvents` in `src/actions/calendar.js`, which adds `textColor = color` and sorts by `new Date(start)`):**

   | Screen | File | Fields read | Writes from the screen |
   |---|---|---|---|
   | Overview next events | `sections/overview/app/view/overview-app-view.jsx:56` -> `next-events.jsx` | `id` (React key AND the calendar id posted to `/calendar/{id}/participate`), `start` (compared `event.start >= limit_time` with a `Date` of local midnight: **must stay a number**; an ISO string compares false), `title` (`.trim()`: must be a string), `location`, `description`, `color`, `participants` (map; keys checked against `user.id`, values listed and copied) | `participateEvent` only |
   | Calendar page | `sections/calendar/view/calendar-view.jsx`, `calendar-filters.jsx`, `hooks/use-event.js`, `calendar-form.jsx` | everything: FullCalendar gets the raw items (`start`, `end`, `allDay`, `title`, `color`, `textColor`), filters use `color`, `start`, `end`, `allDay`; the form is seeded from the list item (`id`, `participants`, `clubMatchId`, `createTour`, `tourId`, `group`, `description`, `category`, `location`) | create, update, drag/resize, delete, participate |
   | Matches panel (club tournaments) | `sections/engagement/matches-panel.jsx:59,148` | `id`, `tourId` (join `match.calendar_event_id` -> calendar item -> `useGetTour(tourId)`) | lineup writes |
   | Tour manual bookers | `sections/tour/tour-details-manual-bookers.jsx:63` | `tourId`, `clubMatchId` (join tour -> calendar item -> match) | stat patches |
7. **Who reads `/tours`:** `tour-list-view.jsx` (`useGetTours(ws,'match')`: `id, name, createdAt, images, bookers` keys, `scores`, `available.startDate/endDate`, `location`), `attendance-view.jsx` (training tours + `patchBooker`), `votation-wizard.jsx` (training tours), `pages/dashboard/tour/details.jsx` and `edit.jsx` (`useGetTour`: the whole tour incl. bookers, images, content). Every one needs `bookers` and/or presentation fields; none is a pure event-metadata list.
8. **Who reads `/club-tournaments/{id}/matches`:** `useGetEngagementMatches` (`actions/engagement.js`, mapped by `fromApiMatch` to `id, tournament_id, date, rival, calendar_event_id, lineup`) in `my-tournaments-view.jsx`, `compromiso-analytics-view.jsx`, `tour-details-manual-bookers.jsx`; `useGetCalendarEventLink` fans out one `/matches` call PER tournament to find which tournament owns a match. All need `lineup` (per-person, step 3 rows, not on Event).
9. **Web tests:** `web/package.json` has `"test": "node --test"`; existing tests are plain ESM files next to pure utils (`src/utils/account-type.test.js`) importing with an explicit `.js` extension (no `src/` alias under Node). No vitest, no Playwright dependency.
10. **Shadow machinery to reuse:** `services/event_reads.EventReads._shadow(label, account_id, primary, alternative_fn)` gates at most one comparison per (label, account) per 120 s, confirms a mismatch on a second sighting, alerts `Event read mismatch` at most once per hour with field names only, and never raises. It hard-codes the tour `projection`. `di.get_event_reads()` is a process-wide singleton (None without `EVENT_TABLE_NAME`); `di._event_repo_or_none()` exists.
11. **Guards:** `tests/test_product_routes.py` fails for an unclassified prefix; club routers get `CLUB_ONLY` in `app.py`. `WorkspacePermissionChecker(["user"])` passes user, coach and admin of THAT workspace (membership lookup), refuses `team_owner` and non-members with 403.
12. **The reconcile already repairs field drift:** `reconcile_events.py` compares `EVENT_FIELDS` and `--repair` re-runs `EventSync.refresh` (fresh consistent reads) for every `different` row, writing only Event. It prints event ids and FIELD NAMES only (no participant names). The backfill is create-only, so it cannot add fields to existing rows; the repair is the field backfill.

## Design decisions (smallest safe slice)

- **One screen moves: the overview next-events card.** It is read-only apart from the RSVP button (which keeps posting to `/calendar/{id}/participate`), it is the most visited club screen, it only needs scheduling plus three Calendar fields, and today it downloads the workspace's whole calendar history through a full-table scan only to show future events. The calendar page, the tour screens and the club-match screens stay on their endpoints (facts 6-8: they edit, or need `bookers`/`lineup`/presentation fields).
- **Lists read Event; edits keep the sources.** The card's only write (`participate`) is unchanged. No write goes through Event.
- **What Event additionally carries, all from Calendar only, derived in `build_event`:** `description`, `color`, `participants` (map user id -> name, the RSVP list; omitted when empty or malformed). Not added: `create_tour` (not read by the card), tour presentation fields, bookers, lineup. **Why the RSVP snapshot is on Event and not in Participation:** Event is a derived read model rebuilt from Calendar by one code path, so carrying the snapshot costs one field, is covered by the existing reconcile and repair for free, and changes no source. Moving RSVP into `Participation` (spec 4.2) means a new row kind, a second mirror and reconcile, and a join in `/events`; that belongs with the writes switch (deferred, item 2).
- **Mirror without changing sources:** `CalendarService.participate` adds one `_refresh_event(account_id, calendar_ids=[id])` call after its Calendar write (best-effort, never raises). Existing rows get the fields from `reconcile_events.py --repair` (Event-only writes, authorized).
- **`GET /events` (new router `api/api/events.py`):** `workspace_id` (required), `since` (required ISO), `until` (optional, default and maximum `since + 366 days`), `limit` (1-200, default 100), `cursor` (opaque). Auth: `WorkspacePermissionChecker(["user"])` (workspace member: user, coach, admin; stricter than `/calendar`'s account-only gate, correct for tenant and workspace isolation). Tenant: `account_id` only from `get_account_id`, every query filters it, the cursor must name the requested workspace and lie inside the window. Product: router-level `CLUB_ONLY` soft guard, listed in `CLUB_GUARDED`. Response: `{"items": [public Event], "next_cursor": str | null}`, ascending by `start_at`, all origins (the web filters to calendar-backed rows). 503 when `EVENT_TABLE_NAME` is unset or `EVENTS_API=off`. An account-wide variant on `account_start_index` is deferred (no consumer).
- **Shadow before the switch, on real traffic:** `GET /calendar?workspace_id=` also compares (through `EventReads`' gate: max one check per 120 s per workspace and account per warm container) its served items with the workspace's Events, projected to exactly the fields the card reads. Served data never changes. Switch: `EVENTS_API_SHADOW=off` turns it off; unset means on. Plus an operator script `compare_events_api.py` (read-only) that does the same comparison for every workspace at once, used as the automated gate.
- **Web flag:** `VITE_EVENTS_READS` (`on` | `off`), resolved by `eventsReadsEnabled(env, override)`: a per-browser `localStorage['sm:events-reads']` of `on`/`off` wins, then the env var, then the code default (`off` until Phase D). The hook falls back to `/calendar` on any `/events` error (503, 403, network, more than 10 pages).
- **Index lag:** a GSI read can trail a write by a moment. After `participateEvent` the web patches the cached Event lists optimistically and revalidates them 1.5 s later; every other calendar write revalidates them 1.5 s later.

## Global Constraints

- **Additive only.** New router, service, script, web module and hook. Existing response shapes unchanged; `/calendar` gains only a side-effect-free comparison. No source table, attribute or index changes; no infra release.
- **The web keeps working at every phase:** Phases A-B change nothing the web calls; Phase C ships with the flag `off`; with the flag `on`, any `/events` failure falls back to `/calendar`.
- **Kill switches (no code deploy):** mirror `EVENT_TABLE_NAME` removal (as today); endpoint `EVENTS_API=off` (the web then falls back); shadow `EVENTS_API_SHADOW=off`; web `VITE_EVENTS_READS=off` (Vercel env, redeploy) or per browser `localStorage.setItem('sm:events-reads','off')`. Never use `aws lambda update-function-configuration --environment Variables={...}` with one variable: it REPLACES the map. Use the console, or read, merge and write back.
- **Prod data:** only the `Event` table is written (by the mirror and by `reconcile_events.py --repair`). The compare script is read-only. Source tables are never written by this plan.
- **Privacy:** alerts and script output carry ids, counts and FIELD NAMES only, never participant names or texts.
- **Commit rules:** repo-local git identity is the `juandavid9611` noreply address (do not change it); commit messages end with a blank line and `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; commits land on `develop` (solo workflow); code and comments in English, Daniel-facing text in Spanish.
- **Verification gates (every phase):** full API suite green; for web phases `npm run lint`, `npm run build` and `npm test` green project-wide.

## Review Focus

1. `build_event`: the three new fields come from Calendar only, empty/malformed participants and blank texts are omitted (never `{}`/`None`/`""` stored), and the existing exact-dict tests still pass unchanged (Task 1).
2. `participate` refreshes exactly its calendar id, and a failing mirror never changes the RSVP result (Task 2).
3. `/events` tenant and workspace isolation: account from auth only, `account_id` filter on every query, forged or foreign cursors are 400, non-members and `team_owner` are 403, tournament accounts are 403 under `enforce` (Tasks 4-7).
4. The window is bounded (max 366 days) and comparisons are on normalized UTC ISO strings (Task 6).
5. The `/calendar` shadow never changes the response, never raises, runs at most once per 120 s per workspace and account, and alerts with field names only (Task 8).
6. Web adapter parity: for the same calendar event, `toCalendarItem(event)` gives the card the same `id`, numeric `start`, `title`, `location`, `description`, `color` and `participants` as `/calendar` (Task 10). Hooks are called unconditionally (rules of hooks); fallback covers every error.
7. The SWR revalidation of `/events` keys after every calendar write (Task 11).

## File Structure

| File | Responsibility |
|---|---|
| `api/core/events.py` (modify) | new fields in `EVENT_FIELDS` and `build_event`; `public_event`, `calendar_view`, `next_events_projection`, `diff_by_id` |
| `api/services/calendar_service.py` (modify) | `participate` refreshes the Event |
| `api/repositories/event_repo_ddb.py` (modify) | `list_by_workspace`, `page_by_workspace_window` |
| `api/services/event_list_service.py` (create) | window, cursor, page of public events |
| `api/api/events.py` (create) | `GET /events` |
| `api/services/event_reads.py` (modify) | `compare(...)` with a projection parameter |
| `api/services/calendar_events_shadow.py` (create) | `/calendar` vs Event shadow |
| `api/api/calendar.py`, `api/di.py`, `api/app.py` (modify) | wiring |
| `api/migrations/compare_events_api.py` (create) | read-only per-workspace comparison |
| `api/tests/...` | `test_events_core.py`, `test_event_hooks.py`, `finance/test_event_repo.py` (modify); `test_event_list_service.py`, `test_events_api.py`, `test_calendar_events_shadow.py`, `finance/test_compare_events_api.py` (create); `test_product_routes.py` (modify) |
| `web/src/utils/event-view.js`, `event-view.test.js` (create) | pure adapter, flag resolution, optimistic patch |
| `web/src/actions/events.js` (create) | `useGetUpcomingEvents` |
| `web/src/utils/axios.js`, `src/actions/calendar.js`, `src/sections/overview/app/view/overview-app-view.jsx`, `src/sections/overview/app/next-events.jsx` (modify) | endpoint, revalidation, wiring |
| `ARCHITECTURE.md`, `web/CLAUDE.md` (modify) | docs |

## Phases (each ships alone and can stop there)

| Phase | Ships | Tasks | User-visible? | Reversible by |
|---|---|---|---|---|
| A | Event carries description, color, participants; RSVP refreshes it; repair fills existing rows | 1, 2, 3 | no | revert (fields are harmless extra attributes) or remove `EVENT_TABLE_NAME` |
| B | `GET /events` + `/calendar` shadow + compare script | 4-9 | no (nothing calls `/events`) | `EVENTS_API=off`, `EVENTS_API_SHADOW=off` |
| C | Web hook behind `VITE_EVENTS_READS` (default off) + docs | 10-12 | no (flag off) | n/a; per-browser override to try it |
| D | Flag default on, after the gate | 13 | yes (same card, new source) | `VITE_EVENTS_READS=off` + redeploy, per-browser override, or revert |

Phase A must ship before B's shadow is meaningful (otherwise every event mismatches on the new fields).

---

## Phase A: Event carries what the card reads

### Task 1: `description`, `color`, `participants` in the pure core

**Files:** modify `api/core/events.py`, `api/tests/test_events_core.py`, `api/tests/finance/test_event_repo.py`.

- [ ] **Step 1: Failing tests.** Append to `api/tests/test_events_core.py`:

```python
# ── step 2 web reads: description, color, RSVP list (Calendar only) ──

def test_description_color_and_participants_come_from_the_calendar_only():
    item = build_event(Sources(cal(description="Traer peto", color="#00AB55", participants={"u1": "Ana", "u2": "Luis"}),
                               tour(description="tour text", color="#FF0000"), match()), NOW)
    assert item["description"] == "Traer peto" and item["color"] == "#00AB55"
    assert item["participants"] == {"u1": "Ana", "u2": "Luis"}


def test_empty_or_malformed_participants_and_blank_texts_are_omitted():
    for raw in ({}, None, ["u1"], "u1"):
        item = build_event(Sources(cal(participants=raw, description="", color=None)), NOW)
        assert not {"participants", "description", "color"} & item.keys()


def test_participant_names_are_kept_as_strings():
    item = build_event(Sources(cal(participants={"u1": None, "u2": "Luis"})), NOW)
    assert item["participants"] == {"u1": "", "u2": "Luis"}


def test_tour_only_and_match_only_events_have_no_rsvp_fields():
    for sources in (Sources(tour=tour(calendar_event_id=None)), Sources(match=match(calendar_event_id=None))):
        assert not {"participants", "description", "color"} & build_event(sources, NOW).keys()


def test_the_new_fields_are_compared_by_the_reconcile():
    assert {"description", "color", "participants"} <= set(EVENT_FIELDS)
    expected = [build_event(Sources(cal(participants={"u1": "Ana"})), NOW)]
    stored = [build_event(Sources(cal(participants={})), NOW)]
    assert compare(expected, stored)["different"] == [("cal_c1", {"participants": ({"u1": "Ana"}, None)})]
```

Append to `api/tests/finance/test_event_repo.py`:

```python
def test_upsert_removes_the_rsvp_fields_when_the_calendar_no_longer_has_them(repo):
    repo.upsert(match_event(participants={"u1": "Ana"}, color="#00AB55", description="Traer peto"))
    repo.upsert(match_event(synced_at=LATER))
    stored = repo.get("t1", "acc1")
    assert not {"participants", "color", "description"} & stored.keys()
```

- [ ] **Step 2:** Run `.venv/bin/python -m pytest tests/test_events_core.py tests/finance/test_event_repo.py -q`. Expect the new tests to FAIL (KeyError / not in EVENT_FIELDS).
- [ ] **Step 3: Implement.** In `api/core/events.py`:

```python
# Everything the mirror derives, compared by the reconcile (not `synced_at` or `created_at`).
EVENT_FIELDS = (
    "account_id", "origin", "type", "category", "title", "start_at", "end_at", "all_day", "workspace_id", "location",
    "scores", "opponent", "competition_id", "tour_id", "calendar_event_id", "club_match_id",
    # Step 2 web reads, from Calendar only: what the overview's next-events list shows.
    "description", "color", "participants",
)
```

Add next to `_scores`:

```python
def _participants(calendar: dict) -> dict[str, str] | None:
    """The RSVP list of a calendar event (user id -> name). None (omitted) when empty or malformed."""
    raw = calendar.get("participants")
    if not isinstance(raw, dict) or not raw:
        return None
    return {str(k): "" if v is None else str(v) for k, v in raw.items()}
```

In `build_event`, after `"club_match_id": m.get("id"),` add:

```python
        "description": _first(c.get("description")),
        "color": _first(c.get("color")),
        "participants": _participants(c),
```

(The final `{k: v ... if v is not None and v != ""}` filter already omits the None/blank values; `OPTIONAL_FIELDS` picks the three up automatically, so `EventRepo.upsert` removes them when they disappear. Update the module docstring's field list: "Calendar for scheduling (title, start, end, workspace, location, type) and the card fields (description, color, the RSVP list)".)

- [ ] **Step 4:** Run the two files, then the whole suite. Expect all green; `test_a_full_group_merges_the_three_sources` and `test_absent_values_are_omitted_never_none` pass unchanged (their `cal()` has `participants: {}` and no color/description).
- [ ] **Step 5:** Commit `feat(api): Event mirrors the calendar description, color and RSVP list`.

### Task 2: `participate` refreshes the Event

**Files:** modify `api/services/calendar_service.py`, `api/tests/test_event_hooks.py`.

- [ ] **Step 1: Failing tests.** In `api/tests/test_event_hooks.py`, REPLACE `test_participate_does_not_refresh_the_event` with:

```python
def test_participate_refreshes_its_calendar_event_only():
    event = {"id": "c1", "account_id": ACC, "participants": {}, "tour_id": "tour_1"}
    svc, sync = calendar_service(events=[event], tours=[tour()])
    svc.participate("c1", ACC, {"sub": "u1", "name": "Ana"}, ParticipationRequest(value=True))
    assert sync.calls == [{"account_id": ACC, "calendar_ids": ["c1"], "tour_ids": [], "match_ids": []}]


def test_a_failing_mirror_never_changes_participate():
    event = {"id": "c1", "account_id": ACC, "participants": {}, "tour_id": "tour_1"}
    svc, _ = calendar_service(events=[event], tours=[tour()], sync=RecordingEventSync(fail=True))
    svc.participate("c1", ACC, {"sub": "u1", "name": "Ana"}, ParticipationRequest(value=True))
    assert svc.repo.get("c1", ACC)["participants"] == {"u1": "Ana"}


def test_participate_on_a_missing_event_refreshes_nothing():
    svc, sync = calendar_service()
    assert svc.participate("nope", ACC, {"sub": "u1", "name": "Ana"}, ParticipationRequest(value=True)) is None
    assert sync.calls == []
```

- [ ] **Step 2:** Run `.venv/bin/python -m pytest tests/test_event_hooks.py -q`; expect the first test to FAIL.
- [ ] **Step 3: Implement.** In `CalendarService.participate`, directly after

```python
        self.repo.update(
            calendar_event_id,
            account_id,
            {"participants": participants}
        )
```

add

```python
        # The RSVP list is mirrored on the Event (GET /events, the overview's next-events list). Best-effort.
        self._refresh_event(account_id, calendar_ids=[calendar_event_id])
```

(Before the tour block on purpose: Event does not carry `bookers`, so a later tour failure must not skip the refresh.)

- [ ] **Step 4:** Run the whole suite; green.
- [ ] **Step 5:** Commit `feat(api): an RSVP refreshes its Event`.

### Task 3: Ship Phase A and fill existing rows (controller; Event-only writes, authorized)

- [ ] Push `develop`; watch the API deploy on dev (GitHub Actions). Do one RSVP on dev and check CloudWatch for `event sync failed` (expect none).
- [ ] Dev: from the main checkout, export `CALENDAR_TABLE_NAME`, `TOUR_TABLE_NAME`, `CLUB_MATCH_TABLE_NAME`, `EVENT_TABLE_NAME` (dev names) in the shell; `cd api && .venv/bin/python migrations/reconcile_events.py`. Expect `different N` with `fields=['color', 'description', 'participants']` (subsets) and no other field names. Then `--repair`; expect "No drift."
- [ ] Release to `main` (prod deploy). Prod: export the prod names (none may contain `-dev-`), run the reconcile (read the field names: only the three new ones are expected), `--repair`, re-run until "No drift." Record the counts for the owner.
- [ ] If any OTHER field shows up as different, stop and report: that is pre-existing drift, not this phase.

---

## Phase B: `GET /events`, the shadow and the compare script

### Task 4: Workspace queries in `EventRepo`

**Files:** modify `api/repositories/event_repo_ddb.py`, `api/tests/finance/test_event_repo.py`.

- [ ] **Step 1: Failing tests** (append):

```python
def ws_event(event_id, start, account_id="acc1", workspace_id="ws1"):
    return match_event(event_id=event_id, account_id=account_id, start=start, workspace_id=workspace_id)


def test_page_by_workspace_window_is_bounded_ordered_paginated_and_tenant_scoped(repo):
    for i, day in enumerate(("01", "02", "03", "04")):
        repo.upsert(ws_event(f"t{i}", f"2026-12-{day}T15:00:00+00:00"))
    repo.upsert(ws_event("foreign", "2026-12-02T16:00:00+00:00", account_id="acc2"))
    repo.upsert(ws_event("other_ws", "2026-12-02T17:00:00+00:00", workspace_id="ws2"))
    since, until = "2026-12-02T00:00:00+00:00", "2026-12-31T00:00:00+00:00"
    seen, key = [], None
    for _ in range(10):
        items, key = repo.page_by_workspace_window("ws1", "acc1", since, until, limit=1, start_key=key)
        seen += [i["id"] for i in items]
        if not key:
            break
    assert seen == ["t1", "t2", "t3"]


def test_list_by_workspace_skips_other_accounts_and_events_without_a_start(repo):
    repo.upsert(ws_event("t1", "2026-12-01T15:00:00+00:00"))
    repo.upsert(ws_event("foreign", "2026-12-01T15:00:00+00:00", account_id="acc2"))
    no_start = ws_event("t2", "2026-12-01T15:00:00+00:00")
    del no_start["start_at"]
    repo.upsert(no_start)
    assert [i["id"] for i in repo.list_by_workspace("ws1", "acc1")] == ["t1"]
```

- [ ] **Step 2:** Run; FAIL (no such methods).
- [ ] **Step 3: Implement.** In `event_repo_ddb.py` change the import to `from boto3.dynamodb.conditions import Attr, Key` and add to `EventRepo`:

```python
    def list_by_workspace(self, workspace_id: str, account_id: str) -> list[dict[str, Any]]:
        """Every event of one workspace that has a start (the index skips the others); this account's only."""
        return query_all(
            self._table, IndexName="workspace_start_index",
            KeyConditionExpression=Key("workspace_id").eq(workspace_id),
            FilterExpression=Attr("account_id").eq(account_id),
        )

    def page_by_workspace_window(self, workspace_id: str, account_id: str, since: str, until: str, *, limit: int,
                                 start_key: dict[str, Any] | None = None):
        """One page of a workspace's events with `start_at` in [since, until], oldest first, this account's only.
        Returns (items, last_key); last_key is None on the last page. A page can be empty and still have a
        last_key (the account filter runs after the limit)."""
        kwargs: dict[str, Any] = dict(
            IndexName="workspace_start_index",
            KeyConditionExpression=Key("workspace_id").eq(workspace_id) & Key("start_at").between(since, until),
            FilterExpression=Attr("account_id").eq(account_id),
            Limit=limit,
        )
        if start_key:
            kwargs["ExclusiveStartKey"] = start_key
        resp = self._table.query(**kwargs)
        return resp.get("Items", []), resp.get("LastEvaluatedKey")
```

- [ ] **Step 4:** Run; green. **Step 5:** Commit `feat(api): EventRepo workspace window queries`.

### Task 5: Pure views and projections in `core/events.py`

**Files:** modify `api/core/events.py`, `api/tests/test_events_core.py`.

- [ ] **Step 1: Failing tests.** Extend the import at the top of `tests/test_events_core.py` with `calendar_view, diff_by_id, next_events_projection, public_event`, then append:

```python
# ── GET /events views ────────────────────────────────────────────────

def test_public_event_hides_the_tenant_sync_fields_and_foreign_attributes():
    item = {**build_event(Sources(cal(participants={"u1": "Ana"}), tour(), match()), NOW),
            "created_at": NOW, "archived": True}
    out = public_event(item)
    assert not {"account_id", "synced_at", "created_at", "archived"} & out.keys()
    assert out["id"] == "t1" and out["calendar_event_id"] == "c1" and out["participants"] == {"u1": "Ana"}


def test_public_event_turns_decimals_into_numbers():
    out = public_event({"id": "t1", "scores": {"home": Decimal("2"), "away": Decimal("0")}})
    assert out == {"id": "t1", "scores": {"home": 2, "away": 0}}


def test_an_event_and_its_calendar_item_project_the_same_for_next_events():
    calendar_item = {"id": "c1", "title": "vs Rojos", "start": Decimal(START_MS), "end": Decimal(END_MS),
                     "location": "Cancha 1", "description": "Traer peto", "color": "#00AB55",
                     "participants": {"u1": "Ana"}, "group": "ws1", "tourId": "t1"}
    event = build_event(Sources(cal(description="Traer peto", color="#00AB55", participants={"u1": "Ana"}),
                                tour(), match()), NOW)
    assert next_events_projection([calendar_item]) == next_events_projection([calendar_view(event)])


def test_calendar_view_carries_only_paired_ids():
    view = calendar_view(build_event(Sources(cal()), NOW))  # cal() points at t1/m1, which are not paired here
    assert view["id"] == "c1" and view["tourId"] is None and view["clubMatchId"] is None
    assert view["participants"] == {}


def test_next_events_projection_normalizes_blanks_and_drops_items_without_a_start():
    rows = next_events_projection([{"id": "c1", "start": "2025-11-24T11:00:00", "description": "", "participants": None},
                                   {"id": "c2", "start": None}])
    assert rows == [{"id": "c1", "title": None, "start": "2025-11-24T16:00:00+00:00", "location": None,
                     "description": None, "color": None, "participants": {}}]


def test_diff_by_id_reports_ids_and_field_names_only():
    left = [{"id": "a", "title": "x", "color": "1"}, {"id": "b", "title": "y"}]
    right = [{"id": "a", "title": "x", "color": "2"}, {"id": "c", "title": "z"}]
    assert diff_by_id(left, right) == {"missing": ["b"], "extra": ["c"], "different": [("a", ["color"])]}
```

- [ ] **Step 2:** Run; FAIL (ImportError).
- [ ] **Step 3: Implement.** Append to `api/core/events.py`:

```python
# ── Read views (GET /events, the /calendar shadow, compare_events_api.py) ──

# What GET /events returns of an Event: what the mirror derives minus the tenant. Never the sync timestamps or the
# attributes the mirror does not own (for example `archived`).
PUBLIC_FIELDS = ("id",) + tuple(f for f in EVENT_FIELDS if f != "account_id")

# The fields of a calendar item the overview's next-events list reads (web sections/overview/app/next-events.jsx).
NEXT_EVENTS_FIELDS = ("id", "title", "start", "location", "description", "color", "participants")


def public_event(item: dict[str, Any]) -> dict[str, Any]:
    return {f: _plain(item[f]) for f in PUBLIC_FIELDS if item.get(f) is not None}


def calendar_view(event: dict[str, Any]) -> dict[str, Any]:
    """An Event in the shape of a GET /calendar item (the fields the web list screens read). `tourId` and
    `clubMatchId` are the PAIRED ids only: a one-sided pointer of the calendar item is not carried."""
    return {
        "id": event.get("calendar_event_id"),
        "title": event.get("title"),
        "start": event.get("start_at"),
        "end": event.get("end_at"),
        "allDay": bool(event.get("all_day")),
        "group": event.get("workspace_id"),
        "location": event.get("location"),
        "description": event.get("description"),
        "color": event.get("color"),
        "category": event.get("category"),
        "tourId": event.get("tour_id"),
        "clubMatchId": event.get("club_match_id"),
        "participants": _plain(event.get("participants") or {}),
    }


def _blank(value: Any) -> Any:
    return None if value is None or value == "" else value


def next_events_projection(items: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Calendar-shaped items reduced to what next-events reads, normalized so both sources compare equal: the start
    as UTC ISO with whole seconds, blank texts as None, participants as a plain map of strings. Items with no
    readable start are left out (the Event index does not hold them and next-events never shows them)."""
    out = []
    for item in items:
        start = to_utc_iso(item.get("start"))
        if start is None:
            continue
        raw = item.get("participants")
        out.append({
            "id": item.get("id"),
            "title": _blank(item.get("title")),
            "start": start,
            "location": _blank(item.get("location")),
            "description": _blank(item.get("description")),
            "color": _blank(item.get("color")),
            "participants": {str(k): "" if v is None else str(v) for k, v in raw.items()}
            if isinstance(raw, dict) else {},
        })
    return sorted(out, key=lambda row: (row["start"], str(row["id"])))


def diff_by_id(left: Iterable[dict[str, Any]], right: Iterable[dict[str, Any]]) -> dict[str, list]:
    """Rows keyed by `id`: missing on the right, extra on the right, and the FIELD NAMES that differ (never values)."""
    a = {row["id"]: row for row in left}
    b = {row["id"]: row for row in right}
    different = []
    for row_id in sorted(a.keys() & b.keys(), key=str):
        fields = sorted(f for f in a[row_id].keys() | b[row_id].keys() if a[row_id].get(f) != b[row_id].get(f))
        if fields:
            different.append((row_id, fields))
    return {"missing": sorted(a.keys() - b.keys(), key=str), "extra": sorted(b.keys() - a.keys(), key=str),
            "different": different}
```

- [ ] **Step 4:** Run; green. **Step 5:** Commit `feat(api): Event read views for GET /events and the calendar shadow`.

### Task 6: `EventListService`

**Files:** create `api/services/event_list_service.py`, `api/tests/test_event_list_service.py`.

- [ ] **Step 1: Failing tests:**

```python
"""EventListService: window, cursor and tenant scoping of GET /events (fake repo, no AWS)."""
import base64
import json

import pytest

from services.event_list_service import EventListService, InvalidQuery, decode_cursor, encode_cursor, window

SINCE = "2026-11-25T05:00:00+00:00"


class FakeRepo:
    def __init__(self, pages=None):
        self.pages, self.calls = list(pages or [([], None)]), []

    def page_by_workspace_window(self, workspace_id, account_id, since, until, *, limit, start_key=None):
        self.calls.append({"workspace_id": workspace_id, "account_id": account_id, "since": since, "until": until,
                           "limit": limit, "start_key": start_key})
        return self.pages.pop(0)


def test_returns_public_items_and_an_opaque_cursor_that_round_trips():
    last = {"id": "t2", "workspace_id": "ws1", "start_at": "2026-11-26T15:00:00+00:00"}
    repo = FakeRepo([([{"id": "t1", "account_id": "acc1", "synced_at": "x", "title": "vs Rojos"}], last),
                     ([], None)])
    svc = EventListService(repo)
    page = svc.list_workspace("acc1", "ws1", since="2026-11-25T00:00:00-05:00", limit=1)
    assert page["items"] == [{"id": "t1", "title": "vs Rojos"}] and page["next_cursor"]
    assert repo.calls[0]["since"] == SINCE and repo.calls[0]["account_id"] == "acc1"
    second = svc.list_workspace("acc1", "ws1", since="2026-11-25T00:00:00-05:00", limit=1, cursor=page["next_cursor"])
    assert repo.calls[1]["start_key"] == last and second == {"items": [], "next_cursor": None}


def raw_cursor(key):
    return base64.urlsafe_b64encode(json.dumps(key).encode()).decode()


def test_default_until_is_366_days_after_since():
    assert window(SINCE, None) == (SINCE, "2027-11-26T05:00:00+00:00")


def test_explicit_window_and_its_limits():
    assert window(SINCE, "2026-12-01T00:00:00Z") == (SINCE, "2026-12-01T00:00:00+00:00")
    for since, until in (("nope", None), (SINCE, "nope"), (SINCE, "2026-11-01T00:00:00Z"),
                         (SINCE, "2028-01-01T00:00:00Z")):
        with pytest.raises(InvalidQuery):
            window(since, until)


@pytest.mark.parametrize("key", [
    {"id": "t1", "workspace_id": "ws2", "start_at": "2026-11-26T00:00:00+00:00"},  # another workspace
    {"id": "t1", "workspace_id": "ws1", "start_at": "2020-01-01T00:00:00+00:00"},  # outside the window
    {"id": "t1", "workspace_id": "ws1", "start_at": "2026-11-26T00:00:00+00:00", "account_id": "x"},  # extra key
    {"id": 1, "workspace_id": "ws1", "start_at": "2026-11-26T00:00:00+00:00"},  # not a string
])
def test_foreign_or_forged_cursors_are_refused(key):
    with pytest.raises(InvalidQuery):
        decode_cursor(raw_cursor(key), workspace_id="ws1", since=SINCE, until="2027-11-26T05:00:00+00:00")


def test_our_own_cursor_decodes_to_the_start_key():
    key = {"id": "t1", "workspace_id": "ws1", "start_at": "2026-11-26T00:00:00+00:00"}
    assert decode_cursor(encode_cursor(key), workspace_id="ws1", since=SINCE,
                         until="2027-11-26T05:00:00+00:00") == key


def test_garbage_cursor_is_refused():
    with pytest.raises(InvalidQuery):
        decode_cursor("%%%not-base64", workspace_id="ws1", since=SINCE, until="2027-11-26T05:00:00+00:00")
```

- [ ] **Step 2:** Run; FAIL (module missing).
- [ ] **Step 3: Implement** `api/services/event_list_service.py`:

```python
"""The club's events from the Event read model, for the web (GET /events). Read-only, tenant- and workspace-scoped.

The sources (Calendar, Tour, ClubMatch) stay canonical; this only lists what the mirror derived."""
import base64
import binascii
import json
from datetime import datetime, timedelta
from typing import Any

from core.events import public_event, to_utc_iso

MAX_WINDOW = timedelta(days=366)
_CURSOR_KEYS = {"id", "workspace_id", "start_at"}  # the table key plus the workspace_start_index keys


class InvalidQuery(ValueError):
    """A malformed date, window or cursor (HTTP 400)."""


def window(since: str, until: str | None) -> tuple[str, str]:
    """The [since, until] bounds as UTC ISO strings (the format `start_at` is stored in, so they compare as text)."""
    start = to_utc_iso(since)
    if start is None:
        raise InvalidQuery("since must be an ISO-8601 date or instant.")
    try:
        longest = (datetime.fromisoformat(start) + MAX_WINDOW).isoformat()
    except OverflowError as exc:
        raise InvalidQuery("since is out of range.") from exc
    if until is None:
        return start, longest
    end = to_utc_iso(until)
    if end is None or end < start:
        raise InvalidQuery("until must be an ISO-8601 instant not before since.")
    if end > longest:
        raise InvalidQuery("The window is at most 366 days.")
    return start, end


def encode_cursor(key: dict[str, Any] | None) -> str | None:
    if not key:
        return None
    raw = json.dumps({k: str(key[k]) for k in sorted(_CURSOR_KEYS)}, separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str | None, *, workspace_id: str, since: str, until: str) -> dict[str, str] | None:
    """The DynamoDB start key a cursor names. Refused unless it is exactly our key, for this workspace, inside the
    window (a client can never page into another workspace or account: the query also filters the account)."""
    if not cursor:
        return None
    try:
        key = json.loads(base64.urlsafe_b64decode((cursor + "=" * (-len(cursor) % 4)).encode()).decode())
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise InvalidQuery("Invalid cursor.") from exc
    if (not isinstance(key, dict) or set(key) != _CURSOR_KEYS
            or not all(isinstance(v, str) for v in key.values())
            or key["workspace_id"] != workspace_id or not since <= key["start_at"] <= until):
        raise InvalidQuery("Invalid cursor.")
    return key


class EventListService:
    def __init__(self, repo) -> None:
        self._repo = repo

    def list_workspace(self, account_id: str, workspace_id: str, *, since: str, until: str | None = None,
                       limit: int = 100, cursor: str | None = None) -> dict[str, Any]:
        start, end = window(since, until)
        start_key = decode_cursor(cursor, workspace_id=workspace_id, since=start, until=end)
        items, last_key = self._repo.page_by_workspace_window(workspace_id, account_id, start, end,
                                                              limit=limit, start_key=start_key)
        return {"items": [public_event(i) for i in items], "next_cursor": encode_cursor(last_key)}
```

- [ ] **Step 4:** Run; green (`2026-11-25T05:00:00+00:00` + 366 days = `2027-11-26T05:00:00+00:00`). **Step 5:** Commit `feat(api): EventListService (window, cursor, tenant scope)`.

### Task 7: `GET /events` router, DI, app, product classification

**Files:** create `api/api/events.py`, `api/tests/test_events_api.py`; modify `api/di.py`, `api/app.py`, `api/tests/test_product_routes.py`.

- [ ] **Step 1: Failing tests** `api/tests/test_events_api.py`:

```python
"""GET /events: wiring, auth, validation and error mapping. The service is a fake (no AWS)."""
from unittest import mock

import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient

from core.product import CLUB, TOURNAMENT
from services.event_list_service import InvalidQuery

ACC = "acc1"
Q = {"workspace_id": "ws1", "since": "2026-11-25T05:00:00Z"}


class FakeEvents:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.calls = result or {"items": [], "next_cursor": None}, error, []

    def list_workspace(self, account_id, workspace_id, **kwargs):
        self.calls.append((account_id, workspace_id, kwargs))
        if self.error:
            raise self.error
        return self.result


class FakeAccountSvc:
    def __init__(self, account):
        self.account = account

    def get(self, account_id):
        return self.account


def no_access():
    raise HTTPException(status_code=403, detail="User does not have access to workspace ws1")


def build(svc, workspace_role="user", account=None, guarded=False):
    with mock.patch("requests.get") as fake_get:
        fake_get.return_value.json.return_value = {"keys": []}
        import auth
        import di
        from api import events
    app = FastAPI()
    deps = [Depends(auth.RequireProduct(CLUB, soft=True))] if guarded else []
    app.include_router(events.router, dependencies=deps)
    app.dependency_overrides[di.get_event_list_service] = lambda: svc
    app.dependency_overrides[auth.get_current_user] = lambda: {"sub": "u1"}
    app.dependency_overrides[auth.get_account_id] = lambda: ACC
    app.dependency_overrides[auth.get_account_role] = lambda: "user"
    app.dependency_overrides[auth.get_workspace_role] = no_access if workspace_role is None else (lambda: workspace_role)
    if account is not None:
        app.dependency_overrides[di.get_account_service] = lambda: FakeAccountSvc(account)
    return TestClient(app)


def test_passes_account_workspace_and_query_through():
    svc = FakeEvents({"items": [{"id": "t1"}], "next_cursor": "abc"})
    res = build(svc).get("/events", params={**Q, "until": "2026-12-01T00:00:00Z", "limit": 5, "cursor": "c"})
    assert res.status_code == 200 and res.json() == {"items": [{"id": "t1"}], "next_cursor": "abc"}
    assert svc.calls == [(ACC, "ws1", {"since": Q["since"], "until": "2026-12-01T00:00:00Z", "limit": 5,
                                       "cursor": "c"})]


def test_client_cannot_spoof_the_account():
    svc = FakeEvents()
    assert build(svc).get("/events", params={**Q, "account_id": "evil"}).status_code == 200
    assert svc.calls[0][0] == ACC


@pytest.mark.parametrize("role", ["user", "coach", "admin"])
def test_every_workspace_member_can_list(role):
    assert build(FakeEvents(), workspace_role=role).get("/events", params=Q).status_code == 200


@pytest.mark.parametrize("role", ["team_owner", None])
def test_team_owner_and_non_members_are_refused(role):
    svc = FakeEvents()
    assert build(svc, workspace_role=role).get("/events", params=Q).status_code == 403 and svc.calls == []


@pytest.mark.parametrize("params", [{"since": Q["since"]}, {"workspace_id": "ws1"}, {**Q, "limit": 0},
                                    {**Q, "limit": 201}])
def test_missing_or_out_of_range_params_are_refused(params):
    svc = FakeEvents()
    assert build(svc).get("/events", params=params).status_code in (403, 422) and svc.calls == []


def test_invalid_query_is_400():
    res = build(FakeEvents(error=InvalidQuery("Invalid cursor."))).get("/events", params=Q)
    assert res.status_code == 400 and res.json()["detail"] == "Invalid cursor."


def test_missing_service_is_503():
    assert build(None).get("/events", params=Q).status_code == 503


def test_club_guard_refuses_a_tournament_account_in_enforce_mode(monkeypatch):
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "enforce")
    svc = FakeEvents()
    res = build(svc, account={"id": ACC, "product": TOURNAMENT}, guarded=True).get("/events", params=Q)
    assert res.status_code == 403 and svc.calls == []


def test_get_event_list_service_switches(monkeypatch):
    import di
    monkeypatch.delenv("EVENT_TABLE_NAME", raising=False)
    assert di.get_event_list_service() is None
    monkeypatch.setenv("EVENT_TABLE_NAME", "t")
    monkeypatch.setenv("EVENTS_API", "OFF")
    assert di.get_event_list_service() is None
```

In `api/tests/test_product_routes.py` add `"/events"` to `CLUB_GUARDED`.

- [ ] **Step 2:** Run both files; FAIL.
- [ ] **Step 3: Implement** `api/api/events.py`:

```python
"""GET /events: a workspace's club events from the Event read model (step 2 web reads). Read-only.

The sources (Calendar, Tour, ClubMatch) stay canonical and every write still goes through their own routes."""
from fastapi import APIRouter, Depends, HTTPException, Query

from auth import WorkspacePermissionChecker, get_account_id
from di import get_event_list_service
from services.event_list_service import EventListService, InvalidQuery

router = APIRouter(prefix="/events", tags=["events"])
# Any member of the workspace (user, coach, admin). team_owner is a tournament role and is refused.
MEMBERS = WorkspacePermissionChecker(required_permissions=["user"])


@router.get("", dependencies=[Depends(MEMBERS)])
async def list_events(
    workspace_id: str = Query(...),
    since: str = Query(..., description="ISO-8601 date or instant: events starting at or after it"),
    until: str | None = Query(None, description="ISO-8601 instant; default and maximum: since + 366 days"),
    limit: int = Query(100, ge=1, le=200),
    cursor: str | None = Query(None),
    account_id: str = Depends(get_account_id),
    svc: EventListService | None = Depends(get_event_list_service),
):
    if svc is None:
        raise HTTPException(status_code=503, detail="Events are not available.")
    try:
        return svc.list_workspace(account_id, workspace_id, since=since, until=until, limit=limit, cursor=cursor)
    except InvalidQuery as exc:
        raise HTTPException(status_code=400, detail=str(exc))
```

In `api/di.py`, after `_event_repo_or_none`:

```python
def get_event_list_service():
    """GET /events. None (the route answers 503 and the web falls back to /calendar) when the Event table is not
    configured or EVENTS_API=off."""
    if os.environ.get("EVENTS_API", "").strip().lower() == "off":
        return None
    repo = _event_repo_or_none()
    if repo is None:
        return None
    from services.event_list_service import EventListService
    return EventListService(repo)
```

In `api/app.py`: `from api.events import router as events_router` with the other router imports, and `app.include_router(events_router, dependencies=CLUB_ONLY)` right after the `calendar_router` line.

- [ ] **Step 4:** Run the whole suite (the product-route test must pass with `/events` classified). **Step 5:** Commit `feat(api): GET /events (workspace window of the Event read model)`.

### Task 8: Shadow-compare `GET /calendar` with Event

**Files:** modify `api/services/event_reads.py`, `api/api/calendar.py`, `api/di.py`; create `api/services/calendar_events_shadow.py`, `api/tests/test_calendar_events_shadow.py`.

- [ ] **Step 1: Failing tests** `api/tests/test_calendar_events_shadow.py`:

```python
"""GET /calendar is compared with the workspace's Events (fields next-events reads). Served data never changes."""
from decimal import Decimal
from unittest import mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.calendar_events_shadow import CalendarEventsShadow
from services.event_reads import EventReads
from tests.test_event_reads import Clock

ACC = "acc1"
START_MS = 1764000000000  # 2025-11-24T16:00:00Z


def cal_item(**over):
    base = {"id": "c1", "title": "vs Rojos", "start": Decimal(START_MS), "location": "Cancha 1",
            "description": "Traer peto", "color": "#00AB55", "participants": {"u1": "Ana"}, "group": "ws1"}
    base.update(over)
    return base


def an_event(**over):
    base = {"id": "t1", "account_id": ACC, "calendar_event_id": "c1", "title": "vs Rojos",
            "start_at": "2025-11-24T16:00:00+00:00", "location": "Cancha 1", "description": "Traer peto",
            "color": "#00AB55", "participants": {"u1": "Ana"}, "workspace_id": "ws1"}
    base.update(over)
    return base


class FakeRepo:
    def __init__(self, events, fail=False):
        self.events, self.fail, self.calls = events, fail, 0

    def list_by_workspace(self, workspace_id, account_id):
        self.calls += 1
        if self.fail:
            raise RuntimeError("boom")
        return [e for e in self.events if e["workspace_id"] == workspace_id and e["account_id"] == account_id]


def shadow(events, mode="on", fail=False):
    clock, alerts = Clock(), []
    reads = EventReads(mode=lambda: "on", alert=lambda **kw: alerts.append(kw), clock=clock)
    repo = FakeRepo(events, fail=fail)
    return CalendarEventsShadow(reads, repo, mode=lambda: mode), repo, clock, alerts


def test_matching_sources_do_not_alert():
    sh, repo, clock, alerts = shadow([an_event(), an_event(id="t2", calendar_event_id=None, title="tour only")])
    sh.check(ACC, "ws1", [cal_item()])
    assert repo.calls == 1 and alerts == []


def test_a_mismatch_seen_twice_alerts_with_field_names_only():
    sh, _, clock, alerts = shadow([an_event(participants={})])
    sh.check(ACC, "ws1", [cal_item()])
    clock.now += 121
    sh.check(ACC, "ws1", [cal_item()])
    assert len(alerts) == 1 and alerts[0]["title"] == "Event read mismatch"
    assert alerts[0]["detail_fields"]["differing_fields"] == "participants"
    assert "Ana" not in repr(alerts[0])


def test_the_check_is_rate_limited_per_workspace():
    sh, repo, clock, _ = shadow([an_event()])
    sh.check(ACC, "ws1", [cal_item()])
    sh.check(ACC, "ws1", [cal_item()])
    assert repo.calls == 1


def test_off_no_workspace_or_a_failing_repo_never_raise_or_query():
    sh, repo, _, _ = shadow([an_event()], mode="off")
    sh.check(ACC, "ws1", [cal_item()])
    sh2, repo2, _, alerts = shadow([an_event()], fail=True)
    sh2.check(ACC, None, [cal_item()])
    sh2.check(ACC, "ws1", [cal_item()])
    assert repo.calls == 0 and repo2.calls == 1 and alerts[0]["title"] == "Event read failed"


class RecordingShadow:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def check(self, account_id, workspace_id, items):
        self.calls.append((account_id, workspace_id, [dict(i) for i in items]))
        if self.fail:
            raise RuntimeError("must not escape")


class FakeCalendar:
    def list_calendar_events(self, account_id, group=None):
        return [{"id": "c1", "title": "vs Rojos", "start": 1}]


def client(shadow_dep):
    with mock.patch("requests.get") as fake_get:
        fake_get.return_value.json.return_value = {"keys": []}
        import auth
        import di
        from api import calendar
    app = FastAPI()
    app.include_router(calendar.router)
    app.dependency_overrides[di.get_calendar_service] = lambda: FakeCalendar()
    app.dependency_overrides[di.get_calendar_events_shadow] = lambda: shadow_dep
    app.dependency_overrides[auth.get_account_id] = lambda: ACC
    app.dependency_overrides[auth.get_account_role] = lambda: "user"
    return TestClient(app)


def test_get_calendar_feeds_the_shadow_and_serves_the_same_items():
    rec = RecordingShadow()
    res = client(rec).get("/calendar", params={"workspace_id": "ws1"})
    assert res.json() == [{"id": "c1", "title": "vs Rojos", "start": 1}]
    assert rec.calls == [(ACC, "ws1", [{"id": "c1", "title": "vs Rojos", "start": 1}])]


def test_get_calendar_without_a_shadow_is_unchanged():
    assert client(None).get("/calendar", params={"workspace_id": "ws1"}).json()[0]["id"] == "c1"
```

(`CalendarEventsShadow.check` itself never raises; the route does not need a try. Do not add a test that the route swallows a raising shadow: the contract lives in the class.)

- [ ] **Step 2:** Run; FAIL.
- [ ] **Step 3: Implement.** In `api/services/event_reads.py` give `_shadow` a projection parameter and add a public entry point:

```python
    def compare(self, label: str, account_id: str, primary: list[dict[str, Any]],
                alternative_fn: Callable[[], list[dict[str, Any]]], *,
                project: Callable[[list[dict[str, Any]]], list[dict[str, Any]]]) -> None:
        """Shadow-compare an already served result with an alternative, through the same gate, confirmation and
        alerts as the insights shadow. Never raises."""
        try:
            self._shadow(label, account_id, primary, alternative_fn, project)
        except Exception:  # noqa: BLE001 - the shadow path must never break the request
            logger.warning("event shadow failed label=%s account=%s", label, account_id, exc_info=True)
```

and change the signature and first line of the comparison in `_shadow`:

```python
    def _shadow(self, label, account_id, primary, alternative_fn, project=projection) -> None:
        ...
            left, right = project(primary), project(alternative_fn())
```

(Existing callers pass no `project`, so the insights shadow is unchanged; `tests/test_event_reads.py` must stay green. The alert's `tours_size`/`events_size` field names are kept; for a `calendar_list:` label `tours_size` is the calendar list size: say so in ARCHITECTURE.md.)

Create `api/services/calendar_events_shadow.py`:

```python
"""Shadow comparison of GET /calendar with the Event read model (step 2 web reads).

EVENTS_API_SHADOW = on | off (unset or anything else means on). While on, GET /calendar?workspace_id=... also lists
the workspace's Events (at most once per 120 s per workspace and account per warm container, through EventReads'
gate) and compares the fields the overview's next-events list reads (`core.events.next_events_projection`).
A mismatch confirmed by a second check alerts `Event read mismatch` with label `calendar_list:<workspace>` and the
differing FIELD NAMES only. The served calendar items never change."""
import logging
import os
from typing import Any, Callable

from core.events import calendar_view, next_events_projection

logger = logging.getLogger(__name__)


def shadow_mode() -> str:
    return "off" if os.environ.get("EVENTS_API_SHADOW", "").strip().lower() == "off" else "on"


class CalendarEventsShadow:
    def __init__(self, reads, repo, *, mode: Callable[[], str] = shadow_mode) -> None:
        self._reads = reads
        self._repo = repo
        self._mode = mode

    def check(self, account_id: str, workspace_id: str | None, calendar_items: list[dict[str, Any]]) -> None:
        """Never raises."""
        if not workspace_id or self._mode() == "off":
            return
        try:
            self._reads.compare(
                f"calendar_list:{workspace_id}", account_id, calendar_items,
                lambda: [calendar_view(e) for e in self._repo.list_by_workspace(workspace_id, account_id)
                         if e.get("calendar_event_id")],
                project=next_events_projection,
            )
        except Exception:  # noqa: BLE001
            logger.warning("calendar events shadow failed", exc_info=True)
```

In `api/di.py` (after `get_event_list_service`):

```python
def get_calendar_events_shadow():
    """The GET /calendar vs Event shadow. None when the Event table is not configured (GET /calendar is then
    exactly as before)."""
    reads = get_event_reads()
    repo = _event_repo_or_none() if reads is not None else None
    if repo is None:
        return None
    from services.calendar_events_shadow import CalendarEventsShadow
    return CalendarEventsShadow(reads, repo)
```

In `api/api/calendar.py` change the import to `from di import get_calendar_events_shadow, get_calendar_service` and the list route to:

```python
@router.get("", dependencies=[Depends(PermissionChecker(required_permissions=['admin', 'user']))])
async def get_calendar(
    workspace_id: str = Query(None),
    account_id: str = Depends(get_account_id),
    svc: CalendarService = Depends(get_calendar_service),
    shadow=Depends(get_calendar_events_shadow),
):
    items = svc.list_calendar_events(account_id, group=workspace_id)
    if shadow is not None:
        shadow.check(account_id, workspace_id, items)  # compare only; never raises, never changes `items`
    return items
```

- [ ] **Step 4:** Run the new file, `tests/test_event_reads.py`, then the whole suite. **Step 5:** Commit `feat(api): shadow-compare GET /calendar with Event (EVENTS_API_SHADOW)`.

### Task 9: `compare_events_api.py` (read-only operator gate)

**Files:** create `api/migrations/compare_events_api.py`, `api/tests/finance/test_compare_events_api.py`.

- [ ] **Step 1: Failing test:**

```python
"""compare_events_api.py against the moto tables (no AWS)."""
import importlib
from unittest import mock

from repositories.ddb_session import calendar_table, event_table

with mock.patch("dotenv.load_dotenv"):  # never read a developer's real api/.env
    compare_script = importlib.import_module("migrations.compare_events_api")


def put_calendar(**over):
    item = {"id": "c1", "account_id": "acc1", "user_group": "ws1", "title": "vs Rojos",
            "event_start": 1764000000000, "color": "#00AB55", "participants": {"u1": "Ana"}}
    item.update(over)
    calendar_table().put_item(Item=item)


def put_event(**over):
    item = {"id": "cal_c1", "account_id": "acc1", "workspace_id": "ws1", "calendar_event_id": "c1",
            "title": "vs Rojos", "start_at": "2025-11-24T16:00:00+00:00", "color": "#00AB55",
            "participants": {"u1": "Ana"}, "origin": "calendar", "type": "other", "all_day": False}
    item.update(over)
    event_table().put_item(Item=item)


def test_matching_workspaces_exit_0(finance_db, capsys):
    put_calendar()
    put_event()
    assert compare_script.run(None) == 0
    assert "acc1/ws1: 1 calendar, 1 events, OK" in capsys.readouterr().out


def test_drift_exits_1_and_prints_field_names_not_values(finance_db, capsys):
    put_calendar()
    put_event(participants={"u2": "Luis"})
    assert compare_script.run(["acc1"]) == 1
    out = capsys.readouterr().out
    assert "c1 fields=['participants']" in out and "Luis" not in out and "Ana" not in out


def test_other_accounts_are_skipped_when_filtered(finance_db):
    put_calendar(account_id="acc2", id="c9")
    assert compare_script.run(["acc1"]) == 0


def test_mixed_environments_exit_2(finance_db, monkeypatch):
    monkeypatch.setenv("EVENT_TABLE_NAME", "sportsmanage-dev-Event")
    assert compare_script.run(None) == 2
```

(Verified: `finance_db` names the tables `test-<Construct>` (`test-Calendar`, `test-Event`), and `calendar_table()`/`event_table()` read the env var at call time, so setting only `EVENT_TABLE_NAME` to a `-dev-` name makes the two disagree and `run` exits 2 before touching any table.)

- [ ] **Step 2:** Run; FAIL.
- [ ] **Step 3: Implement** `api/migrations/compare_events_api.py`:

```python
#!/usr/bin/env python3
"""Compare, per workspace, what the overview's next-events list reads from GET /calendar and from GET /events.

Read-only. Prints the Calendar and Event table names first and exits 2 when they belong to different environments.
Exit 0 when every workspace matches, 1 when any differs. Prints ids and FIELD NAMES only, never names or texts.

    python migrations/compare_events_api.py                    # every account
    python migrations/compare_events_api.py --account <id> ... # only these accounts
"""
import argparse
import os
import sys
from collections import defaultdict

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.events import calendar_view, diff_by_id, next_events_projection, same_environment  # noqa: E402
from repositories.ddb_session import calendar_table, event_table  # noqa: E402
from repositories.event_repo_ddb import EventRepo  # noqa: E402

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


def as_calendar_item(raw: dict) -> dict:
    """The fields of a GET /calendar item that next-events reads (CalendarService._map_calendar_event renames)."""
    return {"id": raw.get("id"), "title": raw.get("title"), "start": raw.get("event_start"),
            "location": raw.get("event_location"), "description": raw.get("description"),
            "color": raw.get("color"), "participants": raw.get("participants")}


def run(account_ids: list[str] | None) -> int:
    cal_t, event_t = calendar_table(), event_table()
    print(f"Calendar table: {cal_t.name}")
    print(f"Event table: {event_t.name}")
    if not same_environment(cal_t.name, event_t.name):
        print("ABORT: the tables do not belong to the same environment. Check the environment variables.")
        return 2
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for raw in scan_all(cal_t, ConsistentRead=True):
        if raw.get("account_id") and raw.get("user_group") and (not account_ids or raw["account_id"] in account_ids):
            groups[(raw["account_id"], raw["user_group"])].append(as_calendar_item(raw))
    repo, failed = EventRepo(), 0
    for (account_id, workspace_id), items in sorted(groups.items()):
        events = [calendar_view(e) for e in repo.list_by_workspace(workspace_id, account_id)
                  if e.get("calendar_event_id")]
        diff = diff_by_id(next_events_projection(items), next_events_projection(events))
        clean = not (diff["missing"] or diff["extra"] or diff["different"])
        print(f"{account_id}/{workspace_id}: {len(items)} calendar, {len(events)} events, "
              f"{'OK' if clean else 'DIFFERS'}")
        if clean:
            continue
        failed += 1
        for event_id in diff["missing"][:SHOWN]:
            print(f"  MISSING in Event {event_id}")
        for event_id in diff["extra"][:SHOWN]:
            print(f"  EXTRA in Event {event_id}")
        for event_id, fields in diff["different"][:SHOWN]:
            print(f"  DIFFERENT {event_id} fields={fields}")
    print(f"{len(groups)} workspaces, {failed} differ")
    return 1 if failed else 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare next-events data from Calendar and Event (read-only)")
    parser.add_argument("--account", action="append", help="Only this account (repeatable)")
    sys.exit(run(parser.parse_args().account))


if __name__ == "__main__":
    main()
```

(A workspace whose calendar items all lack a start prints `0 calendar` after projection only in the diff, not in the counts; that is fine. Events in a workspace with no calendar item are not listed: only calendar-backed events can be served by the card.)

- [ ] **Step 4:** Run; green; full suite green. **Step 5:** Commit `feat(api): compare_events_api.py (read-only next-events parity gate)`.

### Task 9b: Ship Phase B (controller)

- [ ] Push `develop`; on dev call `GET /events?workspace_id=<ws>&since=<today ISO>` with a dev token (expect 200 and items ascending by `start_at`), and `GET /calendar?workspace_id=<ws>` a few times; CloudWatch should show `event read matches label=calendar_list:<ws>` and no `Event read mismatch`.
- [ ] Dev: `cd api && .venv/bin/python migrations/compare_events_api.py` with `CALENDAR_TABLE_NAME` and `EVENT_TABLE_NAME` exported (both `-dev-`); expect exit 0.
- [ ] Release to `main`; prod: same script (no `-dev-` names). Expect exit 0. Any `DIFFERENT` must be explained (known differences below) or repaired (`reconcile_events.py --repair`) before Phase D.

---

## Phase C: the web hook behind a flag

### Task 10: Pure adapter, flag resolution, optimistic patch (`node --test`)

**Files:** create `web/src/utils/event-view.js`, `web/src/utils/event-view.test.js`.

- [ ] **Step 1: Failing test** `web/src/utils/event-view.test.js`:

```js
import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import {
  toCalendarItem,
  toCalendarItems,
  startOfLocalDayIso,
  eventsReadsEnabled,
  patchEventParticipation,
} from './event-view.js';
/* eslint-enable import/extensions */

// A real-shaped pair: the GET /calendar item and the GET /events item the mirror builds from it.
const CALENDAR_ITEM = {
  id: 'c1',
  title: 'vs Rojos',
  start: 1764000000000,
  end: 1764007200000,
  location: 'Cancha 1',
  description: 'Traer peto',
  color: '#00AB55',
  participants: { u1: 'Ana' },
  group: 'ws1',
  tourId: 't1',
  clubMatchId: 'm1',
  allDay: false,
  category: 'match',
};
const EVENT = {
  id: 't1',
  origin: 'calendar',
  type: 'match',
  category: 'match',
  title: 'vs Rojos',
  start_at: '2025-11-24T16:00:00+00:00',
  end_at: '2025-11-24T18:00:00+00:00',
  all_day: false,
  workspace_id: 'ws1',
  location: 'Cancha 1',
  description: 'Traer peto',
  color: '#00AB55',
  participants: { u1: 'Ana' },
  tour_id: 't1',
  calendar_event_id: 'c1',
  club_match_id: 'm1',
};
const NEXT_EVENTS_FIELDS = ['id', 'title', 'start', 'location', 'description', 'color', 'participants'];

test('an Event gives next-events exactly what the calendar item gives it', () => {
  const item = toCalendarItem(EVENT);
  NEXT_EVENTS_FIELDS.forEach((field) => assert.deepEqual(item[field], CALENDAR_ITEM[field], field));
  assert.equal(typeof item.start, 'number'); // next-events compares start >= Date
  assert.equal(item.textColor, '#00AB55');
});

test('absent optional fields become safe defaults', () => {
  const item = toCalendarItem({ id: 'cal_c2', calendar_event_id: 'c2', start_at: '2025-11-24T16:00:00+00:00' });
  assert.equal(item.title, '');
  assert.deepEqual(item.participants, {});
  assert.equal(item.description, null);
  assert.equal(item.end, null);
});

test('only calendar-backed events with a start are listed, sorted by start', () => {
  const later = { ...EVENT, calendar_event_id: 'c3', start_at: '2025-12-01T16:00:00+00:00' };
  const tourOnly = { ...EVENT, id: 't9', calendar_event_id: undefined };
  const noStart = { ...EVENT, calendar_event_id: 'c4', start_at: undefined };
  assert.deepEqual(
    toCalendarItems([later, tourOnly, EVENT, noStart]).map((e) => e.id),
    ['c1', 'c3']
  );
});

test('start of the local day is an ISO instant at local midnight', () => {
  const iso = startOfLocalDayIso(new Date(2026, 10, 25, 15, 30));
  const back = new Date(iso);
  assert.equal(back.getHours(), 0);
  assert.equal(back.getDate(), 25);
});

test('flag: override wins, then env, default off; anything else is ignored', () => {
  assert.equal(eventsReadsEnabled(undefined, null), false);
  assert.equal(eventsReadsEnabled('on', null), true);
  assert.equal(eventsReadsEnabled('ON ', null), true);
  assert.equal(eventsReadsEnabled('on', 'off'), false);
  assert.equal(eventsReadsEnabled('off', 'on'), true);
  assert.equal(eventsReadsEnabled('yes', 'maybe'), false);
});

test('optimistic participation patch adds and removes only the current user', () => {
  const user = { id: 'u2', displayName: 'Luis' };
  const [added] = patchEventParticipation([EVENT], 'c1', user, true);
  assert.deepEqual(added.participants, { u1: 'Ana', u2: 'Luis' });
  const [removed] = patchEventParticipation([added], 'c1', user, false);
  assert.deepEqual(removed.participants, { u1: 'Ana' });
  assert.deepEqual(patchEventParticipation([EVENT], 'other', user, true), [EVENT]);
  assert.equal(patchEventParticipation(undefined, 'c1', user, true), undefined);
  assert.deepEqual(EVENT.participants, { u1: 'Ana' }); // inputs are not mutated
});
```

- [ ] **Step 2:** From `web/`: `node --test src/utils/event-view.test.js`; FAIL (module missing).
- [ ] **Step 3: Implement** `web/src/utils/event-view.js` (no imports: it must run under plain Node):

```js
// Pure helpers for reading club events from GET /events (the Event read model) in the shape the screens already
// use for GET /calendar items. No imports: unit-tested with `node --test`.

// Event (GET /events item) -> calendar item (GET /calendar shape). `id` is the CALENDAR id: next-events posts it to
// /calendar/{id}/participate. `start`/`end` are epoch ms like /calendar (next-events compares start >= Date).
// tourId/clubMatchId are the paired ids only.
export function toCalendarItem(event) {
  const color = event.color ?? null;
  return {
    id: event.calendar_event_id,
    eventId: event.id,
    title: event.title ?? '',
    start: event.start_at ? Date.parse(event.start_at) : null,
    end: event.end_at ? Date.parse(event.end_at) : null,
    allDay: !!event.all_day,
    group: event.workspace_id ?? null,
    location: event.location ?? null,
    description: event.description ?? null,
    color,
    textColor: color,
    category: event.category ?? null,
    tourId: event.tour_id ?? null,
    clubMatchId: event.club_match_id ?? null,
    participants: event.participants ?? {},
  };
}

// Only calendar-backed events with a start (the set GET /calendar has), sorted by start like useGetEvents.
export function toCalendarItems(events) {
  return (events || [])
    .filter((event) => !!event.calendar_event_id && !!event.start_at)
    .map(toCalendarItem)
    .sort((a, b) => a.start - b.start);
}

// The `since` of the next-events window: local midnight today, as an ISO instant (what next-events filters on).
export function startOfLocalDayIso(now) {
  return new Date(now.getFullYear(), now.getMonth(), now.getDate()).toISOString();
}

const FLAG_VALUES = ['on', 'off'];

// VITE_EVENTS_READS: a per-browser override ('on'/'off') wins, then the env value, then the default (off).
export function eventsReadsEnabled(envValue, overrideValue, defaultValue = 'off') {
  const pick = [overrideValue, envValue, defaultValue]
    .map((value) => String(value ?? '').trim().toLowerCase())
    .find((value) => FLAG_VALUES.includes(value));
  return pick === 'on';
}

// Optimistic RSVP on cached GET /events items: add or remove the current user from one calendar event.
export function patchEventParticipation(events, calendarId, user, value) {
  if (!Array.isArray(events) || !user?.id) return events;
  return events.map((event) => {
    if (event.calendar_event_id !== calendarId) return event;
    const participants = { ...(event.participants || {}) };
    if (value) {
      participants[user.id] = participants[user.id] ?? user.displayName ?? user.name ?? '';
    } else {
      delete participants[user.id];
    }
    return { ...event, participants };
  });
}
```

- [ ] **Step 4:** `node --test src/utils/event-view.test.js` green; `npm run lint` green (fix only what ESLint flags in the new files).
- [ ] **Step 5:** Commit `feat(web): pure Event-to-calendar adapter and VITE_EVENTS_READS resolution`.

### Task 11: `useGetUpcomingEvents`, revalidation, wiring the card

**Files:** create `web/src/actions/events.js`; modify `web/src/utils/axios.js`, `web/src/actions/calendar.js`, `web/src/sections/overview/app/view/overview-app-view.jsx`, `web/src/sections/overview/app/next-events.jsx`.

- [ ] **Step 1:** In `web/src/utils/axios.js` `endpoints`, add after `calendar: '/calendar',`: `events: '/events',`.
- [ ] **Step 2:** In `web/src/actions/calendar.js` (keep everything else as is): add the import `import { patchEventParticipation } from 'src/utils/event-view';` and, after `const CALENDAR_ENDPOINT = endpoints.calendar;`:

```js
// GET /events (the Event read model) lists are refreshed after every calendar write. The Event index can trail the
// write by a moment, so they are revalidated shortly after instead of immediately.
const EVENTS_SETTLE_MS = 1500;
const isEventsKey = (key) => typeof key === 'string' && key.startsWith(`${endpoints.events}?`);

function revalidateEventLists() {
  setTimeout(() => mutate(isEventsKey), EVENTS_SETTLE_MS);
}
```

Call `revalidateEventLists();` right after the existing `mutate((key) => key.startsWith(CALENDAR_ENDPOINT));` line in `createEvent`, `updateEvent` and `deleteEvent`. Replace `participateEvent` with:

```js
// `user` (optional) lets the GET /events lists show the change at once, before the Event index catches up.
export async function participateEvent(eventId, value, workspaceId, user) {
  const data = { value };
  const url = workspaceId ? `${CALENDAR_ENDPOINT}/${eventId}/participate?workspace_id=${workspaceId}` : `${CALENDAR_ENDPOINT}/${eventId}/participate`;
  await axios.post(url, data);
  mutate((key) => key.startsWith(CALENDAR_ENDPOINT));
  if (user) {
    mutate(isEventsKey, (events) => patchEventParticipation(events, eventId, user, value), { revalidate: false });
  }
  revalidateEventLists();
}
```

(The existing callers in `calendar-form.jsx` pass three arguments and keep working.)

- [ ] **Step 3:** Create `web/src/actions/events.js`:

```js
import { useMemo } from 'react';
import useSWR from 'swr';

import axios, { endpoints } from 'src/utils/axios';
import { toCalendarItems, startOfLocalDayIso, eventsReadsEnabled } from 'src/utils/event-view';

import { useGetEvents } from './calendar';

// ----------------------------------------------------------------------

const EVENTS_ENDPOINT = endpoints.events;
const OVERRIDE_KEY = 'sm:events-reads'; // per-browser override: localStorage.setItem('sm:events-reads', 'on'|'off')
const PAGE_SIZE = 100;
const MAX_PAGES = 10;

const swrOptions = { revalidateIfStale: true, revalidateOnFocus: true, revalidateOnReconnect: true };

function readOverride() {
  try {
    return window.localStorage.getItem(OVERRIDE_KEY);
  } catch (error) {
    return null;
  }
}

export function isEventsReadsOn() {
  return eventsReadsEnabled(import.meta.env.VITE_EVENTS_READS, readOverride());
}

// Every page of one window (follows next_cursor). More than MAX_PAGES pages throws: the hook then falls back.
async function fetchAllPages(url) {
  const items = [];
  let cursor = null;
  for (let page = 0; page < MAX_PAGES; page += 1) {
    const pageUrl = cursor ? `${url}&cursor=${encodeURIComponent(cursor)}` : url;
    // eslint-disable-next-line no-await-in-loop
    const res = await axios.get(pageUrl);
    items.push(...(res.data?.items || []));
    cursor = res.data?.next_cursor;
    if (!cursor) return items;
  }
  throw new Error('Too many event pages');
}

// Upcoming events of a workspace (from local midnight today), in the GET /calendar item shape.
// VITE_EVENTS_READS on: GET /events (Event read model); off, or on any /events error: GET /calendar as before.
export function useGetUpcomingEvents(selectedWorkspace) {
  const on = isEventsReadsOn();
  const workspaceId = selectedWorkspace?.id;
  const since = startOfLocalDayIso(new Date());
  const key =
    on && workspaceId
      ? `${EVENTS_ENDPOINT}?workspace_id=${workspaceId}&since=${encodeURIComponent(since)}&limit=${PAGE_SIZE}`
      : null;

  const { data, isLoading, error, isValidating } = useSWR(key, fetchAllPages, swrOptions);
  const fallback = !on || !!error;
  const calendar = useGetEvents(fallback ? selectedWorkspace : null);

  return useMemo(() => {
    if (fallback) return { ...calendar, eventsSource: 'calendar' };
    const events = toCalendarItems(data);
    return {
      events,
      eventsLoading: isLoading,
      eventsError: error,
      eventsValidating: isValidating,
      eventsEmpty: !isLoading && !events.length,
      eventsSource: 'events',
    };
  }, [fallback, calendar, data, isLoading, error, isValidating]);
}
```

- [ ] **Step 4:** In `overview-app-view.jsx` replace the import `import { useGetEvents } from 'src/actions/calendar';` with `import { useGetUpcomingEvents } from 'src/actions/events';` and line 56 with `const { events } = useGetUpcomingEvents(isTournamentAccount ? null : selectedWorkspace);`. In `next-events.jsx`, change the call in `onToggleParticipation` to `await participateEvent(`${item.id}`, !userParticipates, selectedWorkspace?.id, user);` (`user` is already in scope from `useAuthContext()`).
- [ ] **Step 5:** From `web/`: `npm test`, `npm run lint`, `npm run build`. All green. With the flag unset the app makes exactly today's calls (the `/events` key is null).
- [ ] **Step 6:** Commit `feat(web): next-events can read GET /events (VITE_EVENTS_READS, default off)`.

### Task 12: Docs

**Files:** `ARCHITECTURE.md`, `web/CLAUDE.md`, optional `web/.env.example`.

- [ ] In ARCHITECTURE.md "Event": move `color`, `description` and `Calendar.participants` out of "Not mirrored" into the fields list (Calendar only; the RSVP snapshot is a derived copy, `Calendar.participants` stays canonical); note `participate` refreshes the Event. Add a subsection **"Web reads (`GET /events`)"**: route, params, auth (workspace member), tenant filter, cursor rules, 366-day window, 503 switch `EVENTS_API=off`; the `/calendar` shadow (`EVENTS_API_SHADOW`, label `calendar_list:<workspace>`, `tours_size` means calendar size there); `compare_events_api.py`; the web flag and its override; the known differences below.
- [ ] `web/CLAUDE.md` env table: `VITE_EVENTS_READS` = `on` | `off` (default off until Phase D, then on), per-browser override `localStorage['sm:events-reads']`. Add `VITE_EVENTS_READS=` to `web/.env.example` if that file lists the other VITE vars.
- [ ] Commit `docs: GET /events, the calendar shadow and VITE_EVENTS_READS`. Push `develop` (dev web build on Vercel, flag off).

---

## Phase D: the switch

### Task 13: Default the web flag to on (only after the gate)

**Gate (all automated, no human visual check needed):**
1. `reconcile_events.py` on prod: "No drift."
2. `compare_events_api.py` on prod: exit 0 (or every `DIFFERENT` explained as a known difference and accepted by the owner in writing).
3. CloudWatch: `event read matches label=calendar_list:` lines present for real workspaces and no `Event read mismatch` for a `calendar_list:` label for at least 7 days.
4. `npm test`, `npm run lint`, `npm run build` green.
5. Browser check with the override on dev (optional but recommended, Playwright MCP, needs a dev login): open the dev web, run `localStorage.setItem('sm:events-reads','on')`, reload the overview, assert a request to `/events?workspace_id=` returned 200 and the "next events" card renders the same number of items and titles as with the override `off` (compare the two snapshots). If no dev login is available, say so in the hand-off; gates 1-4 still stand.

- [ ] **Step 1:** In `web/src/utils/event-view.js` change the default: `export function eventsReadsEnabled(envValue, overrideValue, defaultValue = 'on')`; in the test replace the first assertion with `assert.equal(eventsReadsEnabled(undefined, null), true);` and add `assert.equal(eventsReadsEnabled(undefined, null, 'off'), false);`.
- [ ] **Step 2:** `npm test`, `npm run lint`, `npm run build`; commit `feat(web): next-events reads GET /events by default (VITE_EVENTS_READS=on)`; update the two docs sentences about the default; push `develop`; promote to prod on the usual path.
- [ ] **Step 3:** Watch for one day: API 5xx/4xx rate on `/events` (CloudWatch), Slack `Event read failed`/`Event sync failed`. Owner does the final visual check of the overview.
- [ ] **Way back:** set `VITE_EVENTS_READS=off` in Vercel (Production) and redeploy, or revert the commit; for one browser, `localStorage.setItem('sm:events-reads','off')`. The API side can be cut independently with `EVENTS_API=off` (the web then falls back to `/calendar` on the 503).

---

## Rollout (controller)

1. Phase A to dev, reconcile `--repair` on dev, then prod (Task 3). Report the counts.
2. Phase B to dev; dev checks and `compare_events_api.py`; prod release; prod script (Task 9b).
3. Phase C to dev and prod (flag off: no behavior change). Optional per-browser trial with the override.
4. Wait for the Phase D gate; ship Task 13; owner's visual check at the end.

## Known differences when the flag is on

- Instants are whole seconds (Event normalizes `start_at`); the card shows minutes, so nothing visible changes.
- When a calendar event's title, location or end is blank, Event falls back to the paired tour's value (step 2 precedence). The compare script and the shadow show these as `title`/`location` differences.
- The window is today (local midnight) to 366 days ahead; `/calendar` returned everything and the card filtered client-side. Events more than a year ahead are not shown.
- A workspace with more than 1000 upcoming events (10 pages of 100) falls back to `/calendar`.
- Right after a write, the list can be stale for a moment (GSI lag): the RSVP is patched optimistically and every list revalidates 1.5 s after a calendar write.
- `/events` requires workspace membership; `/calendar` only required an account role. A user browsing a workspace they are not a member of gets 403, and the hook falls back to `/calendar` (same data as today).
- `tourId`/`clubMatchId` in the adapter are paired ids only (the card does not read them).

## Risks and rollback

| Risk | Mitigation | Rollback |
|---|---|---|
| The RSVP refresh adds latency to `participate` (3 consistent reads + 1 update, plus a lineup resync of a linked match when `LINEUP_MIRROR=on`) | small items; RSVP traffic is low; the refresh never raises | remove `EVENT_TABLE_NAME` (whole mirror) or revert Task 2 |
| Existing Events lack the new fields until the repair runs | Phase A's repair runs before Phase B; the shadow and the script would show `participants`/`color`/`description` field names | `reconcile_events.py --repair` |
| Two near-simultaneous RSVPs can leave an older `participants` list on Event (read, then unconditional upsert; Calendar's own read-modify-write has the same race) | not redesigned; it shows as drift on the field name `participants` | `reconcile_events.py --repair` fixes it; Phase D must be gated on the shadow being quiet |
| A direct script write to Calendar (e.g. `delete_2025_calendar_events.py`) bypasses the mirror, now including RSVP lists | documented; reconcile with `--repair` after any such script | same |
| A mismatch reaches users after the switch | shadow + compare gate before; automatic fallback on errors; field-name-only alerts keep watching after the switch | `VITE_EVENTS_READS=off`, `EVENTS_API=off` |
| Tenant or workspace leak through `/events` | auth from dependencies only, `account_id` filter on every query, strict cursor validation, workspace membership gate, product guard; all tested | `EVENTS_API=off` |
| The shadow adds load to `GET /calendar` | at most one Event query per workspace and account per 120 s per container | `EVENTS_API_SHADOW=off` |
| SWR revalidation after RSVP misses the new keys | `isEventsKey` covers every `/events?` key; tested by build/lint only, so the Phase D browser check (gate 5) looks at it | flag off |

## Deferred / open (and why)

1. **Other screens on Event.** Calendar page (FullCalendar grid, filters, the edit form seeded from list items): next candidate, with a range-bounded `/events` per visible month, but it is an edit screen and needs `createTour` and the raw pointers; tours list, attendance, votation wizard, tour details (need `bookers`, images, content); club-match screens (need `lineup`). `matches-panel.jsx` and `tour-details-manual-bookers.jsx` only use `/calendar` to join `tourId`/`clubMatchId`, and `useGetCalendarEventLink` fans out one `/matches` call per tournament: a later `GET /events/{id}` (Event has `tour_id`, `club_match_id`, `competition_id`) would replace those joins cheaply.
2. **Writes through Event and Event as canonical** (spec section 6 "remove the old path"): RSVP into `Participation` (spec 4.2: one RSVP per person, then the Event snapshot of `participants` goes away), calendar/tour/match writes through one event service, stable `cal_`/`cm_` ids. Needs its own plan and the owner's OK for any prod write to existing tables.
3. **Removing `Calendar`, `Tour`, `ClubMatch`** or the `/calendar` list route: only after every reader moved and Event is canonical.
4. **Account-wide `GET /events`** (no `workspace_id`, on `account_start_index`, admin only): no consumer yet.
5. **`create_tour`, tour presentation fields, status, archived orphan tours** on Event: no consumer in this slice.
6. **Fixing `CalendarRepo.list_by_group` (full scan) and `list_all` (unpaginated)** for the screens that stay on `/calendar`: pre-existing, worth a small separate fix.
7. **Skipping the lineup resync on an RSVP refresh** (an `EventSync.refresh(..., lineups=False)` option): only if participate latency shows up.
8. **Pillars and the budget model:** out of scope.

## Self-Review (done while writing)

- **Brief coverage:** smallest user-visible slice (next-events), Event field additions and how they are mirrored without touching sources (Tasks 1-3), `/events` shape, roles, tenant, product guard, pagination and date bounds on `workspace_start_index` (Tasks 4-7), shadow vs the old endpoint on real traffic plus a scripted gate (Tasks 8-9), web hook behind `VITE_EVENTS_READS` with tests (Tasks 10-11), flag on behind an automated gate (Task 13), deferred list and risks.
- **Placeholders:** none in code steps.
- **Type consistency:** `EventRepo.page_by_workspace_window(workspace_id, account_id, since, until, *, limit, start_key)` -> `(items, last_key)`; `EventRepo.list_by_workspace(workspace_id, account_id)`; `EventListService.list_workspace(account_id, workspace_id, *, since, until, limit, cursor)`; `EventReads.compare(label, account_id, primary, alternative_fn, *, project)`; `CalendarEventsShadow.check(account_id, workspace_id, items)`; web `participateEvent(eventId, value, workspaceId, user?)` and `useGetUpcomingEvents(selectedWorkspace)` match across tasks and tests.
- **Not verified by running:** the code blocks were written against develop @ 58100f8 but not applied to a scratch copy; implementers must run every listed command and adjust literals (for example the default `until` date in Task 6) to what the code really produces.
