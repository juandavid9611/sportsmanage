"""Season plans API. Only the staff of a category reads them; club accounts only."""
from dataclasses import dataclass

from fastapi import APIRouter, Depends, Query

from api.microcycles import club_settings, club_timezone
from api.schemas.microcycles import ResolvedIn
from api.schemas.season_plans import (
    EvaluationIn,
    MesocycleDetailsIn,
    PartIn,
    PartReviewIn,
    SeasonCommentIn,
    SeasonFields,
    SeasonUpdateIn,
)
from api.training_sessions import AUTHORS, REVIEWERS, run_service
from auth import ClubAccountChecker, get_account_id, get_current_user
from di import get_season_plan_service
from services.season_plan_service import SeasonPlanService

router = APIRouter(prefix="/season-plans", tags=["season-plans"],
                   dependencies=[Depends(ClubAccountChecker()), Depends(AUTHORS)])


@dataclass
class Caller:
    """Who asks, and about which category."""
    workspace_id: str
    account_id: str
    user_id: str


def caller(workspace_id: str = Query(...), account_id: str = Depends(get_account_id),
           user: dict = Depends(get_current_user)) -> Caller:
    return Caller(workspace_id, account_id, user["sub"])


def _run(fn):
    return run_service(fn, missing="Season plan not found")


Service = Depends(get_season_plan_service)
Who = Depends(caller)


@router.get("")
async def list_plans(who: Caller = Who, svc: SeasonPlanService = Service):
    return _run(lambda: svc.list_plans(who.workspace_id, who.account_id))


# Declared before /{plan_id} so "matches" and "inbox" are never captured as an id.
@router.get("/matches")
async def matches(since: str = Query(...), until: str = Query(...), who: Caller = Who,
                  tz: str = Depends(club_timezone), svc: SeasonPlanService = Service):
    return _run(lambda: svc.matches(who.workspace_id, who.account_id, tz, since, until))


@router.get("/inbox", dependencies=[Depends(REVIEWERS)])
async def inbox(who: Caller = Who, svc: SeasonPlanService = Service):
    """What waits for review in every category the caller reviews (not only `workspace_id`)."""
    return _run(lambda: svc.inbox(who.account_id, who.user_id))


@router.post("")
async def create_plan(body: SeasonFields, who: Caller = Who, svc: SeasonPlanService = Service):
    return _run(lambda: svc.create(who.workspace_id, who.account_id, body, who.user_id))


@router.get("/{plan_id}")
async def get_plan(plan_id: str, who: Caller = Who, svc: SeasonPlanService = Service):
    return _run(lambda: svc.get(plan_id, who.workspace_id, who.account_id))


@router.put("/{plan_id}")
async def update_plan(plan_id: str, body: SeasonUpdateIn, who: Caller = Who, svc: SeasonPlanService = Service):
    return _run(lambda: svc.update(plan_id, who.workspace_id, who.account_id, body, who.user_id))


@router.delete("/{plan_id}")
async def delete_plan(plan_id: str, who: Caller = Who, svc: SeasonPlanService = Service):
    _run(lambda: svc.delete(plan_id, who.workspace_id, who.account_id, who.user_id) or None)
    return {"deleted_season_plan_id": plan_id}


@router.put("/{plan_id}/mesocycles/{mesocycle_id}")
async def update_mesocycle(plan_id: str, mesocycle_id: str, body: MesocycleDetailsIn, who: Caller = Who,
                           svc: SeasonPlanService = Service):
    return _run(lambda: svc.update_mesocycle(plan_id, mesocycle_id, who.workspace_id, who.account_id, body,
                                             who.user_id))


@router.put("/{plan_id}/mesocycles/{mesocycle_id}/evaluation")
async def evaluate_mesocycle(plan_id: str, mesocycle_id: str, body: EvaluationIn, who: Caller = Who,
                             svc: SeasonPlanService = Service):
    return _run(lambda: svc.evaluate(plan_id, mesocycle_id, who.workspace_id, who.account_id, body, who.user_id))


@router.post("/{plan_id}/submit")
async def submit(plan_id: str, body: PartIn, who: Caller = Who, svc: SeasonPlanService = Service):
    return _run(lambda: svc.submit(plan_id, who.workspace_id, who.account_id, body, who.user_id))


@router.post("/{plan_id}/review", dependencies=[Depends(REVIEWERS)])
async def review(plan_id: str, body: PartReviewIn, who: Caller = Who, settings: dict = Depends(club_settings),
                 svc: SeasonPlanService = Service):
    return _run(lambda: svc.review(plan_id, who.workspace_id, who.account_id, body, who.user_id,
                                   allow_self_review=settings["selfReviewEnabled"]))


@router.post("/{plan_id}/new-version")
async def new_version(plan_id: str, body: PartIn, who: Caller = Who, svc: SeasonPlanService = Service):
    return _run(lambda: svc.new_version(plan_id, who.workspace_id, who.account_id, body, who.user_id))


@router.get("/{plan_id}/history")
async def history(plan_id: str, who: Caller = Who, svc: SeasonPlanService = Service):
    return _run(lambda: svc.history(plan_id, who.workspace_id, who.account_id))


@router.post("/{plan_id}/comments")
async def add_comment(plan_id: str, body: SeasonCommentIn, who: Caller = Who, svc: SeasonPlanService = Service):
    return _run(lambda: svc.comment(plan_id, who.workspace_id, who.account_id, body, who.user_id))


@router.put("/{plan_id}/comments/{comment_id}")
async def resolve_comment(plan_id: str, comment_id: str, body: ResolvedIn, who: Caller = Who,
                          svc: SeasonPlanService = Service):
    return _run(lambda: svc.resolve(plan_id, comment_id, who.workspace_id, who.account_id, body.resolved,
                                    who.user_id))
