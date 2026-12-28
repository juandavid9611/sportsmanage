# Finance backend (issue jmanage-web#191, v2 + fixes) — binding spec for the API work

**Status:** owner asked: "review the full issue with comments, apply the fixes you consider, implement in the API and open the PR". This spec = the issue v2 (body + all 5 comments, last update 2026-10-22T21:57Z) plus the corrections below. Where this file and the issue disagree, THIS FILE wins (reasons given). Issue text: /tmp/issue191-now.md.

Repos: API `api/` (originally the separate jmanage-api repo) (read origin/develop via `git show`/`git grep`; never touch its working tree), infra `infra/` (originally jmanage-infra).
Test env (outside the repo): `/tmp/finance-venv/bin/python -m pytest tests/finance -q` (pytest + moto[dynamodb,s3] + project requirements). No `pip install` into the project venv.

## 0. Conventions to follow (read a template first: votations = repositories/votation_repo_ddb.py, services/votation_service.py, api/votations.py, di.py)
- Layers: `api/` router -> `services/` -> `repositories/` (DynamoDB/S3 only); wiring in `di.py`; schemas in `api/schemas/`.
- One table per entity, partition key `id`, tenant column `account_id`. Repos read with `get(id, account_id)` and return None on tenant mismatch (=> 404). ALL list reads follow `LastEvaluatedKey` (helper `_query_all` pattern). A single non-paginated query silently truncates at 1 MB (this already hid 1,255 of 1,919 payment requests).
- Wire casing: Parts 1 and 3 (accounts, expenses, budget) = **snake_case** (decided in #175/#191, frontend built that way). Everything added to `payment_requests` = **camelCase** (`allowInstallments`, `maxInstallments`, `paidAmount`, `originalAmount`, `accountId`, `submissionId`, `fileNames`...). Internally the payment table stores snake_case (`allow_installments`...) and `_map_payment_request` maps to camelCase like the existing fields.
- Money: `Decimal` everywhere, never float. Reject NaN/inf/negative where not allowed; max 1_000_000_000_000; at most 2 decimals. Currency = the account's currency (`settings.currency`, COP for Vittoria): stored on BankAccount as `currency` (immutable after create), returned in responses. JSON numbers (int when integral else float) as the existing code does (`_plain_number`).
- ids: `<prefix>_<uuid4 hex>`: bac_ adj_ exp_ epy_ bgi_ bgq_ sub_.
- Errors: 404 not found/other tenant, 409 state/idempotency conflicts, 422 validation, 403 permission. Messages in English (API convention), no stack leaks.
- Notifications: existing `notifier` (orchestrator) only; never block the money path on a notification failure (log + continue).
- No secrets, no `.env` reads, no deploys, no pushes by agents.

## 1. Authorization: finances belong to the CLUB (decision by Daniel, 2026-11-18)

**Decision (2026-11-18, Daniel):** bank accounts, adjustments, expenses (and their payments) and the budget are the
club's, not one category's. Any user who is an ACTIVE admin of AT LEAST ONE workspace (category) of a club account
sees and manages all the finances of that account, whatever category they stand in; anyone else gets 403.
Tournament accounts still have no finance. This replaces the original "workspace admin" decision below.

- Every finance endpoint (parts 1, 3: `/bank-accounts` + adjustments, `/expenses` + approve/reject/mark-paid/
  presigned urls, `/budget-items`, `/budget-quantities`) = `Depends(ClubFinanceAdminChecker())` (`auth.py`): club
  account (403 otherwise) + the caller has an active `admin` membership in some workspace of that account, read from
  the memberships table (never the JWT). No account-admin bypass. There is no finance "resumen" endpoint: the web
  builds the summary from these lists.
- `workspace_id` query param is OPTIONAL and never decides access:
  - lists: a filter; without it, everything of the account through the existing `account_id_index`
    (`account_month_index` for quantities), fully paginated (`query_all`);
  - create: the category the row is filed under; required and must be a workspace of the account
    (`WorkspaceRepo.get(workspace_id, account_id)`), else 422;
  - get/update/delete/approve/reject/mark-paid: ignored (old clients still send it). Only the tenant is checked
    (`get(id, account_id)` => 404 for another club). Repo guards keep `workspace_id = <value read>` so a concurrent
    move is detected.
- Entities still store `workspace_id` (the category where they were created). Expenses and budget items can be moved
  with an optional body `workspace_id` on PUT (validated like create; a move never needs a new approval). Expense
  payments live with their expense, adjustments with their bank account.
- **Cross-workspace rule: removed.** Using any bank account of the club (planned account on an expense, `mark-paid`,
  crediting an abono in `review_payment` / `PUT status=paid`) only needs club finance admin
  (`services/finance_access.py::require_account_workspace_access` now = `require_club_finance_admin`). The bank
  account must still exist in the same tenant, be active and have the same currency.
- **"Another admin must approve": removed (2026-12-03).** Any club finance admin may approve an expense, including
  the one who requested it; `approved_by` records who approved.
- Budget: items and monthly quantities are club-wide. An expense may link a budget item of any category of the club.
  Names are unique per expense category among the ACTIVE items of the club for new names, renames and reactivations
  (409); items of two workspaces that already shared a name before 2026-11-18 coexist and stay editable (both are
  shown). Quantity rows keep their id `bgq_<item_id>_<month>` (unique club-wide, so an item appears once per month);
  their `workspace_id` follows the item. `GET /budget-quantities?workspace_id=X` returns the rows of the items
  currently filed under X.
- **Compatibility:** no data migration and no new index. Existing rows are read as they are (their `workspace_id`
  becomes a label). Clients that send `workspace_id` keep working (as a filter on lists).
- Income budget (2026-11-18): `GET /payment_requests/club` (read-only, `ClubFinanceAdminChecker`, optional `workspace_id`
  filter) returns the payment requests of ALL categories of the club, so the web can add up the budgeted/collected
  income. `GET /payment_requests` is unchanged (players only see their own).
- Payment requests stay per category (their own checkers, unchanged); crediting an approved abono to ANY bank account
  of the club works for the admin of the request's category.

*Original decision (2026-10, superseded):* every finance endpoint required `WorkspacePermissionChecker(['admin'])` +
required `workspace_id`; `get` also checked `workspace_id`; using a bank account of another workspace required being
admin of that workspace too.

- Payment-request flows keep their existing checkers, plus: `submit_payment` caller must BE the person charged (`payment_request.user_id == current_user["sub"]`), else 403 (today `request_approval` is open to any workspace member: security fix). `review_payment` = workspace admin of the payment request's `group`.

## 2. Part 1 — BankAccount, Adjustment, Expense, ExpensePayment (agent F1)
Fields exactly as the issue (snake_case). Additions/fixes:
- BankAccount also: `currency`, `updated_at`, `updated_by`. `balance` is derived in GET (list and detail): `opening_balance + Σ adjustments.amount − Σ ExpensePayment.amount` for that account, reading BOTH sets through the GSIs, fully paginated. Soft delete only (`is_active=false`); DELETE on an account that is already inactive = 200 no-op.
- Adjustment: `amount` non-zero (may be negative), `date` ISO date, `note` <= 280 chars, `source` ('manual' | 'payment_request'), `payment_request_id`/`submission_id` nullable. Deterministic id for payment-request ones: `adj_pr_<paymentRequestId>_<submissionId>`; creation uses `ConditionExpression attribute_not_exists(id)` so a retry cannot duplicate. API clients can only create `source='manual'`.
- Expense: fields per issue v2 + `currency`. `status` flow `pendiente -> aprobado -> pagado`, `pendiente|aprobado -> rechazado`.
  - `POST /expenses`: status `pendiente`, `requested_by` = caller. `budget_item_id` if given must exist for this account (any category since 2026-11-18; 422 otherwise); `budget_quantity` int >= 1 only with an item. Optional `account_id` = PLANNED bank account of payment: validated like `mark-paid` (exists for this tenant, `is_active`, same currency, caller is club finance admin (section 1; was the cross-workspace rule); 422/403 without writing anything) and stored as `bank_account_id`; blank = not sent. Without it the behaviour is unchanged.
  - `PUT /expenses/:id`: 409 if it has any ExpensePayment. If status was `aprobado` and a money/beneficiary/category field changes, status goes back to `pendiente` and `approved_by/approved_at` clear (an approved expense cannot be silently rewritten). Stores `updated_by/updated_at`. `account_id` (planned account) can be set, changed or cleared (null/blank) here with the same validation as on create (re-sending the stored one is a no-op); changing it does NOT need re-approval, and with payments the whole PUT is 409 as before. `mark-paid` may use another account and then overwrites it with the one used. `status`, `paid_amount`, `requested_by`, `approved_*` are NOT writable.
  - `DELETE`: only `pendiente` (409 otherwise).
  - `approve`: only from `pendiente` (409). Since 2026-12-03 the requester may approve their own expense (the "needs another admin" 409 was removed).
  - `reject`: from `pendiente|aprobado`, reason required (<= 280), 409 if it already has payments.
  - `mark-paid` body `{amount?, account_id, paid_at, file_names, idempotency_key}`: `idempotency_key` OPTIONAL for now because the existing frontend (`feat/finanzas-club`, PR #177) does not send it; when present (8-64 chars `[A-Za-z0-9_-]`) it gives full replay protection, when absent the server generates a random key (no dedupe, but the overpay condition still bounds the damage). Document in the PR that clients should send it and that it becomes required once the frontend does. Requires status `aprobado` (409). `amount` defaults to the remaining balance; `0 < amount <= remaining` else 422. Account must exist, same tenant, `is_active`; any account of the club is allowed (section 1, 2026-11-18; was the cross-workspace rule). `paid_at` ISO date, not more than 1 day in the future. Everything in ONE `transact_write_items`: Put ExpensePayment (`id = epy_<expense_id>_<idempotency_key>`, `attribute_not_exists(id)`) + Update Expense (`paid_amount = paid_amount + :a`, `account_id = :acc`, `status = :new`, `updated_at`, condition `status = :aprobado AND paid_amount <= :max` where `:max = total_amount - a`). A replay of the same key returns the stored payment with 200 and does NOT change anything; the same key with a different amount/account = 409. When `paid_amount >= total_amount` status -> `pagado`.
  - `Expense.paid_amount` is a stored counter maintained ONLY by that transaction (never recomputed by summing on every read). `Expense.account_id` = account of the latest payment (read-only).
  - File keys: built server-side as `accounts/<account>/expenses/<expense_id>/<payment_id>/<file>`; file names validated (no `/`, `..`, <= 120 chars). Responses return `payments: [...]` and `proof_images` = short-lived presigned GET urls for the keys of all payments (never raw keys). `POST /expenses/:id/generate-presigned-urls` takes `[{file_name, content_type}]` and returns `{urls: {file: url}}` (existing payments/products format), PUT urls scoped to the expense prefix. (The bucket's private-prefix policy is infra work, listed as follow-up.)
  - `GET /expenses` filters `status, account_id, team, category, date_from, date_to` applied SERVER side (FilterExpression over the paginated GSI query), sorted by `expense_date` desc then id.
- Importing the Excel history: NOT an API override. Deliver `migrations/import_expenses_from_csv.py` (dry-run by default, `--confirm` to write, refuses non-dev table names unless `--allow-prod`), writing Expense + ExpensePayment items with `source='import'`.

## 3. Part 3 — Budget (agent F2)
`BudgetItem {id, account_id, workspace_id, category, name, unit_cost, is_active, created_at, updated_at}` (category one of the 9 values the frontend defines: Cancha, Entrenador, Arbitraje, Transporte, Indumentaria, Servicios, Torneos, Multas, Otros (`Expense.team` is masculino|femenino|master|general); category/team enums live in `api/schemas/finance_constants.py` — take the list from the Expense schema owned by F1: define it once in `api/schemas/finance_constants.py`, owned by the FOUNDATION commit), `BudgetQuantity {id=bgq_<item_id>_<YYYY-MM>, account_id, workspace_id, item_id, month, quantity}`.
- `PUT /budget-quantities?workspace_id&month` body `[{item_id, quantity}]`: validates month `^\d{4}-(0[1-9]|1[0-2])$`, every `item_id` exists for this account (any category since 2026-11-18; 422 listing the bad ids, nothing written), `quantity` int 0..100000. Items NOT listed are left untouched; `quantity = 0` deletes the row. Idempotent. Duplicate item ids in the body = 422.
- `GET /budget-quantities?workspace_id&month` returns only rows that exist. Soft delete items; names unique per (club, category) among active items (409), see section 1 for the rows that already existed.
- **Income in the budget (2026-12-28):** `BudgetItem.kind` = `expense` (default, also for every row stored before) | `income`. Income categories: `Cobros a jugadores` + the ones of `/incomes` (`BUDGET_INCOME_CATEGORIES`). `GET /budget-items` returns income items ONLY with `?include_income=true`, so older clients keep seeing expenses only; `kind` is on the wire only when it is `income`. Names are unique per (club, kind, category). An expense cannot link an income item (422). `core/budget_model.py` excludes income lines from the expense budget and adds them up in `expected_income`.
- **Price per month (2026-12-28):** `PUT /budget-quantities` accepts an optional `unit_cost` per row and `GET` returns it: each month keeps its own price, so editing a concept does not rewrite past months. Without it the stored price (or the item's `unit_cost`) is kept. No new tables, no migration.
- Web: `/dashboard/finanzas/budget?mes=YYYY-MM&vista=planear|seguimiento`. Tracking counts every expense of the month in its category, linked to a concept or not.

## 4. Parts 2 + 4 — payment requests: installments, review, account link (agent F3)
Stored on the PaymentRequest item (internal snake_case): `allow_installments` (bool), `max_installments` (int|null), `paid_amount` (Decimal), `original_amount` (Decimal), `status_before_review`, plus the new status value `partial` and the existing `canceled`.
**Backward compatibility (Daniel: "no migration needed" — we make that true):**
- Reads default missing fields: `allowInstallments=false`, `maxInstallments=null`, `paidAmount = totalAmount if status=='paid' else 0` (partial/overdue/pending => 0 unless stored), `originalAmount = totalAmount`. Never required to be stored for old rows. The 1,668 paid / 218 overdue / 23 pending / 10 approval_pending existing rows (vittoriacd) keep working untouched.
- `POST /payment_requests/:id/request_approval` STAYS as a deprecated alias: same checks as `submit_payment` with `amount = remaining` (full), body `file_names`. The old frontend keeps working.
- **Legacy `approval_pending` rows with receipts but no submission (10 in prod today):** `GET` detail shows a virtual submission `{id:'legacy', source:'legacy', amount:<remaining>, fileNames:<images>, status:'pending_review'}`; `review_payment` with `submissionId='legacy'` persists it (conditional put) and then proceeds normally. No data migration.
- `PUT /payment_requests/:id` (workspace admin): `status` must NOT accept `partial` (422). `userPrice/totalAmount` cannot go below `paid_amount` (409). Setting `status=paid` by hand (Luis's current flow) sets `paid_amount = total`, records an approved submission `source='manual'` for the remaining amount (audit), creates NO adjustment, and clears `status_before_review`. Moving a request out of `paid`/`partial` is 409 when ANY approved submission exists (tracked money; use review); legacy paid rows (no submissions) may still be reverted as today and reset `paid_amount` to 0. `allowInstallments=true` requires `maxInstallments >= 2` (422); turning it off is allowed (later abonos are forced to the full remaining). `bulk_create` copies `allowInstallments/maxInstallments` into every per-player request and sets `original_amount = userPrice`, `paid_amount = 0`.
- `POST /payment_requests/:id/submit_payment` body `{amount, fileNames, accountId?}`: caller must be the payee (403). Allowed statuses `pending|overdue|partial`; `approval_pending` => 409 "a submission is already under review" (one at a time). `allowInstallments=false` => amount forced to the remaining balance. Else `0 < amount <= remaining`; let `n` = count of non-rejected submissions: if `max_installments` and `n >= max` => 409; if `n + 1 == max` the amount MUST equal the remaining balance (422, otherwise the debt could never be completed). `fileNames` non-empty, validated, keys built server-side with the existing `invoice_file(...)` builder and APPENDED (existing receipts are never overwritten); if the S3 repo can check existence do so (422 if a file was never uploaded). `accountId` optional: must exist, same tenant, active, club account (tournament accounts => 422); it is the destination the player says they paid into; the admin confirms at review. Creates the submission `pending_review`, sets `status_before_review`, status -> `approval_pending`, notifies like today.
- `POST /payment_requests/:id/review_payment` body `{submissionId, approve, accountId?}` (workspace admin of the request's group): one `transact_write_items`: Update submission (`status = pending_review` -> approved|rejected, `reviewed_by/at`) + Update payment request (`paid_amount = paid_amount + :a`, new status, optimistic condition `paid_amount = :prev`), + when approving with a final account (`accountId` from the admin, else the submission's): Put adjustment `adj_pr_<pr>_<sub>` (`attribute_not_exists`) in the SAME transaction, club-finance-admin check (section 1; was the cross-workspace rule) applied BEFORE the transaction. Replaying an already-reviewed submission with the same decision => 200 with the current state, no double count; with the opposite decision => 409.
  - **Amendment (the admin sets the amount; supersedes the amount rules of `submit_payment` above).** The player does NOT choose amounts: `submit_payment` ignores any `amount` in the body, stores the submission with `amount = null` ("to be defined", still `pending_review`) and only enforces the cap (`n >= max_installments` => 409). `review_payment` body gains `amount?` (Decimal, used only when approving; rejecting ignores it). Approving resolves the amount as: `amount` from the body, else the amount of an OLD submission, else the remaining balance when the request has no installments, else 422 "amount is required". Rules (all 422 unless noted): `0 < amount`, 2 decimals, `amount <= remaining`; without installments it must equal the remaining balance; on the last allowed installment (`non-rejected submissions including this one >= max_installments`) it must equal the remaining balance. An amount inherited from an old submission that no longer fits the balance keeps the old 409. The approved amount is written to the submission (same conditional transaction: submission `pending_review -> approved` + `paid_amount` guard + bank adjustment with that amount), so `paidAmount`, status (`paid`/`partial`/`overdue`) and the adjustment all use what the admin confirmed. Replaying an approval with a different `amount` => 409 "already approved for X"; with the same or no amount => 200 replayed. `GET` detail returns `submissions[].amount = null` while pending. `PUT` with `status=paid` over a waiting receipt without amount pays the remaining balance. Old submissions (with `amount`) keep working untouched; the web preloads that amount in the admin field.
  - Approve: `paid_amount >= total` => `paid`; else status = `overdue` if `status_before_review` was `overdue` (it stays overdue until fully paid), else `partial`. Reject: restore `status_before_review`, notify the payee (`notifier.payment_updated`) so they can retry.
  - Status changes go through the SAME path as `update()` (`_append_order_event_for_status`), so a linked order is marked paid only when the request reaches `paid` (`partial`/`overdue` abonos do not move the order; `PR_STATUS_TO_ORDER_EVENT` has no `partial`, keep it that way).
- Overdue job (`process_overdue_payments`, also run by the PaymentScheduler Lambda): process `pending` AND `partial`. For a request whose `user_price` is replaced by `overdue_price`, store `original_amount` first (if not stored), keep `paid_amount`; remaining = `max(0, total - paid_amount)`; if paid >= new total => `paid`. A `partial` past due => `overdue` keeping `paid_amount`. Idempotent (running twice changes nothing).
- `GET /payment_requests` list adds `allowInstallments, maxInstallments, paidAmount, originalAmount` (no submissions). `GET /payment_requests/:id` adds `submissions` (admin: all; payee: own). Responses never expose other people's data beyond today's fields.
- Part 2 adjustment: only when a final `accountId` exists. Out of scope: reversing a paid request (blocked instead, see PUT rule), Expense.
- Tournament accounts: installments work, `accountId` is rejected, no adjustments.

## 5. Infra (me): tables, GSIs, env vars, grants
BankAccount (`account_id_index`: account_id/id) | BankAccountAdjustment (`bank_account_id_index`: bank_account_id/id, `account_id_index`: account_id/id) | Expense (`account_id_index`) | ExpensePayment (`expense_id_index`: expense_id/id, `bank_account_id_index`: bank_account_id/id) | BudgetItem (`account_id_index`) | BudgetQuantity (`account_month_index`: account_id/month) | PaymentSubmission (`payment_request_id_index`: payment_request_id/id) | FinanceTournament (`account_id_index`, 2026-11-20, section 8). All PAY_PER_REQUEST + RETAIN + PITR, projection ALL. Env: `BANK_ACCOUNT_TABLE_NAME, BANK_ADJUSTMENT_TABLE_NAME, EXPENSE_TABLE_NAME, EXPENSE_PAYMENT_TABLE_NAME, BUDGET_ITEM_TABLE_NAME, BUDGET_QUANTITY_TABLE_NAME, PAYMENT_SUBMISSION_TABLE_NAME, FINANCE_TOURNAMENT_TABLE_NAME` on the API Lambda; the PaymentScheduler Lambda also gets `PAYMENT_SUBMISSION_TABLE_NAME` and `BANK_ADJUSTMENT_TABLE_NAME` (+ grants) because `di.get_payment_request_service()` builds those repos.

## 6. Tests (all agents; pytest + moto in /tmp/finance-venv)
Real DynamoDB semantics through moto (conditions, transactions, GSIs, pagination with > 1 MB or a forced small `Limit`), not hand-written fakes for the money paths. Required cases per part: tenant isolation (other account => 404), club scope (admin of another category sees and manages; non-admin => 403; since 2026-11-18, was "wrong workspace => 404/403, cross-workspace account => 403"), replay idempotency (mark-paid, review, adjustment), concurrent double submit (two transactions, one wins), overpay/underpay boundaries, status machine illegal moves, pagination (> 1 page), Decimal exactness (0.1+0.2), max installments incl. the "last must cover the balance" rule, legacy rows (no new fields) behave as before, overdue job on `partial`, PUT guards. Existing tests must still pass: `/tmp/finance-venv/bin/python -m pytest tests -q`.

## 7. Out of scope (state in the PR)
Private S3 prefix/bucket policy; account-wide admin role; reversal of paid requests; frontend changes (Daniel's repo); `feat/finanzas-*` branches; Excel import beyond the CSV migration script.

## 8. Finance tournaments: budget of a tournament (Daniel, 2026-11-20)

Budget a tournament in **Finanzas > Torneos** and compare it with what really happened. Daniel's decision: it does NOT
depend on "Torneos del Club" (that module is only the sports record: roster, matches; it stays exactly as before).
The admin creates the club's OWN financial tournament, budgets it first and then sees the real charges and expenses
against it. Example: 30 expected players x 200,000 = 6,000,000; registration 5,000,000 + coach 1,000,000 + kits
50,000 per player => costs 7,500,000, expected profit -1,500,000, break-even price 250,000.

- **Table `FinanceTournament`** (`club_table`: key `id`, `account_id_index`, PAY_PER_REQUEST, RETAIN, PITR; env
  `FINANCE_TOURNAMENT_TABLE_NAME` + grant on the API Lambda only). Item: `{id: "ftn_<hex>", account_id, workspace_id?
  (category label), name, start_date?, end_date?, status (planeado | en_curso | cerrado), expected_players (int
  0..10000), price_per_player (Decimal >= 0), currency, notes?, revision (int), created_at/by, updated_at/by,
  lines: [{id: "ftl_<hex>", name, category (EXPENSE_CATEGORIES), amount (Decimal > 0, 2 decimals), per_player, notes?}]}`
  (max 50 lines). Line ids are stable (existing lines send their id back; unknown/repeated ids => 422).
- **Routes** (`api/finance_tournaments.py`, snake_case, `ClubFinanceAdminChecker`, other club => 404):
  `GET|POST /finance-tournaments` (the list carries `totals`: expected income/costs/profit, billed, collected, spent,
  real profit, counts; two queries for the whole list), `GET|PUT|DELETE /finance-tournaments/{id}`,
  `GET /finance-tournaments/{id}/summary`, `POST /finance-tournaments/{id}/charges`. PUT: absent fields are kept,
  `lines` replaces all lines, `revision` is required and guarded (`account_id = :a AND revision = :r`, 409 if another
  admin saved). DELETE only without ANY linked payment request or expense (any status), else 409 "close it instead".
  Without the env var (table not deployed yet) the routes answer 503 with a clear message; nothing else breaks.
- **Links (optional attributes, no index):** payment requests `tournamentId` (camelCase; also accepts `tournament_id`;
  PUT: absent = keep, "" = unlink), expenses `tournament_id` + `tournament_line_id` (line requires the tournament;
  changing the tournament clears the line; a label: never sends an approved expense back to "pendiente"). Validated
  against `FinanceTournament` (tournament of the account, line among its lines; 422); re-sending a stored link is a
  no-op. Filters: `GET /payment_requests/club?tournament_id=`, `GET /expenses?tournament_id=` (account GSI +
  FilterExpression, paginated).
- **Charges** body `{user_ids, due_date, workspace_id?, allow_installments?, max_installments?}` (camelCase spellings
  accepted): one payment request per chosen user through `PaymentRequestService.bulk_create` (same validation and
  notification): `userPrice = price_per_player`, concept `Torneo <name>`, category `Torneos`, group = body
  `workspace_id` or the tournament's (must be a category of the club, 422), due date at 23:59:59, `tournament_id`.
  422 if the price is 0, 409 if the tournament is `cerrado`. Users must be active members of the club
  (`skipped: not_member`; `UserRepo.get` has no tenant check) and exist (`user_not_found`). Idempotent per
  (tournament, user): users with a non-canceled charge are skipped (`already_charged`) and the id is deterministic
  (uuid5 of account/tournament/user/attempt, attempt = number of canceled charges) with `attribute_not_exists(id)`, so a
  retry or two admins never charge twice (lost put => consistent re-read). Answer `{created, skipped, errors}`.
- **Summary** (`compute_summary`, Decimal): expected = expected_players x price; line = amount (x expected_players when
  `per_player`); profit; break-even = ceil(costs / expected_players), null with 0 players. Real = non-canceled charges of
  the tournament (collected = paid amount, legacy `paid` rows in full; pending; charges paid in full vs all charges),
  non-rejected expenses per line (total amount; without a line or whose line was removed = `unassigned_spent`), real
  profit = collected - spent.
- **Web:** Finanzas > Torneos lists the finance tournaments (+ "Nuevo torneo"). The detail uses the same screens as the
  club budget: "Planear" (players x price, cost lines by category, copy the costs of another tournament; autosave with
  the revision lock, 409 => banner to load the new version) and "Seguimiento" (summary per cost). It also changes the
  status, deletes when there are no movements, "Generar cobros" with a picker of the club's users (category filter,
  chosen vs expected), shows the tournament's charges and registers an expense per line. The expense form offers
  Torneo / Línea de costo (optional).
- **Trying it before infra deploys (local only):** `api/scripts/local_ddb.py` runs a moto DynamoDB on 127.0.0.1:8010
  with the `local-FinanceTournament` table (items kept in `~/.cache/sportsmanage/local-ddb/tables.json`); a LOCAL
  `api/.env` with `FINANCE_TOURNAMENT_TABLE_NAME=local-FinanceTournament` and
  `FINANCE_TOURNAMENT_DDB_ENDPOINT=http://127.0.0.1:8010` sends only that table there (`ddb_session.local_dynamodb`:
  localhost only, refused in Lambda, dummy credentials). Everything else, including the charges and expenses created
  from the screen, still goes to the dev tables. Never set the variable on a deployed function.
- **Replaced design (never deployed):** the earlier draft of this branch stored a `budget` map on the ClubTournament
  item and charged its roster (`/club-tournaments/{id}/budget*`, `/club-tournament-budgets`); all of it was removed.
- **Apart from the club's monthly budget (web, 2026-12-28, Daniel):** tournaments are charged on their own, so
  `/finanzas/budget` leaves out every charge, expense and budget concept of the category `Torneos` or linked to a
  tournament (`isTournamentRow` in `budget-logic.js`) and only shows a note with the month's totals and the expenses
  and charges with no tournament assigned. The charge form (category `Torneos`) lets the admin choose the tournament
  (`tournamentId`), also on old charges. Nothing stored is deleted. The rest of Finanzas (accounts, expenses, summary KPIs)
  still counts them, and so does the budget block of `core/financial_insights.py`, which the web budget does not use.
