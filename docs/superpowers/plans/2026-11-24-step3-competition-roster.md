# Step 3: Competition and RosterEntry (domain alias, finance subject contract, lineups into Participation)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make "Competition" and "RosterEntry" the club's names for what is stored today as `ClubTournament` and `ClubRosterEntry`, give finance (step 4) a stable, tenant-checked way to point a charge at a competition, and move the per-person facts that live on `ClubMatch.lineup` (call-up, starter or sub, minutes, and the stats recorded there) into `Participation` as a mirror, so the pillars can read minutes and the matches that have no tour.

**Architecture:** No table rename and no data move for competitions and roster entries: the 4 competitions and 89 roster rows keep their ids and attributes, and `/club-tournaments` keeps serving the web. A pure `core/competition.py` defines the domain view and the subject key (`competition#<id>`); `CompetitionService` answers account-wide "what is this competition" for finance. Lineups are mirrored into `Participation` rows with `source = "lineup"`, one per lineup entry, keyed by the MATCH (`lineup#<match id>#<roster entry id>`) and carrying the match's current `event_id` (step 2's rule). Before any such row exists, every booker reader, the step-1 reconcile and the tour-delete cascade learn to ignore non-booker rows.

**Tech Stack:** Python 3.12, FastAPI, boto3, moto (`finance_db`), AWS CDK, pytest. Tests run from `api/` with `/Users/juan.arevalo/repos/sportsmanage/api/.venv/bin/python -m pytest tests -q`.

**Spec:** `docs/superpowers/specs/2026-11-23-entity-rearchitecture-design.md`, 4.2 (`Competition`, `RosterEntry`, `Participation` holds call-up), 4.4 (finance `subject`), 6 (step 3), 9 ("the club's record is Competition"). Depends on: `2026-11-24-step2-event-unification.md` (Phase 3C only).

**Verification of this plan:** the code below was applied on top of the step 2 plan's code in a scratch copy of `develop` @ `189cc98` and run: 1039 → 1053 (3A) → 1058 (3B) → 1076 (3C) passed, 6 skipped; the fixture sync test passes; `tools/synth_diff.py` for 3C reports "Changed 1: `Participation` (new GSI match_index), Result: OK" for dev and prod.

## Order and why (the owner allowed reordering)

| Phase | Depends on | When |
|---|---|---|
| **3A** Competition/RosterEntry alias + subject contract | nothing | now, before or in parallel with step 2 (tiny, unblocks the step 4 design) |
| **3B** booker readers ignore non-booker Participation rows | nothing | any time; MUST be live before 3C writes a row |
| **3C** lineups → Participation (infra GSI, mirror, scripts, switch) | step 2 Phases 2B and 2C live (the Event mirror and its backfill), 3B live | after step 2C; before or after 2D |

Why not "step 3 before step 2" as a whole: competitions and roster entries need no move (3A has no dependency), but lineups do. A lineup row needs the event id of its match, and a match with no calendar event has no event id until step 2 defines `cm_<match id>`; when a match is linked or unlinked its event id changes, which only the step 2 resolver knows. Why not fold lineups into step 2: step 2 is already the riskiest step, and lineups are per-person data whose readers (minutes, match-only stats) are pillar work; keeping them in 3C keeps each release small and stoppable.

## Facts verified in code (develop @ 189cc98, 2026-11-24)

1. **ClubTournament** (`services/club_tournament_service.py`, table `ClubTournament`, `account_id_index` only): `id` (uuid hex), `account_id`, `workspace_id`, `name`, `category`, `created_at`, `updated_at`. Listed per workspace (`list_by_workspace` = account query + workspace filter); there is no account-wide list. Delete cascades to matches (clearing calendar links) and roster.
2. **ClubRosterEntry** (table `ClubRosterEntry`, GSIs `tournament_index (tournament_id, id)`, `user_id_index (user_id, id)` sparse): `id`, `account_id`, `workspace_id`, `tournament_id`, `number`, `position`, and either `user_id` or `guest_name` (never both; guests must not carry `user_id` because it keys the sparse GSI).
3. **ClubMatch.lineup** = `{"entries": [...], "saved_at"}`; each entry: `roster_entry_id`, `called_up`, `status` (`titular` | `suplente` | ""), `minutes`, and the stats `goals`, `assists`, `mvp`, `late`, `yellow_card`, `red_card` (snake_case stored; camelCase on the wire). Stats are written one field at a time with a guarded `SET lineup.entries[i].field` (`set_lineup_entry_field`); a lineup save never overwrites stats (`validate_lineup`). `remove_roster_entry` strips the entry from every saved lineup of the tournament.
4. **Two stat copies for a linked match:** a match linked to a calendar event that has a tour has goals/cards in `Tour.bookers` (mirrored into Participation, read by every analytics reader and the insights) AND in `ClubMatch.lineup` (read only by the web, `actions/engagement.js computeCompromisoStats`). Nothing server-side reads lineup stats. Matches with no calendar event (or whose event has no tour) have their stats ONLY in the lineup, and are invisible to the insights today.
5. **Finance today:** `FinanceTournament` (ids `ftn_<hex>`, `workspace_id` optional, `start_date`, `end_date`, `status`, budget `lines`) is unrelated to ClubTournament; charges (`PaymentRequest.tournament_id`) and expenses (`Expense.tournament_id`, `tournament_line_id`) point at FinanceTournament ids through sparse `tournament_id_index` GSIs. Spec 4.4: step 4 replaces `tournament_id` with a generic `subject` and merges FinanceTournament into Competition plus Budget.
6. **Participation readers** (from step 1/1c): `core/participation.bookers_by_event` (shadow reads), `compare`/`plan_repair` (reconcile), `ParticipationRepo.delete_by_event` (called by `ParticipationSync` when a tour is deleted: it deletes EVERY row of the event), `InsightsService` (`list_by_user`, `list_by_account`). None of them filters by a row type: a non-booker row written today would be reconstructed as a booker, reported as "extra" and DELETED by `reconcile_participation.py --repair`, and wiped when the tour is deleted. Hence Phase 3B.
7. **Participation indexes:** `event_index (event_id, user_id)`, `user_index (user_id, event_id)`, `account_id_index`. A row without `user_id` would be missing from `event_index`, so guest rows need a `user_id` value (Cognito subs are UUIDs and never contain `#`).
8. **Deployed AWS names are kept on purpose** (owner rule, also for the jmanage → SportsManage rename). The web consumes `/club-tournaments` only (`web/src/actions/engagement.js`).

## Design decisions

- **No physical rename (DynamoDB has no rename).** A "rename" is a new table, dual-write, backfill, reconcile, env vars, IAM, fixture sync and an orphaned RETAIN table, for 93 rows and zero functional gain, and it would change the ids that `ClubMatch.tournament_id`, every lineup `roster_entry_id` and step 2's `Event.competition_id` already use. Instead: Competition id == ClubTournament id, RosterEntry id == ClubRosterEntry id, forever. The domain name lives in code (`core/competition.py`, `CompetitionService`) and docs.
- **What finance (step 4) gets from Competition:** a stable id usable as a subject, `subject_key("competition", id) == "competition#<id>"` (one string, so step 4 can index charges by one sparse `subject` GSI), `parse_subject_key`, and `CompetitionService.get/list/resolve_subject` that are account-wide (finance is club-wide, spec 4.5) and tenant-checked. `event#<event id>` is reserved for event subjects (only tour-backed Event ids are stable, see step 2). Step 4 decides the other kinds (order, team fee, manual).
- **Lineup rows are a separate source in Participation, not merged into booker rows.** During the mirror phase a called-up user of a linked match has two rows (booker row `{event}#{user}` and lineup row `lineup#{match}#{entry}`), because the two copies can disagree today (fact 4) and the mirror must not pick a winner. The reconcile reports the disagreements (`stat_conflicts`) for the owner. One row per person returns when Event and Participation become canonical (deferred).
- **Keyed by match, `event_id` re-derived:** the lineup row id never changes; its `event_id` follows the match (cm_ → tour id when linked). The Event mirror calls the lineup mirror for every match it rebuilt, so links, unlinks, calendar and tour deletes re-key the rows.
- **Kill switch:** `LINEUP_MIRROR=on` turns the lineup mirror on; unset or anything else is off (the default). It also needs `PARTICIPATION_TABLE_NAME` and `EVENT_TABLE_NAME`.

## Global Constraints

- **Additive only.** No table, attribute, route or response shape changes; `/club-tournaments` and its shapes are untouched; ClubMatch, ClubTournament and ClubRosterEntry are written exactly as today.
- **Mirror failures never fail a request:** `LineupSync.sync_matches` never raises (one alert per failing match, `Lineup sync failed`, suppressed 15 min); each service call is also wrapped.
- **Booker rows stay exactly as step 1 wrote them.** The lineup mirror never writes, updates or deletes a row without `source = "lineup"`; booker readers never see lineup rows (3B).
- **Infra as its own release:** the `match_index` GSI on Participation (3C-1) ships alone, before the code that queries it; turning the mirror on (`LINEUP_MIRROR=on` in the CDK) is another small infra release (3C-3).
- **Prod data (owner authorized):** the lineup backfill reads ClubMatch, ClubRosterEntry, Calendar, Tour and writes only lineup rows of Participation (an existing table, but only NEW rows of a new source, never existing booker rows). Dry run first; table names printed; exit 2 on mixed environments.
- **Commit rules:** repo-local git identity is the `juandavid9611` noreply address; every commit message ends with a blank line and a `Co-Authored-By:` line naming the model; PR descriptions end with `🤖 Generated with [Claude Code](https://claude.com/claude-code)`; code and comments in English.

## Review Focus

1. `resolve_subject` never resolves another account's competition, an unknown kind, or garbage (Task 2).
2. After 3B, a lineup row is invisible to `compare`, `plan_repair`, `bookers_by_event`, the insights and `delete_by_event`; rows without `source` behave exactly as before (Task 3).
3. Lineup rows never overwrite or delete a booker row; ids are `lineup#…` only (Tasks 5, 6).
4. A match's lineup rows follow its event id when the match is linked, unlinked or its calendar event or tour is deleted (Task 6, via EventSync).
5. Rows of removed lineup entries and of deleted matches are deleted; another account's match is never mirrored (Task 6).
6. `LINEUP_MIRROR` is off unless exactly `on`; with it off, every service behaves as after step 2 (Task 7).
7. The lineup reconcile's `--repair` re-syncs through fresh reads and writes only lineup rows; stat conflicts are reported, never "fixed" (Task 8).

## File Structure

| File | Phase | Responsibility |
|---|---|---|
| `api/core/competition.py` (create) | 3A | domain view, subject keys |
| `api/services/competition_service.py` (create) | 3A | account-wide get, list, resolve_subject |
| `api/repositories/club_tournament_repo_ddb.py` (modify) | 3A | `list_by_account` |
| `api/di.py` (modify) | 3A, 3C | `get_competition_service`, `get_lineup_sync` |
| `api/tests/finance/conftest.py` (modify) | 3A, 3C | `ClubTournament`, `ClubRosterEntry` in `TABLES`; `match_index` on Participation |
| `api/core/participation.py`, `api/repositories/participation_repo_ddb.py`, `api/services/insights_service.py` (modify) | 3B | `is_booker_row` filter |
| `infra/sportsmanage_infra/sportsmanage_infra_stack.py` (modify) | 3C | `match_index` GSI; later `LINEUP_MIRROR=on` |
| `api/core/lineups.py` (create) | 3C | pure: row ids, plan, drift, stat conflicts |
| `api/services/lineup_sync.py` (create) | 3C | best-effort per-match mirror |
| `api/services/event_sync.py`, `api/services/club_tournament_service.py` (modify) | 3C | call the lineup mirror |
| `api/migrations/backfill_lineups.py`, `reconcile_lineups.py` (create) | 3C | backfill; drift, conflicts, repair |
| `ARCHITECTURE.md` (modify) | 3A, 3C | docs |

---

## Phase 3A: Competition and RosterEntry as domain names, and the subject contract

### Task 1: Fixture entries and `ClubTournamentRepo.list_by_account`

**Files:** Modify `api/tests/finance/conftest.py`, `api/repositories/club_tournament_repo_ddb.py`

- [ ] **Step 1:** In `api/tests/finance/conftest.py`, in `TABLES`, right after the `Participation` entry (and before the step 2 `Calendar` entry if step 2 has shipped), add:

```python
    # Competition (stored as ClubTournament) and RosterEntry (stored as ClubRosterEntry), step 3.
    "ClubTournament": ("CLUB_TOURNAMENT_TABLE_NAME", [("account_id_index", "account_id", "id", S)]),
    "ClubRosterEntry": ("CLUB_ROSTER_TABLE_NAME", [
        ("account_id_index", "account_id", "id", S),
        ("tournament_index", "tournament_id", "id", S),
        ("user_id_index", "user_id", "id", S),
    ]),
```

- [ ] **Step 2:** In `api/repositories/club_tournament_repo_ddb.py`, add this method right before `put`:

```python
    def list_by_account(self, account_id: str) -> list[dict[str, Any]]:
        """Every club tournament (competition) of the account, any workspace."""
        return _query_all(
            self._table,
            IndexName=self._account_gsi,
            KeyConditionExpression=Key("account_id").eq(account_id),
        )
```

- [ ] **Step 3: Verify** the fixture sync test (`infra/.venv/bin/python -m pytest infra/tests/unit/test_api_fixture_sync.py -q` from the repo root; `infra/.venv/bin/pip install pytest` once if missing) and the API suite. No infra change: both tables already exist with exactly these GSIs.

- [ ] **Step 4: Commit** `git add api/tests/finance/conftest.py api/repositories/club_tournament_repo_ddb.py && git commit -m "test(api): ClubTournament and ClubRosterEntry in the moto fixture; account-wide competition list"`

### Task 2: `core/competition.py` and `CompetitionService`

**Files:**
- Create: `api/core/competition.py`, `api/services/competition_service.py`
- Modify: `api/di.py`
- Test: `api/tests/test_competition_core.py`, `api/tests/finance/test_competition_service.py`

**Interfaces:**
- Produces: `SUBJECT_COMPETITION = "competition"`, `SUBJECT_EVENT = "event"`, `SUBJECT_KINDS`; `subject_key(kind, id) -> str` (raises `ValueError`); `parse_subject_key(key) -> (kind, id) | None`; `competition_subject(id) -> str`; `to_competition(item) -> {id, workspaceId, name, category, createdAt, subject}`; `CompetitionService(tournament_repo)` with `get(id, account_id)`, `list(account_id, workspace_id=None)`, `resolve_subject(key, account_id)`; `di.get_competition_service()`.

- [ ] **Step 1: Write the failing tests**

```python
# api/tests/test_competition_core.py
import pytest

from core.competition import (
    SUBJECT_KINDS, competition_subject, parse_subject_key, subject_key, to_competition,
)


def test_subject_keys_round_trip():
    assert competition_subject("ab12") == "competition#ab12"
    assert parse_subject_key("competition#ab12") == ("competition", "ab12")
    assert parse_subject_key(subject_key("event", "cal_c1")) == ("event", "cal_c1")
    assert SUBJECT_KINDS == ("competition", "event")


def test_an_id_may_itself_contain_the_separator():
    assert parse_subject_key("event#t1#x") == ("event", "t1#x")


@pytest.mark.parametrize("bad", [None, "", "competition", "competition#", "order#1", "#1", 42])
def test_parse_rejects_what_is_not_a_subject(bad):
    assert parse_subject_key(bad) is None


def test_subject_key_rejects_unknown_kinds_and_empty_ids():
    with pytest.raises(ValueError):
        subject_key("tournament", "x")
    with pytest.raises(ValueError):
        subject_key("competition", " ")


def test_competition_view_of_a_club_tournament_row():
    row = {"id": "ab12", "account_id": "acc1", "workspace_id": "ws1", "name": "Liga", "category": "Sub-15",
           "created_at": "2026-01-01T00:00:00+00:00", "updated_at": "x"}
    assert to_competition(row) == {"id": "ab12", "workspaceId": "ws1", "name": "Liga", "category": "Sub-15",
                                   "createdAt": "2026-01-01T00:00:00+00:00", "subject": "competition#ab12"}
```

```python
# api/tests/finance/test_competition_service.py
import pytest

from repositories.club_tournament_repo_ddb import ClubTournamentRepo
from services.competition_service import CompetitionService


@pytest.fixture
def svc(finance_db):
    repo = ClubTournamentRepo()
    for item in (
        {"id": "ct1", "account_id": "acc1", "workspace_id": "ws1", "name": "Liga", "created_at": "2026-01-01"},
        {"id": "ct2", "account_id": "acc1", "workspace_id": "ws2", "name": "Copa", "created_at": "2026-02-01"},
        {"id": "ct9", "account_id": "other", "workspace_id": "ws9", "name": "Ajena", "created_at": "2026-03-01"},
    ):
        repo.put(item)
    return CompetitionService(repo)


def test_get_is_account_wide_and_tenant_checked(svc):
    assert svc.get("ct2", "acc1")["name"] == "Copa"
    assert svc.get("ct9", "acc1") is None
    assert svc.get("", "acc1") is None


def test_list_is_every_workspace_newest_first_and_can_narrow(svc):
    assert [c["id"] for c in svc.list("acc1")] == ["ct2", "ct1"]
    assert [c["id"] for c in svc.list("acc1", workspace_id="ws1")] == ["ct1"]


def test_resolve_subject_only_resolves_competitions_of_the_account(svc):
    assert svc.resolve_subject("competition#ct1", "acc1")["subject"] == "competition#ct1"
    assert svc.resolve_subject("competition#ct9", "acc1") is None
    assert svc.resolve_subject("event#ct1", "acc1") is None
    assert svc.resolve_subject("garbage", "acc1") is None
```

- [ ] **Step 2: Run to verify they fail** (`ModuleNotFoundError: core.competition`).

- [ ] **Step 3: Implement**

```python
# api/core/competition.py
"""Competition: the club's own record of a tournament it plays in (spec 4.2, step 3 of the entity re-architecture).

It is stored in the `ClubTournament` table and its players (RosterEntry) in `ClubRosterEntry`. There is no table
rename and no data move: the ids, the attributes and the `/club-tournaments` routes stay as they are (DynamoDB cannot
rename a table, and the deployed AWS names keep their old names on purpose). This module is the domain name, and the
contract finance (step 4) uses to point a charge, an expense or a budget at a competition: a subject key.

Pure functions only.
"""
from typing import Any

SUBJECT_COMPETITION = "competition"
SUBJECT_EVENT = "event"  # an Event id (core/events.py); step 4 may add more kinds (order, team_fee, manual)
SUBJECT_KINDS = (SUBJECT_COMPETITION, SUBJECT_EVENT)
_SEP = "#"


def subject_key(kind: str, subject_id: str) -> str:
    """`"<kind>#<id>"`: one string, so a single sparse index can find everything that points at a subject."""
    if kind not in SUBJECT_KINDS:
        raise ValueError(f"Unknown subject kind '{kind}'")
    if not isinstance(subject_id, str) or not subject_id.strip():
        raise ValueError("A subject needs an id")
    return f"{kind}{_SEP}{subject_id}"


def parse_subject_key(key: Any) -> tuple[str, str] | None:
    """`(kind, id)` of a subject key, or None when it is not one."""
    if not isinstance(key, str) or _SEP not in key:
        return None
    kind, subject_id = key.split(_SEP, 1)
    if kind not in SUBJECT_KINDS or not subject_id:
        return None
    return kind, subject_id


def competition_subject(competition_id: str) -> str:
    return subject_key(SUBJECT_COMPETITION, competition_id)


def to_competition(item: dict[str, Any]) -> dict[str, Any]:
    """The competition view of a stored ClubTournament row (camelCase, like the club-tournaments API)."""
    return {
        "id": item["id"],
        "workspaceId": item.get("workspace_id"),
        "name": item.get("name"),
        "category": item.get("category", ""),
        "createdAt": item.get("created_at"),
        "subject": competition_subject(item["id"]),
    }
```

```python
# api/services/competition_service.py
"""Account-wide reads of competitions (stored in ClubTournament) for other modules, finance first.

`/club-tournaments` keeps serving the sports screens (workspace-scoped). This service answers "does this competition
exist in this account, and what is it?" without a workspace, because finance is club-wide."""
from typing import Any

from core.competition import SUBJECT_COMPETITION, parse_subject_key, to_competition


class CompetitionService:
    def __init__(self, tournament_repo) -> None:
        self._repo = tournament_repo  # ClubTournamentRepo: get(id, account_id) is tenant-checked

    def get(self, competition_id: str, account_id: str) -> dict[str, Any] | None:
        item = self._repo.get(competition_id, account_id) if competition_id else None
        return to_competition(item) if item else None

    def list(self, account_id: str, workspace_id: str | None = None) -> list[dict[str, Any]]:
        items = self._repo.list_by_account(account_id)
        if workspace_id:
            items = [i for i in items if i.get("workspace_id") == workspace_id]
        items.sort(key=lambda i: i.get("created_at", ""), reverse=True)
        return [to_competition(i) for i in items]

    def resolve_subject(self, key: str, account_id: str) -> dict[str, Any] | None:
        """The competition a subject key points at in this account, or None (unknown kind, other account, gone)."""
        parsed = parse_subject_key(key)
        if not parsed or parsed[0] != SUBJECT_COMPETITION:
            return None
        return self.get(parsed[1], account_id)
```

- [ ] **Step 4: Wire DI.** In `api/di.py`, right before the `_public_club_service: PublicClubService | None = None` line, add:

```python
def get_competition_service():
    """Account-wide competition reads (stored in ClubTournament), for finance and other modules."""
    from services.competition_service import CompetitionService
    return CompetitionService(ClubTournamentRepo())


```

- [ ] **Step 5: Run** both test files (14 passed), then the whole suite.

- [ ] **Step 6: Commit** `git add api/core/competition.py api/services/competition_service.py api/di.py api/tests/test_competition_core.py api/tests/finance/test_competition_service.py && git commit -m "feat(api): Competition domain view and subject keys over ClubTournament (no table rename)"`

### Task 2b: Docs for 3A

- [ ] In `ARCHITECTURE.md`, in the domain table of section 1, add a row **Competition / RosterEntry**: "The club's record of a tournament it plays in and its players. Stored in `ClubTournament` and `ClubRosterEntry` (names kept on purpose, ids unchanged); served to the web by `/club-tournaments`; `CompetitionService` (`services/competition_service.py`) is the account-wide reader for other modules; `core/competition.py` defines the subject key `competition#<id>` that finance uses from step 4." Commit `docs: Competition and RosterEntry are the domain names of ClubTournament and ClubRosterEntry`.

**Ship 3A:** PR, CI, merge, dev, release. No data, no infra, no behavior change.

---

## Phase 3B: booker readers ignore rows of other sources

### Task 3: `is_booker_row` everywhere a booker is read, compared, repaired or cascaded

**Files:**
- Modify: `api/core/participation.py`, `api/repositories/participation_repo_ddb.py`, `api/services/insights_service.py`
- Test: create `api/tests/test_participation_sources.py`; extend `api/tests/finance/test_participation_repo.py` and `api/tests/test_insights_service.py`

**Interfaces:** Produces `core.participation.BOOKER_SOURCE = "booker"` and `is_booker_row(item) -> bool` (a row without `source` is a booker).

- [ ] **Step 1: Write the failing tests**

```python
# api/tests/test_participation_sources.py
"""Rows that are not bookers (the lineup mirror, step 3) are invisible to every booker reader, compare and repair."""
from core.participation import (
    bookers_by_event, compare, from_booker, is_booker_row, plan_repair, with_participation_bookers,
)

NOW = "2026-11-24T10:00:00+00:00"
TOUR = {"id": "t1", "account_id": "acc1", "bookers": {"u1": {"approved": True, "goals": 1}}}
BOOKER_ROW = from_booker(TOUR, "u1", TOUR["bookers"]["u1"], NOW)
LINEUP_ROW = {"id": "lineup#m1#r1", "source": "lineup", "account_id": "acc1", "event_id": "t1", "user_id": "u2",
              "attended": True, "goals": 4}


def test_rows_without_a_source_are_bookers():
    assert is_booker_row(BOOKER_ROW) and is_booker_row({**BOOKER_ROW, "source": "booker"})
    assert not is_booker_row(LINEUP_ROW)


def test_compare_and_repair_ignore_lineup_rows():
    assert compare([TOUR], [BOOKER_ROW, LINEUP_ROW]) == {"missing": [], "extra": [], "different": []}
    assert plan_repair([TOUR], [BOOKER_ROW, LINEUP_ROW], NOW) == ([], [])


def test_booker_reconstruction_ignores_lineup_rows():
    assert list(bookers_by_event([BOOKER_ROW, LINEUP_ROW])["t1"]) == ["u1"]
    assert list(with_participation_bookers([TOUR], [LINEUP_ROW])[0]["bookers"]) == []
```

Append to `api/tests/finance/test_participation_repo.py` and `api/tests/test_insights_service.py`:

```diff
--- a/api/tests/finance/test_participation_repo.py
+++ b/api/tests/finance/test_participation_repo.py
@@ -79,3 +79,10 @@
     assert repo.delete_by_event("tour_1", "other") == 0
     assert repo.delete_by_event("tour_1", "acc1") == 2
     assert [i["id"] for i in repo.list_by_account("acc1")] == ["tour_2#u1"]
+
+
+def test_delete_by_event_keeps_rows_of_other_sources(repo):
+    repo.upsert(item("tour_1", "u1"))
+    repo.upsert({**item("tour_1", "u2"), "id": "lineup#m1#r2", "source": "lineup"})
+    assert repo.delete_by_event("tour_1", "acc1") == 1
+    assert [i["id"] for i in repo.list_by_event("tour_1", "acc1")] == ["lineup#m1#r2"]
```

```diff
--- a/api/tests/test_insights_service.py
+++ b/api/tests/test_insights_service.py
@@ -284,3 +284,10 @@
     by_id = {r["userId"]: r for r in cards["highest_attendance"]["rows"]}
     assert by_id["u1"]["total"] == 2 and by_id["u3"]["total"] == 1
     assert by_id["u4"]["total"] == 1 and by_id["u4"]["pct"] == 0   # active only in ws2, never showed up
+
+
+def test_rows_of_other_sources_never_count():
+    tours = [tour("m1", scores={"home": 1, "away": 0})]
+    rows = [row("m1", "me", goals=1), {**row("m1", "me", goals=5), "source": "lineup"}]
+    svc, parts, _u, _m = build([membership("user")], tours, rows, player=True)
+    assert svc.get("competitive", user_id="me", account_id="acc1")["cards"][0]["stats"]["goals"] == 1
```

- [ ] **Step 2: Run to verify they fail** (`ImportError: cannot import name 'is_booker_row'`).

- [ ] **Step 3: Implement** (if step 2's Phase 2D has not shipped, the context lines of the insights hunk differ: change only the two `rows = ...` lines and the import):

```diff
--- a/api/core/participation.py
+++ b/api/core/participation.py
@@ -11,6 +11,14 @@
           ("mvp", "mvp"))
 _COUNTERS = (("goals", "goals"), ("assists", "assists"))
 CORE_FIELDS = tuple(name for name, _ in _FLAGS + _COUNTERS)
+
+# Rows mirrored from Tour.bookers carry no `source` (step 1). Other sources (the lineup mirror, step 3) set one and
+# are never read, compared, repaired or deleted as bookers.
+BOOKER_SOURCE = "booker"
+
+
+def is_booker_row(item: dict[str, Any]) -> bool:
+    return (item.get("source") or BOOKER_SOURCE) == BOOKER_SOURCE
 
 
 def participation_id(event_id: str, user_id: str) -> str:
@@ -111,7 +119,7 @@
         for user_id, booker in _bookers(tour).items():
             if isinstance(booker, dict):
                 expected[participation_id(tour["id"], user_id)] = booker_core(booker)
-    actual = {p["id"]: participation_core(p) for p in participations}
+    actual = {p["id"]: participation_core(p) for p in participations if is_booker_row(p)}
     different = []
     for pid in sorted(expected.keys() & actual.keys()):
         diff = {f: (expected[pid][f], actual[pid][f]) for f in CORE_FIELDS if expected[pid][f] != actual[pid][f]}
@@ -184,7 +192,7 @@
     ordered = sorted(participations, key=lambda p: (str(p.get("event_id") or ""), str(p.get("user_id") or "")))
     for item in ordered:
         event_id, user_id = item.get("event_id"), item.get("user_id")
-        if not event_id or not user_id:
+        if not event_id or not user_id or not is_booker_row(item):
             continue
         grouped.setdefault(event_id, {})[user_id] = booker_from_participation(item)
     return grouped
```

```diff
--- a/api/repositories/participation_repo_ddb.py
+++ b/api/repositories/participation_repo_ddb.py
@@ -4,6 +4,7 @@
 from boto3.dynamodb.conditions import Attr, Key
 from botocore.exceptions import ClientError
 
+from core.participation import is_booker_row
 from .ddb_session import participation_table
 from .ddb_transactions import query_all
 
@@ -75,8 +76,9 @@
         )
 
     def delete_by_event(self, event_id: str, account_id: str) -> int:
-        """Delete every row of an event in this account; returns how many."""
-        rows = self.list_by_event(event_id, account_id)
+        """Delete every BOOKER row of an event in this account (rows of other sources are kept: their own mirror
+        owns them); returns how many."""
+        rows = [r for r in self.list_by_event(event_id, account_id) if is_booker_row(r)]
         for row in rows:
             self.delete(row["id"], account_id)
         return len(rows)
```

```diff
--- a/api/services/insights_service.py
+++ b/api/services/insights_service.py
@@ -5,6 +5,7 @@
 from decimal import Decimal
 from typing import Any, Callable
 
+from core.participation import is_booker_row
 from core.insights import (
     ScopeError, Scope, player_competitive, player_training, resolve_scope, team_competitive, team_training, window_tours,
 )
@@ -48,10 +49,10 @@
         now = self._clock()
         tours = self._window_tours(pillar, account_id, now, days, scope)
         if scope.kind == "self":
-            rows = self._participations.list_by_user(user_id, account_id)
+            rows = [r for r in self._participations.list_by_user(user_id, account_id) if is_booker_row(r)]
             cards = self._self_cards(pillar, user_id, tours, rows)
         else:
-            rows = self._participations.list_by_account(account_id)
+            rows = [r for r in self._participations.list_by_account(account_id) if is_booker_row(r)]
             cards = self._team_cards(pillar, tours, rows, account_id, scope)
         return _plain({
             "pillar": pillar,
```

- [ ] **Step 4: Run** the three test files plus `tests/test_participation_core.py tests/test_participation_scripts.py tests/test_participation_reads_core.py tests/test_participation_reads.py`, then the whole suite. Expected: all green; no existing expectation changes (no row has a `source` today).

- [ ] **Step 5: Commit** `git add api/core/participation.py api/repositories/participation_repo_ddb.py api/services/insights_service.py api/tests/test_participation_sources.py api/tests/finance/test_participation_repo.py api/tests/test_insights_service.py && git commit -m "feat(api): Participation booker readers, reconcile and tour cascade ignore rows of other sources"`

**Ship 3B:** PR, CI, merge, dev, release. A no-op in prod (no row has a `source`). It must be live in prod before 3C-3.

---

## Phase 3C: lineups into Participation

### Task 4 (infra release 3C-1): `match_index` on Participation

**Files:** Modify `infra/sportsmanage_infra/sportsmanage_infra_stack.py`, `api/tests/finance/conftest.py`

- [ ] **Step 1: Apply** (one new GSI on an existing table: the allowed one-per-update):

```diff
--- a/infra/sportsmanage_infra/sportsmanage_infra_stack.py
+++ b/infra/sportsmanage_infra/sportsmanage_infra_stack.py
@@ -343,2 +343,4 @@
             ("user_index", "user_id", "event_id"),
+            # Step 3: lineup rows (source "lineup") carry club_match_id; booker rows do not, so this index is sparse.
+            ("match_index", "club_match_id", "id"),
         ])
```

```diff
--- a/api/tests/finance/conftest.py
+++ b/api/tests/finance/conftest.py
@@ -53,6 +53,7 @@
         ("account_id_index", "account_id", "id", S),
         ("event_index", "event_id", "user_id", S),
         ("user_index", "user_id", "event_id", S),
+        ("match_index", "club_match_id", "id", S),
     ]),
     # Competition (stored as ClubTournament) and RosterEntry (stored as ClubRosterEntry), step 3.
     "ClubTournament": ("CLUB_TOURNAMENT_TABLE_NAME", [("account_id_index", "account_id", "id", S)]),
```

- [ ] **Step 2: Verify:** fixture sync test, `make infra-synth`, `make synth-diff BASE=<clean origin/develop>`: exactly `CHANGED Participation... AttributeDefinitions, GlobalSecondaryIndexes [new GSI match_index]` for dev and prod, "Result: OK". Then the API suite.
- [ ] **Step 3: Commit** `git commit -am "feat(infra): Participation match_index (sparse: lineup rows only)"` (only these two files).

**Ship 3C-1** alone: watch Deploy Infra; the GSI backfill on the existing table takes minutes (the table is small); wait until the index is `ACTIVE` on dev and prod before shipping Task 5 onwards.

### Task 5: Pure lineup core and `ParticipationRepo.list_by_match`

**Files:**
- Create: `api/core/lineups.py`
- Modify: `api/repositories/participation_repo_ddb.py`
- Test: `api/tests/test_lineups_core.py`; extend `api/tests/finance/test_participation_repo.py`

**Interfaces:** `LINEUP_SOURCE = "lineup"`, `STATUS` (`titular` → `starter`, `suplente` → `sub`), `LINEUP_FIELDS`, `STAT_FIELDS`; `lineup_row_id(match_id, roster_entry_id)`; `guest_user_id(roster_entry_id)`; `plan_lineup_rows(match, roster_by_id, event_id, now) -> list[dict]`; `lineup_drift(planned, stored) -> {"missing","extra","different"}`; `stat_conflicts(lineup_rows, booker_rows) -> [(event_id, user_id, fields)]`; `ParticipationRepo.list_by_match(match_id, account_id)`.

- [ ] **Step 1: Write the failing tests**

```python
# api/tests/test_lineups_core.py
from core.lineups import (
    LINEUP_FIELDS, guest_user_id, lineup_drift, lineup_row_id, plan_lineup_rows, stat_conflicts,
)

NOW = "2026-11-24T10:00:00+00:00"
MATCH = {"id": "m1", "account_id": "acc1", "tournament_id": "ct1", "lineup": {"saved_at": "x", "entries": [
    {"roster_entry_id": "r1", "called_up": True, "status": "titular", "minutes": 70, "goals": 2, "yellow_card": True},
    {"roster_entry_id": "r2", "called_up": True, "status": "suplente", "minutes": 20},
    {"roster_entry_id": "r3", "called_up": False, "status": "", "minutes": 0},
    {"roster_entry_id": "gone", "called_up": True},
]}}
ROSTER = {"r1": {"id": "r1", "user_id": "u1"}, "r2": {"id": "r2", "guest_name": "Invitado"},
          "r3": {"id": "r3", "user_id": "u3"}}


def test_ids_are_keyed_by_match_and_roster_entry():
    assert lineup_row_id("m1", "r1") == "lineup#m1#r1"
    assert guest_user_id("r2") == "guest#r2"


def test_plan_maps_every_entry_with_a_roster_entry():
    rows = {r["id"]: r for r in plan_lineup_rows(MATCH, ROSTER, "t1", NOW)}
    assert sorted(rows) == ["lineup#m1#r1", "lineup#m1#r2", "lineup#m1#r3"]
    assert rows["lineup#m1#r1"] == {
        "id": "lineup#m1#r1", "source": "lineup", "account_id": "acc1", "event_id": "t1", "club_match_id": "m1",
        "roster_entry_id": "r1", "competition_id": "ct1", "user_id": "u1", "guest": False, "called_up": True,
        "lineup_status": "starter", "minutes": 70, "goals": 2, "assists": 0, "mvp": False, "late": False,
        "yellow_card": True, "red_card": False, "created_at": NOW, "updated_at": NOW,
    }
    guest = rows["lineup#m1#r2"]
    assert guest["user_id"] == "guest#r2" and guest["guest"] is True and guest["name"] == "Invitado"
    assert guest["lineup_status"] == "sub"
    assert rows["lineup#m1#r3"]["called_up"] is False and rows["lineup#m1#r3"]["lineup_status"] == ""


def test_a_match_without_a_lineup_has_no_rows():
    assert plan_lineup_rows({**MATCH, "lineup": None}, ROSTER, "t1", NOW) == []


def test_drift_compares_only_lineup_rows():
    planned = plan_lineup_rows(MATCH, ROSTER, "t1", NOW)
    stored = [dict(planned[0], minutes=10), planned[1], {"id": "lineup#m1#old", "source": "lineup"},
              {"id": "t1#u1", "event_id": "t1", "user_id": "u1"}]
    drift = lineup_drift(planned, stored)
    assert drift["missing"] == ["lineup#m1#r3"] and drift["extra"] == ["lineup#m1#old"]
    assert drift["different"] == [("lineup#m1#r1", {"minutes": (70, 10)})]
    assert "event_id" in LINEUP_FIELDS


def test_stat_conflicts_compare_a_called_up_users_lineup_with_their_booker_row():
    planned = plan_lineup_rows(MATCH, ROSTER, "t1", NOW)
    bookers = [{"id": "t1#u1", "event_id": "t1", "user_id": "u1", "goals": 1, "yellow_card": True},
               {"id": "t1#u3", "event_id": "t1", "user_id": "u3", "goals": 5}]  # u3 not called up: ignored
    assert stat_conflicts(planned, bookers) == [("t1", "u1", ["goals"])]
```

Append to `api/tests/finance/test_participation_repo.py`:

```python


def test_list_by_match_returns_only_lineup_rows_of_that_match_and_account(repo):
    repo.upsert(item("tour_1", "u1"))  # a booker row: no club_match_id, not indexed
    lineup = {**item("tour_1", "u2"), "id": "lineup#m1#r2", "source": "lineup", "club_match_id": "m1"}
    repo.upsert(lineup)
    repo.upsert({**item("tour_9", "u3", account_id="other"), "id": "lineup#m1#r9", "source": "lineup",
                 "club_match_id": "m1"})
    assert [i["id"] for i in repo.list_by_match("m1", "acc1")] == ["lineup#m1#r2"]
```

- [ ] **Step 2: Run to verify they fail.**

- [ ] **Step 3: Implement**

```python
# api/core/lineups.py
"""Lineup rows in Participation: a club match's call-up (called up, starter or sub, minutes) and the stats recorded
on it, one row per lineup entry (step 3 of the entity re-architecture). Pure functions only.

`ClubMatch.lineup` stays the source of truth; these rows are a mirror with `source = "lineup"`, invisible to every
booker reader (core/participation.is_booker_row). The id is keyed by the MATCH (`lineup#<match id>#<roster entry
id>`), not by the event, because a match's event id changes when it is linked to or unlinked from a calendar event;
`event_id` is re-derived on every sync. A guest (a roster entry without a user) gets `user_id = "guest#<roster entry
id>"`, so the row stays in the event and user indexes; Cognito user ids never contain "#".
"""
from typing import Any, Iterable

LINEUP_SOURCE = "lineup"
STATUS = {"titular": "starter", "suplente": "sub"}
# Compared by the reconcile (everything the mirror derives).
LINEUP_FIELDS = (
    "account_id", "event_id", "club_match_id", "roster_entry_id", "competition_id", "user_id", "guest", "name",
    "called_up", "lineup_status", "minutes", "goals", "assists", "mvp", "late", "yellow_card", "red_card",
)
STAT_FIELDS = ("goals", "assists", "mvp", "late", "yellow_card", "red_card")


def lineup_row_id(match_id: str, roster_entry_id: str) -> str:
    return f"{LINEUP_SOURCE}#{match_id}#{roster_entry_id}"


def guest_user_id(roster_entry_id: str) -> str:
    return f"guest#{roster_entry_id}"


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError, ArithmeticError):
        return 0


def plan_lineup_rows(match: dict[str, Any], roster_by_id: dict[str, dict[str, Any]], event_id: str,
                     now: str) -> list[dict[str, Any]]:
    """The lineup rows of one stored match. Entries whose roster entry no longer exists are skipped."""
    rows = []
    lineup = match.get("lineup") if isinstance(match.get("lineup"), dict) else {}
    for entry in lineup.get("entries") or []:
        roster_entry_id = entry.get("roster_entry_id") if isinstance(entry, dict) else None
        roster = roster_by_id.get(roster_entry_id) if roster_entry_id else None
        if roster is None:
            continue
        user_id = roster.get("user_id")
        row = {
            "id": lineup_row_id(match["id"], roster_entry_id),
            "source": LINEUP_SOURCE,
            "account_id": match["account_id"],
            "event_id": event_id,
            "club_match_id": match["id"],
            "roster_entry_id": roster_entry_id,
            "user_id": user_id or guest_user_id(roster_entry_id),
            "guest": not user_id,
            "called_up": bool(entry.get("called_up")),
            "lineup_status": STATUS.get(entry.get("status") or "", ""),
            "minutes": _int(entry.get("minutes")),
            "goals": _int(entry.get("goals")),
            "assists": _int(entry.get("assists")),
            "mvp": bool(entry.get("mvp")),
            "late": bool(entry.get("late")),
            "yellow_card": bool(entry.get("yellow_card")),
            "red_card": bool(entry.get("red_card")),
            "created_at": now,
            "updated_at": now,
        }
        if match.get("tournament_id"):
            row["competition_id"] = match["tournament_id"]
        if not user_id and roster.get("guest_name"):
            row["name"] = roster["guest_name"]
        rows.append(row)
    return rows


def _core(row: dict[str, Any]) -> dict[str, Any]:
    out = {}
    for field in LINEUP_FIELDS:
        value = row.get(field)
        if field in ("minutes", "goals", "assists"):
            value = _int(value)
        elif field in ("guest", "called_up", "mvp", "late", "yellow_card", "red_card"):
            value = bool(value)
        out[field] = value
    return out


def lineup_drift(planned: Iterable[dict[str, Any]], stored: Iterable[dict[str, Any]]) -> dict[str, list]:
    exp = {r["id"]: _core(r) for r in planned}
    act = {r["id"]: _core(r) for r in stored if r.get("source") == LINEUP_SOURCE}
    different = []
    for row_id in sorted(exp.keys() & act.keys()):
        diff = {f: (exp[row_id][f], act[row_id][f]) for f in LINEUP_FIELDS if exp[row_id][f] != act[row_id][f]}
        if diff:
            different.append((row_id, diff))
    return {"missing": sorted(exp.keys() - act.keys()), "extra": sorted(act.keys() - exp.keys()),
            "different": different}


def stat_conflicts(lineup_rows: Iterable[dict[str, Any]],
                   booker_rows: Iterable[dict[str, Any]]) -> list[tuple[str, str, list[str]]]:
    """`(event_id, user_id, fields)` where a called-up USER's lineup stats differ from their booker row of the same
    event (the two copies a linked match has today). Report only: neither side is changed."""
    bookers = {(r.get("event_id"), r.get("user_id")): r for r in booker_rows
               if (r.get("source") or "booker") == "booker"}
    out = []
    for row in lineup_rows:
        if row.get("guest") or not row.get("called_up"):
            continue
        booker = bookers.get((row.get("event_id"), row.get("user_id")))
        if booker is None:
            continue
        fields = [f for f in STAT_FIELDS if _core(row)[f] != _core(booker)[f]]
        if fields:
            out.append((row["event_id"], row["user_id"], fields))
    return sorted(out)
```

In `api/repositories/participation_repo_ddb.py`, add right before `list_by_account`:

```python
    def list_by_match(self, match_id: str, account_id: str) -> list[dict[str, Any]]:
        """Lineup rows of a club match (sparse `match_index`: only lineup rows carry `club_match_id`)."""
        return query_all(
            self._table, IndexName="match_index",
            KeyConditionExpression=Key("club_match_id").eq(match_id), FilterExpression=Attr("account_id").eq(account_id),
        )
```

- [ ] **Step 4: Run** (`tests/test_lineups_core.py`: 5 passed; the repo test passes). **Commit** `feat(api): pure lineup rows core and Participation.list_by_match`.

### Task 6: `LineupSync` and the hooks

**Files:**
- Create: `api/services/lineup_sync.py`
- Modify: `api/services/event_sync.py`, `api/services/club_tournament_service.py`
- Test: `api/tests/test_lineup_sync.py`, `api/tests/test_lineup_hooks.py`

**Interfaces:**
- `lineup_mirror_on() -> bool`; `LineupSync(participation_repo, sources, roster_repo, *, alert, clock)` with `sync_matches(account_id, match_ids) -> None` (never raises; one alert per failing match).
- `EventSync(..., lineup_sync=None)`: after each refresh it calls `lineup_sync.sync_matches(account_id, touched match ids ∪ matches of the rebuilt groups)`.
- `ClubTournamentService(..., event_sync=None, lineup_sync=None)`: `save_lineup`, `patch_lineup_entry_stat`, `remove_roster_entry` (matches whose lineup changed) and `update_roster_entry` (when a guest name changes) call it. Match create/update/delete reach it through `EventSync`.

- [ ] **Step 1: Write the failing tests**

```python
# api/tests/test_lineup_sync.py
from services.lineup_sync import LineupSync, lineup_mirror_on

NOW = "2026-11-24T10:00:00+00:00"


class FakeSources:
    def __init__(self, calendars=(), tours=(), matches=()):
        self.items = {("calendar", c["id"]): c for c in calendars}
        self.items.update({("tour", t["id"]): t for t in tours})
        self.items.update({("match", m["id"]): m for m in matches})

    def get(self, kind, item_id, account_id):
        item = self.items.get((kind, item_id))
        return item if item and item["account_id"] == account_id else None


class FakeParticipations:
    def __init__(self, rows=(), fail=False):
        self.rows = {r["id"]: r for r in rows}
        self.fail = fail

    def list_by_match(self, match_id, account_id):
        return [r for r in self.rows.values() if r.get("club_match_id") == match_id and r["account_id"] == account_id]

    def upsert(self, item):
        if self.fail:
            raise RuntimeError("ddb down")
        self.rows[item["id"]] = item

    def delete(self, row_id, account_id):
        self.rows.pop(row_id, None)


class FakeRoster:
    def __init__(self, entries):
        self.entries = entries

    def list_by_tournament(self, tournament_id, account_id):
        return [e for e in self.entries if e["tournament_id"] == tournament_id]


ROSTER = FakeRoster([{"id": "r1", "tournament_id": "ct1", "user_id": "u1"}])


def match(**over):
    return {"id": "m1", "account_id": "acc1", "tournament_id": "ct1", "calendar_event_id": None,
            "lineup": {"entries": [{"roster_entry_id": "r1", "called_up": True, "status": "titular", "minutes": 90}]},
            **over}


def make(sources, parts=None, alerts=None):
    parts = parts or FakeParticipations()
    alerts = alerts if alerts is not None else []
    return LineupSync(parts, sources, ROSTER, alert=lambda **kw: alerts.append(kw), clock=lambda: NOW), parts, alerts


def test_an_unlinked_match_mirrors_under_its_match_only_event():
    sync, parts, _ = make(FakeSources(matches=[match()]))
    sync.sync_matches("acc1", ["m1"])
    assert parts.rows["lineup#m1#r1"]["event_id"] == "cm_m1"


def test_a_linked_match_follows_its_tour_backed_event():
    sources = FakeSources([{"id": "c1", "account_id": "acc1", "tour_id": "t1", "club_match_id": "m1"}],
                          [{"id": "t1", "account_id": "acc1", "calendar_event_id": "c1"}],
                          [match(calendar_event_id="c1")])
    sync, parts, _ = make(sources, FakeParticipations([{"id": "lineup#m1#r1", "account_id": "acc1",
                                                        "club_match_id": "m1", "event_id": "cm_m1"}]))
    sync.sync_matches("acc1", ["m1"])
    assert parts.rows["lineup#m1#r1"]["event_id"] == "t1"


def test_rows_of_removed_entries_and_of_a_deleted_match_are_deleted():
    old = {"id": "lineup#m1#gone", "account_id": "acc1", "club_match_id": "m1"}
    sync, parts, _ = make(FakeSources(matches=[match()]), FakeParticipations([old]))
    sync.sync_matches("acc1", ["m1"])
    assert sorted(parts.rows) == ["lineup#m1#r1"]
    sync2, parts2, _ = make(FakeSources(), parts)
    sync2.sync_matches("acc1", ["m1"])
    assert parts2.rows == {}


def test_another_accounts_match_is_never_mirrored():
    sync, parts, _ = make(FakeSources(matches=[match(account_id="acc2")]))
    sync.sync_matches("acc1", ["m1"])
    assert parts.rows == {}


def test_a_failure_never_raises_alerts_and_does_not_stop_other_matches():
    sync, parts, alerts = make(FakeSources(matches=[match(), match(id="m2")]), FakeParticipations(fail=True))
    sync.sync_matches("acc1", ["m1", "m2", None])
    assert [a["detail_fields"]["match_id"] for a in alerts] == ["m1", "m2"]
    assert alerts[0]["title"] == "Lineup sync failed"


def test_the_mirror_is_off_unless_explicitly_on(monkeypatch):
    monkeypatch.delenv("LINEUP_MIRROR", raising=False)
    assert lineup_mirror_on() is False
    for raw, expected in (("on", True), (" ON ", True), ("off", False), ("shadow", False), ("1", False)):
        monkeypatch.setenv("LINEUP_MIRROR", raw)
        assert lineup_mirror_on() is expected
```

```python
# api/tests/test_lineup_hooks.py
"""Lineup writes call the lineup mirror; the Event mirror forwards every match it rebuilt."""
from unittest.mock import MagicMock

from api.schemas.club_tournaments import LineupEntryStatPatch, LineupIn, RosterEntryUpdate
from services.club_tournament_service import ClubTournamentService
from services.event_sync import EventSync
from tests.test_event_sync import FakeSources, RecordingRepo, cal, match, tour


class RecordingLineups:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def sync_matches(self, account_id, match_ids):
        self.calls.append((account_id, sorted(m for m in match_ids if m)))
        if self.fail:
            raise RuntimeError("lineup mirror exploded")


def service(lineups):
    the_match = {"id": "m1", "account_id": "a1", "workspace_id": "w1", "tournament_id": "t1",
                 "lineup": {"saved_at": "x", "entries": [{"roster_entry_id": "r1", "called_up": True}]}}
    match_repo, roster_repo, tournaments = MagicMock(), MagicMock(), MagicMock()
    tournaments.get.return_value = {"id": "t1", "account_id": "a1", "workspace_id": "w1"}
    match_repo.get.return_value = the_match
    match_repo.list_by_tournament.return_value = [the_match]
    match_repo.set_lineup_entry_field.return_value = True
    roster_repo.list_by_tournament.return_value = [{"id": "r1"}]
    roster_repo.get.return_value = {"id": "r1", "tournament_id": "t1", "workspace_id": "w1", "guest_name": "G"}
    return ClubTournamentService(tournaments, roster_repo, match_repo, MagicMock(), lineup_sync=lineups)


def test_lineup_writes_reach_the_lineup_mirror():
    lineups = RecordingLineups()
    svc = service(lineups)
    svc.save_lineup("t1", "m1", "w1", "a1", LineupIn(entries=[{"rosterEntryId": "r1", "calledUp": True}]))
    svc.patch_lineup_entry_stat("t1", "m1", "r1", "w1", "a1", LineupEntryStatPatch(name="goals", value="1"))
    svc.update_roster_entry("t1", "r1", "w1", "a1", RosterEntryUpdate(guest_name="Nuevo"))
    svc.remove_roster_entry("t1", "r1", "w1", "a1")
    assert lineups.calls == [("a1", ["m1"])] * 4


def test_a_failing_lineup_mirror_never_blocks_the_lineup_write():
    svc = service(RecordingLineups(fail=True))
    out = svc.save_lineup("t1", "m1", "w1", "a1", LineupIn(entries=[{"rosterEntryId": "r1", "calledUp": True}]))
    assert out["id"] == "m1"


def test_event_sync_forwards_touched_and_resolved_matches_to_the_lineup_mirror():
    lineups = RecordingLineups()
    sources = FakeSources([cal(club_match_id="m1")], [tour()], [match(calendar_event_id="c1")])
    EventSync(RecordingRepo(), sources, alert=lambda **kw: None, clock=lambda: "now",
              lineup_sync=lineups).refresh("acc1", calendar_ids=["c1"], match_ids=["m9"])
    assert lineups.calls == [("acc1", ["m1", "m9"])]
```

- [ ] **Step 2: Run to verify they fail.**

- [ ] **Step 3: Implement the mirror**

```python
# api/services/lineup_sync.py
"""Best-effort mirror of ClubMatch lineups into Participation rows with `source = "lineup"` (step 3).

`ClubMatch.lineup` stays the source of truth. `sync_matches` re-reads each match fresh (strongly consistent), derives
its event id with the same rule as the Event mirror (core/events.resolve), rebuilds the match's lineup rows and
deletes the rows of entries that are gone (or of a match that is gone). Idempotent; never raises; alerts Slack."""
import logging
import os
import traceback
from datetime import datetime, timezone
from typing import Any, Callable, Iterable

from core.events import event_id_for, resolve
from core.lineups import plan_lineup_rows
from utils.slack_alerts import alert_with_stack

logger = logging.getLogger(__name__)

_ALERT_SUPPRESS_SEC = 900


def lineup_mirror_on() -> bool:
    """LINEUP_MIRROR=on turns the mirror on; anything else (or unset) leaves it off."""
    return os.environ.get("LINEUP_MIRROR", "").strip().lower() == "on"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class LineupSync:
    def __init__(self, participation_repo, sources, roster_repo, *, alert: Callable[..., Any] = alert_with_stack,
                 clock: Callable[[], str] = _utc_now) -> None:
        self._repo = participation_repo
        self._sources = sources      # EventSources: get(kind, id, account_id), strongly consistent
        self._roster = roster_repo   # ClubRosterRepo: list_by_tournament(tournament_id, account_id)
        self._alert = alert
        self._clock = clock

    def sync_matches(self, account_id: str, match_ids: Iterable[str | None]) -> None:
        for match_id in sorted({m for m in match_ids if m}):
            try:
                self._sync(account_id, match_id)
            except Exception as exc:  # noqa: BLE001 - the mirror must never break the request
                logger.warning("lineup sync failed for match %s (account %s)", match_id, account_id, exc_info=True)
                self._safe_alert(account_id, match_id, exc)

    def _sync(self, account_id: str, match_id: str) -> None:
        def get(kind: str, item_id: str):
            return self._sources.get(kind, item_id, account_id)

        stored = self._repo.list_by_match(match_id, account_id)
        match = get("match", match_id)
        planned = []
        if match:
            event_id = event_id_for(resolve(get, match_id=match_id))
            tournament_id = match.get("tournament_id")
            roster_rows = self._roster.list_by_tournament(tournament_id, account_id) if tournament_id else []
            roster = {r["id"]: r for r in roster_rows}
            planned = plan_lineup_rows(match, roster, event_id, self._clock())
        for row in planned:
            self._repo.upsert(row)
        keep = {row["id"] for row in planned}
        for row in stored:
            if row["id"] not in keep:
                self._repo.delete(row["id"], account_id)

    def _safe_alert(self, account_id: str, match_id: str, exc: Exception) -> None:
        try:
            self._alert(
                title="Lineup sync failed",
                detail_fields={"account_id": account_id, "match_id": match_id,
                               "error": f"{type(exc).__name__}: {exc}"},
                stack=traceback.format_exc(),
                level="error",
                suppress_sec=_ALERT_SUPPRESS_SEC,
            )
        except Exception:  # noqa: BLE001
            logger.warning("lineup sync Slack alert failed", exc_info=True)
```

- [ ] **Step 4: Hook it into the Event mirror and the club tournament service:**

```diff
--- a/api/services/event_sync.py
+++ b/api/services/event_sync.py
@@ -24,9 +24,10 @@
 
 class EventSync:
     def __init__(self, repo, sources, *, alert: Callable[..., Any] = alert_with_stack,
-                 clock: Callable[[], str] = _utc_now) -> None:
+                 clock: Callable[[], str] = _utc_now, lineup_sync=None) -> None:
         self._repo = repo
         self._sources = sources
+        self._lineup_sync = lineup_sync
         self._alert = alert
         self._clock = clock
 
@@ -60,6 +61,10 @@
         stale = candidate_ids(calendar_ids=calendar_ids, tour_ids=tour_ids, match_ids=match_ids) - groups.keys()
         for event_id in sorted(stale):
             self._repo.delete(event_id, account_id)
+        if self._lineup_sync is not None:
+            # A match's lineup rows carry its event id, which changes when the match is linked or unlinked.
+            matches = set(match_ids) | {s.match["id"] for s in groups.values() if s.match}
+            self._lineup_sync.sync_matches(account_id, matches)
 
     def _safe_alert(self, account_id, calendar_ids, tour_ids, match_ids, exc: Exception) -> None:
         try:
```

```diff
--- a/api/services/club_tournament_service.py
+++ b/api/services/club_tournament_service.py
@@ -112,12 +112,14 @@
         match_repo: ClubMatchRepo,
         calendar_repo: CalendarRepo,
         event_sync=None,
+        lineup_sync=None,
     ):
         self.tournament_repo = tournament_repo
         self.roster_repo = roster_repo
         self.match_repo = match_repo
         self.calendar_repo = calendar_repo
         self.event_sync = event_sync
+        self.lineup_sync = lineup_sync
 
     # ── Tournaments ──────────────────────────────────────────────────
 
@@ -240,18 +242,25 @@
         if updates:
             updates["updated_at"] = _now()
             self.roster_repo.update(entry_id, account_id, updates)
+            if "guest_name" in updates:
+                self._sync_lineups(account_id, [m["id"] for m in self.match_repo.list_by_tournament(tournament_id, account_id)
+                                                if any(e["roster_entry_id"] == entry_id
+                                                       for e in (m.get("lineup") or {}).get("entries", []))])
         return self._map_roster(self.roster_repo.get(entry_id, account_id))
 
     def remove_roster_entry(self, tournament_id: str, entry_id: str, workspace_id: str, account_id: str) -> bool:
         if not self._roster_entry(tournament_id, entry_id, workspace_id, account_id):
             return False
         # Drop the player from saved lineups so stats don't count a ghost.
+        changed = []
         for match in self.match_repo.list_by_tournament(tournament_id, account_id):
             lineup = match.get("lineup")
             if lineup and any(e["roster_entry_id"] == entry_id for e in lineup["entries"]):
                 lineup = {**lineup, "entries": [e for e in lineup["entries"] if e["roster_entry_id"] != entry_id]}
                 self.match_repo.update(match["id"], account_id, {"lineup": lineup})
+                changed.append(match["id"])
         self.roster_repo.delete(entry_id, account_id)
+        self._sync_lineups(account_id, changed)
         return True
 
     # ── Matches and lineups ──────────────────────────────────────────
@@ -318,6 +327,7 @@
         self.match_repo.update(
             match_id, account_id, {"lineup": {"entries": entries, "saved_at": now}, "updated_at": now}
         )
+        self._sync_lineups(account_id, [match_id])
         return self._map_match(self.match_repo.get(match_id, account_id))
 
     def patch_lineup_entry_stat(
@@ -340,6 +350,7 @@
         field, value = parse_lineup_stat(body.name, body.value)
         if not self.match_repo.set_lineup_entry_field(match_id, account_id, index, roster_entry_id, field, value):
             raise ValueError("The lineup changed while saving, please retry")
+        self._sync_lineups(account_id, [match_id])
         return self._map_match(self.match_repo.get(match_id, account_id))
 
     # ── Internals ────────────────────────────────────────────────────
@@ -404,6 +415,16 @@
             self.event_sync.refresh(account_id, match_ids=match_ids, calendar_ids=calendar_ids)
         except Exception:  # noqa: BLE001 - the mirror must never break the request
             logger.warning("event mirror failed", exc_info=True)
+
+    def _sync_lineups(self, account_id: str, match_ids) -> None:
+        """Mirror these matches' lineups into Participation. Best-effort: never reaches the request. Match creation,
+        edits and deletion reach the lineup mirror through the Event mirror (EventSync calls it)."""
+        if self.lineup_sync is None:
+            return
+        try:
+            self.lineup_sync.sync_matches(account_id, match_ids)
+        except Exception:  # noqa: BLE001 - the mirror must never break the request
+            logger.warning("lineup mirror failed", exc_info=True)
 
     def _unlink_calendar_event(self, match: dict[str, Any], account_id: str) -> None:
         """Clear the calendar event's pointer to this match so it doesn't dangle."""
```

- [ ] **Step 5: Run** both new test files plus `tests/test_event_sync.py tests/test_event_hooks.py tests/services/test_club_tournament_service.py`, then the suite. **Commit** `feat(api): mirror ClubMatch lineups into Participation (source lineup, keyed by match, event id from the Event rule)`.

### Task 7: DI behind `LINEUP_MIRROR`

**Files:** Modify `api/di.py`

- [ ] **Step 1: Apply** (`get_lineup_sync` is None unless `LINEUP_MIRROR=on` and both tables are configured; both the Event mirror and the club tournament service get the same instance kind):

```diff
--- a/api/di.py
+++ b/api/di.py
@@ -175,6 +175,22 @@
     )
 
 
+def get_lineup_sync():
+    """The lineup mirror (ClubMatch.lineup -> Participation), or None unless LINEUP_MIRROR=on and both the
+    Participation and Event tables are configured."""
+    from services.lineup_sync import lineup_mirror_on
+    if not (lineup_mirror_on() and os.environ.get("PARTICIPATION_TABLE_NAME") and os.environ.get("EVENT_TABLE_NAME")):
+        return None
+    try:
+        from repositories.event_repo_ddb import EventSources
+        from repositories.participation_repo_ddb import ParticipationRepo
+        from services.lineup_sync import LineupSync
+        return LineupSync(ParticipationRepo(), EventSources(), ClubRosterRepo())
+    except Exception:  # noqa: BLE001 - the mirror must never break a request
+        logging.getLogger(__name__).warning("lineup mirror disabled: could not be built", exc_info=True)
+        return None
+
+
 def get_event_sync():
     """The Event mirror, or None when the table is not configured (the API then behaves as before)."""
     if not os.environ.get("EVENT_TABLE_NAME"):
@@ -182,7 +198,7 @@
     try:
         from repositories.event_repo_ddb import EventRepo, EventSources
         from services.event_sync import EventSync
-        return EventSync(EventRepo(), EventSources())
+        return EventSync(EventRepo(), EventSources(), lineup_sync=get_lineup_sync())
     except Exception:  # noqa: BLE001 - the mirror must never break a request
         logging.getLogger(__name__).warning("event mirror disabled: could not be built", exc_info=True)
         return None
@@ -448,6 +464,7 @@
         ClubMatchRepo(),
         calendar_repo=CalendarRepo(),
         event_sync=get_event_sync(),
+        lineup_sync=get_lineup_sync(),
     )
```

- [ ] **Step 2: Run** the suite. **Commit** `feat(api): wire the lineup mirror behind LINEUP_MIRROR (off by default)`.

### Task 8: `backfill_lineups.py` and `reconcile_lineups.py`

**Files:** Create `api/migrations/backfill_lineups.py`, `api/migrations/reconcile_lineups.py`; Test `api/tests/finance/test_lineup_scripts.py`

- [ ] **Step 1: Write the failing tests**

```python
# api/tests/finance/test_lineup_scripts.py
"""backfill_lineups.py and reconcile_lineups.py against the moto tables (no AWS)."""
import importlib
from unittest import mock

import pytest

from repositories.ddb_session import club_match_table, club_roster_table, participation_table

with mock.patch("dotenv.load_dotenv"):  # never read a developer's real api/.env
    backfill = importlib.import_module("migrations.backfill_lineups")
    reconcile = importlib.import_module("migrations.reconcile_lineups")


@pytest.fixture
def sources(finance_db):
    club_roster_table().put_item(Item={"id": "r1", "account_id": "acc1", "tournament_id": "ct1", "user_id": "u1"})
    club_match_table().put_item(Item={"id": "m1", "account_id": "acc1", "workspace_id": "ws1", "tournament_id": "ct1",
                                      "date": "2025-11-24", "lineup": {"entries": [
                                          {"roster_entry_id": "r1", "called_up": True, "status": "titular",
                                           "minutes": 90, "goals": 1}]}})
    participation_table().put_item(Item={"id": "t1#u1", "account_id": "acc1", "event_id": "t1", "user_id": "u1"})
    return finance_db


def lineup_rows():
    return {i["id"]: i for i in participation_table().scan()["Items"] if i.get("source") == "lineup"}


def test_dry_run_writes_nothing(sources):
    assert backfill.run(execute=False) == 0
    assert lineup_rows() == {}


def test_backfill_then_reconcile_is_clean_and_bookers_are_untouched(sources):
    assert backfill.run(execute=True) == 0
    assert lineup_rows()["lineup#m1#r1"]["event_id"] == "cm_m1"
    assert reconcile.run(do_repair=False) == 0
    assert participation_table().get_item(Key={"id": "t1#u1"})["Item"] == {
        "id": "t1#u1", "account_id": "acc1", "event_id": "t1", "user_id": "u1"}


def test_reconcile_repairs_drift(sources):
    backfill.run(execute=True)
    participation_table().update_item(Key={"id": "lineup#m1#r1"}, UpdateExpression="SET minutes = :m",
                                      ExpressionAttributeValues={":m": 5})
    participation_table().put_item(Item={"id": "lineup#m1#gone", "account_id": "acc1", "source": "lineup",
                                         "club_match_id": "m1"})
    assert reconcile.run(do_repair=False) == 1
    assert reconcile.run(do_repair=True) == 0
    assert sorted(lineup_rows()) == ["lineup#m1#r1"] and lineup_rows()["lineup#m1#r1"]["minutes"] == 90
```

- [ ] **Step 2: Implement**

```python
# api/migrations/backfill_lineups.py
#!/usr/bin/env python3
"""
Script: Backfill the lineup rows of Participation from ClubMatch.lineup

For every club match, rebuilds its lineup rows (source "lineup", id "lineup#<match>#<roster entry>") through
LineupSync, which re-reads the match fresh and derives its event id like the Event mirror. Upserts only lineup rows
and deletes only lineup rows of entries that no longer exist; booker rows are never touched. Reads ClubMatch,
ClubRosterEntry, Calendar and Tour; writes only Participation. Run AFTER backfill_events.py.

Usage:
    python migrations/backfill_lineups.py            # dry run (counts only)
    python migrations/backfill_lineups.py --execute  # apply
"""
import argparse
import os
import sys

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.events import same_environment  # noqa: E402
from repositories.club_roster_repo_ddb import ClubRosterRepo  # noqa: E402
from repositories.ddb_session import (  # noqa: E402
    calendar_table, club_match_table, club_roster_table, participation_table, tour_table,
)
from repositories.event_repo_ddb import EventSources  # noqa: E402
from repositories.participation_repo_ddb import ParticipationRepo  # noqa: E402
from services.lineup_sync import LineupSync  # noqa: E402


def scan_all(table, **scan_kwargs) -> list[dict]:
    items, start = [], None
    while True:
        kwargs = {**scan_kwargs, **({"ExclusiveStartKey": start} if start else {})}
        resp = table.scan(**kwargs)
        items.extend(resp.get("Items", []))
        start = resp.get("LastEvaluatedKey")
        if not start:
            return items


def tables() -> dict:
    return {"ClubMatch": club_match_table(), "ClubRosterEntry": club_roster_table(), "Calendar": calendar_table(),
            "Tour": tour_table(), "Participation": participation_table()}


def run(execute: bool) -> int:
    named = tables()
    for label, table in named.items():
        print(f"{label} table: {table.name}")
    if not same_environment(*(t.name for t in named.values())):
        print("ABORT: the tables do not all belong to the same environment. Check the environment variables.")
        return 2
    matches = scan_all(named["ClubMatch"], ConsistentRead=True)
    entries = sum(len((m.get("lineup") or {}).get("entries") or []) for m in matches)
    print(f"{len(matches)} club matches, {entries} lineup entries")
    if not execute:
        print("[DRY RUN] Nothing written. Run with --execute to apply.")
        return 0
    failures: list[str] = []
    sync = LineupSync(ParticipationRepo(), EventSources(), ClubRosterRepo(),
                      alert=lambda **kw: failures.append(str(kw.get("detail_fields"))))
    for match in matches:
        sync.sync_matches(match["account_id"], [match["id"]])
    for failure in failures:
        print(f"  FAILED {failure}")
    print(f"synced {len(matches)} matches, failed {len(failures)}")
    return 1 if failures else 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill lineup rows of Participation from ClubMatch.lineup")
    parser.add_argument("--execute", action="store_true", help="Apply the change (default: dry run)")
    sys.exit(run(parser.parse_args().execute))


if __name__ == "__main__":
    main()
```

```python
# api/migrations/reconcile_lineups.py
#!/usr/bin/env python3
"""
Script: Reconcile the lineup rows of Participation with ClubMatch.lineup

Rebuilds the expected lineup rows of every club match from fresh scans (event ids derived like the Event mirror) and
compares them with the stored lineup rows: missing, extra and different. It also reports the stat conflicts between a
called-up user's lineup row and their booker row of the same event (the two copies a linked match has today); those
are REPORT ONLY. Read-only by default; with --repair it re-syncs every drifted match through LineupSync (fresh reads),
writing only lineup rows of Participation.

Exit codes: 0 clean (or clean after a repair), 1 drift found and not repaired / drift remains / a match failed,
2 the tables belong to different environments.

Usage:
    python migrations/reconcile_lineups.py
    python migrations/reconcile_lineups.py --repair
"""
import argparse
import os
import sys
from datetime import datetime, timezone

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.events import event_id_for, group_all, same_environment  # noqa: E402
from core.lineups import LINEUP_SOURCE, lineup_drift, plan_lineup_rows, stat_conflicts  # noqa: E402
from repositories.club_roster_repo_ddb import ClubRosterRepo  # noqa: E402
from repositories.event_repo_ddb import EventSources  # noqa: E402
from repositories.participation_repo_ddb import ParticipationRepo  # noqa: E402
from services.lineup_sync import LineupSync  # noqa: E402
from migrations.backfill_lineups import scan_all, tables  # noqa: E402

SHOWN = 20


def load(named):
    now = datetime.now(timezone.utc).isoformat()
    calendars = scan_all(named["Calendar"], ConsistentRead=True)
    tours = scan_all(named["Tour"], ConsistentRead=True)
    matches = scan_all(named["ClubMatch"], ConsistentRead=True)
    roster = {r["id"]: r for r in scan_all(named["ClubRosterEntry"], ConsistentRead=True)}
    rows = scan_all(named["Participation"], ConsistentRead=True)
    event_of_match = {g.match["id"]: event_id_for(g) for g in group_all(calendars, tours, matches) if g.match}
    planned = [row for m in matches for row in plan_lineup_rows(m, roster, event_of_match[m["id"]], now)]
    stored = [r for r in rows if r.get("source") == LINEUP_SOURCE]
    print(f"{len(matches)} club matches, {len(planned)} expected lineup rows, {len(stored)} stored lineup rows")
    return planned, stored, rows, lineup_drift(planned, stored)


def print_drift(drift: dict) -> None:
    print(f"missing {len(drift['missing'])}, extra {len(drift['extra'])}, different {len(drift['different'])}")
    for label, ids in (("MISSING  ", drift["missing"]), ("EXTRA    ", drift["extra"]),
                       ("DIFFERENT", [f"{rid} fields={sorted(d)}" for rid, d in drift["different"]])):
        for row in ids[:SHOWN]:
            print(f"  {label} {row}")


def is_clean(drift: dict) -> bool:
    return not (drift["missing"] or drift["extra"] or drift["different"])


def run(do_repair: bool) -> int:
    named = tables()
    for label, table in named.items():
        print(f"{label} table: {table.name}")
    if not same_environment(*(t.name for t in named.values())):
        print("ABORT: the tables do not all belong to the same environment. Check the environment variables.")
        return 2
    planned, stored, rows, drift = load(named)
    print_drift(drift)
    conflicts = stat_conflicts(planned, rows)
    print(f"Stat conflicts lineup vs booker (report only): {len(conflicts)}")
    for event_id, user_id, fields in conflicts[:SHOWN]:
        print(f"  CONFLICT event={event_id} user={user_id} fields={fields}")
    if is_clean(drift):
        print("No drift.")
        return 0
    if not do_repair:
        print("Drift found. Re-run with --repair to re-sync the drifted matches (lineup rows only).")
        return 1
    by_id = {r["id"]: r for r in stored}
    by_id.update({r["id"]: r for r in planned})
    drifted = set(drift["missing"]) | set(drift["extra"]) | {rid for rid, _ in drift["different"]}
    failures: list[str] = []
    sync = LineupSync(ParticipationRepo(), EventSources(), ClubRosterRepo(),
                      alert=lambda **kw: failures.append(str(kw.get("detail_fields"))))
    per_account: dict[str, set[str]] = {}
    for rid in drifted:
        row = by_id[rid]
        per_account.setdefault(row["account_id"], set()).add(row.get("club_match_id") or rid.split("#")[1])
    for account_id, match_ids in sorted(per_account.items()):
        sync.sync_matches(account_id, match_ids)
    for failure in failures:
        print(f"  FAILED {failure}")
    print("Re-checking with fresh scans:")
    *_, remaining = load(named)
    print_drift(remaining)
    if is_clean(remaining) and not failures:
        print("No drift.")
        return 0
    return 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare lineup rows of Participation with ClubMatch.lineup")
    parser.add_argument("--repair", action="store_true", help="Re-sync the drifted matches")
    sys.exit(run(parser.parse_args().repair))


if __name__ == "__main__":
    main()
```

- [ ] **Step 3: Run** the tests (3 passed), `py_compile` both scripts, the whole suite (1076 passed with step 2 and 3A to 3C). Do NOT run them against AWS here. **Commit** `feat(api): lineup backfill and reconcile (drift, booker vs lineup conflicts, repair through fresh reads)`.

### Task 9: Docs for 3C

- [ ] In `ARCHITECTURE.md`, in the Participation section, add **"Lineup rows (step 3)"**: rows with `source = "lineup"`, id `lineup#<match id>#<roster entry id>`, fields (`event_id` re-derived with the Event rule, `club_match_id`, `roster_entry_id`, `competition_id`, `user_id` or `guest#<roster entry id>`, `guest`, `name` for guests, `called_up`, `lineup_status` starter/sub, `minutes`, the six stats); `ClubMatch.lineup` stays the source of truth; booker readers, the step 1 reconcile and the tour cascade ignore them (`is_booker_row`); a linked match has two stat copies and `reconcile_lineups.py` reports their conflicts; kill switch `LINEUP_MIRROR` (and turning it off freezes the rows, harmless because nothing reads them; turning it back on needs a `backfill_lineups.py --execute`); the scripts and exit codes; the `match_index`. Verify every name. Commit `docs: document the lineup rows of Participation`.

**Ship Tasks 5 to 9** as one PR (the mirror stays off).

### Task 10 (infra release 3C-3): turn the mirror on

- [ ] In `infra/sportsmanage_infra/sportsmanage_infra_stack.py`, in the API Lambda `environment`, right after `"EVENT_TABLE_NAME": event_table.table_name,` add `"LINEUP_MIRROR": "on",`. Synth diff: only `CHANGED API... Environment`. Commit `feat(infra): turn the lineup mirror on`. Ship to dev, run the dev backfill and reconcile (Rollout), then prod.

---

## Rollout (controller; prod access authorized by the owner)

1. 3A and 3B: normal PR → dev → release. Read-only check in prod (owner's numbers): `GET /club-tournaments?workspace_id=...` unchanged; optionally count rows with `aws dynamodb scan --table-name <ClubTournament table> --select COUNT` and the same for `ClubRosterEntry` (expect 4 and 89 per the audit; read-only).
2. 3C-1 (GSI) to dev and prod; wait for `match_index` `ACTIVE`.
3. Tasks 5 to 9 to dev and prod (mirror off: nothing changes).
4. 3C-3 to dev. Dev: export ALL table names (`CLUB_MATCH_TABLE_NAME`, `CLUB_ROSTER_TABLE_NAME`, `CALENDAR_TABLE_NAME`, `TOUR_TABLE_NAME`, `PARTICIPATION_TABLE_NAME`, `EVENT_TABLE_NAME`); `backfill_lineups.py` dry run (all names `-dev-`), `--execute`, `reconcile_lineups.py` (expect "No drift"); then `reconcile_participation.py` (expect "No drift": booker rows untouched) and `reconcile_events.py`.
5. 3C-3 to prod; same three steps on prod (no name may contain `-dev-`; PITR `ENABLED` on Participation).
6. Report to the owner: the lineup row count, and the `stat_conflicts` list (which linked matches disagree between Tour bookers and the lineup). The owner decides which copy is canonical before any reader uses lineup stats.

## Risks and rollback

| Risk | Mitigation | Rollback |
|---|---|---|
| A lineup row is read as a booker (wrong stats, or deleted by the step 1 repair) | 3B ships first and is tested; 3C rows carry `source` | `LINEUP_MIRROR` off; the rows are inert |
| Lineup rows keep a stale `event_id` after a link change made by a path that bypasses the services | the Event mirror forwards every rebuilt match; `reconcile_lineups.py --repair` | same |
| Extra writes on lineup saves (one query + up to 100 upserts per save) | lineups are at most 100 entries; only lineup-changing writes sync | `LINEUP_MIRROR` off |
| Two stat copies disagree | reported by the reconcile; nothing reads lineup stats yet | n/a |
| Physical rename expected by someone reading "move 4 competitions" | documented decision; ids unchanged; AWS names kept on purpose | n/a |

## Deferred / open (and why)

1. **A read switch for lineup data** (minutes and call-ups in the pillar cards, match-only matches in the competitive pillar): pillar v2 work with its own metric definitions; it needs the owner's decision on conflicting copies (Rollout 6). This plan only makes the data available and checked.
2. **One row per person per event** (merging lineup and booker rows): only when Event and Participation become canonical (step 2's deferred writes switch); today the two copies can disagree.
3. **`/competitions` API alias and renaming the web module ("Torneos del Club")**: the web works unchanged on `/club-tournaments`; an alias adds a route to classify in `test_product_routes.py` with no consumer yet. Do it with the pillar navigation or step 4's finance screens, whichever needs it first.
4. **FinanceTournament → Competition + Budget (step 4):** open questions for that plan: FinanceTournament's `workspace_id` is optional while a Competition belongs to a workspace; finance-only tournaments may need a new Competition or a link; `start_date`/`end_date`/`status` live only on FinanceTournament. Not adding those fields to Competition now (no reader yet).
5. **`User.shirtNumber` as the default roster number:** spec says it "remains a default"; no code change needed until a screen uses it.
6. **Physical table rename:** rejected (see Design decisions); revisit only if the tables are rebuilt for another reason.

## Self-Review (done while writing)

- **Spec coverage (step 3: "move 4 competitions and 89 roster rows"):** the move is replaced by an id-preserving domain alias (justified), plus the subject contract step 4 needs; the lineup part of `Participation` (spec 4.2 "call-up (starter or sub, minutes)") is mirrored with conflicts reported. Order relative to step 2 is explicit.
- **Placeholder scan:** none; Task 3a, Task 9 and Task 10 are prose/one-line config by nature.
- **Type consistency:** `subject_key`/`parse_subject_key`, `CompetitionService.get/list/resolve_subject`, `is_booker_row`, `LineupSync.sync_matches(account_id, match_ids)`, `EventSync(..., lineup_sync=None)`, `ClubTournamentService(..., event_sync=None, lineup_sync=None)` match across tasks, tests and scripts.
