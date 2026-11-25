"""Request bodies of the /events routes (snake_case wire, D7). Create and update bodies are free-form and validated
by core/event_model.py (unknown fields are refused there)."""
from pydantic import BaseModel


class RsvpIn(BaseModel):
    value: bool


class BookerFieldPatch(BaseModel):
    """One booker field: goals | assists (integers) or approved | late | yellowCard | redCard | mvp (flags)."""
    name: str
    value: str
