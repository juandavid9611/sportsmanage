# Contributing to the API

Read this before your first change under `api/` (or `infra/`). Setup lives in the root `README.md`
("Working on the API"). Rules that were learned the hard way are in section 3: please read them.

## 1. How the code is layered

```
api/<domain>.py     FastAPI router: HTTP only (params, Depends, status codes)   e.g. api/bank_accounts.py
api/schemas/        Pydantic request/response models                           e.g. api/schemas/bank_accounts.py
services/           business rules, no HTTP and no boto3                       e.g. services/bank_account_service.py
repositories/       DynamoDB / S3 only, one file per table                     e.g. repositories/votation_repo_ddb.py
di.py               the ONLY place that builds repos and services              e.g. get_votation_service()
core/               shared helpers (casing, money, error handlers)
auth.py             Cognito JWT + permission checkers
```

**Adding a new endpoint** (use `votations` as the smallest template):

1. Schema in `api/schemas/`, router in `api/<domain>.py`, include the router in `app.py`.
2. Rules in `services/<domain>_service.py` (raise `HTTPException` or a domain error, never touch boto3).
3. Table access in `repositories/<entity>_repo_ddb.py`; its table getter lives in
   `repositories/ddb_session.py` (e.g. `votation_table()`).
4. Wire it in `di.py` (a `get_<domain>_service()` function) and use it with `Depends(...)` in the router.
5. Tests in `api/tests/` (section 2). A new DynamoDB table also needs infra changes (section 5).

Routers never create repos; services never call `boto3`.

## 2. Running and writing tests

```bash
make api-test            # from the repo root; creates api/.venv on first run
cd api && .venv/bin/python -m pytest tests/finance/test_bank_accounts.py -q   # one file
```

No AWS account is needed. `tests/conftest.py` sets fake AWS variables and stubs the Cognito
key download before the app is imported; `moto` fakes DynamoDB and S3 (versions pinned in
`requirements-dev.txt`). If a test ever asks for credentials or the network, that is a bug in the test.

For anything that touches DynamoDB use the `finance_db` fixture of `tests/finance/conftest.py`: it
creates every table with the same keys and GSIs as the CDK stack, so conditions, transactions and
pagination behave like production. Real example (`tests/finance/test_budget.py`):

```python
@pytest.fixture
def svc(finance_db):
    return BudgetService(BudgetItemRepo(), BudgetQuantityRepo())

def test_create_item_returns_item_and_decimal_cost_is_exact(svc):
    item = svc.create_item("acc_1", "ws_1", "Cancha", "Cancha Servita", 0.1)
    stored = budget_item_table().get_item(Key={"id": item["id"]})["Item"]
    assert stored["unit_cost"] == Decimal("0.10")
```

If you add a table to the stack, add it to `TABLES` in that conftest too (see section 5).
API-level tests (routers) override the auth dependencies: see `tests/finance/test_expenses_support.py`
(`build_client`). Test the unhappy paths: other tenant, other workspace, replay, overpay, old rows
without the new fields.

### Testing concurrency (without depending on the scheduler)

Never write "start two threads, expect exactly one to win": DynamoDB does not promise which transaction wins,
and two concurrent `TransactWriteItems` on the same items may BOTH be cancelled (`TransactionConflict`). Both
cancelled is a correct outcome (the services answer 409 "changed meanwhile", nothing is written, no money is
lost or counted twice), so a test that demands a winner passes or fails depending on the thread scheduler (it
did, on CI only). Test it in two ways (helpers in `tests/finance/concurrency_support.py`):

1. **Deterministic interleaving (the real test).** Simulate "read, other writer commits, then my transaction":
   `interleave_before_commit(monkeypatch, services.payment_request_service, rival)` runs `rival()` once right
   before the operation under test performs its first `transact_write`, so its state is stale and its
   transaction is cancelled. Assert the expected result (replayed / 409 / nothing double counted), e.g.
   `test_review_that_lost_the_race_is_a_replay_and_counts_once` (`test_installments_flow.py`).
2. **Real threads (optional smoke test, name it `..._any_valid_outcome`).** Accept EVERY valid outcome:
   one wins and the others replay or answer 409, or all answer 409 and nothing is written. Always assert the
   money invariant against what was stored: never two approvals counted, `paid_amount <= total`, `paid_amount`
   equals the sum of the rows, one bank adjustment per approved payment. Never assert `outcomes == [False, True]`.

Re-reads after a `TransactionConflict` (in `except TransactionConflict:` branches) must pass `consistent=True`
to the repo `get` (`ConsistentRead=True`): an eventually consistent read can still show the state from before
the winning transaction and turn a replay into a misleading 409. Use it ONLY there (and right after your own
write); the normal path stays eventually consistent (half the cost). Queries on a GSI can never be consistent.

**What does and does not stabilize CI (read this before touching these tests).**

- moto ALWAYS reads consistently, so `ConsistentRead` is NOT what makes CI stable, and no moto test can observe
  a stale read. The only way to detect a missing `consistent=True` is to spy on the call and assert the flag
  (`spy_get_item`, `tests/finance/test_consistent_rereads.py`). The interleaving tests would pass even without
  the flag.
- CI is stable because the tests accept every valid outcome (one wins and the rest replay or answer 409, or all
  answer 409 and nothing is written) and assert the money invariant, not because of any read mode.
- moto does not apply transactions atomically across threads: `transact_write_items` deep-copies every table it
  touches and, when the transaction fails, puts that copy back. A write that another thread committed in between
  is erased by the restore, so threaded tests against moto can report outcomes that real DynamoDB never produces
  (an approved submission whose payment request lost `paid_amount`). Conversely, on real DynamoDB both competing
  transactions can be cancelled.
- The five threaded tests, marked `@moto_threads` (`tests/finance/moto_threads.py`), are OPT-IN: they are skipped
  unless `RUN_MOTO_THREAD_TESTS=1`, and CI does NOT run them (`api-ci.yml` runs plain `pytest tests`). Run them
  by hand when you change this code: `RUN_MOTO_THREAD_TESTS=1 make api-test`.
- What CI still runs: the deterministic interleaving tests (they guard the rules) and the spy tests (they guard
  `consistent=True`), plus the rest of the suite.

## 3. Rules (each one cost us something)

1. **Tenant isolation.** Every `get` takes `account_id` and returns `None` when the item belongs to
   another account; the service turns that into a 404 (`VotationRepo.get` is the model). *Why: tables
   are shared by all clubs; a missing check leaks one club's data to another.*
2. **Pick the right authorization checker** (all in `auth.py`):
   `PermissionChecker([...])` = role in the current account (answers 401 when it fails);
   `WorkspacePermissionChecker([...])` = role in the workspace given by `workspace_id` (403, no
   account-admin bypass); `ClubAccountChecker()` = the account must be a club, not a tournament account;
   `ClubFinanceAdminChecker()` = club account + admin of at least one workspace of it: finances (bank
   accounts, expenses, budget) belong to the club since 2026-11-18 (`docs/plans/finance-backend.md` section 1),
   so their `workspace_id` is a label/filter, never an access check.
   *Why: a wrong checker either leaks data of another club or locks out the admins who must see it.*
3. **Money is `Decimal`, never `float`.** Parse with `core/finance_money.py::parse_money`, store
   `Decimal`, convert for JSON with `plain_number`. *Why: `0.1 + 0.2 != 0.3`, and DynamoDB rejects floats.*
4. **Every DynamoDB `query`/`scan` follows `LastEvaluatedKey`.** Use `query_all` from
   `repositories/ddb_transactions.py` (or a local `_query_all` as in `votation_repo_ddb.py`). *Why: one
   page is at most 1 MB; an unpaginated query silently returned only 655 of 1,919 payment requests.*
5. **Writes that move money are conditional transactions with idempotency keys.** Use `tx_put`,
   `tx_update`, `transact_write` (`repositories/ddb_transactions.py`) with `ConditionExpression`
   (`attribute_not_exists(id)`, optimistic `paid_amount = :prev`) and a deterministic id built from the
   client's key (see `core/finance_money.py::valid_idempotency_key`). *Why: double clicks, retries and
   two admins at once must never double-count or half-write a payment.*
6. **Wire casing.** Payment requests (`api/payments.py`) speak camelCase (`paidAmount`); the finance
   module (bank accounts, expenses, budget) speaks snake_case. *Why: each was built against the frontend
   of its time; do not mix inside one endpoint. Follow the neighbouring endpoints.* Pydantic camelCase
   aliases come from `core/casing.py`.
7. **Never remove or rename response fields of an existing endpoint, and new fields must have defaults
   for old rows.** *Why: the deployed web and years of existing DynamoDB rows must keep working
   (e.g. rows without `allow_installments`); there are no data migrations unless the owner agrees.*
8. **JWT verification only checks the signature** (`JWTBearer.py`: no expiry, issuer or audience check).
   It is a known security gap that the owner will fix. Do not copy this pattern in new code.
9. **No secrets in code.** Read config from environment variables. The infra stack still hard-codes a
   Courier token in `infra/sportsmanage_infra/sportsmanage_infra_stack.py`: it is a known problem, do not copy it
   and never paste keys in code, tests, docs or commit messages. Never commit `.env`.
10. **Deploy order and environments.** New table: infra first, then API. A push to `develop` deploys
    DEV, a push to `main` deploys PRODUCTION (real clubs' money). Dev and prod share one AWS account.
    You never deploy by hand: GitHub Actions does it after the PR is approved and merged.

## 4. Pull request checklist

- [ ] Tests added or updated, `make api-test` passes locally
- [ ] No `float` for money; amounts validated (positive, 2 decimals, upper bound)
- [ ] Every list query paginates
- [ ] Tenant check on every get/update/delete (and workspace check where the entity has one)
- [ ] Backward compatible: no field removed or renamed, old rows without new fields still work
- [ ] Right permission checker on every new route
- [ ] Docs updated (this file, `ARCHITECTURE.md` or the plan in `docs/plans/` if you changed a convention)
- [ ] New table or index? Section 5 done, `make infra-synth` OK

PRs into `api/` and `infra/` need the owner's approval (CODEOWNERS). Small PRs get reviewed faster.

## 5. Adding or changing a DynamoDB table (or any infra)

You can do all of this without an AWS account. The deploy is done by GitHub Actions, not by you.

1. **Define the table** in `infra/sportsmanage_infra/sportsmanage_infra_stack.py` with the `club_table` helper
   (partition key `id`, GSI `account_id_index`, pay-per-request, `RemovalPolicy.RETAIN` and
   point-in-time recovery are built in). Extra lookups go in its list of GSIs:
   `bank_adjustment_table = club_table("BankAccountAdjustment", [("bank_account_id_index", "bank_account_id", "id")])`.
   Every data table must keep RETAIN + point-in-time recovery.
2. **Give the API access:** add `"<ENTITY>_TABLE_NAME": my_table.table_name` to the API Lambda
   `environment` and `my_table.grant_read_write_data(api)` in the same file.
3. **API code:** add the getter in `repositories/ddb_session.py` (`def my_table(): return dynamodb.Table(os.getenv("MY_TABLE_NAME"))`,
   copy a neighbour), then repo, service, router and `di.py` as in section 1.
4. **Test fixture:** add the table and its GSIs (names, keys, key types) to `TABLES` in
   `api/tests/finance/conftest.py`. The fixture mirrors infra; `infra/tests/unit/test_api_fixture_sync.py`
   fails when the two drift apart (a table that exists only in the fixture would make tests lie).
5. **Check it locally:** `make api-test`, then `make infra-synth` (offline synth, no credentials). To
   see what your change does to the stack: check out `develop` in a second folder (`git worktree add --detach ../base origin/develop`)
   and run `make synth-diff BASE=../base`.
6. **Open the PR.** The `infra-ci` check runs the same diff and fails with "needs owner review" when a
   resource is removed or replaced, a table key schema or name changes, or an existing table gets more
   than one new GSI (DynamoDB allows one GSI per update: split it in separate PRs). Adding a table is fine.
7. **After the merge:** the push to `develop` deploys DEV. The API only learns the table name from the
   environment variable that the infra deploy puts on the Lambda, so the table, the variable and the
   permission must exist before code uses them. The workflows handle it:
   - A push that changes `infra/` runs **Deploy Infra only**. It builds the API zip from the same commit and
     ships code, table, variable and permission together. `Deploy API` detects the `infra/` change and stops.
   - A push that changes only `api/` runs **Deploy API only**.
   - If the new code needs a table that is NOT in the same push (it was merged earlier), make sure that
     infra deploy already succeeded first. Safest for big changes: two small PRs, infra first, then the code.
   Test on dev, then a release PR `develop` -> `main` repeats this on PRODUCTION. Missing a table name only
   breaks the new endpoints (the table getters read the variable on each call), never the existing ones.

Rules for infra changes:

- **Never run `cdk deploy` (or `cdk destroy`) on your machine.** `cdk synth` is safe.
- **Never rename or re-key an existing table.** CloudFormation would REPLACE it: a new empty table and
  the old data left behind. Create a new table and migrate the data (ask the owner).
- Never rename a construct id (the first argument of `club_table`): it changes the logical id and
  looks like "remove + add" to CloudFormation.
- Dev and prod live in ONE AWS account and region (`us-west-2`); the only separation is the table and
  function names (`JmanageInfraStack-dev-*` vs `JmanageInfraStack-*`, `jmanage-api-dev` vs `-prod`). A wrong
  environment variable or profile can touch real data: that is why Daniel's optional dev identity
  (`docs/dev-aws-access.md`) is restricted to dev names.

## 6. Secrets and Claude Code

- Never commit `.env` files, keys, tokens or passwords. Run **`make hooks`** once after cloning: it blocks `.env`
  files before they are committed. CI also scans every PR (`secret-scan`); `make secrets-scan` runs the same scan
  locally (needs Docker).
- If you do commit a secret, tell the owner at once. Deleting it in a later commit does NOT remove it from git
  history: the credential must be rotated.
- Claude Code in this repo reads `.claude/settings.json`: it cannot run `cdk deploy`, push to `main`/`develop`,
  force-push, merge PRs, trigger workflows, run AWS write/IAM commands or read `.env` files, and it asks before
  other pushes, any `aws` command and edits to `.github/`, `infra/`, `.claude/`, `.githooks/` and `Makefile`.
  Do not weaken these rules to make a command go through; ask the owner instead.
- Your PR gets labels automatically (`api`, `web`, `infra`, ...) and a Slack ping to the owner. The label
  `owner-review` means it touches infra, CI, tools or these guardrails.

