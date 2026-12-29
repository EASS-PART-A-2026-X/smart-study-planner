"""Import: suggested tasks and exams from text or a PDF, saved only when confirmed.

A preview saves nothing. The AI service reads the text; the backend checks the
answer, and marks what is missing or looks wrong, so the user can fix it before
confirming. A confirmed list is saved completely or not at all.
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app import analytics, db
from app.ai_client import AIClientDep, ai_errors
from app.ai_contract import (
    ExtractRequest,
    FoundItem,
    KnownCourse,
    KnownTask,
    plain,
)
from app.auth import CurrentUser
from app.models import LocalDatetime, TaskCreate, TaskPublic, TaskType, TaskUpdate
from app.pdf_text import MAX_BYTES, UnreadablePdf, pdf_text
from app.planning import TodayDep
from app.queries import own_task, public, user_courses, user_tasks
from app.writes import change_task, invalid, new_task

MAX_TEXT = 200_000  # the AI service's limits
MAX_KNOWN = 200

router = APIRouter(prefix="/import", tags=["import"])


class ImportText(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text: str = Field(min_length=1, max_length=MAX_TEXT)
    # The day the text was written, or the lecture took place.
    written_on: date


class Suggestion(BaseModel):
    """One task to add, or, with `task`, an existing task whose date moved."""

    quote: str  # the words in the text it comes from
    title: str
    type: TaskType
    course_id: int | None
    date: Annotated[date | None, Field()]
    time: str | None  # "HH:MM"
    location: str | None
    task: TaskPublic | None  # as it is now
    # What to check or fill in: the AI service's flags, and no_course, no_date,
    # no_time, in_the_past, may_exist, unchanged.
    review: list[str]
    # The courses where a similar task is already saved. When the text names no
    # course, the user's choice decides whether this may be a duplicate.
    exists_in: list[int]


class ImportPreview(BaseModel):
    suggestions: list[Suggestion]
    partly_read: bool  # a long text: only the parts about tasks were read


class NewItem(TaskCreate):
    """A task to add. A likely duplicate is refused unless the user, who was told
    about it, chose to add it anyway."""

    duplicate_ok: bool = False


class DateChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: int
    due_at: LocalDatetime


class ImportConfirm(BaseModel):
    """What the user approved, after any edits."""

    model_config = ConfigDict(extra="forbid")

    create: list[NewItem] = Field(default_factory=list, max_length=100)
    move: list[DateChange] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def check_lists(self):
        if not self.create and not self.move:
            raise ValueError("there is nothing to save")
        ids = [change.task_id for change in self.move]
        if len(ids) != len(set(ids)):
            raise ValueError("a task can be moved only once")
        return self


def similar(title: str, type_: TaskType, day: date | None, task: TaskPublic) -> bool:
    """Whether a new item looks like `task`, if both are in the same course."""
    return plain(task.title) == plain(title) or (
        task.type == type_ and task.due_at.date() == day
    )


def repeated(create: list[NewItem], saved: list[TaskPublic]) -> list[int]:
    """The places in `create` of likely duplicates the user has not approved: of a
    saved task, or of an item before it with the same title and day."""
    places, before = [], set()
    for n, item in enumerate(create):
        day = item.due_at.date()
        itself = (item.course_id, plain(item.title), day)
        if not item.duplicate_ok and (
            itself in before
            or any(
                task.course_id == item.course_id
                and similar(item.title, item.type, day, task)
                for task in saved
            )
        ):
            places.append(n)
        before.add(itself)
    return places


def suggestion(item: FoundItem, tasks: dict[int, TaskPublic], today: date):
    task = tasks.get(item.task_id)
    course_id = task.course_id if task else item.course_id
    exists_in = {
        other.course_id
        for other in tasks.values()
        if task is None and similar(item.title, item.type, item.date, other)
    }
    review = [flag.value for flag in item.flags]
    if course_id is None:
        review.append("no_course")
    if item.date is None:
        review.append("no_date")
    elif item.date < today:
        review.append("in_the_past")
    if item.time is None:
        review.append("no_time")
    if task is not None:
        same_day = item.date == task.due_at.date()
        if same_day and item.time in (None, f"{task.due_at:%H:%M}"):
            review.append("unchanged")
    elif course_id in exists_in:
        review.append("may_exist")
    return Suggestion(
        **item.model_dump(include={"quote", "title", "type", "date", "time"}),
        location=item.location,
        course_id=course_id,
        task=task,
        review=review,
        exists_in=sorted(exists_in),
    )


def make_preview(
    body: ImportText, session: db.Session, user: CurrentUser, ai: AIClientDep, today
) -> ImportPreview:
    everything = {
        task.id: task for task in user_tasks(session, user, include_done=True)
    }
    # Only unfinished tasks can be moved; the nearest first.
    open_tasks = sorted(
        user_tasks(session, user, include_done=False), key=lambda task: task.due_at
    )
    request = ExtractRequest(
        text=body.text,
        written_on=body.written_on,
        courses=[
            KnownCourse(id=course.id, name=course.name)
            for course in user_courses(session, user)[:MAX_KNOWN]
        ],
        tasks=[
            KnownTask(
                id=task.id,
                title=task.title,
                course=task.course.name,
                type=task.type,
                due_at=task.due_at,
            )
            for task in open_tasks[:MAX_KNOWN]
        ],
    )
    with ai_errors():
        answer = ai.extract(request)
    return ImportPreview(
        suggestions=[suggestion(item, everything, today) for item in answer.items],
        partly_read=answer.partly_read,
    )


@router.post("/text", response_model=ImportPreview)
def preview_text(
    body: ImportText,
    session: db.SessionDep,
    user: CurrentUser,
    ai: AIClientDep,
    today: TodayDep,
) -> ImportPreview:
    """Suggestions from pasted text. Saves nothing."""
    return make_preview(body, session, user, ai, today)


@router.post("/pdf", response_model=ImportPreview)
def preview_pdf(
    file: Annotated[UploadFile, File()],
    written_on: Annotated[date, Form()],
    session: db.SessionDep,
    user: CurrentUser,
    ai: AIClientDep,
    today: TodayDep,
) -> ImportPreview:
    """Suggestions from a PDF. The file is read in memory and never stored."""
    try:
        text = pdf_text(file.file.read(MAX_BYTES + 1))
    except UnreadablePdf as exc:
        raise invalid("file", str(exc)) from exc
    body = ImportText(text=text.strip()[:MAX_TEXT], written_on=written_on)
    return make_preview(body, session, user, ai, today)


@router.post(
    "/confirm", response_model=list[TaskPublic], status_code=status.HTTP_201_CREATED
)
def confirm(
    body: ImportConfirm, session: db.SessionDep, user: CurrentUser
) -> list[TaskPublic]:
    """Save what the user approved: everything, or nothing if any part is wrong.

    Duplicates are checked again here: the course may have been chosen, or the task
    saved, after the preview. A 409 names their places in `create`."""
    saved = user_tasks(session, user, include_done=True)
    # autoflush off: a later item that fails must leave nothing behind.
    with session.no_autoflush:
        try:
            tasks = [
                new_task(
                    session,
                    user,
                    TaskCreate.model_validate(
                        item.model_dump(exclude={"duplicate_ok"})
                    ),
                )
                for item in body.create
            ]
            tasks += [
                change_task(
                    session,
                    user,
                    own_task(session, user, change.task_id),
                    TaskUpdate(due_at=change.due_at),
                )
                for change in body.move
            ]
            if places := repeated(body.create, saved):
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    detail={
                        "message": "Some items may already be saved.",
                        "repeated": places,
                    },
                )
        except Exception:
            session.rollback()
            raise
    session.commit()
    analytics.import_confirmed(added=len(body.create), moved=len(body.move))
    return [public(session, task) for task in tasks]
