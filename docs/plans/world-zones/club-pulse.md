# Zone spec: Club Pulse (id `club-pulse`, gate + board)

Replaces/extends the existing public `club-board` layer (`layers/public/club-board*.js`); registry keeps one descriptor, `minRole: 'public'`, with role-aware Panel/useData.

## 1. Purpose and questions
Vital signs of the club in one glance, plus the one chore that blocks everything else: placing new sign-ups.
- Admin: How many active members, how many joined in 30 d? Who is unassigned (no category) and for how long? Is attendance trending down? What share of dues is collected? What is the form (W/D/L)? What is on this week? Anyone stuck in onboarding?
- Coach: same minus payments; can see unassigned (read-only, assignment is admin-only on the server).
- Member: What is this week for me? Do I have unread notifications? Do I owe anything (own count)? How is the club doing?
- Public: size, W/D/L, upcoming matches, average attendance (aggregates only).

## 2. Real workflows today and gaps
1. Sign-up: `amplify-sign-up-view.jsx` -> Cognito `signUp` -> `createUser` -> `POST /users` (`api/users.py`, `UserService.create`): writes user (`created_time`, `user_status`), membership role `user` in `account.settings.default_workspace` (schema default `"main"`, may not be a real category), sends welcome to the user only. Then email verify.
2. Admin places user: `/dashboard/user` (`user-list-view.jsx`): `useGetUsers(ws, true, true)` (no `workspace_id`; each user has `memberships:[{workspace_id,role}]`), scope chip "Sin asignar" (shown only if count>0; memberships pointing to a non-existent workspace count as unassigned), multi-select -> `UserBulkCategoryDialog` -> `bulkUpdateMemberships` -> `POST /memberships/bulk` (admin; modes add/move/remove; per-user results; chunk 200; `last_membership` guard).
3. Attendance: members RSVP (`participateEvent` -> `POST /calendar/{id}/participate?workspace_id`), which also upserts a tour booker `{approved:true, late:false,...}`; coach/admin edit via `patchBooker` (`PATCH /tours/{id}/bookers/{bid}`).
4. Overview analytics (`/dashboard/analytics`) is only three Looker links; per-user `useGetUserAssistsStats`, `GET /friendly_scripts/wins_draws_loses`.
5. Notifications: own only (`GET /notifications` by caller email, `isUnRead`, `POST /notifications/read`), via `NotificationsContext`.

Gaps: no admin signal that someone signed up (no notification, no badge); unassigned is discoverable only by opening the users page and noticing a chip; no timestamp for category assignment; `GET /users` runs `cog_wrapper.list_users()` and returns PII (identity card, address, rh, eps, emergency) to every role `user`; `wins_draws_loses` compares `scores.home > scores.away` (TypeError on `None`, counts future 0-0 as draws); `approved` means "RSVP'd/confirmed", not verified attendance; sign-up hardcodes `accountId` default `vittoriacd`.

## 3. KPIs and alerts (pure `computePulse(input, now)`)
| KPI | Source / compute | Green / amber / red |
|---|---|---|
| Active members | `GET /users?include_disabled=false` (no workspace): `status==='active'` and >=1 membership in `GET /workspaces/all` | neutral, show 30 d delta |
| Sign-ups 30 d + weekly series (8 wk) | users `created_time` (epoch s; missing = excluded, count shown as "n/a") | neutral |
| Unassigned | active users whose memberships, filtered to existing workspaces, are empty; age = now - `created_time` | 0 green; 1-4 or oldest <=7 d amber; >=5 or oldest >14 d red |
| Pending verification | `confirmationStatus==='pending'` | info |
| Attendance % and trend | `GET /tours?workspace_id=&tour_type=training` per category (`useWorldTours`), past 56 d: sum(approved)/sum(bookers) per ISO week; same rule as public `averageAttendancePct`; late rate = late/approved | >=75 green; 50-74 amber; <50 red; red if down >15 pts vs prior 4 wk |
| Collection rate (admin) | `GET /payment_requests` (account-wide), due this month: count(paid)/count(not canceled); reuse `layers/admin/treasury-stats.js` if exported; counts not amounts (overdue overwrites `user_price`) | >=85 green; 60-84 amber; <60 red |
| Form | last 10 played matches (tours `tour_type=match`, start<=now, both scores non-null): W/D/L + letters | amber at 3 straight losses |
| Week ahead | `GET /calendar` (admin account-wide; member own categories): start within 7 d, split training/match | none scheduled = amber "empty week" |
| Unread | `useNotificationsContext().notifications` where `isUnRead` | >=10 amber |
| Onboarding funnel (30/90 d cohort) | signed up -> in a real category -> >=1 past training booker `approved` | stuck = unassigned >7 d, or in category >14 d with 0 trainings |

## 4. WorldCard
Title "Entrada del club" (icon `solar:chart-2-bold`, accent by worst tone). Rows:
1. Miembros: "158 activos . +6 / 30 d" (neutral).
2. Admin/coach: Sin asignar "4" (tone per table; "0" ok). Member/public: Record "8-2-3" (neutral).
3. Semana: "3 entrenos . 1 partido" (warn if none); public: next match date.
LIVE: admin/coach when unassigned>0 or an event starts within 2 h or runs today; member when own event today; public when an upcoming match is within 24 h.

## 5. Panel (priority order)
1. Vital strip: 5 tiles (members, sign-ups, unassigned, attendance, collection[admin]) with tone chip and sparkline.
2. Needs attention (admin/coach): unassigned queue table (name/avatar only in full mode, else "Persona 1..n", days waiting, checkbox) + category picker + "Asignar". Empty: "Todo el mundo tiene categoria".
3. Week ahead: list grouped by day (time, title, category chip, own RSVP state for member).
4. Attendance trend: 8-week bar chart (existing `Chart`/ApexCharts) + late-rate line + form chips.
5. Funnel: 3-step horizontal bars with stuck count.
6. Notifications: own unread (last 5) + "marcar todas".
Public Panel: stats, category counts, W/D/L, upcoming matches (existing club-board content).
States: per-section skeleton; empty copy per section; error with retry (`mutate`); 401/403 -> forbidden notice per section (a coach hitting admin-only payments hides that tile, never the whole panel); non-club account -> tournament-only copy; public 404 -> "club not published".

## 6. Management actions
| Action | Function / endpoint | Roles | Confirm | Idempotent / undo |
|---|---|---|---|---|
| Assign unassigned to category | `bulkUpdateMemberships({userIds, workspaceId, mode:'add'})`, `POST /memberships/bulk` | admin | YES dialog (count + target) | `add` skips existing; undo = `mode:'remove'` (blocked by `last_membership` guard, so use `move` back). Use `move` with `fromWorkspaceId=default_workspace` only if that workspace exists (else server 404 `WorkspaceNotFound`); stale default row is harmless |
| RSVP to this week's event | `participateEvent(id, bool, workspaceId)` | member, coach, admin (own) | no | idempotent set/unset |
| Mark notifications read | `markAsRead` / `markAllAsRead` (context) | any (own) | no | idempotent |
Deep-links only: enable/disable users (`/dashboard/user`, bulk-status), invite admin, edit user, sign-ups detail (`paths.dashboard.admin.user.list`), calendar, invoices (`/dashboard/invoice`). Never in panel: delete user/membership, payment edits, role changes.

## 7. 3D representation
Gate with two pylons and a board. Lamp on the arch = worst tone (green/amber/red), slow pulse only when LIVE. Board: three bars (W/D/L heights) + 8 small flag poles whose heights are weekly attendance. A queue of capsule figures outside the gate = unassigned (cap 12, "+n" sign); on successful assign, figures walk through the gate along the path (instanced, ~1 s). New sign-ups of last 7 d wear a pale ring. Mailbox flag raised when unread>0. Instanced meshes, no textures; reduced-motion = static states.

## 8. Privacy
Default: aggregates + own stats. Unassigned count (not names) for admin/coach; members see own notifications/RSVP/dues; public only the existing overview. Dev full-data: names, avatars, sign-up date, stuck list. The hook uses an allowlist `pickPerson({id,name,avatarUrl,created_time,memberships,confirmationStatus})` so `identityCardNumber`, `address`, `rh`, `eps`, emergency fields, phone never enter state. Avatars re-derived from users list (never booker avatar).

## 9. New API needs (separate tasks, none block v1)
- A. Optional `GET /users/summary` (admin/coach; `jmanage-api/api/users.py`, `services/user_service.py`): `{active, unassigned, pendingVerification, signups30d, signupsByWeek:number[8], oldestUnassignedDays}`. Avoids shipping PII and Cognito scan every 60 s.
- B. Fix `get_wins_draws_loses` (skip `None` scores and future matches).
- C. Notify admins on sign-up in `UserService.create` (in-app + email), so the queue is pushed, not discovered.
- D. Security: `GET /users` should strip PII for non-admins (flag to owner).
- E. Optional public `stats.newPlayers30d` in `public_club_service.py`.

## 10. Tasks and ownership
Owned: `src/sections/world/layers/club-pulse/` : `layer-ids.js`, `index.js` (descriptor + `card`), `club-pulse-stats.js` (pure, no JSX/React imports), `use-club-pulse-data.js` (role-aware; composes `useGetUsers`, `useGetAllWorkspaces`, `useWorldTours`, calendar, payments, notifications; `LIVE_SWR`, users slice at 5 min), `club-pulse-panel.jsx` + `sections/*.jsx`, `club-pulse-building.jsx`.
Shared one-line edits: `layers/registry.js` (swap `clubBoardLayer` for `clubPulseLayer`, or keep both during migration), locale files (`world_pulse_*` keys), none else.
1. Pure stats + `pickPerson` + tests. 2. Data hook. 3. Card + building. 4. Panel sections + assign dialog (reuse `bulkUpdateMemberships`). 5. API tasks A-E separately.
Acceptance (no browser): node smoke cases for `computePulse`: stale default workspace counts as unassigned; disabled users excluded; missing `created_time` excluded and flagged; weekly bucketing across ISO week/year boundary; `None` scores skipped; future matches skipped; tone boundaries (4/5 unassigned, 7/14 d, 74/75 %, 59/60 %); form string; funnel stuck rules; `pickPerson` output never contains forbidden keys; `card()` returns <=3 rows per role; role matrix hides admin tiles for coach/member/public; `npm run lint` and `npm run build` clean project-wide.
Owner eyeballs: lamp tones and pulse, queue figures and walk-in animation, bulk assign dialog flow and toast, reduced-motion, card readability, chrome width.
