from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, status
from sqlmodel import Session, delete, func, select

from app import (
    adjusting,
    analytics,
    auth,
    calendar_export,
    db,
    importing,
    planning,
    remembering,
    study,
)
from app.auth import CurrentUser
from app.models import (
    Course,
    CourseCreate,
    CoursePublic,
    CourseTasks,
    StudySession,
    Task,
    TaskCreate,
    TaskPublic,
    TaskUpdate,
    User,
)
from app.ordering import by_course, by_urgency
from app.queries import own_course, own_task, public, user_courses, user_tasks
from app.writes import change_task, new_task


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.create_db_and_tables()
    yield
    db.engine.dispose()


app = FastAPI(title="Smart Study Planner", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(planning.router)
app.include_router(calendar_export.router)
app.include_router(study.router)
app.include_router(importing.router)
app.include_router(adjusting.router)
app.include_router(remembering.router)


def save(session: Session, row: Course | Task):
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def check_name_is_free(
    session: Session, user: User, name: str, course_id: int | None = None
) -> None:
    """A user's course names are unique, ignoring upper/lower case ("Automata" = "automata")."""
    query = select(Course).where(
        Course.user_id == user.id, func.lower(Course.name) == name.lower()
    )
    other = session.exec(query).first()
    if other is not None and other.id != course_id:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail=f"A course named {other.name!r} already exists",
        )


@app.get("/health")
async def health() -> dict[str, str]:
    # async: answers even while every worker thread is busy, so a host that keeps
    # checking does not restart a server that is only under load.
    return {"status": "ok"}


# ---- Courses ----


@app.get("/courses", response_model=list[CoursePublic])
def list_courses(session: db.SessionDep, user: CurrentUser) -> list[Course]:
    return sorted(
        user_courses(session, user), key=lambda course: course.name.casefold()
    )


@app.post("/courses", response_model=CoursePublic, status_code=status.HTTP_201_CREATED)
def create_course(
    body: CourseCreate, session: db.SessionDep, user: CurrentUser
) -> Course:
    check_name_is_free(session, user, body.name)
    return save(session, Course.model_validate(body, update={"user_id": user.id}))


@app.patch("/courses/{course_id}", response_model=CoursePublic)
def rename_course(
    course_id: int, body: CourseCreate, session: db.SessionDep, user: CurrentUser
) -> Course:
    course = own_course(session, user, course_id)
    check_name_is_free(session, user, body.name, course_id)
    course.name = body.name
    return save(session, course)


@app.delete("/courses/{course_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_course(course_id: int, session: db.SessionDep, user: CurrentUser) -> None:
    course = own_course(session, user, course_id)
    if (
        session.exec(select(Task).where(Task.course_id == course_id)).first()
        is not None
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="This course still has tasks. Delete them first.",
        )
    remembering.forget_course(session, user, course_id)
    session.delete(course)
    session.commit()


# ---- Tasks ----


@app.get("/tasks", response_model=list[TaskPublic])
def list_tasks(
    session: db.SessionDep, user: CurrentUser, include_done: bool = True
) -> list[TaskPublic]:
    """All of the user's tasks in one list, the most urgent first."""
    return by_urgency(user_tasks(session, user, include_done))


@app.get("/tasks/by-course", response_model=list[CourseTasks])
def list_tasks_by_course(
    session: db.SessionDep, user: CurrentUser, include_done: bool = True
) -> list[CourseTasks]:
    """Every course of the user with its tasks by urgency; courses without tasks come last."""
    courses = [
        CoursePublic.model_validate(course) for course in user_courses(session, user)
    ]
    return by_course(user_tasks(session, user, include_done), courses)


@app.post("/tasks", response_model=TaskPublic, status_code=status.HTTP_201_CREATED)
def create_task(
    body: TaskCreate, session: db.SessionDep, user: CurrentUser
) -> TaskPublic:
    task = public(session, save(session, new_task(session, user, body)))
    analytics.task_added(task.type)
    return task


@app.get("/tasks/{task_id}", response_model=TaskPublic)
def get_task(task_id: int, session: db.SessionDep, user: CurrentUser) -> TaskPublic:
    return public(session, own_task(session, user, task_id))


@app.patch("/tasks/{task_id}", response_model=TaskPublic)
def update_task(
    task_id: int, body: TaskUpdate, session: db.SessionDep, user: CurrentUser
) -> TaskPublic:
    task = own_task(session, user, task_id)
    return public(session, save(session, change_task(session, user, task, body)))


@app.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(task_id: int, session: db.SessionDep, user: CurrentUser) -> None:
    task = own_task(session, user, task_id)
    # Its study sessions go first: they point at it.
    session.exec(delete(StudySession).where(StudySession.task_id == task_id))
    session.delete(task)
    session.commit()
