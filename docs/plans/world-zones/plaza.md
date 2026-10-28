# Zone spec: THE PLAZA (id `plaza`, minRole `public`, partially locked)

Sources read: jmanage-api `api/{calendar,votations,donations,notifications}.py`, `services/{calendar,votation,donation,notification_orchestator}.py`, `repositories/{votation,donation,calendar,notification}_repo_ddb.py`, `auth.py`; web (origin/develop) `src/actions/{calendar,votation,donation}.js`, `src/sections/{calendar,votation,donation}/*`, `src/components/onesignal/notifications-context.jsx`, `src/layouts/components/notifications-drawer`.

## 1. Purpose and questions
The plaza is where the whole club meets: notice board (calendar), ballot box (MVP votation), fountain (donations), mailbox (own notifications).
- Admin: Which events this week have nobody signed up? Is a votation open, how many have voted, is one tied/stuck? Did a new donation arrive?
- Coach: Will my next training/match reach quorum? Which event needs a push to sign up?
- Member: What is on this week? Am I signed up? Is there an open votation I have not voted in? Who won last time? What do I have unread?
- Public: How much has the solidarity campaign raised and how many contributions? (Calendar/votation/notifications show the locked state.)

## 2. Real workflows and gaps
1. Calendar: admin/coach creates event (`CalendarForm`, `POST /calendar?workspace_id`, also creates a Tour and notifies workspace users by email/in-app). Members toggle "sign up" (`POST /calendar/{id}/participate`), which writes `participants{userId:name}` and the linked tour `bookers`. Screen: `/dashboard/calendar`.
2. Votation: admin previews candidates (`GET /votations/preview`, min_pct default 70), creates (`POST /votations`, notifies users), members vote (`POST /{id}/vote`, re-voting overwrites), admin closes (`PATCH /{id}/close`: 0 votes => closed with `winner_id ""`; tie => status `tied`), then optionally `POST /{id}/tiebreaker` (child votation). Delete is admin-only and also deletes the tiebreaker. Screens: `/dashboard/votaciones[/new|/:id]`.
3. Donations: admin records contributions (`POST /donations/contributions`, any-account admin); public page `/donations` polls `/summary` and `/contributions` (12 s). Dashboard: `/dashboard/donations`.
4. Notifications: `GET /notifications` (by caller email, unbounded query), `POST /notifications/read`, `/{id}/read`; `NotificationsProvider` holds them.

Gaps found (verified in code):
- No alert anywhere for events with zero participants (only a hard-coded quorum of 20/22 in `overview/app/next-events.jsx`).
- Votation has no `closes_at`/deadline; closing is manual only. No reminder to non-voters. No "eligible voters" field.
- PRIVACY: `GET /votations` and `/{id}` return the full `votes` map (voterId -> candidateId) to every member; ballot secrecy is only a UI convention. Any member can vote, including for themselves.
- `GET /calendar` without `workspace_id` returns every category's events with participant names to any member; list is not date-filtered (full scan per group, ~230 rows).
- Calendar `category` is the event type (`match|training|money|other`), not the club category; the club category is `group` (workspace id).
- `participate` creates a booker with `avatarUrl: null` (never trust it, re-derive from users list).
- Donations are one global campaign (`campaign_total_earthquake_2026`), not per account; `list_contributions` scans the whole table.

## 3. KPIs and alerts
All client-computed in pure functions (`plaza-metrics.js`).
- **Events this week**: `GET /calendar` (admin: no workspace param = all groups; member/coach: per own workspace via memberships). Window Mon 00:00 to Sun 24:00 local; `start` may be epoch or ISO, normalise with `new Date()`. Group by `group` and `category`, color = `color`.
- **Needs sign-up**: category `match|training`, start within next 72 h, `Object.keys(participants).length`. Red = 0; amber = below 10 (half of the existing quorum constant 20; confirm with owner); green otherwise.
- **My pending**: next events in my workspaces where my id is not in `participants`.
- **Votation state** (`GET /votations?workspace_id` per workspace, excluding `parent_votation_id`): open count; `votesCast = Object.keys(votes).length`; `eligible` = enabled users of the workspace (`useGetUsers`, `memberships`); participation = cast/eligible. Green >= 60 percent, amber 30 to 59, red < 30 and open > 7 days (from `created_at`). Red also: any `tied` with no `tiebreaker_votation_id`; open > 14 days.
- **Last winner**: latest by `created_at` with (`closed` and non-empty `winner_id`) or (`tied` and `tiebreaker_winner`); candidate fields name, training_pct, match_pct, goals, assists.
- **My vote**: `votes[user.sub]` (own entry only).
- **Donations**: `GET /donations/summary` (`totalAmountCop`, `contributionCount`), newest of `/contributions?limit=5` (`createdAt` epoch s). Neutral tone; "new" if `createdAt` < 24 h. No goal exists (do not invent one).
- **Unread**: `isUnRead` count from `useNotificationsContext`. 0 green, 1 to 4 info, >= 5 amber.

## 4. WorldCard
Title `Plaza` (icon `solar:users-group-rounded-bold`, accent teal).
- Row 1 `Esta semana`: `N eventos`, tone red if any need-sign-up red, amber if amber, else green. Locked public: hidden.
- Row 2 `Votación`: `Abierta · 23/41 votos` (tone by participation) | `Sin votación abierta · Último MVP: <name>` (neutral) | `Empate sin resolver` (red). Public: hidden.
- Row 3 `Campaña`: `$12.4M · 87 aportes` (neutral, `new` shown as success).
- LIVE = an event is in progress now (start <= now <= end) or a votation is open.
- Public sees only the Campaña row plus "Inicia sesion para ver agenda y votaciones".

## 5. Panel (priority order, tabs on narrow screens)
1. **Needs attention** (admin/coach): list of red/amber events and stuck votations, each with its action. Empty: "Nothing pending".
2. **This week board**: 7-day agenda grouped by day, color dot, category chip (workspace name), location, `n/20` sign-up bar, "I'm in" switch for me. Empty: "No events this week" + deep link. Error: retry row. Forbidden (public): lock panel.
3. **Votation**: per workspace card (state, bar of cast/eligible, days open, candidate list with training_pct / match_pct / goals / assists, only vote counts per candidate for admin, never voter names). Last winner row. Member sees own vote check.
4. **Donations**: total, count, last 5 contributions (name null => "Anonimo"; message truncated), link to `/donations`.
5. **Notifications** (own, authenticated): unread count + last 5, mark read.
Each section has independent loading/error/403/empty states; a 401/403 renders the forbidden state, not an error.

## 6. Actions
| Action | Function / endpoint | Roles | Confirm | Idempotency / undo |
|---|---|---|---|---|
| Sign up / leave event | `participateEvent(id, value, workspaceId)` `POST /calendar/{id}/participate` | admin, coach, user of that workspace | No (toast with Undo); block past events and `money|other` in UI | Idempotent (set semantics); undo = opposite value |
| Vote | `castVote(votationId, candidateId, workspaceId)` | admin, coach, user | Yes ("Vote for X? You can change it until it closes") | Overwrites, safe to repeat; changeable while open |
| Close votation | `closeVotation(id, workspaceId)` | workspace admin | Yes, shows N votes and leader, warns "irreversible" | Second call 404; no reopen |
| Create tiebreaker | `createTiebreaker(id, workspaceId)` | workspace admin | Yes | Server rejects a second one |
| Mark notification(s) read | context `markAsRead` / `markAllAsRead` | self | No | Idempotent |
| Create votation | deep-link `/dashboard/votaciones/new` (preview + wizard) | admin | n/a | n/a |
| Delete votation | deep-link only (deletes tiebreaker too) | admin | n/a | n/a |
| Create/edit/delete event | deep-link `/dashboard/calendar` (form creates tour, links matches, sends notifications) | admin, coach | n/a | n/a |
| Record donation | deep-link `/dashboard/donations` (POST is not idempotent: a double click duplicates, and no delete endpoint exists) | any-account admin | n/a | n/a |

## 7. 3D representation (low poly, instanced)
- Cobble disc with a small fountain; four props.
- **Notice board** (billboard): up to 7 day columns, one instanced pin per event colored by `color`; red-ringed pin for need-sign-up red (slow scale pulse 1.5 s). Count above board.
- **Ballot box**: box with slot; lid lifts and glows green when a votation is open; a fill column shows participation; tied = amber flashing flag; a trophy sits on top for 24 h after a closing.
- **Fountain / coin jar**: coin stack height = `min(contributionCount, 40)`; when count increases between polls, one coin drops (reduced-motion: no animation).
- **Lantern mailbox**: emissive dot + number sprite when unread > 0.
- Everything static under `prefers-reduced-motion`; max ~40 instances; no textures.

## 8. Privacy and permissions
- Default: aggregates and own data only. Public: donations summary/contributions (respect `anonymous` via `donor_name null`). Members: event titles/counts, own sign-up state, own vote, own notifications; no participant names, no voter identities, no per-candidate vote counts before close. Admin: counts and per-candidate vote totals, never voter names in the world.
- Full-data mode (dev): participant names (`participants` values) and avatars via users list; voter names via `votes` map and `useGetUsers` (as in `votation-detail-view.jsx`); still no national ID, address, health, emergency contact.
- Roles from real workspace role; server enforces (403 => forbidden state).

## 9. New API needs (separate tasks, none block v1)
1. (privacy, recommended) `GET /votations*`: for non-admin callers redact `votes` to `{myVote, votesCast}`; add `eligible_count`. Contract: `{...votation, votes_cast:int, eligible_count:int, my_vote:str|null}`; admin keeps full map. Coordinate with `votation-detail-view.jsx`, which reads `votes`.
2. (nice) `GET /calendar?from=&to=` ISO range filter, to avoid full-history fetches.
3. (nice) `closes_at` on votation + reminder notification.

## 10. Task breakdown and ownership
Owner files, all under `jmanage-web/src/sections/world/layers/plaza/`: `index.js` (descriptor), `plaza-building.jsx`, `plaza-panel.jsx`, `use-plaza-data.js` (SWR: `/calendar`, per-workspace `/votations` via one multi-fetch key, donation hooks, notifications context; `refreshInterval` 60000), `plaza-metrics.js` (pure: `weekWindow`, `needsSignup`, `votationHealth`, `lastWinner`, `unreadTone`), `plaza-card.js` (pure `buildPlazaCard(data, mode)`), `sections/*.jsx`.
Shared one-line edit: layer registry import. If the world route sits outside `NotificationsProvider`, fall back to `GET /notifications` in the hook (verify).
API tasks (section 9) are separate and own `api/votations.py`, `services/votation_service.py`.
Acceptance (no browser):
- `plaza-metrics.js` pure functions pass a node smoke harness: week window across Sunday/Monday and epoch/ISO starts; needsSignup thresholds 0/9/10; votation tone at 29/30/59/60 percent and 7/8 days; tied-unresolved red; closed-with-empty-winner excluded from last winner; tiebreaker winner picked.
- `buildPlazaCard` returns <= 3 rows; public mode returns only the campaign row; no voter or participant names in default mode (assert on serialized output).
- Lint and build project-wide pass.
- Each action calls the named function with the right workspace id (stubbed axios), confirm dialog mandatory for vote/close/tiebreaker.
Owner eyeballs: pin density and legibility on the board, ballot-box states, coin drop, tone colors against dusk lighting, panel on mobile, Spanish copy.
