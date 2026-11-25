# Entity re-architecture: club and tournament products, pillar insights

**Status:** Draft for owner review | **Date:** 2026-11-23 | **Slug:** `entity-rearchitecture`

## 1. Why

The data model grew feature by feature. The audit of 2026-11-23 (31 prod tables, see the overlap report) found:

- Three unrelated "tournament" entities: `ClubTournament`, `Tournament`, `FinanceTournament`.
- One club event stored in three tables (`Calendar`, `Tour`, `ClubMatch`), with attendance split between `Calendar.participants` and `Tour.bookers`.
- A player's goals and cards stored in four places: `Tour.bookers`, `ClubMatch.lineup`, `TournamentMatchEvent`, `User.user_metrics`.
- Two budget models (`BudgetItem`/`BudgetQuantity` and `FinanceTournament.lines`) and a stored `deuda_acumulada` that duplicates unpaid charges.
- `TrainingSession` disconnected from the calendar; an orphan `Donation` table; `account_type` stored but not enforced; roles used inconsistently.

The goal is a model that is simple to reason about and that makes **pillar insights** (Financial, Training, Competitive) cheap to compute, with role-shaped cards for player, coach and admin.

## 2. Decisions already made (owner, 2026-11-23)

1. **Two independent products on a shared platform.** A club account and a tournament-organizer account are separate tenants. **No data is shared between accounts**, and a tournament a club plays in is the club's own data.
2. **Migrating existing prod data is acceptable.** Existing tables may change.
3. **Event-centric club model**, delivered in reversible stages (target of approach 1, staging of approach 3).
4. **The UI top-level navigation becomes the pillars.**
5. **Role cards** are a core feature: a player, coach and admin card with the insights meaningful for that role.

## 3. Non-goals

- Any link or data sharing between a club account and an organizer account.
- A public player page for tournament players (they are not users).
- Unifying logo fields.
- Stored insight snapshots (only if a pillar proves slow, see 8).

## 4. Architecture

### 4.1 Platform (shared by both products)

`Account`, `Workspace`, `Memberships`, `User`, `Notification`, `File`, and a generic `Invitation`.

- `Account.account_type` becomes `Account.product` (`club` | `tournament`), fixed at creation and enforced by the API. Each product's router rejects accounts of the other product.
- `TournamentInvitation` becomes a platform `Invitation` with a `kind` (join the account as admin, join a tournament as a team) and a target id.
- Roles `admin`, `coach` and `user` are platform roles. `team_owner` is tournament-product only. Allowed roles per account depend on `product`.
- Access moves from raw roles to **capabilities** (for example `insights:financial`, `finance:write`). One table maps roles to capabilities. The implicit `financeAdmin` rule ("admin of some workspace") becomes an explicit capability.
- The API is organised as a `club` module and a `tournament` module that depend only on the platform. No foreign keys between the two modules.

### 4.2 Club product

| Entity | Replaces | Holds |
|---|---|---|
| `Event` | `Calendar`, `Tour`, `ClubMatch`, calendar-linked `TrainingSession` | `type` (`training`, `match`, `other`), title, start and end, location, workspace, status. Matches also hold opponent, score and `competition_id`. |
| `Participation` (one per event and person) | `Calendar.participants`, `Tour.bookers`, lineup entries | RSVP (going or not), attendance (present, late, absent), call-up (starter or sub, minutes), stats (goals, assists, yellow, red, MVP). A person is a user or a named guest. |
| `TrainingPlan` | `TrainingSession` | Objective, exercises and review, attached to a training `Event`. |
| `Competition` | `ClubTournament` | The club's own record of a tournament it plays in. |
| `RosterEntry` | `ClubRosterEntry` | A person in a `Competition`, with number and position. `User.shirtNumber` remains a default. |

`Participation` is the single source of truth for per-person facts. Indexes: by event, and by person plus date. Updates to counters keep the existing atomic per-field pattern. Votations and the player metrics read from `Participation`; `user_metrics` and `deuda_acumulada` are no longer stored.

### 4.3 Tournament product

`Tournament`, `TournamentTeam`, `TournamentPlayer`, `TournamentMatch` and `TournamentMatchEvent` keep their shape.

- Stats are already materialized on write (`services/tournament_aggregator.py`, plan `tournament-stats-materialization`). The tournament pillar reads those stored aggregates.
- Players are the organizer's own records, not users, and need no `user_id`.
- `payments_enabled`, `yellow_card_fee` and `red_card_fee` are NOT dead (corrected 2026-11-24 after reading the code): `api/tournaments.py::_create_card_charges` and `api/payments.py` create one charge per card when a match finishes. They stay. Step 4 only changes what those charges point at (a `subject` instead of `tournament_id`).
- Invitations move to the platform `Invitation` (4.1).

### 4.4 Finance (shared module, per account)

| New | Replaces | Change |
|---|---|---|
| `Charge`, `Payment` | `PaymentRequest`, `PaymentSubmission` | A generic `subject` (competition, event, order, team fee, manual) replaces `tournament_id`. |
| `Expense`, `ExpensePayment`, `BankAccount`, `BankAccountAdjustment` | same | Kept (0 rows in prod, free to reshape). An expense points at one `BudgetLine` and one `subject`. |
| `Budget`, `BudgetLine` | `BudgetItem`, `BudgetQuantity`, `FinanceTournament` | **DROPPED (owner, 2026-11-25):** no storage merge. The club budget (monthly, club-wide: `BudgetItem`/`BudgetQuantity`) and each competition's own budget (`FinanceTournament`) stay separate and independent of each other, and neither depends on Torneos del Club. Only the read model `GET /budgets` presents both in one shape (`kind` monthly or subject); it moves no data. |

- `Order` stops keeping its own payment block and creates a `Charge` only.
- A person's debt is computed from unpaid charges.
- **ON HOLD (2026-11-25): `FinanceTournament` is NOT merged into `Competition`.** Daniel decided that a finance tournament's budget must not depend on the club's tournaments (Torneos del Club), and the merge would contradict that. It was never built: the shipped charge `subject` keeps `finance_tournament#<id>` independent, and `competition#<id>` is only an additional, optional subject kind. Do not start this merge without the owner and Daniel agreeing on the model first (options: keep them separate; or an optional link from a finance tournament to a competition).
- The `tournament_id_index` shipped for issue #15 is superseded by a `subject` index and needs a backfill of the existing charges (2,466 rows at the time of writing).

### 4.5 Pillar read layer

- Each pillar is a defined set of metrics. Club: **Financial**, **Training**, **Competitive**. Tournament: **Competitive** and **Financial**.
- **Compute on read** through the per-person and per-event indexes. The tournament side reads its stored aggregates.
- One endpoint per pillar returns a card shaped for the caller's role. The **server decides the scope**: player gets self, coach gets their workspace, admin gets the account. The web cannot over-fetch.
- Web top-level navigation becomes the pillar routes, with role cards on each.

| Role | Product | Pillars |
|---|---|---|
| Club admin (active admin of at least one workspace) | club | Financial (club-wide), Training, Competitive |
| Coach | club | Training and Competitive for their workspace, no money |
| Player | club | Own attendance, stats and debts |
| Tournament organizer | tournament | Competitive and Financial |
| Team owner | tournament | Their team's competitive and payment status |

Finance is club-wide (owner, 2026-11-24, confirming Daniel's 2026-11-18 rule): any active workspace admin sees the club's finance. There is no separate account-level admin in the data, so the table has one admin row.

Example metrics: **player** matches, minutes, goals, assists, cards, competitions played, attendance %, debt; **coach** team record, attendance by player, minutes spread, discipline; **admin** collected vs owed, expenses vs budget, training load, standings. The exact metric catalogue is defined per pillar in its own implementation plan.

## 5. Workflow changes per role

| Role | Today's friction | After |
|---|---|---|
| Player | RSVP writes to two tables; own stats not shown | One RSVP on `Participation`; a player card |
| Coach | One match is handled in the Tour screen, Club tournaments and Trainings | One event screen: lineup, result, stats, attendance |
| Admin | Money for a tournament is a separate step from the club's tournament; two budgets | A competition has its budget and charges attached |
| Organizer | Tournament-specific invitations; dead fee fields | Generic invitations; fees as charges |
| Team owner | Role only in one router | A real role with a team card |

(Derived from reading routers, services and navigation; screens were not exercised.)

## 6. Migration (each step ships and can stop)

Every step: dual-write, backfill, compare counts, switch reads, remove the old path, verify in prod with read-only checks.

0. **Foundations, no data move:** enforce `Account.product`, capability layer, generic `Invitation`.
1. **Participation:** new table; dual-write from current paths; backfill from `Tour.bookers`, lineups and participants; switch votations and analytics to it. **Player and coach cards for Training and Competitive can ship after this step.**
2. **Event unification:** merge `Calendar`, `Tour`, `ClubMatch` and `TrainingSession` into `Event`, including the roughly 15 tours with no event (import or archive, decided at that step).
3. **Competition and RosterEntry:** move 4 competitions and 89 roster rows.
4. **Finance:** `subject` on `Charge`, one `Budget` model, `Order` cleanup, drop `FinanceTournament`. The **Financial pillar can ship earlier**, reading the existing charges, and move to the new model later.
5. **Tournament cleanup:** the fee fields are live and stay (see 4.3). Only the `Donation` table decision remains (no code uses it; keep or drop, owner's call on the data).

The navigation change to pillars can start after step 1.

## 7. Risks

- **Step 2 is the riskiest** (the daily-use calendar and results). It comes after step 1 has proven the dual-write and backfill pattern.
- **Dual-write period:** two sources exist for a while. Mitigation: count and sample comparisons before each read switch, and reversible switches.
- **Infra limits:** one new index per table per update, so index changes ship as separate infra releases (as in issue #15).
- **Superseded work:** `tournament_id_index` (PR #22 and #23) is replaced in step 4.

## 8. Open questions (none block step 0 or 1)

1. ~~`Donation` table~~: dropped 2026-11-25 (exported first).
2. Orphan tours with no event: import as events or archive.
3. Threshold for adding stored snapshots, if a pillar gets slow.
4. Public player page for tournament players (non-goal today).

## 9. Success criteria

- Every per-person fact (attendance, minutes, goals, cards, MVP) has exactly one stored copy per product.
- "Tournament" means only the organizer's product; the club's record is `Competition`.
- A player, coach and admin card load from a single request each, scoped by the server.
- Each migration step is verified with before and after counts and can be reverted.
