"""Request bodies of the /events routes (snake_case wire, D7). Create and update bodies are free-form and validated
by core/events.py (unknown fields are refused there)."""
from pydantic import BaseModel


class RsvpIn(BaseModel):
    value: bool
