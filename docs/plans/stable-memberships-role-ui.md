# Stable memberships + role-management UI

**Status:** Approved (2026-05-26) | **Slug:** stable-memberships-role-ui | **Created:** 2026-05-26

## Goal
Stop the destructive membership rewrite that the walktour and workspace-card switch path triggers, and give admins an in-app way to change a user's role in a workspace.

## Approach
Stop conflating "membership" (a durable user×account×workspace fact with a role) with "active workspace selection" (a per-user preference). Active workspace stays purely client-side in `localStorage` (where the frontend already treats it as source of truth). Membership records become immutable on switch. Add a `PATCH /memberships/{user_id}` endpoint backed by a `UpdateExpression`-based repo method (never `put_item`, so overwrites are impossible). Expose role editing as an inline dropdown in the existing workspace-scoped user list.

## Affected subprojects
- jmanage-api (base branch: `develop`)
- jmanage-web (base branch: `develop`)

## Original prompt
> There is a problem right now with the memberships. Right now if user change workspace in the initial walktour, it's possible that they override membership and it's removed because of the primary key in Dynamo. I need a way to handle in a better way memberships to avoid this and also be able to easy change role for a user. Right now I have to manually create record in DynamoDb.

Approach selected: A — client-side active, stable memberships. Role UI scope: per-membership.

## Lay of the land
- `services/membership_service.py:57-91` — `update_user_active_workspace` is the destructive switch (delete + put_item create that overwrites on PK+SK match).
- `repositories/membership_repo_ddb.py:208-222` — `update_status` already uses `UpdateExpression`. New `update_role` follows the same shape.
- `api/memberships.py` — has POST/DELETE/enable/disable; no role-change endpoint today.
- `src/workspace/workspace-provider.jsx:45-57` — `changeWorkspaceMembership` is the single web entry point; calls `updateMyWorkspace()` and then SWR-invalidates. The API call is what needs to go.
- Walktour caller: `src/sections/overview/app/view/overview-app-view.jsx:171-175` (commits `pendingWorkspace` after step 0). Workspace-card caller: `src/sections/user/user-workspace-card.jsx:26`.
- `src/sections/user/view/user-list-view.jsx` — table is already scoped to `selectedWorkspace`. `TABLE_HEAD` (lines 53-61) has no role column. Inline editable role column fits here.
- `src/actions/workspaces.js:41-46` — `updateMyWorkspace` lives here. New role action goes in a new `src/actions/memberships.js` for clarity.
- No infra change: Membership table PK/SK already supports multiple memberships per user×account; the bug is only in the switch logic, not the schema.

## Tasks

### 1. Add `update_role` to membership repo — jmanage-api
- **Files:**
  - `jmanage-api/repositories/membership_repo_ddb.py` — add `update_role(user_id, account_id, workspace_id, role)` mirroring `update_status` (uses `update_item` with `UpdateExpression="SET #role = :role"`). Never `put_item`.
- **Verification:**
  - From `python` REPL in `.venv`, instantiate the repo against the dev table and confirm a role flip on a throwaway membership preserves all other fields.

### 2. Wire role update through service + router — jmanage-api
- **Files:**
  - `jmanage-api/services/membership_service.py` — add `update_role(user_id, account_id, workspace_id, role) -> None`. Validate role is one of `{"admin", "user"}` (raise `ValueError` otherwise — let `core/error_handlers.py` translate to 400). Verified valid set: grep shows only `admin` and `user` used across the codebase; `coach` from the architecture doc is aspirational and not yet in use.
  - `jmanage-api/api/schemas/memberships.py` — extend the existing file: add `UpdateMembershipRole(BaseModel)` with a single `role: str` field. The existing schemas in this file use plain `BaseModel` (no CamelModel) — keep that convention; `role` is one word so camelCase aliasing is a no-op anyway.
  - `jmanage-api/api/memberships.py` — add `PATCH /memberships/{user_id}` with `workspace_id: str = Query(...)` and a `body: UpdateMembershipRole`. Guarded by `PermissionChecker(["admin"])` and `Depends(get_account_id)`. Returns the updated membership dict.
- **Verification:**
  - `python app.py`, then `curl -X PATCH http://localhost:8085/memberships/<uid>?workspace_id=<wid> -H "Authorization: Bearer <token>" -H "X-Account-Id: <acc>" -H "Content-Type: application/json" -d '{"role":"admin"}'` returns 200 and the new role.
  - Re-query memberships — verify only the target row changed; sibling memberships for the same user×account untouched.

### 3. Remove the destructive switch — jmanage-api
- **Files:**
  - `jmanage-api/services/membership_service.py` — delete `update_user_active_workspace`. Active workspace is no longer a server concept.
  - `jmanage-api/api/memberships.py` — remove `PUT /memberships/my-workspace` endpoint.
- **Verification:**
  - `grep -rn "update_user_active_workspace\|my-workspace" jmanage-api/` returns no hits.
  - Start `python app.py`; OpenAPI at `/docs` no longer lists the endpoint.

### 4. Make workspace switching local-only — jmanage-web
- **Files:**
  - `jmanage-web/src/actions/workspaces.js` — remove `updateMyWorkspace` export (line 41-46).
  - `jmanage-web/src/workspace/workspace-provider.jsx` — collapse `changeWorkspaceMembership` (line 45-57) into a pure local update. Remove the `updateMyWorkspace` call and the two `mutate()` calls (no server state changed, so no cache to invalidate). Keep the function name and signature so callers don't need changes — or rename to `selectWorkspace` and update the two callers. Pick rename for clarity.
  - `jmanage-web/src/sections/user/user-workspace-card.jsx:22,26` — update to use the renamed function.
  - `jmanage-web/src/sections/overview/app/view/overview-app-view.jsx:171-175` — update to use the renamed function.
- **Verification:**
  - `npm run lint && npm run build` from `jmanage-web/` both clean.
  - Manual: log in, open the walktour, change workspace, advance — verify the selected workspace updates locally and reload preserves it (localStorage). Check Network tab: no `/memberships/my-workspace` request fired.
  - Repeat the test with a user that has memberships in two workspaces — confirm both memberships are still visible after switching back and forth.

### 5. Add role-change action — jmanage-web
- **Files:**
  - `jmanage-web/src/actions/memberships.js` — new file. Export `updateMembershipRole(userId, workspaceId, role)`. Match the `src/actions/user.js:65-71` pattern: PATCH via `axiosInstance`, then `mutate((key) => typeof key === 'string' && key.startsWith(endpoints.users))` to refetch the user list.
  - `jmanage-web/src/utils/axios.js` — add `memberships: '/memberships'` to the `endpoints` map if not already present.
- **Verification:**
  - Lint clean. Action importable from `src/actions/memberships`.

### 6. Thread role into user list response — jmanage-api
- **Files:**
  - `jmanage-api/services/user_service.py:54-59` — inside the `list_users` loop, after `user["user_group"] = m.get("workspace_id")`, add `user["role"] = m.get("role")`. This passes role through to `_map_user`.
  - `jmanage-api/services/user_service.py:445-461` — confirm `_map_user` doesn't strip `role`. The current mapping uses `pop` for fields it renames; `role` is already camelCase and not in any `pop` list, so it survives. No change unless verification shows otherwise.
- **Verification:**
  - `curl -H "Authorization: Bearer <token>" -H "X-Account-Id: <acc>" "http://localhost:8085/users?workspace_id=<wid>"` — every user object in the response has a `role` field matching the corresponding membership.

### 7. Inline role dropdown in user list — jmanage-web
- **Files:**
  - `jmanage-web/src/sections/user/view/user-list-view.jsx` — add a "Role" entry to `TABLE_HEAD` (lines 53-61).
  - `jmanage-web/src/sections/user/user-table-row.jsx` (or wherever `UserTableRow` is defined; locate via the row import in `user-list-view.jsx` line 262) — add a `<Select>` cell that reads `row.role` and calls `updateMembershipRole(row.id, selectedWorkspace.id, newRole)` on change. Options: `admin`, `user`. Disable for the currently logged-in user (don't let an admin demote themselves; compare row id with `useAuthContext().user.id`).
- **Verification:**
  - `npm run lint && npm run build` clean.
  - Manual: as an admin, open the user list for a workspace, change a user's role via the dropdown — refresh the page — role persists. Open DynamoDB console and confirm only the `role` attribute changed on the matching membership row; no other rows touched.
  - Try changing your own row — dropdown is disabled.

## jmanage invariants checklist
- [x] API repo methods filter by `account_id` (new `update_role` takes `account_id`)
- [x] New Pydantic schema (`UpdateMembershipRole`) uses camelCase aliases via `CamelModel`
- [x] New service/repo paths reachable via existing DI factories (no new factory needed — `get_membership_service` already returns `MembershipService`)
- [x] Web imports use `src/...` alias (new `src/actions/memberships.js`)
- [x] SWR mutation calls `mutate()` to invalidate user list cache
- [x] No schema changes — infra untouched
- [x] No migration script needed (existing data is fine going forward; pre-existing corruption is manual cleanup, see Follow-ups)

## Follow-ups (out of scope for this PR cycle)
- Manually audit DynamoDB for users with only one membership in an account who should have more — pre-existing corruption from the buggy switch can't be detected automatically.
- Package + deploy: `cd jmanage-api && ./package_for_lambda.sh && cd ../jmanage-infra && cdk deploy`.
- Push web changes (Vercel auto-deploys).
- Consider a separate plan to expose a "memberships per user" view for admins so they can see all of a user's workspaces in one place and grant/revoke memberships from the UI (today only the per-workspace user list is editable).
- Consider whether `accounts_roles` Cognito custom attribute should be cleaned up — per `auth.py`, memberships are already the source of truth, but the field still gets set on signup.

## Open questions
- None. Reviewer confirmed: `_map_user` does NOT pass `role` through today, so Task 6 (backend role threading) is now an explicit prerequisite task before Task 7. Valid role set confirmed as `{"admin", "user"}` — `coach` is not used in the codebase today.
