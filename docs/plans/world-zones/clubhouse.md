# Zone spec: Clubhouse / Trophy Hall (`clubhouse`)

Grounded in: `jmanage-api/api/club_tournaments.py`, `services/club_tournament_service.py`, `api/votations.py`, `services/votation_service.py`, `api/public_tournaments.py`, `api/tournaments.py`, `services/tournament_service.py`; web (origin/develop) `src/actions/{engagement,votation,tournament}.js`, `src/sections/engagement/*`, `src/sections/votation/*`, `src/routes/sections/dashboard.jsx`.

## Key finding (shapes the whole spec)
A club tournament (`/club-tournaments`) is only `{id, workspaceId, name, category, createdAt}`. It has NO status, dates, standings, result or champion. A match is `{id, date, rival, calendarEventId, lineup}` with NO score. So "state", "next match", "completeness" and "commitment" must be DERIVED client-side; results/champions only exist for hosted tournaments (`status` draft|active|finished|cancelled, `bracket`, match scores). Public tournaments expose NO champion field.

## 1. Purpose and questions
Competitions and honours: where the club competes, what is next, who is ready, who is honoured.
- Admin/coach: Which tournaments are we in? What is the next match and is its lineup saved? Is each roster big enough? Who is rarely called up (commitment)? Is an MVP vote open/tied/needs closing?
- Member: Am I rostered anywhere (`/mine`)? When is the next match for my tournament? Is a vote open that I have not cast? Who won last period?
- Public: Which tournaments are live/finished? Who were the champions? When is the club's next match (aggregate only)?

## 2. Real workflows today and gaps
1. Create tournament: admin/coach, `/dashboard/club-tournaments` (ClubOnlyGuard; `CompromisoAnalyticsView`), `createEngagementTournament` -> `POST /club-tournaments`. Name+category only.
2. Build roster: `addToEngagementRoster` / `bulkAddToEngagementRoster` (user XOR guest, one user once per tournament, `POST .../roster[/bulk]`).
3. Schedule matches: `createEngagementMatch`; can link to a calendar event (`clubMatchId` on calendar; server syncs date/rival, unlinks on delete).
4. Lineup: `saveEngagementLineup` (`PUT .../matches/{id}/lineup`: called_up, titular/suplente, minutes).
5. Compromiso: `computeCompromisoStats` (client-only): callups / registered matches (those with a saved lineup), starts, subs, minutes.
6. Votation (admin): `previewCandidates` -> `createVotation` (emails members) -> members `castVote` -> admin `closeVotation` -> if tied `createTiebreaker`.
7. Hosted tournaments (tournament accounts): groups, teams, schedule/bracket generate, match events, `advanceWinner`, standings, top scorers, `team-discipline`.
Gaps: no tournament lifecycle or score/result for club tournaments; no "next match" or "lineup missing" signal anywhere; `useGetCalendarEventLink` shows lists are fetched N+1 (list, then roster and matches per tournament); `GET /votations` returns the full item incl. `votes` (voter->candidate map) to every member, so the web must never render it; champion is not stored (bracket `final` slot `winner_team_id` is the only trace); tied votation list needs a second read for `tiebreaker_winner`.

## 3. KPIs and alerts (club account unless noted)
| KPI | Source / compute | Red / green |
|---|---|---|
| Tournaments in play | `GET /club-tournaments`; "active" = has a match with `date >= today` | none active in season = amber; else green |
| Next match | min `date >= today` over `GET /club-tournaments/{id}/matches`; days away | lineup null and <=3 days = RED; <=3 days with lineup = green |
| Roster completeness | `GET .../roster` count vs `MIN_ROSTER=11` (const, client) | <11 red, 11-13 amber, >=14 green |
| Lineup coverage | matches past with lineup / past matches | <70% amber, <40% red |
| Commitment (aggregate) | avg of `computeCompromisoStats().compromiso` | <50% red, >=75% green |
| MVP vote state | `GET /votations` (parent-less): status open/tied/closed, `Object.keys(votes).length`, `winner_id` | tied = red (needs tiebreaker); open >7 days = amber |
| Champions | `GET /public/tournaments?status=finished` + champion (NEW field, section 9) | info only |
| Hosted discipline (tournament acct) | `GET /tournaments/{id}/team-discipline` yellow/red totals | any red-card suspension = amber |

## 4. WorldCard
- Title: "Sala de trofeos" / Trophy Hall. Icon trophy, accent gold.
- Rows: `Torneos` = "2 activos" (tone ok/warn); `Proximo partido` = "vs Rival, in 3 d" (tone danger if lineup missing <=3 d, warn if no match scheduled, ok otherwise); `MVP` = "Votacion abierta (12 votos)" / "Empate" (danger) / last winner name (full-data only; default shows period label).
- LIVE: a match within 24h, or a votation `open`/`tied`. Public variant: only tournament counts + latest champion team name.

## 5. Panel (priority order)
1. Next match card: date, rival, lineup chip (saved / missing). Empty: "No hay partidos programados".
2. Tournaments list (table): name, category, roster n, next match, lineup coverage, commitment bar (aggregate). Row click expands roster (admin/coach) or own status (member).
3. MVP / votation strip: current status + progress; past winners list (last 3).
4. Trophy cabinet (public): finished tournaments with champion, year; link to `/tournament/:id` public page.
5. Hosted tournament block (tournament accounts): status counts (`counts_by_status`), standings top 3, discipline table.
States: loading skeleton per section; empty copy per section; error with retry (SWR `mutate`); 401/403 -> forbidden state "Solo para admin/entrenadores"; non-club account -> `club-tournaments` returns 403 via `ClubAccountChecker`, show the hosted/public blocks only.

## 6. Management actions (all invoke existing actions; server already authorises)
| Action | Function / endpoint | Roles | Confirm | Idempotency / undo |
|---|---|---|---|---|
| Open lineup to save | deep-link `/dashboard/club-tournaments?tournament=<id>&tab=partidos` | admin, coach | no | n/a (lineup editor too complex) |
| Create match | `createEngagementMatch` `POST .../matches` | admin, coach | no | not idempotent; undo = delete match |
| Add player to roster | `addToEngagementRoster` | admin, coach | no | 400 if user already in; undo = remove |
| Close votation | `closeVotation` `PATCH /votations/{id}/close` | admin | YES (irreversible, decides winner) | no-op 404 if not open |
| Create tiebreaker | `createTiebreaker` | admin | YES | fails if one already exists |
| Cast vote | `castVote` | member/admin | no | one vote per voter (repo) |
| New votation | deep-link `/dashboard/votaciones/new` | admin | n/a | wizard |
| Recompute stats (hosted) | `POST /tournaments/{id}:recompute-stats` | admin | YES | idempotent |
Never in panel: delete tournament/match/roster entry/votation (cascade, deep-link only), tournament creation wizards.

## 7. 3D representation
Low-poly clubhouse with a trophy shelf: one gold cup per finished public tournament (max 6, "+n" plaque beyond). One pennant flagpole per club tournament, banner height = commitment %. A match-day scoreboard sign over the door shows days to next match. A ribbon/podium star appears when an MVP is decided (winner plaque); a pulsing red lamp on the roof when lineup missing <=3 d or vote tied. Motion: slow cup rotation, pennant sway, lamp pulse; all disabled under `prefers-reduced-motion`; shared geometries/materials.

## 8. Privacy / permissions
Default: aggregates only (counts, roster size, average commitment, votation status and vote COUNT, public champions via public endpoints). Member: plus own `/club-tournaments/mine` entries and own vote state. Never render `votes` map, voter ids or per-person ballot. Full-data (dev): roster names/numbers/positions, per-player compromiso (callups, starts, minutes), MVP winner name, top scorers, per-team discipline. Never national ID/address/health/emergency contact. Public layer: no club players; hosted-tournament public data only (public pages already show it).

## 9. New API needs (separate tasks)
- A. `champion` on public list/detail: `{teamId, teamName, logoUrl}` | null, computed from bracket `final` slot `winner_team_id` (or standings leader when `status=finished` without bracket). Add `finishedAt` if available. Needed for the trophy cabinet and for `/public/clubs/{id}/overview`.
- B. Optional `GET /club-tournaments/summary?workspace_id=` (ALL_ROLES, club only): per tournament `{id,name,category,rosterCount,matchCount,nextMatch:{id,date,rival,hasLineup},lineupCoverage}`; removes the N+1. Without it, v1 uses the existing endpoints (2-3 tournaments x 2 calls, acceptable).
- C. Votation list sanitised for non-admins (strip `votes`, return `voteCount`). Privacy fix, not blocking.

## 10. Implementation tasks and ownership
Owned: `src/sections/world/layers/clubhouse/{index.js,building.jsx,panel.jsx,card.js,derive.js,use-clubhouse-data.js}`. Shared one-line edits: layer registry (add `clubhouse`), i18n keys (world namespace), `.env.example` untouched. API (only if tasks A/B accepted): `jmanage-api/services/tournament_service.py` (`_champion`), `api/public_tournaments.py`, `api/club_tournaments.py`, tests.
Data hook: composes `useGetEngagementTournaments`, per-tournament `useGetEngagementMatches`/`useGetEngagementRoster`, `useGetVotations`, `useGetPublicTournaments('finished')`; `refreshInterval` 60 s; role-gated calls (skip club endpoints for non-members/non-club).
Pure functions in `derive.js` (unit-testable, no React): `nextMatch(matches, today)`, `lineupCoverage(matches, today)`, `rosterTone(n)`, `commitmentAvg(stats)`, `votationState(votation, now)`, `cardRows(data, mode)`, `championOf(bracket, teams)`, `isLive(data, now)`.
Acceptance (no browser): derive cases: no matches -> warn row; match in 2 d with null lineup -> danger+live; roster 10/12/15 tones; tied votation -> danger; votes map never appears in `cardRows` output (assert JSON has no voter ids); public mode output has no names; forbidden (403) maps to forbidden state; `npm run lint` and `npm run build` project-wide pass. API: pytest for champion derivation (bracket final, no bracket, draft -> null).
Owner eyeballs: cup/pennant proportions, lamp pulse readability, panel density on mobile, copy (es/en), that deep links land on the right tab.
