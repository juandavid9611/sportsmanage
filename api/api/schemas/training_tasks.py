"""Pydantic models for the task library (camelCase on the wire)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from api.schemas.training_sessions import CamelModel

Moment = Literal["attack", "to_defense", "defense", "to_attack", "set_piece"]
Kind = Literal["warmup", "technique", "possession", "small_sided", "situation", "finishing", "set_piece", "physical"]
Physical = Literal["recovery", "strength", "endurance", "speed", "activation", "technical"]
AgeGroup = Literal["u8", "u10", "u12", "u14", "u16", "u18", "senior"]


class TaskIn(CamelModel):
    """What a library shows and filters by. Everything but the name is optional."""
    name: str = Field(min_length=1, max_length=200, pattern=r"\S")
    principle: str = Field(default="", max_length=200)
    moment: Moment | None = None
    kind: Kind | None = None
    physical: Physical | None = None
    age_groups: list[AgeGroup] = Field(default_factory=list, max_length=7)
    min_players: int | None = Field(default=None, ge=1, le=50)
    max_players: int | None = Field(default=None, ge=1, le=50)
    length: int | None = Field(default=None, ge=1, le=130)  # metres
    width: int | None = Field(default=None, ge=1, le=130)
    duration_minutes: int = Field(default=0, ge=0, le=600)
    instructions: str = Field(default="", max_length=3000)
    variants: str = Field(default="", max_length=1500)
    diagram: Any = None  # tactical-board JSON, opaque to the API

    @model_validator(mode="after")
    def players_in_order(self) -> TaskIn:
        if self.min_players and self.max_players and self.min_players > self.max_players:
            raise ValueError("minPlayers cannot be greater than maxPlayers")
        return self


class ShareIn(CamelModel):
    share: Literal["private", "proposed", "club"]


class FavoriteIn(CamelModel):
    favorite: bool
