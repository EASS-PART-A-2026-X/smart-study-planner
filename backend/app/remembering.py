"""How a user last looked at their tasks: the view and the filters.

Kept with the account, so it follows the user to another device and never reaches
anyone else who logs in on the same browser. What was searched for is not kept.
"""

from enum import StrEnum

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlmodel import Session

from app import db
from app.auth import CurrentUser
from app.models import TaskType, TaskView, User
from app.queries import user_courses

router = APIRouter(tags=["task view"])


class View(StrEnum):
    URGENCY = "urgency"
    COURSE = "course"


class TaskViewBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    view: View = View.URGENCY
    course_ids: list[int] = Field(default_factory=list, max_length=500)
    types: list[TaskType] = Field(default_factory=list, max_length=50)


def still_valid(
    session: Session, user: User, view: object, course_ids: object, types: object
) -> TaskViewBody:
    """What can still be used. A course may be gone, and an older or a newer version
    of the app may have saved a value this one does not know: neither is an error."""
    own = {course.id for course in user_courses(session, user)}
    courses = course_ids if isinstance(course_ids, list) else []
    kinds = types if isinstance(types, list) else []
    return TaskViewBody(
        view=view if view in list(View) else View.URGENCY,
        course_ids=sorted(own.intersection(c for c in courses if type(c) is int)),
        types=[kind for kind in TaskType if kind in kinds],
    )


@router.get("/task-view")
def read_task_view(session: db.SessionDep, user: CurrentUser) -> TaskViewBody:
    row = session.get(TaskView, user.id)
    if row is None:
        return TaskViewBody()
    return still_valid(session, user, row.view, row.course_ids, row.types)


@router.put("/task-view")
def save_task_view(
    body: TaskViewBody, session: db.SessionDep, user: CurrentUser
) -> TaskViewBody:
    """Replace it. A course that is not the user's is left out of the answer, the same
    whether it was deleted or is someone else's."""
    kept = still_valid(session, user, body.view, body.course_ids, body.types)
    session.merge(TaskView(user_id=user.id, **kept.model_dump(mode="json")))
    session.commit()
    return kept


def forget_course(session: Session, user: User, course_id: int) -> None:
    """SQLite may give a deleted course's id to the next one, which nobody chose."""
    row = session.get(TaskView, user.id)
    if row is not None and isinstance(row.course_ids, list):
        row.course_ids = [cid for cid in row.course_ids if cid != course_id]
        session.add(row)
