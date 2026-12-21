"""GET /calendar.ics: a user's exams and deadlines as a calendar file.

The file is a copy made at that moment; the calendar app does not follow later
changes. Each event keeps the same UID, so an app can recognise it in a newer file.
"""

from datetime import UTC, datetime, tzinfo
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, status
from icalendar import Calendar, Event

from app import db
from app.auth import CurrentUser
from app.models import TaskPublic, TaskType
from app.queries import user_tasks

# Homework is frequent and small, so it is left out unless asked for.
DEFAULT_TYPES = (
    TaskType.EXAM,
    TaskType.SUBMISSION,
    TaskType.ONLINE_QUIZ,
    TaskType.PROJECT,
)

router = APIRouter(tags=["calendar"])


def to_utc(local: datetime, zone: tzinfo | None = None) -> datetime:
    """The server's local time (see to_local_time) as UTC, which every calendar
    app shows in its own time zone. Tests pass a zone."""
    return local.replace(tzinfo=zone).astimezone(UTC)


def make_calendar(
    tasks: list[TaskPublic], now: datetime, zone: tzinfo | None = None
) -> bytes:
    calendar = Calendar()
    calendar.add("prodid", "-//Smart Study Planner//EN")
    calendar.add("version", "2.0")
    calendar.add("method", "PUBLISH")
    for task in tasks:
        event = Event()
        event.add("uid", f"task-{task.id}@smart-study-planner")
        event.add("dtstamp", to_utc(now, zone))
        # A moment with no end: the app does not know how long an exam takes.
        event.add("dtstart", to_utc(task.due_at, zone))
        event.add("summary", f"{task.title} ({task.course.name})")
        if task.location:
            event.add("location", task.location)
        if details := "\n".join(text for text in (task.link, task.notes) if text):
            event.add("description", details)
        event.add("transp", "TRANSPARENT")  # a deadline does not make you busy
        calendar.add_component(event)
    return calendar.to_ical()


@router.get(
    "/calendar.ics",
    response_class=Response,
    responses={200: {"content": {"text/calendar": {}}}},
)
def export_calendar(
    session: db.SessionDep,
    user: CurrentUser,
    types: Annotated[list[TaskType] | None, Query()] = None,
    task_ids: Annotated[list[int] | None, Query(max_length=500)] = None,
) -> Response:
    """Upcoming, unfinished work: exactly `task_ids` if given, otherwise by type."""
    now = datetime.now()
    tasks = [
        task
        for task in user_tasks(session, user, include_done=False)
        if task.due_at >= now
    ]
    if task_ids is not None:
        wanted = set(task_ids)
        tasks = [task for task in tasks if task.id in wanted]
        if len(tasks) != len(wanted):  # missing, finished, or another user's
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Task not found")
    else:
        tasks = [task for task in tasks if task.type in (types or DEFAULT_TYPES)]
    if not tasks:  # a calendar file must have at least one event
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, detail="There is nothing upcoming to export."
        )
    tasks.sort(key=lambda task: (task.due_at, task.id))
    return Response(
        make_calendar(tasks, now),
        media_type="text/calendar",
        headers={"Content-Disposition": 'attachment; filename="study-planner.ics"'},
    )
