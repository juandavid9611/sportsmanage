# Zone spec: Locker Houses (people, categories, roster)

Zone ids: one dynamic layer per category `lockers:<workspaceId>` + one static `lockers-arrivals` (admin). Folder `src/sections/world/layers/lockers-roster/`.

**Deployment finding (blocker for actions).** Web `origin/develop` already calls `POST /memberships/bulk`, `POST /users/bulk-status`, `POST /workspaces` (create with creator-admin) and `DELETE /workspaces/{id}` (guards), and reads `memberships[]` on `GET /users`. In `jmanage-api` these exist ONLY on unmerged branches (`feat/bulk-category-assign`, `feat/bulk-user-status`, `feat/create-workspace`, `feat/delete-workspace`, `integ/categories`); `develop` has none. Develop's `list_users` returns one row per membership and hides workspace-less users. Merge/deploy them first (separate task T0). The hook must tolerate both shapes (dedupe by `id`; a 404/405 on an action means "deep-link instead").

## 1. Purpose and questions
- Admin: How many players per category, is any category thin or without staff? Who signed up and is waiting for a category? Who is unconfirmed/disabled? Whose profile is incomplete?
- Coach: Who is in my category, who is new, is a shirt number missing or duplicated?
- Member: Which categories exist, how big, which is mine and what is my role there?
- Public: How many categories/players does the club have? (aggregates only)

## 2. Real workflows and gaps
1. Sign-up: `amplify-sign-up-view.jsx` -> Cognito signUp -> `createUser` -> `POST /users` (public): user row (`created_time`, `shirt_number:"0"`, status active) + membership role `user` in `account.settings.default_workspace` (`user_service.create`); then `amplify-verify-view.jsx` confirms the code. Gaps: accountId defaults to `vittoriacd`; welcome email only; no signal that an admin must place the user; shirt number defaults to "0" (indistinguishable from missing); pending users cannot be re-sent a code by an admin.
2. Placement: Users list (`user-list-view.jsx`): scope chips (all / each category / Sin asignar, `user-category-scope.jsx`) -> select rows -> `user-bulk-category-dialog.jsx` (mode add or move, role) -> `bulkUpdateMemberships`. "Unassigned" is computed client-side (no active membership, or membership pointing at a deleted workspace). Gap: new sign-ups sit in the default category, so they look assigned; nothing flags them.
3. Per-user: `user-memberships-dialog.jsx` (toggle membership, role admin/coach/user/team_owner via `PATCH /memberships/{id}`).
4. Status: Pending/Confirmed/Disabled tabs; `user-bulk-status-dialog.jsx` -> `bulkSetUserStatus` (server blocks self, last active admin; account-aware Cognito).
5. Categories: `workspace-create-dialog.jsx`, delete via chip (blocked: default / has_members / has_events).
6. Profile edit (`user-new-edit-form.jsx`, shirt number) uses `PUT /users/{id}` that requires the full PII payload.
Gaps: `GET /users` is open to role `user` and returns identity card, address, rh/eps, emergency contact (`user_service._map_user`); no positions exist in the API; no category capacity; Pending tab is local state (not deep-linkable).

## 3. KPIs and alerts (all client-side from `GET /users?include_disabled=true` with no workspace_id + `GET /workspaces/all`; pure fn `buildRosterModel(users, workspaces, defaultWsId, now)`)
- Players(c): memberships in c with role `user`, user `status==='active'`. Staff(c): active memberships role `admin|coach`. Red: staff=0 and players>0. Amber: staff=1.
- Squad health(c): green >= `MIN_SQUAD` (const, default 11), amber 7-10, red <7 (only if players>0). Balance: `players / mean(players)`; flag <0.5 or >1.5 as informational chip.
- Unassigned: users with zero valid memberships (excl. disabled). Green 0, amber 1-4, red >=5 or oldest `created_time` > 7d.
- New in default category: `created_time` < 7d and only membership is the default category (needs placement). Amber if >0.
- Pending confirmation: `confirmationStatus==='pending'`. Amber >0, red if `created_time` > 7d.
- Disabled: `status==='disabled'` (neutral info).
- Recently joined: `created_time` (epoch s) within 14d; LIVE source.
- Missing shirt: `shirtNumber` in `{'', '0', null}` among players; Duplicate shirt: same non-missing number twice within one category. Amber if >0.
No new API field needed for these. Positions and capacity target are NOT available (not shown).

## 4. WorldCard (per category house)
- title: category name; icon `solar:users-group-rounded-bold`; accent: worst tone of the house.
- rows: `Players | 18 | tone squad health`; `Staff | 2 coach/admin | red if 0`; `To fix | 3 (shirt, unconfirmed) | amber if >0 else green "all set"` (admin/coach), member sees `Your role | coach`.
- Arrivals card (admin): `Unassigned 4 | red/amber/green`, `New this week 6`, `Pending 2`.
- LIVE: `unassigned>0 || signups in last 24h>0` (house card: a new signup in that category in last 24h). Public/member: LIVE off.

## 5. Panel (priority order)
1. Alerts strip (admin): chips Unassigned / Pending / No staff / Thin squad; each filters the list below. Empty: "Nothing to place".
2. Category header: players vs staff donut-free big numbers + balance bar vs other categories (small horizontal bar chart of players per category).
3. Roster table (virtualization not needed, <=60 rows): avatar (from users list, initials fallback), name, role chip, shirt, status chip, joined date; sorted alerts first. Admin/coach only; members get counts + staff names.
4. Arrivals list (admin, in `lockers-arrivals` panel): unassigned and new-in-default users, checkbox select.
5. Staff coverage list (all categories x staff names).
States: loading skeleton; empty "No players yet"; error with retry; 401/403 -> forbidden state (server decides; never hide silently); account type `tournament` -> zone not generated (club only).

## 6. Management actions (all admin; wrappers in `roster-actions.js` over existing `src/actions/*`)
| Action | Function / endpoint | Confirm | Idempotent / undo |
|---|---|---|---|
| Assign selected unassigned to category | `bulkUpdateMemberships({mode:'add'})` POST /memberships/bulk | Yes, dialog lists count+target+role | `skipped` on repeat; undo = mode remove (refused for last membership) |
| Move selected between categories | same, `mode:'move', fromWorkspaceId` | Yes | repeat is `skipped`; undo = reverse move |
| Change role | `updateMembershipRole` PATCH /memberships/{id}?workspace_id | Only if demoting last admin/coach of a category | idempotent; toast "Undo" resets old role |
| Disable / enable many | `bulkSetUserStatus(ids, disabled)` POST /users/bulk-status | Yes for disable (confirm dialog); enable none | `skipped`; undo = opposite call; show per-user errors (`self`, `last_admin`, `throttled`) |
| Create category | `createWorkspace({name})` | Name dialog only | 409 duplicate; undo = delete while empty |
| Delete category | `deleteWorkspace(id, userId)` | Yes, destructive confirm naming it; only offered when players=0 and not default | not undoable; 404 on retry = done; map 409 `default_workspace/has_members/has_events` |
Deep-link only (too complex or PII-bearing): edit profile/shirt number -> `paths.dashboard.admin.user.edit(id)`; memberships dialog -> Users list; pending verification / delete user -> Users list (`PUT /users/{id}` needs full PII; delete is destructive). Never inline: delete user, edit PII.

## 7. 3D
Per category: low-poly locker house (box + gable roof, name sign). Doors = one `InstancedMesh` of locker doors on the front (cap 24, one per player; overflow shown as "+N" sign): confirmed = team colour, pending = amber emissive, disabled = grey. Staff = flag poles at the roof (0 poles + pulsing red beacon cone = risk). Squad health = roof colour band. Recent joiners: their door sits ajar (rotated 25 deg). Arrivals yard by the gate: stacked crates = unassigned (cap 12) with amber glow. Motion (disabled under reduced-motion): beacon pulse, pending door flicker, ajar doors sway +-2 deg, ~2 materials per house, no per-frame allocations.

## 8. Privacy
- Public: only the public overview `categories:[{id,name,activePlayers}]`: house size + sign. No alerts, staff, names.
- Default (members): counts per category, staff roles count, own role/category, own door highlighted. No names beyond what the Users screen shows; no pending/disabled/unassigned.
- Admin (real role, never preview): per-category alerts, unassigned count, names in panel.
- Dev full-data: names, avatars, shirt numbers, role, status, joined date. `projectRosterUser()` is an allowlist (`id,name,avatarUrl,shirtNumber,status,confirmationStatus,created_time,memberships,role`); it MUST drop `identityCardNumber, address, rh, eps, emergencyContact*, phoneNumber, email`. Never rendered, cached in the hook state, or logged.

## 9. New backend needs (separate tasks)
- T0 (blocker): merge/deploy the four unmerged API branches + infra check; no new code.
- T1 (recommended): `GET /workspaces/roster-summary` (role `user` and above) -> `{workspaces:[{id,name,players,staff,pending,disabled}], unassigned?:n}` (`unassigned` and `pending` only if caller is admin). Lets members avoid downloading PII-bearing `/users`; hook switches to it for non-admin.
- T2 (optional): `PUT /workspaces/{id}` accepts `targetSize` for real capacity. Without it, balance is relative only.
- T3 (optional): admin resend-confirmation endpoint (Cognito `AdminResendConfirmationCode`) for pending users.

## 10. Task breakdown (owner: zone agent)
Files owned (all under `src/sections/world/layers/lockers-roster/`): `index.js` (descriptor factory `buildLockerLayers(workspaces, role)`), `roster-model.js`, `project-user.js`, `use-roster-data.js` (SWR on the same keys as `useGetUsers`/`useGetAllWorkspaces`, `refreshInterval: 60000`), `roster-card.js`, `locker-house.jsx`, `arrivals-yard.jsx`, `roster-panel.jsx`, `roster-actions.js`, `roster.smoke.js`.
Shared one-line edits: layer registry (spread `buildLockerLayers`), i18n en/es keys, smoke harness index, `.env.example` none.
Acceptance (no browser):
1. `buildRosterModel` fixtures: 173 users, 3 categories, user with 2 memberships counted in both, stale-workspace membership => unassigned, disabled excluded from players, missing/duplicate shirt detected, thresholds produce expected tones (red staff=0, amber 7-10, red unassigned>=5).
2. `projectRosterUser` smoke asserts forbidden keys absent for a payload containing every PII field.
3. `roster-card` returns <=3 rows, correct tone/LIVE for fixtures; public/member inputs yield no alert rows.
4. `roster-actions` maps 409 delete codes and per-user bulk errors to message keys; 404/405 => deep-link fallback.
5. Descriptor factory returns one layer per workspace plus arrivals only for admin; tournament account returns [].
6. `npm run lint` and `npm run build` clean project-wide.
Owner must eyeball: house readability with 30+ doors, beacon/ajar-door cues, panel on mobile, confirm dialogs, behaviour against dev API after T0.
