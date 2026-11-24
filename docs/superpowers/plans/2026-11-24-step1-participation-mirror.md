# Step 1a/1b: Participation table, dual-write mirror, backfill and reconcile

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create the `Participation` table (one record per event and person) and keep it equal to `Tour.bookers` through a best-effort dual-write, with idempotent backfill and a read-only/repair reconcile tool, without changing any API response or any read path.

**Architecture:** `Tour.bookers` stays the source of truth for every screen and every read in this step. All bookers writes already flow through `TourService` (`create`, `update`, `update_attributes`, `update_booker_property`, `delete`; `CalendarService.participate` goes through `update_attributes`), so one `ParticipationSync` collaborator hooked there mirrors every change into the new table, per person, with a deterministic id so each write is idempotent. A failed mirror never fails the user's request; it logs and alerts to Slack, and the reconcile tool repairs drift. Reads move to `Participation` in a later plan (shadow compare, then switch).

**Tech Stack:** Python 3.12, FastAPI, boto3 DynamoDB resource, moto for tests (the `finance_db` fixture), AWS CDK (infra), pytest. Tests run from `api/` with `/Users/juan.arevalo/repos/sportsmanage/api/.venv/bin/python -m pytest tests -q`.

**Spec:** `docs/superpowers/specs/2026-11-23-entity-rearchitecture-design.md`, section 4.2 (`Participation`) and migration step 1. Inventory of today's sources: the research summary in this plan's "Facts" section.

## Facts this plan relies on (from the code, 2026-11-24)

- Only two live sources hold per-person match data: `Tour.bookers` (keyed by user id; entry keys `id, name, avatarUrl, guests, approved, late, yellowCard, redCard, mvp, goals, assists`) and `ClubMatch.lineup.entries` (keyed by `roster_entry_id`, includes guests). Every server-side analytics read (assists stats, top scorers, votation preview, public attendance) reads `Tour.bookers`; nothing server-side reads lineup stats. `Calendar.participants` is a write-only mirror of the "booked" part; `User.user_metrics` is hand-typed.
- `bookers.approved` is both the sign-up and the coach-confirmed attendance (three UI states: no entry = absent, `approved` = attended, entry with `approved=false` = notified).
- `bookers` is rewritten as a whole map by every writer (lost updates are possible); the per-person `Participation` write fixes that for the new table.
- A booker with recorded data (goals, assists, cards, mvp, late) is kept when the player withdraws (`CalendarService._booker_has_recorded_data`).
- Prod volumes are small (hundreds of events per account), and a tour may exist without a calendar event (about 15 do).

## Global Constraints

- **Additive only.** A new table; no existing table, attribute or API shape changes. `Tour.bookers` and `Calendar.participants` keep being written exactly as today. No read path changes in this plan.
- **A Participation failure must never fail or slow a user's request beyond the extra writes, and must never change the result of a `bookers` write.** The mirror is best-effort, logged, and alerted to Slack (rate-limited).
- **Deterministic id** `"{event_id}#{user_id}"` where `event_id` is the tour id in step 1. Every write is idempotent; the backfill is create-only (`attribute_not_exists(id)`).
- **Tenant isolation:** every item carries `account_id`; list/get/delete helpers filter or condition on it.
- **Fields mirrored:** `attended` (= `approved`), `late`, `yellow_card` (= `yellowCard`), `red_card` (= `redCard`), `mvp`, `goals`, `assists`, plus `name`, `account_id`, `event_id`, `calendar_event_id` (when present), `user_id`, `created_at`, `updated_at`. Missing or malformed values default to `False` / `0`, the defaults every reader has always assumed. There is no separate `rsvp` field in step 1: the existence of a record is the sign-up (the explicit RSVP arrives when `Calendar.participants` goes away in the event-unification step).
- **Out of step 1 (deferred to event unification):** `ClubMatch.lineup` and guests, `Calendar.participants` as an input, `User.user_metrics`.
- **Infra:** a new table is created with the existing `club_table` helper (`account_id_index` plus two lookups); it takes effect through the infra release (Deploy Infra also ships the API from the same commit). The API must be a no-op when `PARTICIPATION_TABLE_NAME` is not set.
- **Prod access (owner authorized 2026-11-24):** the backfill reads prod `Tour` rows and writes only to the new `Participation` table; PITR is already on for `Tour`; dry run first; compare counts before and after; never modify or delete source rows.
- **Commit rules:** repo-local git identity is the `juandavid9611` noreply address (do not change it); every commit message ends with a blank line and a `Co-Authored-By:` line naming the model that wrote it; PR descriptions end with `🤖 Generated with [Claude Code](https://claude.com/claude-code)`; code and comments in English; Daniel-facing text in Spanish.

## Review Focus

1. A tour update that does not touch `bookers` (name, location) writes nothing to `Participation` (no churn) (Task 4).
2. A player who withdraws but has recorded data keeps both the booker and the Participation (Task 4).
3. A failing `Participation` write never raises into the request and raises a Slack alert; the `bookers` write has already happened (Task 4).
4. The backfill is idempotent and never overwrites a record that dual-write has since changed (Tasks 2, 5).
5. Tenant isolation: another account's rows are never listed, upserted over, or deleted (Task 3).
6. Values from DynamoDB (`Decimal`, missing keys, `None`) are coerced to `bool`/`int` without raising (Task 2).
7. Deleting a tour removes its Participations (no orphans), including rows the diff would not know about (Tasks 3, 4).
8. With `PARTICIPATION_TABLE_NAME` unset the whole feature is a no-op and `TourService` behaves exactly as before (Task 4).
9. A malformed booker (not a dict) is skipped and reported, never crashes the backfill, the mirror or the reconcile (Tasks 2, 5).

## File Structure

| File | Responsibility |
|---|---|
| `infra/sportsmanage_infra/sportsmanage_infra_stack.py` (modify) | `Participation` table via `club_table`, Lambda env var, grant |
| `api/tests/finance/conftest.py` (modify) | add `Participation` to `TABLES` (checked against the stack by `infra/tests/unit/test_api_fixture_sync.py`) |
| `api/repositories/ddb_session.py` (modify) | `participation_table()` |
| `api/core/participation.py` (create) | pure functions: id, booker mapping, change diff, backfill plan, drift comparison |
| `api/repositories/participation_repo_ddb.py` (create) | DynamoDB access: upsert, create-if-absent, delete, lists |
| `api/services/participation_sync.py` (create) | best-effort mirror of a tour change into Participation |
| `api/services/tour_service.py` (modify) | call the mirror after every bookers write and on delete |
| `api/di.py` (modify) | `get_participation_sync()`, `get_tour_service()` passes it |
| `api/migrations/backfill_participation.py` (create) | dry-run-by-default create-only backfill |
| `api/migrations/reconcile_participation.py` (create) | compare bookers vs Participation; `--repair` writes only Participation |
| `ARCHITECTURE.md` (modify) | document Participation and the mirror |
| `api/tests/test_participation_core.py`, `api/tests/test_participation_repo.py`, `api/tests/test_participation_sync.py`, `api/tests/test_tour_participation_hooks.py` (create) | tests |

---

### Task 1: The `Participation` table (infra, fixture, session getter)

**Files:**
- Modify: `infra/sportsmanage_infra/sportsmanage_infra_stack.py`
- Modify: `api/tests/finance/conftest.py`
- Modify: `api/repositories/ddb_session.py`
- Test: `infra/tests/unit/test_api_fixture_sync.py` (existing; it must keep passing)

**Interfaces:**
- Produces: table construct `Participation` (key `id`; GSIs `account_id_index (account_id, id)`, `event_index (event_id, user_id)`, `user_index (user_id, event_id)`, all projection ALL, PITR and RETAIN from `club_table`); Lambda env var `PARTICIPATION_TABLE_NAME`; `ddb_session.participation_table()`.

- [ ] **Step 1: Add the table to the stack.** In `sportsmanage_infra_stack.py`, right after the `finance_tournament_table = club_table("FinanceTournament")` line, add:

```python
        # One record per (event, person): attendance and match stats. Step 1 mirrors Tour.bookers into it
        # (event_id = tour id); id is "{event_id}#{user_id}", so writes are idempotent.
        participation_table = club_table("Participation", [
            ("event_index", "event_id", "user_id"),
            ("user_index", "user_id", "event_id"),
        ])
```

In the API Lambda `environment` dict, right after the `"FINANCE_TOURNAMENT_TABLE_NAME": finance_tournament_table.table_name,` line, add `"PARTICIPATION_TABLE_NAME": participation_table.table_name,`. Right after `finance_tournament_table.grant_read_write_data(api);` add `participation_table.grant_read_write_data(api)`.

- [ ] **Step 2: Add the fixture entry (so the sync test and the moto fixture know the table).** In `api/tests/finance/conftest.py`, in `TABLES`, after the `FinanceTournament` entry add:

```python
    # Attendance and match stats per (event, person); step 1 mirrors Tour.bookers into it.
    "Participation": ("PARTICIPATION_TABLE_NAME", [
        ("account_id_index", "account_id", "id", S),
        ("event_index", "event_id", "user_id", S),
        ("user_index", "user_id", "event_id", S),
    ]),
```

- [ ] **Step 3: Add the session getter.** In `api/repositories/ddb_session.py`, after `payment_submission_table()` add:

```python
def participation_table():
    return dynamodb.Table(os.getenv("PARTICIPATION_TABLE_NAME"))
```

- [ ] **Step 4: Verify.** Run `infra/.venv/bin/python -m pytest infra/tests/unit/test_api_fixture_sync.py -q` from the repo root (create the venv with `make infra-venv` first if missing), then `make infra-synth`, then `make synth-diff BASE=<a checkout of origin/develop>` (for example a temporary `git worktree add --detach .claude/worktrees/base origin/develop`, removed afterwards).
Expected: the sync test passes; synth OK; the diff shows exactly one added table `Participation` (with three GSIs) and the Lambda env/IAM additions, no removals or replacements, "Result: OK". Then run the whole API suite from `api/` (it must stay green).

- [ ] **Step 5: Commit**

```bash
git add infra/sportsmanage_infra/sportsmanage_infra_stack.py api/tests/finance/conftest.py api/repositories/ddb_session.py
git commit -m "feat(infra): Participation table (event, person) with event and user lookups"
```

---

### Task 2: Pure core (`core/participation.py`)

**Files:**
- Create: `api/core/participation.py`
- Test: `api/tests/test_participation_core.py`

**Interfaces:**
- Produces: `CORE_FIELDS: tuple[str, ...]`; `participation_id(event_id, user_id) -> str`; `booker_core(booker) -> dict`; `participation_core(item) -> dict`; `from_booker(tour, user_id, booker, now) -> dict`; `booker_changes(before, after) -> tuple[list[str], list[str]]` (upsert user ids, delete user ids); `plan_backfill(tours, now) -> tuple[list[dict], list[tuple[str, str]]]` (items, skipped `(tour_id, user_id)`); `compare(tours, participations) -> dict` with keys `missing`, `extra`, `different`. `tour` arguments are tours in STORED form (keys `id`, `account_id`, `calendar_event_id`, `bookers`), as returned by `TourRepo.get`.

- [ ] **Step 1: Write the failing tests**

```python
# api/tests/test_participation_core.py
from decimal import Decimal

from core.participation import (
    CORE_FIELDS, booker_changes, booker_core, compare, from_booker, participation_core, participation_id,
    plan_backfill,
)

NOW = "2026-11-24T10:00:00"
TOUR = {"id": "tour_1", "account_id": "acc1", "calendar_event_id": "cal_1"}


def booker(**overrides):
    base = {"id": "u1", "name": "Ana", "approved": True, "late": False, "yellowCard": False, "redCard": False,
            "mvp": False, "goals": 0, "assists": 0}
    base.update(overrides)
    return base


def test_id_is_deterministic():
    assert participation_id("tour_1", "u1") == "tour_1#u1"


def test_booker_core_maps_names_and_defaults():
    assert booker_core(booker(approved=True, yellowCard=True, goals=2)) == {
        "attended": True, "late": False, "yellow_card": True, "red_card": False, "mvp": False,
        "goals": 2, "assists": 0,
    }
    assert booker_core({}) == {"attended": False, "late": False, "yellow_card": False, "red_card": False,
                               "mvp": False, "goals": 0, "assists": 0}
    assert booker_core(None) == booker_core({})


def test_booker_core_coerces_dynamodb_values():
    core = booker_core({"goals": Decimal("3"), "assists": None, "approved": Decimal("1"), "mvp": None})
    assert core["goals"] == 3 and isinstance(core["goals"], int)
    assert core["assists"] == 0
    assert core["attended"] is True and core["mvp"] is False


def test_booker_core_keeps_negative_counters_as_stored():
    assert booker_core({"goals": -1})["goals"] == -1


def test_core_fields_are_the_mirrored_ones():
    assert CORE_FIELDS == ("attended", "late", "yellow_card", "red_card", "mvp", "goals", "assists")


def test_from_booker_builds_the_item():
    item = from_booker(TOUR, "u1", booker(goals=1), NOW)
    assert item == {
        "id": "tour_1#u1", "account_id": "acc1", "event_id": "tour_1", "user_id": "u1", "name": "Ana",
        "calendar_event_id": "cal_1", "attended": True, "late": False, "yellow_card": False, "red_card": False,
        "mvp": False, "goals": 1, "assists": 0, "created_at": NOW, "updated_at": NOW,
    }


def test_from_booker_omits_absent_optional_fields():
    item = from_booker({"id": "tour_2", "account_id": "acc1"}, "u9", {"approved": False}, NOW)
    assert "calendar_event_id" not in item and "name" not in item
    assert item["attended"] is False


def test_participation_core_reads_a_stored_item():
    item = from_booker(TOUR, "u1", booker(goals=2, mvp=True), NOW)
    assert participation_core(item) == booker_core(booker(goals=2, mvp=True))


def test_changes_for_a_new_tour_upsert_everyone():
    after = {"bookers": {"u1": booker(), "u2": booker(id="u2")}}
    assert booker_changes(None, after) == (["u1", "u2"], [])


def test_changes_only_include_what_changed():
    before = {"bookers": {"u1": booker(), "u2": booker(id="u2")}}
    after = {"bookers": {"u1": booker(goals=1), "u2": booker(id="u2")}}
    assert booker_changes(before, after) == (["u1"], [])


def test_a_name_change_is_an_upsert():
    before = {"bookers": {"u1": booker()}}
    after = {"bookers": {"u1": booker(name="Ana Maria")}}
    assert booker_changes(before, after) == (["u1"], [])


def test_removed_bookers_are_deletes():
    before = {"bookers": {"u1": booker(), "u2": booker(id="u2")}}
    after = {"bookers": {"u1": booker()}}
    assert booker_changes(before, after) == ([], ["u2"])


def test_no_bookers_change_means_no_work():
    same = {"bookers": {"u1": booker()}, "tour_name": "A"}
    other = {"bookers": {"u1": booker()}, "tour_name": "B"}
    assert booker_changes(same, other) == ([], [])
    assert booker_changes({}, {}) == ([], [])
    assert booker_changes(None, None) == ([], [])


def test_plan_backfill_lists_every_booker_and_skips_malformed_ones():
    tours = [
        {**TOUR, "bookers": {"u1": booker(), "u2": "garbage"}},
        {"id": "tour_2", "account_id": "acc1", "bookers": {}},
        {"id": "tour_3", "account_id": "acc1"},
    ]
    items, skipped = plan_backfill(tours, NOW)
    assert [i["id"] for i in items] == ["tour_1#u1"]
    assert skipped == [("tour_1", "u2")]


def test_compare_reports_missing_extra_and_different():
    tours = [{**TOUR, "bookers": {"u1": booker(goals=2), "u2": booker(id="u2")}}]
    participations = [
        from_booker(TOUR, "u1", booker(goals=1), NOW),
        from_booker(TOUR, "u3", booker(id="u3"), NOW),
    ]
    drift = compare(tours, participations)
    assert drift["missing"] == ["tour_1#u2"]
    assert drift["extra"] == ["tour_1#u3"]
    assert drift["different"] == [("tour_1#u1", {"goals": (2, 1)})]


def test_compare_is_clean_when_equal():
    tours = [{**TOUR, "bookers": {"u1": booker()}}]
    assert compare(tours, [from_booker(TOUR, "u1", booker(), NOW)]) == {"missing": [], "extra": [], "different": []}


def test_compare_skips_malformed_bookers():
    tours = [{**TOUR, "bookers": {"u1": "garbage"}}]
    assert compare(tours, []) == {"missing": [], "extra": [], "different": []}
```

- [ ] **Step 2: Run to verify it fails**

Run (from `api/`): `.venv`-less path: `/Users/juan.arevalo/repos/sportsmanage/api/.venv/bin/python -m pytest tests/test_participation_core.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'core.participation'`.

- [ ] **Step 3: Implement**

```python
# api/core/participation.py
"""Participation: one record per (event, person), the single home of a person's attendance and match stats.

Step 1 mirrors `Tour.bookers` into it (the tour id is the event id) so analytics can later read it instead of the
whole-map `bookers`. Pure functions only. The id is deterministic, so every write is idempotent.
"""

from typing import Any, Iterable

# (Participation field, booker key)
_FLAGS = (("attended", "approved"), ("late", "late"), ("yellow_card", "yellowCard"), ("red_card", "redCard"),
          ("mvp", "mvp"))
_COUNTERS = (("goals", "goals"), ("assists", "assists"))
CORE_FIELDS = tuple(name for name, _ in _FLAGS + _COUNTERS)


def participation_id(event_id: str, user_id: str) -> str:
    return f"{event_id}#{user_id}"


def booker_core(booker: dict[str, Any] | None) -> dict[str, Any]:
    """The mirrored fields of a booker, with the defaults every reader has always assumed (False / 0).
    DynamoDB hands numbers back as Decimal, so values are coerced."""
    booker = booker if isinstance(booker, dict) else {}
    core: dict[str, Any] = {}
    for name, key in _FLAGS:
        core[name] = bool(booker.get(key))
    for name, key in _COUNTERS:
        core[name] = int(booker.get(key) or 0)
    return core


def participation_core(item: dict[str, Any]) -> dict[str, Any]:
    """The same fields read back from a stored Participation item."""
    core: dict[str, Any] = {}
    for name, _ in _FLAGS:
        core[name] = bool(item.get(name))
    for name, _ in _COUNTERS:
        core[name] = int(item.get(name) or 0)
    return core


def from_booker(tour: dict[str, Any], user_id: str, booker: dict[str, Any], now: str) -> dict[str, Any]:
    """The Participation item for one booker of a tour (tour in stored form)."""
    item: dict[str, Any] = {
        "id": participation_id(tour["id"], user_id),
        "account_id": tour["account_id"],
        "event_id": tour["id"],
        "user_id": user_id,
        **booker_core(booker),
        "created_at": now,
        "updated_at": now,
    }
    if booker.get("name"):
        item["name"] = booker["name"]
    if tour.get("calendar_event_id"):
        item["calendar_event_id"] = tour["calendar_event_id"]
    return item


def _bookers(tour: dict[str, Any] | None) -> dict[str, Any]:
    bookers = (tour or {}).get("bookers")
    return bookers if isinstance(bookers, dict) else {}


def booker_changes(before: dict[str, Any] | None, after: dict[str, Any] | None) -> tuple[list[str], list[str]]:
    """`(upsert user ids, delete user ids)` between two stored versions of a tour (None = it does not exist).
    A user is upserted when it is new or its mirrored fields or name changed."""
    old, new = _bookers(before), _bookers(after)
    upserts = []
    for user_id, booker in new.items():
        if not isinstance(booker, dict):
            continue
        previous = old.get(user_id)
        if (
            not isinstance(previous, dict)
            or booker_core(booker) != booker_core(previous)
            or booker.get("name") != previous.get("name")
        ):
            upserts.append(user_id)
    deletes = [user_id for user_id in old if user_id not in new]
    return upserts, deletes


def plan_backfill(tours: Iterable[dict[str, Any]], now: str) -> tuple[list[dict[str, Any]], list[tuple[str, str]]]:
    """`(items, skipped)`: the Participation of every booker of every tour, and the `(tour_id, user_id)` of
    bookers that are not a dict (reported, never guessed)."""
    items: list[dict[str, Any]] = []
    skipped: list[tuple[str, str]] = []
    for tour in tours:
        for user_id, booker in _bookers(tour).items():
            if isinstance(booker, dict):
                items.append(from_booker(tour, user_id, booker, now))
            else:
                skipped.append((tour["id"], user_id))
    return items, skipped


def compare(tours: Iterable[dict[str, Any]], participations: Iterable[dict[str, Any]]) -> dict[str, list]:
    """Drift between `Tour.bookers` (the source of truth in step 1) and the stored Participations."""
    expected: dict[str, dict[str, Any]] = {}
    for tour in tours:
        for user_id, booker in _bookers(tour).items():
            if isinstance(booker, dict):
                expected[participation_id(tour["id"], user_id)] = booker_core(booker)
    actual = {p["id"]: participation_core(p) for p in participations}
    different = []
    for pid in sorted(expected.keys() & actual.keys()):
        diff = {f: (expected[pid][f], actual[pid][f]) for f in CORE_FIELDS if expected[pid][f] != actual[pid][f]}
        if diff:
            different.append((pid, diff))
    return {
        "missing": sorted(expected.keys() - actual.keys()),
        "extra": sorted(actual.keys() - expected.keys()),
        "different": different,
    }
```

- [ ] **Step 4: Run to verify it passes**

Run: `/Users/juan.arevalo/repos/sportsmanage/api/.venv/bin/python -m pytest tests/test_participation_core.py -q`
Expected: PASS (all 17).

- [ ] **Step 5: Commit**

```bash
git add api/core/participation.py api/tests/test_participation_core.py
git commit -m "feat(api): pure Participation core (id, booker mapping, diff, backfill plan, drift)"
```

---

### Task 3: `ParticipationRepo`

**Files:**
- Create: `api/repositories/participation_repo_ddb.py`
- Test: `api/tests/test_participation_repo.py`

**Interfaces:**
- Consumes: `ddb_session.participation_table()` (Task 1), `repositories.ddb_transactions.query_all`, the `finance_db` fixture (Task 1 added the table).
- Produces: `ParticipationRepo()` with `get(pid, account_id) -> dict | None`, `upsert(item) -> None`, `create_if_absent(item) -> bool`, `delete(pid, account_id) -> None`, `list_by_event(event_id, account_id) -> list[dict]`, `list_by_user(user_id, account_id) -> list[dict]`, `list_by_account(account_id) -> list[dict]`, `delete_by_event(event_id, account_id) -> int`.

- [ ] **Step 1: Write the failing tests**

```python
# api/tests/test_participation_repo.py
import pytest

from core.participation import from_booker
from repositories.participation_repo_ddb import ParticipationRepo

pytest_plugins = ["tests.finance.conftest"]  # the moto `finance_db` fixture (it now includes Participation)

NOW = "2026-11-24T10:00:00"
LATER = "2026-11-24T11:00:00"


def item(tour_id="tour_1", user_id="u1", account_id="acc1", **booker):
    tour = {"id": tour_id, "account_id": account_id}
    base = {"approved": True, "name": "Ana"}
    base.update(booker)
    return from_booker(tour, user_id, base, NOW)


@pytest.fixture
def repo(finance_db):
    return ParticipationRepo()


def test_upsert_creates_and_updates_keeping_created_at(repo):
    repo.upsert(item(goals=0))
    changed = item(goals=3)
    changed["created_at"] = LATER
    changed["updated_at"] = LATER
    repo.upsert(changed)
    stored = repo.get("tour_1#u1", "acc1")
    assert stored["goals"] == 3
    assert stored["created_at"] == NOW
    assert stored["updated_at"] == LATER


def test_create_if_absent_never_overwrites(repo):
    assert repo.create_if_absent(item(goals=5)) is True
    assert repo.create_if_absent(item(goals=0)) is False
    assert repo.get("tour_1#u1", "acc1")["goals"] == 5


def test_get_is_tenant_scoped(repo):
    repo.upsert(item())
    assert repo.get("tour_1#u1", "other") is None


def test_upsert_cannot_take_over_another_accounts_row(repo):
    repo.upsert(item(account_id="acc1"))
    hijack = item(account_id="other", goals=9)
    with pytest.raises(Exception):
        repo.upsert(hijack)
    assert repo.get("tour_1#u1", "acc1")["goals"] == 0


def test_delete_is_idempotent_and_tenant_scoped(repo):
    repo.upsert(item())
    repo.delete("tour_1#u1", "other")
    assert repo.get("tour_1#u1", "acc1") is not None
    repo.delete("tour_1#u1", "acc1")
    repo.delete("tour_1#u1", "acc1")
    assert repo.get("tour_1#u1", "acc1") is None


def test_lists_by_event_user_and_account(repo):
    repo.upsert(item("tour_1", "u1"))
    repo.upsert(item("tour_1", "u2"))
    repo.upsert(item("tour_2", "u1"))
    repo.upsert(item("tour_9", "u1", account_id="other"))
    assert sorted(i["id"] for i in repo.list_by_event("tour_1", "acc1")) == ["tour_1#u1", "tour_1#u2"]
    assert sorted(i["id"] for i in repo.list_by_user("u1", "acc1")) == ["tour_1#u1", "tour_2#u1"]
    assert len(repo.list_by_account("acc1")) == 3
    assert repo.list_by_event("tour_9", "acc1") == []


def test_delete_by_event_removes_only_that_event_in_that_account(repo):
    repo.upsert(item("tour_1", "u1"))
    repo.upsert(item("tour_1", "u2"))
    repo.upsert(item("tour_2", "u1"))
    assert repo.delete_by_event("tour_1", "other") == 0
    assert repo.delete_by_event("tour_1", "acc1") == 2
    assert [i["id"] for i in repo.list_by_account("acc1")] == ["tour_2#u1"]
```

- [ ] **Step 2: Run to verify it fails**

Run: `/Users/juan.arevalo/repos/sportsmanage/api/.venv/bin/python -m pytest tests/test_participation_repo.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'repositories.participation_repo_ddb'`.

- [ ] **Step 3: Implement**

```python
# api/repositories/participation_repo_ddb.py
"""DynamoDB access for Participation (one record per event and person). No business rules here."""
from typing import Any

from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError

from .ddb_session import participation_table
from .ddb_transactions import query_all


class ParticipationRepo:
    def __init__(self):
        self._table = participation_table()

    def get(self, pid: str, account_id: str) -> dict[str, Any] | None:
        item = self._table.get_item(Key={"id": pid}).get("Item")
        return item if item and item.get("account_id") == account_id else None

    def upsert(self, item: dict[str, Any]) -> None:
        """Set every field of `item` (created_at only when the row is new). Refuses to touch another account's row."""
        fields = {k: v for k, v in item.items() if k not in ("id", "created_at")}
        names = {f"#f{i}": key for i, key in enumerate(fields)}
        values = {f":v{i}": value for i, value in enumerate(fields.values())}
        sets = [f"#f{i} = :v{i}" for i in range(len(fields))]
        names["#ca"] = "created_at"
        values[":ca"] = item["created_at"]
        sets.append("#ca = if_not_exists(#ca, :ca)")
        names["#acc"] = "account_id"
        values[":acc"] = item["account_id"]
        self._table.update_item(
            Key={"id": item["id"]},
            UpdateExpression="SET " + ", ".join(sets),
            ConditionExpression="attribute_not_exists(#acc) OR #acc = :acc",
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
        )

    def create_if_absent(self, item: dict[str, Any]) -> bool:
        """Create-only write (the backfill): True when created, False when the row already existed."""
        try:
            self._table.put_item(Item=item, ConditionExpression="attribute_not_exists(id)")
            return True
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return False
            raise

    def delete(self, pid: str, account_id: str) -> None:
        """Delete one row; a missing row or another account's row is a no-op."""
        try:
            self._table.delete_item(
                Key={"id": pid},
                ConditionExpression="attribute_not_exists(account_id) OR account_id = :acc",
                ExpressionAttributeValues={":acc": account_id},
            )
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise

    def list_by_event(self, event_id: str, account_id: str) -> list[dict[str, Any]]:
        return query_all(
            self._table, IndexName="event_index",
            KeyConditionExpression=Key("event_id").eq(event_id), FilterExpression=Attr("account_id").eq(account_id),
        )

    def list_by_user(self, user_id: str, account_id: str) -> list[dict[str, Any]]:
        return query_all(
            self._table, IndexName="user_index",
            KeyConditionExpression=Key("user_id").eq(user_id), FilterExpression=Attr("account_id").eq(account_id),
        )

    def list_by_account(self, account_id: str) -> list[dict[str, Any]]:
        return query_all(
            self._table, IndexName="account_id_index", KeyConditionExpression=Key("account_id").eq(account_id),
        )

    def delete_by_event(self, event_id: str, account_id: str) -> int:
        """Delete every row of an event in this account; returns how many."""
        rows = self.list_by_event(event_id, account_id)
        for row in rows:
            self.delete(row["id"], account_id)
        return len(rows)
```

- [ ] **Step 4: Run to verify it passes**

Run: `/Users/juan.arevalo/repos/sportsmanage/api/.venv/bin/python -m pytest tests/test_participation_repo.py -q`
Expected: PASS (7 tests).

- [ ] **Step 5: Commit**

```bash
git add api/repositories/participation_repo_ddb.py api/tests/test_participation_repo.py
git commit -m "feat(api): ParticipationRepo (upsert, create-if-absent, tenant-scoped delete and lists)"
```

---

### Task 4: The mirror (`ParticipationSync`), the `TourService` hooks and DI

**Files:**
- Create: `api/services/participation_sync.py`
- Modify: `api/services/tour_service.py`, `api/di.py`
- Test: `api/tests/test_participation_sync.py`, `api/tests/test_tour_participation_hooks.py`

**Interfaces:**
- Consumes: `core.participation` (Task 2), `ParticipationRepo` (Task 3), `utils.slack_alerts.alert_with_stack` (existing; keywords `title, detail_fields, stack, level, suppress_sec`).
- Produces: `ParticipationSync(repo, *, alert=alert_with_stack, clock=<callable returning an ISO string>)` with `sync(before: dict | None, after: dict | None) -> None` (never raises; tours in STORED form); `TourService(repo, s3, notifier, participation_sync=None)`; `di.get_participation_sync() -> ParticipationSync | None` (None when `PARTICIPATION_TABLE_NAME` is unset).

- [ ] **Step 1: Write the failing tests for the mirror**

```python
# api/tests/test_participation_sync.py
from services.participation_sync import ParticipationSync

NOW = "2026-11-24T10:00:00"


class RecordingRepo:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def upsert(self, item):
        if self.fail:
            raise RuntimeError("dynamo is down")
        self.calls.append(("upsert", item["id"], {k: item[k] for k in ("attended", "goals", "late")}))

    def delete(self, pid, account_id):
        self.calls.append(("delete", pid, account_id))

    def delete_by_event(self, event_id, account_id):
        self.calls.append(("delete_by_event", event_id, account_id))
        return 0


def tour(bookers, **extra):
    return {"id": "tour_1", "account_id": "acc1", "calendar_event_id": "cal_1", "bookers": bookers, **extra}


def b(user_id="u1", **kw):
    base = {"id": user_id, "name": "N", "approved": True, "goals": 0, "late": False}
    base.update(kw)
    return base


def make(repo=None, alerts=None):
    repo = repo or RecordingRepo()
    alerts = alerts if alerts is not None else []
    return ParticipationSync(repo, alert=lambda **kw: alerts.append(kw), clock=lambda: NOW), repo, alerts


def test_a_new_tour_mirrors_every_booker():
    sync, repo, _ = make()
    sync.sync(None, tour({"u1": b("u1"), "u2": b("u2")}))
    assert [c[:2] for c in repo.calls] == [("upsert", "tour_1#u1"), ("upsert", "tour_1#u2")]


def test_only_changed_bookers_are_written():
    sync, repo, _ = make()
    sync.sync(tour({"u1": b("u1"), "u2": b("u2")}), tour({"u1": b("u1", goals=2), "u2": b("u2")}))
    assert repo.calls == [("upsert", "tour_1#u1", {"attended": True, "goals": 2, "late": False})]


def test_an_update_that_does_not_touch_bookers_writes_nothing():
    sync, repo, _ = make()
    sync.sync(tour({"u1": b("u1")}, tour_name="A"), tour({"u1": b("u1")}, tour_name="B"))
    assert repo.calls == []


def test_a_removed_booker_deletes_its_participation():
    sync, repo, _ = make()
    sync.sync(tour({"u1": b("u1"), "u2": b("u2")}), tour({"u1": b("u1")}))
    assert repo.calls == [("delete", "tour_1#u2", "acc1")]


def test_deleting_the_tour_deletes_every_participation_of_the_event():
    sync, repo, _ = make()
    sync.sync(tour({"u1": b("u1")}), None)
    assert repo.calls == [("delete_by_event", "tour_1", "acc1")]


def test_nothing_to_sync_when_both_are_none():
    sync, repo, _ = make()
    sync.sync(None, None)
    assert repo.calls == []


def test_a_failing_write_never_raises_and_alerts():
    sync, repo, alerts = make(RecordingRepo(fail=True))
    sync.sync(None, tour({"u1": b("u1")}))  # must not raise
    assert len(alerts) == 1
    assert alerts[0]["title"] == "Participation sync failed"
    assert alerts[0]["detail_fields"]["tour_id"] == "tour_1"
    assert alerts[0]["level"] == "error"
    assert alerts[0]["suppress_sec"] == 900


def test_a_failing_alert_never_raises_either():
    repo = RecordingRepo(fail=True)

    def broken_alert(**kw):
        raise RuntimeError("slack is down")

    ParticipationSync(repo, alert=broken_alert, clock=lambda: NOW).sync(None, tour({"u1": b("u1")}))


def test_a_malformed_booker_is_skipped_not_fatal():
    sync, repo, alerts = make()
    sync.sync(None, tour({"u1": "garbage", "u2": b("u2")}))
    assert [c[1] for c in repo.calls] == ["tour_1#u2"]
    assert alerts == []
```

- [ ] **Step 2: Run to verify it fails** (`ModuleNotFoundError: services.participation_sync`).

- [ ] **Step 3: Implement the mirror**

```python
# api/services/participation_sync.py
"""Best-effort mirror of `Tour.bookers` into Participation (step 1 of the entity re-architecture).

`Tour.bookers` is still the source of truth. This runs after each bookers write; if it fails the user's request
must not: it logs, alerts Slack (rate-limited) and the reconcile script repairs the drift later."""
import logging
import traceback
from datetime import datetime, timezone
from typing import Any, Callable

from core.participation import booker_changes, from_booker, participation_id
from utils.slack_alerts import alert_with_stack

logger = logging.getLogger(__name__)

_ALERT_SUPPRESS_SEC = 900


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ParticipationSync:
    def __init__(self, repo, *, alert: Callable[..., Any] = alert_with_stack,
                 clock: Callable[[], str] = _utc_now) -> None:
        self._repo = repo
        self._alert = alert
        self._clock = clock

    def sync(self, before: dict[str, Any] | None, after: dict[str, Any] | None) -> None:
        """Make the Participations of a tour follow a bookers change. `before`/`after` are the stored tour
        before and after the write (None = it did not exist / was deleted). Never raises."""
        tour = after or before
        if not tour or "id" not in tour:
            return
        try:
            self._apply(before, after)
        except Exception as exc:  # noqa: BLE001 - the mirror must never break the request
            logger.warning("participation sync failed for tour %s", tour.get("id"), exc_info=True)
            self._safe_alert(tour, exc)

    def _apply(self, before: dict[str, Any] | None, after: dict[str, Any] | None) -> None:
        if after is None:
            # The tour is gone: remove every row of the event, including any the diff would not know about.
            self._repo.delete_by_event(before["id"], before["account_id"])
            return
        upserts, deletes = booker_changes(before, after)
        now = self._clock()
        for user_id in upserts:
            self._repo.upsert(from_booker(after, user_id, after["bookers"][user_id], now))
        for user_id in deletes:
            self._repo.delete(participation_id(after["id"], user_id), after["account_id"])

    def _safe_alert(self, tour: dict[str, Any], exc: Exception) -> None:
        try:
            self._alert(
                title="Participation sync failed",
                detail_fields={
                    "tour_id": tour.get("id"),
                    "account_id": tour.get("account_id"),
                    "error": f"{type(exc).__name__}: {exc}",
                },
                stack=traceback.format_exc(),
                level="error",
                suppress_sec=_ALERT_SUPPRESS_SEC,
            )
        except Exception:  # noqa: BLE001
            logger.warning("participation sync Slack alert failed", exc_info=True)
```

- [ ] **Step 4: Run to verify the mirror tests pass** (`tests/test_participation_sync.py`, 9 tests).

- [ ] **Step 5: Write the failing tests for the TourService hooks**

```python
# api/tests/test_tour_participation_hooks.py
import copy

from api.schemas.tours import PatchProperty, PutTour
from services.tour_service import TourService


class FakeTourRepo:
    """Returns fresh copies, like the real repo (TourService._map_tour mutates what it is given)."""

    def __init__(self, items=None):
        self.items = {i["id"]: copy.deepcopy(i) for i in (items or [])}

    def get(self, tour_id, account_id):
        item = self.items.get(tour_id)
        return copy.deepcopy(item) if item and item["account_id"] == account_id else None

    def put(self, item):
        self.items[item["id"]] = copy.deepcopy(item)

    def update(self, tour_id, account_id, updates):
        self.items[tour_id].update(copy.deepcopy(updates))

    def delete(self, tour_id, account_id):
        self.items.pop(tour_id, None)


class RecordingSync:
    def __init__(self):
        self.calls = []

    def sync(self, before, after):
        self.calls.append((copy.deepcopy(before), copy.deepcopy(after)))


class S3Stub:
    def get_s3_public_url(self, key):
        return key


def tour(bookers=None, **extra):
    return {"id": "tour_1", "account_id": "acc1", "tour_name": "Partido", "bookers": bookers or {},
            "images": [], **extra}


def booker(user_id="u1", **kw):
    base = {"id": user_id, "name": "Ana", "approved": True, "late": False, "yellowCard": False, "redCard": False,
            "mvp": False, "goals": 0, "assists": 0}
    base.update(kw)
    return base


def make(items=None, with_sync=True):
    repo = FakeTourRepo(items)
    sync = RecordingSync() if with_sync else None
    return TourService(repo, S3Stub(), notifier=None, participation_sync=sync), repo, sync


def test_create_mirrors_the_new_tour():
    svc, repo, sync = make()
    svc.create(PutTour(id="tour_9", name="Nuevo", bookers={"u1": booker()}), "acc1")
    before, after = sync.calls[0]
    assert before is None and after["id"] == "tour_9" and "u1" in after["bookers"]


def test_update_attributes_with_bookers_mirrors_before_and_after():
    svc, repo, sync = make([tour({"u1": booker()})])
    svc.update_attributes("tour_1", "acc1", bookers={"u1": booker(), "u2": booker("u2")})
    before, after = sync.calls[0]
    assert set(before["bookers"]) == {"u1"} and set(after["bookers"]) == {"u1", "u2"}
    assert after["tour_name"] == "Partido"  # stored form: not yet mapped to the API shape


def test_update_attributes_without_bookers_still_passes_both_versions_but_changes_none():
    svc, repo, sync = make([tour({"u1": booker()})])
    svc.update_attributes("tour_1", "acc1", name="Renombrado")
    before, after = sync.calls[0]
    assert before["bookers"] == after["bookers"]


def test_booker_property_patch_mirrors_the_change():
    svc, repo, sync = make([tour({"u1": booker()})])
    svc.update_booker_property("tour_1", "acc1", "u1", PatchProperty(name="goals", value="2"))
    before, after = sync.calls[0]
    assert before["bookers"]["u1"]["goals"] == 0
    assert after["bookers"]["u1"]["goals"] == 2


def test_put_with_bookers_mirrors():
    svc, repo, sync = make([tour({"u1": booker()})])
    svc.update("tour_1", "acc1", PutTour(name="Partido", bookers={}))
    before, after = sync.calls[0]
    assert set(before["bookers"]) == {"u1"} and after["bookers"] == {}


def test_delete_mirrors_the_removal():
    svc, repo, sync = make([tour({"u1": booker()})])
    svc.delete("tour_1", "acc1")
    before, after = sync.calls[0]
    assert before["id"] == "tour_1" and after is None
    assert "tour_1" not in repo.items


def test_without_a_mirror_nothing_changes():
    svc, repo, _ = make([tour({"u1": booker()})], with_sync=False)
    svc.update_booker_property("tour_1", "acc1", "u1", PatchProperty(name="goals", value="1"))
    svc.update_attributes("tour_1", "acc1", bookers={})
    svc.delete("tour_1", "acc1")
    assert repo.items == {}


def test_a_tour_that_does_not_exist_is_not_mirrored():
    svc, repo, sync = make([])
    assert svc.update_attributes("nope", "acc1", bookers={}) is None
    svc.delete("nope", "acc1")
    assert sync.calls == [] or sync.calls[0][1] is None
```

Also add a test file section for `CalendarService.participate` through the mirror (see Step 7).

- [ ] **Step 6: Implement the hooks in `TourService`** (read `api/services/tour_service.py` first; edit these methods only):
  - Constructor: `def __init__(self, repo: TourRepo, s3: S3Adapter, notifier: Notifications, participation_sync=None):` and `self._participation_sync = participation_sync`.
  - Add a private helper:

```python
    def _mirror(self, before: dict[str, Any] | None, after: dict[str, Any] | None) -> None:
        """Mirror a bookers change into Participation. Takes tours in STORED form (call it before `_map_tour`,
        which renames keys in place). Best-effort: ParticipationSync never raises."""
        if self._participation_sync is not None:
            self._participation_sync.sync(before, after)
```
  - `create`: after `self.repo.put(new_tour)` and BEFORE `return self._map_tour(new_tour)`, call `self._mirror(None, copy.deepcopy(new_tour))` (add `import copy`).
  - `update`: after `new_item = self.repo.get(...)` and the not-found check, BEFORE `return self._map_tour(new_item)`, call `self._mirror(existing, copy.deepcopy(new_item))`. (`existing` was fetched earlier and is not mapped on this path; pass it as is.)
  - `update_attributes`: same placement: after the not-found check on `new_item`, BEFORE mapping, `self._mirror(existing, copy.deepcopy(new_item))`.
  - `update_booker_property`: before mutating, `before = copy.deepcopy(existing)`; after `self.repo.update(...)`, call `self._mirror(before, {**existing, "bookers": bookers})`; the method still returns `bookers`.
  - `delete`: `existing = self.repo.get(tour_id, account_id)`; `self.repo.delete(tour_id, account_id)`; then `if existing: self._mirror(existing, None)`.
  - In `api/di.py` add (next to the other tour wiring) and use it:

```python
def get_participation_sync():
    """The Participation mirror, or None when the table is not configured (the API then behaves as before)."""
    if not os.environ.get("PARTICIPATION_TABLE_NAME"):
        return None
    from repositories.participation_repo_ddb import ParticipationRepo
    from services.participation_sync import ParticipationSync
    return ParticipationSync(ParticipationRepo())


def get_tour_service() -> TourService:
    repo = TourRepo()
    s3 = S3Adapter()
    return TourService(repo, s3, get_notification_orchestator(), participation_sync=get_participation_sync())
```

- [ ] **Step 7: Add the `participate` tests** (in the same file `tests/test_tour_participation_hooks.py`), driving `CalendarService.participate` with a real `TourService` over the fake repo and the recording sync, to prove sign-up and withdrawal are mirrored and that a withdrawal with recorded data does NOT delete: build `CalendarService` the way `tests/services/test_calendar_participate.py` does (read that file and reuse its fakes; do not duplicate them: import them), then assert (a) sign-up: the sync receives an `after` with the new booker (`approved` True), (b) withdrawal without data: `after` no longer has the booker, (c) withdrawal with `goals=1`: `after` still has the booker and `booker_changes(before, after)` is empty.

- [ ] **Step 8: Run to verify**

Run: `/Users/juan.arevalo/repos/sportsmanage/api/.venv/bin/python -m pytest tests/test_participation_sync.py tests/test_tour_participation_hooks.py tests/services/test_calendar_participate.py -q`, then the whole suite from `api/`.
Expected: all pass; the whole suite stays green (existing tests construct `TourService(repo, s3, notifier)` positionally, which still works).

- [ ] **Step 9: Commit**

```bash
git add api/services/participation_sync.py api/services/tour_service.py api/di.py api/tests/test_participation_sync.py api/tests/test_tour_participation_hooks.py
git commit -m "feat(api): mirror Tour.bookers into Participation (best-effort, alerts to Slack on failure)"
```

---

### Task 5: Backfill and reconcile scripts

**Files:**
- Create: `api/migrations/backfill_participation.py`, `api/migrations/reconcile_participation.py`
- Test: none beyond `py_compile` (they need AWS; the logic is `core.participation`, already tested). Add a small test only if you extract logic.

**Interfaces:**
- Consumes: `core.participation.plan_backfill` / `compare` (Task 2), `ParticipationRepo` (Task 3), `ddb_session.tour_table` / `participation_table`.
- Produces: two CLI scripts. Both print the Tour and Participation table names first. `backfill_participation.py` is dry-run by default and with `--execute` only calls `create_if_absent` (never overwrites). `reconcile_participation.py` is read-only by default; with `--repair` it writes ONLY the Participation table (upsert the missing and the different from `Tour.bookers`, delete the extra) and never touches `Tour`.

- [ ] **Step 1: Write the backfill**

```python
# api/migrations/backfill_participation.py
#!/usr/bin/env python3
"""
Script: Backfill Participation from Tour.bookers

Creates one Participation per booker of every tour (id "{tour_id}#{user_id}"). Create-only: a Participation that
already exists (written by the dual-write) is never overwritten. Reads Tour, writes only Participation.
Bookers that are not a dict are listed and skipped.

Usage:
    python migrations/backfill_participation.py            # dry run
    python migrations/backfill_participation.py --execute  # apply
"""
import argparse
import os
import sys
from datetime import datetime, timezone

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.participation import plan_backfill  # noqa: E402
from repositories.ddb_session import participation_table, tour_table  # noqa: E402
from repositories.participation_repo_ddb import ParticipationRepo  # noqa: E402


def scan_all(table) -> list[dict]:
    items, start = [], None
    while True:
        kwargs = {"ExclusiveStartKey": start} if start else {}
        resp = table.scan(**kwargs)
        items.extend(resp.get("Items", []))
        start = resp.get("LastEvaluatedKey")
        if not start:
            return items


def run(execute: bool) -> None:
    tours_table = tour_table()
    print(f"Tour table: {tours_table.name}")
    print(f"Participation table: {participation_table().name}")
    tours = scan_all(tours_table)
    items, skipped = plan_backfill(tours, datetime.now(timezone.utc).isoformat())
    print(f"{len(tours)} tours, {len(items)} bookers to mirror, {len(skipped)} skipped")
    for tour_id, user_id in skipped:
        print(f"  SKIPPED malformed booker {user_id} on {tour_id}")
    if not execute:
        print("[DRY RUN] Nothing written. Run with --execute to apply.")
        return
    repo = ParticipationRepo()
    created = sum(1 for item in items if repo.create_if_absent(item))
    print(f"created {created}, already existed {len(items) - created}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill Participation from Tour.bookers (create-only)")
    parser.add_argument("--execute", action="store_true", help="Apply the change (default: dry run)")
    run(parser.parse_args().execute)


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Write the reconcile**

```python
# api/migrations/reconcile_participation.py
#!/usr/bin/env python3
"""
Script: Reconcile Participation with Tour.bookers

Compares every tour's bookers (the source of truth in step 1) with the Participation table and prints the drift:
missing, extra and different rows. Read-only by default. With --repair it writes ONLY the Participation table:
upserts the missing and different rows from the bookers and deletes the extra ones. Never touches Tour.
Exit code 1 when drift was found (and not repaired), so it can be used as a check.

Usage:
    python migrations/reconcile_participation.py            # report
    python migrations/reconcile_participation.py --repair   # fix Participation to match the bookers
"""
import argparse
import os
import sys
from datetime import datetime, timezone

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.participation import compare, from_booker  # noqa: E402
from repositories.ddb_session import participation_table, tour_table  # noqa: E402
from repositories.participation_repo_ddb import ParticipationRepo  # noqa: E402


def scan_all(table) -> list[dict]:
    items, start = [], None
    while True:
        kwargs = {"ExclusiveStartKey": start} if start else {}
        resp = table.scan(**kwargs)
        items.extend(resp.get("Items", []))
        start = resp.get("LastEvaluatedKey")
        if not start:
            return items


def run(repair: bool) -> int:
    tours_table = tour_table()
    print(f"Tour table: {tours_table.name}")
    print(f"Participation table: {participation_table().name}")
    tours = scan_all(tours_table)
    participations = scan_all(participation_table())
    drift = compare(tours, participations)
    print(f"{len(tours)} tours, {len(participations)} participations")
    print(f"missing {len(drift['missing'])}, extra {len(drift['extra'])}, different {len(drift['different'])}")
    for pid in drift["missing"][:20]:
        print(f"  MISSING   {pid}")
    for pid in drift["extra"][:20]:
        print(f"  EXTRA     {pid}")
    for pid, diff in drift["different"][:20]:
        print(f"  DIFFERENT {pid} {diff}")
    clean = not (drift["missing"] or drift["extra"] or drift["different"])
    if clean:
        print("No drift.")
        return 0
    if not repair:
        print("Drift found. Re-run with --repair to fix the Participation table (Tour is never modified).")
        return 1

    repo = ParticipationRepo()
    now = datetime.now(timezone.utc).isoformat()
    by_id = {}
    for tour in tours:
        for user_id, booker in (tour.get("bookers") or {}).items():
            if isinstance(booker, dict):
                by_id[f"{tour['id']}#{user_id}"] = (tour, user_id, booker)
    for pid in drift["missing"] + [pid for pid, _ in drift["different"]]:
        tour, user_id, booker = by_id[pid]
        repo.upsert(from_booker(tour, user_id, booker, now))
    extra_accounts = {p["id"]: p["account_id"] for p in participations}
    for pid in drift["extra"]:
        repo.delete(pid, extra_accounts[pid])
    print("Repaired. Re-run without --repair to confirm there is no drift.")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare Participation with Tour.bookers")
    parser.add_argument("--repair", action="store_true", help="Fix Participation to match the bookers")
    sys.exit(run(parser.parse_args().repair))


if __name__ == "__main__":
    main()
```

- [ ] **Step 3: Verify they compile and are not importable by mistake in tests**

Run: `/Users/juan.arevalo/repos/sportsmanage/api/.venv/bin/python -m py_compile migrations/backfill_participation.py migrations/reconcile_participation.py` from `api/` (no output = OK). Do NOT run them against AWS in this task.
Then run the whole suite once.

- [ ] **Step 4: Commit**

```bash
git add api/migrations/backfill_participation.py api/migrations/reconcile_participation.py
git commit -m "feat(api): backfill and reconcile scripts for Participation (dry run by default, create-only, repair writes only Participation)"
```

---

### Task 6: Docs

**Files:** Modify `ARCHITECTURE.md`

- [ ] **Step 1:** In the subsection added in step 0 ("Product, guards, capabilities and invitations") or a new sibling subsection right after it, add a short **Participation (step 1)** paragraph: what it is (one record per event and person, id `{tour_id}#{user_id}`, fields), that in step 1 it is a best-effort mirror of `Tour.bookers` (the source of truth) written through `TourService` hooks via `ParticipationSync`, that failures alert Slack and never fail the request, the env var `PARTICIPATION_TABLE_NAME` (feature is a no-op without it), and the two scripts (`backfill_participation.py`: dry run by default, create-only; `reconcile_participation.py`: report, `--repair` writes only Participation). State that reads still use `bookers`, and that lineup/guests/`participants`/`user_metrics` are handled in later steps. Verify each name against the code before writing it. Change nothing else.
- [ ] **Step 2: Commit** `git add ARCHITECTURE.md && git commit -m "docs: document the Participation mirror"`.

---

## Rollout (controller, after review; prod access authorized by the owner)

1. Push the branch, open the PR to `develop`, wait for CI (infra-ci runs the synth diff: expect "one new table", no owner-review warning), merge (merge commit, English closing keywords).
2. Watch Deploy Infra on dev (it also ships the API): stack `UPDATE_COMPLETE`, the `Participation` table `ACTIVE` with its three GSIs, Lambda env var present.
3. Dev: run `backfill_participation.py` (dry run, then `--execute`) and `reconcile_participation.py` (expect "No drift"), using the dev table names (the scripts print them; confirm they say `-dev-` before writing).
4. Release `develop` → `main` (merge commit). Watch Deploy Infra on prod: stack `UPDATE_COMPLETE`, `Participation` `ACTIVE`, prod Lambda `Successful`.
5. Prod backfill: confirm PITR `ENABLED` on `Tour`; dry run (read-only) and compare the counts with the Tour table; `--execute` (create-only); run `reconcile_participation.py` and expect "No drift". If drift appears from writes during the backfill window, run `--repair` (writes only Participation) and re-run the reconcile.
6. Verify prod: a quick read of the Participation count vs bookers count (reconcile output), CloudWatch logs for `participation sync failed` (expect 0), and the Slack channel for `Participation sync failed` (expect none).
7. Hand off to the next plan (shadow reads and read switch).

## Self-Review (done while writing)

- **Spec coverage (step 1, "Participation: new table; dual-write from current paths; backfill; switch reads"):** table (Task 1), dual-write (Task 4), backfill and reconcile (Task 5), docs (Task 6). The **read switch is intentionally the next plan** (shadow compare, then switch), so step 1 ships additive and verifiable first. `lineup`, guests, `participants` and `user_metrics` are deferred to event unification (recorded in Global Constraints).
- **Placeholder scan:** none; every code step has code. Task 4 step 7 refers to an existing test file's fakes by name instead of repeating them; the implementer must read it.
- **Type consistency:** `booker_changes -> (upserts, deletes)`, `plan_backfill -> (items, skipped)`, `compare -> dict(missing, extra, different)`, `ParticipationSync.sync(before, after)`, `TourService(..., participation_sync=None)`, `ParticipationRepo` method names match across tasks, tests and scripts.
- **Known limits:** the mirror can drift if a write fails (alerted, repaired by reconcile); `Tour.bookers` whole-map lost updates remain until reads/writes move to Participation; a prod Lambda cold start is unaffected (no new import-time AWS calls: the repo is built lazily in `get_participation_sync`).
