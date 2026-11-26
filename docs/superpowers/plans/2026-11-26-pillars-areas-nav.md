# Pillars: the sidebar becomes three areas (Deportiva, Administrativa, Financiera), each with a role-scoped landing page

**Status:** Plan for owner review | **Date:** 2026-11-26 | **Slug:** `pillars-areas-nav` | **Base:** `develop @ 9cf4a1a` (clean; participation fold-in P0 merged, P1 not yet)

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development (recommended) or superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax. Tasks marked **(J)** need judgment (opus); **(M)** are mechanical (sonnet).

**Goal (spec `docs/superpowers/specs/2026-11-23-entity-rearchitecture-design.md` 4.5 and 5, owner input of 2026-11-26):** the club sidebar is regrouped into the owner's areas:

- **Área deportiva:** Entrenamiento, Competencia (main page -> torneos -> partidos), Votaciones.
- **Área administrativa:** Productos, Órdenes, Usuarios.
- **Área financiera:** Pagos, and everything that exists in Finanzas today.
- **El resto:** everything else.

Each area has a landing page ("Panel") with cards shaped for the caller's role, and the server decides the scope (player = self, coach = their workspaces, admin = club; finance = club-wide for any active workspace admin; coaches see no club money). The organizer product (tournament accounts) and the team-owner navigation do not change.

**Owner input (verbatim):** "Area deportiva: Entrenamiento / Competencia - Pagina principal -> torneos -> partidos / Votaciones. Area administrativa: Productos / Ordenes / Usuarios. Area financiera: Pagos / El resto de lo que existe en finanzas. El resto."

**Unchanged:** every existing route and page (no URL is removed or renamed, so bookmarks, notification and e-mail links keep working); the tournament-account nav (`tournamentOnly` items and the rest of what a tournament account sees today); the team-owner nav (`config-nav-team-owner.jsx`); `GET /insights/competitive` and `/insights/training` (same cards, same numbers; new cards are added, none removed or renamed); all finance write paths.

**Releases:** A1 (API: `GET /insights/financial`, starts now) -> W1 (web: area nav behind a flag + the three landing pages + the Competencia hub, starts now, ships after A1 is in prod) -> A2a (API: sports cards from events only, starts now) -> A2b (API: sports cards from the unified Participation rows, **waits for the fold-in P1 + M-P**) -> W2 (web: the new sports cards) -> F (flip the flag in prod, owner OK) -> C (remove the old nav and the flag, after 14 days). An opus review gates every release.

---

## 0. Decision log

| # | Decision (recommended) | Rejected alternatives and why |
|---|---|---|
| D1 | **Areas are nav groups (subheaders), not items.** The sidebar's group = `{subheader, items}` (`components/nav-section/vertical/nav-section-vertical.jsx`); a subheader collapses on click and is not a link. Each area's FIRST item is its landing page, "Panel deportivo" / "Panel administrativo" / "Panel financiero". | (a) One top-level item per area with children: an item with children is not a link in this nav (`hooks.jsx`: `hasChild && !enabledRootRedirect` renders a `div`), so the landing page would need `enabledRootRedirect` globally (changes every parent item, e.g. Analítica) or a hidden child. (b) Areas as separate pages with their own tab bar and no sidebar entries: hides daily screens (Asistencia, Pagos) one click deeper. |
| D2 | **Entrenamiento = one parent item with two children**: "Asistencia" (today's `nav_trainings` "Entrenamientos", `/dashboard/attendance`) and "Sesiones de entrenamiento" (`/dashboard/training-sessions`). The training cards live on "Panel deportivo". | (a) A separate Entrenamiento landing page: a fourth page with the same cards as Panel deportivo. (b) Two flat items: the owner names one concept, "Entrenamiento". |
| D3 | **Competencia = one item -> a hub page `/dashboard/deportiva/competencia`**: a strip of the competitive cards (same request and SWR key as Panel deportivo, so no extra call when cached), the list of the club's competitions ("Torneos del Club", `GET /club-tournaments?workspace_id=`), each opening the existing Torneos del Club screen preselected on it (`/dashboard/club-tournaments?competition=<id>`, whose "Partidos" tab is the owner's "-> partidos"), and a "Todos los partidos" button to `/dashboard/events` (the current "Partidos" list, which also shows friendlies and matches outside any competition). The sidebar items "Partidos" and "Torneos del Club" are removed; their routes stay. | (a) Competencia points straight at `/dashboard/club-tournaments`: no "página principal" as the owner asked, and friendlies/matches without a competition disappear from the nav. (b) Rebuild tournament and match screens inside the hub: rewrites `engagement/*`, which the fold-in W1 is rewriting right now. |
| D4 | **Área financiera is flat** (no "Finanzas" parent): Panel financiero, Pagos, Pagos totales (admin), Gastos, Cuentas bancarias, Presupuesto, Torneos, Resumen financiero (finance admins). Each item keeps today's gate. | Keep the "Finanzas" parent inside the area: a group inside a group; the owner said "the rest of what exists in Finanzas" belongs to the area. |
| D5 | **El resto:** top group (subheader `SportsManage 9.0.1`, as today) holds Inicio and Calendario; a last group "Más" holds Documentos, Tienda, Analítica (Rendimiento, Goleadores y asistencias, Llegadas tarde) and Guía de inicio. Order of groups: top, Área deportiva, Área administrativa, Área financiera, Más (the owner's order). | Analítica under Área deportiva (natural fit, but the owner listed only three sports items; offered as an owner decision, N2). Calendario under Área deportiva (it also holds "other" events and is the daily entry point; N3). |
| D6 | **Tournament accounts keep the old nav byte-for-byte.** The new builder is used only when the account product is `club` and the flag is on; a tournament account goes through today's `getNavData` + `filterNavByAccountType` unchanged. A node test pins the tournament nav (titles and paths) to today's output. | Run the area nav for both products: the tournament account would get an "Área financiera" holding Pagos and Pagos totales, a visible change outside the scope. |
| D7 | **The new nav filter is pure and drops empty groups.** `filterClubNav(groups, {role, isFinanceAdmin})` applies `roles` (Cognito role, as `nav-list.jsx` does today, with `previewRole` -> `user`), `financeAdmin`, and removes a group with no visible item (today a plain player sees an empty "Administración" subheader, and `Group` keys on `items[0].title`, which would crash on an empty group). The render-time role check in `nav-list.jsx` stays as a second line. | Keep filtering in the components: not testable with `node --test`, and the empty-subheader bug stays. |
| D8 | **Server decides, the web renders by `scope.kind`.** The landing pages never choose cards from the client role; they render whatever cards come back (`self` -> personal layout, `workspace`/`account` -> team layout). Unknown card ids are ignored (forward compatible: A2 adds cards without a web release). | Branch on `workspaceRole` in the page: two sources of truth; a coach previewing could see admin layouts with player data. |
| D9 | **`GET /insights/financial` (A1) is a separate service on the same route.** `FinancialInsightsService` reads charges, expenses, budget and bank accounts; it does NOT depend on Participation, so the router dispatches `financial` before the 503 check. Scope: `finance:manage` (`core/capabilities.capabilities_for`, memberships only) -> `account`; any other active member (coach included) -> `self` (own charges only: "coaches see no money" = no club money; their own debt is theirs). No active membership -> 403. | (a) Grow `InsightsService`: couples finance to Participation's 503 and to the fold-in's rewrite of that file. (b) 403 for coaches: they have their own charges, and "Pagos" is already theirs. |
| D10 | **Financial window is a month, not `days`.** `period=YYYY-MM` (default: the current month in America/Bogota). Period cards follow the existing web rules exactly (`income-budget.js::summarizeIncome`, `budget-logic.js::computeBudgetStatus`, `computeMonthBalance`, and the `GET /payment_requests/club?month=` rule: due date, else creation date). Snapshot cards (debt, cash, pending approvals) are "now". `days` is accepted and ignored for `financial`. | `days` for finance: the budget is monthly; a 90-day window matches no screen the treasurer uses. |
| D11 | **An admin's `workspace_id` narrows only per-category money.** With `workspace_id`, `collection`, `receivables`, `top_debtors` and `expenses_pending` are filtered by category (`user_group` on charges, `workspace_id` on expenses); `budget`, `month_balance` and `cash` are club-wide only and are OMITTED (the response says so in `scope.clubWideOmitted: true`). | Show them labeled "club-wide": mixed scopes on one page read as wrong numbers. |
| D12 | **A player's own charges come from `user_index`** (exists on the `PaymentRequest` table: `user_id` + `created_time`, declared in `infra/.../sportsmanage_infra_stack.py`, unused by the API today; `_user_gsi` is already read from env) with an `account_id` filter re-checked in Python; fallback to `list_all(account)` filtered in memory when the index is missing (`is_missing_index`). | `list_filtered(user_id=...)`: a FULL TABLE SCAN across every account (`payment_requests_repo_ddb.py:127`). `list_all` + filter as the primary path: reads ~2.5k club rows for one player. |
| D13 | **Feature flag for the nav regroup:** `VITE_NAV_PILLARS` (`on`/`off`, default `off`, read in `config-global.js`), plus a per-browser override `localStorage.navPillars = 'on' | 'off'` for the owner to try it in prod before the flip. Landing pages and the Competencia hub are reachable by URL with the flag off (nothing links to them), so they can be smoke-tested in prod first. | (a) No flag: the regroup is user-visible to every club member at once, with no way back but a revert. (b) A per-account setting in the API: an API + web release for a temporary switch. |
| D14 | **No route moves in this plan.** New routes only: `/dashboard/deportiva`, `/dashboard/deportiva/competencia`, `/dashboard/administrativa`, `/dashboard/financiera`. Old paths keep their pages (so no redirect is needed); the only URL change is the optional `?competition=<id>` preselect on `/dashboard/club-tournaments`. | Move pages under `/dashboard/<area>/...` with redirects: every deep link (payment e-mails, OneSignal notifications, `router.push` calls in 20+ files) would go through a redirect for no user gain. |
| D15 | **Panel administrativo v1 uses existing endpoints, no new API.** Admin only (`AdminOnlyGuard`). Tiles: Órdenes by status (`GET /orders`, counts of `pending`/`processing`/`paid`), Productos (`GET /products`: active count), Usuarios (`GET /users?workspace_id=` of the selected category: active count; the Cognito-backed list the Usuarios page already loads), each tile linking to its page. | (a) A new `GET /insights/administrative`: no spec pillar, no metric the owner asked for; three cheap reads the admin pages already make. (b) No landing page: the owner asked for an area per pillar; three counts cost nothing. |
| D16 | **Preview mode:** when an admin previews as coach/player (`previewRole`), the landing pages show an info banner "La vista previa no cambia los paneles: ves tus datos de administrador" and still render the server's answer. | Add a narrowing `as=self` parameter now: safe (it can only narrow) but new API surface for a QA tool; deferred (section 9). |

---

## 1. Facts verified in code (develop @ 9cf4a1a, 2026-11-26)

### 1.1 Navigation today

Built by `web/src/layouts/config-nav-dashboard.jsx::getNavData(t)`, filtered in `web/src/layouts/dashboard/layout.jsx::filterNavByAccountType(navGroups, accountType, isFinanceAdmin)` (drops `clubOnly` on tournament accounts, `tournamentOnly` on club accounts, `financeAdmin` when not a finance admin) and, at render time, by `roles` in `components/nav-section/{vertical,mini,horizontal}/nav-list.jsx` against `currentRole = previewRole ? 'user' : user.role` (`nav-vertical.jsx:25`; `user.role` is the Cognito `custom:role`, `admin` or `user`; a coach is a per-workspace membership role and has Cognito role `user`, so a `coach` entry in `roles` has no effect today). `isFinanceAdmin` = `useClubFinance()` = any workspace with `role === 'admin'` and no `previewRole` (`sections/finanzas/club-finance.js::isClubFinanceAdmin`). Team owners get `getTeamOwnerNavData` instead. The default account type is `club` (`settings.account_type`).

| # | Group | Item (es) | Key | Path | roles | Flags | Route guard |
|---|---|---|---|---|---|---|---|
| 1 | SportsManage 9.0.1 | Inicio | `nav_home` | `/dashboard` | admin, user | | AuthGuard |
| 2 | | Calendario | `calendar` | `/dashboard/calendar` | admin, user | clubOnly | none extra |
| 3 | | Pagos | `payments` | `/dashboard/invoice/user-list` | admin, user | | none extra |
| 4 | | Documentos | `nav_documents` | `/dashboard/file-manager` | admin, user | | none extra |
| 5 | | Partidos | `nav_matches` | `/dashboard/events` (list of `type=match`, friendlies included) | admin, user | clubOnly | none extra |
| 6 | | Analítica (Rendimiento, Goleadores y asistencias, Llegadas tarde) | `analytics`, `nav_performance`, `nav_scorers_and_assists`, `metric_late_arrivals` | `/dashboard/analytics`, `/top`, `/late-arrives` | admin, user | clubOnly | none extra. Rendimiento = three external Looker Studio links (partners), not app data |
| 7 | | Tienda | `shop` | `/dashboard/shop` | admin, user | clubOnly | none extra |
| 8 | | Torneos del Club | `label_club_tournaments` | `/dashboard/club-tournaments` | admin, coach, user | clubOnly | ClubOnlyGuard. Admin/coach: `CompromisoAnalyticsView` (tabs Plantilla, Partidos, Compromiso); others: `MyTournamentsView` |
| 9 | | Torneos | `tournaments` | `/dashboard/tournament` | admin, user | **tournamentOnly** | TournamentOnlyGuard |
| 10 | | Guía de inicio | `nav_getting_started_guide` | `/dashboard/guide` | admin, user | | none extra |
| 11 | | Entrenamientos (Asistencia) | `nav_trainings` | `/dashboard/attendance` | admin, user | clubOnly | none extra |
| 12 | | Sesiones de entrenamiento | `label_training_sessions` | `/dashboard/training-sessions` | admin, coach, user | clubOnly | ClubOnlyGuard |
| 13 | | Votaciones | `nav_votes` | `/dashboard/votaciones` | admin, user | clubOnly | none extra |
| 14 | Administración | Usuarios | `users` | `/dashboard/user` | **admin** | | none extra (nav-only gate) |
| 15 | | Pagos Totales | `nav_total_payments` | `/dashboard/invoice` | **admin** | | AdminOnlyGuard (account role) |
| 16 | | Productos | `nav_products` | `/dashboard/product` | **admin** | clubOnly | AdminOnlyGuard |
| 17 | | Ordenes | `nav_orders` | `/dashboard/order` | **admin** | clubOnly | AdminOnlyGuard |
| 18 | | Finanzas: Gastos, Cuentas bancarias, Presupuesto, Torneos, Resumen financiero | `label_finanzas`, `label_expenses`, `label_bank_accounts`, `label_budget`, `label_finanzas_tournaments`, `label_finanzas_summary` | `/dashboard/finanzas`, `/accounts`, `/budget`, `/torneos`, `/summary` | (none) | **financeAdmin**, clubOnly | ClubOnlyGuard + ClubFinanceGuard |

Observations: a plain player sees an empty "Administración" subheader (all its items are role-hidden at render); `/dashboard/user`, `/dashboard/analytics*`, `/dashboard/calendar`, `/dashboard/attendance` have no route guard beyond auth (out of scope, listed in section 9). Pages are lazily registered in `web/src/routes/sections/dashboard.jsx` (`lazy(() => import('src/pages/dashboard/...'))`, children of the `dashboard` route inside `DashboardLayout` + `AuthGuard`); paths in `web/src/routes/paths.js` (pure JS, importable by `node --test`). Locales: `web/src/locales/langs/{es,en}/common.json`. Dashboard pages use `DashboardContent` (`maxWidth={false}` chrome). Web unit tests: 15 `*.test.js` files under `node --test`, pure `.js` only (no JSX, relative imports with explicit `.js`, see `utils/stat-permissions.test.js`). Guards: `utils/no-tour-term.test.js` (no "tour" outside walktour) and, from fold-in P2, no "booker".

### 1.2 Insights today (`GET /insights/{pillar}`)

`api/api/insights.py` (CLUB_ONLY soft guard in `app.py:90`; gate `admin|coach|user`; `days` 7..365, default 90; 503 when `get_insights_service()` is None, i.e. `PARTICIPATION_TABLE_NAME` unset; 404 unknown pillar, `financial` included; 403 `ScopeError`). `InsightsService` (`services/insights_service.py`): scope from `membership_svc.get_user_account_memberships` -> `core/insights.resolve_scope`; events from `EventRepo.list_by_account_window` (details only), rows from `ParticipationRepo.list_by_user` (self) or `list_by_account` (team), filtered by `core.participation.is_booker_row`.

| Pillar | Scope | Cards (id: fields) |
|---|---|---|
| competitive | self | `player`: matchesTotal, matchesPlayed, goals, assists, mvp, yellowCards, redCards, goalsPerMatch |
| competitive | workspace, account | `team_record`: played, wins, draws, losses, goalsFor, goalsAgainst; rankings top 5 `top_scorers`, `top_assists`, `discipline`, `mvp` |
| training | self | `attendance`: sessionsTotal, sessionsAttended, attendancePct, late |
| training | workspace, account | `attendance_summary`: sessionsTotal, membersTracked, averageAttendancePct; rankings top 5 `lowest_attendance`, `highest_attendance` (userId, name, attended, total, pct) |

No web code calls `/insights` yet (`git grep insights web/src` only hits the event details "insights" list, unrelated).

**Fold-in impact (plan `2026-11-25-participation-fold-in.md`, P0 merged, P1 in progress):** P1.5 changes `InsightsService` to filter with `has_attendance` instead of `is_booker_row`, deletes `services/participation_reads.py` and the sync getters in `di.py`, and keeps the numbers identical (verified by `verify_fold.py` against `/insights/competitive` and `/training`). After the fold, rows carry `rsvp`, `attended`, `late`, `called_up`, `lineup_status`, `minutes`, `roster_entry_id`, `workspace_id`, the stats, and `guest: true` for guests; today `minutes` and call-ups live only on `lineup#` rows that the insights ignore. Consequence for this plan: cards that need minutes, call-ups or competitions played can only be built on the unified rows.

### 1.3 Finance data that exists to compute financial cards

| Source | Read path (tenant-checked) | Fields used | Rule already in code |
|---|---|---|---|
| Charges (`PaymentRequest`) | `PaymentRequestsRepo.list_all(account_id)` (`account_id_index`, paginated); `user_index` (`user_id`, `created_time`) exists in infra but is unused; `list_filtered` is a table SCAN | `user_id`, `user_group` (workspace), `user_price`, `paid_amount` (legacy rows: paid -> total), `payment_status` (`paid`, `partial`, `pending`, `overdue`, `approval_pending`, `canceled`), `due_date`, `create_date`, `category`, `payment_request_to.name` | debt: `core/finance_debt.py` (`OPEN_STATES`, `outstanding`, `debt_by_user`; `PaymentRequestService.debt_by_user` has no route); paid: `payment_request_service.paid_amount_of`; month: `core/finance_month.month_key_of(due_date) or month_key_of(create_date)` (same as `GET /payment_requests/club?month=`); web income rule `sections/finanzas/income-budget.js::summarizeIncome` (excludes canceled) |
| Expenses | `ExpenseRepo.list_filtered(account_id, workspace_id, date_from, date_to, status, ...)` (`account_id_index`, paginated) | `status` (`pendiente`, `aprobado`, `rechazado`, `pagado`), `total_amount`, `paid_amount`, `expense_date`, `budget_item_id`, `budget_quantity`, `workspace_id`, `tournament_id`, `tournament_line_id` | web `budget-logic.js::filterCountedExpenses` (not `rechazado`) and `computeBudgetStatus` (in-budget by `budget_item_id` of an item with quantity that month, else out of budget) |
| Monthly budget | `BudgetItemRepo.list_by_account`, `BudgetQuantityRepo.list_for_month(account, None, month)`; pure `core/budget_model.monthly_budget` (`GET /budgets?period=`) | `unit_cost`, `quantity`, line `amount` | `computeMonthBalance` (web): expected = income billed - budgeted expenses; actual = collected - all spent |
| Bank accounts | `BankAccountService.list_accounts(None, account_id)` -> `balance_of` (opening + adjustments - expense payments; 2 queries per account) | `name`, `is_active`, `balance` | web `finanzas-summary-view.jsx` shows balances and net |
| Finance tournaments | `FinanceTournamentService.summary` (`compute_summary`: expected vs real, 2 reads per tournament) | | out of v1 (section 3.4) |
| Currency | `services/bank_account_service.account_currency(account_svc, account_id)` (`settings.currency`, default COP) | | |
| Gate | `core/capabilities.capabilities_for(CLUB, memberships, account_id)` -> `finance:manage` (any active workspace admin) | | `ClubFinanceAdminChecker`, `services/finance_access.py` |

Prod sizes (from the spec and step-4 notes, at the time of writing): about 2,466 charges; finance tables (expenses, bank accounts) were empty at the spec date (2026-11-23) and are new; 279 events; about 5.1k Participation rows. API test baseline at the fold-in base was 1344 passed, 6 skipped; record the fresh count before A1.

---

## 2. The new navigation (club accounts, flag on)

```
SportsManage 9.0.1
  Inicio                         /dashboard                          all
  Calendario                     /dashboard/calendar                 all
Área deportiva
  Panel deportivo   (NEW)        /dashboard/deportiva                all
  Entrenamiento                  (parent)
    Asistencia                   /dashboard/attendance               all
    Sesiones de entrenamiento    /dashboard/training-sessions        all
  Competencia       (NEW hub)    /dashboard/deportiva/competencia    all
  Votaciones                     /dashboard/votaciones               all
Área administrativa                                                  (Cognito admin only; group hidden otherwise)
  Panel administrativo (NEW)     /dashboard/administrativa           admin
  Productos                      /dashboard/product                  admin
  Órdenes                        /dashboard/order                    admin
  Usuarios                       /dashboard/user                     admin
Área financiera
  Panel financiero  (NEW)        /dashboard/financiera               all (cards by server scope)
  Pagos                          /dashboard/invoice/user-list        all
  Pagos totales                  /dashboard/invoice                  admin
  Gastos                         /dashboard/finanzas                 financeAdmin
  Cuentas bancarias              /dashboard/finanzas/accounts        financeAdmin
  Presupuesto                    /dashboard/finanzas/budget          financeAdmin
  Torneos                        /dashboard/finanzas/torneos         financeAdmin
  Resumen financiero             /dashboard/finanzas/summary         financeAdmin
Más
  Documentos                     /dashboard/file-manager             all
  Tienda                         /dashboard/shop                     all
  Analítica                      (parent: Rendimiento, Goleadores y asistencias, Llegadas tarde)   all
  Guía de inicio                 /dashboard/guide                    all
```

"all" = `roles: ['admin', 'user']` (every club member; coaches have Cognito role `user`). All club items keep `clubOnly: true` where they had it (harmless: this tree is only built for club accounts, D6).

### 2.1 Mapping of every current item (nothing lost)

| Current item | Restriction today | New place | Change |
|---|---|---|---|
| Inicio | | top group | none |
| Calendario | clubOnly | top group | none (N3) |
| Pagos | | Área financiera > Pagos | moved |
| Documentos | | Más | moved (the walktour copy "find Documentos in the sidebar" stays true) |
| Partidos | clubOnly | Competencia hub button "Todos los partidos" | nav item removed, route kept (D3) |
| Analítica (3 children) | clubOnly | Más > Analítica | moved (N2) |
| Tienda | clubOnly | Más | moved |
| Torneos del Club | clubOnly | Competencia hub list -> `/dashboard/club-tournaments?competition=<id>` | nav item removed, route kept (D3) |
| Torneos (organizer) | **tournamentOnly** | tournament nav, unchanged | not in the club tree; tournament accounts keep the old nav (D6) |
| Guía de inicio | | Más | moved |
| Entrenamientos (Asistencia) | clubOnly | Área deportiva > Entrenamiento > Asistencia | moved + relabeled (N4) |
| Sesiones de entrenamiento | clubOnly | Área deportiva > Entrenamiento > Sesiones de entrenamiento | moved |
| Votaciones | clubOnly | Área deportiva > Votaciones | moved |
| Usuarios | **admin** | Área administrativa > Usuarios | moved |
| Pagos Totales | **admin** | Área financiera > Pagos totales | moved (N5) |
| Productos | **admin**, clubOnly | Área administrativa > Productos | moved |
| Ordenes | **admin**, clubOnly | Área administrativa > Órdenes | moved |
| Finanzas (5 children) | **financeAdmin**, clubOnly | Área financiera, flat (D4) | moved, parent removed |
| (new) Panel deportivo, Competencia hub, Panel administrativo (admin), Panel financiero | | as above | added |

Visibility check per persona (club account): a player sees top, Área deportiva (5 entries), Área financiera (Panel financiero, Pagos), Más; no Área administrativa subheader (D7). A coach (Cognito `user`, workspace coach) sees the same items as a player (as today); the Panels show team cards because the server scopes them. A workspace admin who is not a Cognito admin sees the finance items (financeAdmin) but not Pagos totales nor Área administrativa (as today). A Cognito admin who is also a workspace admin sees everything. An admin in preview sees the player tree (as today).

---

## 3. The landing pages

Every page: `DashboardContent` (default chrome, `maxWidth={false}` when not compact, as the other dashboard pages), `CustomBreadcrumbs` heading = the area name, a filter row, cards in a `Grid` (xs 12, md 6, lg 4 for stats; md 6 for rankings), loading skeletons, an `EmptyContent` per error class (403: "No tienes acceso a este resumen", 503: "Los resúmenes no están disponibles por ahora", other: "No se pudo cargar el resumen"), and links to the area's screens.

### 3.1 Panel deportivo `/dashboard/deportiva` (all club members)

Two requests: `GET /insights/training?days=` and `GET /insights/competitive?days=` (+ `workspace_id` when the filter is set). Filters: window (`Últimos 30 / 90 / 365 días`, default 90); category select only for `workspace`/`account` scope, options = `scope.workspaceIds` (coach) or every workspace (`allWorkspaces`, admin), default "Todas".

| Scope (server) | Card | Metrics | Endpoint / card id | Release |
|---|---|---|---|---|
| self (player) | Mi asistencia | sessions attended / total, attendance %, late | training `attendance` | W1 (live API) |
| self | Mis números | matches played / total, goals, assists, MVP, yellow, red, goals per match | competitive `player` | W1 |
| self | Minutos y convocatorias | minutes played, called up, starts, competitions played | competitive `player_callups` (NEW) | A2b + W2 |
| workspace (coach) / account (admin) | Récord del equipo | played, W/D/L, GF/GA | competitive `team_record` | W1 |
| workspace / account | Goleadores, Asistencias, Disciplina, MVP | top 5 | competitive `top_scorers`, `top_assists`, `discipline`, `mvp` | W1 |
| workspace / account | Asistencia del equipo | sessions, members tracked, average % | training `attendance_summary` | W1 |
| workspace / account | Menor / mayor asistencia | top 5 | training `lowest_attendance`, `highest_attendance` | W1 |
| workspace / account | Asistencia por jugador | every tracked member (attended/total/%), sorted by % asc, max 60 rows | training `attendance_by_player` (NEW) | A2b + W2 |
| workspace / account | Reparto de minutos | per player minutes and matches called up, top 10 by minutes + total minutes | competitive `minutes_spread` (NEW) | A2b + W2 |
| workspace / account | Por competencia | per competition: name, played, W/D/L, GF/GA | competitive `competition_records` (NEW) | A2a + W2 |
| account (admin) / workspace | Carga de entrenamiento | per workspace: sessions in window, sessions per week (window/7), average attendance % | training `training_load` (NEW; sessions from events in A2a, the attendance column in A2b) | A2a/A2b + W2 |

Links: Asistencia, Sesiones de entrenamiento, Competencia, Votaciones. No money on this page (debt lives in Panel financiero).

### 3.2 Competencia hub `/dashboard/deportiva/competencia` (all club members)

- Strip: `team_record` (team scope) or `player` (self) from the SAME `GET /insights/competitive?days=90` key as Panel deportivo (SWR dedupes).
- "Torneos del Club": `useGetEngagementTournaments(selectedWorkspace.id)` for admins/coaches (already used by `compromiso-analytics-view.jsx`; it reads `GET /club-tournaments?workspace_id=`) and `useGetEngagementTournamentsForUser(user.id, workspaceId)` for players (as `MyTournamentsView`), both in `actions/engagement.js` (import only; the fold-in W1 edits that file), one card per competition (name, season/dates if present, and its `competition_records` row when A2a is live), click -> `/dashboard/club-tournaments?competition=<id>`.
- Button "Todos los partidos" -> `/dashboard/events`.
- `/dashboard/club-tournaments` learns `?competition=<id>`: the initial selection of its tournament selector (both `CompromisoAnalyticsView` and `MyTournamentsView`); an unknown id falls back to today's default. This is a 5-10 line change in `sections/engagement/tournament-selector.jsx` or its callers; schedule it after the fold-in W1 merged (W1 edits `engagement/*`) or keep it to the selector only.

### 3.3 Panel administrativo `/dashboard/administrativa` (Cognito admin; `AdminOnlyGuard`)

| Tile | Metric | Source (existing) |
|---|---|---|
| Órdenes | pending, processing, paid (counts); link to Órdenes | `GET /orders` (admin sees the account's orders; statuses `services/order_rules.ORDER_STATUSES`) via `actions/order.js` |
| Productos | active products; link to Productos | `GET /products` via `actions/product.js` |
| Usuarios | active members of the selected category; link to Usuarios | `useGetUsers(selectedWorkspace)` (`actions/user.js`) |

No new endpoint (D15). Pure counting helpers in `sections/areas/admin-panel-logic.js` (+ test).

### 3.4 Panel financiero `/dashboard/financiera` (all club members)

One request: `GET /insights/financial?period=YYYY-MM[&workspace_id=]`. Filters: month (`DatePicker` with `views={['year','month']}` as in `finanzas/view/budget-view.jsx`, dayjs, never a native input), category select only for `account` scope (reuse `FinanceCategoryFilter`).

| Scope | Card | Metrics | Card id |
|---|---|---|---|
| self (player, coach, any non-finance-admin) | Mis pagos | outstanding (debt), open charges, overdue charges and amount, next due date and amount | `my_payments` |
| account (finance admin) | Recaudo del mes | billed, collected, pending, charges, paid in full, collection % | `collection` |
| account | Cartera | outstanding now, overdue amount and count, open charges, debtors | `receivables` |
| account | Mayores saldos | top 5 debtors: name, outstanding, has overdue | `top_debtors` |
| account (club-wide only) | Gastos vs presupuesto | budgeted, spent in budget, out of budget, all spent, remaining, progress %, over | `budget` |
| account (club-wide only) | Balance del mes | expected, actual | `month_balance` |
| account (club-wide only) | Caja | total balance, per active bank account name and balance | `cash` |
| account | Gastos por aprobar / por pagar | pending approval (count, amount), approved unpaid (count, amount) | `expenses_pending` |

Links: Pagos (everyone), Pagos totales (Cognito admin), Gastos, Presupuesto, Resumen financiero (finance admin).

### 3.5 `GET /insights/financial` (A1, NEW)

**Route:** the existing `GET /insights/{pillar}` with `pillar=financial`; params `workspace_id` (optional, narrows), `period` (optional `YYYY-MM`, regex `MONTH_PATTERN`, default current month America/Bogota), `days` accepted and ignored. Gate unchanged (`admin|coach|user`; `team_owner` 401), CLUB_ONLY soft guard (already on the router). Status: 200; 403 no active membership or `workspace_id` outside the caller's scope; 422 bad `period`; 503 only if the financial service cannot be built (independent of Participation).

**Response:** `{"pillar": "financial", "scope": {"kind": "self"|"account", "workspaceIds": [...]|null, "clubWideOmitted": bool}, "period": "YYYY-MM", "currency": "COP", "generatedAt": ISO, "cards": [...]}`; money as plain numbers (int when integral, via `core.finance_money.plain_number`), never Decimal.

**Scope (pure, `core/financial_insights.resolve_financial_scope(memberships, account_id, requested_workspace_id)`):**
- `finance:manage` in `capabilities_for(CLUB, memberships, account_id)` -> `account`; `workspace_id` narrows to that workspace (not checked against the admin's memberships, same as `resolve_scope` for admins: finance is club-wide).
- else, active memberships -> `self` with the caller's workspaces; a `workspace_id` outside them -> `ScopeError`.
- none -> `ScopeError`. Memberships come from DynamoDB only (never the JWT role).

**Metrics (pure functions, each with literal-number tests):**
- `my_payments(rows, today)`: over the caller's rows only: `outstanding` = sum `finance_debt.outstanding`; `openCharges` = rows in `OPEN_STATES`; `overdueCharges`/`overdueAmount` = status `overdue`; `nextDueDate`/`nextDueAmount` = the open row with the earliest `due_date >= today` (else null). No other person's data: assert with `json.dumps` that only the caller's charge fields appear and `payment_request_to` is never echoed.
- `collection(rows, period)`: rows whose month key (`due_date`, else `create_date`) equals `period` and status not `canceled` (nor the defensive `rejected`): `billed` = sum `user_price`, `collected` = sum `paid_amount_of`, `pending` = max(billed - collected, 0), `charges`, `paidFull` (status `paid` or paid >= price), `collectionPct` = round(collected*100/billed) (0 when billed is 0). Parity test with `income-budget.test.js` cases.
- `receivables(rows)`: snapshot over every row: `outstanding`, `overdueAmount`, `overdueCharges`, `openCharges`, `debtors` (users with outstanding > 0).
- `top_debtors(rows, top=5)`: by `debt_by_user`, desc, tie by user id; `name` = `payment_request_to.name` of that user's most recent row (`created_time`), else ""; `hasOverdue`. Rows: `{userId, name, outstanding, hasOverdue}` (no e-mail).
- `budget(items, quantities, expenses_of_month)`: lines from `core/budget_model.monthly_budget`; counted expenses = not `rechazado`; in budget = `budget_item_id` of a line of that month; returns `budgeted`, `spentInBudget`, `outOfBudget`, `outOfBudgetCount`, `spentAll`, `remaining`, `progressPct` (0..100; 100 when budget 0 and spend > 0), `over`. Parity test with `budget-logic.test.js::computeBudgetStatus` cases.
- `month_balance(collection, budget)`: `expected` = billed - budgeted; `actual` = collected - spentAll.
- `cash(bank_accounts_with_balance)`: active accounts only (`is_active` not False), `total`, `rows: [{id, name, balance}]` sorted by name.
- `expenses_pending(expenses)`: all-time `pendiente` (count, sum `total_amount`) and `aprobado` with `paid_amount < total_amount` (count, sum of the remainder).

**Sources per request:**
| Scope | Reads | Notes |
|---|---|---|
| self | memberships (1 query), account (1 get, currency), `PaymentRequestsRepo.list_by_user(account_id, user_id)` (NEW, `user_index`, paginated, account filter + Python re-check; fallback `list_all` filtered when the index is missing) | tens of rows |
| account | memberships, account, `list_all(account)` (about 2.5k rows, 3-6 pages), `ExpenseRepo.list_filtered(account, workspace)` once (all expenses; month and status filtered in memory), `BudgetItemRepo.list_by_account`, `BudgetQuantityRepo.list_for_month(account, None, period)`, `BankAccountService.list_accounts(None, account)` (1 + 2 per bank account) | about 8 + 2 x bank accounts DynamoDB calls, no Cognito call; with `workspace_id` the budget/quantity/bank reads are skipped (D11) |

**Cost target:** p95 under 1.5 s for the admin card on prod data, under 300 ms for self; the service logs one INFO line `financial insights scope=<kind> rows=<n> ms=<t>` (no PII) to measure it. If it grows past the target: a per-request memo is enough first; stored snapshots stay a spec non-goal until measured (spec 8.3).

**Out of v1:** finance tournaments (`compute_summary` per tournament, 2 reads each; the hub links to Finanzas > Torneos), monthly trends/series, the per-concept income breakdown (it exists on Presupuesto), overdue surcharges (`overdue_price`; debt follows `finance_debt`, as documented), orders revenue as its own card (order charges are already inside `collection` by their dates), the tournament-product Financial pillar and the team-owner payment card (spec role table rows 4-5), the coach's view of their team's debts (owner: coaches see no money), stored snapshots, the `as=self` preview parameter.

---

## 4. Global constraints

- Solo-dev git: commits on `develop` (API dev auto-deploys on push; Vercel builds the web), release to `main` for prod; repo-local identity = the `juandavid9611` noreply address (Vercel blocks other authors); do not touch `marketing/`; commit only what the task names. Every commit message ends with a blank line and `Co-Authored-By:` naming the model that wrote it; PR descriptions end with `🤖 Generated with [Claude Code](https://claude.com/claude-code)`. Code and comments in English; UI copy in Spanish (es) and English (en).
- Read-only API work: no new table, index, env var (other than the web's `VITE_NAV_PILLARS`), or Lambda permission. `user_index` already exists; before A1 goes to `main`, confirm it on the prod table (`aws dynamodb describe-table --table-name <prod PaymentRequest> --query 'Table.GlobalSecondaryIndexes[].IndexName'`); the fallback covers a missing index anyway.
- Scope only from DynamoDB memberships; `workspace_id` only narrows; a `self` response holds only the caller's numbers.
- Coordination with the fold-in: do not edit `services/insights_service.py`, `core/participation.py`, `repositories/participation_repo_ddb.py`, `services/participation_*`, nor the fold-in's web files (`actions/club-events*.js`, `utils/club-event-view.js`, `sections/club-event/**`, `sections/engagement/**`, `sections/attendance/**`, `sections/overview/app/next-events.jsx`, `sections/calendar/**`) until fold-in P1 (API) or W1 (web) is merged. `api/di.py` and `api/api/insights.py` are touched by both plans: rebase before merging, keep each change small. No infra merge and no `develop`->`main` release of this plan between the fold-in's freeze and unfreeze (M-P steps 4-10).
- Checks before claiming a task done (record counts in the commit/PR):
  - API: `cd /Users/juan.arevalo/repos/sportsmanage/api && .venv/bin/python -m pytest tests -q`
  - Web (project-wide): `cd /Users/juan.arevalo/repos/sportsmanage/web && npm run lint && npm run build && node --test`
- Review gate: an opus review of each release's diff before it goes to `main`.

---

## 5. A1: `GET /insights/financial` (API, ships alone, can start now)

**Owner OK:** none (read-only). **Rollback:** revert the release; the web shows the 404 empty state.

### A1.1 (J) Pure core `api/core/financial_insights.py` + `api/tests/test_financial_insights_core.py`
Produces: `FinancialScope(kind, workspace_ids, club_wide_omitted)`; `resolve_financial_scope(memberships, account_id, requested_workspace_id)` (raises `core.insights.ScopeError`); `my_payments(rows, today)`, `collection(rows, period)`, `receivables(rows)`, `top_debtors(rows, top=5)`, `budget(items, quantities, expenses, period)`, `month_balance(collection_stats, budget_stats)`, `cash(accounts)`, `expenses_pending(expenses)`; `filter_by_workspace(rows, workspace_ids, key)`. Reuse `core.finance_debt` (`OPEN_STATES`, `outstanding`, `debt_by_user`), `core.finance_month.month_key_of`, `core.budget_model.monthly_budget`, `core.capabilities`. Move the `_paid_of` rule to `core/finance_debt.paid_amount(row)` only if needed (keep `payment_request_service.paid_amount_of` as an alias).
- [ ] Step 1: failing tests, one per rule above, with literal numbers: canceled excluded from collection; a legacy `paid` row without `paid_amount` counts in full; month key falls back to `create_date`; `rechazado` never counts; an expense of a budget item without quantity that month is out of budget; budget 0 with spend gives progress 100; a disabled/foreign/workspace-less membership grants nothing; admin narrowing sets `club_wide_omitted`; a player asking for a foreign workspace raises; `top_debtors` ties by user id and never returns e-mail; Decimal inputs and None fields do not crash; division by zero never happens. Parity: copy the fixtures of `web/src/sections/finanzas/income-budget.test.js` and `budget-logic.test.js` (`computeBudgetStatus`, `computeMonthBalance`) and assert the same totals.
- [ ] Step 2: run, see `ModuleNotFoundError`. Step 3: implement. Step 4: pass, whole suite. Step 5: commit `feat(api): pure financial pillar core (scope, collection, receivables, budget, cash)`.

### A1.2 (J) `PaymentRequestsRepo.list_by_user(account_id, user_id)` + moto test
`query_all` on `self._user_gsi` (`user_index`, `Key("user_id").eq(user_id)`, `FilterExpression=Attr("account_id").eq(account_id)`), Python re-check of `account_id`; on `is_missing_index` -> `[r for r in self.list_all(account_id) if r.get("user_id") == user_id]` with a WARNING. Tests in `api/tests/finance/test_payment_requests_user_index.py` (moto, copy the table setup of `test_payment_request_subject_index.py`): pagination, another account's row with the same user id is dropped, missing index falls back. Do NOT change `list_filtered` (its callers keep their behavior). Commit `feat(api): read a user's charges from user_index`.

### A1.3 (J) `api/services/financial_insights_service.py` + `api/tests/test_financial_insights_service.py`
`FinancialInsightsService(membership_svc, account_svc, payment_repo, expense_repo, budget_item_repo, budget_quantity_repo, bank_account_svc, clock)`; `get(*, user_id, account_id, workspace_id=None, period=None) -> dict` (envelope of 3.5; `period` default = `clock()` in America/Bogota formatted `YYYY-MM`; invalid -> `ValueError` -> 422 in the router). Fakes only. Cases: (a) self reads `list_by_user` and never `list_all`/expenses/budget/bank (fakes that raise); response has no other user's id/name; (b) coach = self; (c) finance admin gets the seven account cards; (d) narrowed admin gets four cards and `clubWideOmitted: true`, and the budget/bank fakes are not called; (e) foreign workspace for a player -> `ScopeError`; (f) no membership -> `ScopeError`; (g) JSON-serializable (no Decimal); (h) currency from the account (default COP); (i) the INFO timing line carries no names. Commit `feat(api): FinancialInsightsService`.

### A1.4 (M) Router, DI, tests
`api/api/insights.py`: add `period: str | None = Query(None, pattern=MONTH_PATTERN)` and `fin: FinancialInsightsService | None = Depends(get_financial_insights_service)`; when `pillar == "financial"` dispatch to `fin` (503 if None) BEFORE the Participation 503 check; map `ScopeError` 403, `ValueError` 422. `api/di.py::get_financial_insights_service()` (builds from the existing getters: `get_membership_service`, `get_account_service`, `PaymentRequestsRepo`, `ExpenseRepo`, budget repos, `get_bank_account_service`; None + warning on failure). Tests `api/tests/test_insights_api.py`: financial 200 passes `user_id`, `account_id`, `workspace_id`, `period`; financial works when the Participation service is None; `period=2026-13` 422; ScopeError 403; tournament account in enforce mode 403 (existing pattern). Update `tests/test_insights_service.py:205` only if its expectation changes (it should not: `InsightsService` still answers `UnknownPillar` for `financial`). Commit `feat(api): GET /insights/financial`.

### A1.5 (M) Docs
`ARCHITECTURE.md` "Pillar insights (v1)": replace "financial is not available" with a Financial subsection (scope rule, period, cards and fields, sources, D11 narrowing, cost, limits); "Debt from charges": note the first route that exposes it. Commit `docs: document the financial pillar`.

**Release A1:** PR to `develop`, CI, opus review, merge, release to `main`. Verify: Lambda `Successful`; unauthenticated `GET /insights/financial` is 401/403; read-only in-process run of `FinancialInsightsService` against prod data with a fake membership resolver for one admin and one player, compared by hand with Finanzas > Resumen financiero and Presupuesto for the same month (collected, spent, balances must match).

---

## 6. W1: area nav (flag), landing pages, Competencia hub (web; build now, release after A1 is in prod)

**Owner OK:** none for the release (flag off in prod). The flip is F. **Rollback:** flag off (env + redeploy) or revert.

### W1.1 (J) Pure nav model `web/src/layouts/nav-areas.js` + `nav-areas.test.js`
- `buildClubAreaNav({ t, paths, icons })` -> the tree of section 2 (plain objects: `subheader`, `items[{key, title, path, icon, roles, financeAdmin, clubOnly, children}]`; every item has a stable `key` for React keys and tests).
- `filterClubNav(groups, { role, isFinanceAdmin })` (D7): role filter, financeAdmin filter, empty groups and empty parents dropped.
- `isAreaNavEnabled(envValue, storedValue)`: `storedValue` `'on'|'off'` wins, else `envValue === 'on'`.
- Tests (`node --test`, `paths` imported from `../routes/paths.js`, `t = (k) => k`, icons as strings): every path of the old club nav (list in the test, from section 1.1, minus the two removed items) appears in the new tree, plus the 4 new paths; "Partidos" and "Torneos del Club" are reachable from the hub (assert their paths are exported as `COMPETENCIA_LINKS`); player sees no `admin` item and no administrative group; finance admin sees the five finance items; Cognito admin without finance sees Pagos totales but no Gastos; no group is empty after filtering; keys unique.
- Extract today's `filterNavByAccountType` into `web/src/layouts/nav-filter.js` (pure, same body) and add a test that pins the tournament-account result: given a stub of today's `getNavData` items, the tournament filter returns exactly today's titles and paths (D6). Commit `feat(web): pure area nav model and filters`.

### W1.2 (M) Wire the nav: `config-global.js`, `config-nav-dashboard.jsx`, `layouts/dashboard/layout.jsx`
`CONFIG.navAreas = import.meta.env.VITE_NAV_PILLARS ?? 'off'`; add the var to `web/.env.example` and the `web/CLAUDE.md` env table. `config-nav-dashboard.jsx` exports `getClubAreaNavData(t)` = `buildClubAreaNav({ t, paths, icons: ICONS })` (icons: Panel deportivo `solar:cup-star-bold-duotone`, Entrenamiento `solar:running-round-bold`, Competencia `solar:football-bold-duotone`, Panel administrativo `solar:case-round-bold-duotone`, Panel financiero `solar:wallet-money-bold-duotone`; existing SVG icons for the rest; the two `solar:` names already used in today's nav are verified, check the others on icon-sets.iconify.design before use). In `layout.jsx`: if team owner -> as today; else if account type `club` and `isAreaNavEnabled(CONFIG.navAreas, localStorage.navPillars)` -> `filterClubNav(getClubAreaNavData(t), { role: previewRole ? 'user' : user.role, isFinanceAdmin })`; else today's path. Keep `getNavData` untouched. Commit `feat(web): area navigation behind VITE_NAV_PILLARS`.

### W1.3 (J) Insights hooks and card model
- `web/src/utils/axios.js` endpoints: `insights: '/insights'`.
- `web/src/actions/insights.js`: `useGetInsights(pillar, { workspaceId, days, period, enabled = true })` (SWR key `/insights/<pillar>?<sorted params>`, `revalidateOnFocus: false`, `dedupingInterval: 60000`), returning `{ insights, insightsLoading, insightsError, insightsStatus }` (HTTP status for the 403/404/503 states).
- `web/src/sections/areas/insight-cards.js` (pure) + test: `CARD_SPECS` id -> `{ titleKey, kind, fields: [{ key, labelKey, format: 'int'|'pct'|'money'|'ratio'|'date' }] }` for every card id of section 3 (W2 cards included, so W2 is data only), `cardsToView(response, t)` (drops unknown ids, keeps server order, formats with `fCurrency` for money using `response.currency`), `scopeLayout(scope)` -> `'self'|'team'`. Tests: unknown ids dropped; a `self` response never maps to a team layout; money formatting uses the currency; missing fields render "0"/"-".
- Components `web/src/sections/areas/components/insight-stats-card.jsx`, `insight-ranking-card.jsx`, `insight-card-grid.jsx` (skeletons, empty and error states), `area-filters.jsx` (window select, category select, month `DatePicker views={['year','month']}`), `preview-banner.jsx` (D16). Use existing patterns (`Card`, `CardHeader`, `Label`, `EmptyContent`, `Iconify`), `variant="soft"` for secondary buttons, no emoji. Commit `feat(web): insights hooks and card components`.

### W1.4 (J) Pages and routes
- Views: `sections/areas/view/sports-panel-view.jsx` (3.1), `competition-hub-view.jsx` (3.2), `admin-panel-view.jsx` (3.3) + `sections/areas/admin-panel-logic.js` (+ test), `finance-panel-view.jsx` (3.4); `sections/areas/view/index.js`.
- Pages: `src/pages/dashboard/areas/{sports,competition,admin,finance}.jsx` (Helmet title like the neighbours).
- Routes `web/src/routes/sections/dashboard.jsx`: lazy imports; `deportiva` (index -> sports panel, `competencia` -> hub) inside `ClubOnlyGuard`; `administrativa` inside `ClubOnlyGuard` + `AdminOnlyGuard`; `financiera` inside `ClubOnlyGuard` (no finance guard: players use it; the server scopes it).
- `web/src/routes/paths.js`: `dashboard.areas = { sports: '/dashboard/deportiva', competition: '/dashboard/deportiva/competencia', admin: '/dashboard/administrativa', finance: '/dashboard/financiera' }`.
- `/dashboard/club-tournaments?competition=<id>` preselect (3.2): after the fold-in W1 merged; until then the hub links without the param (the selector's default) and the task is W2.4.
- Commit `feat(web): area landing pages and the Competencia hub`.

### W1.5 (M) Locales `web/src/locales/langs/{es,en}/common.json`
New keys (es / en): `nav_area_sports` Área deportiva / Sports area; `nav_area_admin` Área administrativa / Administration area; `nav_area_finance` Área financiera / Finance area; `nav_more` Más / More; `nav_sports_panel` Panel deportivo / Sports overview; `nav_admin_panel` Panel administrativo / Administration overview; `nav_finance_panel` Panel financiero / Finance overview; `nav_training` Entrenamiento / Training; `nav_attendance` Asistencia / Attendance; `nav_competition` Competencia / Competition; `label_all_matches` Todos los partidos / All matches; `label_area_window` Periodo / Period; `label_last_n_days` Últimos {{count}} días / Last {{count}} days; `label_all_categories` (reuse if it exists); `insight_error_forbidden` No tienes acceso a este resumen / You do not have access to this overview; `insight_error_unavailable` Los resúmenes no están disponibles por ahora / Overviews are not available right now; `insight_error_generic` No se pudo cargar el resumen / The overview could not be loaded; `insight_preview_banner` La vista previa no cambia los paneles: ves tus datos de administrador / Preview does not change the overviews: you see your admin data; one `insight_card_<id>` title and one `insight_field_<field>` label per card and field of section 3 (es titles: Mi asistencia, Mis números, Minutos y convocatorias, Récord del equipo, Goleadores, Asistencias de gol, Disciplina, MVP, Asistencia del equipo, Menor asistencia, Mayor asistencia, Asistencia por jugador, Reparto de minutos, Por competencia, Carga de entrenamiento, Mis pagos, Recaudo del mes, Cartera, Mayores saldos, Gastos vs presupuesto, Balance del mes, Caja, Gastos por aprobar). Keep existing keys and values (`nav_orders` stays "Ordenes" unless N6). A node test asserts every `titleKey`/`labelKey` of `CARD_SPECS` and every nav key of `buildClubAreaNav` exists in both files. Commit `feat(web): area and insight copy (es, en)`.

**Checks:** lint, build, `node --test` (new tests: nav-areas, nav-filter, insight-cards, admin-panel-logic, locale keys). Manual smoke on Vercel preview with `localStorage.navPillars='on'`: as Cognito admin + finance admin, as workspace admin only, as coach, as player (and as admin in preview mode), on a club account and on a tournament account (old nav, unchanged); every item of section 2.1 opens its page; Panel financiero admin numbers equal Finanzas > Resumen financiero / Presupuesto for the same month; mobile drawer and mini nav. **Review gate:** opus review. **Release W1:** to `main` with `VITE_NAV_PILLARS` unset in Vercel Production (off); set `on` in Preview.

---

## 7. A2: new sports cards

### A2a (J) Events-only cards (can start now; API release on its own)
Pure functions in `api/core/insights.py` (new functions only, no edit of existing ones): `competition_records(match_events, competitions_by_id)` -> card `competition_records` rows `{competitionId, name, played, wins, draws, losses, goalsFor, goalsAgainst}` (events with `competition_id`; name from `ClubTournamentRepo`/`CompetitionService` of the account; unknown -> ""), and `training_load(training_events, workspaces_by_id, days)` -> card `training_load` rows `{workspaceId, name, sessions, perWeek}`. Tests in `tests/test_insights_core.py` (new test functions only). Wiring into `InsightsService._team_cards` is a 4-line change to `services/insights_service.py`: **do it after fold-in P1 is merged to develop** (it rewrites that file); if P1 is late, wire through a small wrapper in `services/insights_cards_ext.py` called from the router and fold it in later. Card copy is already in W1.5. Tests: service fakes for competition names and workspaces; a player never receives these cards.

### A2b (J) Row cards (WAIT for fold-in P1 merged AND M-P done in prod)
On the unified rows (`has_attendance`, `called_up`, `minutes`, `lineup_status`, `roster_entry_id`; guests excluded from rankings as today):
- self: `player_callups` `{minutes, calledUp, starts, competitionsPlayed}` (competitions = distinct `competition_id` of match events where the row is `called_up`).
- team: `minutes_spread` (top 10 by minutes: `{userId, name, minutes, calledUp}` + stats `totalMinutes`), `attendance_by_player` (the full `team_training` table, max 60 rows, sorted by pct asc), and the attendance column of `training_load` (average % per workspace, from the same per-member table).
Tests ported on the fold-in's row fixtures; the existing card numbers must not change (compare with the fold-in's `verify_fold.py` snapshot cards). **Gate:** fold-in P1 merged, M-P done, `reconcile_fold.py` exit 0.

## 8. W2, F, C

- **W2 (M):** nothing to code for rendering (the card specs exist since W1.3); add the hub's per-competition row (A2a) to the competition cards, the `?competition=` preselect (after the fold-in W1), and a node test with an A2 response fixture. Checks + smoke + opus review.
- **F (flag flip, owner OK):** owner tries prod with `localStorage.navPillars='on'` for a few days; then set `VITE_NAV_PILLARS=on` in Vercel Production and redeploy. Announce in the club's channel ("el menú ahora está agrupado por áreas"). Rollback: set `off`, redeploy (2-3 minutes), or users can be told to clear nothing (the flag is build-time).
- **C (cleanup, 14 days after F with no rollback):** delete the old club branch of `getNavData` (keep the tournament items: rename to `getTournamentNavData`, still pinned by the W1.1 test), the flag and the `localStorage` override, and update `ARCHITECTURE.md` section 4 (navigation). Opus review.

### Release order and dependency on the fold-in

| Release | Depends on | Can start | Ships |
|---|---|---|---|
| A1 | nothing (finance tables only) | now | as soon as reviewed (not inside the fold-in freeze) |
| W1 | A1 in prod (Panel financiero), live competitive/training | now | after A1; flag off in prod |
| A2a | pure part none; wiring after fold-in P1 merged (or the wrapper) | now | after P1 merged |
| A2b | fold-in P1 + M-P done | after M-P | after M-P + 48 h with no reconcile drift |
| W2 | A2a (and A2b for its cards); `?competition=` after fold-in W1 | after A2a | anytime after |
| F | W1 in prod + owner trial | after W1 | owner OK |
| C | F + 14 days | | |

### Risks and rollback

| Risk | How it shows | Mitigation / rollback |
|---|---|---|
| Users cannot find a screen after the regroup | feedback | flag, owner trial first, the "Más" group, Inicio unchanged; rollback = flag off |
| A tournament account's nav changes | W1.1 pin test fails | D6; the test blocks the merge |
| A player sees another person's money | review focus 1 | pure scope tests, `json.dumps` absence tests, self path never calls `list_all` |
| Financial numbers disagree with Resumen financiero / Presupuesto | manual compare at A1 release | parity tests against the web logic fixtures; fix forward |
| `user_index` missing or partial in prod | WARNING log | fallback to `list_all` filtered (same rows) |
| Admin request slow on big history | INFO timing line | memo, then time-bounded reads; snapshots only if measured (spec 8.3) |
| Merge conflicts with the fold-in | rebase pain | file ownership rules in section 4; A2 wiring waits |
| Release lands inside the fold-in freeze | | never release to `main` between M-P steps 4 and 10 |
| Preview mode confuses an admin | | D16 banner |
| Empty subheader / crash on empty group | | D7 filter drops empty groups (test) |

---

## 9. Needs the owner's decision (recommended defaults in bold)

1. **N1 Competencia shape:** **a hub page with competitive strip, the list of Torneos del Club and "Todos los partidos"** (D3) vs Competencia pointing straight at Torneos del Club.
2. **N2 Analítica:** **stays in "Más"** (literal reading of "el resto") vs moved under Área deportiva (Goleadores y Llegadas tarde are sports data; Rendimiento is partner links).
3. **N3 Calendario:** **top group next to Inicio** vs Área deportiva.
4. **N4 Labels:** **"Asistencia" for today's "Entrenamientos" item, under "Entrenamiento"**; landing items named **"Panel deportivo / administrativo / financiero"**; last group named **"Más"**; areas spelled with accents (**"Área"**).
5. **N5 Pagos totales:** **Área financiera** (it is the admin view of the charges) vs Área administrativa.
6. **N6 Accent fix** "Ordenes" -> "Órdenes" in the existing key: **yes** (one-word copy change).
7. **N7 Finance flat vs parent:** **flat** inside Área financiera (D4).
8. **N8 Panel administrativo v1:** **three tiles from existing endpoints** (D15) vs no landing page vs a new endpoint later.
9. **N9 Coaches in Panel financiero:** **see only their own charges** (D9) vs page hidden for coaches.
10. **N10 Admin narrowing:** **club-wide cards omitted when a category is chosen** (D11).
11. **N11 Rollout:** **flag + owner trial in prod via `localStorage`, then flip** (D13) vs direct release.
12. **N12 Preview mode:** **banner, real admin data** (D16) vs adding `as=self` now.

## 10. Deferred / open

1. `as=self|workspace` narrowing parameter for previews and for a coach who wants their personal card (today a coach who also plays sees team cards only; ARCHITECTURE known limit).
2. Financial pillar for the tournament product (organizer, team owner) and a team-owner payment card (spec role table).
3. Finance tournaments card (per tournament expected vs real) once their count is known; `overdue_price` in debt.
4. Monthly trends (collected/spent over 6 months), per-concept breakdown on the landing.
5. Route guards missing today on `/dashboard/user`, `/dashboard/invoice/new` and `:id/edit`, `/dashboard/analytics*`, `/dashboard/calendar`, `/dashboard/attendance` (nav-only gates; the API enforces, but the pages open).
6. Moving pages under `/dashboard/<area>/...` URLs with redirects (not needed, D14).
7. Breadcrumbs of existing pages naming the area ("Área financiera / Gastos") once the flag is flipped.
8. Person+date and workspace indexes on Participation when insights p95 > 1 s (fold-in section 14).
9. Stored snapshots (spec non-goal until a pillar is measured slow).
10. Guests in sports rankings (fold-in deferred 5).

## 11. Review focus

1. A `self` financial response never contains another person's id, name or amounts; the self path never reads the account's charges (A1.1, A1.3).
2. `finance:manage` comes only from memberships; a disabled membership grants nothing; a coach never gets an account-scope financial card (A1.1).
3. Financial numbers equal the web rules (parity tests) and the prod screens for one month (A1 release check).
4. The tournament-account nav is unchanged (pin test) and every current club nav path is still reachable (W1.1).
5. No existing route removed or renamed; old URLs open (W1 smoke).
6. A2b changes no existing card number (compare with the fold-in snapshots).
7. No release to `main` inside the fold-in freeze; no edits to the fold-in's files before its P1/W1 merged.
