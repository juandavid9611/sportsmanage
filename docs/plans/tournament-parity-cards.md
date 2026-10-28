# Tournament: En-Vivo Parity + Per-Team Cards

**Status:** Approved 2026-05-13 | **Slug:** `tournament-parity-cards` | **Created:** 2026-05-13

## Goal
Close the read-only gap between the public "en vivo" tournament view and the authenticated view, and add a per-team yellow/red card summary that can be drilled into per player.

## Approach
Two cooperating slices: (1) extend the public API surface with the read-only endpoints the public web view is currently missing (bracket, single-match-with-events, per-tournament players), and update the public web view to consume them — reusing the existing `MatchEventTimeline` and `BracketView` components rather than building new ones. (2) Add a single new "per-team discipline" aggregator (`get_team_discipline` on `TournamentStatsService`) exposed via both authenticated and public endpoints, rendered as a new "Disciplina" tab/sub-section in both web views using the existing MUI Table + `StatTile` patterns.

## Affected subprojects
- `jmanage-api` (base branch: `develop`)
- `jmanage-web` (base branch: `develop`)
- `jmanage-infra` — **not affected**. The existing `TournamentMatchEvent` table and `match_index` GSI are sufficient. A `(team_id, event_type)` GSI is logged as a follow-up if/when card-heavy traffic grows.

## Original prompt
> Refine Tournaments feature, two sub-tasks:
> 1. Improve "en vivo" (public/unauthenticated live) tournaments view by bringing it to feature parity with the authenticated version. Need to scope exactly what the gap is.
> 2. Add a quick way to see red cards and yellow cards aggregated per team (and per player within the team).
> Both touch the Tournament domain (TournamentMatch + TournamentMatchEvent).

## Lay of the land

- **API auth router** (`jmanage-api/api/tournaments.py`, 1–828): 40+ endpoints. Match-events live at `POST/PATCH/DELETE /matches/{match_id}/events` (683–713).
- **API public router** (`jmanage-api/api/public_tournaments.py`, 1–133): 8 endpoints, gated by `is_public` flag via helper `_get_public_or_404`.
- **Existing card aggregation patterns to reuse:**
  - `TournamentStatsService.get_stats` (`services/tournament_stats_service.py:45-61`) — already batches events by match and tallies tournament-level yellow/red.
  - `TournamentPlayerService._with_batch_stats` (`services/tournament_player_service.py:119-147`) — per-player card aggregation; can lift into the new team aggregator.
- **API DI factories** to extend (`di.py:129-176`): `get_tournament_stats_service` already wires `match_repo + event_repo + team_repo + player_repo` — it is the natural home for the new team-discipline method.
- **Auth web view** (`jmanage-web/src/sections/tournament/view/tournament-detail-view.jsx`): phase-based state machine, currently no "Disciplina" surface.
- **Public web view** (`jmanage-web/src/sections/tournament/public-tournament-detail-view.jsx`): tab-based, `TABS` array at lines 57–62. Missing bracket tab, missing match-event details on rows.
- **Reusable web components:**
  - `MatchEventTimeline` (`src/sections/tournament/match-event-timeline.jsx`) — already renders sorted events with yellow/red badges; drop into `PublicMatchRow`.
  - `BracketView` (`src/sections/tournament/bracket-view.jsx`) — already read-only-renderable; reuse directly in the public view by hiding edit affordances.
  - `EVENT_CONFIG` (`src/sections/tournament/match-row.jsx:28-36`) and `StatTile` (`src/sections/tournament/stats-overview.jsx:125-188`) for consistent visuals.
- **Web hooks pattern** (`src/actions/tournament.js`): every authenticated `useGetX` has a `useGetPublicX` twin using `publicFetcher` against `/public/tournaments/...`. We add 4 new twins.

## Tasks

### 1. API — `get_team_discipline` service method — jmanage-api
- **Files:**
  - `jmanage-api/services/tournament_stats_service.py` — add `get_team_discipline(tournament_id) -> list[TeamDisciplineRow]`. Reuse the batch-events-by-match loop already in `get_stats` (lines 45–61). For each team in `team_repo.list_by_tournament(...)`, accumulate per the chosen schema below, plus a `players: [{player_id, name, yellowCards, redCards}]` drill-down (sorted by `redCards` desc, then `yellowCards` desc, then name).
  - `jmanage-api/api/schemas/tournaments.py` — add `TeamDisciplineRow` and `TeamDisciplinePlayer` Pydantic models with camelCase aliases via the same `model_config` pattern existing schemas use (search `populate_by_name` in this file).
- **Schema decision (default — matches existing aggregation in `get_stats:60` and `player_service:133`):**
  ```python
  class TeamDisciplinePlayer(BaseModel):
      player_id: str
      name: str
      yellow_cards: int       # only `yellow_card` events
      red_cards: int          # `red_card` + `second_yellow` events (both are sending-offs)

  class TeamDisciplineRow(BaseModel):
      team_id: str
      name: str
      yellow_cards: int
      red_cards: int          # merged: red_card + second_yellow
      total_cards: int        # yellow_cards + red_cards
      players: list[TeamDisciplinePlayer]
  ```
  This matches the **existing** codebase convention. If the user wants to break out `second_yellow_cards` as its own field for analytic distinction, see Open Questions.
- **Verification:**
  - Confirm `red_card` and `second_yellow` both increment `red_cards` (matches `tournament_stats_service.py:60` and `tournament_player_service.py:133`).
  - With server running (`source .venv/bin/activate && python app.py`), `/docs` shows the new schemas with camelCase field names on the wire (`yellowCards`, `redCards`, `totalCards`).

### 2. API — endpoints for per-team discipline (auth + public) — jmanage-api
- **Files:**
  - `jmanage-api/api/tournaments.py` — add `GET /{tournament_id}/team-discipline` (auth: `ALL_ROLES`). Wire via `Depends(get_tournament_stats_service)`. Place it next to `/{tournament_id}/stats` (~line 792).
  - `jmanage-api/api/public_tournaments.py` — add `GET /{tournament_id}/team-discipline`. Mirror the existing `/{tournament_id}/stats` handler (lines 108–120): call `_get_public_or_404` first, then the same service method.
- **Verification:**
  - `curl -H "Authorization: Bearer <token>" -H "x-account-id: <id>" http://localhost:8085/tournaments/<id>/team-discipline` returns the per-team list with player drill-down.
  - `curl http://localhost:8085/public/tournaments/<is_public_id>/team-discipline` returns same shape, no auth.
  - From a different `x-account-id`, the auth endpoint returns 404/empty (tenancy).
  - For a non-public tournament, the public endpoint returns 404.

### 3. API — public parity endpoints — jmanage-api
- **Files:**
  - `jmanage-api/api/public_tournaments.py` — add three endpoints, each calling `_get_public_or_404` then the existing service:
    - `GET /{tournament_id}/bracket` (mirrors auth `tournaments.py:743-752` — uses `tournament_service.get_bracket(...)`).
    - `GET /{tournament_id}/players` (mirrors auth `tournaments.py:393-403` — supports `team_id` query param via `tournament_player_service.list_players`).
    - `GET /{tournament_id}/matches/{match_id}` (mirrors auth `tournaments.py:537-551` — returns match including events).
- **Verification:**
  - For a public tournament, each new endpoint returns expected JSON; for a non-public tournament each returns 404.
  - The match-with-events endpoint includes the `events` array with the yellow/red entries already in DDB.

### 4. Web — new SWR hooks — jmanage-web
- **Files:**
  - `jmanage-web/src/actions/tournament.js` — add hooks mirroring existing public patterns. Exact signatures:
    - `useGetTeamDiscipline(tournamentId)` → `{ teamDiscipline, teamDisciplineLoading, teamDisciplineError }` (auth, `fetcher`).
    - `useGetPublicTeamDiscipline(tournamentId)` → same shape (`publicFetcher`).
    - `useGetPublicBracket(tournamentId)` → `{ bracket, bracketLoading, bracketError }`.
    - `useGetPublicPlayers(tournamentId, teamId)` → `{ players, playersLoading, playersError }`. `teamId` is optional; when `undefined`, returns all players in the tournament (matches auth behavior at `/players?team_id=`).
    - `useGetPublicMatch(tournamentId, matchId)` → `{ match, matchLoading, matchError }`. Two params only — no `filters`. Returns the full match object including the `events` array.
  - Update `endpoints` map in `src/utils/axios.js` if it uses path constants for these (check first; the file may build paths inline).
- **Verification:**
  - From the browser console with the dev server running (`npm run dev`), call each hook via a small temporary harness on a test page; confirm data shape matches the API responses.

### 5. Web — bracket on public view — jmanage-web
This task is **not** a drop-in reuse. `BracketView` (`src/sections/tournament/bracket-view.jsx`) currently always renders admin affordances. Three concrete edits are required:
- **Files:**
  - `jmanage-web/src/sections/tournament/bracket-view.jsx` — make it read-only-capable:
    1. Add a `readOnly: boolean` prop (default `false`) to the component signature.
    2. Where `MatchCard` is instantiated (~lines 365–383), conditionally pass `onNavigate={readOnly ? undefined : ...}` and `onCreate={readOnly ? undefined : ...}`. The existing `{hasMatch && ...}` / `{canCreate && ...}` conditional rendering inside `MatchCard` (lines 685–714) will naturally hide the buttons when callbacks are undefined.
    3. Gate the "Generate bracket" dialog trigger and any header admin buttons (look near lines 69, 279, 306 — confirm during implementation) behind `!readOnly`.
    4. If `readOnly`, also switch the data hook from `useGetBracket` to `useGetPublicBracket` (Task 4) — either via a `usePublic` prop or by accepting a `bracket` prop directly to fully decouple. Recommended: accept `bracket` + `loading` as props so the parent picks the hook; this is the cleanest split.
  - `jmanage-web/src/sections/tournament/public-tournament-detail-view.jsx` — add a new tab `{ value: 'bracket', label: 'Llaves' }` to the `TABS` array (lines 57–62). Only show the tab when the tournament has a knockout phase (mirror the gating the auth view uses — confirm during implementation, likely `tournament.has_knockout` or `bracket?.matches?.length > 0`). When active, fetch via `useGetPublicBracket` and pass `bracket` + `loading` to `<BracketView readOnly bracket={bracket} loading={loading} />`.
- **Verification:**
  - Open the public route `/tournaments/<id>` for a public tournament with a knockout phase; confirm the "Llaves" tab renders the bracket with **no** edit affordances (no Advance, no Edit, no Generate dialog trigger, no New Match button).
  - Authenticated view still renders unchanged — open the dashboard tournament detail's eliminatorias phase and confirm all admin actions still work.

### 6. Web — inline match events on public match list — jmanage-web
- **Files:**
  - `jmanage-web/src/sections/tournament/public-tournament-detail-view.jsx` — locate `PublicMatchRow` (inline in this file per the survey). Add an expandable section that, when opened, renders `<MatchEventTimeline events={match.events} />`. Fetch events lazily via `useGetPublicMatch` (introduced in Task 4) only on expand, to avoid N requests per matchweek render.
  - `jmanage-web/src/sections/tournament/match-event-timeline.jsx` — confirm it doesn't depend on auth-only props; if it does, add a passthrough that accepts events from a public hook.
- **Verification:**
  - On the public view, click a match in the matches tab; expanded panel shows yellow/red/goal events with minute, player name, team, and the same icon/colors as the auth view.
  - Network panel: only one extra request per expansion (no fan-out).

### 7. Web — public top-scorers parity — jmanage-web
- **Files:**
  - `jmanage-web/src/sections/tournament/public-tournament-detail-view.jsx` — locate `PublicTopScorers` (inline). Add `Penaltis` and `Autogoles` columns mirroring `TopScorersTable` (`src/sections/tournament/top-scorers-table.jsx`).
  - Confirm the existing `/public/tournaments/{id}/top-scorers` already returns `penalty_goals` and `own_goals` per scorer; if not, surface the gap (probably the API already returns them since auth uses the same service).
- **Verification:**
  - On a public tournament, top-scorers tab now shows the same 6 columns the auth view shows.

### 8. Web — "Disciplina" tab on public view — jmanage-web
- **Files:**
  - `jmanage-web/src/sections/tournament/team-discipline-table.jsx` (new) — sortable table with columns: team logo + name, yellow, red+secondYellow, total. Each row is expandable to show per-player breakdown (player name, yellow, red). Uses MUI Table + Skeleton (matches `TopScorersTable` pattern) and reuses `EVENT_CONFIG` for icons.
  - `jmanage-web/src/sections/tournament/public-tournament-detail-view.jsx` — add `{ value: 'discipline', label: 'Disciplina' }` to `TABS`. Render `<TeamDisciplineTable tournamentId={id} usePublic />` when active.
- **Verification:**
  - "Disciplina" tab on public view shows a row per team sorted by total cards desc.
  - Expanding a row reveals players with non-zero card counts.
  - Empty state ("Sin tarjetas todavía") shows when no events exist yet.

### 9. Web — "Disciplina" sub-section on authenticated view — jmanage-web
- **Files:**
  - `jmanage-web/src/sections/tournament/view/tournament-detail-view.jsx` — surface `<TeamDisciplineTable tournamentId={id} />` (auth variant). Default placement: add a sub-section inside `fase_grupos` phase next to the standings sidebar, OR add a new top-level phase value `disciplina`. **Default in this plan: sub-section inside `fase_grupos`** — fewer architecture changes; user can promote it later.
- **Verification:**
  - Auth dashboard tournament detail → fase_grupos phase shows the discipline panel.
  - Confirms data parity with the public version for the same tournament.

### 10. Web — public team roster view — jmanage-web
- **Files:**
  - `jmanage-web/src/sections/tournament/public-team-roster.jsx` (new) — read-only team detail panel: team header (logo, name, primary color accent, manager name if returned) + player list grouped by position (`goalkeeper`, `defender`, `midfielder`, `forward`). Uses MUI Table + Skeleton (mirror `TopScorersTable`).
  - `jmanage-web/src/sections/tournament/public-tournament-detail-view.jsx`:
    - Add `{ value: 'teams', label: 'Equipos' }` to `TABS`.
    - New `PublicTeamsGrid` inline component: small grid of clickable team cards (logo + name + chip with player count). Click a card → opens an MUI `Dialog` (or `Drawer` on mobile) with `<PublicTeamRoster tournamentId={id} teamId={selectedTeamId} />`.
    - Reuse `useGetPublicTeams` (already exists, line 530 of `actions/tournament.js`) for the grid; reuse `useGetPublicPlayers(tournamentId, teamId)` (Task 4) inside the roster.
  - Also link in from `PublicMatchRow` / standings rows: team name/logo becomes clickable → opens the same Dialog with the right team selected. Use a shared `openTeamRoster(teamId)` callback held in the view's local state.
- **Verification:**
  - Public view → "Equipos" tab shows a grid of team cards.
  - Clicking a team opens a Dialog with the team header and player list grouped by position.
  - Clicking a team name from inside the matches tab opens the same Dialog without re-mounting the entire view.
  - No admin affordances visible (no "Edit Team", no document uploads).

### 11. Web — public match-detail page — jmanage-web
- **Files:**
  - `jmanage-web/src/routes/paths.js` — add `publicTournaments.match(id, matchId)` path builder.
  - `jmanage-web/src/routes/sections/main.jsx` (lines 18–35) — add a public route `tournaments/:id/matches/:matchId` rendering a new lazy page.
  - `jmanage-web/src/pages/tournament/public-match-detail.jsx` (new) — thin page wrapper that pulls `id` and `matchId` from `useParams()` and renders `<PublicMatchDetailView />`.
  - `jmanage-web/src/sections/tournament/public-match-detail-view.jsx` (new) — read-only match detail: header (matchweek/round, status chip, kickoff time, venue if present), big score with both team logos and names, `<MatchEventTimeline events={match.events} />`, and two-column lineup section using `useGetPublicPlayers(tournamentId, teamId)` for each side. Use `useGetPublicMatch(tournamentId, matchId)` (Task 4) as the primary data source; if match is `in_progress`, set `refreshInterval: 15000` matching the live-match polling pattern used by `useGetPublicMatches` (line 546 of `actions/tournament.js`).
  - Update `PublicMatchRow` inside `public-tournament-detail-view.jsx` to wrap the row in a Link to `paths.publicTournaments.match(id, match.id)`. The inline expandable event preview from Task 6 stays — both work together (preview-on-row + drill-into-page).
- **Verification:**
  - Visit `/tournaments/<public_id>/matches/<match_id>` directly: page loads without auth, shows match metadata, event timeline (cards/goals/subs with same icons as the dashboard), and lineups grouped by team.
  - In-progress match auto-refreshes every 15s.
  - Browser back returns to the matches tab of the parent tournament view.
  - No admin affordances visible.

## jmanage invariants checklist
- [ ] API repo methods filter by `account_id` — N/A (no new repo methods; aggregation uses existing repos via service)
- [ ] New Pydantic schemas use camelCase aliases — applies to `TeamDisciplineRow`, `TeamDisciplinePlayer` (Task 1)
- [ ] New API services/repos wired through `di.py` — `get_tournament_stats_service` already wires required repos; only adds a method (Task 1)
- [ ] Web imports use `src/...` alias — applies to new `team-discipline-table.jsx`
- [ ] SWR mutations call `mutate()` to invalidate cache — N/A (all new hooks are reads only)
- [ ] Schema changes isolated to `jmanage-infra` task(s) — N/A (no schema changes)
- [ ] Migration scripts (if any) flagged as manual-run — N/A

## Follow-ups (out of scope for this PR cycle)
- **Per-team-card GSI optimization**: add a GSI on `TournamentMatchEvent` partitioned by `team_id` with `event_type` as sort key. Skip until card traffic warrants it; current in-memory aggregation is acceptable for tournament-scale data.
- **Match-detail event entry parity** in public view: not in scope — public is read-only by design.
- **Deploy chain**: after merge, repackage Lambda (`cd jmanage-api && ./package_for_lambda.sh`, Docker required) and `cd jmanage-infra && cdk deploy`. This skill / develop-new-work does not deploy.

## Open questions (resolved 2026-05-13)
- [x] **Disciplina on authenticated view?** → Both auth + public (Tasks 8 + 9 retained).
- [x] **Parity scope?** → Bracket + inline events + scorer columns + **team roster (Task 10)** + **public match-detail page (Task 11)**.
- [x] **`second_yellow` accounting?** → Merged into `redCards` (matches existing codebase aggregation).
