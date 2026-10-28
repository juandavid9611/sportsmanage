# Zone spec: Admin Tower / Treasury (id `treasury`)

Scope: income = `payment_requests` (cuotas, multas, order-linked charges). Finance module (#175/#177) is Phase 2, backend not built.

## 1. Purpose and questions
Let admins see the health of collection at a glance and clear the approval queue without leaving the world.
- Admin: How much did we collect vs expect this month? How much is overdue (amount, count, per category)? How many proofs wait for my approval, and how old? What is the oldest overdue? What falls due in the next 7 days? Did the nightly job run? (Phase 2: cash per account, expenses awaiting approval.)
- Coach: no treasury access (server: coach is not admin). Locked building.
- Member: only "my dues" (own pending/overdue count and total, from `GET /payment_requests`, server forces `user_id=sub`). Deep link to `/dashboard/invoice/user-list`.
- Public: locked, no data.

## 2. Real workflows today and gaps
1. Admin creates charges: `POST /payment_requests?workspace_id=` (`api/payments.py`, `BulkPutPaymentRequest`, one row per user in `paymentRequestTo`, status `pending`, email + in-app notice per user). Web: `invoice-create-view` (Pagos Totales > New). Workspace (`group`) = category.
2. Auto-charges: tournament cards `POST /payment_requests/tournament-match-charges` (category `tournament_fine`, idempotent via `reference`); shop orders create a PR with `orderId` (`order_service`), status changes append order events.
3. Nightly: `scheduled_handler.handler` (06:00 UTC) -> `process_overdue_payments`: `pending` with `due_date < now` becomes `overdue`; `user_price` is REPLACED by `overdue_price` if set; notifies user (in-app + Courier), admins (email if enabled) and Slack summary.
4. Member pays offline, opens their invoice, uploads proof (`generate-presigned-urls`, S3 PUT), `POST .../request_approval` -> `approval_pending`, admins notified.
5. Admin approves by opening `/dashboard/invoice/:id/edit` and setting status `paid` via the select (`invoice-new-edit-status-date.jsx`: paid/pending/overdue/approval_pending), i.e. `PUT /payment_requests/:id`. Rejecting = setting `pending` again. No reason, no audit.
Gaps found:
- No `paid_at`, `approved_by`, `updated_at`: cash collected "this month" and collection trend cannot be dated by payment date. Only `create_date`, `due_date`, `created_time`.
- Overdue replaces `user_price`: original amount lost, expected totals drift after the job.
- `canceled` exists in the enum but the web select cannot set it; treat as excluded from expected.
- Overdue job only touches `pending` (not `approval_pending`), hardcodes `accounts = ['vittoriacd']`, compares with local `datetime.now()`. No pre-due reminders and no repeated overdue reminders.
- `list_all` queries a GSI with no `LastEvaluatedKey` loop: ~1,900 rows may exceed 1 MB and truncate silently. Verify before trusting counts (needs paginated query; separate task).
- `request_approval` does not check that the caller owns the PR.
- Approval has no dedicated endpoint; every edit PUT requires the full body.

## 3. KPIs and alerts
All from one admin `GET /payment_requests` (no `workspace_id` returns the whole account; `list_all`), mapped fields `status, totalAmount, dueDate, createDate, group, category, paymentRequestTo.name, images`. Categories from `useGetWorkspaces`. Pure function `computeTreasury(rows, now)`.
| KPI | Definition | Green / Red |
|---|---|---|
| Expected this month | sum `totalAmount`, not canceled, `dueDate` in current month | n/a |
| Collected this month | same set, status `paid` (proxy: due-date month; true paid-date needs `paidAt`, NEW FIELD) | rate >= 80% green, < 50% red |
| Collection rate | collected / expected (counts and amount) | as above; 6-month trend by `dueDate` month |
| Overdue | status `overdue`: amount, count, per `group` | 0 green; red if amount > 20% of expected or any > 30 days |
| Approvals waiting | status `approval_pending`: count, oldest age (needs `createdTime`/no change date; proxy `dueDate`; NEW FIELD `proofSubmittedAt`) | 0 green, any > 3 days amber, > 7 red |
| Oldest overdue | min `dueDate` among overdue, days | > 30 red |
| Upcoming 7d | `pending`, `dueDate` within 7 days: count and amount | informational |
| Job health | NEW: `lastOverdueRunAt` | red if > 36h |
Person-level overdue list (name, amount, days) is full-data mode only (see 8).

## 4. WorldCard
- Title: "Tesoreria". Icon `solar:wallet-bold`, accent amber (red when alert).
- Rows: "Cobrado / esperado (mes)" = `$1.2M / $1.8M (67%)` tone by rate; "Vencidos" = `14 · $420k` tone error if >0 else success; "Por aprobar" = `3` tone warning (error if oldest > 7d) else neutral.
- LIVE = `approvalPending > 0 || overdueCount > 0` (pulsing dot); no data/forbidden: locked card.

## 5. Panel (priority order)
1. Header strip: collected/expected progress bar, rate, month selector (current + 5 previous).
2. Approval queue: list of `approval_pending` (admin only, concept, category, amount, age; person name only in full mode, else "Jugador #n"), proof thumbnail needs `GET /payment_requests/:id` (images presigned there only).
3. Overdue by category: horizontal bar (count + amount), click filters to deep link.
4. Collection trend: 6-month column chart rate by `dueDate` month.
5. Upcoming 7 days: compact list.
6. Phase 2 (hidden behind flag until backend): cash by bank account, expense queue.
States: loading skeleton; empty "Sin cobros este mes"; error (never render zeros on error, per PR #177 review item 4); 401/403 -> forbidden state; stale banner if SWR error with cached data.

## 6. Management actions
| Action | Function / endpoint | Roles | Confirm | Idempotency / undo |
|---|---|---|---|---|
| Approve proof (mark paid) | `updatePaymentRequest(id, body{...row, status:'paid'}, workspaceId, orderId)` -> `PUT /payment_requests/:id?workspace_id=` | account/workspace admin (WorkspacePermissionChecker) | Yes: dialog with amount, payer (full mode), proof | Idempotent (same status); undo = set `pending` (re-confirm). Notifies payer, appends order event. |
| Reject proof | same, `status:'pending'` | admin | Yes | Idempotent; no reason field exists, so deep link to edit for a message |
| Open proof | `useGetPaymentRequest(id)` images | admin | no | read-only |
| Re-run overdue job | `POST /scheduled/process_overdue_request_payments` (admin) | admin | Yes ("notifies users by email") | Idempotent in effect (only still-pending past-due); expose only if API lacks scope issues |
| Create charges, edit, delete, cancel, tournament charges | deep link `/dashboard/invoice/new`, `/:id/edit`, tournament page | admin | existing screens | not from panel (bulk and destructive) |
Body for PUT must be rebuilt from the row (createDate, dueDate, concept, description, category, group, `paymentRequestTo` as `[{id,name,email}]`, `userPrice=totalAmount`, `overduePrice`). Full-data disabled: approve button disabled when payer cannot be shown? No: approval works by id, label stays "Jugador #n". Never call DELETE from the panel. Phase 2 actions (approve/reject/mark-paid expense) are specified by the #175 contract; build only after backend and after contract decisions in the #175 comment (camelCase, payment ledger, private proofs, atomic idempotent mark-paid, approver != requester).

## 7. 3D representation
Tower with a vault door. Stack of gold coin discs on a pedestal: height = collected/expected (0..1, 8 discs max, instanced mesh). Red beacon light on the roof with intensity/pulse scaled by overdue count (0 = off, 1-5 slow, >5 fast). Approvals = paper envelopes (max 6, then "+n" sprite) floating above an in-tray, bobbing. Vault door glows green at rate >= 80%, amber 50-80, red < 50. Low-poly boxes/cylinders, shared materials. Reduced motion: no pulse, static glow. Locked: padlock and dark door.

## 8. Privacy by mode
- Default: aggregates only (counts, sums, per category). Admin sees them, member sees own dues, public sees nothing. No names, no proof images in 3D; approval queue rows anonymous (concept + category + age).
- Full-data (dev): payer names (`paymentRequestTo.name`), per-person overdue list, proofs (via `GET /:id`). Never email, phone, national ID, address, health.
- Server enforcement unchanged; 403 -> forbidden state.

## 9. Backend needs (separate tasks)
1. `paidAt`, `approvedBy`, `proofSubmittedAt`, `updatedAt` on payment requests (set in `update`, `request_approval`); keep `originalPrice` when overdue replaces price.
2. `GET /payment_requests/summary?month=` admin only: `{expected, collected, overdue:{count,amount,byGroup,oldestDueDate}, approvalPending:{count,oldestAt}, upcoming7d, trend[6]}`; avoids shipping 1,900 rows every 60s.
3. Paginate `list_all`.
4. `GET /scheduled/status` or write `lastOverdueRunAt` to account settings.
5. Loop over all accounts, UTC date compare, in overdue job.
6. Finance module per #175 (after decisions).

## 10. Tasks and ownership
Files: `src/sections/world/layers/treasury/{index.js (descriptor), treasury-building.jsx, treasury-panel.jsx, treasury-card.js, compute-treasury.js, use-treasury-data.js, approve-dialog.jsx}`; imports existing `src/actions/paymentRequest.js` (no edits). Shared one-line registry edit: `src/sections/world/layers/registry.js` plus locale keys in `src/locales/langs/{es,en}/common.json` (keys prefixed `world_treasury_`).
Tasks: T1 `compute-treasury.js` pure + card builder; T2 data hook (SWR 60s, `useGetPaymentRequests(undefined)` is null-guarded, so add a hook in the layer calling `fetcher(endpoints.paymentRequests)`); T3 building; T4 panel + dialog; T5 backend items 1-2 (API repo, own PR).
Acceptance (no browser): unit tests/smoke for `computeTreasury` (empty, all paid, canceled excluded, month boundaries, overdue by group, oldest overdue, approval age, upcoming window, rate 0/0 = null, 1,900-row perf < 50 ms); card rows/tone/LIVE truth table; PUT body builder equals row fields and sets status; layer returns forbidden on 403 mock; person fields absent from default-mode output (assert keys); `npm run lint` and `npm run build` project-wide.
Owner eyeballs: coin stack height vs rate, beacon pulse, envelope count, dialog copy, panel on mobile, approve flow on dev data (notification fires).
