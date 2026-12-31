"""Enums and limits shared by the finance module (bank accounts, expenses, budget)."""

# Wire values of the finance module are snake_case (decided in jmanage-web#175 / #191).

EXPENSE_TEAMS = ("masculino", "femenino", "master", "general")

# Same list the frontend offers (expense-new-edit-form.jsx) and the budget catalog reuses.
EXPENSE_CATEGORIES = (
    "Cancha",
    "Entrenador",
    "Arbitraje",
    "Transporte",
    "Indumentaria",
    "Servicios",
    "Torneos",
    "Multas",
    "Otros",
)

# Money that enters a bank account outside of the payment requests (Daniel, 2026-12-01: "ingresos extras").
INCOME_CATEGORIES = (
    "Patrocinio",
    "Donación",
    "Evento",
    "Rifa",
    "Venta",
    "Alquiler",
    "Intereses",
    "Reembolso",
    "Otros",
)

# Expected income of the monthly budget: what is charged to the players (payment requests) + the income categories.
BUDGET_PLAYER_CHARGES = "Cobros a jugadores"
BUDGET_INCOME_CATEGORIES = (BUDGET_PLAYER_CHARGES, *INCOME_CATEGORIES)
BUDGET_KINDS = ("expense", "income")

BANK_ACCOUNT_TYPES = ("personal_bank", "club_bank", "cash", "other")

EXPENSE_STATUSES = ("pendiente", "aprobado", "rechazado", "pagado")

# Id prefixes (`<prefix>_<uuid4 hex>`).
ID_PREFIXES = {
    "bank_account": "bac",
    "adjustment": "adj",
    "expense": "exp",
    "expense_payment": "epy",
    "budget_item": "bgi",
    "budget_quantity": "bgq",
    "payment_submission": "sub",
    "income": "inc",
    "finance_tournament": "ftn",
    "finance_tournament_line": "ftl",
}

MAX_TEXT = 280
MAX_NAME = 120
MAX_FILE_NAME = 120

# Finance is club-wide (Daniel, 2026-11-18): on the finance routes `workspace_id` never decides access.
FINANCE_WS_DOC = (
    "Optional. On lists: only rows filed under this category (workspace); absent = the whole club. "
    "On create: the category the new row is filed under (required, a workspace of this club, else 422). "
    "On single-row calls it is ignored (kept for old clients)."
)
