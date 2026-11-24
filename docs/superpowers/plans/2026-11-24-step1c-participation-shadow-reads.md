# Step 1c: Participation shadow reads, then the read switch

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the five server-side readers of per-person attendance and stats able to read from `Participation` instead of `Tour.bookers`, behind a mode switch, with a shadow mode that computes both, serves `bookers`, and alerts Slack only when the two persistently disagree.

**Architecture:** The readers keep their exact computation. Only the SOURCE of `bookers` changes: a pure function rebuilds booker-shaped dicts from `Participation` rows and returns copies of the tours with those bookers, so the unchanged computation runs on either source. A small `ParticipationReads` service owns the mode (`off` | `shadow` | `on`), the shadow comparison (order-insensitive, throttled, alert only on a mismatch confirmed by a second check) and the fallback to `bookers` if the Participation path fails. Each reader's computation is moved verbatim into a private function that takes the tours.

**Tech Stack:** Python 3.12, FastAPI, boto3 DynamoDB resource, moto, pytest. Tests run from `api/` with `/Users/juan.arevalo/repos/sportsmanage/api/.venv/bin/python -m pytest tests -q`.

**Spec:** `docs/superpowers/specs/2026-11-23-entity-rearchitecture-design.md` (migration step 1: "switch votations and analytics to it"). Predecessor: `docs/superpowers/plans/2026-11-24-step1-participation-mirror.md` (table, mirror, backfill; live in prod and verified with no drift).

## The readers (all read `bookers` of tours today)

| Reader | Where | Needs |
|---|---|---|
| `get_assists_stats` | `api/services/user_service.py` | per-user attended/late counts per event type |
| `get_workspace_assists_stats` | `api/services/user_service.py` | same for every active user of a workspace |
| `get_top_goals_and_assists` | `api/services/user_service.py` | goals/assists/name per booker across tours |
| `VotationService.preview_candidates` | `api/services/votation_service.py` | attended, goals, assists, mvp per player over a date window of training and match tours (raw tour items) |
| `PublicClubService._tour_stats` | `api/services/public_club_service.py` | counts only: `len(bookers)` and `approved is True` (unauthenticated endpoint; nothing person-level may leave the module) |

## Global Constraints

- **No API shape or behavior change** while `PARTICIPATION_READS` is `off` or `shadow`: the response always comes from `Tour.bookers`. Only `on` serves from `Participation`.
- **Computation is moved, not rewritten.** Each reader's logic goes into a private function taking `tours`, byte-for-byte the same statements; the public method loads the tours and calls it through the reads helper.
- **The Participation path can never break a request:** any exception while computing from `Participation` is logged, alerted (rate-limited) and the result falls back to `Tour.bookers`. When the table or the helper is not configured (`participation_reads is None`) the readers behave exactly as today.
- **Shadow is cheap and quiet:** at most one comparison per (label, account) per 120 s per warm container; a mismatch alerts only when the SAME (label, account) mismatches again on the next check (the account index is eventually consistent, so one mismatch right after an edit is expected); mismatch alerts are rate-limited to one per hour and carry NO player names (label, account id, result sizes, number of differing items).
- **Modes:** env `PARTICIPATION_READS` = `off` | `shadow` | `on`, case-insensitive; unset or any other value means `shadow` (the safe default).
- **Order-insensitive comparison:** ties in the sorted outputs (top scorers, votation candidates) have arbitrary order; compare lists as multisets of canonical JSON (Decimal normalized).
- **Public endpoint privacy:** the public club overview keeps returning counters only; the Participation rows (with names) are read in memory only to be counted, never copied into the response, and never into an alert.
- **Booker reconstruction:** from a Participation: `id`=user_id, `name`, `avatarUrl`=None, `approved`=attended, `late`, `yellowCard`, `redCard`, `mvp`, `goals`, `assists`; bookers ordered by user id for determinism; a tour with no Participation rows gets `{}`.
- **Commit rules:** repo-local git identity is the `juandavid9611` noreply address (do not change it); every commit message ends with a blank line and a `Co-Authored-By:` line naming the model that wrote it; PR descriptions end with `🤖 Generated with [Claude Code](https://claude.com/claude-code)`; code and comments in English; Spanish for Daniel-facing text.
- **Prod access (owner authorized 2026-11-24):** no prod data writes in this step; reads only through the deployed API and logs.

## Review Focus

1. In `off` mode and with no helper configured, every reader returns exactly what it returned before (Task 3).
2. A Participation path failure (repo raises, malformed row) never fails the request; it falls back to `bookers` and alerts (Tasks 2, 3).
3. Shadow serves `bookers` even when `Participation` disagrees, and a single mismatch does not alert; two consecutive mismatches do, once per hour (Task 2).
4. The comparison ignores list order and Decimal-vs-int differences but catches a changed value (Task 2).
5. A tour with no Participation rows, a user present in only one source, and a booker with missing fields do not crash the reconstruction (Task 1).
6. The public overview response never contains booker-level data, and the alert carries no names (Tasks 2, 3).
7. `on` mode really serves `Participation` (a test where the two sources differ) and `off` does not touch the repo (Task 3).

## File Structure

| File | Responsibility |
|---|---|
| `api/core/participation.py` (modify) | pure: `booker_from_participation`, `bookers_by_event`, `with_participation_bookers` |
| `api/services/participation_reads.py` (create) | `reads_mode()`, `canonical()`, `ParticipationReads` (modes, shadow, throttle, fallback, alerts) |
| `api/services/user_service.py` (modify) | three readers through the helper |
| `api/services/votation_service.py` (modify) | `preview_candidates` through the helper |
| `api/services/public_club_service.py` (modify) | `_tour_stats` through the helper |
| `api/di.py` (modify) | `get_participation_reads()` and its injection into the three services |
| `ARCHITECTURE.md` (modify) | modes, shadow rules, rollout and the off switch |
| `api/tests/test_participation_reads_core.py`, `api/tests/test_participation_reads.py`, `api/tests/test_participation_reader_wiring.py` (create) | tests |

---

### Task 1: Pure reconstruction in `core/participation.py`

**Files:** Modify `api/core/participation.py`; Test: `api/tests/test_participation_reads_core.py`

**Interfaces:**
- Consumes: `participation_core` (existing).
- Produces: `booker_from_participation(item) -> dict`, `bookers_by_event(participations) -> dict[str, dict[str, dict]]`, `with_participation_bookers(tours, participations) -> list[dict]`.

- [ ] **Step 1: Write the failing tests**

```python
# api/tests/test_participation_reads_core.py
from decimal import Decimal

from core.participation import (
    booker_from_participation, bookers_by_event, from_booker, with_participation_bookers,
)

NOW = "2026-11-24T10:00:00"
TOUR = {"id": "tour_1", "account_id": "acc1"}


def row(user_id="u1", tour=TOUR, **booker):
    base = {"name": "Ana", "approved": True}
    base.update(booker)
    return from_booker(tour, user_id, base, NOW)


def test_booker_shape_matches_what_the_readers_use():
    item = row(goals=2, assists=1, mvp=True, late=True, yellowCard=True)
    assert booker_from_participation(item) == {
        "id": "u1", "name": "Ana", "avatarUrl": None, "approved": True, "late": True,
        "yellowCard": True, "redCard": False, "mvp": True, "goals": 2, "assists": 1,
    }


def test_missing_fields_and_decimals_do_not_crash():
    item = {"id": "tour_1#u9", "event_id": "tour_1", "user_id": "u9", "goals": Decimal("3")}
    assert booker_from_participation(item) == {
        "id": "u9", "name": None, "avatarUrl": None, "approved": False, "late": False,
        "yellowCard": False, "redCard": False, "mvp": False, "goals": 3, "assists": 0,
    }


def test_bookers_are_grouped_by_event_and_ordered_by_user_id():
    rows = [row("u2"), row("u1"), row("u1", tour={"id": "tour_2", "account_id": "acc1"})]
    grouped = bookers_by_event(rows)
    assert list(grouped["tour_1"]) == ["u1", "u2"]
    assert list(grouped["tour_2"]) == ["u1"]


def test_rows_without_event_or_user_are_ignored():
    assert bookers_by_event([{"id": "x"}, {"id": "y", "event_id": "t"}, {"id": "z", "user_id": "u"}]) == {}


def test_tours_get_participation_bookers_and_inputs_are_not_mutated():
    tours = [{"id": "tour_1", "bookers": {"old": {"id": "old"}}, "x": 1}, {"id": "tour_2", "bookers": {"a": {}}}]
    result = with_participation_bookers(tours, [row("u1")])
    assert list(result[0]["bookers"]) == ["u1"] and result[0]["x"] == 1
    assert result[1]["bookers"] == {}          # a tour with no Participation rows
    assert tours[0]["bookers"] == {"old": {"id": "old"}}   # the input is untouched
    assert result[0] is not tours[0]


def test_a_tour_without_an_id_gets_empty_bookers():
    assert with_participation_bookers([{"name": "x"}], [row("u1")]) == [{"name": "x", "bookers": {}}]
```

- [ ] **Step 2: Run to verify it fails** (`ImportError: cannot import name 'booker_from_participation'`).
- [ ] **Step 3: Implement.** Append to `api/core/participation.py`:

```python
def booker_from_participation(item: dict[str, Any]) -> dict[str, Any]:
    """A booker-shaped dict (the keys the readers use) rebuilt from a stored Participation."""
    core = participation_core(item)
    return {
        "id": item.get("user_id"),
        "name": item.get("name"),
        "avatarUrl": None,
        "approved": core["attended"],
        "late": core["late"],
        "yellowCard": core["yellow_card"],
        "redCard": core["red_card"],
        "mvp": core["mvp"],
        "goals": core["goals"],
        "assists": core["assists"],
    }


def bookers_by_event(participations: Iterable[dict[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    """`{event_id: {user_id: booker}}`, each event's bookers ordered by user id so results are deterministic."""
    grouped: dict[str, dict[str, dict[str, Any]]] = {}
    ordered = sorted(participations, key=lambda p: (str(p.get("event_id") or ""), str(p.get("user_id") or "")))
    for item in ordered:
        event_id, user_id = item.get("event_id"), item.get("user_id")
        if not event_id or not user_id:
            continue
        grouped.setdefault(event_id, {})[user_id] = booker_from_participation(item)
    return grouped


def with_participation_bookers(tours: Iterable[dict[str, Any]],
                               participations: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Copies of the tours whose `bookers` come from Participation (a tour with no rows gets `{}`).
    The input tours are never mutated."""
    by_event = bookers_by_event(participations)
    return [{**tour, "bookers": by_event.get(tour.get("id"), {})} for tour in tours]
```

- [ ] **Step 4: Run to verify it passes** (the new file, then `tests/test_participation_core.py`).
- [ ] **Step 5: Commit** `git add api/core/participation.py api/tests/test_participation_reads_core.py && git commit -m "feat(api): rebuild booker-shaped data from Participation (pure)"`.

---

### Task 2: `ParticipationReads` (modes, shadow, throttle, fallback)

**Files:** Create `api/services/participation_reads.py`; Test: `api/tests/test_participation_reads.py`

**Interfaces:**
- Consumes: `core.participation.with_participation_bookers`; a repo with `list_by_account(account_id) -> list[dict]` (`ParticipationRepo`); `utils.slack_alerts.alert_with_stack` (keywords `title, detail_fields, stack, level, suppress_sec`).
- Produces: `reads_mode() -> str` (`"off" | "shadow" | "on"`, default `"shadow"`), `canonical(value)`, `ParticipationReads(repo, *, mode=reads_mode, alert=alert_with_stack, clock=time.time, shadow_interval_sec=120)` with `read(label, account_id, tours, compute) -> Any` where `compute(tours)` is a pure function of the tours.

- [ ] **Step 1: Write the failing tests**

```python
# api/tests/test_participation_reads.py
from decimal import Decimal

import pytest

from core.participation import from_booker
from services.participation_reads import ParticipationReads, canonical, reads_mode

NOW = "2026-11-24T10:00:00"


class Repo:
    def __init__(self, rows=None, fail=False):
        self.rows, self.fail, self.calls = rows or [], fail, 0

    def list_by_account(self, account_id):
        self.calls += 1
        if self.fail:
            raise RuntimeError("dynamo down")
        return list(self.rows)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def total_goals(tours):
    return sum(int(b.get("goals") or 0) for t in tours for b in t["bookers"].values())


def tours(goals):
    return [{"id": "tour_1", "bookers": {"u1": {"id": "u1", "goals": goals}}}]


def rows(goals):
    return [from_booker({"id": "tour_1", "account_id": "acc1"}, "u1", {"name": "Ana", "goals": goals}, NOW)]


def make(mode, repo, clock=None, alerts=None):
    alerts = alerts if alerts is not None else []
    return ParticipationReads(repo, mode=lambda: mode, alert=lambda **kw: alerts.append(kw),
                              clock=clock or Clock()), alerts


def test_mode_defaults_to_shadow_and_ignores_garbage(monkeypatch):
    monkeypatch.delenv("PARTICIPATION_READS", raising=False)
    assert reads_mode() == "shadow"
    for raw, expected in (("OFF", "off"), (" on ", "on"), ("shadow", "shadow"), ("nonsense", "shadow"), ("", "shadow")):
        monkeypatch.setenv("PARTICIPATION_READS", raw)
        assert reads_mode() == expected


def test_canonical_ignores_list_order_and_decimal_type():
    assert canonical([{"a": Decimal("2")}, {"a": 1}]) == canonical([{"a": 1}, {"a": 2}])
    assert canonical([{"a": 1}]) != canonical([{"a": 2}])
    assert canonical({"x": [3, 1, 2]}) == canonical({"x": [1, 2, 3]})


def test_off_never_touches_the_repo():
    repo = Repo(fail=True)
    reads, alerts = make("off", repo)
    assert reads.read("t", "acc1", tours(5), total_goals) == 5
    assert repo.calls == 0 and alerts == []


def test_on_serves_participation_even_when_bookers_differ():
    reads, _ = make("on", Repo(rows(9)))
    assert reads.read("t", "acc1", tours(5), total_goals) == 9


def test_on_falls_back_to_bookers_and_alerts_when_the_repo_fails():
    reads, alerts = make("on", Repo(fail=True))
    assert reads.read("t", "acc1", tours(5), total_goals) == 5
    assert len(alerts) == 1 and alerts[0]["level"] == "error"


def test_shadow_serves_bookers_even_when_participation_differs():
    reads, _ = make("shadow", Repo(rows(9)))
    assert reads.read("t", "acc1", tours(5), total_goals) == 5


def test_shadow_does_not_alert_when_both_agree():
    reads, alerts = make("shadow", Repo(rows(5)))
    assert reads.read("t", "acc1", tours(5), total_goals) == 5
    assert alerts == []


def test_a_single_mismatch_does_not_alert_but_a_confirmed_one_does_once():
    clock = Clock()
    reads, alerts = make("shadow", Repo(rows(9)), clock)
    reads.read("t", "acc1", tours(5), total_goals)
    assert alerts == []                       # first mismatch: maybe the index is still catching up
    reads.read("t", "acc1", tours(5), total_goals)
    assert alerts == []                       # inside the 120 s throttle: no new comparison
    clock.now += 121
    reads.read("t", "acc1", tours(5), total_goals)
    assert len(alerts) == 1                   # confirmed by the second comparison
    assert alerts[0]["level"] == "warning" and alerts[0]["suppress_sec"] == 3600
    assert alerts[0]["detail_fields"]["label"] == "t" and alerts[0]["detail_fields"]["account_id"] == "acc1"


def test_a_mismatch_that_clears_resets_the_suspicion():
    clock = Clock()
    repo = Repo(rows(9))
    reads, alerts = make("shadow", repo, clock)
    reads.read("t", "acc1", tours(5), total_goals)       # mismatch (suspect)
    repo.rows = rows(5)
    clock.now += 121
    reads.read("t", "acc1", tours(5), total_goals)       # agrees: suspicion cleared
    repo.rows = rows(9)
    clock.now += 121
    reads.read("t", "acc1", tours(5), total_goals)       # mismatch again: only a first one
    assert alerts == []


def test_shadow_throttles_the_comparison_per_label_and_account():
    clock = Clock()
    repo = Repo(rows(5))
    reads, _ = make("shadow", repo, clock)
    reads.read("t", "acc1", tours(5), total_goals)
    reads.read("t", "acc1", tours(5), total_goals)
    assert repo.calls == 1
    reads.read("other", "acc1", tours(5), total_goals)
    reads.read("t", "acc2", tours(5), total_goals)
    assert repo.calls == 3


def test_shadow_failure_never_changes_the_result_and_alerts():
    reads, alerts = make("shadow", Repo(fail=True))
    assert reads.read("t", "acc1", tours(5), total_goals) == 5
    assert len(alerts) == 1


def test_a_failing_alert_never_raises():
    def broken(**kw):
        raise RuntimeError("slack down")
    reads = ParticipationReads(Repo(fail=True), mode=lambda: "shadow", alert=broken, clock=Clock())
    assert reads.read("t", "acc1", tours(5), total_goals) == 5


def test_alert_details_carry_no_player_names():
    clock = Clock()
    reads, alerts = make("shadow", Repo(rows(9)), clock)
    for _ in range(2):
        reads.read("t", "acc1", [{"id": "tour_1", "bookers": {"u1": {"id": "u1", "name": "SECRET NAME", "goals": 5}}}],
                   lambda ts: [{"name": b.get("name"), "g": b.get("goals")} for t in ts for b in t["bookers"].values()])
        clock.now += 121
    assert alerts and "SECRET NAME" not in str(alerts) and "Ana" not in str(alerts)
```

- [ ] **Step 2: Run to verify it fails** (`ModuleNotFoundError: services.participation_reads`).
- [ ] **Step 3: Implement**

```python
# api/services/participation_reads.py
"""Where per-person attendance and stats are read from: `Tour.bookers`, `Participation`, or both compared (shadow).

PARTICIPATION_READS = off | shadow | on (unset or anything else means shadow).
  off     read Tour.bookers only (Participation untouched)
  shadow  compute from both, SERVE Tour.bookers, alert Slack when they persistently disagree
  on      serve Participation (falls back to Tour.bookers if that path fails)
The computation is always the reader's own, unchanged; only the source of `bookers` differs.
"""
import json
import logging
import os
import time
import traceback
from decimal import Decimal
from typing import Any, Callable

from core.participation import with_participation_bookers
from utils.slack_alerts import alert_with_stack

logger = logging.getLogger(__name__)

MODES = ("off", "shadow", "on")
DEFAULT_MODE = "shadow"
_MISMATCH_SUPPRESS_SEC = 3600
_ERROR_SUPPRESS_SEC = 900


def reads_mode() -> str:
    raw = os.environ.get("PARTICIPATION_READS", "").strip().lower()
    return raw if raw in MODES else DEFAULT_MODE


def canonical(value: Any) -> Any:
    """A form in which equal results compare equal: dict key order, list order and Decimal-vs-int do not matter."""
    if isinstance(value, dict):
        return {str(k): canonical(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    if isinstance(value, (list, tuple)):
        items = [canonical(v) for v in value]
        return sorted(items, key=lambda v: json.dumps(v, sort_keys=True, default=str))
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    return value


def _size(value: Any) -> int:
    return len(value) if isinstance(value, (list, tuple, dict)) else 1


class ParticipationReads:
    def __init__(self, repo, *, mode: Callable[[], str] = reads_mode, alert: Callable[..., Any] = alert_with_stack,
                 clock: Callable[[], float] = time.time, shadow_interval_sec: int = 120) -> None:
        self._repo = repo
        self._mode = mode
        self._alert = alert
        self._clock = clock
        self._interval = shadow_interval_sec
        self._last_check: dict[tuple[str, str], float] = {}
        self._suspect: dict[tuple[str, str], float] = {}

    def read(self, label: str, account_id: str, tours: list[dict[str, Any]],
             compute: Callable[[list[dict[str, Any]]], Any]) -> Any:
        mode = self._mode()
        if mode == "off":
            return compute(tours)
        if mode == "on":
            try:
                return compute(self._participation_tours(account_id, tours))
            except Exception as exc:  # noqa: BLE001 - never break the reader
                self._report_error(label, account_id, exc)
                return compute(tours)
        primary = compute(tours)
        self._shadow(label, account_id, tours, compute, primary)
        return primary

    def _participation_tours(self, account_id: str, tours: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return with_participation_bookers(tours, self._repo.list_by_account(account_id))

    def _shadow(self, label, account_id, tours, compute, primary) -> None:
        key = (label, account_id)
        now = self._clock()
        if now - self._last_check.get(key, float("-inf")) < self._interval:
            return
        self._last_check[key] = now
        try:
            alternative = compute(self._participation_tours(account_id, tours))
        except Exception as exc:  # noqa: BLE001
            self._report_error(label, account_id, exc)
            return
        if canonical(alternative) == canonical(primary):
            self._suspect.pop(key, None)
            return
        if key not in self._suspect:
            # The account index is eventually consistent: one mismatch right after an edit is expected.
            self._suspect[key] = now
            logger.info("participation read differs (first sighting) label=%s account=%s", label, account_id)
            return
        logger.warning("participation read mismatch label=%s account=%s", label, account_id)
        self._safe_alert(
            title="Participation read mismatch",
            detail_fields={
                "label": label, "account_id": account_id,
                "bookers_size": _size(primary), "participation_size": _size(alternative),
            },
            stack="", level="warning", suppress_sec=_MISMATCH_SUPPRESS_SEC,
        )

    def _report_error(self, label: str, account_id: str, exc: Exception) -> None:
        logger.warning("participation read failed label=%s account=%s", label, account_id, exc_info=True)
        self._safe_alert(
            title="Participation read failed",
            detail_fields={"label": label, "account_id": account_id, "error": f"{type(exc).__name__}: {exc}"},
            stack=traceback.format_exc(), level="error", suppress_sec=_ERROR_SUPPRESS_SEC,
        )

    def _safe_alert(self, **kwargs: Any) -> None:
        try:
            self._alert(**kwargs)
        except Exception:  # noqa: BLE001
            logger.warning("participation reads Slack alert failed", exc_info=True)
```

- [ ] **Step 4: Run to verify it passes** (`tests/test_participation_reads.py`, 13 tests).
- [ ] **Step 5: Commit** `git add api/services/participation_reads.py api/tests/test_participation_reads.py && git commit -m "feat(api): ParticipationReads (off/shadow/on, throttled shadow compare, safe fallback)"`.

---

### Task 3: Put the five readers behind it

**Files:** Modify `api/services/user_service.py`, `api/services/votation_service.py`, `api/services/public_club_service.py`, `api/di.py`; Test: `api/tests/test_participation_reader_wiring.py`

**Interfaces:**
- Consumes: `ParticipationReads.read(label, account_id, tours, compute)` (Task 2).
- Produces: `UserService(..., participation_reads=None)`, `VotationService(..., participation_reads=None)`, `PublicClubService(..., participation_reads=None)` (keyword, last); `di.get_participation_reads() -> ParticipationReads | None`.

- [ ] **Step 1: Read the three services and their existing tests/fakes** (`tests/users/`, `tests/services/test_public_club_service.py`, any votation test) so the new tests reuse their fakes.

- [ ] **Step 2: Write the failing tests** (`api/tests/test_participation_reader_wiring.py`). For EACH reader build the service with fakes (no AWS), and a real `ParticipationReads` over a fake repo (`list_by_account`) with an injected `mode`:
  1. **parity:** the same people and stats in `Tour.bookers` and in Participation rows (build rows with `core.participation.from_booker`) -> identical results in `off`, `shadow` and `on`;
  2. **off/None changes nothing:** with `participation_reads=None` the result equals the previous behavior, and with mode `off` a repo that raises is never called;
  3. **on really serves Participation:** make the two sources differ (for example an extra goal only in Participation) and assert `on` returns the Participation-based value while `shadow` and `off` return the `bookers`-based one;
  4. **failure falls back:** in `on`, a repo that raises still returns the `bookers`-based result.
  Reader specifics: `get_assists_stats(user_id, account_id, workspace_id)` (monkeypatch `service.get` to return a user), `get_workspace_assists_stats`, `get_top_goals_and_assists` (these use `tour_svc.list_tours` and `list_users`: fake both), `VotationService.preview_candidates` (fake `tour_repo.list_filtered(account_id, group=..., tour_type=...)` returning raw items with `id`, `event_type`, `available`, `bookers`), `PublicClubService._tour_stats(tours, now)` or `get_overview` through its existing fakes (assert the response never contains a booker name or id). See them fail first (the services do not take `participation_reads` yet).

- [ ] **Step 3: Implement.**
  - **UserService:** add the keyword `participation_reads=None` to `__init__` (store as `self._participation_reads`) and a helper:

```python
    def _read_tours(self, label: str, account_id: str, tours: list[dict[str, Any]], compute):
        """Run a reader's computation on the tours' bookers, from Tour.bookers or Participation (see ParticipationReads)."""
        if self._participation_reads is None:
            return compute(tours)
        return self._participation_reads.read(label, account_id, tours, compute)
```

  For `get_assists_stats`, `get_workspace_assists_stats` and `get_top_goals_and_assists`: keep everything before and after the computation as it is (user lookup, `list_users`, loading tours with `self.tour_svc.list_tours(...)`), MOVE the computation that iterates over the tours (the statements that read `bookers`, and the response building) VERBATIM into a private method that takes the tours (for example `_assists_stats_from(self, user_id, items)`, `_workspace_assists_stats_from(self, users, tours)`, `_top_goals_from(self, users_by_id, items)`), and return `self._read_tours("assists_stats", account_id, items, lambda tours: self._assists_stats_from(user_id, tours))` (labels: `assists_stats`, `workspace_assists_stats`, `top_goals_and_assists`). Do not change a single statement of the computation.
  - **VotationService:** add `participation_reads=None`; in `preview_candidates` keep the window computation and the early `return []` semantics identical: load `training_tours` and `match_tours` as today, then run everything after loading (window filtering, the `if not window_tours: return []`, the player map and the candidates) VERBATIM inside a private `_candidates_from(tours, window_start, window_end, min_pct)` that splits `tours` back into training and match by `event_type`, and call it through the helper with `training_tours + match_tours` (label `votation_preview`).
  - **PublicClubService:** add `participation_reads=None`; in `_build` replace `match_stats = self._tour_stats(tours, now)` with a call through the helper (label `public_tour_stats`, `compute=lambda t: self._tour_stats(t, now)`); `_tour_stats` itself is untouched. The Participation rows stay in memory only; the response must not change shape.
  - **DI:** add

```python
def get_participation_reads():
    """Reads of attendance/stats through Participation (shadow by default), or None when the table is not configured."""
    if not os.environ.get("PARTICIPATION_TABLE_NAME"):
        return None
    try:
        from repositories.participation_repo_ddb import ParticipationRepo
        from services.participation_reads import ParticipationReads
        return ParticipationReads(ParticipationRepo())
    except Exception:
        logging.getLogger(__name__).warning("participation reads disabled: could not be built", exc_info=True)
        return None
```

  and pass `participation_reads=get_participation_reads()` in `get_user_service`, `get_votation_service` and `get_public_club_service` (read how `get_participation_sync` is written in `di.py` and match its style; `get_public_club_service` is a process-wide singleton, so the helper's in-memory state survives warm invocations, which is what the throttle wants).
- [ ] **Step 4: Run** the new file, the existing tests of the three services (they must pass untouched), then the whole API suite.
- [ ] **Step 5: Commit** `git add api/services/user_service.py api/services/votation_service.py api/services/public_club_service.py api/di.py api/tests/test_participation_reader_wiring.py && git commit -m "feat(api): readers of attendance and stats can read Participation (off/shadow/on)"`.

---

### Task 4: Docs

**Files:** Modify `ARCHITECTURE.md` (the Participation subsection only)

- [ ] **Step 1:** Add a short "Reads (step 1c)" paragraph: the five readers, the three modes and the env var `PARTICIPATION_READS` (unset = shadow), what shadow does (computes both, serves `bookers`, throttled to once per 120 s per label and account per warm container, alerts Slack only on a mismatch confirmed by a second comparison, at most once per hour, no player names), the fallback to `bookers` when the Participation path fails, that `off` is the switch to stop the shadow work (set the env var on the API Lambda; the next CDK deploy restores the default) and `on` serves Participation; and the precondition for `on`: the reconcile shows no drift and the shadow has been quiet with real traffic. Verify every name against the code. Change nothing else.
- [ ] **Step 2: Commit** `git add ARCHITECTURE.md && git commit -m "docs: document the Participation read modes"`.

---

## Rollout (controller)

1. Push, PR to `develop`, CI, merge. Deploy API on dev (API-only: no infra change, so the gate may run the API deploy). Shadow is the default, so dev starts comparing as soon as the analytics endpoints get traffic.
2. Release `develop` → `main`; prod Deploy API. Check the Lambda `Successful`, the CloudWatch logs for `participation read` lines and Slack for `Participation read mismatch` / `Participation read failed`. Run the prod reconcile (`reconcile_participation.py`, both prod table names exported) to confirm no drift.
3. When the shadow has run with real traffic (logs show checks) and stayed quiet, flip the default to `on`: a small PR changing `DEFAULT_MODE` to `"on"` (and its test), CI, merge, release, verify. Keep `PARTICIPATION_READS=off`/`shadow` as the documented way back (an env change on the Lambda, no code deploy).

## Self-Review (done while writing)

- **Spec coverage:** "switch votations and analytics to it" (reads move to Participation via the mode switch); the public overview is included because it reads bookers too. The writes still go to `Tour.bookers` first (source of truth) until event unification.
- **Placeholders:** none; code is given for the new modules and tests; the three service edits are specified as verbatim moves plus one call, which is deliberate (the existing computation must not change).
- **Consistency:** `ParticipationReads.read(label, account_id, tours, compute)`, `with_participation_bookers(tours, participations)`, and the mode names match across tasks and tests.
- **Known limits:** whole-map lost updates on `bookers` (reconcile drift) can make shadow report a persistent mismatch for an account until `--repair` is run; that is the intended signal. The shadow adds one `account_id_index` query per label per account per two minutes per warm container.
