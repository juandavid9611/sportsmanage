"""The partners' shop ("Tienda de aliados"): pure rules, no HTTP and no DB.

A commercial partner publishes products (stored in the Product table, owned by `partner-<id>` instead of a club) and
club members send it order REQUESTS: there is no payment in this phase, the payment is agreed directly with the
partner (`payment.mode = "coordinated"`), and an order can carry a gateway payment later without a migration.

Three prices per product: the regular price (`price`) and the club price (`price_sale`, what the partner keeps per
unit) are the partner's; the player price is set by each club's admin and stored on the PartnerLink. The partner
collects the player price and owes the club the difference (`club_margin`) of every DELIVERED order.
"""

from collections import Counter
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal
from typing import Iterable, Optional

from services.order_rules import money
from services.product_rules import effective_price

LOCAL_TZ = ZoneInfo("America/Bogota")

RECEIVED = "received"
PREPARING = "preparing"
READY = "ready"
DELIVERED = "delivered"
CANCELLED = "cancelled"
STATUSES = (RECEIVED, PREPARING, READY, DELIVERED, CANCELLED)
STATUS_LABELS = {
    RECEIVED: "Recibido",
    PREPARING: "En preparación",
    READY: "Listo para entregar",
    DELIVERED: "Entregado",
    CANCELLED: "Cancelado",
}

# Forward only; any open order can be cancelled. A partner may skip steps (a small shop goes straight to delivered).
TRANSITIONS: dict[str, frozenset] = {
    RECEIVED: frozenset({PREPARING, READY, DELIVERED, CANCELLED}),
    PREPARING: frozenset({READY, DELIVERED, CANCELLED}),
    READY: frozenset({DELIVERED, CANCELLED}),
    DELIVERED: frozenset(),
    CANCELLED: frozenset(),
}

UNLIMITED = "unlimited"  # Product.inventory_type: no stock control ("disponible")
MAX_LINES = 20
MAX_QTY = 50
CATEGORIES = ("Ropa y calzado", "Accesorios", "Suplementos y nutrición", "Comida y bebida", "Servicios", "Otros")

# Version of the text the buyer accepts to share name, team and contact with the partner (Ley 1581 de 2012).
CONTACT_CONSENT_VERSION = "2026-12-21"
CONTACT_CONSENT_TEXT = (
    "Autorizo al club a compartir mi nombre, mi equipo, mi correo y mi teléfono con {partner} "
    "únicamente para gestionar este pedido."
)


class ShopRuleError(Exception):
    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind
        self.message = message


def owner_key(partner_id: str) -> str:
    """The `account_id` under which a partner's products are stored (never a club account id)."""
    return f"partner-{partner_id}"


def partner_account(partner_id: str, account_id: str) -> str:
    """Key of the orders of one partner in one club (the partner_index of PartnerOrder)."""
    return f"{partner_id}#{account_id}"


def order_number(seq: int) -> str:
    """Consecutive per partner and club: 0001, 0002... (a gap after a failed order is fine)."""
    return f"{int(seq):04d}"


def can_transition(old: str, new: str) -> bool:
    return new in TRANSITIONS.get(old, frozenset())


def is_unlimited(product: dict) -> bool:
    return product.get("inventory_type") == UNLIMITED


def club_price(product: dict) -> Decimal:
    """What the partner keeps per unit: its club price, or the regular price when it gives none."""
    return money(effective_price(product["price"], product.get("price_sale")))


def player_price(product: dict, approval: Optional[dict]) -> Optional[Decimal]:
    """The price this club approved for its players, or None while it is pending. The approval stops being valid when
    the partner raises its club price above the approved one (the club would lose margin it never accepted) or lowers
    the regular price below the player price."""
    if not approval:
        return None
    price = money(approval["player_price"])
    if club_price(product) > money(approval["club_price"]) or price > money(product["price"]):
        return None
    return price


def check_player_price(product: dict, price) -> Decimal:
    price = money(price)
    low, high = club_price(product), money(product["price"])
    if price < low:
        raise ShopRuleError("invalid", "El precio al jugador no puede ser menor que el precio para el club")
    if price > high:
        raise ShopRuleError("invalid", "El precio al jugador no puede ser mayor que el precio normal")
    return price


def build_lines(lines: list[dict], products: dict[str, dict], approvals: dict[str, dict]) -> list[dict]:
    """The order items from the requested lines and the live products, merging repeated products. Each item keeps the
    prices of that moment, so later changes never alter the accounts. Refuses a missing, paused, not approved
    (`approvals`, the club's player prices by product) or other-partner product, a quantity out of range and (for stocked products) more than the stock."""
    if not lines:
        raise ShopRuleError("invalid", "El pedido no tiene productos")
    quantities: Counter = Counter()
    seen_prices: dict[str, set] = {}  # unit prices the buyer saw, when the client sends them
    for line in lines:
        qty = int(line.get("quantity") or 0)
        if qty < 1 or qty > MAX_QTY:
            raise ShopRuleError("invalid", f"La cantidad debe estar entre 1 y {MAX_QTY}")
        quantities[line["product_id"]] += qty
        if line.get("unit_price") is not None:
            seen_prices.setdefault(line["product_id"], set()).add(money(line["unit_price"]))
    if len(quantities) > MAX_LINES:
        raise ShopRuleError("invalid", f"Máximo {MAX_LINES} productos distintos por pedido")
    items = []
    for product_id, qty in quantities.items():
        product = products.get(product_id)
        if not product or product.get("publish", "published") != "published":
            raise ShopRuleError("conflict", "Uno de los productos ya no está disponible")
        unit = player_price(product, approvals.get(product_id))
        if unit is None:
            raise ShopRuleError("conflict", "Uno de los productos ya no está disponible")
        if seen_prices.get(product_id, set()) - {unit}:
            raise ShopRuleError("conflict", f"El precio de {product['name']} cambió mientras pedías; "
                                            "revisa el total y envía el pedido de nuevo")
        if qty > MAX_QTY:
            raise ShopRuleError("invalid", f"La cantidad debe estar entre 1 y {MAX_QTY}")
        if not is_unlimited(product) and int(product.get("available") or 0) < qty:
            raise ShopRuleError("conflict", f"No hay suficiente stock de {product['name']}")
        regular = money(product["price"])
        cost = club_price(product)
        items.append({
            "product_id": product_id,
            "name": product["name"],
            "quantity": qty,
            "unit_price": unit,
            "regular_price": regular,
            "line_total": money(unit * qty),
            "club_price": cost,
            "club_margin": money((unit - cost) * qty),
            "unlimited": is_unlimited(product),
        })
    return items


def order_total(items: Iterable[dict]) -> Decimal:
    return money(sum((Decimal(str(i["line_total"])) for i in items), Decimal("0")))


def club_earnings(order: dict) -> Decimal:
    """What the club earns with an order (0 for one written before the club prices existed)."""
    return money(sum((Decimal(str(i.get("club_margin") or 0)) for i in order.get("items", [])), Decimal("0")))


def settle(orders: Iterable[dict]) -> list[dict]:
    """The accounts between the club and its partners: per partner and month of DELIVERY (Colombia time), what was
    delivered, what the partner collected and what it owes the club. Newest month first."""
    rows: dict[tuple, dict] = {}
    for order in orders:
        if order.get("status") != DELIVERED:
            continue
        at = next((h["at"] for h in reversed(order.get("history", [])) if h["status"] == DELIVERED), order["created_at"])
        key = (local_month(at), order["partner_id"])
        row = rows.setdefault(key, {"month": key[0], "partner_id": key[1], "orders": 0, "units": 0,
                                    "sold": Decimal("0"), "club_earnings": Decimal("0")})
        row["orders"] += 1
        row["units"] += sum(int(i["quantity"]) for i in order.get("items", []))
        row["sold"] += Decimal(str(order.get("total", 0)))
        row["club_earnings"] += club_earnings(order)
    return [{**rows[k], "sold": float(rows[k]["sold"]), "club_earnings": float(rows[k]["club_earnings"])}
            for k in sorted(rows, reverse=True)]


def local_month(value) -> str:
    """"YYYY-MM" in Colombia time (UTC-5) of a datetime or an ISO string: an order at 8 pm on the 31st counts in
    that month, not the next one. Naive values are taken as UTC."""
    if isinstance(value, str):
        if not value:
            return ""
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(LOCAL_TZ).strftime("%Y-%m")


def summarize(orders: list[dict], now: datetime) -> dict:
    """The partner's simple summary: orders this month, best-selling products and total sold (cancelled orders do
    not count). "This month" is the calendar month in Colombia time."""
    month = local_month(now)
    live = [o for o in orders if o.get("status") != CANCELLED]
    this_month = [o for o in live if local_month(o.get("created_at") or "") == month]
    top: Counter = Counter()
    names: dict[str, str] = {}
    for order in live:
        for item in order.get("items", []):
            top[item["product_id"]] += int(item["quantity"])
            names[item["product_id"]] = item["name"]
    by_status = Counter(o.get("status") for o in orders)
    return {
        "month": month,
        "orders_this_month": len(this_month),
        "sold_this_month": float(order_total({"line_total": o.get("total", 0)} for o in this_month)),
        "sold_total": float(order_total({"line_total": o.get("total", 0)} for o in live)),
        "open_orders": sum(by_status[s] for s in (RECEIVED, PREPARING, READY)),
        "by_status": {s: by_status.get(s, 0) for s in STATUSES},
        "top_products": [
            {"product_id": pid, "name": names[pid], "quantity": qty} for pid, qty in top.most_common(5)
        ],
    }


def history_event(status: str, actor: Optional[str], at: str) -> dict:
    return {"status": status, "label": STATUS_LABELS[status], "by": actor, "at": at}
