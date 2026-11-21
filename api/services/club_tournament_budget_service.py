"""Budget of a club tournament: what the club expects to collect and spend, and what really happened.

Example (Daniel): the registration costs 5,000,000, 30 players pay 200,000 each, plus other costs (coach, referees,
transport, kits...). The budget answers "how much profit do we expect" and, later, "how much did we really make".

Storage: the budget is the `budget` map of the ClubTournament item (no new table or index):
    {price_per_player: Decimal, currency, revision: int, updated_at, updated_by,
     lines: [{id: "tbl_<hex>", name, category (EXPENSE_CATEGORIES), amount: Decimal, per_player: bool, notes?}]}
It is written with an update expression on `budget` only (never a rewrite of the tournament item), guarded by the
tenant and by the revision that was read (optimistic lock), so a tournament edit or another admin's save is never
silently lost. Tournaments without `budget` behave exactly as before.

Access: finance belongs to the club (docs/plans/finance-backend.md section 1): `ClubFinanceAdminChecker` on every
route; `workspace_id` never decides access. Only the tenant is checked (another club's tournament => 404).
"""
import logging
import uuid
from datetime import datetime
from decimal import ROUND_CEILING, Decimal
from typing import Any

from api.schemas.finance_constants import EXPENSE_CATEGORIES
from api.schemas.payments import BulkPutPaymentRequest
from core.finance_money import new_id, plain_number
from repositories.bank_account_repo_ddb import ConditionFailed
from services.bank_account_service import FinanceError, account_currency, iso_date, money, now_iso

logger = logging.getLogger(__name__)

LINE_ID_PREFIX = "tbl"
CHARGE_CATEGORY = "Torneos"  # payment request category of the tournament charges (same word as the expenses)
_CHARGE_NAMESPACE = uuid.UUID("5b0f4c1e-6a43-4f53-9a43-7d1d1c0a7a10")
_MAX_CHARGE_ATTEMPTS = 20

# Reasons in `skipped` of POST /budget/charges (the web translates them).
SKIP_ALREADY_CHARGED = "already_charged"  # has a non-canceled charge of this tournament
SKIP_NO_USER = "no_user"  # a guest of the roster, without an account in the app
SKIP_USER_NOT_FOUND = "user_not_found"  # the roster points at a user that no longer exists


# ── Pure rules (no I/O) ────────────────────────────────────────────────────────

def normalize_budget(body, current: dict[str, Any] | None, currency: str) -> dict[str, Any]:
    """Validate a PUT body against the stored budget and return the new `budget` map (without revision/audit).

    Line ids are stable: an existing line sends its id back and keeps it; a new line has no id and gets
    `tbl_<hex>`. An id that is not in the stored budget (or repeated) is rejected, so clients cannot invent ids
    that expenses would point at."""
    known_ids = {line["id"] for line in (current or {}).get("lines", [])}
    seen: set[str] = set()
    lines = []
    for index, line in enumerate(body.lines):
        where = f"lines[{index}]"
        line_id = (line.id or "").strip() or None
        if line_id is not None:
            if line_id not in known_ids:
                raise FinanceError(422, f"{where}.id {line_id!r} is not a line of this budget (omit it for a new line)")
            if line_id in seen:
                raise FinanceError(422, f"{where}.id {line_id!r} is repeated")
        else:
            line_id = new_id(LINE_ID_PREFIX)
        seen.add(line_id)
        name = line.name.strip()
        if not name:
            raise FinanceError(422, f"{where}.name cannot be blank")
        if line.category not in EXPENSE_CATEGORIES:
            raise FinanceError(422, f"{where}.category must be one of {', '.join(EXPENSE_CATEGORIES)}")
        stored = {
            "id": line_id,
            "name": name,
            "category": line.category,
            "amount": money(line.amount, field=f"{where}.amount"),
            "per_player": bool(line.per_player),
        }
        notes = (line.notes or "").strip()
        if notes:
            stored["notes"] = notes
        lines.append(stored)
    return {
        "price_per_player": money(body.price_per_player, field="price_per_player", allow_zero=True),
        "currency": currency,
        "lines": lines,
    }


def budget_line_ids(tournament: dict[str, Any] | None) -> set[str]:
    return {line["id"] for line in ((tournament or {}).get("budget") or {}).get("lines", [])}


def _wire_budget(tournament: dict[str, Any], currency: str) -> dict[str, Any]:
    budget = tournament.get("budget")
    out = {
        "tournament_id": tournament["id"],
        "tournament_name": tournament.get("name"),
        "workspace_id": tournament.get("workspace_id"),
        "configured": budget is not None,
        "price_per_player": None,
        "currency": currency,
        "lines": [],
        "revision": 0,
        "updated_at": None,
        "updated_by": None,
    }
    if budget is not None:
        out.update({
            "price_per_player": plain_number(budget.get("price_per_player")),
            "currency": budget.get("currency") or currency,
            "lines": [
                {
                    "id": line["id"],
                    "name": line.get("name"),
                    "category": line.get("category"),
                    "amount": plain_number(line.get("amount")),
                    "per_player": bool(line.get("per_player")),
                    "notes": line.get("notes"),
                }
                for line in budget.get("lines", [])
            ],
            "revision": int(budget.get("revision") or 0),
            "updated_at": budget.get("updated_at"),
            "updated_by": budget.get("updated_by"),
        })
    return out


def _dec(value) -> Decimal:
    if value is None:
        return Decimal("0")
    return value if isinstance(value, Decimal) else Decimal(str(value))


def charge_id(account_id: str, tournament_id: str, user_id: str, attempt: int) -> str:
    """Deterministic payment request id (32 hex, like the others) of the `attempt`-th charge of a player.

    Attempt n = how many of the player's charges for this tournament were canceled: two simultaneous calls compute
    the same id and the conditional put lets only one of them write."""
    return uuid.uuid5(_CHARGE_NAMESPACE, f"club-tournament-charge:{account_id}:{tournament_id}:{user_id}:{attempt}").hex


def _status(row: dict[str, Any]) -> str | None:
    value = row.get("payment_status")
    return getattr(value, "value", value)


def compute_summary(budget: dict[str, Any] | None, roster: list[dict[str, Any]], charges: list[dict[str, Any]],
                    expenses: list[dict[str, Any]], paid_of) -> dict[str, Any]:
    """Expected vs real numbers of a tournament (all Decimal). Pure: the caller passes the stored rows.

    - expected: players = roster entries (users and guests); income = players x price; a line costs its amount, or
      amount x players when `per_player`; profit = income - costs; break-even price = costs / players rounded up to
      the unit (None without players).
    - real: charges = payment requests of the tournament that are not canceled; collected = sum of what was paid
      (`paid_of`, legacy `paid` rows count in full); pending = what is still owed; a player "paid in full" when every
      charge of theirs is covered. Spent = expenses of the tournament that are not rejected (their total, committed
      money), per budget line; expenses without a line or whose line was removed from the budget are "unassigned".
      Real profit to date = collected - spent.
    """
    budget = budget or {}
    price = _dec(budget.get("price_per_player"))
    players = len(roster)

    lines_out = []
    costs = Decimal("0")
    for line in budget.get("lines", []):
        amount = _dec(line.get("amount"))
        expected_total = amount * players if line.get("per_player") else amount
        costs += expected_total
        lines_out.append({"id": line["id"], "name": line.get("name"), "category": line.get("category"),
                          "per_player": bool(line.get("per_player")), "amount": amount,
                          "expected_total": expected_total, "spent": Decimal("0"), "paid": Decimal("0")})
    income = price * players
    break_even = (costs / players).to_integral_value(rounding=ROUND_CEILING) if players else None

    live = [c for c in charges if _status(c) != "canceled"]
    billed = sum((_dec(c.get("user_price")) for c in live), Decimal("0"))
    collected = sum((paid_of(c) for c in live), Decimal("0"))
    pending = sum((max(Decimal("0"), _dec(c.get("user_price")) - paid_of(c)) for c in live), Decimal("0"))
    by_user: dict[str, list[dict[str, Any]]] = {}
    for c in live:
        by_user.setdefault(c.get("user_id") or c["id"], []).append(c)
    paid_full = sum(1 for rows in by_user.values()
                    if all(paid_of(c) >= _dec(c.get("user_price")) for c in rows))

    by_line = {line["id"]: line for line in lines_out}
    spent_total = paid_total = unassigned = unassigned_paid = Decimal("0")
    counted = 0
    for expense in expenses:
        if expense.get("status") == "rechazado":
            continue
        counted += 1
        total, paid = _dec(expense.get("total_amount")), _dec(expense.get("paid_amount"))
        spent_total += total
        paid_total += paid
        line = by_line.get(expense.get("tournament_line_id") or "")
        if line is None:
            unassigned += total
            unassigned_paid += paid
        else:
            line["spent"] += total
            line["paid"] += paid
    for line in lines_out:
        line["remaining"] = line["expected_total"] - line["spent"]

    return {
        "configured": bool(budget),
        "price_per_player": price,
        "players": players,
        "players_with_user": sum(1 for r in roster if r.get("user_id")),
        "expected": {
            "income": income,
            "costs": costs,
            "profit": income - costs,
            "break_even_price": break_even,
            "lines": lines_out,
        },
        "real": {
            "charged_players": len(by_user),
            "paid_full_players": paid_full,
            "billed": billed,
            "collected": collected,
            "pending": pending,
            "spent": spent_total,
            "spent_paid": paid_total,
            "unassigned_spent": unassigned,
            "unassigned_paid": unassigned_paid,
            "expenses_count": counted,
            "profit": collected - spent_total,
        },
    }


def _plain_tree(value):
    """Decimal -> JSON number everywhere inside dicts/lists."""
    if isinstance(value, dict):
        return {k: _plain_tree(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain_tree(v) for v in value]
    return plain_number(value) if isinstance(value, Decimal) else value


# ── Service ────────────────────────────────────────────────────────────────────

class TournamentBudgetService:
    def __init__(self, tournaments, rosters, account_svc, *, payment_requests=None, expenses=None, users=None):
        self.tournaments = tournaments  # ClubTournamentRepo: get(id, account_id) (tenant checked), set_budget
        self.rosters = rosters  # ClubRosterRepo: list_by_tournament(id, account_id)
        self.account_svc = account_svc
        self.payment_requests = payment_requests  # PaymentRequestService (creation rules + notifications)
        self.expenses = expenses  # ExpenseRepo: list_filtered(account_id, tournament_id=...)
        self.users = users  # UserRepo: get(user_id, account_id)

    def _roster(self, tournament_id: str, account_id: str) -> list[dict[str, Any]]:
        rows = self.rosters.list_by_tournament(tournament_id, account_id)
        return sorted(rows, key=lambda r: (r.get("created_at", ""), r["id"]))

    def _tournament_or_404(self, tournament_id: str, account_id: str) -> dict[str, Any]:
        item = self.tournaments.get(tournament_id, account_id)  # another club => None
        if not item:
            raise FinanceError(404, "Tournament not found")
        return item

    def list_budgets(self, account_id: str) -> list[dict[str, Any]]:
        """Every tournament of the club (all categories) with its budget, newest first: the finance screens use it
        to pick a tournament and a line (e.g. the expense form)."""
        currency = account_currency(self.account_svc, account_id)
        items = sorted(self.tournaments.list_by_account(account_id),
                       key=lambda t: (t.get("created_at", ""), t["id"]), reverse=True)
        return [{**_wire_budget(t, currency), "category": t.get("category", "")} for t in items]

    def get_budget(self, tournament_id: str, account_id: str) -> dict[str, Any]:
        tournament = self._tournament_or_404(tournament_id, account_id)
        return _wire_budget(tournament, account_currency(self.account_svc, account_id))

    def put_budget(self, tournament_id: str, body, account_id: str, user_id: str) -> dict[str, Any]:
        tournament = self._tournament_or_404(tournament_id, account_id)
        current = tournament.get("budget")
        current_revision = int((current or {}).get("revision") or 0)
        if body.revision is not None and body.revision != current_revision:
            raise FinanceError(409, "The budget was changed by someone else meanwhile; reload it and try again")
        currency = account_currency(self.account_svc, account_id)
        budget = normalize_budget(body, current, currency)
        budget.update({"revision": current_revision + 1, "updated_at": now_iso(), "updated_by": user_id})
        try:
            self.tournaments.set_budget(tournament_id, account_id, budget, expected_revision=current_revision)
        except ConditionFailed:
            raise FinanceError(409, "The budget was changed by someone else meanwhile; reload it and try again") from None
        return _wire_budget({**tournament, "budget": budget}, currency)

    # ── charges ──────────────────────────────────────────────────────────────

    def create_charges(self, tournament_id: str, body, account_id: str, user_id: str) -> dict[str, Any]:
        """One payment request per rostered player with an account: amount = price per player, concept
        "Torneo <name>", category "Torneos", filed under the tournament's category (workspace) and linked with
        `tournament_id`. Same creation path as POST /payment_requests (validation, notification).

        Idempotent: a player who already has a non-canceled charge of this tournament is skipped, and the id is
        deterministic (`charge_id`) with a conditional put, so a retry or two admins at once never charge twice.
        Guests (no user) and users that no longer exist are skipped with a reason. Answers
        `{created: [...], skipped: [...], errors: [...]}`."""
        tournament = self._tournament_or_404(tournament_id, account_id)
        budget = tournament.get("budget")
        price = _dec((budget or {}).get("price_per_player"))
        if not budget or price <= 0:
            raise FinanceError(422, "Set the tournament budget with a price per player above zero first")
        due = iso_date(body.due_date, field="due_date")
        svc = self.payment_requests
        # validated once for the whole call (422 before anything is written)
        allow, max_installments = svc._validate_installment_settings(
            body.allow_installments, body.max_installments, current_allow=False, current_max=None)

        charged: set[str] = set()
        canceled: dict[str, int] = {}
        for row in svc.tournament_charges(account_id, tournament_id):
            if _status(row) == "canceled":
                canceled[row.get("user_id")] = canceled.get(row.get("user_id"), 0) + 1
            else:
                charged.add(row.get("user_id"))

        name = tournament.get("name") or "Torneo"
        created, skipped, errors = [], [], []
        now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        for entry in self._roster(tournament_id, account_id):
            player = {"roster_entry_id": entry["id"], "user_id": entry.get("user_id"),
                      "name": entry.get("guest_name")}
            if not entry.get("user_id"):
                skipped.append({**player, "reason": SKIP_NO_USER})
                continue
            if entry["user_id"] in charged:
                skipped.append({**player, "reason": SKIP_ALREADY_CHARGED})
                continue
            user = self.users.get(entry["user_id"], account_id) if self.users is not None else None
            if not user:
                skipped.append({**player, "reason": SKIP_USER_NOT_FOUND})
                continue
            player["name"] = user.get("name") or user.get("email") or ""
            bulk = BulkPutPaymentRequest(
                createDate=now,
                dueDate=f"{due}T23:59:59",
                concept=f"Torneo {name}",
                description=f"Inscripción al torneo {name}",
                category=CHARGE_CATEGORY,
                group=tournament.get("workspace_id"),
                paymentRequestTo=[{"id": user["id"], "name": player["name"], "email": user.get("email", "")}],
                userPrice=price,
                allowInstallments=allow,
                maxInstallments=max_installments,
                tournamentId=tournament_id,
            )
            try:
                outcome = self._create_one(bulk, account_id, tournament_id, entry["user_id"],
                                           canceled.get(entry["user_id"], 0))
            except Exception as exc:  # one bad row never blocks the rest
                logger.exception("tournament charge failed for roster entry %s", entry["id"])
                errors.append({**player, "error": getattr(exc, "detail", None) or str(exc)})
                continue
            if outcome is None:
                skipped.append({**player, "reason": SKIP_ALREADY_CHARGED})
            else:
                charged.add(entry["user_id"])
                created.append({**player, "payment_request_id": outcome["id"]})
        return {"created": created, "skipped": skipped, "errors": errors}

    def _create_one(self, bulk, account_id: str, tournament_id: str, user_id: str, first_attempt: int):
        """The mapped new payment request, or None when a live charge of this player already holds the id."""
        svc = self.payment_requests
        for attempt in range(first_attempt, first_attempt + _MAX_CHARGE_ATTEMPTS):
            item_id = charge_id(account_id, tournament_id, user_id, attempt)
            rows = svc.bulk_create(bulk, account_id, item_id=item_id)
            if rows:
                return rows[0]
            # The id is taken: by a concurrent call (a live charge => already charged) or by an old canceled one
            # (try the next attempt). Strongly consistent: the winner may have written a moment ago.
            existing = svc.repo.get(item_id, account_id, consistent=True)
            if existing and _status(existing) != "canceled":
                return None
        raise RuntimeError("could not find a free id for the charge")

    # ── summary ──────────────────────────────────────────────────────────────

    def summary(self, tournament_id: str, account_id: str) -> dict[str, Any]:
        """Expected vs real (see `compute_summary`), computed here so the web and any report agree."""
        from services.payment_request_service import paid_amount_of

        tournament = self._tournament_or_404(tournament_id, account_id)
        roster = self._roster(tournament_id, account_id)
        charges = self.payment_requests.tournament_charges(account_id, tournament_id)
        expenses = self.expenses.list_filtered(account_id, tournament_id=tournament_id)
        out = compute_summary(tournament.get("budget"), roster, charges, expenses, paid_amount_of)
        out.update({
            "tournament_id": tournament_id,
            "tournament_name": tournament.get("name"),
            "currency": (tournament.get("budget") or {}).get("currency") or account_currency(self.account_svc, account_id),
        })
        return _plain_tree(out)
