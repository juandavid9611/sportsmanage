"""Pure combo rules (shop): a product that bundles several things, each with what the buyer must fill in.

Pretemporada 2027 (Daniel, 2026-11-25): the club sells combos (Base, Regular, Especial, Full, Prime, Elite) such as
"Inscripción + Uniforme + Chaqueta o saco". When buying, the person fills in, for each item of the combo, what that
item needs: the uniform's shirt and shorts sizes plus the name and number printed on the shirt, which of
"Chaqueta o saco" they want and its size, the size of the socks... The admin defines the items and the sizes of
each garment when creating the combo, so the same model serves future combos.

Stored on the product (camelCase on the wire, snake_case in DynamoDB like the rest of the product):

    combo: {
      items: [{key, name, fields: [{key, label, type, options?, max_length?, min?, max?}]}],
      allow_installments: bool, max_installments: int | None, payment_due_date: "YYYY-MM-DD" | None,
    }

Field types: `size` and `choice` (one of `options`), `text` (1..max_length characters, e.g. the name on the shirt),
`number` (integer min..max, e.g. the shirt number). Every field of every item is required when buying. An item
without fields (e.g. "Inscripción") is just included.

An order line of a combo carries `combo_selections: {item_key: {field_key: value}}`, quantity 1 (each combo has its
own sizes and name); `validate_selections` checks it against the product and returns what the order stores.
No HTTP, no DB.
"""
import re
from datetime import date
from typing import Any, Optional

FIELD_TYPES = ("size", "choice", "text", "number")
KEY_RE = re.compile(r"^[a-z0-9_]{1,40}$")
MAX_ITEMS = 20
MAX_FIELDS = 8
MAX_OPTIONS = 30
MAX_OPTION_LEN = 30
MAX_NAME_LEN = 80
MAX_TEXT_LEN = 40
MAX_NUMBER = 999
MAX_INSTALLMENTS = 24


class ComboError(ValueError):
    """Invalid combo configuration or selections (the routers answer 400/422 with the message)."""


def _text(value: Any, what: str, max_len: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ComboError(f"{what}: no puede estar vacío")
    value = value.strip()
    if len(value) > max_len:
        raise ComboError(f"{what}: máximo {max_len} caracteres")
    return value


def _key(value: Any, what: str, seen: set) -> str:
    if not isinstance(value, str) or not KEY_RE.match(value):
        raise ComboError(f"{what}: la clave debe tener solo minúsculas, números o _ (máx. 40)")
    if value in seen:
        raise ComboError(f"{what}: la clave {value!r} está repetida")
    seen.add(value)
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


def _field(raw: dict, where: str, seen: set) -> dict:
    if not isinstance(raw, dict):
        raise ComboError(f"{where}: formato inválido")
    out = {
        "key": _key(raw.get("key"), where, seen),
        "label": _text(raw.get("label"), f"{where}.label", MAX_NAME_LEN),
        "type": raw.get("type"),
    }
    kind = out["type"]
    if kind not in FIELD_TYPES:
        raise ComboError(f"{where}.type debe ser uno de {', '.join(FIELD_TYPES)}")
    if kind in ("size", "choice"):
        options = raw.get("options") or []
        if not isinstance(options, list) or not options:
            raise ComboError(f"{where} ({out['label']}): agrega al menos una opción")
        if len(options) > MAX_OPTIONS:
            raise ComboError(f"{where} ({out['label']}): máximo {MAX_OPTIONS} opciones")
        clean = [_text(o, f"{where} ({out['label']}) opción", MAX_OPTION_LEN) for o in options]
        if len(set(clean)) != len(clean):
            raise ComboError(f"{where} ({out['label']}): hay opciones repetidas")
        out["options"] = clean
    elif kind == "text":
        max_len = _int(raw.get("max_length", raw.get("maxLength", 20)), f"{where}.max_length")
        if not 1 <= max_len <= MAX_TEXT_LEN:
            raise ComboError(f"{where}.max_length debe estar entre 1 y {MAX_TEXT_LEN}")
        out["max_length"] = max_len
    else:  # number
        low = _int(raw.get("min", 0), f"{where}.min")
        high = _int(raw.get("max", 99), f"{where}.max")
        if not 0 <= low <= high <= MAX_NUMBER:
            raise ComboError(f"{where}: el rango debe cumplir 0 <= min <= max <= {MAX_NUMBER}")
        out["min"], out["max"] = low, high
    return out


def normalize_combo(raw: Optional[dict]) -> Optional[dict]:
    """Validate a combo configuration from the admin and return what is stored (None = not a combo)."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ComboError("combo: formato inválido")
    items_in = raw.get("items") or []
    if not isinstance(items_in, list) or not items_in:
        raise ComboError("combo: agrega al menos un ítem (p. ej. Inscripción)")
    if len(items_in) > MAX_ITEMS:
        raise ComboError(f"combo: máximo {MAX_ITEMS} ítems")
    item_keys: set = set()
    items = []
    for index, item in enumerate(items_in):
        where = f"combo.items[{index}]"
        if not isinstance(item, dict):
            raise ComboError(f"{where}: formato inválido")
        fields_in = item.get("fields") or []
        if not isinstance(fields_in, list) or len(fields_in) > MAX_FIELDS:
            raise ComboError(f"{where}: máximo {MAX_FIELDS} campos")
        field_keys: set = set()
        items.append({
            "key": _key(item.get("key"), where, item_keys),
            "name": _text(item.get("name"), f"{where}.name", MAX_NAME_LEN),
            "fields": [_field(f, f"{where}.fields[{i}]", field_keys) for i, f in enumerate(fields_in)],
        })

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


def wire_combo(stored: Optional[dict]) -> Optional[dict]:
    """Stored combo -> JSON-friendly dict (DynamoDB returns numbers as Decimal)."""
    if not stored:
        return None

    def num(v):
        return int(v) if v is not None else None

    return {
        "items": [
            {"key": item["key"], "name": item.get("name", ""), "fields": [
                {**{k: v for k, v in f.items() if k not in ("max_length", "min", "max")},
                 **({"max_length": num(f["max_length"])} if "max_length" in f else {}),
                 **({"min": num(f["min"]), "max": num(f["max"])} if "min" in f else {})}
                for f in item.get("fields") or []
            ]}
            for item in stored.get("items") or []
        ],
        "allow_installments": bool(stored.get("allow_installments")),
        "max_installments": num(stored.get("max_installments")),
        "payment_due_date": stored.get("payment_due_date"),
    }


def validate_selections(combo: dict, selections: Any, product_name: str) -> list[dict]:
    """Check what the buyer filled in against the combo and return what the order item stores:
    `[{item_key, item_name, values: [{field_key, label, value}]}]` (one entry per item, in combo order;
    items without fields appear with no values so the order shows everything the combo includes)."""
    where = f"Combo {product_name}"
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
        chosen = selections.get(item["key"]) or {}
        if not isinstance(chosen, dict):
            raise ComboError(f"{where} – {item['name']}: selecciones inválidas")
        fields = {f["key"]: f for f in item.get("fields") or []}
        extra = [k for k in chosen if k not in fields]
        if extra:
            raise ComboError(f"{where} – {item['name']}: campo desconocido {extra[0]!r}")
        values = []
        for field in item.get("fields") or []:
            label = f"{where} – {item['name']} – {field['label']}"
            value = chosen.get(field["key"])
            if value is None or (isinstance(value, str) and not value.strip()):
                raise ComboError(f"{label}: es obligatorio")
            if field["type"] in ("size", "choice"):
                if not isinstance(value, str) or value not in field["options"]:
                    raise ComboError(f"{label}: elige una de {', '.join(field['options'])}")
            elif field["type"] == "text":
                value = _text(value, label, int(field["max_length"]))
            else:
                number = _int(value, label)
                if not int(field["min"]) <= number <= int(field["max"]):
                    raise ComboError(f"{label}: debe estar entre {int(field['min'])} y {int(field['max'])}")
                value = number
            values.append({"field_key": field["key"], "label": field["label"], "value": value})
        out.append({"item_key": item["key"], "item_name": item["name"], "values": values})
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
