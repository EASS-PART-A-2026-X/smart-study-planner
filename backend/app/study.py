"""The study timer: sessions of study time on one task.

A session is running until it is stopped, and then keeps its length in whole
minutes. Its day is the day it started. The timer is optional: study time can
also be added by hand. Neither is a claim that the work is finished.
"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, NaiveDatetime
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app import analytics, db
from app.auth import CurrentUser
from app.models import FINISHED_STATUSES, StudySession, Task, User
from app.queries import own_task, public, study_minutes

# A longer timer was most likely forgotten, so its length is asked, not guessed.
MAX_MINUTES = 12 * 60


def get_now() -> datetime:
    """Local time. A dependency, so tests can move the clock."""
    return datetime.now().replace(microsecond=0)


NowDep = Annotated[datetime, Depends(get_now)]

router = APIRouter(tags=["study timer"])


class StudyStart(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: int


class StudyStop(BaseModel):
    """Optional correction: the minutes really studied, never more than passed."""

    model_config = ConfigDict(extra="forbid")

    minutes: int | None = Field(default=None, ge=0, le=MAX_MINUTES)


class StudyLog(BaseModel):
    """Study time added by hand, for today."""

    model_config = ConfigDict(extra="forbid")

    task_id: int
    minutes: int = Field(ge=1, le=MAX_MINUTES)


class StudySessionPublic(BaseModel):
    id: int
    task_id: int
    title: str
    course: str
    started_at: NaiveDatetime
    minutes: int | None  # None while the timer is running


class StudiedTask(BaseModel):
    task_id: int
    title: str
    course: str
    minutes: int


class StudyToday(BaseModel):
    running: StudySessionPublic | None
    minutes: int  # stopped sessions that started today
    tasks: list[StudiedTask]


def session_public(row: StudySession, task: Task) -> StudySessionPublic:
    return StudySessionPublic(
        id=row.id,
        task_id=row.task_id,
        title=task.title,
        course=task.course.name,
        started_at=row.started_at,
        minutes=row.minutes,
    )


def running_session(session: Session, user: User) -> StudySession | None:
    return session.exec(
        select(StudySession).where(
            StudySession.user_id == user.id,
            StudySession.minutes.is_(None),
        )
    ).first()


@router.post(
    "/study/start",
    response_model=StudySessionPublic,
    status_code=status.HTTP_201_CREATED,
)
def start(
    body: StudyStart, session: db.SessionDep, user: CurrentUser, now: NowDep
) -> StudySessionPublic:
    task = own_task(session, user, body.task_id)
    if public(session, task).status in FINISHED_STATUSES:
        raise HTTPException(
            status.HTTP_409_CONFLICT, detail="This task is already finished."
        )
    row = StudySession(user_id=user.id, task_id=task.id, started_at=now)
    session.add(row)
    try:
        session.commit()
    except IntegrityError as exc:  # the one_running_timer index
        session.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="A timer is already running. Stop it first.",
        ) from exc
    return session_public(row, task)


@router.post("/study/stop", response_model=StudySessionPublic)
def stop(
    session: db.SessionDep,
    user: CurrentUser,
    now: NowDep,
    body: StudyStop | None = None,
) -> StudySessionPublic:
    row = running_session(session, user)
    if row is None:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="No timer is running.")
    # Local time can jump back an hour in autumn; a session is never negative.
    passed = max(0, int((now - row.started_at).total_seconds() // 60))
    minutes = body.minutes if body and body.minutes is not None else None
    if minutes is None:
        if passed > MAX_MINUTES:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                detail="This timer ran for more than 12 hours. "
                "Enter how many minutes you studied.",
            )
        minutes = passed
    elif minutes > passed:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail=f"The timer has run for only {passed} minutes.",
        )
    row.minutes = minutes
    session.add(row)
    session.commit()
    analytics.timer_stopped()
    return session_public(row, session.get(Task, row.task_id))


@router.post(
    "/study/sessions",
    response_model=StudySessionPublic,
    status_code=status.HTTP_201_CREATED,
)
def add_session(
    body: StudyLog, session: db.SessionDep, user: CurrentUser, now: NowDep
) -> StudySessionPublic:
    """Add study time without the timer. A finished task accepts it too: the last
    hours are often entered after the work is done."""
    task = own_task(session, user, body.task_id)
    row = StudySession(
        user_id=user.id, task_id=task.id, started_at=now, minutes=body.minutes
    )
    session.add(row)
    session.commit()
    return session_public(row, task)


@router.get("/study/today", response_model=StudyToday)
def today(session: db.SessionDep, user: CurrentUser, now: NowDep) -> StudyToday:
    """The running timer, and the time studied today by task."""
    row = running_session(session, user)
    tasks = [
        StudiedTask(
            task_id=task_id, title=task.title, course=task.course.name, minutes=minutes
        )
        for task_id, minutes in study_minutes(session, user, now.date()).items()
        if minutes and (task := session.get(Task, task_id))
    ]
    return StudyToday(
        running=session_public(row, session.get(Task, row.task_id)) if row else None,
        minutes=sum(task.minutes for task in tasks),
        tasks=sorted(tasks, key=lambda task: (-task.minutes, task.task_id)),
    )


@router.get("/tasks/{task_id}/sessions", response_model=list[StudySessionPublic])
def task_sessions(
    task_id: int, session: db.SessionDep, user: CurrentUser
) -> list[StudySessionPublic]:
    """A task's sessions, the latest first."""
    task = own_task(session, user, task_id)
    rows = session.exec(
        select(StudySession)
        .where(StudySession.task_id == task_id)
        .order_by(StudySession.started_at.desc(), StudySession.id.desc())
    )
    return [session_public(row, task) for row in rows]


@router.delete("/study/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(session_id: int, session: db.SessionDep, user: CurrentUser) -> None:
    """Remove a session, or cancel the running timer without saving it."""
    row = session.get(StudySession, session_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Session not found")
    session.delete(row)
    session.commit()
