"""Tournaments budgeted in Finanzas: what the club expects to collect and spend, and what really happened.

Daniel (2026-11-20): in Finanzas > Torneos the admin creates the club's OWN financial record of a tournament to
budget it first (registration, coach and other costs, expected players and price per player) and then sees the
real charges and expenses of that tournament against the budget. It does NOT depend on "Torneos del Club" (the
sports module: roster, matches).

Example: 30 players x 200,000 = 6,000,000 expected income; registration 5,000,000 + coach 1,000,000 + kits 50,000
per player => costs 7,500,000, expected profit -1,500,000, break-even price 250,000.

Storage: one item per tournament in the FinanceTournament table (key `id`, `account_id_index`):
    {id: "ftn_<hex>", account_id, workspace_id?, name, start_date?, end_date?, status, expected_players: int,
     price_per_player: Decimal, currency, notes?, revision: int, created_*, updated_*,
     lines: [{id: "ftl_<hex>", name, category (EXPENSE_CATEGORIES), amount: Decimal, per_player: bool, notes?}]}
Writes are guarded by the tenant and the revision read (optimistic lock => 409).

Links: payment requests (`tournament_id`) and expenses (`tournament_id`, `tournament_line_id`) point at it with
plain attributes (no index); the services of those entities validate them against this table.

Access: finance belongs to the club (docs/plans/finance-backend.md section 1): `ClubFinanceAdminChecker` on every
route; `workspace_id` is only a label. Another club's tournament => 404.
"""
import logging
import uuid
from datetime import datetime
from decimal import ROUND_CEILING, Decimal
from typing import Any

from fastapi import HTTPException

from api.schemas.finance_constants import EXPENSE_CATEGORIES
from api.schemas.finance_tournaments import MAX_EXPECTED_PLAYERS
from api.schemas.payments import BulkPutPaymentRequest
from core.finance_money import new_id, plain_number
from repositories.bank_account_repo_ddb import ConditionFailed
from repositories.user_repo_ddb import stored_name
from services.bank_account_service import (FinanceError, account_currency, iso_date, money, now_iso,
                                           require_club_workspace)
from services.payment_request_service import paid_amount_of

logger = logging.getLogger(__name__)

TOURNAMENT_ID_PREFIX = "ftn"
LINE_ID_PREFIX = "ftl"
TOURNAMENT_STATUSES = ("planeado", "en_curso", "cerrado")
CHARGE_CATEGORY = "Torneos"  # payment request category of the tournament charges (same word as the expenses)
_CHARGE_NAMESPACE = uuid.UUID("0c6f1f0e-3a4b-4c55-8f0e-2d9b6f5a7c31")
_MAX_CHARGE_ATTEMPTS = 20

# Reasons in `skipped` of POST /finance-tournaments/{id}/charges (the web translates them).
SKIP_ALREADY_CHARGED = "already_charged"  # has a non-canceled charge of this tournament
SKIP_NOT_MEMBER = "not_member"  # not an active member of any category of this club
SKIP_USER_NOT_FOUND = "user_not_found"  # the user no longer exists

CHARGE_FAILED_MESSAGE = "The charge could not be created"
CONFLICT_MESSAGE = "The tournament was changed by someone else meanwhile; reload it and try again"


# ── Pure rules (no I/O) ────────────────────────────────────────────────────────

def _dec(value) -> Decimal:
    if value is None:
        return Decimal("0")
    return value if isinstance(value, Decimal) else Decimal(str(value))


def normalize_lines(lines_in, current_lines: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Validate the cost lines of a body against the stored ones and return what is stored.

    Line ids are stable: an existing line sends its id back and keeps it; a new line has no id and gets
    `ftl_<hex>`. An id that is not stored (or repeated) is rejected, so clients cannot invent ids that expenses
    would point at."""
    known_ids = {line["id"] for line in current_lines or []}
    seen: set[str] = set()
    out = []
    for index, line in enumerate(lines_in):
        where = f"lines[{index}]"
        line_id = (line.id or "").strip() or None
        if line_id is not None:
            if line_id not in known_ids:
                raise FinanceError(422, f"{where}.id {line_id!r} is not a line of this tournament (omit it for a new line)")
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
        out.append(stored)
    return out


def _expected_players(value) -> int:
    if value < 0 or value > MAX_EXPECTED_PLAYERS:
        raise FinanceError(422, f"expected_players must be between 0 and {MAX_EXPECTED_PLAYERS}")
    return value


def _status_value(value: str) -> str:
    if value not in TOURNAMENT_STATUSES:
        raise FinanceError(422, f"status must be one of {', '.join(TOURNAMENT_STATUSES)}")
    return value


def _check_dates(start: str | None, end: str | None) -> None:
    if start and end and end < start:
        raise FinanceError(422, "end_date cannot be before start_date")


def charge_id(account_id: str, tournament_id: str, user_id: str, attempt: int) -> str:
    """Deterministic payment request id (32 hex, like the others) of the `attempt`-th charge of a user.

    Attempt n = how many of the user's charges for this tournament were canceled: two simultaneous calls compute
    the same id and the conditional put lets only one of them write."""
    return uuid.uuid5(_CHARGE_NAMESPACE, f"finance-tournament-charge:{account_id}:{tournament_id}:{user_id}:{attempt}").hex


def _pr_status(row: dict[str, Any]) -> str | None:
    value = row.get("payment_status")
    return getattr(value, "value", value)


def compute_summary(tournament: dict[str, Any], charges: list[dict[str, Any]], expenses: list[dict[str, Any]],
                    paid_of=paid_amount_of) -> dict[str, Any]:
    """Expected vs real numbers of a tournament (all Decimal). Pure: the caller passes the stored rows.

    - expected: income = expected_players x price; a line costs its amount, or amount x expected_players when
      `per_player`; profit = income - costs; break-even price = costs / expected_players rounded up to the unit
      (None without expected players).
    - real: charges = payment requests of the tournament that are not canceled; collected = what was paid
      (`paid_of`, legacy `paid` rows count in full); pending = what is still owed; charges paid in full vs all.
      Spent = expenses of the tournament that are not rejected (their total, committed money), per cost line;
      expenses without a line or whose line was removed are "unassigned". Real profit to date = collected - spent.
    """
    price = _dec(tournament.get("price_per_player"))
    players = int(tournament.get("expected_players") or 0)

    lines_out = []
    costs = Decimal("0")
    for line in tournament.get("lines") or []:
        amount = _dec(line.get("amount"))
        expected_total = amount * players if line.get("per_player") else amount
        costs += expected_total
        lines_out.append({"id": line["id"], "name": line.get("name"), "category": line.get("category"),
                          "per_player": bool(line.get("per_player")), "amount": amount,
                          "expected_total": expected_total, "spent": Decimal("0"), "paid": Decimal("0"),
                          "expenses_count": 0})
    income = price * players
    break_even = (costs / players).to_integral_value(rounding=ROUND_CEILING) if players else None

    live = [c for c in charges if _pr_status(c) != "canceled"]
    billed = sum((_dec(c.get("user_price")) for c in live), Decimal("0"))
    collected = sum((paid_of(c) for c in live), Decimal("0"))
    pending = sum((max(Decimal("0"), _dec(c.get("user_price")) - paid_of(c)) for c in live), Decimal("0"))
    paid_full = sum(1 for c in live if paid_of(c) >= _dec(c.get("user_price")))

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
            line["expenses_count"] += 1
    for line in lines_out:
        line["remaining"] = line["expected_total"] - line["spent"]

    return {
        "expected_players": players,
        "price_per_player": price,
        "expected": {
            "income": income,
            "costs": costs,
            "profit": income - costs,
            "break_even_price": break_even,
            "lines": lines_out,
        },
        "real": {
            "charges_count": len(live),
            "paid_full_charges": paid_full,
            "charged_users": len({c.get("user_id") or c["id"] for c in live}),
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


def plain_tree(value):
    """Decimal -> JSON number everywhere inside dicts/lists."""
    if isinstance(value, dict):
        return {k: plain_tree(v) for k, v in value.items()}
    if isinstance(value, list):
        return [plain_tree(v) for v in value]
    return plain_number(value) if isinstance(value, Decimal) else value


def wire_tournament(item: dict[str, Any]) -> dict[str, Any]:
    return plain_tree({
        "id": item["id"],
        "workspace_id": item.get("workspace_id"),
        "name": item.get("name"),
        "start_date": item.get("start_date"),
        "end_date": item.get("end_date"),
        "status": item.get("status") or "planeado",
        "expected_players": int(item.get("expected_players") or 0),
        "price_per_player": _dec(item.get("price_per_player")),
        "currency": item.get("currency"),
        "lines": [
            {"id": line["id"], "name": line.get("name"), "category": line.get("category"),
             "amount": _dec(line.get("amount")), "per_player": bool(line.get("per_player")),
             "notes": line.get("notes")}
            for line in item.get("lines") or []
        ],
        "notes": item.get("notes"),
        "revision": int(item.get("revision") or 0),
        "created_at": item.get("created_at"),
        "created_by": item.get("created_by"),
        "updated_at": item.get("updated_at"),
        "updated_by": item.get("updated_by"),
    })


# ── Service ────────────────────────────────────────────────────────────────────

class FinanceTournamentService:
    def __init__(self, tournaments, account_svc, workspaces, *, payment_requests=None, expenses=None, users=None,
                 membership=None):
        self.tournaments = tournaments  # FinanceTournamentRepo (tenant checked get, revision-guarded writes)
        self.account_svc = account_svc
        self.workspaces = workspaces  # WorkspaceRepo.get(workspace_id, account_id) (tenant checked)
        self.payment_requests = payment_requests  # PaymentRequestService (creation rules + notifications)
        self.expenses = expenses  # ExpenseRepo: list_filtered(account_id, tournament_id=...)
        self.users = users  # UserRepo: get(user_id, account_id) (NOT tenant checked: membership is)
        self.membership = membership  # MembershipService: get_user_account_memberships(user_id, account_id)

    def _get_or_404(self, tournament_id: str, account_id: str, *, consistent: bool = False) -> dict[str, Any]:
        item = self.tournaments.get(tournament_id, account_id, consistent=consistent)  # another club => None
        if not item:
            raise FinanceError(404, "Tournament not found")
        return item

    def _workspace(self, workspace_id: str | None, account_id: str) -> str | None:
        return require_club_workspace(self.workspaces, workspace_id, account_id) if workspace_id else None

    def _linked(self, tournament_id: str, account_id: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        charges = self.payment_requests.tournament_charges(account_id, tournament_id)
        expenses = self.expenses.list_filtered(account_id, tournament_id=tournament_id)
        return charges, expenses

    # ── reads ────────────────────────────────────────────────────────────────

    def list_tournaments(self, account_id: str, workspace_id: str | None = None) -> list[dict[str, Any]]:
        """Every tournament of the club (newest start first, then newest created), each with its `totals`
        (expected income/costs/profit and collected/spent) for the list screen: one sparse-index query per listed
        tournament for the charges (`subject_index`) and for the expenses (`tournament_id_index`); each reads only
        its own rows, never the club's whole history."""
        items = self.tournaments.list_by_account(account_id)
        if workspace_id:
            items = [i for i in items if i.get("workspace_id") == workspace_id]
        items.sort(key=lambda t: (t.get("start_date") or "", t.get("created_at") or "", t["id"]), reverse=True)
        if not items:
            return []
        charges: dict[str, list] = {}
        for row in self.payment_requests.charges_with_tournament(account_id, [i["id"] for i in items]):
            charges.setdefault(row.get("tournament_id"), []).append(row)
        expenses: dict[str, list] = {}
        for item in items:
            expenses[item["id"]] = self.expenses.list_filtered(account_id, tournament_id=item["id"])
        out = []
        for item in items:
            summary = compute_summary(item, charges.get(item["id"], []), expenses.get(item["id"], []))
            expected, real = summary["expected"], summary["real"]
            out.append({
                **wire_tournament(item),
                "totals": plain_tree({
                    "expected_income": expected["income"],
                    "costs": expected["costs"],
                    "expected_profit": expected["profit"],
                    "billed": real["billed"],
                    "collected": real["collected"],
                    "spent": real["spent"],
                    "real_profit": real["profit"],
                    "charges_count": real["charges_count"],
                    "expenses_count": real["expenses_count"],
                }),
            })
        return out

    def get_tournament(self, tournament_id: str, account_id: str) -> dict[str, Any]:
        return wire_tournament(self._get_or_404(tournament_id, account_id))

    def summary(self, tournament_id: str, account_id: str) -> dict[str, Any]:
        """Expected vs real (see `compute_summary`), computed here so the web and any report agree."""
        item = self._get_or_404(tournament_id, account_id)
        charges, expenses = self._linked(tournament_id, account_id)
        out = compute_summary(item, charges, expenses)
        out.update({"tournament_id": tournament_id, "tournament_name": item.get("name"),
                    "status": item.get("status") or "planeado",
                    "currency": item.get("currency") or account_currency(self.account_svc, account_id)})
        return plain_tree(out)

    # ── writes ───────────────────────────────────────────────────────────────

    def create_tournament(self, body, account_id: str, user_id: str) -> dict[str, Any]:
        name = body.name.strip()
        if not name:
            raise FinanceError(422, "name cannot be blank")
        start = iso_date(body.start_date, field="start_date") if body.start_date else None
        end = iso_date(body.end_date, field="end_date") if body.end_date else None
        _check_dates(start, end)
        now = now_iso()
        item: dict[str, Any] = {
            "id": new_id(TOURNAMENT_ID_PREFIX),
            "account_id": account_id,
            "name": name,
            "status": _status_value(body.status),
            "expected_players": _expected_players(body.expected_players),
            "price_per_player": money(body.price_per_player, field="price_per_player", allow_zero=True),
            "currency": account_currency(self.account_svc, account_id),
            "lines": normalize_lines(body.lines, []),
            "revision": 1,
            "created_at": now,
            "created_by": user_id,
            "updated_at": now,
            "updated_by": user_id,
        }
        workspace_id = self._workspace(body.workspace_id, account_id)
        for key, value in (("workspace_id", workspace_id), ("start_date", start), ("end_date", end),
                           ("notes", (body.notes or "").strip())):
            if value:
                item[key] = value
        self.tournaments.create(item)
        return wire_tournament(item)

    def update_tournament(self, tournament_id: str, body, account_id: str, user_id: str) -> dict[str, Any]:
        current = self._get_or_404(tournament_id, account_id)
        revision = int(current.get("revision") or 0)
        if body.revision != revision:
            raise FinanceError(409, CONFLICT_MESSAGE)
        fields = body.model_fields_set
        new = dict(current)
        if "name" in fields:
            name = (body.name or "").strip()
            if not name:
                raise FinanceError(422, "name cannot be blank")
            new["name"] = name
        if "status" in fields and body.status is not None:
            new["status"] = _status_value(body.status)
        if "expected_players" in fields and body.expected_players is not None:
            new["expected_players"] = _expected_players(body.expected_players)
        if "price_per_player" in fields and body.price_per_player is not None:
            new["price_per_player"] = money(body.price_per_player, field="price_per_player", allow_zero=True)
        if "lines" in fields and body.lines is not None:
            new["lines"] = normalize_lines(body.lines, current.get("lines"))
        if "workspace_id" in fields and body.workspace_id != current.get("workspace_id"):
            workspace_id = self._workspace(body.workspace_id, account_id)
            if workspace_id:
                new["workspace_id"] = workspace_id
            else:
                new.pop("workspace_id", None)
        for key in ("start_date", "end_date"):
            if key in fields:
                value = getattr(body, key)
                if value:
                    new[key] = iso_date(value, field=key)
                else:
                    new.pop(key, None)
        _check_dates(new.get("start_date"), new.get("end_date"))
        if "notes" in fields:
            notes = (body.notes or "").strip()
            if notes:
                new["notes"] = notes
            else:
                new.pop("notes", None)
        new.update({"revision": revision + 1, "updated_at": now_iso(), "updated_by": user_id})
        try:
            self.tournaments.replace(new, expected_revision=revision)
        except ConditionFailed:
            raise FinanceError(409, CONFLICT_MESSAGE) from None
        return wire_tournament(new)

    def delete_tournament(self, tournament_id: str, account_id: str) -> None:
        """Only a tournament without any charge or expense linked (any status): otherwise 409, close it instead,
        so no payment request or expense ever points at a tournament that does not exist."""
        current = self._get_or_404(tournament_id, account_id)
        charges, expenses = self._linked(tournament_id, account_id)
        if charges or expenses:
            raise FinanceError(
                409, f"The tournament has {len(charges)} charge(s) and {len(expenses)} expense(s) linked; "
                     "it cannot be deleted. Close it instead (status 'cerrado').")
        try:
            self.tournaments.delete(tournament_id, account_id, expected_revision=int(current.get("revision") or 0))
        except ConditionFailed:
            raise FinanceError(409, CONFLICT_MESSAGE) from None

    # ── charges ──────────────────────────────────────────────────────────────

    def _is_member(self, user_id: str, account_id: str) -> bool:
        rows = self.membership.get_user_account_memberships(user_id, account_id) if self.membership else []
        return any(m.get("status", "active") == "active" and m.get("account_id") in (None, account_id)
                   for m in rows)

    def create_charges(self, tournament_id: str, body, account_id: str, user_id: str) -> dict[str, Any]:
        """One payment request per chosen user: amount = price per player, concept "Torneo <name>", category
        "Torneos", filed under `workspace_id` (body, else the tournament's) and linked with `tournament_id`. Same
        creation path as POST /payment_requests (validation, notification).

        Idempotent per (tournament, user): a user who already has a non-canceled charge of this tournament is
        skipped, and the id is deterministic (`charge_id`) with a conditional put, so a retry or two admins at once
        never charge twice. Users who are not active members of the club, or no longer exist, are skipped with a
        reason. Answers `{created: [...], skipped: [...], errors: [...]}`."""
        tournament = self._get_or_404(tournament_id, account_id)
        if (tournament.get("status") or "planeado") == "cerrado":
            raise FinanceError(409, "The tournament is closed; reopen it to create charges")
        price = _dec(tournament.get("price_per_player"))
        if price <= 0:
            raise FinanceError(422, "Set a price per player above zero first")
        due = iso_date(body.due_date, field="due_date")
        workspace_id = require_club_workspace(self.workspaces, body.workspace_id or tournament.get("workspace_id"),
                                              account_id)
        svc = self.payment_requests
        # validated once for the whole call (422 before anything is written)
        allow, max_installments = svc._validate_installment_settings(
            body.allow_installments, body.max_installments, current_allow=False, current_max=None)

        user_ids: list[str] = []
        for raw in body.user_ids:
            value = (raw or "").strip()
            if value and value not in user_ids:
                user_ids.append(value)
        if not user_ids:
            raise FinanceError(422, "user_ids cannot be empty")

        charged: set[str] = set()
        canceled: dict[str, int] = {}
        for row in svc.tournament_charges(account_id, tournament_id):
            if _pr_status(row) == "canceled":
                canceled[row.get("user_id")] = canceled.get(row.get("user_id"), 0) + 1
            else:
                charged.add(row.get("user_id"))

        name = tournament.get("name") or "Torneo"
        created, skipped, errors = [], [], []
        now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        for uid in user_ids:
            player = {"user_id": uid, "name": None}
            if uid in charged:
                skipped.append({**player, "reason": SKIP_ALREADY_CHARGED})
                continue
            if not self._is_member(uid, account_id):
                skipped.append({**player, "reason": SKIP_NOT_MEMBER})
                continue
            user = self.users.get(uid, account_id) if self.users is not None else None
            if not user:
                skipped.append({**player, "reason": SKIP_USER_NOT_FOUND})
                continue
            player["name"] = stored_name(user) or user.get("email") or ""
            bulk = BulkPutPaymentRequest(
                createDate=now,
                dueDate=f"{due}T23:59:59",
                concept=f"Torneo {name}",
                description=f"Inscripción al torneo {name}",
                category=CHARGE_CATEGORY,
                group=workspace_id,
                paymentRequestTo=[{"id": uid, "name": player["name"], "email": user.get("email", "")}],
                userPrice=price,
                allowInstallments=allow,
                maxInstallments=max_installments,
                tournamentId=tournament_id,
            )
            try:
                outcome = self._create_one(bulk, account_id, tournament_id, uid, canceled.get(uid, 0))
            except Exception as exc:  # one bad row never blocks the rest
                logger.exception("finance tournament charge failed for user %s", uid)
                # Only our own rule messages (HTTPException) reach the client; anything else (boto3...) stays in the log.
                detail = exc.detail if isinstance(exc, HTTPException) else CHARGE_FAILED_MESSAGE
                errors.append({**player, "error": detail})
                continue
            if outcome is None:
                skipped.append({**player, "reason": SKIP_ALREADY_CHARGED})
            else:
                charged.add(uid)
                created.append({**player, "payment_request_id": outcome["id"]})
        return {"created": created, "skipped": skipped, "errors": errors}

    def _create_one(self, bulk, account_id: str, tournament_id: str, user_id: str, first_attempt: int):
        """The mapped new payment request, or None when a live charge of this user already holds the id."""
        svc = self.payment_requests
        for attempt in range(first_attempt, first_attempt + _MAX_CHARGE_ATTEMPTS):
            item_id = charge_id(account_id, tournament_id, user_id, attempt)
            rows = svc.bulk_create(bulk, account_id, item_id=item_id)
            if rows:
                return rows[0]
            # The id is taken: by a concurrent call (a live charge => already charged) or by an old canceled one
            # (try the next attempt). Strongly consistent: the winner may have written a moment ago.
            existing = svc.repo.get(item_id, account_id, consistent=True)
            if existing and _pr_status(existing) != "canceled":
                return None
        raise RuntimeError("could not find a free id for the charge")
