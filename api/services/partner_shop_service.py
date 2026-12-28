"""The partners' shop: a commercial partner's products and orders, the club members' catalog and order requests, and
the club admin's institutional view. Rules in core/partner_shop.py; products are stored by ProductService under the
owner key `partner-<id>`, so they never mix with the club's own shop."""

import logging
import uuid
from datetime import datetime, timezone
from typing import Callable, Optional

from api.schemas.partners import PartnerProductOut
from api.schemas.products import ProductCreate, ProductOut, ProductUpdate
from core.partner_shop import (
    CANCELLED,
    CONTACT_CONSENT_TEXT,
    CONTACT_CONSENT_VERSION,
    RECEIVED,
    STATUS_LABELS,
    UNLIMITED,
    ShopRuleError,
    build_lines,
    can_transition,
    check_player_price,
    club_earnings,
    club_price,
    history_event,
    order_total,
    owner_key,
    partner_account,
    player_price,
    settle,
    summarize,
)
from core.partners import COMMERCIAL, PartnerError
from services.order_rules import money
from services.product_rules import validate_price_sale
from repositories.partner_order_repo_ddb import PartnerOrderBusy, PartnerOrderConflict

BUSY = "Hay muchos pedidos en este momento; intenta de nuevo en unos segundos"

logger = logging.getLogger(__name__)


def _f(value) -> float:
    return float(value or 0)


class PartnerShopService:
    def __init__(self, partner_svc, product_svc, order_repo, user_repo, workspace_repo, membership_svc, notifier,
                 clock: Callable[[], datetime] | None = None):
        self._partners = partner_svc
        self._products = product_svc
        self._orders = order_repo
        self._users = user_repo
        self._workspaces = workspace_repo
        self._memberships = membership_svc
        self._notifier = notifier
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def _now(self) -> str:
        return self._clock().isoformat()

    # ---- the partner (aliado_comercial) -------------------------------------------------------------------------

    def _my_partner(self, user_id: str, account_id: str) -> dict:
        partner, _ = self._partners.resolve_partner_user(user_id, account_id)
        if partner.get("type") != COMMERCIAL:
            raise PartnerError("forbidden", "Solo los aliados comerciales tienen tienda")
        return partner

    def list_my_products(self, user_id: str, account_id: str) -> list:
        partner = self._my_partner(user_id, account_id)
        return self._priced(partner["id"], account_id, self._products.list_products(owner_key(partner["id"])))

    def _priced(self, partner_id: str, account_id: str, products: list) -> list[PartnerProductOut]:
        """The products with their club price and the player price of THIS club (another club has its own)."""
        approvals = self._partners.club_prices(account_id, partner_id)
        out = []
        for product in products:
            raw = {"price": product.price, "price_sale": product.price_sale}
            approved = player_price(raw, approvals.get(product.id))
            out.append(PartnerProductOut(**product.model_dump(), club_price=_f(club_price(raw)),
                                         player_price=None if approved is None else _f(approved)))
        return out

    def create_product(self, user_id: str, account_id: str, data: dict):
        partner = self._my_partner(user_id, account_id)
        payload = self._product_fields(data)
        try:
            product = self._products.create_product(ProductCreate(**payload), owner_key(partner["id"]))
        except ValueError as exc:
            raise PartnerError("invalid", str(exc))
        return self._priced(partner["id"], account_id, [product])[0]

    def update_product(self, user_id: str, account_id: str, product_id: str, data: dict):
        """Stock is never written as a blind absolute value: orders take units while the form is open. `stock_base`
        is the `available` the form loaded; the new stock is written only if `available` still equals it (else 409
        with the current value). Without `stock_base`, the value read here is the condition.

        Order: everything is validated first, then the conditional stock write, then the other fields. So a stock
        409 leaves the product untouched (the form can be saved again as is)."""
        partner = self._my_partner(user_id, account_id)
        owner = owner_key(partner["id"])
        data = dict(data)
        stock_change = "stock" in data
        stock, stock_base = data.pop("stock", None), data.pop("stock_base", None)
        current = self._products.repo.get_by_id(product_id, owner)
        if not current:
            raise PartnerError("not_found", "Producto no encontrado")
        patch = self._product_fields(data, partial=True)
        try:
            update = ProductUpdate(**patch) if patch else None
            if "price" in patch or "price_sale" in patch:
                validate_price_sale(patch.get("price", current.get("price")),
                                    patch["price_sale"] if "price_sale" in patch else current.get("price_sale"))
        except ValueError as exc:
            raise PartnerError("invalid", str(exc))
        if stock_change:
            expected = None
            if stock is not None and current.get("inventory_type") != UNLIMITED:
                expected = int(stock_base if stock_base is not None else current.get("available") or 0)
            try:
                self._orders.set_stock(product_id, owner, stock, expected)
            except PartnerOrderConflict:
                now = self._products.repo.get_by_id(product_id, owner) or {}
                raise PartnerError(
                    "conflict",
                    f"Llegaron pedidos mientras editabas: ahora hay {int(now.get('available') or 0)} disponibles. "
                    "No se guardó ningún cambio; revisa el stock y guarda de nuevo.",
                )
        if update is not None:
            try:
                if self._products.update_product(product_id, owner, update) is None:
                    raise PartnerError("not_found", "Producto no encontrado")
            except ValueError as exc:
                raise PartnerError("invalid", str(exc))
        return self._priced(partner["id"], account_id, [self._products.get_product(product_id, owner)])[0]

    def delete_product(self, user_id: str, account_id: str, product_id: str) -> None:
        partner = self._my_partner(user_id, account_id)
        if not self._products.delete_product(product_id, owner_key(partner["id"])):
            raise PartnerError("not_found", "Producto no encontrado")

    def presign_images(self, user_id: str, account_id: str, product_id: str, files: list) -> dict:
        partner = self._my_partner(user_id, account_id)
        owner = owner_key(partner["id"])
        if not self._products.get_product(product_id, owner):
            raise PartnerError("not_found", "Producto no encontrado")
        return self._products.generate_put_presigned_urls(product_id=product_id, account_id=owner, files=files)

    def add_images(self, user_id: str, account_id: str, product_id: str, file_names: list[str]) -> list[str]:
        partner = self._my_partner(user_id, account_id)
        try:
            return self._products.add_images(product_id, owner_key(partner["id"]), file_names)
        except ValueError as exc:
            raise PartnerError("not_found", str(exc))

    @staticmethod
    def _product_fields(data: dict, partial: bool = False) -> dict:
        """The partner's simple product form, mapped to the shop's product fields. `stock` None means "no stock
        control" (inventory_type unlimited); `paused` maps to a draft."""
        out: dict = {}
        for key in ("name", "description", "category", "price", "price_sale", "images"):
            if key in data:
                out[key] = data[key]
        if "stock" in data:  # creation only; an edit goes through set_stock (conditional)
            stock = data["stock"]
            out["inventory_type"] = UNLIMITED if stock is None else "stocked"
            out["available"] = 0 if stock is None else int(stock)
            out["quantity"] = out["available"]
        if "paused" in data:
            out["publish"] = "draft" if data["paused"] else "published"
        if partial:  # an explicit null only clears what can be cleared (description, agreement price, stock)
            out = {k: v for k, v in out.items() if v is not None or k in ("description", "price_sale", "inventory_type")}
        else:
            out["category"] = out.get("category") or "Otros"
        return out

    def list_my_orders(self, user_id: str, account_id: str) -> list[dict]:
        partner = self._my_partner(user_id, account_id)
        names = {partner["id"]: partner["name"]}
        return [self._view(o, names) for o in self._orders.list_by_partner(partner["id"], account_id)]

    def _my_order(self, partner: dict, account_id: str, order_id: str) -> dict:
        order = self._orders.get(order_id)
        if not order or order.get("partner_id") != partner["id"] or order.get("account_id") != account_id:
            raise PartnerError("not_found", "Pedido no encontrado")
        return order

    def get_my_order(self, user_id: str, account_id: str, order_id: str) -> dict:
        partner = self._my_partner(user_id, account_id)
        return self._view(self._my_order(partner, account_id, order_id), {partner["id"]: partner["name"]})

    def set_status(self, user_id: str, account_id: str, order_id: str, status: str) -> dict:
        partner = self._my_partner(user_id, account_id)
        order = self._my_order(partner, account_id, order_id)
        if status == order["status"]:
            return self._view(order, {partner["id"]: partner["name"]})
        if not can_transition(order["status"], status):
            raise PartnerError(
                "conflict", f"No se puede pasar de {STATUS_LABELS[order['status']]} a {STATUS_LABELS.get(status, status)}"
            )
        event = history_event(status, user_id, self._now())
        owner = owner_key(partner["id"])
        # A cancel gives the stock back, except for products the partner deleted since (nothing to give back to).
        restock = [i for i in order["items"] if self._products.repo.get_by_id(i["product_id"], owner)] \
            if status == CANCELLED else []
        try:
            self._orders.transition(order, status, event, owner, restock_items=restock)
        except PartnerOrderConflict:
            raise PartnerError("conflict", "El pedido cambió mientras se guardaba; recarga e intenta de nuevo")
        except PartnerOrderBusy:
            raise PartnerError("conflict", BUSY)
        updated = self._orders.get(order_id)
        if (updated.get("buyer") or {}).get("email"):
            self._safe(lambda: self._notifier.partner_order_status_changed(
                email=updated["buyer"]["email"],
                partner_name=partner["name"],
                order_number=updated["number"],
                status_label=STATUS_LABELS[status],
            ))
        return self._view(updated, {partner["id"]: partner["name"]})

    def my_summary(self, user_id: str, account_id: str) -> dict:
        partner = self._my_partner(user_id, account_id)
        orders = self._orders.list_by_partner(partner["id"], account_id)
        return {**summarize(orders, self._clock()), "settlements": self._settlements(orders)}

    # ---- club members ------------------------------------------------------------------------------------------------

    def catalog_partners(self, account_id: str) -> list[dict]:
        return [
            {k: p.get(k) for k in ("id", "name", "description", "logo_url", "contact_phone", "website")}
            for p in self._partners.active_partners(account_id, COMMERCIAL)
        ]

    def catalog(self, account_id: str, partner_id: Optional[str] = None) -> list[dict]:
        """Published products of every active commercial partner of the club (or of one), at the price the club
        approved for its players. A product pending approval is not listed, and the club price never leaves here."""
        out = []
        for partner in self._partners.active_partners(account_id, COMMERCIAL):
            if partner_id and partner["id"] != partner_id:
                continue
            products = self._products.list_products(owner_key(partner["id"]), include_drafts=False)
            for product in self._priced(partner["id"], account_id, products):
                if product.player_price is None:
                    continue
                sale = product.player_price if product.player_price < product.price else None
                product = ProductOut(**{**product.model_dump(include=set(ProductOut.model_fields)), "price_sale": sale})
                out.append({"product": product, "partner_id": partner["id"], "partner_name": partner["name"]})
        return out

    def create_order(self, user_id: str, account_id: str, data: dict) -> dict:
        if not data.get("contact_consent"):
            raise PartnerError("invalid", "Debes autorizar que el aliado reciba tus datos de contacto para el pedido")
        partner = self._partners.active_partner(account_id, data["partner_id"], COMMERCIAL)
        if not partner:
            raise PartnerError("not_found", "Aliado no disponible")
        owner = owner_key(partner["id"])
        ids = {line["product_id"] for line in data.get("lines", [])}
        raw = {pid: self._products.repo.get_by_id(pid, owner) for pid in ids}
        try:
            items = build_lines(data.get("lines", []), {k: v for k, v in raw.items() if v},
                                self._partners.club_prices(account_id, partner["id"]))
        except ShopRuleError as exc:
            raise PartnerError(exc.kind, exc.message)

        now = self._now()
        order_id = uuid.uuid4().hex
        order = {
            "id": order_id,
            "number": self._orders.next_number(partner["id"], account_id),
            "account_id": account_id,
            "partner_id": partner["id"],
            "partner_account": partner_account(partner["id"], account_id),
            "user_id": user_id,
            "buyer": self._buyer(user_id, account_id, data.get("workspace_id")),
            "items": items,
            "total": order_total(items),
            "status": RECEIVED,
            "history": [history_event(RECEIVED, user_id, now)],
            # No gateway yet: the payment is agreed with the partner. A gateway will fill `status`/`reference`.
            "payment": {"mode": "coordinated", "status": "not_applicable"},
            "contact_consent": {
                "version": CONTACT_CONSENT_VERSION,
                "accepted_at": now,
                "text": CONTACT_CONSENT_TEXT.format(partner=partner["name"]),
            },
            "created_at": now,
            "updated_at": now,
        }
        notes = (data.get("notes") or "").strip()
        if notes:
            order["notes"] = notes[:500]
        try:
            self._orders.create(order, owner)
        except PartnerOrderConflict:
            raise PartnerError("conflict", "El stock cambió mientras pedías; revisa las cantidades e intenta de nuevo")
        except PartnerOrderBusy:
            raise PartnerError("conflict", BUSY)
        self._safe(lambda: self._notifier.partner_order_created(
            partner_emails=self._partners.active_user_emails(account_id, partner["id"]),
            partner_name=partner["name"],
            buyer_name=order["buyer"]["name"],
            order_number=order["number"],
            total=float(order["total"]),
        ))
        return self._view(order, {partner["id"]: partner["name"]}, earnings=False)

    def _buyer(self, user_id: str, account_id: str, workspace_id: Optional[str]) -> dict:
        """The contact the partner needs: name, email, phone and team (a snapshot; the buyer authorized it)."""
        user = self._users.get(user_id, account_id) or {}
        team = None
        if workspace_id and self._memberships.is_active_member(user_id, account_id, workspace_id):
            team = (self._workspaces.get(workspace_id, account_id) or {}).get("name")
        buyer = {
            "name": user.get("user_name") or user.get("name") or user.get("email", ""),
            "email": user.get("email", ""),
            "phone": user.get("phone_number") or "",
        }
        if team:
            buyer["team"] = team
        return buyer

    def my_orders(self, user_id: str, account_id: str) -> list[dict]:
        orders = [o for o in self._orders.list_by_user(user_id) if o.get("account_id") == account_id]
        names = self._partner_names(orders)
        return [self._view(o, names, earnings=False) for o in orders]

    # ---- club admin ----------------------------------------------------------------------------------------------------

    def all_orders(self, account_id: str, partner_id: Optional[str] = None) -> list[dict]:
        orders = [o for o in self._orders.list_by_account(account_id) if not partner_id or o["partner_id"] == partner_id]
        orders.sort(key=lambda o: o.get("created_at", ""), reverse=True)
        names = self._partner_names(orders)
        # The club sees who ordered (name, team) but not the contact the buyer authorized for the partner only.
        return [self._view(o, names, contact=False) for o in orders]

    def admin_products(self, account_id: str) -> list[dict]:
        """Every product of the club's active commercial partners, for the admin to set the player price."""
        return [
            {"partner_id": partner["id"], "partner_name": partner["name"], "product": product}
            for partner in self._partners.active_partners(account_id, COMMERCIAL)
            for product in self._priced(partner["id"], account_id, self._products.list_products(owner_key(partner["id"])))
        ]

    def set_player_price(self, admin_id: str, account_id: str, partner_id: str, product_id: str, data: dict) -> dict:
        partner = self._partners.active_partner(account_id, partner_id, COMMERCIAL)
        raw = self._products.repo.get_by_id(product_id, owner_key(partner_id)) if partner else None
        if not raw:
            raise PartnerError("not_found", "Producto no encontrado")
        cost = club_price(raw)
        if money(data["club_price"]) != cost:
            raise PartnerError("conflict", "El aliado cambió el precio de este producto; revísalo y aprueba de nuevo")
        try:
            price = check_player_price(raw, data["player_price"])
        except ShopRuleError as exc:
            raise PartnerError(exc.kind, exc.message)
        self._partners.set_club_price(account_id, partner_id, product_id, {
            "player_price": price, "club_price": cost, "approved_by": admin_id, "approved_at": self._now(),
        })
        product = self._products.get_product(product_id, owner_key(partner_id))
        return {"partner_id": partner_id, "partner_name": partner["name"],
                "product": self._priced(partner_id, account_id, [product])[0]}

    def settlements(self, account_id: str) -> list[dict]:
        return self._settlements(self._orders.list_by_account(account_id))

    def _settlements(self, orders: list[dict]) -> list[dict]:
        names = self._partner_names(orders)
        return [{**row, "partner_name": names.get(row["partner_id"], "")} for row in settle(orders)]

    # ---- helpers ---------------------------------------------------------------------------------------------------------

    def _partner_names(self, orders: list[dict]) -> dict[str, str]:
        names = {}
        for pid in {o["partner_id"] for o in orders}:
            row = self._partners.get_partner(pid)
            names[pid] = (row or {}).get("name", "")
        return names

    @staticmethod
    def _view(order: dict, names: dict[str, str], contact: bool = True, earnings: bool = True) -> dict:
        """`earnings`: the club price and the club's margin, for the partner and the admin (never for the buyer)."""
        buyer = dict(order["buyer"])
        if not contact:
            buyer = {k: buyer[k] for k in ("name", "team") if k in buyer}
        return {
            "id": order["id"],
            "number": order["number"],
            "partner_id": order["partner_id"],
            "partner_name": names.get(order["partner_id"], ""),
            "status": order["status"],
            "status_label": STATUS_LABELS[order["status"]],
            "items": [
                {"product_id": i["product_id"], "name": i["name"], "quantity": int(i["quantity"]),
                 "unit_price": _f(i["unit_price"]), "regular_price": _f(i["regular_price"]),
                 "line_total": _f(i["line_total"]),
                 "club_price": _f(i["club_price"]) if earnings and "club_price" in i else None}
                for i in order["items"]
            ],
            "total": _f(order["total"]),
            "club_earnings": _f(club_earnings(order)) if earnings else None,
            "notes": order.get("notes"),
            "buyer": buyer,
            "payment": dict(order.get("payment") or {}),
            "history": [dict(h) for h in order.get("history", [])],
            "created_at": order["created_at"],
            "updated_at": order.get("updated_at"),
        }

    @staticmethod
    def _safe(fn) -> None:
        try:
            fn()
        except Exception:  # a notification never breaks the order
            logger.exception("partner shop notification failed")
