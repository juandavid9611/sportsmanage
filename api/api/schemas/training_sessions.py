"""Pydantic models for the training sessions domain (camelCase on the wire)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from core.casing import camel_alias


class CamelModel(BaseModel):
    model_config = {
        "alias_generator": camel_alias,
        "populate_by_name": True,
    }


class ExerciseIn(CamelModel):
    id: str | None = None
    name: str = Field(max_length=200)
    duration_minutes: int = Field(default=0, ge=0, le=600)
    instructions: str = Field(default="", max_length=5000)
    diagram: Any = None  # tactical-board JSON, opaque to the API
    # What it works on, optional: compared with the contents and the principles of the season.
    content: Literal["tactical", "technical", "physical", "psychological", "set_pieces"] | None = None
    moment: Literal["attack", "to_defense", "defense", "to_attack", "set_piece"] | None = None


class SessionIn(CamelModel):
    title: str = Field(min_length=1, max_length=200)
    date: str = Field(min_length=1, max_length=40)
    location: str = Field(default="", max_length=200)
    team_group: str = Field(default="", max_length=100)
    objective: str = Field(default="", max_length=2000)
    exercises: list[ExerciseIn] = Field(default_factory=list, max_length=50)
    # Planned effort of the group, 0 to 10 (RPE). Left out by webs that do not know it: what was stored is kept.
    expected_rpe: int | None = Field(default=None, ge=0, le=10)
    # Optional links, taken only when creating: the training week and the calendar event it is for.
    microcycle_id: str | None = Field(default=None, max_length=100)
    event_id: str | None = Field(default=None, max_length=100)


class ResultIn(CamelModel):
    """What really happened at a session. `rpe` is about the whole group, never one player."""
    outcome: Literal["done", "partial", "not_done"]
    minutes: int = Field(default=0, ge=0, le=600)
    rpe: int | None = Field(default=None, ge=0, le=10)
    notes: str = Field(default="", max_length=2000)


class ReviewIn(CamelModel):
    approved: bool
    comment: str = Field(default="", max_length=2000)


class AuthorIn(CamelModel):
    user_id: str = Field(min_length=1, max_length=100)


class TrainingSettingsIn(CamelModel):
    visible_to_players: bool | None = None
    self_review_enabled: bool | None = None
    deadline_weekday: int | None = Field(default=None, ge=0, le=6)  # Monday is 0
    deadline_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
