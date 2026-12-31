"""Pydantic models for training weeks (camelCase on the wire)."""
from typing import Literal

from pydantic import Field

from .training_sessions import CamelModel

DATE = r"^\d{4}-\d{2}-\d{2}$"
WeekType = Literal["introductory", "loading", "impact", "competitive", "recovery", "congested", "no_match"]
Orientation = Literal["recovery", "strength", "endurance", "speed", "activation", "technical", "rest"]
Load = Literal["low", "medium", "high"]


class DayIn(CamelModel):
    date: str = Field(pattern=DATE)
    orientation: Orientation | None = None
    load: Load | None = None
    note: str = Field(default="", max_length=1000)


class WeekFields(CamelModel):
    start_date: str = Field(pattern=DATE)
    end_date: str = Field(pattern=DATE)
    type: WeekType | None = None
    objective: str = Field(default="", max_length=2000)
    match_plan: str = Field(default="", max_length=2000)
    principles: str = Field(default="", max_length=2000)
    set_pieces: str = Field(default="", max_length=2000)
    days: list[DayIn] = Field(default_factory=list, max_length=14)


class PlannedSessionIn(CamelModel):
    """A session to create, empty, together with its week."""
    title: str = Field(min_length=1, max_length=200)
    date: str = Field(min_length=1, max_length=40)
    location: str = Field(default="", max_length=200)
    objective: str = Field(default="", max_length=2000)
    event_id: str | None = Field(default=None, max_length=100)


class WeekCreateIn(WeekFields):
    sessions: list[PlannedSessionIn] = Field(default_factory=list, max_length=14)
    # Copy the texts, the days and the sessions (with their drawings) of another week, moved to these dates.
    copy_from: str | None = Field(default=None, max_length=100)


class WeekUpdateIn(WeekFields):
    updated_at: str = Field(min_length=1, max_length=40)  # of the version being edited: 409 if somebody saved after it


class SubmitIn(CamelModel):
    updated_at: str = Field(min_length=1, max_length=40)


class FlaggedSessionIn(CamelModel):
    id: str = Field(min_length=1, max_length=100)
    comment: str = Field(min_length=1, max_length=2000)


class WeekReviewIn(SubmitIn):
    approved: bool
    comment: str = Field(default="", max_length=2000)
    sessions: list[FlaggedSessionIn] = Field(default_factory=list, max_length=30)


class NewVersionIn(SubmitIn):
    session_ids: list[str] = Field(default_factory=list, max_length=30)


class CommentIn(CamelModel):
    """About the whole week, one of its days, a session or an exercise; or the answer to a comment."""
    text: str = Field(min_length=1, max_length=2000, pattern=r"\S")
    day: str | None = Field(default=None, pattern=DATE)
    session_id: str | None = Field(default=None, max_length=100)
    exercise_id: str | None = Field(default=None, max_length=100)
    reply_to: str | None = Field(default=None, max_length=200)


class ResolvedIn(CamelModel):
    resolved: bool
