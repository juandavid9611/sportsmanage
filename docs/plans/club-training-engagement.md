# Productionize PR #161: club training sessions, Compromiso and club tournaments

**Status:** Approved 2026-10-07 (reviewed, 1 iteration) | **Slug:** club-training-engagement | **Created:** 2026-10-07

## Goal
Turn the frontend-only PR #161 into a real, server-backed feature set for **club** accounts (never tournament accounts), minus the AI assistant.

## Approach
Keep the PR's UI; replace the three localStorage mocks (`training-sessions.js`, `engagement.js`, calendar links) with real endpoints. Backend copies the Votations pattern (workspace-scoped, account-isolated, `account_id_index` + filter by `workspace_id`). Add a server-side `ClubAccountChecker`, since `account_type` is currently only a nav-hiding flag and nothing in the API enforces it. Fix the PR's review findings, guard its routes, and drop the AI assistant.

## Affected subprojects
- jmanage-infra (base branch: `main`)
- jmanage-api (base branch: `develop`)
- jmanage-web (base branch: `develop`; PR head `feat/training-session-planner`, last PR commit `556ac1d`, based on `7a78192`; develop is at `755b396` and has uncommitted local edits that must not be disturbed)

## Original prompt
> Take a look on each feature. All is going to be included except AI assistant. One important thing: There are two main types of account: tournaments and clubs. This is all about clubs, no tournaments.
> (context: PR written by a non-developer teammate with Claude, frontend only; enhance/fix/improve the frontend and complete backend + infra.)

## Features in scope
- **A. Training sessions + tactical board** — coach drafts sessions (exercises, per-exercise diagram JSON, PDF export client-side), sends to admin; admin approves/rejects with comment. `sections/training/*`.
- **B. Compromiso** — roster, matches, lineups, attendance stats and analytics view. `sections/engagement/*`, `compromiso-analytics-view`.
- **C. Club tournaments** — the club's participation in external tournaments; calendar events of category `match` link to a match; "Convocado" read live from the existing backend Tour.
- **Out:** D. AI financial assistant (`sections/ai-assistant/*`, `actions/financial-assistant.js`, `pages/dashboard/ai-assistant`, nav entries, route, locale keys, `@anthropic-ai/sdk`). It also calls Anthropic from the browser with a key in localStorage.

## Lay of the land
- Account type: `settings.account_type` (`club` default / `tournament`), `jmanage-api/api/schemas/accounts.py:9`; **not enforced anywhere in the API**. Web reads it inline (`layout.jsx:49-50`, `donation/index.jsx:17-18`) and only hides `clubOnly` nav items (`layout.jsx:212-218`). Only real route guard template: `src/pages/dashboard/donation/index.jsx:22`.
- API template: Votations — `api/votations.py`, `api/schemas/votations.py`, `services/votation_service.py`, `repositories/votation_repo_ddb.py`, getter in `repositories/ddb_session.py` (~l.70), factory in `di.py` (~l.225), router in `app.py` (~l.24/68).
- Auth: `WorkspacePermissionChecker` needs `?workspace_id=` in the query on every call (incl. POST/PUT). Hierarchy admin>coach>user; `team_owner` is NOT in the hierarchy, so it must be named explicitly. Account-admin bypass is commented out, so admins need a workspace membership.
- Calendar: `calendar_service.create` always builds a Tour (`builders/tour_builder.py`, `calendarEventId`); `delete` (~l.68) does not touch links; schema `PutCalendarEvent` has no match field. Event ids are server-assigned.
- Infra: one stack file `jmanage-infra/jmanage_infra/jmanage_infra_stack.py`. Table pattern l.271-283 (Tournament), multi-GSI l.325-349; Lambda env l.489-518; grants l.656-674; CfnOutputs l.564-634. Single Lambda behind a Function URL, so new routes = code only. Deploy chain: `../jmanage-api/package_for_lambda.sh` (Docker) **then** `cdk deploy`.
- Web template for real endpoints: `src/actions/calendar.js` (SWR + `?workspace_id=` + `mutate(key => key.startsWith(ENDPOINT))`); add endpoints in `src/utils/axios.js`.
- PR routes (`src/routes/sections/dashboard.jsx`) have no guards; nav `roles: ['admin','user']` excludes coaches, who are the authors.
- Findings from the 2026-09-10 review (`juanda-ar`): commit `b1d6e9f` fixed some; **re-verify all 10 on the current branch**. Likely still open: #5 (impure `setZoneDraft` updater, `tactical-board.jsx`), #8 (no not-found guard, `session-edit-view.jsx`).
- No test harness for these areas: API has only tournament `unittest` files (`tests/`), web has none. Verification is manual/curl.
- Web package manager: `npm run lint` / `npm run build`; repo tracks both lockfiles; PR changed only `yarn.lock` (revert that).

## Tasks

**Execution order:** 1 → 2 → 3/4 → 5 → 6 → 7/8 → 9. Tasks 7/8 need the API and infra deployed to dev for browser verification (deploy is a follow-up that needs the user's go-ahead). Task 5 before 6 (both edit `dashboard.jsx` and the nav configs).

**Wire contract (api camelCase ⇄ web), shared by Tasks 3, 4, 7, 8:**
- Session: `id, workspaceId, title, date, status, exercises[{id, name, durationMinutes, instructions, diagram}], reviewComment, reviewedBy, reviewedAt, createdBy, createdAt, updatedAt`. Review body `{approved, comment}` only; `reviewedBy` comes from the token (drop `reviewer` from the web call).
- Tournament: `id, name, category`. Roster: `id, tournamentId, userId|null, guestName|null, number, position`. Match: `id, tournamentId, date(YYYY-MM-DD), rival, calendarEventId|null, lineup{entries[{rosterEntryId, calledUp, status, minutes}], savedAt}|null`.
- Web keeps its existing snake_case → camelCase mapping in one place (the rewritten action files), so view code is untouched.

### 1. Tables for training sessions and club tournaments — jmanage-infra
- **Files:**
  - `jmanage_infra/jmanage_infra_stack.py` — four tables, all PK `id`, PAY_PER_REQUEST, RETAIN, PITR, each with `account_id_index` (account_id + id): `TrainingSession`; `ClubTournament`; `ClubRosterEntry` (+ `tournament_index`: tournament_id + id, + `user_id_index`: user_id + id; sparse, guests have no user_id); `ClubMatch` (+ `tournament_index`: tournament_id + date). Lineups are embedded on the match item (`lineup` attribute), not a table. Add env vars `TRAINING_SESSION_TABLE_NAME`, `CLUB_TOURNAMENT_TABLE_NAME`, `CLUB_ROSTER_TABLE_NAME`, `CLUB_MATCH_TABLE_NAME`, `grant_read_write_data(api)` for each, and CfnOutputs.
- **Verification:** `source .venv/bin/activate && cdk synth` clean; `cdk diff` shows only 4 new tables, env vars, IAM grants. **Do not deploy** (see follow-ups).

### 2. Club-only guard — jmanage-api
- **Files:**
  - `auth.py` — `ClubAccountChecker` dependency: depend on `get_account_id` (so the account is one the user belongs to) and `Depends(get_account_service)` → `AccountService.get(account_id)` (do not build the repo in auth.py; auth.py already imports from `di`), 403 unless `settings.account_type == 'club'` (missing = club, matching the web default).
- **Verification:** curl matrix (club account 200, tournament account 403, missing setting treated as club). `auth.py` fetches Cognito JWKS at import, so no unit test imports it; test the pure predicate (`is_club(account)`) in a `unittest` file instead.

### 3. Training sessions API — jmanage-api
- **Files:**
  - `api/schemas/training_sessions.py` (camelCase via `core/casing.py`: title, date, exercises[{name, durationMinutes, instructions, diagram(JSON)}], status, reviewComment, reviewedBy, reviewedAt).
  - `repositories/training_session_repo_ddb.py` (account_id filter on every read/write; `list_by_workspace`), `repositories/ddb_session.py` getter.
  - `services/training_session_service.py` — state machine draft→sent→approved/rejected; only draft/rejected editable; reject requires a comment; approve/reject only from `sent`; validate exercises size (DDB 400KB item limit).
  - `api/training_sessions.py` — `GET`/`GET /{id}` (all workspace roles), `POST`/`PUT`/`DELETE`/`POST /{id}/send` (`['coach','team_owner']`, admin passes), `POST /{id}/review` (`['admin','team_owner']`); all behind `ClubAccountChecker`.
  - `di.py`, `app.py` wiring.
- **Verification:** `unittest` for the state machine in the service (no auth import); curl each endpoint on a dev deploy: coach can create+send, coach cannot review, admin (who must hold a workspace membership — the account-admin bypass is commented out) can, cross-account id returns 404, tournament account 403.

### 4. Club tournaments / roster / matches / lineups API — jmanage-api
- **Files:**
  - `api/schemas/club_tournaments.py`, repos `club_tournament_repo_ddb.py`, `club_roster_repo_ddb.py`, `club_match_repo_ddb.py`, getters in `ddb_session.py`.
  - `services/club_tournament_service.py` — tournament CRUD (delete cascades roster + matches, fixes finding 3); roster add/bulk-add (returns per-row result so partial failures are visible, finding 7)/update/remove (a roster entry has `userId` or `guestName`, not both); match CRUD with `calendarEventId`; `PUT /matches/{id}/lineup` stores `{entries:[{rosterEntryId, calledUp, status, minutes}], savedAt}` on the match.
  - `api/club_tournaments.py` — reads for all workspace roles; writes `['admin','coach']`; `ClubAccountChecker` on all. Include a "my tournaments" read (tournaments where the caller is rostered) for `my-tournaments-view`.
  - `di.py`, `app.py`.
  - `services/calendar_service.py` + `api/schemas/calendar.py` + `di.py` — optional `clubMatchId` on the calendar event. `_get_needed_updates` drops `None`, so unlinking uses an explicit `clubMatchId: ""` (empty string = unlink) handled in `update`. `CalendarService` receives the club-match repo through `di.py` (check no circular import). On event delete (currently `(id, account_id)`), clear the linked match's `calendar_event_id`; on update of a linked event, sync match `date`/`rival`. `start` is `int | str`: convert to `YYYY-MM-DD` using the account `settings.timezone` (look it up via `AccountService`, default `America/Bogota`), not UTC. This replaces the web's client-side link map and fixes findings 1, 3, 9 server-side.
  - "My tournaments" read: add a `user_id_index` (user_id + id) GSI on `ClubRosterEntry` in Task 1 instead of scanning.
- **Verification:** curl matrix per role; cascade delete leaves no orphans; deleting a calendar event clears `calendarEventId`; bulk roster add with one bad row returns a mixed result.

### 5. Remove the AI assistant and tidy the PR branch — jmanage-web
- **Files** (work in a git worktree of `feat/training-session-planner`, rebased onto `develop`; do not touch the dirty `develop` checkout):
  - delete `src/sections/ai-assistant/`, `src/actions/financial-assistant.js`, `src/pages/dashboard/ai-assistant/`.
  - `src/routes/sections/dashboard.jsx`, `src/routes/paths.js`, `src/layouts/config-nav-dashboard.jsx`, `src/layouts/config-nav-team-owner.jsx` — remove AI route/path/nav entries.
  - `package.json`, `yarn.lock` — remove `@anthropic-ai/sdk`; restore `yarn.lock` to base; confirm `package-lock.json` has no anthropic entry; remove any AI `.env` key references.
  - keep the PR's `src/actions/tours.js` null-guard change (`useGetTour(tourId ? … : null)`), which the Convocado logic needs.
  - `src/locales/langs/{en,es}/common.json` — remove AI strings; check for duplicate keys after rebase.
- **Verification:** `npm run lint` and `npm run build` pass project-wide; `grep -ri anthropic src package.json` is empty.

### 6. Club-only route guards and nav roles — jmanage-web
- **Files:**
  - new hook `src/hooks/use-account-type.js` (same expression as `layout.jsx:49-50`) and a `ClubOnlyGuard` modeled on `pages/dashboard/donation/index.jsx:22`; wrap the training-sessions, club-tournaments and Compromiso analytics routes in `src/routes/sections/dashboard.jsx`.
  - `src/layouts/config-nav-dashboard.jsx` / `config-nav-team-owner.jsx` — make coaches see Training sessions; nav `roles` are matched against `user.role`, not the workspace role, so use the pattern the calendar/attendance entries use.
  - Chrome consistency: check container widths (`maxWidth={false}` in dashboard) per the project rule.
- **Verification:** with a tournament-type account, navigating by URL to each club route redirects; coach sees the nav entry.

### 7. Replace training-sessions mock with the API — jmanage-web
- **Files:** `src/utils/axios.js` (`trainingSessions: '/training-sessions'`); rewrite `src/actions/training-sessions.js` on the `calendar.js` pattern keeping the same exported hook/function names so callers stay untouched (`mutate` on every write); `sections/training/view/session-edit-view.jsx` add the `!session` guard (finding 8); `sections/training/tactical-board.jsx` make `setZoneDraft` updater pure (finding 5, move `addZone` out of the updater); loading/error states and toasts on failed saves; role checks use workspace role `coach|admin|team_owner` consistently with the API.
- **Verification:** browser: create → edit → send as coach; approve and reject (with comment) as admin; unknown id in the URL shows not-found; draw zones, no duplicates; PDF export still works. Reload and a second browser see the same data.

### 8. Replace engagement mock with the API; fix findings — jmanage-web
- **Files:** `src/utils/axios.js` endpoints; rewrite `src/actions/engagement.js` (same exports where possible; drop `storage` event sync and the `mock-` keys); `sections/calendar/calendar-form.jsx` — send `clubMatchId`/tournament on the event create/update instead of a client link map, use the server-returned event id (finding 1), isolate the link call so its failure can't mask a successful save/delete (finding 6), fix date shift (finding 9); `sections/engagement/matches-panel.jsx` — keep Tour-driven "Convocado" but persist lineups through the API and fix the `useEffect` that discards edits (finding 4); delete the reverse-link fallback (`useGetCalendarEventIdForMatch`), which is dead once links are server-side; matches whose calendar event has no Tour just show coach-managed "Convocado"; `roster-panel.jsx` — handle per-row bulk-add results (finding 7); `compromiso-table.jsx` — show jersey `0` (`??` not `||`, finding 10); `sections/overview/analytics/view/compromiso-analytics-view.jsx` and `compromiso-charts.jsx` — verify they read real data and handle empty states.
- **Verification:** browser: create tournament → roster (user + guest) → match from calendar event (category match) → player signs up from another session → "Convocado" updates → save lineup → stats in analytics; delete calendar event → no dangling link; delete tournament → cascade. Then `npm run lint` and `npm run build` project-wide.

### 9. Final review and commit hygiene — all
- **Files:** re-run the 10 review findings against the final code; `/code-review` on each repo's diff. Commit per repo (infra on `main`, api on `develop`, web on the PR branch) with the Claude attribution trailer. **No push, no deploy** without the user's go-ahead.
- **Verification:** each finding recorded with evidence: #2 already fixed in `b1d6e9f` (`scopedKey`); #3 and #7 fixed server-side (the old `engagement.js` is replaced); #1, #4, #5, #6, #8, #9, #10 fixed in the named files.

## jmanage invariants checklist
- [ ] API repo methods filter by `account_id`
- [ ] New Pydantic schemas use camelCase aliases
- [ ] New API services/repos wired through `di.py`
- [ ] Web imports use `src/...` alias
- [ ] SWR mutations call `mutate()` to invalidate cache
- [ ] Schema changes isolated to `jmanage-infra` task(s)
- [ ] Migration scripts (if any) flagged as manual-run — none expected (new tables, no backfill; existing localStorage data is a throwaway mock and is not migrated)

## Follow-ups (out of scope for this PR cycle)
- Deploy to dev: `cdk deploy` the infra stack first (creates the tables; Actions only updates Lambda code), then push jmanage-api `develop` (GitHub Actions `deploy.yml` builds and deploys `jmanage-api-dev`; no manual Docker packaging). Prod (`main`) only on explicit go-ahead.
- Rebuild an AI assistant behind a backend proxy (never a browser API key).
- Push notifications on send/approve, roster autocomplete from real roster (named in the PR as out of scope).
- Reconcile club tournaments with the bracket-organizer `Tournament*` tables if they ever need to converge.
- Repo has both `package-lock.json` and `yarn.lock`; pick one.

## Open questions
- [ ] Assumed default: `team_owner` can both author and review sessions (matches the PR). Confirm.
- [ ] Assumed default: existing localStorage data is not migrated.
- [ ] Assumed default: roster entries carry `userId` XOR `guestName`.
- [ ] Tactical-board diagrams stay inline JSON on the session item; revisit if sessions approach the 400KB item limit.
