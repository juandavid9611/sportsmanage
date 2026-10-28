# Tournament Stats — Materialize Aggregates on Write

**Status:** Approved 2026-05-14 | **Slug:** `tournament-stats-materialization` | **Created:** 2026-05-14

## Goal
Eliminate the `2+R` / `3+R` per-render DynamoDB query patterns across the tournaments module by materializing per-tournament / per-team / per-player aggregates on item write, so read endpoints become single point-reads.

## Approach
Add a denormalized `stats` field to Tournament, TournamentTeam, and TournamentPlayer items. Maintain those fields via a single `aggregator.py` module that is called from `TournamentMatchEventService` (event lifecycle) and `TournamentMatchService` (match status transitions). Refactor every read endpoint listed in the inventory to read from `stats` instead of recomputing. Since there is no prod data, ship without a backfill migration but include a `recompute_tournament(tournament_id)` admin helper for local data already in DynamoDB.

## Affected subprojects
- `jmanage-api` (base branch: `develop`)
- `jmanage-web` (base branch: `develop`) — only minor: drop `useGetTeamDiscipline`'s drill-down dependency if it ends up requiring an event GSI; otherwise no schema-shape changes since the API JSON shape stays the same.
- `jmanage-infra` — **not affected**. DynamoDB items are schemaless, so adding a `stats` attribute requires no CDK change. A `team_event_index` GSI for efficient per-team event queries is **deferred to follow-ups** (see below).

## Original prompt
> Some pages are taking long time to render, probably they need to go to all matches just to have the list of yellow cards and red cards. As this there are some other entities with the same partner. Let's get the list, we are going to refactor code to be loading faster. No worries about existing data. We don't have anything on Prod so we can start from scratch (Just tournaments stuff)

## Lay of the land

- **Hot-paths (the list):** seven aggregation paths, five of them O(R) sequential DDB queries (1 query per match in the tournament). See the conversation above for the table.
- **`batch_list_by_matches` is a sequential Python loop** (`repositories/tournament_match_event_repo_ddb.py:45-47`) — calling code that thinks it's batched is actually doing N queries.
- **All event types matter:** goals/penalties/own_goals/yellow_card/red_card/second_yellow drive different aggregates; the aggregator must handle each.
- **`second_yellow` counts as red** in existing aggregation (`tournament_stats_service.py:60`, `tournament_player_service.py:133`) — preserve this convention in materialized fields.
- **Match score is already eagerly maintained** via `_sync_match_score` on event write; we extend the same pattern to player/team/tournament aggregates.
- **DI**: `get_tournament_stats_service` already wires the four repos needed; `get_match_event_service` wires match_repo + event_repo. The aggregator becomes a stateless helper module, no new DI factory.

## Materialized schema

Added as embedded JSON on existing items (DDB attribute, no GSI change).

```python
class PlayerStats(BaseModel):
    appearances: int = 0
    goals: int = 0
    penalties: int = 0
    own_goals: int = 0
    assists: int = 0
    yellow_cards: int = 0
    red_cards: int = 0  # red_card + second_yellow events

class TeamStats(BaseModel):
    played: int = 0
    won: int = 0
    drawn: int = 0
    lost: int = 0
    goals_for: int = 0
    goals_against: int = 0
    goal_difference: int = 0
    points: int = 0
    yellow_cards: int = 0
    red_cards: int = 0
    form: list[str] = []  # last 5 outcomes: "W"|"D"|"L"

class TournamentStats(BaseModel):
    total_goals: int = 0
    total_yellow_cards: int = 0
    total_red_cards: int = 0
    total_matches: int = 0
    matches_played: int = 0
    average_goals_per_match: float = 0.0
```

## Tasks

### 1. API — `aggregator.py` module — jmanage-api
- **Files:**
  - `jmanage-api/services/tournament_aggregator.py` (new) — pure functions, no I/O:
    - `event_delta(event, sign=+1) -> {player: {...}, team: {...}, tournament: {...}}` — given an event and a sign (+1 add, -1 remove), returns the deltas to apply to player/team/tournament `stats` dicts.
    - `apply_delta(stats_dict, delta) -> stats_dict` — adds delta values to stats (pure function, returns new dict).
    - `match_outcome_delta(match, sign=+1) -> {home_team: TeamStatsDelta, away_team: TeamStatsDelta}` — given a finished match with score, computes the W/D/L + goals_for/against deltas for each team, including points and form-update payload.
- **Verification:**
  - Add a `__main__` test in the file: hand-craft a few events, run `event_delta`, assert the expected counts (e.g., a `yellow_card` event adds `{yellow_cards: 1}` to player, team, and tournament).

### 2. API — extend repos with `update_stats` helpers — jmanage-api
- **Files:**
  - `jmanage-api/repositories/tournament_repo_ddb.py` — add `update_stats(tournament_id, stats_dict)` using `UpdateExpression: SET stats = :s`.
  - `jmanage-api/repositories/tournament_team_repo_ddb.py` — add `update_stats(team_id, stats_dict)`.
  - `jmanage-api/repositories/tournament_player_repo_ddb.py` — add `update_stats(player_id, stats_dict)`.
- All three: also add a small `get_stats_or_default(id) -> dict` helper that returns the persisted `stats` or a zeroed default if missing.
- **Verification:**
  - From a Python REPL: `team_repo.update_stats(tid, {"goals_for": 1})` then `team_repo.get(tid)` → confirm field round-trips.

### 3. API — hook the event service into the aggregator — jmanage-api
- **Files:**
  - `jmanage-api/services/tournament_match_event_service.py` — refactor:
    - On `create_event`: insert event, then call aggregator to compute deltas for the event's player + team + tournament, fetch current stats, apply delta, persist three updates. Keep the existing `_sync_match_score` behavior for the match item.
    - On `update_event`: read the OLD event from DB before applying patch; compute negation-delta for old event, then positive-delta for new event; apply both. Persist.
    - On `delete_event`: compute negation-delta for the event being deleted; apply and persist.
- **Constructor change:** `TournamentMatchEventService` now needs `team_repo`, `player_repo`, `tournament_repo`. Update `di.py:get_match_event_service` to wire them.
- **Verification:**
  - With server running, create a `yellow_card` event via `POST /tournaments/{id}/matches/{mid}/events` → confirm player, team, and tournament items in DDB now have `stats.yellow_cards` incremented.
  - Update that event's type to `red_card` → confirm yellow decremented and red incremented on all three.
  - Delete event → confirm all back to zero.

### 4. API — hook match status transitions — jmanage-api
- **Files:**
  - `jmanage-api/services/tournament_match_service.py` — in `update_match`, when status transitions:
    - `scheduled/postponed → finished`: compute `match_outcome_delta(+1)` and apply to both teams' stats (W/D/L, goals_for/against, points, form). Also update tournament stats (`matches_played += 1`, `matches_remaining -= 1`, `total_goals += match_goals_total`).
    - `finished → scheduled/postponed`: same with `sign=-1`.
    - `live` transitions don't change the W/D/L outcome but DO contribute goals to tournament `total_goals` if events exist; handle via score-recompute path, not here.
  - Also: on match **create** with status `finished` (rare for tests), apply the same +1 delta.
  - On match **delete**: if it was `finished`, apply -1 delta to revert.
- **Verification:**
  - Update a scheduled match to `finished` with a 2-1 score → confirm both teams' `stats.played +1`, winner's `won +1`, loser's `lost +1`, points/GF/GA updated, form updated. Tournament `matches_played +1`, `total_goals +3`.
  - Revert it to `scheduled` → confirm everything decremented.

### 5. API — refactor read endpoints to use stored stats — jmanage-api
- **Files:**
  - `jmanage-api/services/tournament_stats_service.py`:
    - `get_stats(...)` → read `tournament_repo.get(tournament_id)['stats']`, augment with `current_matchweek` / `total_matchweeks` / `champion` (champion stays computed from bracket since it's already cheap). Drop the events scan entirely. **Cost: 1 query.**
    - `get_top_scorers(tournament_id, limit)` → read `player_repo.list_by_tournament(tournament_id)`, sort by `stats.goals` desc, take top `limit`. Join with team names from a single `team_repo.list_by_tournament` call. **Cost: 2 queries.**
    - `get_team_discipline(tournament_id)` → read teams + players, build the summary from `team.stats` + `player.stats`. The per-card drill-down (which match each card happened in) is **kept** for the Sanciones drawer but moved behind an explicit endpoint flag — see Task 7.
  - `jmanage-api/services/tournament_player_service.py`:
    - `_with_batch_stats` becomes `_with_stats` (no batching needed) — just reads `player['stats']`. Add a default zeroed-stats fallback for legacy items.
    - `list_players`, `get_player` use the trivial path. **Cost: 1 query for list, 1 GetItem for single.**
  - `jmanage-api/services/standings_service.py`:
    - `get_standings` and `get_all_standings` read `team_repo.list_by_tournament(...)` once, build standings from each team's `stats` field, sort by points → GD → GF (and form for tiebreakers if configured). **Cost: 1 query.**
- **Verification:**
  - Hit `/tournaments/{id}/stats`, `/top-scorers`, `/team-discipline`, `/players`, `/standings` and confirm responses match what the old code would have computed (use a small test tournament with hand-crafted data). 
  - In server logs (or via prints temporarily), confirm only 1–2 DDB calls per endpoint.

### 6. API — `recompute_tournament` admin helper — jmanage-api
- **Files:**
  - `jmanage-api/services/tournament_aggregator.py` — add `recompute_tournament(tournament_id, *, match_repo, event_repo, team_repo, player_repo, tournament_repo) -> dict` that:
    1. Zeroes out tournament + all teams + all players stats.
    2. Walks all finished matches, applies match_outcome_delta to teams + tournament.
    3. Walks all events (across all matches), applies event_delta to player + team + tournament.
    4. Persists all updated stats.
  - `jmanage-api/api/tournaments.py` — add `POST /{tournament_id}:recompute-stats` (ADMIN), returns a summary `{teams_updated, players_updated, events_processed}`.
- **Verification:**
  - Call `POST /tournaments/<tid>:recompute-stats` on a tournament with existing local data; confirm stats fields populate and subsequent read endpoints return expected aggregates.
  - Idempotency: call twice → second call produces identical result.

### 7. API — team discipline: split summary vs drill-down — jmanage-api
- **Files:**
  - Keep `GET /tournaments/{id}/team-discipline` as the **summary** endpoint (uses materialized stats — fast).
  - The per-card drill-down (each card's match) is what's expensive today. Two acceptable v1 strategies, plan picks (a):
    - **(a) Lazy drill-down per team** (chosen): add `GET /tournaments/{id}/teams/{team_id}/cards` that fetches events for that team only, by scanning the team's matches (still O(R) but only when user opens a team in the drawer, and only the one tournament's matches that involve that team — typically half).
    - **(b) New GSI on TournamentMatchEvent** partitioned by `team_id` — single query, but requires CDK infra change. **Defer** to follow-ups.
  - `jmanage-api/services/tournament_stats_service.py` — `get_team_discipline` returns summary only (no `players[].cards` list — only counts).
  - `jmanage-api/services/tournament_stats_service.py` — new method `get_team_cards(tournament_id, team_id)` returning the per-card list with match info (used by the drill-down).
- **Verification:**
  - Sanciones drawer summary loads instantly (1–2 queries).
  - Clicking into a team triggers the drill-down endpoint (small additional latency on first expand). Web side: update `useGetTeamDiscipline` to fetch summary only; expanding a team triggers a new `useGetTeamCards(tournamentId, teamId)` hook.

### 8. Web — adapt to new shape — jmanage-web
- **Files:**
  - `jmanage-web/src/actions/tournament.js` — add `useGetTeamCards(tournamentId, teamId)`. Existing `useGetTeamDiscipline` stays but consumes the lighter response (no `players[].cards`).
  - `jmanage-web/src/sections/tournament/team-discipline-table.jsx` — when a team row expands, fetch cards lazily via `useGetTeamCards`. The summary chips (yellow/red counts per team and per player) come from the summary response.
- **Verification:**
  - `npm run lint` clean, `npm run build` clean (project-wide gates per the skill).
  - Sanciones drawer summary renders fast; expanding a team triggers one extra request; clicking a card chip navigates to match detail.

## jmanage invariants checklist
- [x] API repo methods filter by `account_id` — N/A (we read/write existing items by id; tenancy already enforced upstream by `_require_tournament` / `_get_public_or_404`).
- [x] New Pydantic schemas use snake_case (matches existing tournament module convention; tournament endpoints don't apply camelCase aliases — see `api/schemas/tournaments.py` shape).
- [x] DI: `get_match_event_service` factory in `di.py` extended to inject `team_repo`, `player_repo`, `tournament_repo` into the event service.
- [x] No CDK changes this round.
- [x] No migration scripts — we ship the `recompute_tournament` admin endpoint instead. User has authorized starting from scratch on local data.

## Follow-ups (out of scope for this PR cycle)
- **`team_event_index` GSI** on `TournamentMatchEvent` (partition: `team_id`, sort: `match_id#event_index`) — would make the team-discipline drill-down O(1) instead of O(team-matches). Add when card-heavy traffic warrants it; today's lazy-per-team fetch is acceptable.
- **Apply the same materialization pattern to other domains** (payments, orders, calendar) — the user flagged they have the same shape. Out of scope here.
- **Champion field on Tournament**: currently computed from `tournament.bracket.final[0].winner_team_id`. Could materialize as `tournament.stats.champion_team_id` updated when bracket finalist is set. Defer — bracket reads are already cheap (single item).
- **Deploy chain**: after merge, repackage Lambda (`cd jmanage-api && ./package_for_lambda.sh`) and `cd jmanage-infra && cdk deploy`. Not in scope.

## Open questions (resolved)
- [x] **Backfill strategy?** → Recompute admin endpoint (Task 6). User confirmed local data can be reseeded.
- [x] **GSI for per-team events?** → Deferred. Lazy drill-down per team is good enough for v1.
- [x] **Match status `live` contribution to tournament `total_goals`?** → Track via score updates only; not via `played` (which only flips on `finished`). Aggregator handles this naturally because score-on-event updates the match score, and a separate path increments tournament `total_goals` when goal events fire.
