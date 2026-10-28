# Shop fixes + dev environment with real (scrubbed) data

**Status:** Approved 2026-10-08 | **Slug:** shop-fixes-and-dev-data | **Created:** 2026-10-08

## Goal
Fix every finding of the 2026-10-08 shop audit (web + API + infra) and prepare tooling so `dev` can mirror `prod` (scrubbed data + test users) for a non-developer teammate. Guardrails/CI/branch protection are a LATER phase.

## Affected subprojects
- jmanage-web (base `develop`), jmanage-api (base `develop`), jmanage-infra (base `main`; dev deploys from infra `develop`, prod from `main`).
- Commit locally with pathspec-limited commits (`git add <paths> && git commit -m ... -- <paths>`), because several agents share a repo. NO push, NO deploy, NO prod access.

## Contracts (all tasks must follow)
1. **Price semantics:** `price` = regular/original price; `priceSale` = discounted LIVE price, optional (null/absent = no discount; 0 is NOT "no discount" and must never be sent). Valid only when `0 <= priceSale < price`. Web cards/details: show `priceSale` as the live price and `price` struck-through only when `priceSale` is set and lower; otherwise just `price`.
2. **Stock:** `available` = units sellable now. Web form sends `available` (= the `quantity` field on create; editable on edit). API `ProductCreate.available` defaults to `quantity` when omitted.
3. **Images:** API returns working image URLs for `coverUrl`/`images` (presigned GET with ≥7-day expiry, or the bucket's public URL if the bucket policy verifiably allows it — check with READ-ONLY boto3 `get_bucket_policy`/`get_public_access_block`; never write to AWS).
4. **Orders create (`POST /orders`):** body items are `{productId, quantity, color?, size?}`; the server loads products (same account, `publish == "published"`), recomputes `subtotal`, `shipping`, `discount`, `totalAmount` itself, rejects quantity < 1 or > available, decrements stock atomically (`TransactWriteItems`: order Put + per-product Update with `ConditionExpression available >= :q` and `ADD total_sold`), binds `customer.id` to the token's `sub`, validates `workspace_id` against the caller's membership. Response shape unchanged. Cancel/refund restores stock. Shipping/discount options: keep the web's current option values as input hints (`shippingOption`, `discountCode` if present today) but compute amounts server-side; if the current UI has no server-side source for them, keep them as validated, non-negative client inputs and note it.
5. **Order visibility:** `user` role lists/gets only orders where `customer.id == sub`; `admin` sees all in account.
6. **Order status:** enum `pending, processing, paid, completed, cancelled, refunded`; transitions map enforced in the service; update via conditional `update_item` (no whole-item put); `paid` payment event sets order `paid`.
7. **Product search:** accepts `q` (name tokens + tags), `category`, `minPrice`, `maxPrice`, `sortBy`, opaque base64 `nextToken` bound to the account; `newest` without category works; `publish` filter (`user` role only sees published; admin sees all).
8. **Product listing:** query Product `account_id_index` (infra adds GSI `account_id_index` on Product: PK `account_id`, SK `id`, projection ALL; env var `PRODUCT_ACCOUNT_GSI` already read by the repo); fall back to scan with a warning only if the query raises.
9. **Validation:** `price`, `quantity`, `available`, `taxes` >= 0; `priceSale` per contract 1; name 1–200 chars; `publish` in {`published`,`draft`}; allow clearing optional fields on update (explicit null).
10. **Dev data tooling** lives in `jmanage-infra/scripts/dev_seed/` (README + `seed_dev_from_prod.py` + `create_dev_users.py` + `scrub.py`).

## Tasks

### A. Infra — Product GSI + dev-parity workflow (jmanage-infra)
- `jmanage_infra/jmanage_infra_stack.py`: add `account_id_index` GSI (account_id + id, ALL) to the Product table; env `PRODUCT_ACCOUNT_GSI=account_id_index`; keep RETAIN/PITR as-is. Run `source .venv/bin/activate && cdk synth` and `cdk diff` (read-only).
- `.github/workflows/deploy.yml`: check out the API repo at the same branch name as the infra branch being deployed (`ref: ${{ github.ref_name }}`, falling back to default branch if that ref doesn't exist) so dev infra deploys don't build the Lambda from API `main`.
- Verification: `cdk synth` ok; `cdk diff` only adds the GSI + env var; YAML valid.

### B. Dev data tooling (jmanage-infra/scripts/dev_seed/)
- `scrub.py`: per-table PII scrubbing rules, derived by READING the repos in jmanage-api/repositories and schemas (users, memberships, payment requests, orders/customer address/phone/email, donations, notifications, tournament players, etc.): emails -> `user<N>@example.test`, names -> stable fake names, phones/documents/ID numbers/addresses -> fake, avatar/file S3 keys dropped or replaced, free text cleared. Deterministic (hash-based) so references stay consistent; never log raw values.
- `seed_dev_from_prod.py`: copies every table of the stack from the prod table names to the dev table names (resolve names from CloudFormation outputs of the prod and dev stacks), scrubs, batch-writes; copies S3 objects only for non-PII public assets (logos, product images) from the prod to the dev bucket prefix `{env}/...`, re-keying `prod/` -> `dev/` prefixes if the code prefixes keys by env (read `s3_keys.py`). Safety: **dry-run by default**; requires `--confirm`; refuses to write unless the target stack name/env is `dev`; reads prod with read-only calls only; prints counts, never data. **Do NOT run it against AWS — write and unit-test the scrub logic locally with fixtures only.**
- `create_dev_users.py`: creates fixed Cognito users in the DEV pool (`us-west-2_CTvMrsxtC`) for personas admin, coach, user, team_owner, plus a tournament-type account, with memberships in dev tables matching the seeded accounts/workspaces; password from an env var / prompt, never hardcoded; dry-run default; refuses non-dev pool ids.
- `README.md`: Spanish-friendly, step-by-step for the owner (what it needs: AWS profile with prod read + dev write, order of operations, how to rerun, what is and isn't copied, how to add a new table's scrub rule).
- Verification: `python -m unittest` on scrub logic with fixtures (no real data, no AWS calls); `--dry-run` path exercised with mocked boto3.

### C. API shop fixes (jmanage-api)
- Implement contracts 3–9 in `api/products.py`, `api/schemas/products.py`, `services/product_service.py`, `repositories/product_repo_ddb.py`, `repositories/s3_adapter.py`, `api/orders.py`, `api/schemas/orders.py`, `services/order_service.py`, `repositories/order_repo_ddb.py`, `services/payment_request_service.py` (paid -> order paid; overdue accounts not hardcoded: iterate all accounts that have pending requests), plus: images `add_images` atomic (`list_append`), `ProductUpdate` can remove images and cannot overwrite `total_sold/total_ratings/reviews`, order number collision-free, cents preserved (no `int()` truncation; use Decimal), order delete -> soft-cancel + stock restore + cancel linked payment request, payment-request creation failure no longer swallowed (order cancelled + stock restored, or surfaced as 502 — choose and document), notifier errors caught and logged after the order is written, `Attr` instead of `Key` in order list filter + pagination, delete the ~3,900 lines of fake data in `api/products.py`, validate image content types/sizes in `FileSpec`.
- Tests: unittest for pure logic (pricing, validation, status transitions, token encode/validate, stock-transaction item builders); no live AWS calls.
- Verification: `python -m unittest discover -s tests -t .`, `python -m compileall`, import check with faked env as before.

### D. Web shop fixes (jmanage-web)
- `src/actions/product.js`: remove `_products` fallback; `productsEmpty` real; expose errors; `useSearchProducts` sends `q`, `category`, `minPrice`, `maxPrice`, `sortBy`; `mutate` must handle non-string keys.
- Shop list/details/cards: price semantics (contract 1), real empty/error/loading states, price slider range derived from data, category options derived from products / `PRODUCT_CATEGORY_GROUP_OPTIONS` (fix 'Shose' typo), remove fake `Pagination count={8}` (real pagination or none), safe defaults when a product has no sizes/colors, no undefined in the cart, cart uses the live (discounted) price for display only.
- Admin form: send `available`; send `priceSale` only when set (never 0); bind `publish`; bind/send `newLabel`/`saleLabel` sensibly; do not reset/navigate on failure; persist image removal; remove `console.info` and stub; non-atomic create: if image upload fails, offer retry or delete the orphan product.
- Checkout: send `{productId, quantity, color, size}` items per contract 4; show error toast on failure; handle stock/validation errors from the API with clear Spanish messages; keep payment-method behaviour.
- Role guard on admin product/order routes (redirect, not blank).
- Add `.env.example` (dev values: dev Cognito pool/client, dev API URL, region; prod values only as a commented note "set in Vercel"); do not touch the real `.env`.
- Follow CLAUDE.md UI rules (MobileDateTimePicker, variant="soft" cancel, stack narrow forms, Iconify, no emoji) and chrome-width consistency; user-facing copy in Spanish via i18n keys where the file already uses them.
- Verification: `npm run lint` and `npm run build` PROJECT-WIDE pass. No browser/Playwright (user declined); state what's unverified.

## Follow-ups (out of scope now)
- Guardrails: branch protection, required checks, GitHub Environment approval for prod, CI workflows, onboarding repo / monorepo move.
- Running the seed/user scripts against AWS (needs the owner's AWS profile and an explicit go-ahead).
- Deploy order when approved: infra `develop` (adds Product GSI) -> API `develop` -> web; GSI backfill is online and automatic.
- Data cleanup of existing products with `priceSale >= price` or `priceSale: 0` (a one-off migration in `jmanage-api/migrations/`, manual run) — write the script, do not run it.

## Open questions (assumed defaults)
- Image URLs: presigned GET (7-day) unless bucket policy proves public read is intended.
- `team_owner` sees only their own orders like `user`.
- Product `publish` values are `published`/`draft`.
