"""Import: suggested tasks and exams from text or a PDF, saved only when confirmed.

A preview saves nothing. The AI service reads the text; the backend checks the
answer, and marks what is missing or looks wrong, so the user can fix it before
confirming. A confirmed list is saved completely or not at all.
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app import db
from app.ai_client import AIClientDep, AIServiceBadOutput, AIServiceUnavailable
from app.ai_contract import (
    ExtractRequest,
    FallbackReason,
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


class ImportPreview(BaseModel):
    suggestions: list[Suggestion]
    partly_read: bool  # a long text: only the parts about tasks were read


class DateChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: int
    due_at: LocalDatetime


class ImportConfirm(BaseModel):
    """What the user approved, after any edits."""

    model_config = ConfigDict(extra="forbid")

    create: list[TaskCreate] = Field(default_factory=list, max_length=100)
    move: list[DateChange] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def check_lists(self):
        if not self.create and not self.move:
            raise ValueError("there is nothing to save")
        ids = [change.task_id for change in self.move]
        if len(ids) != len(set(ids)):
            raise ValueError("a task can be moved only once")
        return self


def suggestion(item: FoundItem, tasks: dict[int, TaskPublic], today: date):
    task = tasks.get(item.task_id)
    course_id = task.course_id if task else item.course_id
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
    elif any(
        other.course_id == course_id
        and (
            plain(other.title) == plain(item.title)
            or (other.type == item.type and other.due_at.date() == item.date)
        )
        for other in tasks.values()
    ):
        review.append("may_exist")
    return Suggestion(
        **item.model_dump(include={"quote", "title", "type", "date", "time"}),
        location=item.location,
        course_id=course_id,
        task=task,
        review=review,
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
    try:
        answer = ai.extract(request)
    except AIServiceUnavailable as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, detail="AI service unavailable"
        ) from exc
    except AIServiceBadOutput as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, detail="AI service returned invalid output"
        ) from exc
    # The service answered, but its model did not: nothing was read, and an
    # empty list would look as if the text has no tasks.
    if answer.failure_reason == FallbackReason.INVALID_OUTPUT:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, detail="AI service returned invalid output"
        )
    if answer.failure_reason is not None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, detail="AI service unavailable"
        )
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
    """Save what the user approved: everything, or nothing if any part is wrong."""
    # autoflush off: a later item that fails must leave nothing behind.
    with session.no_autoflush:
        try:
            tasks = [new_task(session, user, task) for task in body.create]
            tasks += [
                change_task(
                    session,
                    user,
                    own_task(session, user, change.task_id),
                    TaskUpdate(due_at=change.due_at),
                )
                for change in body.move
            ]
        except Exception:
            session.rollback()
            raise
    session.commit()
    return [public(session, task) for task in tasks]
