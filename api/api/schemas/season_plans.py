"""Pydantic models for the season plan (camelCase on the wire)."""
from typing import Annotated, Literal

from pydantic import Field

from .microcycles import DATE, Load, SubmitIn
from .training_sessions import CamelModel

Text = Annotated[str, Field(max_length=2000)]
Id = Annotated[str, Field(min_length=1, max_length=60)]
Day = Annotated[str, Field(pattern=DATE)]
Percent = Annotated[int, Field(ge=0, le=100)]


class TrainingDayIn(CamelModel):
    weekday: int = Field(ge=0, le=6)  # Monday is 0
    time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    location: str = Field(default="", max_length=200)


class PrinciplesIn(CamelModel):
    """The game model, by moment of the game."""
    attack: Text = ""
    to_defense: Text = ""
    defense: Text = ""
    to_attack: Text = ""
    set_piece_for: Text = ""
    set_piece_against: Text = ""


class ObjectiveIn(CamelModel):
    id: Id
    dimension: Literal["tactical", "technical", "physical", "psychological", "social"]
    text: str = Field(default="", max_length=500)
    indicator: str = Field(default="", max_length=300)
    target: str = Field(default="", max_length=300)


class PeriodIn(CamelModel):
    id: Id
    type: Literal["general", "specific", "competitive", "transition"]
    start_date: Day
    end_date: Day


class MesocycleIn(CamelModel):
    """The place of a mesocycle in the season. What is worked in it is MesocycleDetailsIn."""
    id: Id
    name: str = Field(default="", max_length=120)
    type: Literal["introductory", "development", "precompetitive", "competitive", "recovery"]
    start_date: Day
    end_date: Day


class SeasonFields(CamelModel):
    name: str = Field(min_length=1, max_length=120, pattern=r"\S")
    start_date: Day
    end_date: Day
    stage: Literal["initiation", "formation", "performance"] | None = None
    training_days: list[TrainingDayIn] = Field(default_factory=list, max_length=14)
    system: str = Field(default="", max_length=40)
    alternate_system: str = Field(default="", max_length=40)
    principles: PrinciplesIn = Field(default_factory=PrinciplesIn)
    objectives: list[ObjectiveIn] = Field(default_factory=list, max_length=30)
    diagnosis: str = Field(default="", max_length=3000)
    evaluation_dates: list[Day] = Field(default_factory=list, max_length=12)
    periods: list[PeriodIn] = Field(default_factory=list, max_length=12)
    mesocycles: list[MesocycleIn] = Field(default_factory=list, max_length=26)


class SeasonUpdateIn(SeasonFields):
    updated_at: str = Field(min_length=1, max_length=40)  # of the version being edited: 409 if somebody saved after it


class ContentIn(CamelModel):
    """How the training time is shared, in percent."""
    tactical: Percent = 0
    technical: Percent = 0
    physical: Percent = 0
    psychological: Percent = 0
    set_pieces: Percent = 0


class MesocycleDetailsIn(SubmitIn):
    objective: Text = ""
    objective_ids: list[Id] = Field(default_factory=list, max_length=30)  # of the season
    principles: Text = ""
    content: ContentIn = Field(default_factory=ContentIn)
    loads: list[Load | None] = Field(default_factory=list, max_length=14)  # one per week, Monday to Sunday


class EvaluationIn(SubmitIn):
    evaluation: Text = ""


class PartIn(SubmitIn):
    """What is submitted, reviewed or reopened: one mesocycle, or the season itself without `mesocycle_id`."""
    mesocycle_id: Id | None = None


class PartReviewIn(PartIn):
    approved: bool
    comment: Text = ""


class SeasonCommentIn(CamelModel):
    text: str = Field(min_length=1, max_length=2000, pattern=r"\S")
    mesocycle_id: Id | None = None
    reply_to: str | None = Field(default=None, max_length=200)
