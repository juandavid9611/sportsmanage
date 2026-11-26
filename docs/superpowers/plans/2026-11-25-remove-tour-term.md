# Remove the term "tour": direct migration to one canonical `Event` model

**Status:** Plan for owner review (revised 2026-11-25 after the owner's decision: direct migration, no mirrors or shadow periods, fix forward) | **Slug:** `remove-tour-term` | **Base:** `develop @ 136ae5c` (clean)

**Goal:** a single canonical club `Event` (what `Tour`, `Calendar` and `ClubMatch` hold today: scheduling, RSVP list and bookers, scores, presentation fields, match opponent, competition and lineup), served by one API family `/events`. The term "tour" is gone from code, API, web, infra, docs and locale files. At the end the old tables `Tour`, `Calendar`, `ClubMatch`, the derived `Event` read-model table, and the superseded `PaymentRequest.tournament_id_index` are dropped.

**Unchanged:** `Participation` (per-person store, ids and `event_id` values unchanged), `ClubTournament` / `ClubRosterEntry` (Competition, RosterEntry), `TrainingSession`, every `Tournament*` entity (organizer product), `walktour` (library), the guided-tour onboarding feature (section 0, D9), pillars, the budget model, `Expense.tournament_id_index` (NOT superseded: Expense has no subject index).

**Releases:** R1 infra, R2 API (one code release: all reads and writes on the new model, old routes and names still accepted), M (the migration run, dev then prod, in a short write freeze), R3 web (right after M), R4 removes the old names, R5 drops the old tables and the index (separate, owner-confirmed). An opus review gates every release and the M runbook.

---

## 0. Decision log

| # | Decision | Why |
|---|---|---|
| D1 | **Term: Event** (UI "Evento(s)" in generic places; concrete "Partido"/"Entrenamiento" stay where they already are). API code: `Event*` (`EventService`, `EventRepo`, `core/events.py`). Web identifiers: `clubEvent` / `ClubEvent` / `club-event` (because JS already uses `event` everywhere for DOM and FullCalendar events; a `tour` -> `event` rename would shadow them). | One concept, matching the spec (`Event` replaces `Calendar`, `Tour`, `ClubMatch`) and the existing `GET /events`. The R2 rewrite deletes the read-model classes, so `Event*` names are free in the API. |
| D2 | **Storage: a NEW table, logical id `ClubEvent`** (env `CLUB_EVENT_TABLE_NAME`), created with all its GSIs in R1. Not the existing `Event` table. | The existing `Event` rows are derived and written by the live mirror until R2; a create-only copy cannot run into a table that already has those rows, and the old mirror would keep overwriting them. A new table can be created with 6 GSIs at once (the one-new-GSI-per-update limit only applies to existing tables), so there is one infra release. The derived `Event` table is dropped in R5. Never a logical-id rename of `Tour` (or any table). |
| D3 | **Ids are frozen at migration time with the rule the read model uses today:** tour id when a tour backs the event, else `cal_<calendar id>`, else `cm_<match id>`. They never change again (one record, no pairing). New events get `uuid4().hex`. | `Participation.event_id` already holds exactly these values (booker rows: tour id; lineup rows: the same rule via `event_id_for`), so Participation needs no rewrite. Existing ids that start with `tour_` are data and stay. |
| D4 | **Old ids keep resolving forever:** every event keeps `calendar_event_id` (legacy Calendar id) and, for matches, `club_match_id` (legacy ClubMatch id; for new matches, the event id itself). Sparse GSIs `calendar_index` and `match_index` resolve them. `EventRepo.resolve(id)` tries the event id, then `calendar_index`, then `match_index`. | The web, old bundles, Participation (`calendar_event_id`, lineup ids `lineup#<match id>#<entry>`) and shared links hold legacy ids. |
| D5 | **No dual-write. Safety net = exports + on-demand backups + PITR + a short write freeze (`EVENT_WRITES=frozen`) + create-only copy with a digest-guarded delta refresh + reconcile + scripted verification.** | The owner's decision. The freeze removes the only real race (old code writing the old tables while the copy runs). |
| D6 | **API surface after R4:** `/events` only (list, item CRUD, RSVP, bookers, images, lineup, competition filter). `/calendar`, `/tours` and `/club-tournaments/{id}/matches*` are served by legacy adapters from the new model in R2-R3 and deleted in R4. `/club-tournaments` (competition and roster) stays. | Fewest moving parts; the adapters let the old web bundle keep working during the window. |
| D7 | **Wire:** `/events` speaks snake_case (like today's `GET /events`): `id, workspace_id, type, category, title, start_at, end_at, all_day, location, description, color, participants, bookers, scores, opponent, competition_id, lineup, images, services, content, tags, publish, staff, calendar_event_id, club_match_id, created_at, updated_at`. `tourGuides` becomes `staff`. `createTour` disappears (every event has details: the code already always stores `create_tour: True` and always creates the tour, `calendar_service.py:59-76,218`). | Clean names; matches the existing Event wire. |
| D8 | **Calendar-to-match linking disappears:** a match IS an event (`type=match`, `competition_id`). During R2-R3 the legacy `PUT /calendar/{id}` with a `clubMatchId` link or unlink answers 409 with a clear message; R3 replaces the link UI with a competition picker on the event form. | Linking two records is meaningless with one record. Existing pairs are already one event after M. |
| D9 | **Guided-tour onboarding is NOT renamed** (`/users/{id}/tour-preferences`, `User.tour_preferences`, `PutTourPreferences.tourKey`, `markTourSeen`, `useGetTourPreferences`, `hasSeen(Invoice)Tour`, `tourHelpers`, `handleTourCallback`, `tour_invoice_*` keys, `localStorage['invoice-payment-tour-seen']`). Excluded by a stoplist. | It is the walktour feature (a different meaning), and `User.tour_preferences` is stored data. Open question 13.1. |
| D10 | **Historical docs are not rewritten** (`docs/superpowers/plans/**`, `docs/superpowers/specs/**`, `docs/plans/**`, `api/docs/**`, `docs/shared-dev-data-risk-matrix.md`). Living docs are (`ARCHITECTURE.md`, the four `CLAUDE.md`, `infra/scripts/dev_seed/README.md`, `docs/NAMING.md`). One-off historical scripts and logs move to `api/migrations/archive/` in R2 and are deleted in R5. | Dated plans record what was true. |
| D11 | **Dates:** the canonical `start_at`/`end_at` are ISO-8601 UTC (the existing `core.events.to_utc_iso` rule; match-only = all-day at midnight America/Bogota). Legacy adapters render `/calendar` `start`/`end` and `/tours` `available.startDate/endDate` as epoch milliseconds. Raw source formats survive only in the exports. | One format; the web already renders epoch ms from `GET /events` (`utils/event-view.js`); `votation_service._parse_start` accepts numbers. |
| D12 | **Field precedence when sources disagree** is today's read-model rule (scheduling from Calendar, then Tour, then ClubMatch; `scores` from Tour; `opponent`/`competition_id` from ClubMatch). The dry run lists every paired calendar/tour that disagrees (`divergent_*`), so the owner sees what will change on screen (for example a tour renamed directly via `PUT /tours`). | Same numbers and titles the overview and insights already show. |
| D14 | **Training titles are generated** (owner decision): `Entrenamiento <Weekday> <d> de <Month> de <yyyy> - <h:mm AM/PM>` in America/Bogota, regenerated when the start changes or an event becomes a training; a typed title is ignored everywhere. The copy moves a non-generic typed calendar title into an empty description (`description_from_title`), else lists it (`title_not_preserved`); `divergent_title` is no longer reported for trainings. | The old details name already had this form; one rule instead of two titles. |
| D15 | **Categories: match, training, friendly, other** (owner decision); friendly is type match; `money` maps to other; migrated matches titled "amistoso" become friendly, trainings titled so are only listed (`amistoso_in_training`). Legacy outputs render friendly as match. | The web shows Partido, Entrenamiento, Amistoso, Otro; no reader number changes because readers filter by type. |
| D13 | S3: new uploads use `{env}/accounts/{a}/events/{id}/{file}`; existing objects keep their `.../tours/...` keys (stored as full keys in `images`, presigned as stored). No copy. | `KeyBuilder.tour_image` is the only writer of that segment; no policy filters on it. |

---

## 1. Facts verified in code (develop @ 136ae5c, 2026-11-25)

Counting: lines matching the detection regex of section 4 minus the guided-tour stoplist. **Total 3,374 lines in 147 files, plus 35 tracked file names.**

| Layer | Files | Lines | Notes |
|---|---|---|---|
| API code (`api/api`, `services`, `core`, `repositories`, `builders`, `di.py`, `app.py`, `auth.py`, `api/CLAUDE.md`) | 33 | 572 | Heaviest: `api/tours.py`, `core/events.py`, `services/tour_service.py`, `calendar_service.py`, `core/participation.py`, `user_service.py`, `votation_service.py`, `core/insights.py`, `event_reads.py`, `tour_repo_ddb.py`, `public_club_service.py`, `insights_service.py`, `di.py` |
| API tests | 29 | 650 | `tests/finance/conftest.py:68` declares `"Tour": ("TOUR_TABLE_NAME", ...)`; `infra/tests/unit/test_api_fixture_sync.py` checks the fixtures against the stack |
| API migrations | 16 | 706 | 382 in 4 historical `.log` files; historical one-offs `create_missing_calendars_tours.py`, `check_orphan_calendars_tours.py`, `delete_2025_tours.py`, `delete_2025_calendar_events.py`, `migrate_s3_to_account_scoped.py`, `migrate_db_s3_paths.py`, `add_account_id_migration.py`; live: `backfill/reconcile_participation.py`, `backfill/reconcile_events.py`, `compare_events_api.py`, `backfill/reconcile_lineups.py`, `delete_workspace.py` |
| Web (`web/src`) | 44 | 426 | `sections/tour/**` (19 files), `actions/tours.js`, `pages/dashboard/tour/*` (4), `routes/paths.js` (`paths.dashboard.admin.tour`, 9 call sites), `routes/sections/dashboard.jsx`, `layouts/config-nav-dashboard.jsx` (`ICONS.tour`, 3 users), `_mock/_tour.js`, `_mock/assets.js`, `utils/axios.js`, `utils/event-view.js(+test)`, `sections/calendar/calendar-form.jsx`, `hooks/use-event.js`, `sections/engagement/matches-panel.jsx`, `attendance-view.jsx`, `votation-wizard.jsx` |
| Web locales | 2 | 24 (+30 stoplisted) | keys `tour`, `label_create_a_new_tour`, `label_create_tour`, `label_new_tour`, `label_plus_tour_guides`, `label_select_tour_guides`, `label_tour_content`, `label_tour_guide`, `label_tour_guide_colon`, `page_title_tour_details/edit/list`; visible "Tour" only in `tour` (en+es) and the en "Tour guide(s)" values |
| Web assets | 1 | | `web/public/assets/icons/navbar/ic-tour.svg` |
| Infra | 7 | 35 | `sportsmanage_infra_stack.py:127` `Table(self, "Tour")` (PITR on, no explicit removal policy), `:611` env, `:713` output, `:812` grant; dev seed `seed_dev_from_prod.py:37-52`, `scrub.py:151-167`, `test_scrub.py`, README; `seed_test_data.py:362-471` local `tour` = tournament stats (false friend) and it writes `club_match` test rows |
| Docs | 17 | 925 | historical (D10) except `ARCHITECTURE.md` (60) |
| File names | 35 | | api 9, web 26 |
| Guided-tour family (excluded) | 8 | 99 | `api/users.py`, `schemas/users.py`, `user_service.py`, `web/src/actions/user.js`, `user-invoice-list-view.jsx`, `overview-app-view.jsx`, both `common.json` |

**Storage today:**

| Table (logical id) | Key / GSIs | Attributes that fold into Event | Removal policy |
|---|---|---|---|
| `Calendar` | `id`; `account_id_index` | `title, event_start, event_end, all_day, event_location, category, color, description, participants, user_group, create_tour, tour_id, club_match_id` | none explicit (CDK default RETAIN: verify in synth) |
| `Tour` | `id`; `account_id_index` | `tour_name, images, publish, services, available{startDate,endDate}, tour_guides, bookers, content, tags, event_location, scores, created_at, calendar_event_id, event_type, user_group` | none explicit |
| `ClubMatch` | `id`; `account_id_index`, `tournament_index (tournament_id, date)` | `workspace_id, tournament_id, date, rival, calendar_event_id, lineup{entries, saved_at}, created_at, updated_at` | RETAIN (`club_table`) |
| `Event` (derived) | `id`; `account_id_index`, `account_start_index`, `workspace_start_index`, `competition_index` | rebuilt by `EventSync` from the three above | RETAIN |
| `PaymentRequest` | `tournament_id_index` (sparse) superseded by `subject_index` | read by `_list_by_tournament_legacy` only when `CHARGE_SUBJECT_READS` is `off`/`shadow` or the subject path fails (`payment_requests_repo_ddb.py:75-110`); code default `on` (`charge_subject_reads.py:21`) | n/a |

**API routes that touch events today:** `/calendar` (5: list, create, update, delete, participate), `/tours` (8: list with `tour_type`, create, get, update, delete, presigned URLs, add images, patch booker), `/club-tournaments/{id}/matches` (5: list, create, update, delete, lineup put, lineup entry patch = 6 handlers), `GET /events` (list). Writers: `TourService`, `CalendarService`, `ClubTournamentService` (match part); mirrors `EventSync`, `ParticipationSync`, `LineupSync`. Readers of tours: `UserService` analytics, `VotationService`, `PublicClubService`, `InsightsService` (via `EventReads`), `WorkspaceService` delete check, live scripts.

**Web consumers:** `actions/calendar.js` (5 importing files), `actions/tours.js` (8), `actions/engagement.js` match functions incl. `useGetCalendarEventLink` (8), `actions/events.js` (1, next-events, flag `VITE_EVENTS_READS`).

**Deploy mechanics:** push to `main` runs `api-deploy.yml` (Lambda code only, env kept) for `api/**` and `infra-deploy.yml` (`cdk deploy`, which also rebuilds the API zip from the same checkout and rewrites the whole Lambda env map) for `infra/**`. `tools/synth_diff.py` (infra CI) exits 1 on removed/replaced resources, policy changes, or more than one new GSI on an existing table. The API Lambda timeout is 120 s.

**Baselines:** API `pytest tests -q` = 1254 passed, 6 skipped. Web has 10 `node --test` files. Pydantic 2.12.

---

## 2. The canonical `Event` item (table `ClubEvent`)

| Attribute | From (migration) | Notes |
|---|---|---|
| `id` | D3 rule | key |
| `account_id` | any source | tenant; every query filters it |
| `workspace_id` | `Calendar.user_group`, else `Tour.user_group`, else `ClubMatch.workspace_id` | |
| `type` | today's rule (`training`, `match`, `other`) | |
| `category` | `Calendar.category`, else `Tour.event_type`, else `"match"` | raw category |
| `title` | `Calendar.title`, else `Tour.tour_name`, else `ClubMatch.rival` | D12 |
| `start_at`, `end_at`, `all_day` | today's `to_utc_iso` precedence | D11; absent when unparseable (dry run lists them) |
| `location` | `Calendar.event_location`, else `Tour.event_location` | |
| `description`, `color`, `participants` | Calendar | RSVP list (user id -> name) |
| `bookers`, `scores`, `images`, `services`, `content`, `tags`, `publish` | Tour | |
| `staff` | `Tour.tour_guides` | |
| `opponent`, `competition_id`, `lineup` | `ClubMatch.rival`, `.tournament_id`, `.lineup` | |
| `calendar_event_id`, `club_match_id` | the legacy ids | sparse; D4 |
| `created_at`, `updated_at` | earliest source `created_at`; now | |
| `migrated_at`, `migration_digest` | set by the copy | sha256 of the canonical JSON of the source items; guards the delta refresh |
| `app_written_at` | set by every app write | the copy never overwrites a row that has it |

Dropped on purpose (pairing pointers and flags with no meaning in one record): `Calendar.tour_id`, `Calendar.create_tour`, `Tour.calendar_event_id`, `ClubMatch.calendar_event_id`, the raw date formats. All of them stay in the exports.

GSIs (created with the table in R1): `account_id_index (account_id, id)`, `account_start_index (account_id, start_at)`, `workspace_start_index (workspace_id, start_at)`, `competition_index (competition_id, start_at)`, `calendar_index (calendar_event_id, id)`, `match_index (club_match_id, id)`. Absent values are omitted, never null (sparse indexes).

Participation keeps being written by the existing `ParticipationSync` (bookers) and `LineupSync` (lineup) hooks, now fed by Event items before and after each write. Booker rows keep `id = {event_id}#{user_id}`; lineup rows keep `lineup#<club_match_id>#<roster entry>`.

---

## 3. Name map

| Old | New |
|---|---|
| API identifiers `Tour`/`tour`/`tours`/`TOUR` | `Event`/`event`/`events`/`EVENT` (hand-written in R2; the script handles leftovers with a collision report) |
| Web identifiers `Tour`/`tour`/`tours`/`TOUR`, kebab, snake | `ClubEvent`/`clubEvent`/`clubEvents`/`CLUB_EVENT`, `club-event`, `club_event` |
| `tourGuides`, `TourGuides`, `tourGuide`, `TourGuide`, `tour_guides` | `staff`, `Staff`, `staffMember`, `StaffMember`, `staff` |
| `tour_type` / `tourType` | `type` on `/events`; identifiers `event_type` / `eventType` |
| `tourId` (calendar item), `createTour` | the event `id`; dropped (D7) |
| Routes `/tours`, `/calendar`, `/club-tournaments/{id}/matches*` | `/events...` (D6) |
| Web `/dashboard/tour/...`, `paths.dashboard.admin.tour` | `/dashboard/events/...`, `paths.dashboard.events` |
| `sections/tour/tour-*.jsx`, `actions/tours.js`, `_mock/_tour.js`, `pages/dashboard/tour/` | `sections/club-event/club-event-*.jsx`, `actions/club-events.js`, `_mock/_club_event.js`, `pages/dashboard/club-event/` |
| `ic-tour.svg`, `ICONS.tour` | `ic-event.svg`, `ICONS.event` |
| Locale keys | `tour` deleted (breadcrumbs use `nav_matches`); `label_create_a_new_tour` -> `label_create_a_new_event`; `label_create_tour` -> `label_create_event`; `label_new_tour` -> `label_new_event`; `label_plus_tour_guides` -> `label_plus_staff`; `label_select_tour_guides` -> `label_select_staff`; `label_tour_content` -> `label_event_content`; `label_tour_guide` -> `label_staff`; `label_tour_guide_colon` -> `label_staff_colon`; `page_title_tour_details/edit/list` -> `page_title_event_details/edit/list` (all new keys verified absent today) |
| Visible wording | en "Tour guide(s)" -> "Coaching staff"; es "Guía(s) de partido" -> "Cuerpo técnico" (matches `label_technical_staff_colon`) |

---

## 4. Guards

**Detection** (PCRE, case-insensitive; excludes `tournament`, `walktour`, and the `photoUrl`/`photoURL` false positive):
```
(?i)(?<!walk)(?<!pho)tour(?!nament)
```
**Guided-tour stoplist** (lines matching it are skipped by the script and the guard; D9):
```
[Tt]our_?[Pp]references|tour-preferences|tourPrefs|[Ss]een(Invoice)?Tour|mark_tour_seen|tour_key|tourKey|tour_invoice_|tour-seen|[Tt]ourHelpers|handleTourCallback
```
**Allowlist by release** (files that may still contain the term):

| Until | Paths |
|---|---|
| R4 | `api/api/legacy_routes.py`, `api/core/legacy_wire.py`, `api/tests/test_legacy_routes.py`, `web/src/routes/legacy-paths.js`, `web/public/assets/icons/navbar/ic-tour.svg` |
| R5 | `api/migrations/event_migration/**`, `api/tests/migrations/test_event_migration*.py`, `api/migrations/archive/**`; in `infra/sportsmanage_infra/sportsmanage_infra_stack.py` the old `Tour` construct lines (`self, "Tour"`, `"TOUR_TABLE_NAME"`, `"TourTableName"`, `Name of the Tour table`, `tour_table.`); `infra/scripts/dev_seed/seed_dev_from_prod.py` and `scrub.py` old `"tour"` entries and their test; `api/tests/finance/conftest.py` the `"Tour"` fixture line |
| forever | historical docs (D10), `web/src/components/walktour/**`, the stoplist |

**Scripted rename** (save as `/tmp/rename_tour_term.py`, never commit it; used in R2 for API leftovers and in R3 for the web). It refuses to run while frozen names exist outside the allowlist, `git mv`s renamed paths through the same rules, and reports files where the target token already existed (possible shadowing).

```python
#!/usr/bin/env python3
"""Scripted rename of the 'tour' term. From the repo root:
  python3 -I /tmp/rename_tour_term.py --lang py api infra/scripts        # dry run
  python3 -I /tmp/rename_tour_term.py --lang js web/src --write
"""
import argparse, pathlib, re, subprocess, sys

ALLOW_FILES = {"api/api/legacy_routes.py", "api/core/legacy_wire.py", "api/tests/test_legacy_routes.py",
               "web/src/routes/legacy-paths.js", "infra/sportsmanage_infra/sportsmanage_infra_stack.py",
               "infra/scripts/dev_seed/seed_dev_from_prod.py", "infra/scripts/dev_seed/scrub.py",
               "infra/scripts/dev_seed/tests/test_scrub.py", "api/tests/finance/conftest.py"}
ALLOW_DIRS = ("api/migrations/event_migration/", "api/migrations/archive/", "api/tests/migrations/",
              "web/src/components/walktour/", "api/docs/")
EXTS = {"py": {".py"}, "js": {".js", ".jsx", ".ts", ".tsx"}}
STOP = re.compile(r"[Tt]our_?[Pp]references|tour-preferences|tourPrefs|[Ss]een(Invoice)?Tour|mark_tour_seen|tour_key|tourKey"
                  r"|tour_invoice_|tour-seen|[Tt]ourHelpers|handleTourCallback")
# Stored or wire names of the OLD model: after R2 they may only appear in the allowlisted legacy modules.
FROZEN = re.compile(r"""["'](tour_id|tour_name|tour_guides|create_tour|tourId|createTour|tourGuides|/tours)["']|TOUR_TABLE_NAME""")
EXPLICIT = [
    (r"(?<![A-Za-z])tourGuides(?![a-z])", "staff"), (r"(?<![A-Z])TourGuides(?![a-z])", "Staff"),
    (r"(?<![A-Za-z])tourGuide(?![a-z])", "staffMember"), (r"(?<![A-Z])TourGuide(?![a-z])", "StaffMember"),
    (r"(?<![A-Za-z])tour_guides(?![a-z])", "staff"),
]
PY = EXPLICIT + [(r"(?<![A-Z])Tours(?![a-z])", "Events"), (r"(?<![A-Z])Tour(?![a-z])", "Event"),
                 (r"(?<![A-Z])TOURS(?![A-Z])", "EVENTS"), (r"(?<![A-Z])TOUR(?![A-Z])", "EVENT"),
                 (r"(?<![A-Za-z])tours(?![a-z])", "events"), (r"(?<![A-Za-z])tour(?![a-z])", "event")]
JS = EXPLICIT + [(r"(?<![A-Z])Tours(?![a-z])", "ClubEvents"), (r"(?<![A-Z])Tour(?![a-z])", "ClubEvent"),
                 (r"(?<![A-Z])TOURS(?![A-Z])", "CLUB_EVENTS"), (r"(?<![A-Z])TOUR(?![A-Z])", "CLUB_EVENT"),
                 (r"(?<![A-Za-z])tours(?=-)|(?<=[-/])tours(?![a-z])", "club-events"),
                 (r"(?<![A-Za-z])tour(?=-)|(?<=[-/])tour(?![a-z])", "club-event"),
                 (r"(?<![A-Za-z])tours(?=_)|(?<=_)tours(?![a-z])", "club_events"),
                 (r"(?<![A-Za-z])tour(?=_)|(?<=_)tour(?![a-z])", "club_event"),
                 (r"(?<![A-Za-z])tours(?![a-z])", "clubEvents"), (r"(?<![A-Za-z])tour(?![a-z])", "clubEvent")]
TARGETS = {"py": re.compile(r"(?<![A-Za-z])events?(?![a-z])|(?<![A-Z])Events?(?![a-z])"),
           "js": re.compile(r"(?<![A-Za-z])clubEvents?(?![a-z])|ClubEvents?(?![a-z])")}

def allowed(p): return p in ALLOW_FILES or p.startswith(ALLOW_DIRS)

def rename(text, rules):
    out = []
    for line in text.splitlines(keepends=True):
        if not STOP.search(line):
            for pat, rep in rules:
                line = re.sub(pat, rep, line)
        out.append(line)
    return "".join(out)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", choices=["py", "js"], required=True)
    ap.add_argument("roots", nargs="+")
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    rules = PY if a.lang == "py" else JS
    files = subprocess.run(["git", "ls-files", *a.roots], capture_output=True, text=True, check=True).stdout.split()
    files = [f for f in files if pathlib.Path(f).suffix in EXTS[a.lang] and not allowed(f)]
    frozen = [(f, n) for f in files for n, l in enumerate(open(f, encoding="utf-8"), 1) if FROZEN.search(l)]
    for f, n in frozen:
        print(f"FROZEN name outside the legacy modules: {f}:{n}", file=sys.stderr)
    if frozen:
        return 2
    for f in files:
        src = open(f, encoding="utf-8").read()
        new, new_path = rename(src, rules), rename(f, rules)
        if new == src and new_path == f:
            continue
        clash = " [CHECK: target name already used here]" if TARGETS[a.lang].search(src) else ""
        print((f"{f} -> {new_path}" if new_path != f else f) + clash)
        if a.write:
            if new_path != f:
                pathlib.Path(new_path).parent.mkdir(parents=True, exist_ok=True)
                subprocess.run(["git", "mv", f, new_path], check=True)
            open(new_path, "w", encoding="utf-8").write(new)
    return 0

if __name__ == "__main__":
    sys.exit(main())
```
Every file flagged `[CHECK ...]` gets a manual read for shadowing (for example a Python function that already had a local `event` and a `tour`) before commit.

**Verification grep** (repo root). After R5 it must print `0` and the second command nothing:
```bash
cd /Users/juan.arevalo/repos/sportsmanage
STOP='[Tt]our_?[Pp]references|tour-preferences|tourPrefs|[Ss]een(Invoice)?Tour|mark_tour_seen|tour_key|tourKey|tour_invoice_|tour-seen|[Tt]ourHelpers|handleTourCallback'
git grep -n -I -P '(?i)(?<!walk)(?<!pho)tour(?!nament)' -- api web/src web/public infra ARCHITECTURE.md README.md CLAUDE.md \
  ':!api/docs' ':!web/src/components/walktour' ':!docs' \
  | grep -v -E "$STOP" | wc -l
git ls-files | grep -i tour | grep -v -i -E 'tournament|walktour'
```
Before R5, add `':!<path>'` for each allowlisted path of the table above that is still in force.

---

## 5. Global constraints

- Never rename a CDK construct id. `tools/synth_diff.py` must exit 0 for R1; it exits 1 (owner review) only for R5's removals.
- R1 must be deployed (dev and prod) before R2 merges; R2 touches only `api/**` so `infra-deploy.yml` does not run during M. **No infra deploy between the freeze and the unfreeze** (a `cdk deploy` rewrites the whole Lambda env map and drops `EVENT_WRITES`).
- Lambda env changes: console, or read-merge-write the whole map.
- Writes: the new `ClubEvent` table is authorized. Writes to existing tables (Participation in fix-forward merges, any reverse copy into Calendar/Tour/ClubMatch) need the owner's OK. M itself only reads the old tables.
- Exports contain PII: write them outside the repo, to `~/sportsmanage-exports/<env>-<timestamp>/`, never commit, delete after R5 + 30 days unless the owner says otherwise.
- Solo-dev git: commits on `develop` (API dev auto-deploys), release to `main` for prod; identity = the `juandavid9611` noreply email (Vercel). Do not touch `marketing/`.
- Checks:
  - API: `cd /Users/juan.arevalo/repos/sportsmanage/api && /Users/juan.arevalo/repos/sportsmanage/api/.venv/bin/python -m pytest tests -q`
  - Web: `cd /Users/juan.arevalo/repos/sportsmanage/web && npm run lint && npm run build && node --test`
  - Infra: `cd /Users/juan.arevalo/repos/sportsmanage/infra && .venv/bin/python -m pytest tests/unit scripts/dev_seed/tests -q`; from the repo root `infra/.venv/bin/python tools/synth_diff.py --head .`
- Review gate: an opus review of the diff (and, for M, of the runbook and the dev run output) before each release to `main`.

---

## 6. R1: infra release (new table only)

**Owner OK:** none (new table). **Rollback:** leave the empty table; nothing reads it.

### Task R1.1 `ClubEvent` table
`infra/sportsmanage_infra/sportsmanage_infra_stack.py`, after `event_table`:
```python
# Canonical club event (training, match, other): what Tour, Calendar and ClubMatch held. Ids frozen at migration
# (old tour id, "cal_<calendar id>", "cm_<match id>"); legacy ids resolve through calendar_index / match_index.
club_event_table = club_table("ClubEvent", [
    ("account_start_index", "account_id", "start_at"),
    ("workspace_start_index", "workspace_id", "start_at"),
    ("competition_index", "competition_id", "start_at"),
    ("calendar_index", "calendar_event_id", "id"),
    ("match_index", "club_match_id", "id"),
])
```
Add `"CLUB_EVENT_TABLE_NAME": club_event_table.table_name` to the API Lambda env, `club_event_table.grant_read_write_data(api)`, `CfnOutput(self, "ClubEventTableName", value=club_event_table.table_name, description="Name of the ClubEvent table")`.

### Task R1.2 Explicit RETAIN on the tables R5 will remove
Add `removal_policy=RemovalPolicy.RETAIN` to the `"Tour"` and `"Calendar"` constructs (ids unchanged). Expect `synth_diff.py` to report no change (CDK's default is RETAIN). Open the synthesized template and confirm `DeletionPolicy: Retain` and `UpdateReplacePolicy: Retain` on `Tour*`, `Calendar*`, `ClubMatch*`, `Event*`. If the tool reports a policy change, it must be a change TO Retain.

### Task R1.3 Fixtures and seed
`api/tests/finance/conftest.py`: add `"ClubEvent": ("CLUB_EVENT_TABLE_NAME", [...the six GSIs...])` (keeps `test_api_fixture_sync` green). `infra/scripts/dev_seed/seed_dev_from_prod.py`: add `"club_event": "ClubEventTableName"` to the table map and the copy list; `scrub.py`: a `"club_event"` rule set = the union of today's `calendar`, `tour` and `club_match` rules (`participants`, `bookers`, `images` emptied, `content`, `staff.*`, lineup names); `tests/test_scrub.py` case. Old entries stay until R5.

Checks: infra tests, `synth_diff.py` exit 0 (additions only), API pytest. Deploy dev, verify `aws dynamodb describe-table` shows 6 GSIs ACTIVE and `describe-continuous-backups` ENABLED; then prod.

---

## 7. R2: one API release (all reads and writes on `ClubEvent`; old routes still accepted)

Built and reviewed as a set of tasks; shipped as one deploy. R2 on dev is only useful after M runs on dev (Task M-dev), so the dev order is: merge R2 to `develop` with `EVENT_WRITES=frozen` already set on the dev Lambda, run M-dev, unfreeze.

### Task R2.1 Pure core `api/core/events.py` (rewrite)
Canonical attribute list (section 2), `public_view(item)` (the `/events` wire, drops `account_id`, `migrated_at`, `migration_digest`, `app_written_at`), `to_utc_iso` (kept), type rule (kept), validation helpers for create/update bodies, `apply_rsvp(item, user, value)` (the `participate` rules of `calendar_service.py:150-190`, including "a withdrawn user keeps a booker with recorded data"), `set_booker_field` validation (from `tour_service.update_booker_property`), lineup validation (moved from `club_tournament_service.validate_lineup`/`parse_lineup_stat`). Tests: `tests/test_events_core.py` rewritten: one test per rule, ported from the old tests of each source service.

### Task R2.2 `EventRepo` (`api/repositories/event_repo_ddb.py`, rewrite on `CLUB_EVENT_TABLE_NAME`)
`get(id, account_id)`, `resolve(any_id, account_id)` (D4), `list_by_account`, `list_by_workspace(workspace_id, account_id, since, until, limit, cursor)` (workspace_start_index), `list_all_of_workspace(workspace_id, account_id, type=None)` (account_id_index + filter, for the history lists), `list_by_competition(competition_id, account_id)`, `create(item)` (`attribute_not_exists(id)`), `update(id, account_id, fields)` (SET, `attribute_exists(id)`, sets `updated_at` and `app_written_at`), `set_map_entry(id, account_id, map_name, key, value)` (atomic `SET #m.#k = :v` for `participants`/`bookers`), `set_lineup_entry_field` (ported from `club_match_repo_ddb.py:63`), `delete`. Tenant check on every read. Tests: `tests/finance/test_event_repo.py` rewritten (moto).

### Task R2.3 `EventService` (`api/services/event_service.py`)
Replaces `TourService`, `CalendarService`, the match part of `ClubTournamentService`, and `builders/tour_builder.py`: `list(...)`, `get`, `create` (sends `notifier.calendar_event_created` like today; default `services`/`publish`/`scores` from the builder), `update`, `delete` (also deletes the event's booker Participations as the tour delete does today), `participate`, `patch_booker`, `presign_images`/`add_images` (D13), `save_lineup`, `patch_lineup_entry_stat`. After each write it calls `ParticipationSync` with the event before and after (stored form), and `LineupSync` for match events (rewrite its reader: the lineup comes from the event; `event_id` = the event id, no re-derivation). Every write first checks `EventWrites` (`api/services/event_writes.py`): env `EVENT_WRITES` = `on` (default, also unset or unknown) or `frozen` -> raise `WritesFrozen`, mapped to HTTP 503 `{"detail": "Mantenimiento: los eventos no se pueden editar por unos minutos."}`. Tests: `tests/test_event_service.py` (ported behaviour tests from `test_tour_participation_hooks.py`, `test_event_hooks.py`, `services/test_calendar_participate.py`, the club-match tests), plus frozen-writes tests.

### Task R2.4 `/events` router (`api/api/events.py`, extend)
| Route | Permission (same as the old route it replaces) |
|---|---|
| `GET /events?workspace_id=&since=&until=&type=&competition_id=&limit=&cursor=` | workspace member (today's `MEMBERS`); `since` becomes optional: without it the whole history is paged by cursor (needed by the match list, attendance, votation) |
| `GET /events/{id}` | `PermissionChecker(['admin','user'])` (like `GET /tours/{id}`) |
| `POST /events?workspace_id=` | `WorkspacePermissionChecker(['admin','coach'])` |
| `PUT /events/{id}?workspace_id=` | same; 400 when the event's workspace differs (as `/tours`) |
| `DELETE /events/{id}?workspace_id=` | same |
| `POST /events/{id}/participate?workspace_id=` | what `/calendar/{id}/participate` requires today (copy its dependency) |
| `PATCH /events/{id}/bookers/{user_id}?workspace_id=` | `['admin','coach']` |
| `POST /events/{id}/images/presign?workspace_id=`, `POST /events/{id}/images?workspace_id=` | `['admin','coach']` |
| `PUT /events/{id}/lineup?workspace_id=`, `PATCH /events/{id}/lineup/{roster_entry_id}?workspace_id=` | the `MANAGERS` dependency of `club_tournaments.py` |
Router stays `CLUB_ONLY`. Tests: `tests/test_events_api.py` (auth matrix per route, tenant isolation, 503 when frozen, cursor rules kept from today's tests).

### Task R2.5 Legacy adapters (`api/api/legacy_routes.py`, `api/core/legacy_wire.py`; deleted in R4)
- `legacy_wire.py`: pure functions rendering the OLD shapes from an Event: `to_calendar_item` (`id` = `calendar_event_id` or the event id, `start`/`end` epoch ms, `group`, `location`, `allDay`, `tourId` = event id, `createTour: True`, `clubMatchId` = `club_match_id` when type is match), `to_tour_item` (`id` = event id, `name`, `tourGuides`, `available{startDate,endDate}` epoch ms, `calendarEventId`, `eventType`, `group`, `createdAt`, presigned images), `to_match_item` (the `_map_match` shape: `id` = `club_match_id`, `rival`, `date` (Bogota date of `start_at`), `calendarEventId`, `lineup` camelCase); and parsers from the old request bodies (`PutCalendarEvent`, `PutTour`, `MatchIn`) to `EventService` calls (`tourGuides` -> `staff`).
- `legacy_routes.py`: three routers with the old prefixes (`/calendar`, `/tours`, `/club-tournaments/{tournament_id}/matches`), same paths, permissions and status codes as today, `deprecated=True`; each id goes through `EventRepo.resolve`; a dependency logs INFO `deprecated route used` (route template, account id; no PII). `PUT /calendar/{id}` with `clubMatchId` set (link or `""` unlink) -> 409 `{"detail": "Vincular partidos ya no es necesario: un partido es un evento."}` (D8). `POST .../matches` creates a match event (`club_match_id` = its own id, title = rival, all-day at the given date).
- Move the match routes out of `api/api/club_tournaments.py` (competition and roster routes stay there).
- Tests `tests/test_legacy_routes.py`: golden tests: for fixed legacy-shaped inputs, the old services' outputs (captured from the current code into `tests/fixtures/legacy_wire/*.json` BEFORE deleting it) equal the adapters' outputs, field by field, with the documented D11 date differences.

### Task R2.6 Readers on `EventRepo`
`UserService` analytics (`_read_tours` and the readers using `tour_svc.list_tours`), `VotationService` (training/match lists; `_parse_start` reads `start_at`), `PublicClubService` (`list_for_public_overview` -> an `EventRepo` projection of `id, type, title, start_at, scores, bookers`), `InsightsService` (reads `EventRepo` directly; `EventReads`/`EVENT_READS` deleted), `WorkspaceService` delete check, `ParticipationReads` (its fallback source becomes event bookers; `PARTICIPATION_READS` keeps its modes). Tests: the existing reader tests ported to event fixtures, same expected numbers.

### Task R2.7 Delete the old model's code
`api/api/tours.py`, `api/api/calendar.py`, `api/api/schemas/tours.py`, `api/api/schemas/calendar.py` (legacy request models move into `legacy_wire.py`), `services/tour_service.py`, `services/calendar_service.py`, `builders/tour_builder.py`, `repositories/tour_repo_ddb.py`, `repositories/calendar_repo_ddb.py`, `repositories/club_match_repo_ddb.py`, `services/event_sync.py`, `services/event_reads.py`, `services/event_list_service.py`, `services/calendar_events_shadow.py`, `migrations/backfill_events.py`, `migrations/reconcile_events.py`, `migrations/compare_events_api.py`, and their tests. `ddb_session.py`: remove `tour_table`, `calendar_table`, `club_match_table`, `event_table` getters (the migration package opens the old tables itself). Env vars no longer read by app code: `TOUR_TABLE_NAME`, `CALENDAR_TABLE_NAME`, `CLUB_MATCH_TABLE_NAME`, `EVENT_TABLE_NAME`, `EVENTS_API`, `EVENTS_API_SHADOW`, `EVENT_READS`, `LINEUP_MIRROR` (lineup rows are always written now). Move historical one-offs and the four `.log` files into `api/migrations/archive/` (`git mv`, names unchanged, with a 2-line README). Rewrite live scripts on the new model: `backfill_participation.py`/`reconcile_participation.py` (source = event bookers), `backfill_lineups.py`/`reconcile_lineups.py` (source = event lineup), `delete_workspace.py`.

### Task R2.8 Wiring and guards
`di.py` (`get_event_service`, `get_event_repo`, `get_event_writes`; remove the old factories), `app.py` (include the legacy routers with `CLUB_ONLY`), `tests/test_product_routes.py` (keep `/calendar`, `/tours` in `CLUB_GUARDED` until R4). Architecture test `tests/test_no_old_tables.py`: no file outside `api/migrations/event_migration/` and `api/migrations/archive/` contains `TOUR_TABLE_NAME`, `CALENDAR_TABLE_NAME`, `CLUB_MATCH_TABLE_NAME` or `EVENT_TABLE_NAME`.

### Task R2.9 The term in the rest of the API
Run `/tmp/rename_tour_term.py --lang py api infra/scripts` (dry run must exit 0), then `--write`; read every `[CHECK ...]` file; fix prose in comments and `HTTPException` details; `seed_test_data.py` local `tour` -> `tournament_stats` and its `club_match` rows -> `club_event` rows (same seed, new table). Guard grep: only R4/R5 allowlisted paths remain.

### Task R2.10 Docs
`ARCHITECTURE.md`: replace the "Tour" domain row, "Participation", "Event (step 2...)" and "Web reads" sections with one "Event (canonical)" section (item, ids, legacy id resolution, `/events` routes and permissions, `EVENT_WRITES`, legacy routes and their end date, Participation hooks); `api/CLAUDE.md`, `infra/CLAUDE.md`, `web/CLAUDE.md`; `docs/NAMING.md` "Retired term: tour" (decision log, allowlist, what still says it and until when; exclude this file from the guard or keep the term out of it).

Checks: API pytest (new baseline recorded in the PR), the guard grep, `ruff`-style import errors show in collection. **Review gate:** opus review of the full R2 diff and of the golden fixtures.

---

## 8. M: the migration (package `api/migrations/event_migration/`, shipped in R2)

### Task M.1 Scripts (all print the table names first; exit 2 when they mix `-dev-` and prod names)
- `legacy_model.py` (pure): the old grouping and pairing (`group_all`, `tour_paired`, `event_id_for`, `link_anomalies` moved from the old `core/events.py`), `build_event(sources, now)` (section 2), `digest(sources)`, `invert(event)` (Event -> Calendar/Tour/ClubMatch items, for the rollback copy). Round-trip test: for every fixture group, `invert(build_event(g))` equals `g` on every non-dropped attribute.
- `export_tables.py --env dev|prod --out ~/sportsmanage-exports`: for `Tour`, `Calendar`, `ClubMatch`, `Event`, `Participation`, `ClubTournament`, `ClubRosterEntry`, `PaymentRequest`: (1) `describe_continuous_backups` must say `ENABLED`, else exit 3 before reading anything; (2) `create_backup(BackupName="pre-event-migration-<table>-<ts>")`; (3) full consistent scan to `<table>.jsonl.gz` (DynamoDB JSON via `TypeSerializer`); (4) `manifest.json` with item counts, sha256 per file and the backup ARNs. Read-only on the tables.
- `migrate_events.py --env ... [--execute] [--refresh]`: checks PITR ENABLED on the three sources and on `ClubEvent` (exit 3 otherwise); reads the LIVE old tables (consistent scans); groups and builds; prints counts by origin (`calendar`, `detail_only`, `match_only`), the anomalies and the `divergent_*` lists (ids and field names only), `no_start` ids.
  - default: dry run, writes nothing.
  - `--execute`: create-only (`attribute_not_exists(id)`), sets `migrated_at` and `migration_digest`; idempotent (a rerun creates 0).
  - `--execute --refresh` (the delta, only valid while `EVENT_WRITES=frozen`; the script reads the Lambda env and refuses otherwise): creates missing events; overwrites an event only when its stored `migration_digest` differs from the fresh digest AND it has no `app_written_at`; deletes an event only when it has a `migration_digest`, no `app_written_at`, and its sources no longer exist. Anything else is reported as `conflict` (exit 1).
- `reconcile_event_migration.py --env ...`: read-only; rebuilds every event from the live old tables and compares with `ClubEvent`: counts by origin, missing, extra, field differences (names only). Events with `app_written_at` are listed separately and not counted as drift. Exit 0 clean, 1 drift, 2 env mismatch.
- `verify_event_migration.py --base-url ... --account ... --workspaces ... [--snapshot before.json | --compare before.json] [--write-checks --workspace <test workspace>]`: HTTP with an admin id token from env `SM_ID_TOKEN` (never logged). Snapshot/compare: `GET /calendar?workspace_id=`, `GET /tours?workspace_id=&tour_type=match|training`, `GET /club-tournaments/{id}/matches` for each competition, the public overview, `GET /votations/preview` (the route the wizard uses), `GET /insights/competitive` and `/insights/training`, the users analytics endpoints, and after R2 also `GET /events?workspace_id=` and 20 sampled `GET /events/{id}`. Compare ignores the documented differences (D11 date format, D12 divergent ids from the dry run, `createTour`). `--write-checks`: creates a test event in the given workspace, RSVPs yes then no, patches a booker stat, sets a score, saves a one-entry lineup on a test match in a test competition, reads each change back through `/events/{id}` and the legacy route, checks the Participation row through `GET /insights` for the test user, deletes everything it created. Exit 0 only if all pass.
- `reverse_events.py --env ... --since <ISO> --i-have-owner-ok [--execute]`: for events with `app_written_at >= since`, writes `invert(event)` back into Calendar/Tour/ClubMatch (existing tables; owner OK); dry run by default.
- `merge_events.py --keep A --absorb B --i-have-owner-ok [--execute]` (fix forward for a one-sided pointer pair the owner wants as one event): merges B's bookers, participants and lineup into A, repoints B's Participation rows (`event_id`), deletes B. Writes ClubEvent and Participation (owner OK).
Tests: `api/tests/migrations/test_event_migration*.py` with moto: dry run writes nothing; create-only rerun creates 0; refresh rules (digest unchanged -> untouched; changed + no app write -> overwritten; app-written -> conflict; source gone -> deleted); PITR disabled -> exit 3; env mismatch -> exit 2; round-trip invert.

### Task M-dev: rehearsal on dev (full, including write checks)
Same runbook as prod on `JmanageInfraStack-dev-*`, with `--write-checks`. Paste the counts, anomalies and divergences into the R2 PR for the opus review and the owner.

### Task M-prod: runbook (owner picks a low-traffic slot, for example 22:00 America/Bogota; announce about 15 minutes of no event edits)
| Step | Action | Old tables written? | Writes allowed |
|---|---|---|---|
| 0 | Save the current prod Lambda code for rollback: `aws lambda get-function --function-name jmanage-api-prod --query Code.Location` and download the zip to the export folder; note the current env map | yes (old code) | yes |
| 1 | `export_tables.py --env prod` (PITR check, on-demand backups, JSON export) | yes | yes |
| 2 | `verify_event_migration.py --snapshot before.json` (old code, read-only) | yes | yes |
| 3 | `migrate_events.py --env prod` dry run; compare counts and anomalies with M-dev and the owner's decision on divergences | yes | yes |
| 4 | `migrate_events.py --env prod --execute` (pre-copy, create-only; lists are complete when R2 goes live). **Done in R2 with build version 1** (dev 326 rows, prod 279 rows): the version-2 rules (D14, D15) are applied by step 7's refresh, which rewrites every v1 copy without an app write (its digest includes `BUILD_VERSION`); create-only never touches them | yes | yes |
| 5 | Freeze: add `EVENT_WRITES=frozen` to the prod Lambda env (console, merge). The old code ignores it | yes | yes |
| 6 | Release R2 to `main` (`api-deploy.yml` updates code only, env kept). Confirm the new code is live: `GET /events/{some id}` answers 200 and a `PUT /events/{id}` answers 503 | no (new code never touches them) | no (503 on event writes) |
| 7 | Wait 3 minutes (old containers drain; Lambda timeout 120 s), then `migrate_events.py --env prod --refresh` (preview of the plan), then `migrate_events.py --env prod --execute --refresh --function <API Lambda name, e.g. jmanage-api-prod>` (delta: everything the old code wrote after step 4; refused unless that Lambda has `EVENT_WRITES=frozen` and serves this `ClubEvent` table) | no | no |
| 7b | **Dev, after its unfreeze:** the events the app wrote on dev since R2 went live there carry `app_written_at`: the refresh lists them as conflicts and leaves them as they are (they were written under the R2 rules: a typed training title or a category outside the four may remain until the next edit of the event (any edit through `/events` or a legacy edit route sets the generated title and maps the category; RSVP, booker and lineup writes do not); the copy never overwrites an app write). Save that list with the step 7 output | no | no |
| 7a | If step 7 exits 1, the conflicts left are copies the app already wrote (`app_written_at`), copies with a live legacy id no new event claims, and the new events that claim ids of such a copy (the dry run of step 3 lists their anomalies). Still frozen: resolve each with the owner (`merge_events.py`, or a fix of the old item followed by rerunning step 7), and never unfreeze with an unresolved conflict unless the owner accepts it in writing. Stale copies whose live ids all moved to new events are deleted by step 7 itself (`delete_stale` in the preview) only when every claiming event is written in the same run (claimers first, deletes after). Step 4 (create-only) never creates such a claiming event (`needs_refresh`): step 7 does | no | no |
| 8 | `reconcile_event_migration.py --env prod`: exit 0 | no | no |
| 9 | `verify_event_migration.py --compare before.json --events --divergent-titles <calendar ids of the dry run's divergent_title list>`: exit 0 | no | no |
| 10 | Unfreeze: remove `EVENT_WRITES` (or set `on`) | no | yes |
| 11 | Owner: one RSVP and one booker edit on a real event in the app; then `verify_event_migration.py --compare` again (read-only) | no | yes |
| 12 | Release R3 web (section 9) | no | yes |
Expected freeze length: steps 5-10, about 10-15 minutes (hundreds to low thousands of rows; the refresh only rewrites what changed).

### Rollback
- **Before step 10 (frozen):** redeploy the zip from step 0 (`aws lambda update-function-code --function-name jmanage-api-prod --zip-file fileb://...`) or re-run `api-deploy.yml` on the previous commit; remove `EVENT_WRITES`. The old tables were never written by the new code, so nothing is lost. `ClubEvent` stays as is (ignored); a later attempt reruns M from step 1 after truncating it (`migrate_events.py` has no truncate on purpose: delete the table items with a one-off `--purge-club-event --i-have-owner-ok` flag or recreate the table via a new logical id; owner's call).
- **After step 10 (new writes exist only in `ClubEvent`):** prefer fix forward. If rollback is required: freeze again, `reverse_events.py --since <step 10 time> --i-have-owner-ok --execute` (writes the changed events back into the old tables), redeploy the old code, unfreeze. Old tables keep PITR (35 days) and the step 1 backups; `ClubEvent` has PITR too.
- **Damage by a script:** restore from the on-demand backup or PITR into a NEW table (`aws dynamodb restore-table-to-point-in-time --target-table-name ...`), compare, then copy back the affected items with the export/restore tooling (owner OK).

---

## 9. R3: web release (right after M)

**Owner OK:** none. Two Vercel deploys the same day are fine (R3a behaviour, R3b mechanical rename). **Rollback:** revert; the API still serves the old routes until R4.

### Task R3.1 Actions on `/events` (judgment)
New `web/src/actions/club-events.js`: `useGetClubEvents({ workspaceId, type, since, until, competitionId })` (follows `next_cursor`), `useGetClubEvent(id)`, `createClubEvent`, `updateClubEvent`, `deleteClubEvent`, `participateClubEvent`, `patchBooker`, `presignClubEventImages`, `addClubEventImages`, `saveLineup`, `patchLineupEntryStat`, with SWR revalidation of every `/events` key after writes (and the 1.5 s re-revalidation from `actions/events.js` for index lag). Pure adapters `web/src/utils/club-event-view.js` (+ `club-event-view.test.js`, `node --test`): Event -> FullCalendar item, Event -> the detail view model, Event -> the engagement match row. Rewire `actions/calendar.js` (then delete it), `actions/tours.js` (delete), the match functions of `actions/engagement.js` (competition/roster functions stay), `actions/events.js` (drop `VITE_EVENTS_READS`, the override and the `/calendar` fallback; `utils/event-view.js` merges into `club-event-view.js`). `utils/axios.js`: remove `calendar`, `tours`; `events` stays.

### Task R3.2 Screens (judgment)
`sections/calendar/calendar-form.jsx` + `hooks/use-event.js`: remove `createTour` and the club-match link; for type match, a competition picker (`competition_id`, from `useGetEngagementTournaments`) and `opponent`. `sections/engagement/matches-panel.jsx`: the match is the event; read `bookers` from it (delete `useGetCalendarEventLink` and the `useGetTour` join and its poll). `sections/tour/tour-details-manual-bookers.jsx`: drop the `/calendar` join. Attendance and votation wizard: `useGetClubEvents({ type: 'training' })`. Next-events card: `useGetClubEvents({ since: start of today })`.

### Task R3.3 Wording, locale keys, routes, icon (mechanical)
Locale values and keys per section 3 (both `common.json` and every `t()` use; `_mock/_tour.js` label strings). Routes: `paths.dashboard.events = { root, new, details(id), edit(id) }` under `/dashboard/events`; replace the 9 `paths.dashboard.admin.tour.` call sites; register the lazy pages under `events`; old `/dashboard/tour/*` redirect through `web/src/routes/legacy-paths.js` (`Navigate replace`; `new` before `:id`). Copy `ic-tour.svg` to `ic-event.svg`; `ICONS.event`. Reword the two "tour" comments in `overview-app-view.jsx:165,189` to "walktour".

### Task R3.4 Mechanical rename (R3b)
`python3 -I /tmp/rename_tour_term.py --lang js web/src --write` (moves `sections/tour/**` -> `sections/club-event/**`, `pages/dashboard/tour/` -> `pages/dashboard/club-event/`, `_mock/_tour.js` -> `_mock/_club_event.js`); read every `[CHECK ...]` file; template mocks `_tourNames` / `_mock.tourName` and the `'Private tour'` sample: delete if unused, else neutral names. Guard grep: only `legacy-paths.js` and `ic-tour.svg` remain in web.

Checks: lint, build, node --test; manual smoke on dev then prod: calendar (create, edit, delete, RSVP), match list, details (bookers patch, images, staff), attendance, votation wizard, club competition matches (create, lineup, stat patch), next-events card, `/dashboard/tour/<id>` redirect. **Review gate:** opus review.

---

## 10. R4: remove the old names (short window)

**Gate:** R3 live in prod for 48 hours and CloudWatch Logs Insights on the API log group, `filter @message like "deprecated route used" | stats count() by bin(1h)`, shows 0 for the last 24 hours. Owner informed.

- API: delete `api/api/legacy_routes.py`, `api/core/legacy_wire.py`, `tests/test_legacy_routes.py`, the golden fixtures; `test_product_routes.py` drops `/calendar` and `/tours`; `app.py`. Also remove the `tournament_id_index` read path (prerequisite for R5): `PaymentRequestsRepo.list_by_tournament` reads `subject_index` only, falling back to the account GSI filtered by `tournament_id` (`_list_by_tournament_via_account`) on a missing index; `ChargeSubjectReads` keeps only `on` (delete `off`/`shadow` and `PAYMENT_REQUEST_TOURNAMENT_GSI`). Before merging: confirm prod `CHARGE_SUBJECT_READS` is unset or `on`, and `api/migrations/reconcile_charge_subject.py` exits 0. Docs: ARCHITECTURE "Charge subject" paragraph.
- Web: delete `routes/legacy-paths.js` and the redirect tree, `ic-tour.svg`.
- Checks: API pytest, web checks, guard grep (only R5 allowlist left). **Review gate:** opus review.

**Done 2026-11-25 (branch `feat/remove-legacy-routes`).** The log gate could not be measured (the INFO line is not emitted in prod); the owner approved the removal anyway (accepted risk: stale tabs of the old bundle get 404 on the old routes). Also removed: the dead code only the adapters used (`details_defaults`, `validate_match_date`, `MatchIn`, `EventService.update(move_to_workspace)`, the `allow_bookers` body path). `tests/fixtures/legacy_wire/stored_sources.json` (used by the migration tests) moved to `tests/fixtures/event_migration/` (R5 allowlist). `verify_event_migration.py` no longer reads the removed routes (its write checks read back through `/events`; an older snapshot still compares on the reads both sides have). Still to confirm by the owner before release: prod `CHARGE_SUBJECT_READS` unset or `on` (the switch is gone; any value now means subject reads) and `api/migrations/reconcile_charge_subject.py` exits 0.

---

## 11. R5: drop the old tables and the superseded index (separate, owner-confirmed)

**Owner OK:** required for every step. Recommended hold: at least 14 days after M with no fix-forward pending.

1. Final export: `export_tables.py --env prod` (same checks; also creates final on-demand backups). Verify the manifest counts against `describe-table` item counts, and restore one backup into a scratch table to prove it restores; delete the scratch table.
2. Code release: delete `api/migrations/event_migration/` and its tests, `api/migrations/archive/`, the `"Tour"` fixture line and the other old-table fixtures in `tests/finance/conftest.py` (same release as step 3 because `test_api_fixture_sync` compares them with the stack), `tests/test_no_old_tables.py` (no longer needed).
3. Infra release (`synth_diff.py` exits 1 by design: owner review): remove the `Tour`, `Calendar`, `ClubMatch` and `Event` constructs with their env vars (`TOUR_TABLE_NAME`, `CALENDAR_TABLE_NAME`, `CLUB_MATCH_TABLE_NAME`, `EVENT_TABLE_NAME`), grants and outputs; remove `PaymentRequest`'s `tournament_id_index` GSI (one GSI change on that table: allowed); dev seed: remove the `tour`, `calendar`, `club_match`, `event` entries and rules (+ test, README). With `DeletionPolicy: Retain` CloudFormation orphans the four tables (the GSI removal does delete the index). Deploy dev first, then prod.
4. After deploy: `aws dynamodb describe-table` on each orphaned table shows `ACTIVE`; the app works (run `verify_event_migration.py`'s `/events` checks, kept as a copy outside the repo, or the manual smoke list).
5. Delete the orphans, owner runs it, dev first then prod: `aws dynamodb delete-table --table-name <name>` for `JmanageInfraStack-Tour5C62FF13-A2SG6KLPLG9K`, the Calendar, ClubMatch and Event physical names (read them from the stack outputs before step 3 and record them in the export manifest).
6. Final guard: the grep of section 4 prints `0` with only the "forever" allowlist; the file-name check prints nothing. `docs/NAMING.md` updated.

---

## 12. What can still go wrong, and the fix forward

| Risk | How it shows | Fix forward |
|---|---|---|
| Old code writes after the pre-copy (step 4) | reconcile drift before step 7 | step 7's `--refresh` copies it (digest changed, no app write) |
| An in-flight old request writes after step 7 | reconcile (step 8) drift | rerun step 7 (still frozen), then step 8 |
| One-sided pointers create two events for one real event | dry-run anomaly list; duplicated card on screen | `merge_events.py` (owner OK) |
| Divergent calendar/tour titles or dates | dry-run `divergent_*`; detail page shows the calendar value | edit in the app after unfreeze (owner accepted in step 3) |
| Unparseable source dates | dry-run `no_start`; event missing from date-window lists | edit the date in the app; it then enters the start indexes |
| Legacy adapter shape differs from the old service | `verify --compare` diff, old web bundle screen breaks | fix the adapter in `legacy_wire.py` and redeploy (the golden fixtures should catch it first) |
| Old web bundle tries to link a calendar event to a match | 409 with a message | expected until R3; users reload |
| Event writes during the freeze | 503 toast | expected; announce the window |
| A missed reader of an old table | `test_no_old_tables.py` fails in CI; in R5 dev the missing env var makes it fail loudly | port the reader to `EventRepo` |
| Lambda env reset by an infra deploy during the freeze | `EVENT_WRITES` disappears | no infra deploys in the window; if it happens, re-freeze and rerun step 7 |
| GSI lag right after the copy | an event missing from a list for seconds | none needed (eventual consistency) |
| Lineup Participation rows stale (the mirror was off by default) | `reconcile_lineups.py` drift | `backfill_lineups.py --execute` after step 10 (writes only lineup rows of Participation: owner OK) |
| Booker vs lineup stat conflicts (two copies, pre-existing) | `reconcile_lineups.py` "stat conflicts" | unchanged by this plan (deferred) |
| Rollback needed after unfreeze | | `reverse_events.py` (owner OK), old code, unfreeze |

---

## 13. Owner's OK needed

1. The M-prod slot (write freeze of about 15 minutes) and the divergence/anomaly report from the dry run (step 3).
2. Prod `--write-checks` workspace, if the owner wants them in prod (otherwise only on dev plus the owner's manual step 11).
3. Any write to an existing table: `merge_events.py` and `backfill_lineups.py` (Participation), `reverse_events.py` (old tables), `--purge-club-event`.
4. R5: the final export, removing the four tables from the stack and the `PaymentRequest.tournament_id_index`, and each `delete-table`.
Not needing OK: R1 (new table), the copy into `ClubEvent` (new table), R2/R3/R4 code, the env freeze/unfreeze (operational, owner informed).

## 14. Deferred / open

1. Guided-tour onboarding family (D9): rename to `walktour_*` (route, stored `User.tour_preferences`, locale keys)? Owner's call; excluded today.
2. `participants` (RSVP list) and `bookers` stay two maps on Event; folding RSVP into Participation (spec 4.2) is a later change.
3. Booker vs lineup stat copies stay separate (pre-existing conflicts reported by `reconcile_lineups.py`).
4. `TrainingSession` -> `TrainingPlan` on a training Event: untouched.
5. `Expense.tournament_id_index` stays (not superseded; Expense has no subject index).
6. Existing ids with the `tour_` prefix and S3 objects under `.../tours/...` stay (data).
7. The derived-model machinery (EventSync, shadows, reconciles) is deleted in R2; its history stays in the plans.
8. Historical docs keep the old term (D10).
9. Pillars and the budget model: out of scope.

## 15. Review focus

- R2.5 golden fixtures are captured from the CURRENT code before it is deleted; they are what proves the old web bundle keeps working.
- M runbook order (steps 4-10) and the `--refresh` rule (digest changed AND no `app_written_at`): this is what prevents lost writes.
- `EventRepo.resolve` covers every legacy id path (calendar items, tour ids, match ids, Participation's `calendar_event_id`, lineup ids).
- R5 ordering: code stops referencing the old tables before infra removes them; `DeletionPolicy: Retain` verified in R1.
