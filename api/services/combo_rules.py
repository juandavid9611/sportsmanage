"""Pure combo rules (shop): a product that bundles OTHER products of the club, chosen by the buyer with their sizes.

Pretemporada 2027 (Daniel, 2026-11-25): the club sells combos (Base, Regular, Especial, Full, Prime, Elite) such as
"Inscripción + Uniforme + Chaqueta o saco". The admin first creates each product (Inscripción 2027, Uniforme,
Medias y gemeleras, Chaqueta, Saco, Pantalón) with its own sizes, then builds each combo from those products, so the
sizes of a garment live in ONE place. A component product may be a draft (not sold alone, e.g. the registration).

Stored on the combo product (camelCase on the wire, snake_case in DynamoDB like the rest of the product):

    combo: {
      items: [{key, name, product_ids: [...]}],   # none = only in the combo (e.g. the registration, not sold
                                                   # alone); one = included; several = the buyer picks one
      allow_installments: bool, max_installments: int | None, payment_due_date: "YYYY-MM-DD" | None,
    }

When buying, for each item the buyer sends `{product_id?, size?, color?, name?, number?}`: the product (required only
when the item offers several, e.g. "Chaqueta o saco"), its size (required when that product has sizes), its sleeve
(`color`: the product's `colors` hold "Manga corta" / "Manga larga" in this club's shop) and, when that
product is `personalization: true` (the uniform), the name (1..15 characters) and number (0..99) to print.
Stock is the combo's own (components are not decremented). No HTTP, no DB.
"""
import re
from datetime import date
from typing import Any, Callable, Optional

KEY_RE = re.compile(r"^[a-z0-9_]{1,40}$")
MAX_ITEMS = 20
MAX_PRODUCTS_PER_ITEM = 5
MAX_NAME_LEN = 80
MAX_INSTALLMENTS = 24
PRINT_NAME_MAX = 15  # name printed on the shirt
PRINT_NUMBER_MIN, PRINT_NUMBER_MAX = 0, 99


class ComboError(ValueError):
    """Invalid combo configuration or selections (the routers answer 400 with the message)."""


def _text(value: Any, what: str, max_len: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ComboError(f"{what}: no puede estar vacío")
    value = value.strip()
    if len(value) > max_len:
        raise ComboError(f"{what}: máximo {max_len} caracteres")
    return value


def _int(value: Any, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ComboError(f"{what}: debe ser un número entero")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ComboError(f"{what}: debe ser un número entero") from None
    if number != int(number):
        raise ComboError(f"{what}: debe ser un número entero")
    return int(number)


def normalize_combo(raw: Optional[dict]) -> Optional[dict]:
    """Validate the shape of a combo configuration from the admin (None = not a combo). The products themselves are
    checked against the catalog with `check_combo_products`."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ComboError("combo: formato inválido")
    items_in = raw.get("items") or []
    if not isinstance(items_in, list) or not items_in:
        raise ComboError("combo: agrega al menos un ítem (p. ej. Inscripción)")
    if len(items_in) > MAX_ITEMS:
        raise ComboError(f"combo: máximo {MAX_ITEMS} ítems")
    keys: set = set()
    items = []
    for index, item in enumerate(items_in):
        where = f"combo.items[{index}]"
        if not isinstance(item, dict):
            raise ComboError(f"{where}: formato inválido")
        key = item.get("key")
        if not isinstance(key, str) or not KEY_RE.match(key):
            raise ComboError(f"{where}: la clave debe tener solo minúsculas, números o _ (máx. 40)")
        if key in keys:
            raise ComboError(f"{where}: la clave {key!r} está repetida")
        keys.add(key)
        name = _text(item.get("name"), f"{where}.name", MAX_NAME_LEN)
        # No products = an item that only exists in the combo (e.g. the registration: not sold alone).
        ids = item.get("product_ids", item.get("productIds")) or []
        if not isinstance(ids, list):
            raise ComboError(f"{where} ({name}): productos inválidos")
        if len(ids) > MAX_PRODUCTS_PER_ITEM:
            raise ComboError(f"{where} ({name}): máximo {MAX_PRODUCTS_PER_ITEM} productos para elegir")
        if any(not isinstance(i, str) or not i.strip() for i in ids) or len(set(ids)) != len(ids):
            raise ComboError(f"{where} ({name}): productos inválidos o repetidos")
        items.append({"key": key, "name": name, "product_ids": [i.strip() for i in ids]})

    allow = raw.get("allow_installments", raw.get("allowInstallments", False))
    if not isinstance(allow, bool):
        raise ComboError("combo.allow_installments debe ser verdadero o falso")
    max_installments = raw.get("max_installments", raw.get("maxInstallments"))
    if allow:
        max_installments = _int(max_installments, "combo.max_installments")
        if not 2 <= max_installments <= MAX_INSTALLMENTS:
            raise ComboError(f"combo.max_installments debe estar entre 2 y {MAX_INSTALLMENTS}")
    else:
        max_installments = None
    due = raw.get("payment_due_date", raw.get("paymentDueDate"))
    if due in ("", None):
        due = None
    else:
        try:
            due = date.fromisoformat(str(due)).isoformat()
        except ValueError:
            raise ComboError("combo.payment_due_date debe ser una fecha YYYY-MM-DD") from None
    return {"items": items, "allow_installments": allow, "max_installments": max_installments,
            "payment_due_date": due}


def combo_product_ids(combo: Optional[dict]) -> list[str]:
    """Every component product id of a combo, in order, without repeats."""
    out: list[str] = []
    for item in (combo or {}).get("items") or []:
        for pid in item.get("product_ids") or []:
            if pid not in out:
                out.append(pid)
    return out


def check_combo_products(combo: dict, lookup: Callable[[str], Optional[dict]], self_id: Optional[str] = None) -> None:
    """Every component must be a product of the club (tenant checked by `lookup`) and not a combo itself."""
    for item in combo.get("items") or []:
        for pid in item["product_ids"]:
            if self_id and pid == self_id:
                raise ComboError(f"{item['name']}: un combo no puede incluirse a sí mismo")
            product = lookup(pid)
            if not product:
                raise ComboError(f"{item['name']}: el producto {pid} no existe")
            if product.get("combo"):
                raise ComboError(f"{item['name']}: {product.get('name')} es un combo; elige productos sueltos")


def inherited_image_keys(combo: Optional[dict], lookup: Callable[[str], Optional[dict]]) -> list[str]:
    """Image keys of a combo without its own photos: those of its products, in combo order, cover first, no repeats
    (the admin no longer has to upload the same photos again for each combo)."""
    keys: list[str] = []
    for pid in combo_product_ids(combo):
        product = lookup(pid)
        if not product:
            continue
        for key in [product.get("cover_url"), *(product.get("images") or [])]:
            if key and key not in keys:
                keys.append(key)
    return keys


def component_view(product: dict, public_url: Callable[[str], str]) -> dict:
    """What the shop needs of a component to let the buyer choose it."""
    cover = product.get("cover_url") or ((product.get("images") or [None])[0])
    return {
        "id": product["id"],
        "name": product.get("name", ""),
        "sizes": list(product.get("sizes") or []),
        "colors": list(product.get("colors") or []),  # sleeve options (Manga corta / Manga larga)
        "personalization": bool(product.get("personalization")),
        "cover_url": public_url(cover) if cover else None,
    }


def wire_combo(stored: Optional[dict], lookup: Callable[[str], Optional[dict]],
               public_url: Callable[[str], str]) -> Optional[dict]:
    """Stored combo -> response, each item with its component `products` (a deleted component is left out)."""
    if not stored:
        return None
    max_installments = stored.get("max_installments")
    items = []
    for item in stored.get("items") or []:
        products = [component_view(p, public_url) for p in (lookup(pid) for pid in item.get("product_ids") or []) if p]
        items.append({"key": item["key"], "name": item.get("name", ""),
                      "product_ids": list(item.get("product_ids") or []), "products": products})
    return {
        "items": items,
        "allow_installments": bool(stored.get("allow_installments")),
        "max_installments": int(max_installments) if max_installments is not None else None,
        "payment_due_date": stored.get("payment_due_date"),
    }


def validate_selections(combo: dict, selections: Any, lookup: Callable[[str], Optional[dict]],
                        combo_name: str, jersey_number: Optional[int] = None) -> list[dict]:
    """Check what the buyer chose against the combo and its products; return what the order item stores:
    `[{item_key, item_name, product_id, product_name, values: [{field_key, label, value}]}]` in combo order
    (an item with nothing to choose, e.g. the registration, has no values).

    `jersey_number` (the line's validated shirt number, core/jersey_numbers.py) is the number printed on a
    personalized product: when the item does not send one it is used, and a different one is refused, so the
    uniform never carries another number than the one the player holds."""
    where = f"Combo {combo_name}"
    if selections is None:
        selections = {}
    if not isinstance(selections, dict):
        raise ComboError(f"{where}: selecciones inválidas")
    items = {item["key"]: item for item in combo.get("items") or []}
    unknown = [k for k in selections if k not in items]
    if unknown:
        raise ComboError(f"{where}: ítem desconocido {unknown[0]!r}")
    out = []
    for item in combo.get("items") or []:
        label = f"{where} – {item['name']}"
        chosen = selections.get(item["key"]) or {}
        if not isinstance(chosen, dict):
            raise ComboError(f"{label}: selección inválida")
        extra = set(chosen) - {"product_id", "productId", "size", "color", "name", "number"}
        if extra:
            raise ComboError(f"{label}: dato desconocido {sorted(extra)[0]!r}")
        ids = item["product_ids"]
        if not ids:  # an item of the combo only (e.g. the registration): nothing to choose
            if any(v not in (None, "") for v in chosen.values()):
                raise ComboError(f"{label}: no tiene nada para elegir")
            out.append({"item_key": item["key"], "item_name": item["name"], "product_id": None,
                        "product_name": None, "values": []})
            continue
        product_id = chosen.get("product_id", chosen.get("productId"))
        if len(ids) > 1:
            if product_id not in ids:
                raise ComboError(f"{label}: elige cuál producto quieres")
        elif product_id not in (None, "", ids[0]):
            raise ComboError(f"{label}: producto inválido")
        product_id = product_id or ids[0]
        product = lookup(product_id)
        if not product:
            raise ComboError(f"{label}: el producto ya no está disponible")
        values = []
        if len(ids) > 1:
            values.append({"field_key": "product", "label": "Prenda", "value": product.get("name", "")})
        sizes = product.get("sizes") or []
        size = chosen.get("size")
        if sizes:
            if not isinstance(size, str) or size not in sizes:
                raise ComboError(f"{label}: elige la talla ({', '.join(sizes)})")
            values.append({"field_key": "size", "label": "Talla", "value": size})
        elif size not in (None, ""):
            raise ComboError(f"{label}: {product.get('name')} no tiene tallas")
        colors = product.get("colors") or []
        color = chosen.get("color")
        if colors:
            if not isinstance(color, str) or color not in colors:
                raise ComboError(f"{label}: elige la manga ({', '.join(colors)})")
            values.append({"field_key": "sleeve", "label": "Manga", "value": color})
        elif color not in (None, ""):
            raise ComboError(f"{label}: {product.get('name')} no tiene opciones de manga")
        name, number = chosen.get("name"), chosen.get("number")
        if product.get("personalization"):
            name = _text(name, f"{label} – nombre", PRINT_NAME_MAX)
            if number is None or (isinstance(number, str) and not number.strip()):
                if jersey_number is None:
                    raise ComboError(f"{label} – número: es obligatorio")
                number = jersey_number
            number = _int(number, f"{label} – número")
            if not PRINT_NUMBER_MIN <= number <= PRINT_NUMBER_MAX:
                raise ComboError(f"{label} – número: debe estar entre {PRINT_NUMBER_MIN} y {PRINT_NUMBER_MAX}")
            if jersey_number is not None and number != jersey_number:
                raise ComboError(f"{label} – número: debe ser el número de camiseta elegido ({jersey_number})")
            values += [{"field_key": "name", "label": "Nombre", "value": name},
                       {"field_key": "number", "label": "Número", "value": number}]
        elif name not in (None, "") or number not in (None, ""):
            raise ComboError(f"{label}: {product.get('name')} no lleva nombre ni número")
        out.append({"item_key": item["key"], "item_name": item["name"], "product_id": product_id,
                    "product_name": product.get("name", ""), "values": values})
    return out


def installment_settings(combos: list[Optional[dict]]) -> tuple[bool, Optional[int], Optional[str]]:
    """Payment settings of an order from the combos of its lines (None = a line that is not a combo).

    Installments only when EVERY line is a combo that allows them (the smallest maximum wins); a normal product in
    the same order keeps the single payment of the shop. The due date is the earliest `payment_due_date` of the
    combos (None = the shop default)."""
    if not combos or any(c is None for c in combos):
        allow, max_installments = False, None
    else:
        allow = all(c.get("allow_installments") for c in combos)
        max_installments = min(int(c["max_installments"]) for c in combos) if allow else None
    dues = sorted(c["payment_due_date"] for c in combos if c and c.get("payment_due_date"))
    return allow, max_installments, (dues[0] if dues else None)
