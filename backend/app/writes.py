"""Creating and changing tasks, shared by the task routes and the import.

Nothing here commits, so several changes can be saved together or not at all.
"""

from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlmodel import Session

from app.models import Course, Task, TaskCreate, TaskType, TaskUpdate, User


def invalid(field: str, message: str) -> RequestValidationError:
    """A 422 in the same shape as FastAPI's own validation errors."""
    return RequestValidationError(
        [{"loc": ("body", field), "msg": message, "type": "value_error"}]
    )


def check_own_course(session: Session, user: User, course_id: int) -> None:
    course = session.get(Course, course_id)
    if course is None or course.user_id != user.id:
        raise invalid("course_id", "there is no course with this id")


def new_task(session: Session, user: User, body: TaskCreate) -> Task:
    check_own_course(session, user, body.course_id)
    task = Task.model_validate(body)
    session.add(task)
    return task


def change_task(session: Session, user: User, task: Task, body: TaskUpdate) -> Task:
    changes = body.model_dump(exclude_unset=True)
    merged = task.model_dump(exclude={"id", "calendar_id"}) | changes
    if merged["type"] == TaskType.EXAM and "status" not in changes:
        # A task becoming an exam drops its stored status: an exam's status comes
        # from its date. A status the client sent is kept, so validation rejects it.
        merged["status"] = None
    if merged["type"] != TaskType.OTHER and "custom_type" not in changes:
        merged["custom_type"] = None  # the name belonged to the type it had
    try:
        checked = TaskCreate.model_validate(merged)
    except ValidationError as error:
        # Same 422 response as an invalid request body.
        raise RequestValidationError(
            error.errors(include_url=False, include_context=False)
        )
    check_own_course(session, user, checked.course_id)
    task.sqlmodel_update(checked.model_dump())
    session.add(task)
    return task
