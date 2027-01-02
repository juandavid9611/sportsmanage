"""Task library API: my tasks and the ones the club published. Coaches and reviewers of a club only."""

from fastapi import APIRouter, Depends, Path, Query

from auth import ClubAccountChecker, get_account_id, get_current_user, get_workspace_role
from api.schemas.training_tasks import FavoriteIn, ShareIn, TaskIn
from api.training_sessions import AUTHORS, run_service
from di import get_training_task_service
from services.training_task_service import TrainingTaskService

router = APIRouter(
    prefix="/training-tasks",
    tags=["training-tasks"],
    dependencies=[Depends(ClubAccountChecker()), Depends(AUTHORS)],
)

REVIEWER_ROLES = frozenset({"admin", "team_owner"})


class Caller:
    """Who asks. The library is of the whole club; `workspace_id` only tells the role they have."""

    def __init__(self, workspace_id: str = Query(...), account_id: str = Depends(get_account_id),
                 user: dict = Depends(get_current_user), role: str = Depends(get_workspace_role)):
        self.args = (account_id, user.get("sub", ""))
        self.reviewer = role in REVIEWER_ROLES


def _run(fn):
    return run_service(fn, missing="Task not found")


@router.get("")
async def get_library(who: Caller = Depends(), svc: TrainingTaskService = Depends(get_training_task_service)):
    """{tasks, favorites}. Without the drawings (`hasDiagram` tells they exist): they come with each task."""
    return svc.library(*who.args, who.reviewer)


@router.post("")
async def create_task(body: TaskIn, who: Caller = Depends(),
                      svc: TrainingTaskService = Depends(get_training_task_service)):
    return _run(lambda: svc.create(body, *who.args))


@router.get("/{task_id}")
async def get_task(task_id: str, who: Caller = Depends(),
                   svc: TrainingTaskService = Depends(get_training_task_service)):
    return _run(lambda: svc.get(task_id, *who.args, who.reviewer))


@router.put("/{task_id}")
async def update_task(task_id: str, body: TaskIn, who: Caller = Depends(),
                      svc: TrainingTaskService = Depends(get_training_task_service)):
    return _run(lambda: svc.update(task_id, body, *who.args, who.reviewer))


@router.delete("/{task_id}")
async def delete_task(task_id: str, who: Caller = Depends(),
                      svc: TrainingTaskService = Depends(get_training_task_service)):
    _run(lambda: svc.delete(task_id, *who.args, who.reviewer))
    return {"deleted_task_id": task_id}


@router.put("/{task_id}/share")
async def share_task(task_id: str, body: ShareIn, who: Caller = Depends(),
                     svc: TrainingTaskService = Depends(get_training_task_service)):
    return _run(lambda: svc.share(task_id, body.share, *who.args, who.reviewer))


@router.put("/{task_id}/favorite")
async def favorite_task(body: FavoriteIn, task_id: str = Path(max_length=100), who: Caller = Depends(),
                        svc: TrainingTaskService = Depends(get_training_task_service)):
    return _run(lambda: svc.set_favorite(task_id, body.favorite, *who.args))
