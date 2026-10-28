# Zone spec: Category Training Fields (`field-<workspaceId>`, one per category)

Category = workspace (`tour.group` = `calendar.group` = `workspace_id`; users reach it by membership). Sources verified in: `jmanage-api/api/{calendar,tours,training_sessions,friendly_scripts,users}.py`, `services/{calendar,tour,training_session,user}_service.py`; web (origin/develop) `src/actions/{calendar,tours,training-sessions,user,workspaces}.js`, `src/sections/{attendance,tour,training,overview/analytics}`.

## 1. Purpose and questions
Make the next training and its paperwork visible per category, and let staff fix gaps without hunting through screens.
- Admin: Is next training ready (confirmed vs roster)? Which sessions await my review? Which upcoming trainings have no approved plan? Which past trainings have no attendance recorded? Is attendance trending down? Who are chronic absentees/late arrivers (full-data only)?
- Coach: Who confirmed / is missing? Do I have a plan for the next training, and is it draft/sent/rejected (with comment)? Did I record attendance and lateness for the last one?
- Member: Is there a training, when and where? Am I signed up? What is my attendance %? Is the plan approved (viewable)?
- Public: Does this category train, how often, how many players (aggregate only)?

## 2. Real workflows and gaps
1. Coach creates calendar event category=training (`POST /calendar?workspace_id`, coach/admin). API auto-creates a Tour (`eventType=training`, `publish=draft`, empty bookers) and emails the group. Calendar `tourId` links them.
2. Player signs up: `POST /calendar/{id}/participate` (user+). Adds to `participants` and creates a booker with `approved: true, late: false`. There is no pending state: signup is auto-confirmed.
3. Coach records attendance on the Tour (`PATCH /tours/{id}/bookers/{bookerId}`, props approved/late/...). The attendance matrix (`sections/attendance`) reads "approved" as attended, "booker with approved=false" as excused (aviso), "no booker" as absent. Lateness can only be set in tour details, not the matrix.
4. Plans (`/training-sessions`, per workspace): coach creates draft, sends, admin reviews approve/reject (comment required to reject), rejected is editable and resendable. Members see only approved.
5. Metrics: `user_metrics` (asistencia_entrenos, llegadas_tarde, puntaje_asistencia; default 3, <3 flagged in "Llegadas tarde") are MANUAL admin entries (`PUT /users/{id}/metrics`). They are not derived from tours. Computed stats exist separately: `GET /workspace_assists_stats?workspace_id` and `/assists_stats`.

Gaps found:
- Training plans have NO link to a calendar event/tour: only free-text `date` and `teamGroup`. "Next training without a plan" must be a date-match heuristic.
- No "attendance recorded" flag. A booker is born approved, so an untouched training looks 100% attended. Proxy: past training with bookers>0 and all approved and none late, or bookers==0.
- `workspace_assists_stats` totals count ALL trainings including future ones (understates %), is O(users x tours), and its `user`-role access exposes per-player names to any member (server-authorised today, so we may call it only in full-data mode).
- Deleting a calendar event does not delete its tour (orphan tour still counted).
- `AttendanceView` hardcodes YEAR=2026. `GET /tours` returns full bookers (names) to any user role.
- "Commitment" in the codebase (`engagement.js computeCompromisoStats`) is match call-up based, not training. For this zone commitment = training attendance %.
- Late-arrive metrics are manual and drift from tour data.

## 3. KPIs and alerts
All from `GET /tours?workspace_id&tour_type=training` (fields `available.startDate`, `bookers{approved,late}`, `calendarEventId`), `GET /calendar?workspace_id` (`participants`, `start`), `GET /users?workspace_id` (roster count), `GET /training-sessions?workspace_id` (`status`, `date`). Client computes in pure functions; "now" and account timezone injected.
- Next training readiness = confirmed (bookers approved) / active roster. Green >=70%, amber 40-69, red <40 when within 48h; gray if >48h away.
- Missing = roster minus bookers (names only in full-data).
- Attendance % (last 30 days, past trainings only) = sum approved / (past trainings x roster). Green >=75, amber 55-74, red <55. Trend = last 4 weeks vs previous 4 (arrow).
- Late rate = approved-and-late / approved over 30 days. Red >15%.
- Plan queue (admin) = sessions status `sent`; amber if oldest >3 days, red if a sent session dates within 48h.
- Next-training-without-approved-plan = next training whose local date has no approved session with same `date` day (heuristic; flag "needs API link", section 9). Red within 48h.
- Trainings without attendance recorded = past trainings (last 14 days) matching the proxy above. Amber 1, red >=2.
- Chronic absentees (full-data) = players below 50% over last 8 trainings and >=4 trainings; chronic late = late in >=3 of last 8.
- Needs new API field: only the plan-to-tour link and attendance-recorded flag; everything else exists.

## 4. WorldCard (hover)
- Title: category name (e.g. Masculino). Icon: soccer-field, accent: category hue.
- Rows: "Next training" = `Wed 19:30` (tone neutral; "none scheduled" warning). "Confirmed" = `14 / 22` (tone by readiness). "Plans" (admin/coach) = `2 to review` or `Next plan missing` (warning/error) else `OK` (success). Public/member: "Attendance 30d" = `78%`.
- LIVE: true when a training is in progress (start <= now <= end) or starts within 2h; resets to false after end.

## 5. Panel (priority order)
1. Next training header: date, place, confirmed/expected bar, chip selector for next 5. Names list only in full-data (avatars from users list, not booker avatarUrl). Member: own signup state.
2. Needs attention (admin/coach): plan queue, plan missing, attendance missing, with an action per row (section 6).
3. Attendance trend: 8-week bar/sparkline (% per week), plus late-rate.
4. Plans: list of next sessions with status chips; rejected shows reviewer comment.
5. Full-data only: absentees/late tables (top 5 each).
States: loading skeleton; empty "No trainings scheduled" with coach link to calendar; error retry; 401/403 shows forbidden state per section (e.g. a member sees sections 1,3 aggregate, not 2).

## 6. Management actions
| Action | Function / endpoint | Roles | Confirm | Idempotent / undo |
|---|---|---|---|---|
| Sign up / withdraw | `participateEvent(eventId, bool, wsId)` `POST /calendar/{id}/participate` | member, coach, admin (own user only) | withdraw: yes | Idempotent; reversible |
| Approve / reject plan | `reviewTrainingSession(id,{approved,comment},wsId)` | admin (team_owner) | Reject requires comment dialog; approve one confirm | Server 409 if not `sent`; reject then resend is the undo |
| Send plan | `sendTrainingSession(id,wsId)` | coach, admin | Yes | 409 if not draft/rejected |
| Mark attended/excused, late | `patchBooker(tourId,bookerId,{name,value},wsId)` `PATCH /tours/{id}/bookers/{bid}` | coach, admin | No (toggle, undo by toggle) | Idempotent set |
| Mark all present | loops patchBooker | coach, admin | Yes (bulk) | Per-booker revert |
Deep-link only: create event (`paths.dashboard.calendar`), plan create/edit (`paths.dashboard.trainingSessions.new/edit`), attendance matrix, tour details, late-arrives analytics, user metrics edit. Never delete events, tours or plans from the panel.

## 7. 3D representation
Low-poly pitch with category-hued sign. Cones = trainings this month (count). Figures on the pitch = confirmed players for selected training (capped 25, instanced; gray ghost figures for missing in full-data, count only otherwise). Floodlights on when LIVE or within 2h; dim otherwise. Alert beacons: amber/red pulsing small marker over a clipboard post (plans) and a whistle post (attendance missing). Grass tint shifts green to amber by 30d attendance. Motion: figure idle bob, beacon pulse; disabled with reduced motion.

## 8. Privacy
Default: aggregates only (counts, %, dates, plan statuses/titles for coach/admin; members see approved plan titles). Own signup state and own stats for members. Full-data (dev host only): names, avatars, shirt numbers, per-person attendance/late, absentee tables via bookers and `workspace_assists_stats`. Never national ID, address, health, emergency contact. Server roles unchanged; 403 renders forbidden. Public layer: only counts from the public overview, none from this zone's authed hooks.

## 9. New API needs (separate tasks)
- A: `trainingSession.calendarEventId` (optional, on `SessionIn`/map) so plan-to-training is exact. Additive.
- B: `tour.attendanceRecordedAt` set on first booker patch of a training. Additive.
- C (optional): `GET /workspaces/{id}/training-summary` (aggregates: next training, confirmed, roster, att30d, late30d) to avoid fetching all tours/bookers client-side for members.
Prod scale (240 tours total) makes client-side aggregation acceptable for v1.

## 10. Implementation tasks and ownership
Owned: `src/sections/world/layers/category-fields/` (`index.js` generator from workspaces, `building.jsx`, `panel.jsx`, `card.js`, `metrics.js` pure, `use-category-field-data.js`, `actions-bar.jsx`).
- T1 `metrics.js`: pure `nextTraining`, `readiness`, `attendance30d`, `lateRate`, `planGaps`, `attendanceMissing`, `chronic`. Unit tests with fixtures: untouched tour, future tour excluded from %, DST-day boundary, roster 0.
- T2 hook: `useGetAllWorkspaces`, per workspace `useGetTours`, `useGetEvents`, `useGetUsers`, `useGetTrainingSessions` (SWR refreshInterval 60000); degrade per section on 401/403.
- T3 card + building, T4 panel and actions (reuse existing actions only), T5 wire to registry.
Shared one-line edits: layer registry (add generator), i18n `common.json` en/es keys, dev-data gate flag.
Acceptance (no browser): metrics tests pass; card builder returns tones per threshold table; harness cases: no trainings, 403 on sessions, 3 categories generate 3 descriptors, member role hides sections 2/5, full-data off yields no names in serialized props; `npm run lint` and `npm run build` clean.
Owner eyeballs: figure density, beacon legibility, hover card placement, reduced-motion, mobile list view parity.
