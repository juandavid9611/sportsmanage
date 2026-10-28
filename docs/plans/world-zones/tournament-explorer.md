# Zone spec: Tournament Explorer (`tournament-explorer`)

Grounded in: `api/public_tournaments.py`, `services/{tournament,tournament_match,tournament_match_event,standings,tournament_stats,tournament_team,tournament_player}_service.py`; web (origin/develop) `src/actions/tournament.js` (public hooks), `src/sections/tournament/public-*`; read-only scan of the prod Copa Samba 2026 item and its teams/matches/events/players.

## 1. Purpose and questions per audience
- Public/visitor: Who won? How did the group go, who got through, what was the final? Walk me through the story of the tournament.
- Player/team manager: Where did we finish, who did we play, when is the next match (in progress)?
- Organiser (dev full-data mode): Is the bracket coherent, are matches missing events, who scores most?
- Entry: Clubhouse/Trophy Hall (cup per finished tournament with champion badge; "live" lamp for in-progress). Click => camera flies to the tournament scene.

## 2. The real data (Copa Samba 2026, `trn_37ac...`) and gaps
- Tournament: `hybrid`, `finished`, public, `current_matchweek=7`, `rules.total_matchweeks=7`, `team_count=16`, location Bogota, `stats` {63 played, 266 goals, 223 yellow, 28 red}. `start_date`/`end_date`/`season`/`num_teams` are EMPTY; `teams_per_group=4` is stale.
- Groups: 2 (Grupo A, Grupo B), 8 teams each (NOT 4 groups of 4), `advancement_slots=4` each; `groups[].teams` has 8 ids each. 28 group matches per group = single round robin, matchweeks 1..7, all finished, 7 played per team.
- Bracket keys: `quarterFinals`(4), `semiFinals`(2), `final`(1). Slot fields: `team1_id, team2_id, match_id, winner_team_id, score{team1,team2}, status`, plus `seed1/seed2` only on the first round. Every slot is finished, every `match_id` resolves, teams match, scores match, winner is a participant, all 16 team ids resolve to names/logos/colours.
- Matches: 64 (63 finished, 1 scheduled). Fields: `home/away_team_id, date, venue, matchweek, round, group_id, status, score_home, score_away`. Knockout matches have `matchweek=0` and `round` set; group matches have `round=""` and `group_id`.
- Events: 559 (goal 240, yellow 223, substitution 36, red 28, penalty_scored 25, penalty_missed 6, own_goal 1). Fields: `type, minute(0-94), stoppage_time, player_id, assist_player_id, team_id, event_index`. Goals recomputed from events equal stored scores in all finished matches.
- Players: 380 (7-31 per team); stats materialised on item.
- Champion: winner of `final` (4-1, 18 Oct 2026) = team "Kanto League". Group stage ran 12 Jun to ~29 Aug; QF 6-7 Sep; SF 27-30 Sep; final 18 Oct.
- GAPS/RISKS (the visualisation must tolerate each):
  1. One orphan `scheduled` QF match (0-0, 6 Sep) that is not referenced by any slot: never draw bracket matches from the matches list alone; slots own the bracket, orphans are listed as "unassigned" or hidden.
  2. One finished QF ended 0-0 with no penalty data (only `winner_team_id` on the slot): show "winner on penalties/decision" when score is level and winner is set.
  3. ~150 of 559 events have an EMPTY `player_id` (team-only events), a few reference deleted players: render "Jugador no registrado" with team colour, never crash.
  4. 2 finished matches have 0 events (still show score).
  5. Date strings come in two shapes (`...:00+00:00` and `...Z` with ms): parse with `new Date`, never string-compare formats. Group matches have mixed wall-clock gaps: a "matchweek" spans up to ~5 weeks, so the scrubber steps by matchweek, not calendar days.
  6. `venue` empty in 38 of 64 matches; free text with inconsistent spelling: show only when present.
  7. Public bracket and standings are keyed by team id only: names come from `/teams`.
  8. In-progress tournaments: bracket slots may have null team ids (TBD), `status: pending`, score values null, `current_matchweek` < total; knockout-only types have `groups: []`; league type has no bracket (`{}`).

## 3. API usage (existing public endpoints only; NEW endpoints: none required)
List page: `GET /public/tournaments` (items + counts_by_status; includes groups/bracket). Scene load (6 calls, parallel, SWR-cached by URL): `/public/tournaments/{id}`, `/teams`, `/matches`, `/standings` (per-group + overall), `/top-scorers`, `/bracket` (also inside the tournament payload: derive from it and skip this call, 5 calls). On demand: `/matches/{mid}` (events) when a match is opened; prefetch on hover of a card is optional. Players (`/players`) NOT fetched in default mode (events carry `player_id`; names come from top scorers plus the match detail endpoint; if needed, one `/players` call, lazily, when the first panel with events opens, because events show only ids).
Budget: 5 calls on entry, +1 per opened match (cache forever once finished). Caching: finished tournament => `revalidateOnFocus:false`, `refreshInterval:0`, dedupe 10 min. In progress: matches + bracket + standings refresh every 30 s (15 s while any match is `live`, mirroring `useGetPublicMatches`), pause when tab hidden. Standings at a past matchweek are COMPUTED CLIENT-SIDE from finished matches up to that week (3/1/0 from `rules.points_per_*`, tiebreakers goal diff, goals for), never an API call.
Optional later (not blocking): `champion` on the public list (Clubhouse spec task A); until then derive champion from `bracket.final[0].winner_team_id` (needs the detail call per finished tournament; the list payload already carries `bracket` so no extra call).

## 4. Scene design
Camera flies from Clubhouse to a tournament "island" placed as a dynamic zone; others dim. Light diorama, team colour (`primary_color`) as accent blocks.
```
   N (later rounds, higher ground)
                         [ PODIUM + CUP ]  <- champion
                              |  ramp
                       ( FINAL STADIUM )   h=4
                       /              \
              [SF1] h=3                [SF2] h=3
              /     \                  /     \
          [QF1]     [QF2]          [QF3]     [QF4]   h=2   <- knockout road, ascending
              \_______ road from group exits _______/
   +----------------+   advancement gates (top-4)   +----------------+
   |   GROUP A      |=====>  (4 gates)  <=====      |   GROUP B      |  h=0
   | 8 table blocks |                                | 8 table blocks |
   | + 28 tiles (7 wk strips)                        |                |
   +----------------+                                +----------------+
   S (start, scrubber at wk 0)                [TIMELINE SCRUBBER, screen overlay]
```
- Group: a small pitch platform with a stacked block tower per team (height = points, width = games played, top 4 get a green gate-lit block); mini league-table card on hover. Match tiles in a strip under the pitch, one row per matchweek (7), columns = matches in that week.
- Match tile: small flat pitch tile coloured by state (upcoming: outline; live: pulsing ring; finished: filled, winner side lit); score floats as a tiny sprite only when zoomed (LOD).
- Bracket: platforms rise by round (`roundOf32 < roundOf16 < quarterFinals < semiFinals < final`, derive from bracket keys, unknown keys appended), connected by road segments following `mi // 2` (same rule as `advance_winner`); empty slot = ghost platform "TBD". Hybrid group exits feed `seed1/seed2` slots via dashed roads.
- Generalisation: league-only = group pitch only (single table, `groups: []` => one virtual group from overall standings), matchweek strips, champion = rank 1 once `current_matchweek >= total_matchweeks`; knockout-only = bracket road only, first round on the ground. Hybrid with N groups = groups on an arc/grid of max 4 per row. Byes (null team) = pass-through platform.

## 5. WorldCard and Panel
- WorldCard (hover): match => "Home 3-2 Away", date, venue (if any), state chip (LIVE/FINAL/UPCOMING), stage name. Group => name, leader, "matchweek 7/7". Platform => round name, "2 of 4 played". Trophy => champion name.
- Panel (click match): header score + teams + logos; events timeline from `/matches/{mid}` ordered by `event_index`/minute (goal, penalty, own goal, assist, yellow, red, substitution; stoppage as `45+2`); team-only events labelled generically; standings snippet for the match's group; top-scorers (top 5). Panel (stage): full table / list of matches / bracket round. Panel (tournament): rules summary, top scorers (top 10), totals (goals, cards).
- States: skeleton, empty ("Sin partidos"), error + retry, 404 (not public).

## 6. Interactions and motion
Flight camera (reduced-motion: cut). Hover shows card, click pins + opens panel, Esc closes, camera focus eases to selected stage. Scrubber: discrete steps `Inicio, J1..J7, Octavos?, Cuartos, Semis, Final` built from `deriveTimeline()`; play/pause at 1 step/1.5 s. Each step: tiles in that step "flip" to finished, standings blocks grow/reorder (spring 600 ms), when group stage ends the gate lights and teams "travel" on the road to their QF slot, bracket platforms fill in, final ends with confetti and trophy rise. Reduced-motion: state swaps instantly. In progress: "now" marker pin on the current step, next matches pulse and show a countdown (`date - now`, hh:mm), auto-refresh per section 3, scrubber default = now, "Live" button jumps back.

## 7. Scale and fallbacks
Derive everything from data: Copa Samba = 16 teams, 2x8, 64 matches, 7 weeks. 64 teams (e.g. 8 groups of 8, 224 group matches + 15 KO): one `InstancedMesh` for tiles (colour/state per instance attribute), one for table blocks, one for platforms; text sprites only within LOD radius (<25 u) and for the selected stage; cards are DOM so max 1 pinned + 1 hover; stage-level LOD (far = stage silhouette + label). Budget: <=250 draw calls, <=200k triangles, DPR cap 1.5, no per-frame React state, pick via raycast on instanced meshes. Mobile/no-WebGL: list view = stage accordion (groups tables, matchweek lists, bracket as a nested column view) reusing the same derived model. Accessibility: roving tabindex Stage > Match (arrow keys inside a stage, Enter opens the panel, `[`/`]` step the scrubber), aria-live announcing results as the scrubber moves, canvas aria-label, text alternative = tables identical to the public tournament page (standings, matches, bracket list, top scorers) in a visually hidden/toggleable "Data" tab.

## 8. Privacy (leaks found in public endpoints)
Allowed in 3D: team names/logos/colours, scores, standings, dates, venue, top scorers (name + number), events with player names (already public pages).
LEAKS TO FIX (API, separate task, none block the explorer; the explorer must not render these fields):
- `GET /public/tournaments/{id}/players` returns raw player items: `id_number` is present for 380/380 players (national ID), plus `avatar_url`. Must allowlist (`id,name,number,position,team_id,stats,avatar_url`).
- `GET /public/tournaments/{id}/teams` returns raw team items: `contact_email` (16/16), `contact_phone` (13/16), `manager_name`, `manager_user_ids`, `owner_user_id`, `documents` (presigned URLs), `rules_accepted`.
- `GET /public/tournaments`, `/{id}`: raw tournament item incl. `account_id`, `payments_enabled`, `rules.*_fee`, `options`. `/matches/{mid}` returns the full match item (no PII; fine).
Explorer rule: pick explicit fields in the data layer (`pickTeam`, `pickPlayer`) so a later API allowlist cannot break it and PII never reaches component props.

## 9. Implementation tasks and file ownership
Owned: `src/sections/world/tournament/{index.js (registry descriptor), derive.js, timeline.js, scene/*, card.js, panel.jsx, list-view.jsx, use-tournament-data.js, __fixtures__/copa-samba.json}`. Shared edits (one-liners): layer registry entry (dynamic zone per public tournament), Clubhouse cup click => `focusZone('tournament:'+id)`, i18n keys (world ns), smoke-harness case list. No API change required.
Pure functions (`derive.js`, `timeline.js`, node tests on a sanitised fixture shaped like Copa Samba: 2 groups x 8, 3 rounds, orphan scheduled QF, 0-0 QF with winner, empty `player_id` events, both date formats):
`deriveStages(tournament, teams, matches, bracket, standings)` => `{type, groups[{id,name,teams,matchesByWeek}], rounds[{key,slots[{id,team1,team2,score,winner,matchId,state}]}], champion, orphans}`; `roundOrder(keys)`; `matchState(match, now)`; `championOf(bracket, standings, tournament)`; `standingsAt(matches, rules, groupTeams, step)`; `deriveTimeline(stages)` => ordered steps with `{matchesFinished, standingsRows, filledSlots}`; `nextMatches(matches, now)`; `layoutStages(stages)` => deterministic positions; `cardRows`, `pickTeam/pickPlayer`.
Acceptance (no browser): fixture gives 2 groups, 8 teams each, 28 tiles each, 7 steps; rounds order QF, SF, F; champion "Kanto League"; orphan excluded from slots; level score + winner flagged `decidedByPenalties`; `standingsAt(final step)` equals API standings order for both groups; step 0 has all tiles upcoming and zero filled slots; an in-progress fixture (cut after J5) gives `nextMatches` non-empty, TBD ghost slots, no champion; knockout-only and league-only fixtures produce valid layouts; 64-team synthetic fixture stays within instance counts; JSON of card/panel props contains none of `id_number, contact_email, contact_phone, account_id`; smoke harness mounts the scene for all three fixtures with no throw; `npm run lint` and `npm run build` project-wide pass.
Owner must eyeball: platform heights and road readability, scrubber pacing, tile score legibility at default zoom, champion podium moment, mobile list view density, colour contrast of team accents on the off-white ground, Spanish copy.
