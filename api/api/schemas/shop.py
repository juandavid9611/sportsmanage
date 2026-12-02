from typing import List, Literal

from api.schemas.orders import CamelModel


class JerseyNumberOut(CamelModel):
    number: int
    # free; taken (by another player); reserved (for another player); mine (held by or reserved for the caller)
    status: Literal["free", "taken", "reserved", "mine"]


class JerseyNumbersOut(CamelModel):
    workspace_id: str
    numbers: List[JerseyNumberOut]
