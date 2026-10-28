# Zone spec: STADIUM (id `stadium`, labelKey `world.zone.stadium`)

Sources read (origin/develop web, current api): `api/calendar.py`, `services/calendar_service.py`, `api/tours.py`, `services/tour_service.py`, `builders/tour_builder.py`, `api/club_tournaments.py`, `services/club_tournament_service.py`, `api/payments.py:212`; web `src/actions/{tours,calendar,engagement,user,tournament}.js`, `sections/engagement/matches-panel.jsx`, `sections/tour/*`, `sections/calendar/calendar-form.jsx`, `sections/attendance`.

## 1. Purpose and questions
Match day control: is the next match ready, who is in, what is missing, how are we doing.
- Admin/coach: (1) When is the next match and how many confirmed vs needed? (2) Who has not answered? (3) Is the lineup (convocatoria) saved? (4) Which past matches have no result? (5) Last 5 form and goals for/against. (6) Is the match linked to a club-tournament match?
- Member: (1) Next match, am I signed up/called up? (2) Who else is in? (3) Last results and my goals/assists.
- Public: (1) Next match date/rival (2) last results, W/D/L (aggregates only).

## 2. Real workflows today and gaps
1. Coach/admin creates calendar event, category `match` (`POST /calendar?workspace_id`, admin|coach; `calendar-form.jsx`). Server auto-builds a Tour (`eventType=match`, `scores {home:0,away:0}`, `bookers {}`, publish `draft`) and emails the group. Optional tournament pick creates a club match (`createEngagementMatch`) and sets `clubMatchId` (server syncs date/rival, 400 `ClubMatchLinkError` on bad link).
2. Player signs up: `POST /calendar/{id}/participate` {value} (user|coach|admin). Adds/removes a booker in the Tour with `approved: true` already (calendar_service.participate). So "pending" = coach un-approved, or player never answered (not in bookers).
3. Coach reviews roster at `/tour/:id` (`tour-details-bookers.jsx`): `PATCH /tours/{id}/bookers/{bid}` fields approved, late, yellowCard, redCard, mvp, goals, assists.
4. Compromiso (club accounts): `MatchesPanel` polls the Tour every 12s and syncs `called_up` into the lineup (`setEngagementCalledUp`); coach sets titular/suplente/minutes and saves `PUT /club-tournaments/{t}/matches/{m}/lineup`.
5. Result: only the tour edit form (`tour-new-edit-form.jsx`, scoreboard) via `PUT /tours/{id}`.
6. Charges: `POST /payment-requests/tournament-match-charges` exists but is for the tournament-organizer account (card fees, `payments_enabled`), NOT the club stadium.

Gaps found: (a) no "result entered" flag; scores default 0-0 so unplayed equals a 0-0 draw (`tour-season-stats` counts every tour, even future, as played). (b) No "players needed" field anywhere. (c) Booker `avatarUrl` is null; join `useGetUsers`. (d) Lineup is a separate store from Tour bookers (two sources of truth, synced client-side only while MatchesPanel is open). (e) No reminder to chase non-responders. (f) `list_tours` is a full scan filtered by account; fine at ~240.

## 3. KPIs and alerts
Data per workspace (category): `GET /tours?workspace_id&tour_type=match` (`useGetTours`), `GET /calendar?workspace_id` (`useGetEvents`, for `clubMatchId`, `start`), `GET /users?workspace_id` (`useGetUsers`, active roster, avatars), club accounts: `GET /club-tournaments`, `/{t}/matches` (lineup, calendarEventId). Join: event.tourId -> tour; match.calendarEventId -> event.
Time: `available.startDate` is number or ISO string: `Number()` then `new Date`.
- K1 Next match: min startDate >= now across workspaces.
- K2 Confirmed = count(bookers.approved). Needed = `NEEDED_DEFAULT = 11` (constant in layer; flag: no API field, see 9). Green >= needed, amber needed-3..needed-1, red < needed-3 when match within 72h; otherwise neutral.
- K3 No response = active users in workspace not in bookers + bookers with approved false.
- K4 Lineup missing: next match linked to a club match with `lineup == null`, red when < 24h.
- K5 Past matches without result: startDate+3h < now, `scores` 0-0 AND sum(goals)=0 (heuristic; false positive on real 0-0, see 9). Red if >= 1 older than 48h.
- K6 Form: last 5 past matches with result: W/D/L from `scores.home` (club) vs `away`; GF/GA. Green >= 3W of 5, red >= 3L.
- K7 Top scorer/assist (sum bookers goals/assists across season) admin/member only.

## 4. WorldCard
- icon `solar:cup-bold`, accent `success|warning|error` = worst of K2/K4/K5, title "Estadio".
- Rows: "Proximo" = `Sab 25 - vs Rival` (neutral; "Sin partidos" if none); "Confirmados" = `9/11` (tone K2); "Forma" = `W W D L W` with `Sin resultado: 2` row replacing it (error) when K5 > 0.
- live = next match within 72h OR a match started within last 3h.
- Public: rows Proximo, Ultimo resultado `2-1 (W)`, Balance `W D L` (neutral only). Member: add "Tu estado: Convocado/Inscrito/Sin responder".

## 5. Panel (priority order)
1. Next match header (category chips if >1 workspace): date, rival, venue, countdown, readiness bar confirmed/needed, chips lineup saved / unsaved.
2. Who is in: avatar list (initials fallback), confirmed first, then pending, then no response (admin/coach only names; member sees confirmed names, consistent with app).
3. Alerts list: matches without result, lineup missing, low confirmations, each with action/deeplink.
4. Results and form: last 5 chips, GF/GA, mini bar chart goals by match, list of 5 with score.
5. Season: W/D/L donut, top scorers (full-data/member rules below).
States: loading skeleton; empty "Aun no hay partidos" + (admin/coach) link to calendar; error per section with retry (SWR); 401/403 -> forbidden card "Solo para miembros/entrenadores"; club-tournament section hidden (not error) on non-club accounts (`ClubAccountChecker` 4xx).

## 6. Management actions (all via confirmed existing server permissions)
| Action | Function / endpoint | Roles | Confirm | Idempotency / undo |
|---|---|---|---|---|
| Sign me up / withdraw | `participateEvent(eventId, value, wsId)` `POST /calendar/{id}/participate` | member, coach, admin (self only) | none (toggle) | idempotent, reversible |
| Approve/unapprove player | `patchBooker(tourId, bookerId, {name:'approved', value:'true'}, wsId)` | coach, admin | none | idempotent, toggle |
| Add goal/assist (+/-) | `patchBooker` goals/assists | coach, admin | none | not idempotent (increment); show current value, use set-to-value |
| Set final score | `updateTour(tourId, {scores:{home,away}}, wsId)` (partial PUT ok) | coach, admin | confirm "Guardar resultado 2-1" | idempotent; editable |
| Mark called-up in bulk | `setEngagementCalledUp(match, changes, wsId)` | coach, admin | confirm | idempotent, reversible |
| Create next match | deep-link `paths.dashboard.calendar` | coach, admin | n/a | calendar form owns tour + link |
| Save lineup (titular/suplente/min), edit event, delete, charges | deep-link `paths.dashboard.clubTournaments`, `paths.dashboard.admin.tour.details(id)` | | | too complex; no deletes from panel |
Never: delete event/match/tour, charges, payments. Hide buttons by real role (`workspaceRole`, never preview override); 403 shows toast.

## 7. 3D
Stadium bowl with pitch. Stand seat blocks (instanced boxes) fill with colored dots = confirmed/needed (max 22 visible, extras ignored). Scoreboard plane (canvas texture) shows next date and `9/11`. Floodlights ON when `live` (emissive, static); alert beacon (red cone above stadium, slow bob) when K4/K5; 5 small flags/pennants on a pole colored W green/D grey/L red (last 5). Reduced-motion: static. Single InstancedMesh for seats, < 400 tris extra.

## 8. Privacy
Default: public = aggregates from the planned public overview only (no names). Member: own status, confirmed count, last results, names already visible in app. Admin/coach: names and non-responders. Dev full-data (VITE_WORLD_FULL_DATA): per-player goals/assists/late/cards, names, avatars from users list; never ID, address, health, emergency contact. Server enforces roles regardless.

## 9. New API needs (separate tasks, none blocking v1)
- A. `scores.recordedAt` (ISO) in Tour scores, set when scores are saved from edit form (scores is a free dict; web-only change in `tour-new-edit-form.jsx`): removes K5 false positives.
- B. Optional `Account/Workspace settings.match_squad_size` (int, default 11) read via existing workspace/account GET; replaces `NEEDED_DEFAULT`.
- C. Public overview must include `upcomingMatches[]` and `recentMatches[]` (date, rival, score, outcome) as in club-world-3d.md; no person data.
- D. Aggregated `GET /club/match-readiness` (optional performance) not needed at current volumes.

## 10. Tasks, ownership, acceptance
Owner files: `src/sections/world/layers/stadium/{index.js,stadium-building.jsx,stadium-panel.jsx,use-stadium-data.js,stadium-metrics.js,stadium-actions.js}` plus `__tests__`/smoke cases. Shared one-line edits: layer registry (add `stadium` descriptor), i18n keys (`world.zone.stadium*`), smoke harness case list.
Tasks: T1 `stadium-metrics.js` pure functions: `parseStart`, `nextMatch`, `readiness`, `unanswered`, `pendingResults`, `form`, `alerts`, `cardModel`. T2 data hook (SWR, 60s refresh, per workspace, join users/events/tours/club matches). T3 Building. T4 Panel. T5 actions wrapper (role gating, confirm). T6 optional A/B/C.
Acceptance (no browser): unit tests for T1 with fixtures: no matches; future-only; past 0-0 with goals; approved false; string vs number startDate; lineup null; 3L of 5; needed=11 thresholds; role matrix returns allowed actions; card rows exact strings; smoke harness renders Building and Panel for empty, error, 403, club vs non-club; `npm run lint` and `npm run build` project-wide.
Owner eyeballs: seat fill legibility, scoreboard text at distance, beacon visibility, panel on mobile, confirm dialog copy.
