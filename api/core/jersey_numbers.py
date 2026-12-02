"""Jersey numbers of the shop combos (pure rules, no HTTP, no DB).

A player plays with one shirt number from 0 to 99, unique inside a category (a workspace: vittoriacd has
Masculino, Femenino and Master). Every combo line of an order carries the number the buyer chose; the number is
then held by that buyer in that workspace until every order holding it is cancelled or refunded.

A claim is one item of the Order table per (account, workspace, number), id `jersey#<account>#<workspace>#<n>`
(no `account_id` attribute, so it never shows in order lists nor passes `OrderRepo.get_by_id`):

    claim_for: "shop-jersey", account, workspace, number,
    state: "reserved" (loaded by a script for its owner, no order yet) | "taken" (held by orders),
    reserved: true only for a reserved number (it goes back to "reserved" when its last order is released),
    owner_user_id: the first owner, owner_user_ids: every user id that may hold it (one person with two
    accounts may have two), order_ids: string set of the orders that hold it, created_at, updated_at.

Rules: a number is claimable by a user when there is no claim yet, or when the user is one of its owners (the same
player buying a second combo keeps the number; a reserved number is claimable only by its owners).
"""
from typing import Any, Iterable, Mapping, Optional

CLAIM_FOR = "shop-jersey"
CLAIM_PREFIX = "jersey#"
NUMBER_MIN, NUMBER_MAX = 0, 99
NUMBERS = tuple(range(NUMBER_MIN, NUMBER_MAX + 1))

STATE_RESERVED = "reserved"
STATE_TAKEN = "taken"

STATUS_FREE = "free"
STATUS_TAKEN = "taken"
STATUS_RESERVED = "reserved"
STATUS_MINE = "mine"

# What releasing one order does to its claim.
RELEASE_SKIP = "skip"  # no claim, or the order does not hold it (an old order, or already released)
RELEASE_REMOVE_ORDER = "remove_order"  # other orders still hold it
RELEASE_DELETE = "delete"  # the last order of a free number: the number is free again
RELEASE_BACK_TO_RESERVED = "back_to_reserved"  # the last order of a reserved number: reserved for its owner again


class JerseyNumberError(ValueError):
    """An invalid number or key part (the service answers 400 with the message)."""


def parse_number(value: Any) -> int:
    """The number as an int, only for a real integer 0..99 (a bool, float, string or None is refused)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise JerseyNumberError(
            f"El número de camiseta debe ser un número entero entre {NUMBER_MIN} y {NUMBER_MAX}")
    if not NUMBER_MIN <= value <= NUMBER_MAX:
        raise JerseyNumberError(f"El número de camiseta debe estar entre {NUMBER_MIN} y {NUMBER_MAX}")
    return value


def _key_part(value: Any, what: str) -> str:
    if not isinstance(value, str) or not value or "#" in value:
        raise JerseyNumberError(f"{what} inválido")
    return value


def claim_id(account_id: str, workspace_id: str, number: int) -> str:
    """`jersey#<account>#<workspace>#<n>`: deterministic, so the 100 numbers of a workspace are 100 known keys."""
    return (f"{CLAIM_PREFIX}{_key_part(account_id, 'account')}#{_key_part(workspace_id, 'workspace')}"
            f"#{parse_number(number)}")


def workspace_claim_ids(account_id: str, workspace_id: str) -> list[str]:
    return [claim_id(account_id, workspace_id, n) for n in NUMBERS]


def owners(claim: Optional[Mapping[str, Any]]) -> set[str]:
    if not claim:
        return set()
    out = {u for u in (claim.get("owner_user_ids") or []) if u}
    if claim.get("owner_user_id"):
        out.add(claim["owner_user_id"])
    return out


def order_ids(claim: Optional[Mapping[str, Any]]) -> set[str]:
    return set((claim or {}).get("order_ids") or [])


def can_claim(claim: Optional[Mapping[str, Any]], user_id: str) -> bool:
    """No claim yet (free) or the user is one of its owners (their reserved number, or the number they hold)."""
    return claim is None or user_id in owners(claim)


def status_for(claim: Optional[Mapping[str, Any]], user_id: str) -> str:
    """What the caller sees: free, mine (held by or reserved for them), reserved (for someone else) or taken."""
    if not claim:
        return STATUS_FREE
    if user_id in owners(claim):
        return STATUS_MINE
    if claim.get("state") == STATE_RESERVED:
        return STATUS_RESERVED
    return STATUS_TAKEN


def board(claims: Iterable[Mapping[str, Any]], account_id: str, workspace_id: str, user_id: str) -> list[dict]:
    """`[{number, status}]` for 0..99. Only claims of this account and workspace count (defensive: the keys
    already say so). Never says WHO holds a number."""
    by_number: dict[int, Mapping[str, Any]] = {}
    for claim in claims:
        if (claim.get("claim_for") != CLAIM_FOR or claim.get("account") != account_id
                or claim.get("workspace") != workspace_id):
            continue
        try:
            by_number[parse_number(int(claim.get("number")))] = claim
        except (TypeError, ValueError):
            continue
    return [{"number": n, "status": status_for(by_number.get(n), user_id)} for n in NUMBERS]


def release_action(claim: Optional[Mapping[str, Any]], order_id: str) -> str:
    """What cancelling or refunding `order_id` does to this claim."""
    held_by = order_ids(claim)
    if not claim or order_id not in held_by:
        return RELEASE_SKIP
    if len(held_by) > 1:
        return RELEASE_REMOVE_ORDER
    return RELEASE_BACK_TO_RESERVED if claim.get("reserved") else RELEASE_DELETE


def conflict_message(numbers: Iterable[int]) -> str:
    listed = sorted(set(numbers))
    if len(listed) == 1:
        return (f"El número de camiseta {listed[0]} ya no está disponible en esta categoría: otro jugador lo tiene "
                f"o está reservado. Elige otro número.")
    joined = ", ".join(str(n) for n in listed)
    return (f"Los números de camiseta {joined} ya no están disponibles en esta categoría: otro jugador los tiene "
            f"o están reservados. Elige otros números.")
