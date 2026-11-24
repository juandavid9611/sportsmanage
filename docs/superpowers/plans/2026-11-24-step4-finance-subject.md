# Step 4: Finance. `subject` on charges, unified Budget read model, Order cleanup, computed debt

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give every charge (stored as a `PaymentRequest` row) a generic `subject` (`finance_tournament`, `tournament`, `order`, `manual`, with `competition`, `event` and `team_fee` reserved), index it with a new sparse `subject_index`, backfill the existing rows, compare, and switch the finance-tournament reads from `tournament_id_index` to `subject_index` behind a reversible env switch. Then, in separately shippable phases: compute a person's debt from unpaid charges, stop storing card fields in the order's `payment` block, and expose ONE `Budget` read model over today's `BudgetItem`/`BudgetQuantity` and `FinanceTournament.lines` without moving any data yet.

**Architecture:** The smallest additive design. No new charge table and no rename: `PaymentRequest` stays the stored entity (renaming it buys nothing in this step; "Charge" is the domain name used in new code and docs). Three new attributes are written on every new or relinked row: `subject_type`, `subject_id` and `subject_key` (`"{subject_type}#{subject_id}"`, the GSI hash key; absent for `manual`, so the index is sparse). All charge creation flows through one choke point (`PaymentRequestService.bulk_create`), and the only relink is the finance-tournament link in `PaymentRequestService.update`, so the dual-write is two hooks plus an explicit subject from the two card-fine callers. `tournament_id` keeps being written exactly as today until the old path is removed. Reads move through a small `ChargeSubjectReads` helper (`off` | `shadow` | `on`), the same pattern as `PARTICIPATION_READS`.

**Tech Stack:** Python 3.12, FastAPI, boto3 DynamoDB resource, moto (the `finance_db` fixture), AWS CDK (infra), pytest. API tests run from `api/` with `/Users/juan.arevalo/repos/sportsmanage/api/.venv/bin/python -m pytest tests -q`.

**Spec:** `docs/superpowers/specs/2026-11-23-entity-rearchitecture-design.md`, section 4.4 (Finance) and migration step 4. Pattern: `docs/superpowers/plans/2026-11-24-step1-participation-mirror.md` and `...-step1c-participation-shadow-reads.md`.

## Facts verified in code (develop @ 189cc98, 2026-11-24)

1. **Every charge is created by `PaymentRequestService.bulk_create`** (`api/services/payment_request_service.py:199`). Its callers are:
   - `POST /payment_requests` (`api/api/payments.py:94`, a manual admin charge).
   - `POST /payment_requests/tournament-match-charges` (`api/api/payments.py:441`, card fines, `category="tournament_fine"`, `reference=<match event id>`, `group=<account default workspace>`, NO `tournament_id`).
   - `_create_card_charges` (`api/api/tournaments.py:593`, the automatic card fines when a match goes `finished`, `category="tournament_fine"`, `reference=<match event id>`, and it still writes `group=<organizer tournament id>`, the bug that `backfill_tournament_charge_group.py` fixed for the other path; it has no dedupe by `reference`).
   - `FinanceTournamentService._create_one` (`api/services/finance_tournament_service.py:520`, `tournamentId` set, deterministic `item_id`, `category="Torneos"`).
   - `OrderService._create_payment_request_for_order` (`api/services/order_service.py:342`, `orderId` set, `category="order"`).
   No other code writes `PaymentRequest` rows except two one-off migrations (`backfill_tournament_charge_*`) that update fields in place.
2. **`tournament_id` on a charge means a FINANCE tournament** (`FinanceTournament`, Finanzas > Torneos, id `ftn_<hex>`), never the organizer's `Tournament`. It is set by `bulk_create` from `BulkPutPaymentRequest.tournamentId` and changed only in `update()` (`payment_request_service.py:330-337`: absent/null keeps it, `""` unlinks, an id is validated with `_require_tournament`).
3. **Readers of `tournament_id_index` on PaymentRequest:** only `PaymentRequestsRepo.list_by_tournament` (`api/repositories/payment_requests_repo_ddb.py:72`), with a fallback to the account GSI while the index is missing. It is used by `list_payment_requests(tournament_id=...)` (`GET /payment_requests/club?tournament_id=`), `tournament_charges` (finance tournament summary, delete guard, charge dedupe) and `list_with_tournament(account_id, ids)` (finance tournaments list). `list_with_tournament` without ids uses the account GSI with `attribute_exists(tournament_id)` (no index).
4. **The API response leaks every stored attribute it does not map:** `_map_payment_request` renames a known set and returns the rest as-is, so new snake_case attributes would appear in responses unless popped.
5. **Infra:** `PaymentRequest` is a hand-written `dynamodb.Table` (not `club_table`) with `user_index`, `status_index`, `account_id_index` and the sparse `tournament_id_index` (`tournament_id`, `id`, projection ALL) (`infra/sportsmanage_infra/sportsmanage_infra_stack.py:23-81`). `Expense` has its own sparse `tournament_id_index` (`:322`). The moto fixture `api/tests/finance/conftest.py::TABLES` mirrors the stack and `infra/tests/unit/test_api_fixture_sync.py` enforces it.
6. **Web (`web/src`):** it never sends `tournament_id`/`tournamentId` on payment-request create or update. It reads charges of a finance tournament only through `GET /payment_requests/club?tournament_id=` (`actions/finance-tournaments.js`), and it creates them through `POST /finance-tournaments/{id}/charges`. It reads no `subject` field. It DOES send `tournament_id`/`tournament_line_id` on `POST/PUT /expenses`. On orders it reads `order.payment.payment` (method label, `order/order-details-info.jsx:57`) and `order.paymentRequestId`, and it sends `payment: {payment: <method>}` on checkout (`checkout/checkout-payment.jsx:149`); it never sends `cardType`/`cardNumber`.
7. **Order "payment block":** `Order.payment = {payment, card_type?, card_number?}` (`api/api/schemas/orders.py:66`), stored verbatim by `create_order` (`order_service.py:151`). The order already creates exactly one charge and stores its id in `payment_request_id`. The order's `paid` status and its `payment_*` history events are driven by the charge (`payment_request_service.py:1016-1051`).
8. **Debt:** `deuda_acumulada` is a hand-typed `User.user_metrics` field (`web/src/sections/user/user-quick-edit-form.jsx:30,49,131`; `api/api/schemas/users.py:11`). No code computes debt from charges today.
9. **Budget today, two unrelated models:**
   - Monthly: `BudgetItem` (catalog: `workspace_id`, `category`, `name`, `unit_cost`, `is_active`) and `BudgetQuantity` (`bgq_<item_id>_<YYYY-MM>`: `item_id`, `month`, `quantity`, `workspace_id`) (`api/services/budget_service.py`, `GET/POST/PUT/DELETE /budget-items`, `GET/PUT /budget-quantities?month=`).
   - Per tournament: `FinanceTournament.lines` (`[{id: ftl_*, name, category, amount, per_player, notes?}]`, plus `expected_players` and `price_per_player`) (`api/services/finance_tournament_service.py`).
   - Expenses point at both: `budget_item_id`/`budget_quantity` and `tournament_id`/`tournament_line_id`.
10. **Prod row counts cannot be verified from code.** The spec says 2,466 PaymentRequest rows and "0 rows" for the expense/bank tables. `api/migrations/import_expenses_from_csv.py` exists, so expenses MAY have been imported since. Phase E starts with a read-only count, and no storage reshape is planned in this step.
11. **`Competition` does not exist in code yet** (`git grep -i competition -- api infra` finds nothing; that is step 3). The FinanceTournament → Competition merge therefore cannot be implemented in this step (see Deferred).

## Subject vocabulary (stored strings)

| `subject_type` | `subject_id` | Written by (this step) | Backfill rule for existing rows |
|---|---|---|---|
| `finance_tournament` | `ftn_*` | `bulk_create` / `update` when `tournament_id` is set | row has `tournament_id` |
| `tournament` | organizer `Tournament.id` | both card-fine paths (explicit subject) | `category == "tournament_fine"` and `reference` resolves event → match → tournament of the same account |
| `order` | `Order.id` | `bulk_create` when `order_id` is set | row has `order_id` |
| `manual` | (none, not indexed) | everything else | everything else |
| `competition`, `event`, `team_fee` | reserved, no writer | none in this step | none |

**Precedence** (one subject per charge): `tournament_id` wins (so the finance-tournament reads stay identical after the switch), then an explicit subject from the caller, then `order_id`, then `manual`. A charge that is both an order charge and linked to a finance tournament (possible only through the API, never from the web) is indexed under the tournament and stays reachable from the order through `Order.payment_request_id` and its own `order_id`.

**Why `finance_tournament` and not `competition`:** the spec merges FinanceTournament into Competition, but Competition does not exist yet (Fact 11). Writing `competition#ftn_x` now would be a lie that the merge would have to undo. The merge re-points `finance_tournament#*` to `competition#*` with the same backfill/reconcile scripts (Deferred, D1).

## Global Constraints

- **Additive only.** One new GSI, three new attributes on PaymentRequest rows, new pure modules, new scripts. No table, attribute or API response changes until the read switch, and the read switch changes no response (the same rows, from another index). `tournament_id` and `tournament_id_index` keep being written and kept until Phase F.
- **The web keeps working unchanged** in every phase. New stored attributes are popped in `_map_payment_request` so no response gains keys. No request schema gains a field.
- **Each phase ships and can stop.** Order: Release 1 is infra only (the index). Release 2 is the API dual-write plus the scripts. Release 3 is the backfill and reconcile (ops, no code). Release 4 is the shadow reads, then the switch. Phases D (debt), E (budget read model) and the Order cleanup (C) are independent of each other and can ship after Release 2.
- **Infra:** one new index per table per update. The `subject_index` ships alone in its own infra release. Removing `tournament_id_index` is a later, separate infra release (Phase F), never the same deploy that adds anything.
- **Kill switches by env var, no code deploy:**
  - `CHARGE_SUBJECT_WRITES=off` stops writing the subject attributes (bulk_create and update behave exactly as before). Unset or any other value means on. After turning it back on, run `reconcile_charge_subject.py --repair`.
  - `CHARGE_SUBJECT_READS` = `off` | `shadow` | `on`, case-insensitive. In Release 4 an unset or unknown value means `shadow`. `off` reads `tournament_id_index` only.
  - When changing either one by hand, do NOT run `aws lambda update-function-configuration --environment Variables={...}` with only that variable. It replaces the whole map. Use the console, or read, merge and write back all the variables.
- **Tenant isolation:** every subject query filters `account_id` server-side AND re-checks it per row. The backfill resolves a card fine's tournament only if that tournament's `account_id` equals the charge's.
- **Backfill is create-only:** it writes the subject only where `attribute_not_exists(subject_type)`, so it never overwrites a dual-written value. The repair is the only path that overwrites a stored subject, and it writes ONLY the three subject attributes.
- **Prod access:** the backfill and reconcile read prod `PaymentRequest`, `TournamentMatchEvent`, `TournamentMatch` and `Tournament`, and write only the three subject attributes on `PaymentRequest`. Confirm PITR `ENABLED` on `PaymentRequest` first. Dry run first. Compare counts. Never modify any other attribute and never delete. (Owner authorization for step-4 prod writes must be confirmed at rollout time. Step 1's authorization covered the Participation table only.)
- **Commit rules:** repo-local git identity is the `juandavid9611` noreply address (do not change it). Every commit message ends with a blank line and a `Co-Authored-By:` line naming the model that wrote it. PR descriptions end with `🤖 Generated with [Claude Code](https://claude.com/claude-code)`. Code and comments are in English; Daniel-facing text is in Spanish.

## Review Focus

1. With `CHARGE_SUBJECT_WRITES=off`, `bulk_create` and `update` store exactly what they stored before (Task 2.3).
2. No API response gains a key: `subject_type`, `subject_id` and `subject_key` are popped (Task 2.3).
3. Relinking a charge to another finance tournament, or unlinking it, moves `subject_key` in the SAME transaction as `tournament_id`. A stored explicit subject (card fine) survives an unlink. The documented limit is that link-then-unlink of a fine leaves it `manual`, and the reconcile then reports it (Tasks 2.1, 2.3).
4. A field is never both SET and REMOVEd in one update expression (Task 2.1, `subject_update`).
5. The backfill never overwrites a stored subject, and it never resolves a fine to another account's tournament (Tasks 2.5, 2.6).
6. A fine whose match event was deleted is reported as "unverifiable", not as drift (Task 2.5).
7. In `shadow` the served rows are always the `tournament_id_index` rows. A single mismatch does not alert, and two consecutive ones do (Task 4.1).
8. The `on` path never fails a request: any error falls back to the legacy query and alerts (Task 4.1).
9. Debt counts only open states (`pending`, `overdue`, `partial`, `approval_pending`) and subtracts `paid_amount` (Task D.1).

## File Structure

| File | Phase | Responsibility |
|---|---|---|
| `infra/sportsmanage_infra/sportsmanage_infra_stack.py` (modify) | 1 | `subject_index` on PaymentRequest |
| `api/tests/finance/conftest.py` (modify) | 1 | fixture entry for `subject_index` |
| `api/core/charge_subject.py` (create) | 2 | pure: vocabulary, attrs, derive, update diff, backfill plan, drift compare, env switch |
| `api/repositories/payment_requests_repo_ddb.py` (modify) | 2, 4 | `list_by_subject`; `list_by_tournament` through the reads helper |
| `api/services/payment_request_service.py` (modify) | 2 | dual-write in `bulk_create` and `update`; pop subject fields |
| `api/api/payments.py`, `api/api/tournaments.py` (modify) | 2 | card fines pass `subject=("tournament", id)` |
| `api/migrations/backfill_charge_subject.py`, `api/migrations/reconcile_charge_subject.py` (create) | 2 | dry-run-by-default backfill; report/`--repair` reconcile |
| `api/services/charge_subject_reads.py` (create) | 4 | modes, shadow compare, fallback, alerts |
| `api/di.py` (modify) | 4 | `get_charge_subject_reads()` singleton into `PaymentRequestsRepo` |
| `api/core/finance_debt.py` (create), `api/services/payment_request_service.py` (modify) | D | computed debt |
| `api/services/order_service.py` (modify) | C | stop storing card fields |
| `api/core/budget_model.py` (create), `api/services/budget_read_service.py` (create), `api/api/budgets_unified.py` (create), `api/app.py`, `api/tests/test_product_routes.py` (modify) | E | unified Budget read model |
| `ARCHITECTURE.md` (modify) | 2, 4 | a "Charge subject (step 4)" subsection |
| tests listed per task | all | |

---

## Release 1 (infra only): the `subject_index`

### Task 1.1: Add the sparse `subject_index` to PaymentRequest

**Files:**
- Modify: `infra/sportsmanage_infra/sportsmanage_infra_stack.py`
- Modify: `api/tests/finance/conftest.py`
- Test: `infra/tests/unit/test_api_fixture_sync.py` (existing; must pass)

**Interfaces:** Produces the GSI `subject_index` (hash `subject_key` S, range `id` S, projection ALL) on `PaymentRequest`. No env var is needed, because the repo uses the index name `subject_index`, overridable with `PAYMENT_REQUEST_SUBJECT_GSI` like the others.

- [ ] **Step 1: Stack.** Right after the `tournament_id_index` block (ends at the `projection_type=dynamodb.ProjectionType.ALL,\n        )` that closes it, before `user_table = ...`), add:

```python
        # Sparse: the generic subject of a charge, "{subject_type}#{subject_id}" (finance_tournament, tournament,
        # order; manual charges carry no key). Step 4 supersedes tournament_id_index with it (one GSI per update).
        payment_request_table.add_global_secondary_index(
            index_name="subject_index",
            partition_key=dynamodb.Attribute(
                name="subject_key",
                type=dynamodb.AttributeType.STRING
            ),
            sort_key=dynamodb.Attribute(
                name="id",
                type=dynamodb.AttributeType.STRING
            ),
            projection_type=dynamodb.ProjectionType.ALL,
        )
```

- [ ] **Step 2: Fixture.** In `api/tests/finance/conftest.py`, in `TABLES["PaymentRequest"]`, after the `tournament_id_index` tuple add `("subject_index", "subject_key", "id", S),`.

- [ ] **Step 3: Verify.** From the repo root: `infra/.venv/bin/python -m pytest infra/tests/unit/test_api_fixture_sync.py -q` (create the venv with `make infra-venv` if missing), then `make infra-synth`, then `make synth-diff BASE=<checkout of origin/develop>` (for example `git worktree add --detach .claude/worktrees/base origin/develop`, removed afterwards). Expected: the sync test passes and the diff shows exactly one added GSI `subject_index` on `PaymentRequest`, no removals, no replacements, "Result: OK". Then run the whole API suite from `api/`; it must stay green.

- [ ] **Step 4: Commit**

```bash
git add infra/sportsmanage_infra/sportsmanage_infra_stack.py api/tests/finance/conftest.py
git commit -m "feat(infra): sparse subject_index on PaymentRequest (step 4, supersedes tournament_id_index)"
```

**Release 1 rollout:** open the PR to `develop` (infra-ci synth diff: one added GSI), merge, and watch Deploy Infra on dev: stack `UPDATE_COMPLETE`, `subject_index` `ACTIVE` (`aws dynamodb describe-table --table-name <dev PaymentRequest> --query 'Table.GlobalSecondaryIndexes[].{n:IndexName,s:IndexStatus}'`). Release `develop` → `main` on its own (nothing else in that release), and check the same thing on prod. The index is empty until Release 2 writes keys, so nothing reads it yet.

---

## Release 2 (API): dual-write, subject query, scripts

### Task 2.1: Pure core `api/core/charge_subject.py`

**Files:** Create `api/core/charge_subject.py`; Test `api/tests/test_charge_subject_core.py`

**Interfaces (produced):** `SUBJECT_TYPES`, `SUBJECT_FIELDS`, `subject_key(t, i)`, `subject_attrs(t, i=None) -> dict`, `derive_subject(item, explicit=None) -> tuple[str, str | None]`, `stored_subject(row) -> tuple[str | None, str | None]`, `subject_update(raw, new_tournament_id) -> tuple[dict, list[str]]`, `expected_subject(row, resolve_fine) -> tuple[str, str | None] | None` (None = unverifiable), `plan_subject_backfill(rows, resolve_fine) -> dict`, `compare_subjects(rows, resolve_fine) -> dict`, `same_environment(*names) -> bool`, `subject_writes_enabled() -> bool`. `resolve_fine(row) -> str | None` returns the organizer tournament id of a card fine (or None).

- [ ] **Step 1: Write the failing tests**

```python
# api/tests/test_charge_subject_core.py
import pytest

from core.charge_subject import (
    SUBJECT_FIELDS, compare_subjects, derive_subject, expected_subject, plan_subject_backfill, same_environment,
    stored_subject, subject_attrs, subject_key, subject_update, subject_writes_enabled,
)


def no_fines(row):
    return None


def test_key_and_attrs():
    assert subject_key("order", "o1") == "order#o1"
    assert subject_key("manual", None) is None
    assert subject_attrs("order", "o1") == {"subject_type": "order", "subject_id": "o1", "subject_key": "order#o1"}
    assert subject_attrs("manual") == {"subject_type": "manual"}
    assert SUBJECT_FIELDS == ("subject_type", "subject_id", "subject_key")


def test_attrs_reject_unknown_types_and_missing_ids():
    with pytest.raises(ValueError):
        subject_attrs("tour", "t1")
    with pytest.raises(ValueError):
        subject_attrs("order", "")
    with pytest.raises(ValueError):
        subject_attrs("manual", "x")


def test_derive_precedence_tournament_then_explicit_then_order_then_manual():
    assert derive_subject({"tournament_id": "ftn_1", "order_id": "o1"}) == ("finance_tournament", "ftn_1")
    assert derive_subject({"tournament_id": "ftn_1"}, ("tournament", "t9")) == ("finance_tournament", "ftn_1")
    assert derive_subject({"order_id": "o1"}, ("tournament", "t9")) == ("tournament", "t9")
    assert derive_subject({"order_id": "o1"}) == ("order", "o1")
    assert derive_subject({}) == ("manual", None)


def test_derive_ignores_an_explicit_subject_without_id():
    assert derive_subject({}, ("tournament", "")) == ("manual", None)
    assert derive_subject({}, None) == ("manual", None)


def test_stored_subject():
    assert stored_subject({"subject_type": "order", "subject_id": "o1"}) == ("order", "o1")
    assert stored_subject({}) == (None, None)


def test_update_link_and_relink_and_unlink():
    raw = {"id": "pr1", "subject_type": "manual"}
    assert subject_update(raw, "ftn_1") == (subject_attrs("finance_tournament", "ftn_1"), [])
    linked = {"id": "pr1", "tournament_id": "ftn_1", **subject_attrs("finance_tournament", "ftn_1")}
    assert subject_update(linked, "ftn_2") == (subject_attrs("finance_tournament", "ftn_2"), [])
    assert subject_update(linked, None) == ({"subject_type": "manual"}, ["subject_id", "subject_key"])


def test_unlinking_an_order_charge_falls_back_to_the_order():
    raw = {"id": "pr1", "order_id": "o1", "tournament_id": "ftn_1", **subject_attrs("finance_tournament", "ftn_1")}
    assert subject_update(raw, None) == (subject_attrs("order", "o1"), [])


def test_an_explicit_subject_survives_an_unlink_while_it_is_still_stored():
    # A card fine (subject tournament#t9) that somehow carries a tournament_id: unlinking keeps tournament#t9.
    fine = {"id": "pr1", "category": "tournament_fine", "tournament_id": "ftn_1", **subject_attrs("tournament", "t9")}
    assert subject_update(fine, None) == (subject_attrs("tournament", "t9"), [])


def test_linking_a_fine_to_a_finance_tournament_replaces_its_subject_known_limit():
    # Known limit (documented): one subject per charge, the finance link wins; after link + unlink the fine is
    # manual (its tournament is still derivable from `reference`, and the reconcile reports it as different).
    fine = {"id": "pr1", "category": "tournament_fine", "reference": "ev1", **subject_attrs("tournament", "t9")}
    assert subject_update(fine, "ftn_1") == (subject_attrs("finance_tournament", "ftn_1"), [])
    relinked = {**fine, "tournament_id": "ftn_1", **subject_attrs("finance_tournament", "ftn_1")}
    assert subject_update(relinked, None) == ({"subject_type": "manual"}, ["subject_id", "subject_key"])


def test_update_never_sets_and_removes_the_same_field():
    raw = {"id": "pr1", **subject_attrs("order", "o1"), "order_id": "o1"}
    sets, removes = subject_update(raw, None)
    assert not set(sets) & set(removes)


def test_expected_subject_rules():
    fine = {"id": "f1", "category": "tournament_fine", "reference": "ev1"}
    assert expected_subject({"id": "a", "tournament_id": "ftn_1"}, no_fines) == ("finance_tournament", "ftn_1")
    assert expected_subject(fine, lambda row: "t9") == ("tournament", "t9")
    assert expected_subject({"id": "o", "order_id": "o1"}, no_fines) == ("order", "o1")
    assert expected_subject({"id": "m"}, no_fines) == ("manual", None)
    # a fine whose event cannot be resolved (deleted, or hand-typed without reference) is unverifiable
    assert expected_subject(fine, no_fines) is None
    assert expected_subject({"id": "f2", "category": "tournament_fine"}, no_fines) == ("manual", None)


def test_plan_backfill_skips_rows_that_already_have_a_subject():
    rows = [
        {"id": "a", "account_id": "acc1", "tournament_id": "ftn_1"},
        {"id": "b", "account_id": "acc1", "order_id": "o1", "subject_type": "order", "subject_id": "o1"},
        {"id": "c", "account_id": "acc1"},
        {"id": "f", "account_id": "acc1", "category": "tournament_fine", "reference": "ev_gone"},
    ]
    plan = plan_subject_backfill(rows, no_fines)
    assert plan["updates"] == [("a", subject_attrs("finance_tournament", "ftn_1")),
                               ("c", subject_attrs("manual")),
                               ("f", subject_attrs("manual"))]
    assert plan["already"] == 1
    assert plan["unresolved_fines"] == ["f"]
    assert plan["counts"] == {"finance_tournament": 1, "manual": 2}


def test_compare_reports_missing_different_and_unverifiable():
    rows = [
        {"id": "a", "tournament_id": "ftn_1", **subject_attrs("finance_tournament", "ftn_1")},  # ok
        {"id": "b", "tournament_id": "ftn_2", **subject_attrs("finance_tournament", "ftn_1")},  # different
        {"id": "c"},  # missing
        {"id": "f", "category": "tournament_fine", "reference": "ev_gone", **subject_attrs("tournament", "t9")},
    ]
    drift = compare_subjects(rows, no_fines)
    assert drift["missing"] == ["c"]
    assert drift["different"] == [("b", ("finance_tournament", "ftn_2"), ("finance_tournament", "ftn_1"))]
    assert drift["unverifiable"] == ["f"]


def test_compare_flags_a_stale_key():
    row = {"id": "a", "order_id": "o1", "subject_type": "order", "subject_id": "o1", "subject_key": "order#old"}
    assert compare_subjects([row], no_fines)["different"] == [("a", ("order", "o1"), ("order", "o1"))]


def test_same_environment():
    assert same_environment("jmanage-dev-PaymentRequest", "jmanage-dev-Tournament")
    assert same_environment("jmanage-prod-A", "jmanage-prod-B")
    assert not same_environment("jmanage-dev-A", "jmanage-prod-B")


def test_writes_switch(monkeypatch):
    monkeypatch.delenv("CHARGE_SUBJECT_WRITES", raising=False)
    assert subject_writes_enabled()
    monkeypatch.setenv("CHARGE_SUBJECT_WRITES", " OFF ")
    assert not subject_writes_enabled()
    monkeypatch.setenv("CHARGE_SUBJECT_WRITES", "anything")
    assert subject_writes_enabled()
```

- [ ] **Step 2: Run to verify it fails.** `/Users/juan.arevalo/repos/sportsmanage/api/.venv/bin/python -m pytest tests/test_charge_subject_core.py -q` → `ModuleNotFoundError: No module named 'core.charge_subject'`.

- [ ] **Step 3: Implement**

```python
# api/core/charge_subject.py
"""The generic subject of a charge (a PaymentRequest row): what the money is for.

Step 4 of the re-architecture replaces the finance-only `tournament_id` link with a subject, indexed by the sparse
`subject_index` on `subject_key` = "{subject_type}#{subject_id}". Manual charges carry no key (not indexed).
Precedence (one subject per charge): finance tournament link, then the caller's explicit subject, then the order,
then manual. Pure functions only.
"""
import os
from typing import Any, Callable, Iterable

SUBJECT_TYPES = ("finance_tournament", "tournament", "order", "manual", "competition", "event", "team_fee")
SUBJECT_FIELDS = ("subject_type", "subject_id", "subject_key")
FINE_CATEGORY = "tournament_fine"

Subject = tuple[str, "str | None"]


def subject_writes_enabled() -> bool:
    """Kill switch: CHARGE_SUBJECT_WRITES=off stops writing the subject attributes (unset/other = on)."""
    return os.environ.get("CHARGE_SUBJECT_WRITES", "").strip().lower() != "off"


def subject_key(subject_type: str, subject_id: str | None) -> str | None:
    return f"{subject_type}#{subject_id}" if subject_id else None


def subject_attrs(subject_type: str, subject_id: str | None = None) -> dict[str, Any]:
    """The stored attributes of a subject. `manual` has no id and no key; every other type needs an id."""
    if subject_type not in SUBJECT_TYPES:
        raise ValueError(f"unknown subject_type {subject_type!r}")
    if subject_type == "manual":
        if subject_id:
            raise ValueError("a manual subject has no id")
        return {"subject_type": "manual"}
    if not subject_id:
        raise ValueError(f"subject_type {subject_type!r} needs a subject_id")
    return {"subject_type": subject_type, "subject_id": subject_id, "subject_key": subject_key(subject_type, subject_id)}


def derive_subject(item: dict[str, Any], explicit: Subject | None = None) -> Subject:
    """The subject of a charge from its stored fields and the caller's explicit subject (ignored without an id)."""
    if item.get("tournament_id"):
        return "finance_tournament", item["tournament_id"]
    if explicit and explicit[1]:
        return explicit[0], explicit[1]
    if item.get("order_id"):
        return "order", item["order_id"]
    return "manual", None


def stored_subject(row: dict[str, Any]) -> tuple[str | None, str | None]:
    return row.get("subject_type"), row.get("subject_id")


def _explicit_of(row: dict[str, Any]) -> Subject | None:
    """A stored subject that only the caller could know (not derivable from tournament_id / order_id)."""
    stype, sid = stored_subject(row)
    return (stype, sid) if stype not in (None, "finance_tournament", "order", "manual") and sid else None


def subject_update(raw: dict[str, Any], new_tournament_id: str | None) -> tuple[dict[str, Any], list[str]]:
    """`(sets, removes)` for the subject when the finance tournament link of `raw` becomes `new_tournament_id`
    (None = unlinked). A field is never in both."""
    after = {k: v for k, v in raw.items() if k != "tournament_id"}
    if new_tournament_id:
        after["tournament_id"] = new_tournament_id
    sets = subject_attrs(*derive_subject(after, _explicit_of(raw)))
    removes = [f for f in SUBJECT_FIELDS if f not in sets and f in raw]
    return sets, removes


def expected_subject(row: dict[str, Any], resolve_fine: Callable[[dict[str, Any]], str | None]) -> Subject | None:
    """What the subject of an existing row should be. None = a card fine whose tournament cannot be resolved any
    more (event or match deleted): unverifiable, never reported as drift."""
    if row.get("tournament_id"):
        return "finance_tournament", row["tournament_id"]
    if row.get("category") == FINE_CATEGORY and row.get("reference"):
        tournament_id = resolve_fine(row)
        return ("tournament", tournament_id) if tournament_id else None
    if row.get("order_id"):
        return "order", row["order_id"]
    return "manual", None


def plan_subject_backfill(rows: Iterable[dict[str, Any]], resolve_fine) -> dict[str, Any]:
    """Create-only plan: `updates` [(id, attrs)] for rows without `subject_type`; unresolved fines become manual
    (listed in `unresolved_fines`, so the reconcile treats a later explicit value as unverifiable, not drift)."""
    updates: list[tuple[str, dict[str, Any]]] = []
    counts: dict[str, int] = {}
    unresolved: list[str] = []
    already = 0
    for row in rows:
        if row.get("subject_type"):
            already += 1
            continue
        subject = expected_subject(row, resolve_fine)
        if subject is None:
            unresolved.append(row["id"])
            subject = ("manual", None)
        updates.append((row["id"], subject_attrs(*subject)))
        counts[subject[0]] = counts.get(subject[0], 0) + 1
    return {"updates": updates, "counts": counts, "unresolved_fines": unresolved, "already": already}


def compare_subjects(rows: Iterable[dict[str, Any]], resolve_fine) -> dict[str, list]:
    """Drift between the subject each row should have and the stored one (including a stale `subject_key`)."""
    missing, different, unverifiable = [], [], []
    for row in rows:
        if not row.get("subject_type"):
            missing.append(row["id"])
            continue
        expected = expected_subject(row, resolve_fine)
        if expected is None:
            unverifiable.append(row["id"])
            continue
        stored = stored_subject(row)
        if stored != expected or row.get("subject_key") != subject_key(*expected):
            different.append((row["id"], expected, stored))
    return {"missing": sorted(missing), "different": sorted(different), "unverifiable": sorted(unverifiable)}


def same_environment(*table_names: str | None) -> bool:
    """All tables belong to the same stack: all dev (`-dev-` in the name) or none."""
    return len({"-dev-" in (name or "") for name in table_names}) <= 1
```

- [ ] **Step 4: Run to verify it passes.** Same command → PASS.
- [ ] **Step 5: Commit** `git add api/core/charge_subject.py api/tests/test_charge_subject_core.py && git commit -m "feat(api): pure charge subject core (vocabulary, derive, relink diff, backfill plan, drift)"`

### Task 2.2: `PaymentRequestsRepo.list_by_subject`

**Files:** Modify `api/repositories/payment_requests_repo_ddb.py`; Test `api/tests/finance/test_payment_request_subject_index.py`

- [ ] **Step 1: Failing test**

```python
# api/tests/finance/test_payment_request_subject_index.py
"""list_by_subject reads the sparse subject_index and keeps the tenant check on every row."""
import pytest

from core.charge_subject import subject_attrs
from repositories.ddb_session import payment_request_table
from repositories.payment_requests_repo_ddb import PaymentRequestsRepo
from tests.finance.installments_support import ACC, put_pr


def _subject(item_id, stype, sid, **kw):
    item = put_pr(item_id, **kw)
    item.update(subject_attrs(stype, sid))
    payment_request_table().put_item(Item=item)


@pytest.fixture
def repo(finance_db):
    put_pr("plain")
    _subject("a1", "finance_tournament", "ftn_a")
    _subject("a2", "finance_tournament", "ftn_a", status="paid")
    _subject("o1", "order", "ftn_a")  # same id, other type: a different key
    _subject("x1", "finance_tournament", "ftn_a", account="acc2")
    return PaymentRequestsRepo()


def _ids(rows):
    return sorted(r["id"] for r in rows)


def test_list_by_subject_returns_only_that_subject_of_that_account(repo):
    assert _ids(repo.list_by_subject(ACC, "finance_tournament", "ftn_a")) == ["a1", "a2"]
    assert _ids(repo.list_by_subject(ACC, "order", "ftn_a")) == ["o1"]
    assert _ids(repo.list_by_subject("acc2", "finance_tournament", "ftn_a")) == ["x1"]
    assert repo.list_by_subject("acc3", "finance_tournament", "ftn_a") == []


def test_list_by_subject_queries_the_subject_index(repo, monkeypatch):
    seen = []
    real = repo._table.query
    monkeypatch.setattr(repo._table, "query", lambda **kw: seen.append(kw["IndexName"]) or real(**kw))
    repo.list_by_subject(ACC, "finance_tournament", "ftn_a")
    assert seen == ["subject_index"]


def test_manual_has_no_key_and_is_rejected(repo):
    with pytest.raises(ValueError):
        repo.list_by_subject(ACC, "manual", None)
```

- [ ] **Step 2: Run, expect FAIL** (`AttributeError: ... 'list_by_subject'`).
- [ ] **Step 3: Implement.** In `__init__` add `self._subject_gsi = os.getenv("PAYMENT_REQUEST_SUBJECT_GSI", "subject_index")`. Add the import `from core.charge_subject import subject_key`. After `list_with_tournament` add:

```python
    def list_by_subject(self, account_id: str, subject_type: str, subject_id: str) -> list[dict[str, Any]]:
        """Charges of one subject, from the sparse `subject_index` (tenant filtered server-side and re-checked).
        Raises ClientError while the index does not exist; callers that must not fail go through ChargeSubjectReads."""
        key = subject_key(subject_type, subject_id)
        if key is None:
            raise ValueError("a subject without id (manual) is not indexed")
        items = query_all(
            self._table,
            IndexName=self._subject_gsi,
            KeyConditionExpression=Key("subject_key").eq(key),
            FilterExpression=Attr("account_id").eq(account_id),
        )
        return [i for i in items if i.get("account_id") == account_id]
```

- [ ] **Step 4: Run, expect PASS.** Then run `tests/finance/test_payment_request_tournament_index.py` (it must still pass).
- [ ] **Step 5: Commit** `git commit -am "feat(api): PaymentRequestsRepo.list_by_subject on the sparse subject_index"` (add the new test file first).

### Task 2.3: Dual-write in `PaymentRequestService` (create, relink, response unchanged)

**Files:** Modify `api/services/payment_request_service.py`; Test `api/tests/finance/test_charge_subject_writes.py`

**Interfaces:** `bulk_create(bulk_item, account_id, *, item_id=None, subject: tuple[str, str] | None = None)`; the stored row gains `SUBJECT_FIELDS` (when writes are enabled); `_map_payment_request` pops them.

- [ ] **Step 1: Failing tests**

```python
# api/tests/finance/test_charge_subject_writes.py
"""Every new charge carries its subject; relinking moves it; responses do not change; the kill switch works."""
from decimal import Decimal

import pytest

from api.schemas.payments import BulkPutPaymentRequest
from core.charge_subject import SUBJECT_FIELDS
from repositories.finance_tournament_repo_ddb import FinanceTournamentRepo
from tests.finance.finance_tournament_support import put_tournament
from tests.finance.installments_support import ACC, PAYEE, WS, get_pr, make_service, put_pr


def bulk(**overrides):
    base = dict(createDate="2026-11-24", dueDate="2026-12-24", concept="Mensualidad", description="d",
                category="monthly", group=WS, userPrice=Decimal("1000"),
                paymentRequestTo=[{"id": PAYEE, "name": "Jugador", "email": "j@example.com"}])
    base.update(overrides)
    return BulkPutPaymentRequest(**base)


@pytest.fixture
def svc(finance_db, monkeypatch):
    monkeypatch.delenv("CHARGE_SUBJECT_WRITES", raising=False)
    service = make_service()
    service.tournaments = FinanceTournamentRepo()
    put_tournament("ftn_a")
    put_tournament("ftn_b")
    return service


def created(svc, **kw):
    subject = kw.pop("subject", None)
    out = svc.bulk_create(bulk(**kw), ACC, subject=subject)
    return out[0], get_pr(out[0]["id"])


def test_manual_charge(svc):
    out, row = created(svc)
    assert row["subject_type"] == "manual" and "subject_key" not in row
    assert not set(SUBJECT_FIELDS) & set(out)  # the response is unchanged


def test_finance_tournament_charge(svc):
    _, row = created(svc, tournamentId="ftn_a")
    assert (row["subject_type"], row["subject_id"], row["subject_key"]) == (
        "finance_tournament", "ftn_a", "finance_tournament#ftn_a")
    assert row["tournament_id"] == "ftn_a"  # still written


def test_order_charge(svc):
    _, row = created(svc, orderId="o1", category="order")
    assert row["subject_key"] == "order#o1" and row["order_id"] == "o1"


def test_explicit_subject_for_card_fines(svc):
    _, row = created(svc, category="tournament_fine", reference="ev1", subject=("tournament", "t9"))
    assert row["subject_key"] == "tournament#t9"


def test_deterministic_item_id_path_also_writes_the_subject(svc):
    out = svc.bulk_create(bulk(tournamentId="ftn_a"), ACC, item_id="fixed1")
    assert get_pr("fixed1")["subject_key"] == "finance_tournament#ftn_a" and out


def test_get_and_list_do_not_expose_subject_fields(svc):
    out, _ = created(svc, tournamentId="ftn_a")
    assert not set(SUBJECT_FIELDS) & set(svc.get(out["id"], ACC))
    for row in svc.list_payment_requests(ACC):
        assert not set(SUBJECT_FIELDS) & set(row)


def test_relink_unlink_and_keep(svc):
    out, _ = created(svc, tournamentId="ftn_a")
    pid = out["id"]
    svc.update(pid, ACC, bulk(tournamentId="ftn_b"), updated_by="admin")
    assert get_pr(pid)["subject_key"] == "finance_tournament#ftn_b"
    svc.update(pid, ACC, bulk(concept="Otro"), updated_by="admin")  # tournamentId absent: keep
    assert get_pr(pid)["subject_key"] == "finance_tournament#ftn_b"
    svc.update(pid, ACC, bulk(tournamentId=""), updated_by="admin")  # unlink
    row = get_pr(pid)
    assert row["subject_type"] == "manual" and "subject_key" not in row and "tournament_id" not in row


def test_update_of_a_row_without_subject_and_without_link_change_writes_nothing_new(svc):
    put_pr("legacy")
    svc.update("legacy", ACC, bulk(concept="Otro"), updated_by="admin")
    assert "subject_type" not in get_pr("legacy")  # the backfill owns old rows


def test_kill_switch(svc, monkeypatch):
    monkeypatch.setenv("CHARGE_SUBJECT_WRITES", "off")
    out, row = created(svc, tournamentId="ftn_a")
    assert not set(SUBJECT_FIELDS) & set(row)
    svc.update(out["id"], ACC, bulk(tournamentId="ftn_b"), updated_by="admin")
    assert not set(SUBJECT_FIELDS) & set(get_pr(out["id"]))
```

(If `update()` needs fields that `bulk()` lacks for an unchanged edit, read `tests/finance/test_finance_tournaments.py` for how existing tests drive `update` and adapt `bulk()` only; do not change `update()` semantics.)

- [ ] **Step 2: Run, expect FAIL** (`TypeError: bulk_create() got an unexpected keyword argument 'subject'`).
- [ ] **Step 3: Implement.**
  - Imports: `from core.charge_subject import SUBJECT_FIELDS, derive_subject, subject_attrs, subject_update, subject_writes_enabled`.
  - `bulk_create` signature: add `subject: tuple[str, str] | None = None` after `item_id`. Docstring line: "`subject`: the caller's explicit subject (card fines: `("tournament", id)`); see core/charge_subject.py for precedence."
  - In the per-user loop, right after `if tournament_id: new_payment_request["tournament_id"] = tournament_id`, add:

```python
            if subject_writes_enabled():
                new_payment_request.update(subject_attrs(*derive_subject(new_payment_request, subject)))
```

  - In `update()`, replace the whole `if item.tournamentId is not None:` block (lines 330-337) with:

```python
        if item.tournamentId is not None:  # finance tournament link: absent/null = keep, "" = unlink
            wanted = item.tournamentId.strip() or None
            if wanted != raw.get("tournament_id"):
                if wanted is None:
                    remove.append("tournament_id")
                else:
                    self._require_tournament(wanted, account_id)
                    updates["tournament_id"] = wanted
                if subject_writes_enabled():  # the subject moves in the same transaction as the link
                    subject_sets, subject_removes = subject_update(raw, wanted)
                    updates.update(subject_sets)
                    remove.extend(subject_removes)
```

  (Behavior check: the old code also did nothing when `""` was sent and the row had no link, and when the same id was re-sent. Both cases are `wanted == raw.get("tournament_id")` here.)
  - In `_map_payment_request`, after `item.pop("status_before_review", None)` add `for field in SUBJECT_FIELDS: item.pop(field, None)  # step 4: stored, not on the wire yet`.
- [ ] **Step 4: Run** the new test, then the whole finance suite: `/Users/juan.arevalo/repos/sportsmanage/api/.venv/bin/python -m pytest tests/finance -q`. Fix only tests that assert an exact stored row (add the subject fields to their expectation); never change behavior to satisfy them.
- [ ] **Step 5: Commit** `git commit -m "feat(api): dual-write the charge subject on create and relink (CHARGE_SUBJECT_WRITES kill switch)"`.

### Task 2.4: Card fines pass their subject

**Files:** Modify `api/api/payments.py` (line 441) and `api/api/tournaments.py` (line 669); Test `api/tests/test_card_fine_subject.py`

- [ ] **Step 1: Failing test** (unit, fakes only; it calls `_create_card_charges` directly):

```python
# api/tests/test_card_fine_subject.py
from api.tournaments import _create_card_charges


class Rec:
    def __init__(self):
        self.calls = []

    def bulk_create(self, bulk_item, account_id, **kw):
        self.calls.append((bulk_item, account_id, kw))
        return [{"id": "x"}]


class Events:
    def list_events(self, match_id):
        return [{"id": "ev1", "type": "yellow_card", "team_id": "tm1"}]


class Teams:
    def get_team(self, team_id):
        return {"id": team_id, "name": "Rojos", "contact_email": "c@example.com"}


def test_auto_card_fines_carry_the_tournament_subject():
    pr = Rec()
    tournament = {"id": "t9", "name": "Copa", "rules": {"yellow_card_fee": 5000}}
    _create_card_charges({"id": "m1", "date": "2026-11-24"}, tournament, Events(), Teams(), pr, "acc1")
    assert [kw["subject"] for _, _, kw in pr.calls] == [("tournament", "t9")]
```

- [ ] **Step 2: Run, expect FAIL** (`KeyError: 'subject'`).
- [ ] **Step 3: Implement.** `api/api/tournaments.py:669`: `pr_svc.bulk_create(bulk_item, account_id, subject=("tournament", tournament_id))`. `api/api/payments.py:441`: `pr_svc.bulk_create(bulk_item, account_id, subject=("tournament", body.tournamentId))`. Change nothing else in those functions (the `group=tournament_id` bug in `_create_card_charges` is out of scope; see Deferred D6).
- [ ] **Step 4:** Run the new test and the whole suite.
- [ ] **Step 5: Commit** `git commit -m "feat(api): card fines record the organizer tournament as their subject"`.

### Task 2.5: Fine resolver (pure, injectable lookups)

**Files:** Modify `api/core/charge_subject.py`; Test: append to `api/tests/test_charge_subject_core.py`

- [ ] **Step 1: Failing test** (append):

```python
from core.charge_subject import make_fine_resolver  # noqa: E402


def test_fine_resolver_follows_event_match_tournament_and_checks_the_account():
    events = {"ev1": {"id": "ev1", "match_id": "m1"}, "ev2": {"id": "ev2", "match_id": "m_gone"}}
    matches = {"m1": {"id": "m1", "tournament_id": "t9"}}
    tournaments = {"t9": {"id": "t9", "account_id": "acc1"}}
    calls = []
    resolve = make_fine_resolver(lambda i: calls.append(i) or events.get(i), matches.get, tournaments.get)
    assert resolve({"account_id": "acc1", "reference": "ev1"}) == "t9"
    assert resolve({"account_id": "acc2", "reference": "ev1"}) is None  # another club's tournament
    assert resolve({"account_id": "acc1", "reference": "ev2"}) is None
    assert resolve({"account_id": "acc1", "reference": "nope"}) is None
    assert resolve({"account_id": "acc1"}) is None
    resolve({"account_id": "acc1", "reference": "ev1"})
    assert calls.count("ev1") == 1  # cached
```

- [ ] **Step 2: Run, expect FAIL** (ImportError).
- [ ] **Step 3: Implement** (append to `core/charge_subject.py`):

```python
def make_fine_resolver(get_event, get_match, get_tournament) -> Callable[[dict[str, Any]], str | None]:
    """`resolve(row) -> tournament id | None` for a card fine: reference (match event id) -> match -> tournament,
    accepted only when the tournament belongs to the charge's account. Lookups are cached (scripts resolve many)."""
    cache: dict[str, str | None] = {}

    def tournament_of_event(event_id: str) -> str | None:
        if event_id not in cache:
            event = get_event(event_id) or {}
            match = get_match(event["match_id"]) if event.get("match_id") else None
            cache[event_id] = (match or {}).get("tournament_id")
        return cache[event_id]

    def resolve(row: dict[str, Any]) -> str | None:
        reference = row.get("reference")
        tournament_id = tournament_of_event(reference) if reference else None
        if not tournament_id:
            return None
        tournament = get_tournament(tournament_id) or {}
        return tournament_id if tournament.get("account_id") == row.get("account_id") else None

    return resolve
```

- [ ] **Step 4: PASS. Step 5: Commit** `git commit -am "feat(api): card fine resolver (event -> match -> tournament, tenant checked)"`.

### Task 2.6: Backfill and reconcile scripts

**Files:** Create `api/migrations/backfill_charge_subject.py`, `api/migrations/reconcile_charge_subject.py`; Test `api/tests/finance/test_charge_subject_scripts.py`

Both scripts print the four table names, exit 2 when `same_environment` fails, scan with `ConsistentRead=True`, and build the resolver from `tournament_match_event_table`, `tournament_match_table` and `tournament_table` (`get_item(Key={"id": ...}).get("Item")`).

- [ ] **Step 1: Failing test** (runs `run()` against moto):

```python
# api/tests/finance/test_charge_subject_scripts.py
import importlib

import pytest

from core.charge_subject import make_fine_resolver, subject_attrs
from repositories.ddb_session import payment_request_table
from tests.finance.installments_support import ACC, get_pr, put_pr

EVENTS = {"ev1": {"id": "ev1", "match_id": "m1"}}
MATCHES = {"m1": {"id": "m1", "tournament_id": "t9"}}
TOURNAMENTS = {"t9": {"id": "t9", "account_id": ACC}}


@pytest.fixture
def scripts(finance_db, monkeypatch):
    backfill = importlib.import_module("migrations.backfill_charge_subject")
    reconcile = importlib.import_module("migrations.reconcile_charge_subject")
    for mod in (backfill, reconcile):  # the tournament tables are not in the finance fixture: fake the lookups
        monkeypatch.setattr(mod, "build_resolver",
                            lambda: make_fine_resolver(EVENTS.get, MATCHES.get, TOURNAMENTS.get))
        monkeypatch.setattr(mod, "table_names", lambda: ["PaymentRequest-test"])
    return backfill, reconcile


def _with(item_id, **fields):
    item = put_pr(item_id)
    item.update(fields)
    payment_request_table().put_item(Item=item)


def test_dry_run_writes_nothing(scripts):
    backfill, _ = scripts
    _with("a", tournament_id="ftn_1")
    assert backfill.run(execute=False) == 0
    assert "subject_type" not in get_pr("a")


def test_execute_is_create_only_and_reconcile_is_then_clean(scripts):
    backfill, reconcile = scripts
    _with("a", tournament_id="ftn_1")
    _with("f", category="tournament_fine", reference="ev1")
    _with("o", order_id="o1")
    _with("d", order_id="o2", **subject_attrs("order", "o2"))  # dual-written: untouched
    put_pr("m")
    assert reconcile.run(repair=False) == 1  # missing rows
    assert backfill.run(execute=True) == 0
    assert get_pr("a")["subject_key"] == "finance_tournament#ftn_1"
    assert get_pr("f")["subject_key"] == "tournament#t9"
    assert get_pr("o")["subject_key"] == "order#o1"
    assert get_pr("m")["subject_type"] == "manual"
    assert get_pr("a")["concept"] == "Mensualidad"  # nothing else touched
    assert reconcile.run(repair=False) == 0


def test_repair_fixes_only_the_subject(scripts):
    _, reconcile = scripts
    _with("b", tournament_id="ftn_2", **subject_attrs("finance_tournament", "ftn_1"))
    assert reconcile.run(repair=True) == 0
    row = get_pr("b")
    assert row["subject_key"] == "finance_tournament#ftn_2" and row["tournament_id"] == "ftn_2"
```

- [ ] **Step 2: Run, expect FAIL** (`ModuleNotFoundError`). If `migrations` is not importable as a package from `tests`, add an empty `api/migrations/__init__.py` only if `tests/test_participation_scripts.py` does the same. Otherwise, import the way that test does.
- [ ] **Step 3: Implement**

```python
# api/migrations/backfill_charge_subject.py
#!/usr/bin/env python3
"""
Script: Backfill the subject of existing charges (PaymentRequest), step 4.

Writes ONLY subject_type / subject_id / subject_key, and only on rows that have no subject_type yet
(create-only: a dual-written subject is never overwritten). Dry run by default.

Usage:
    python migrations/backfill_charge_subject.py            # dry run: counts per subject type
    python migrations/backfill_charge_subject.py --execute  # write
"""
import argparse
import os
import sys

from botocore.exceptions import ClientError
from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.charge_subject import make_fine_resolver, plan_subject_backfill, same_environment  # noqa: E402
from repositories.ddb_session import (  # noqa: E402
    payment_request_table, tournament_match_event_table, tournament_match_table, tournament_table,
)


def scan_all(table) -> list[dict]:
    items, start = [], None
    while True:
        kwargs = {"ConsistentRead": True, **({"ExclusiveStartKey": start} if start else {})}
        resp = table.scan(**kwargs)
        items.extend(resp.get("Items", []))
        start = resp.get("LastEvaluatedKey")
        if not start:
            return items


def _getter(table):
    return lambda item_id: table.get_item(Key={"id": item_id}).get("Item")


def build_resolver():
    return make_fine_resolver(_getter(tournament_match_event_table()), _getter(tournament_match_table()),
                              _getter(tournament_table()))


def table_names() -> list[str]:
    return [t.name for t in (payment_request_table(), tournament_match_event_table(), tournament_match_table(),
                             tournament_table())]


def write_subject(table, item_id: str, attrs: dict, *, create_only: bool) -> bool:
    """SET only the subject attributes (REMOVE subject_id/subject_key for manual). False if the condition failed."""
    names = {f"#{k}": k for k in attrs}
    sets = ", ".join(f"#{k} = :{k}" for k in attrs)
    removes = [f for f in ("subject_id", "subject_key") if f not in attrs]
    for f in removes:
        names[f"#{f}"] = f
    expr = f"SET {sets}" + (f" REMOVE {', '.join('#' + f for f in removes)}" if removes else "")
    condition = "attribute_exists(id)" + (" AND attribute_not_exists(subject_type)" if create_only else "")
    try:
        table.update_item(Key={"id": item_id}, UpdateExpression=expr, ConditionExpression=condition,
                          ExpressionAttributeNames=names,
                          ExpressionAttributeValues={f":{k}": v for k, v in attrs.items()})
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise
    return True


def run(execute: bool) -> int:
    names = table_names()
    for name in names:
        print(f"table: {name}")
    if not same_environment(*names):
        print("ABORT: the tables belong to different environments. Check the environment variables.")
        return 2
    table = payment_request_table()
    rows = scan_all(table)
    plan = plan_subject_backfill(rows, build_resolver())
    print(f"{len(rows)} charges, {plan['already']} already have a subject, {len(plan['updates'])} to write")
    print(f"by type: {plan['counts']}")
    for item_id in plan["unresolved_fines"][:50]:
        print(f"  UNRESOLVED fine {item_id} (written as manual)")
    if not execute:
        print("[DRY RUN] Nothing written. Run with --execute to apply.")
        return 0
    written = sum(1 for item_id, attrs in plan["updates"] if write_subject(table, item_id, attrs, create_only=True))
    print(f"written {written}, skipped (subject appeared meanwhile) {len(plan['updates']) - written}")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill the subject of existing charges")
    parser.add_argument("--execute", action="store_true")
    sys.exit(run(parser.parse_args().execute))


if __name__ == "__main__":
    main()
```

```python
# api/migrations/reconcile_charge_subject.py
#!/usr/bin/env python3
"""
Script: Reconcile the subject of every charge with its tournament_id / order_id / card-fine reference.

Read-only by default; exit 0 clean, 1 drift, 2 environment mismatch. --repair writes ONLY the subject attributes of
missing and different rows, re-reading each row strongly consistent first, then re-compares.
"""
import argparse
import os
import sys

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.charge_subject import compare_subjects, expected_subject, same_environment, subject_attrs  # noqa: E402
from migrations.backfill_charge_subject import build_resolver, scan_all, table_names, write_subject  # noqa: E402
from repositories.ddb_session import payment_request_table  # noqa: E402


def _report(drift) -> bool:
    print(f"missing {len(drift['missing'])}, different {len(drift['different'])}, "
          f"unverifiable {len(drift['unverifiable'])}")
    for item_id in drift["missing"][:20]:
        print(f"  MISSING   {item_id}")
    for item_id, expected, stored in drift["different"][:20]:
        print(f"  DIFFERENT {item_id} expected={expected} stored={stored}")
    return not (drift["missing"] or drift["different"])


def run(repair: bool) -> int:
    names = table_names()
    for name in names:
        print(f"table: {name}")
    if not same_environment(*names):
        print("ABORT: the tables belong to different environments.")
        return 2
    table = payment_request_table()
    resolve = build_resolver()
    if _report(compare_subjects(scan_all(table), resolve)):
        print("No drift.")
        return 0
    if not repair:
        print("Drift found. Re-run with --repair (writes only the subject attributes).")
        return 1
    drift = compare_subjects(scan_all(table), resolve)
    failed = 0
    for item_id in drift["missing"] + [d[0] for d in drift["different"]]:
        fresh = table.get_item(Key={"id": item_id}, ConsistentRead=True).get("Item")
        expected = expected_subject(fresh, resolve) if fresh else None
        if expected is None:
            continue
        try:
            write_subject(table, item_id, subject_attrs(*expected), create_only=False)
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"  ERROR {item_id}: {type(exc).__name__}")
    clean = _report(compare_subjects(scan_all(table), resolve))
    return 0 if clean and not failed else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare the subject of every charge with its links")
    parser.add_argument("--repair", action="store_true")
    sys.exit(run(parser.parse_args().repair))


if __name__ == "__main__":
    main()
```

- [ ] **Step 4:** Run the script tests, `py_compile` both scripts, then the whole suite. Do NOT run against AWS in this task.
- [ ] **Step 5: Commit** `git commit -m "feat(api): backfill and reconcile scripts for the charge subject (dry run, create-only, repair writes only subject)"`.

### Task 2.7: Docs

- [ ] In `ARCHITECTURE.md`, after "Pillar insights (v1)", add a **Charge subject (step 4)** subsection. Cover: the vocabulary table and precedence; the three attributes and the sparse `subject_index`; that `tournament_id` and `tournament_id_index` are still written and read; `CHARGE_SUBJECT_WRITES=off`; the two scripts with their exit codes; the "unverifiable" fines; and that subject fields are not on the wire. Verify each name against the code. Commit `docs: document the charge subject`.

**Release 2 rollout:** PR to `develop`, CI green, merge (Deploy API on dev). Check dev: create a charge from the web, `aws dynamodb get-item` shows `subject_type`. Then `develop` → `main`.

---

## Release 3 (ops, no code): backfill and reconcile

1. Dev: run `backfill_charge_subject.py` (dry run, read the counts, `--execute`), then `reconcile_charge_subject.py` and expect "No drift". Confirm the printed names contain `-dev-`.
2. Prod: get owner confirmation for writing the subject attributes. Confirm PITR `ENABLED` on prod `PaymentRequest`. Export the four prod table names in the shell from the main checkout (not a worktree `.env`). Check that none contains `-dev-`.
3. Dry run. Expect the total to be about the spec's 2,466 plus whatever was created since. Record the counts per type (`finance_tournament`, `tournament`, `order`, `manual`) and the unresolved fines.
4. `--execute`, then the reconcile. If drift remains from writes during the window, run `--repair` and reconcile again.
5. Verify with the index directly: for two finance tournaments, `query subject_index subject_key=finance_tournament#<id>` must return the same ids as `query tournament_id_index tournament_id=<id>`.

---

## Release 4 (API): shadow reads, then the switch

### Task 4.1: `ChargeSubjectReads`

**Files:** Create `api/services/charge_subject_reads.py`; Test `api/tests/test_charge_subject_reads.py`

**Interfaces:** `reads_mode() -> str` (`CHARGE_SUBJECT_READS`; default `shadow`); `ChargeSubjectReads(clock=time.monotonic, alert=alert_with_stack).read(label, account_id, legacy, subject) -> list[dict]`, where `legacy`/`subject` are zero-arg callables returning rows.

- [ ] **Step 1: Failing tests**

```python
# api/tests/test_charge_subject_reads.py
import pytest

from services.charge_subject_reads import ChargeSubjectReads, reads_mode

A, B = {"id": "a"}, {"id": "b"}


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


@pytest.fixture
def env(monkeypatch):
    alerts, clock = [], Clock()
    reads = ChargeSubjectReads(clock=clock, alert=lambda title, fields, stack, **kw: alerts.append((title, fields)))
    return reads, alerts, clock, monkeypatch


def boom():
    raise RuntimeError("index missing")


def test_mode_parsing(monkeypatch):
    monkeypatch.delenv("CHARGE_SUBJECT_READS", raising=False)
    assert reads_mode() == "shadow"
    for raw, mode in (("OFF", "off"), (" on ", "on"), ("bogus", "shadow")):
        monkeypatch.setenv("CHARGE_SUBJECT_READS", raw)
        assert reads_mode() == mode


def test_off_never_calls_the_subject_path(env):
    reads, alerts, _, mp = env
    mp.setenv("CHARGE_SUBJECT_READS", "off")
    assert reads.read("ft", "acc1", lambda: [A], boom) == [A] and alerts == []


def test_shadow_serves_legacy_and_alerts_only_on_a_confirmed_mismatch(env):
    reads, alerts, clock, mp = env
    mp.setenv("CHARGE_SUBJECT_READS", "shadow")
    assert reads.read("ft", "acc1", lambda: [A, B], lambda: [B, A]) == [A, B]
    assert reads.read("ft", "acc1", lambda: [A, B], lambda: [A]) == [A, B]  # first mismatch: suspect only
    assert alerts == []
    clock.t = 200  # the next comparison is allowed after the 120 s throttle
    reads.read("ft", "acc1", lambda: [A, B], lambda: [A])
    assert len(alerts) == 1 and "acc1" in str(alerts[0][1])


def test_shadow_survives_a_failing_subject_path(env):
    reads, alerts, _, mp = env
    mp.setenv("CHARGE_SUBJECT_READS", "shadow")
    assert reads.read("ft", "acc1", lambda: [A], boom) == [A]
    assert len(alerts) == 1


def test_on_serves_subject_and_falls_back(env):
    reads, alerts, _, mp = env
    mp.setenv("CHARGE_SUBJECT_READS", "on")
    assert reads.read("ft", "acc1", lambda: [A], lambda: [B]) == [B]
    assert reads.read("ft", "acc1", lambda: [A], boom) == [A] and len(alerts) == 1
```

- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement**

```python
# api/services/charge_subject_reads.py
"""Where the charges of a subject are read from: the legacy `tournament_id_index`, the `subject_index`, or both
compared (shadow). CHARGE_SUBJECT_READS = off | shadow | on (unset or anything else = shadow).
  off     legacy only
  shadow  read both, SERVE legacy, alert Slack when the id sets disagree twice in a row (GSIs are eventually
          consistent, so one mismatch right after a write is expected); at most one comparison per (label, account)
          per 120 s per warm container; alerts carry ids counts only, never names or amounts
  on      serve subject_index, fall back to legacy (and alert) if it fails
"""
import logging
import os
import time
import traceback
from typing import Any, Callable

from utils.slack_alerts import alert_with_stack

logger = logging.getLogger(__name__)
MODES = ("off", "shadow", "on")
DEFAULT_MODE = "shadow"
_COMPARE_EVERY_SEC = 120
_MISMATCH_SUPPRESS_SEC = 3600
_ERROR_SUPPRESS_SEC = 900

Rows = list[dict[str, Any]]


def reads_mode() -> str:
    raw = os.environ.get("CHARGE_SUBJECT_READS", "").strip().lower()
    return raw if raw in MODES else DEFAULT_MODE


class ChargeSubjectReads:
    def __init__(self, clock: Callable[[], float] = time.monotonic, alert=alert_with_stack):
        self._clock = clock
        self._alert = alert
        self._last_compare: dict[tuple[str, str], float] = {}
        self._suspect: set[tuple[str, str]] = set()

    def read(self, label: str, account_id: str, legacy: Callable[[], Rows], subject: Callable[[], Rows]) -> Rows:
        mode = reads_mode()
        if mode == "off":
            return legacy()
        if mode == "on":
            try:
                return subject()
            except Exception:  # noqa: BLE001 - never break a request
                self._error(label, account_id)
                return legacy()
        rows = legacy()
        key = (label, account_id)
        now = self._clock()
        last = self._last_compare.get(key)
        if last is not None and now - last < _COMPARE_EVERY_SEC:
            return rows
        self._last_compare[key] = now
        try:
            other = subject()
        except Exception:  # noqa: BLE001
            self._error(label, account_id)
            return rows
        legacy_ids, subject_ids = {r.get("id") for r in rows}, {r.get("id") for r in other}
        if legacy_ids == subject_ids:
            self._suspect.discard(key)
            logger.info("charge subject read matches label=%s account=%s rows=%d", label, account_id, len(rows))
        elif key in self._suspect:
            self._alert("Charge subject read mismatch", {
                "label": label, "account_id": account_id, "legacy_rows": str(len(legacy_ids)),
                "subject_rows": str(len(subject_ids)), "differing": str(len(legacy_ids ^ subject_ids)),
            }, "", level="warning", suppress_sec=_MISMATCH_SUPPRESS_SEC)
        else:
            self._suspect.add(key)
        return rows

    def _error(self, label: str, account_id: str) -> None:
        logger.warning("charge subject read failed label=%s account=%s", label, account_id, exc_info=True)
        self._alert("Charge subject read failed", {"label": label, "account_id": account_id},
                    traceback.format_exc(limit=3), level="warning", suppress_sec=_ERROR_SUPPRESS_SEC)
```

- [ ] **Step 4: PASS. Step 5: Commit** `feat(api): ChargeSubjectReads (off/shadow/on, confirmed-mismatch alerts, fallback)`.

### Task 4.2: Route `list_by_tournament` through the helper

**Files:** Modify `api/repositories/payment_requests_repo_ddb.py`, `api/di.py`; Test: append to `api/tests/finance/test_payment_request_subject_index.py`

- [ ] **Step 1: Failing tests** (append):

```python
from services.charge_subject_reads import ChargeSubjectReads  # noqa: E402


def _link(item_id, tournament_id, **kw):
    item = put_pr(item_id, **kw)
    item["tournament_id"] = tournament_id
    item.update(subject_attrs("finance_tournament", tournament_id))
    payment_request_table().put_item(Item=item)


def test_without_reads_helper_it_is_the_legacy_query(finance_db, monkeypatch):
    _link("a1", "ftn_a")
    repo = PaymentRequestsRepo()
    seen = []
    real = repo._table.query
    monkeypatch.setattr(repo._table, "query", lambda **kw: seen.append(kw["IndexName"]) or real(**kw))
    assert _ids(repo.list_by_tournament(ACC, "ftn_a")) == ["a1"]
    assert seen == ["tournament_id_index"]


def test_on_reads_the_subject_index(finance_db, monkeypatch):
    monkeypatch.setenv("CHARGE_SUBJECT_READS", "on")
    _link("a1", "ftn_a")
    repo = PaymentRequestsRepo(subject_reads=ChargeSubjectReads(alert=lambda *a, **k: None))
    seen = []
    real = repo._table.query
    monkeypatch.setattr(repo._table, "query", lambda **kw: seen.append(kw["IndexName"]) or real(**kw))
    assert _ids(repo.list_by_tournament(ACC, "ftn_a")) == ["a1"]
    assert seen == ["subject_index"]
```

- [ ] **Step 2: FAIL** (`unexpected keyword argument 'subject_reads'`).
- [ ] **Step 3: Implement.** `PaymentRequestsRepo.__init__(self, subject_reads=None)` stores `self._subject_reads = subject_reads`. Rename the current `list_by_tournament` body to `_list_by_tournament_legacy` (unchanged) and add:

```python
    def list_by_tournament(self, account_id: str, tournament_id: str) -> list[dict[str, Any]]:
        """Charges linked to a finance tournament: `tournament_id_index` or, per CHARGE_SUBJECT_READS, the
        `subject_index` (finance_tournament#<id>). Same rows either way once the backfill is done."""
        legacy = lambda: self._list_by_tournament_legacy(account_id, tournament_id)  # noqa: E731
        if self._subject_reads is None:
            return legacy()
        return self._subject_reads.read(
            "finance_tournament", account_id, legacy,
            lambda: self.list_by_subject(account_id, "finance_tournament", tournament_id))
```

  In `api/di.py`, add a process-wide singleton after `get_participation_reads`:

```python
_charge_subject_reads = None


def get_charge_subject_reads():
    """One shared ChargeSubjectReads so the throttle and mismatch state survive across requests."""
    global _charge_subject_reads
    if _charge_subject_reads is None:
        from services.charge_subject_reads import ChargeSubjectReads
        _charge_subject_reads = ChargeSubjectReads()
    return _charge_subject_reads
```

  And in `get_payment_request_service`: `PaymentRequestsRepo(subject_reads=get_charge_subject_reads())`. (`get_charge_subject_reads` is defined below `get_payment_request_service` in the file; it is called at request time, so the order is fine. If ruff/pyflakes complains, move it above.)
- [ ] **Step 4:** Run the subject index tests, `tests/finance/test_payment_request_tournament_index.py`, `tests/finance/test_finance_tournaments.py`, then the whole suite. Existing tests build `PaymentRequestsRepo()` with no helper, so they keep the legacy path.
- [ ] **Step 5: Commit** `feat(api): finance tournament charges read through ChargeSubjectReads (shadow by default)`.
- [ ] **Step 6: Docs.** Add the modes, the shadow rules, the "way back" (`CHARGE_SUBJECT_READS=off`, with the env-map warning) and "before flipping to on: reconcile clean and shadow quiet" to the ARCHITECTURE subsection. Commit.

**Release 4 rollout:** deploy (dev, then prod) with the default `shadow`. Open finance tournament screens on dev and prod and look for the log line `charge subject read matches` (CloudWatch), and for no Slack `Charge subject read mismatch` over at least a week of real use. Then set `CHARGE_SUBJECT_READS=on` on the prod Lambda (console, merged map) and watch for a day. Then ship a one-line code change making `DEFAULT_MODE = "on"` (its test updated) so CDK deploys keep it.

---

## Phase C (API, independent): Order keeps no card data

The order already "creates a Charge only" (Fact 7). What is left of its own payment block is the stored `payment.card_type`/`payment.card_number`, which the web never sends (Fact 6). The method label `payment.payment` stays, because the order detail screen shows it (keeping it is the web-unchanged constraint).

### Task C.1: Stop storing card fields

**Files:** Modify `api/services/order_service.py:151`; Test: add to the order service tests under `api/tests/shop/` (find the file that tests `create_order`, e.g. `git grep -l "create_order" -- api/tests/shop`).

- [ ] **Step 1: Failing test** (in that file, using its existing fixtures): create an order with `payment={"payment": "transfer", "cardType": "visa", "cardNumber": "4111"}` and assert the stored order (`repo.get_by_id`) has `payment == {"payment": "transfer"}`, and that the returned `Order.payment.payment == "transfer"`.
- [ ] **Step 2: FAIL.**
- [ ] **Step 3: Implement:** replace `"payment": payload.payment.model_dump(),` with `"payment": {"payment": payload.payment.payment},  # method label only; money lives in the charge`.
- [ ] **Step 4:** Run the shop tests and the whole suite. **Step 5: Commit** `fix(api): orders no longer store card fields; the charge holds the money`.

Not in this phase (Deferred D4): deriving the order's `paid` status from its charge instead of storing it.

---

## Phase D (API, independent): debt computed from unpaid charges

### Task D.1: Pure debt and a service method

**Files:** Create `api/core/finance_debt.py`; Modify `api/services/payment_request_service.py`; Test `api/tests/test_finance_debt.py`

**Interfaces:** `OPEN_STATES`; `outstanding(row) -> Decimal`; `debt_by_user(rows) -> dict[str, Decimal]`; `PaymentRequestService.debt_by_user(account_id, user_ids=None) -> dict[str, Decimal]` (it reads the account GSI once). The Financial pillar plan consumes it; no route in this step.

- [ ] **Step 1: Failing test**

```python
# api/tests/test_finance_debt.py
from decimal import Decimal

from core.finance_debt import OPEN_STATES, debt_by_user, outstanding


def row(status, total, paid=None, user="u1"):
    r = {"id": f"{status}{total}", "user_id": user, "payment_status": status, "user_price": Decimal(total)}
    if paid is not None:
        r["paid_amount"] = Decimal(paid)
    return r


def test_open_states():
    assert set(OPEN_STATES) == {"pending", "overdue", "partial", "approval_pending"}


def test_outstanding_subtracts_paid_and_ignores_closed():
    assert outstanding(row("pending", "1000")) == Decimal("1000")
    assert outstanding(row("partial", "1000", "400")) == Decimal("600")
    assert outstanding(row("overdue", "1000", "1200")) == Decimal("0")
    assert outstanding(row("paid", "1000")) == 0 and outstanding(row("canceled", "1000")) == 0


def test_debt_by_user_sums_and_skips_rows_without_user():
    rows = [row("pending", "1000"), row("partial", "500", "100"), row("pending", "7", user="u2"),
            {"id": "x", "payment_status": "pending", "user_price": Decimal("9")}]
    assert debt_by_user(rows) == {"u1": Decimal("1400"), "u2": Decimal("7")}
```

- [ ] **Step 2: FAIL. Step 3: Implement**

```python
# api/core/finance_debt.py
"""A person's debt, computed from their unpaid charges (replaces the hand-typed user_metrics.deuda_acumulada)."""
from decimal import Decimal
from typing import Any, Iterable

OPEN_STATES = ("pending", "overdue", "partial", "approval_pending")


def _dec(value: Any) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value or 0))


def outstanding(row: dict[str, Any]) -> Decimal:
    status = getattr(row.get("payment_status"), "value", row.get("payment_status"))
    if status not in OPEN_STATES:
        return Decimal("0")
    return max(Decimal("0"), _dec(row.get("user_price")) - _dec(row.get("paid_amount")))


def debt_by_user(rows: Iterable[dict[str, Any]]) -> dict[str, Decimal]:
    debt: dict[str, Decimal] = {}
    for row in rows:
        user_id = row.get("user_id")
        amount = outstanding(row)
        if user_id and amount > 0:
            debt[user_id] = debt.get(user_id, Decimal("0")) + amount
    return debt
```

  Service method (in `PaymentRequestService`, after `charges_with_tournament`):

```python
    def debt_by_user(self, account_id: str, user_ids: list[str] | None = None) -> dict[str, Decimal]:
        """Unpaid balance per user from the stored charges (open states only, minus what was paid)."""
        debt = debt_by_user(self.repo.list_all(account_id))
        return debt if user_ids is None else {u: debt[u] for u in user_ids if u in debt}
```

  (import `from core.finance_debt import debt_by_user`; name the method import `debt_by_user as _debt_by_user` if it clashes.)
- [ ] **Step 4:** Add a service test in `tests/finance/` with `put_pr` rows of two users and one other account, and assert the tenant scope and the `user_ids` filter. Run the whole suite. **Step 5: Commit** `feat(api): debt computed from unpaid charges`.

---

## Phase E (API, independent): one Budget read model (no data moved)

The smallest step that gives the spec's single model to new code (the Financial pillar) without moving data whose prod volume is unverified (Fact 10): a pure mapping from today's two models to one `Budget` shape, served read-only.

**Budget shape (wire, snake_case like the budget routes):**
`{kind: "monthly" | "subject", period: "YYYY-MM" | null, subject: {type, id} | null, name, currency?, expected_income: number | null, lines: [{id, name, category, unit_cost, quantity, amount, source: "budget_item" | "finance_tournament_line"}]}`.
- A monthly budget has one line per active-or-quantified `BudgetItem` with a `BudgetQuantity` row for that month: `unit_cost` is the item's cost, `quantity` comes from the month's row, and `amount = unit_cost * quantity`.
- A subject budget has one line per `FinanceTournament.lines` entry: `unit_cost = amount`, `quantity = expected_players if per_player else 1`, `amount = unit_cost * quantity`. `expected_income = expected_players * price_per_player`, the same rules as `compute_summary`. Read `finance_tournament_service.compute_summary` and reuse its expected-cost rule rather than re-deriving it, so the totals agree.

### Task E.0 (ops, read-only gate)

- [ ] Count prod rows of `BudgetItem`, `BudgetQuantity`, `FinanceTournament`, `Expense` (`aws dynamodb scan --select COUNT`, paginated). Record them in the PR. If any is non-trivial, the storage unification (Deferred D2) needs its own dual-write plan; this phase does not depend on the counts.

### Task E.1: Pure mapping `api/core/budget_model.py`

**Files:** Create `api/core/budget_model.py`; Test `api/tests/test_budget_model.py`

- [ ] **Step 1: Failing tests**

```python
# api/tests/test_budget_model.py
from decimal import Decimal

from core.budget_model import monthly_budget, subject_budget


def test_monthly_budget_from_items_and_quantities():
    items = [{"id": "bgi_1", "name": "Balones", "category": "Indumentaria", "unit_cost": Decimal("50000"),
              "is_active": True},
             {"id": "bgi_2", "name": "Viejo", "category": "Otros", "unit_cost": Decimal("1"), "is_active": False}]
    quantities = [{"item_id": "bgi_1", "quantity": 3}, {"item_id": "bgi_2", "quantity": 2}]
    budget = monthly_budget("2026-11", items, quantities)
    assert budget["kind"] == "monthly" and budget["period"] == "2026-11" and budget["subject"] is None
    assert budget["lines"] == [
        {"id": "bgi_1", "name": "Balones", "category": "Indumentaria", "unit_cost": 50000, "quantity": 3,
         "amount": 150000, "source": "budget_item"},
        {"id": "bgi_2", "name": "Viejo", "category": "Otros", "unit_cost": 1, "quantity": 2, "amount": 2,
         "source": "budget_item"},  # inactive items with a quantity that month still count (past months)
    ]


def test_monthly_budget_skips_items_without_quantity():
    assert monthly_budget("2026-11", [{"id": "bgi_1", "name": "x", "category": "c", "unit_cost": 1}], [])["lines"] == []


def test_subject_budget_from_a_finance_tournament():
    ft = {"id": "ftn_1", "name": "Lichi Cup", "currency": "COP", "expected_players": 30,
          "price_per_player": Decimal("200000"),
          "lines": [{"id": "ftl_1", "name": "Inscripcion", "category": "Torneos", "amount": Decimal("5000000"),
                     "per_player": False},
                    {"id": "ftl_2", "name": "Uniformes", "category": "Indumentaria", "amount": Decimal("50000"),
                     "per_player": True}]}
    budget = subject_budget(ft)
    assert budget["kind"] == "subject" and budget["subject"] == {"type": "finance_tournament", "id": "ftn_1"}
    assert budget["expected_income"] == 6000000
    assert [(line["quantity"], line["amount"]) for line in budget["lines"]] == [(1, 5000000), (30, 1500000)]
```

- [ ] **Step 2: FAIL. Step 3: Implement** `monthly_budget(month, items, quantities)` and `subject_budget(finance_tournament)` as specified above, using `core.finance_money.plain_number` for the wire numbers. Lines are ordered as the source orders them (items by `(category, name, id)` the way `BudgetService.list_items` sorts them; tournament lines in stored order).
- [ ] **Step 4: PASS. Step 5: Commit** `feat(api): unified Budget read model (pure mapping from BudgetItem/Quantity and FinanceTournament lines)`.

### Task E.2: Read-only route `GET /budgets`

**Files:** Create `api/services/budget_read_service.py`, `api/api/budgets_unified.py`; Modify `api/di.py`, `api/app.py`, `api/tests/test_product_routes.py`; Test `api/tests/finance/test_budgets_unified_api.py`

- [ ] `GET /budgets?period=YYYY-MM` returns `monthly_budget` (from `BudgetItemRepo.list_by_account` and `BudgetQuantityRepo.list_for_month(account_id, None, month)`). `GET /budgets?subject_type=finance_tournament&subject_id=ftn_x` returns `subject_budget` (from `FinanceTournamentRepo.get`, 404 for another club). Exactly one of the two selectors is required, otherwise 422. Guard: `ClubFinanceAdminChecker()` like `api/api/budget.py`. Register it in `app.py` with the club soft guard like the other finance routers. Add `/budgets` to the club set in `tests/test_product_routes.py`.
- [ ] Tests (follow `tests/finance/test_budget.py` and `finance_tournament_support.build_tournament_client` for the client and auth fakes): the monthly result equals the mapping of what `/budget-items` and `/budget-quantities` return for the same month. The subject result's `expected_income` and the sum of line amounts equal `compute_summary(...)["expected"]` income and costs. Another account's tournament gives 404, a non-admin gives 403, and no selector or both gives 422.
- [ ] Run the whole suite. Commit `feat(api): GET /budgets, one read model over the monthly and tournament budgets`.

The web is not changed. Existing `/budget-items`, `/budget-quantities` and `/finance-tournaments` stay the write paths.

---

## Phase F (later, after Release 4 is `on` and stable): remove the old read path

Ship each as its own release:
1. **API:** delete `_list_by_tournament_legacy`, `_list_by_tournament_via_account` and the `tournament_id` branch of `list_with_tournament(account_id, None)` (switch it to one `subject_index` query per finance tournament of the account). `ChargeSubjectReads` stays only if another subject reader exists; otherwise delete it and its env var. Keep WRITING `tournament_id` (the finance summary groups by it and the wire field `tournamentId` is read by the web; see D3).
2. **Infra (separate release):** remove `tournament_id_index` from `PaymentRequest` (stack and fixture). Removing a GSI is reversible (re-add and it backfills), but it is a deletion: get owner sign-off and run the synth diff (expect exactly one removed GSI).

---

## Deferred / open (with reasons)

- **D1. FinanceTournament merged into Competition.** Blocked: `Competition` does not exist yet (step 3, Fact 11). When it lands, the plan is:
  1. Add finance fields to Competition (`expected_players`, `price_per_player`, finance `status`) and a subject budget `competition#<id>`.
  2. Map each `ftn_*` to a competition (owner decision per row: link to an existing competition or create one).
  3. Re-point charges `finance_tournament#ftn → competition#<id>` with the same backfill/reconcile scripts, plus a mapping file.
  4. Shadow-read the finance tournament screens from the competition.
  5. Drop `FinanceTournament` last.
  Until then `finance_tournament` is a first-class subject type.
- **D2. Budget STORAGE unification** (one `Budget`/`BudgetLine` table replacing `BudgetItem`, `BudgetQuantity` and `FinanceTournament.lines`). Deferred because:
  - It changes the web's write screens (budget catalog, monthly quantities, tournament lines).
  - Prod volumes are unverified (Fact 10).
  - Phase E already gives new code the single model.
  Gate: Task E.0 counts. If they are near zero the owner may choose "reshape in place without dual-write". Otherwise write a dual-write plan like this one.
- **D3. Renaming `PaymentRequest` to `Charge` / `PaymentSubmission` to `Payment`, and exposing `subject` on the wire.** A rename buys nothing in this step (same keys, same indexes, web calls `/payment_requests`). Exposing `subject: {type, id}` in responses is additive and should ship with its first consumer (the Financial pillar or the competition screen), not before.
- **D4. Order status derived from its charge** (stop storing `paid` on the order and its `payment_*` history events). The orders list filters by stored `status`, so this needs web work and a backfill. Deferred to a shop plan.
- **D5. Removing `user_metrics.deuda_acumulada`** (web quick-edit form plus `api/api/schemas/users.py`). It belongs with the `user_metrics` removal the spec assigns to the Participation work. Phase D provides the computed value it will be replaced with.
- **D6. Expense `subject`.** Expenses keep `tournament_id`/`tournament_line_id` (the web sends them, Fact 6) and their own `tournament_id_index`. Adding `subject` to `Expense` would need its own infra release (a different table, so it could ride with Release 1, but it is kept out to stay minimal). It is planned together with D1/D2, where expense lines point at `BudgetLine`.
- **D7. Found while reading, not fixed here:**
  - `_create_card_charges` (`api/api/tournaments.py:663`) still writes `group=<tournament id>` (the manual endpoint was fixed to the default workspace), and it has no dedupe by `reference`, so re-finishing a match can double-charge.
  - Its fines also skip the owner/user lookup that the manual endpoint does.
  These belong in the existing issue for tournament charges (do not open a new issue). A fix-PR can reuse `subject_index` (`tournament#<id>`) for the dedupe.
- **D8. Reserved subject types** `event`, `team_fee` and `competition` have no writer yet. The invoice form's free `category` (including `tournament_fine` typed by hand without a reference) stays `manual`.
- **Open questions for the owner:**
  - (a) Prod write authorization for Release 3.
  - (b) Whether a hand-typed `tournament_fine` charge should stay `manual` (current rule).
  - (c) Budget counts from Task E.0 and the choice in D2.

## Self-Review

- **Spec coverage:**
  - `subject` replacing `tournament_id`: Releases 1-4, then Phase F.
  - Superseding `tournament_id_index` and backfilling the 2,466 rows: Releases 1, 3 and Phase F.
  - Debt from unpaid charges: Phase D.
  - Order creates a Charge only: verified already true, plus card-field cleanup in Phase C, with the status derivation deferred (D4).
  - One Budget model: read model in Phase E, storage deferred (D2).
  - FinanceTournament merged into Competition: deferred and blocked on step 3 (D1).
- **Type consistency:**
  - `subject_attrs`, `derive_subject`, `subject_update` (`(sets, removes)`), `expected_subject` (None = unverifiable), `plan_subject_backfill` (`dict(updates, counts, unresolved_fines, already)`) and `compare_subjects` (`dict(missing, different, unverifiable)`) match across tasks and scripts.
  - The signature `bulk_create(..., item_id=None, subject=None)`, `PaymentRequestsRepo(subject_reads=None)` and `ChargeSubjectReads.read(label, account_id, legacy, subject)` also match.
- **Known limits:**
  - Shadow state lives in the warm container, so rarely viewed tournaments are verified by the reconcile, not the shadow.
  - Card fines whose event was deleted can only be checked as "unverifiable".
  - The fine resolver costs up to three point reads per fine in the scripts (cached per event), which is acceptable for the volumes involved.
