"""Reading a user's courses, tasks and study time, shared by the routes."""

from datetime import date, datetime, time, timedelta

from fastapi import HTTPException, status
from sqlmodel import Session, func, select

from app.models import (
    FINISHED_STATUSES,
    Course,
    StudySession,
    Task,
    TaskPublic,
    User,
)

# Another user's course or task answers 404, exactly like a missing one:
# a 403 would confirm to a stranger that the id exists.


def own_course(session: Session, user: User, course_id: int) -> Course:
    course = session.get(Course, course_id)
    if course is None or course.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Course not found")
    return course


def own_task(session: Session, user: User, task_id: int) -> Task:
    task = session.get(Task, task_id)
    if task is None or task.course.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Task not found")
    return task


def study_minutes(
    session: Session, user: User, day: date | None = None
) -> dict[int, int]:
    """Minutes of stopped study sessions by task id, in all or on one day."""
    query = (
        select(StudySession.task_id, func.sum(StudySession.minutes))
        .where(StudySession.user_id == user.id, StudySession.minutes.is_not(None))
        .group_by(StudySession.task_id)
    )
    if day is not None:
        midnight = datetime.combine(day, time())
        query = query.where(
            StudySession.started_at >= midnight,
            StudySession.started_at < midnight + timedelta(days=1),
        )
    return dict(session.exec(query).all())


def public(session: Session, task: Task) -> TaskPublic:
    minutes = session.exec(
        select(func.sum(StudySession.minutes)).where(StudySession.task_id == task.id)
    ).one()
    return TaskPublic.model_validate(task, update={"studied_minutes": minutes or 0})


def user_courses(session: Session, user: User) -> list[Course]:
    return list(session.exec(select(Course).where(Course.user_id == user.id)))


def user_tasks(session: Session, user: User, include_done: bool) -> list[TaskPublic]:
    query = select(Task).join(Course).where(Course.user_id == user.id)
    minutes = study_minutes(session, user)
    tasks = [
        TaskPublic.model_validate(
            task, update={"studied_minutes": minutes.get(task.id, 0)}
        )
        for task in session.exec(query)
    ]
    if not include_done:
        tasks = [task for task in tasks if task.status not in FINISHED_STATUSES]
    return tasks
