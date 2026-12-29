from datetime import datetime, tzinfo
from enum import StrEnum
from typing import Annotated
from uuid import uuid4

from pydantic import (
    AfterValidator,
    ConfigDict,
    EmailStr,
    NaiveDatetime,
    model_validator,
)
from sqlalchemy import JSON, Column, Index, text
from sqlmodel import Field, Relationship, SQLModel


class TaskType(StrEnum):
    EXAM = "exam"  # מבחן
    SUBMISSION = "submission"  # מטלת הגשה
    ONLINE_QUIZ = "online_quiz"  # בוחן ממוחשב
    HOMEWORK = "homework"  # עבודת בית
    PROJECT = "project"  # פרויקט
    OTHER = "other"  # the user may say what it is, in custom_type


class Language(StrEnum):
    """The interface language a user chose; their own text is never translated."""

    ENGLISH = "en"
    HEBREW = "he"


class TaskStatus(StrEnum):
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    PAST = "past"  # exams only: the exam's date has passed


# Statuses that need no more work; they sort last and can be hidden.
FINISHED_STATUSES = (TaskStatus.DONE, TaskStatus.PAST)


# Fields that only make sense for one kind of task.
# An exam's status is not sent by the client: it is derived from its date.
EXAM_ONLY_FIELDS = ("location",)
NON_EXAM_FIELDS = ("status", "link")


def to_local_time(value: datetime, zone: tzinfo | None = None) -> datetime:
    """Keep every date as local time without a time zone, so they compare safely.

    `zone` is the server's own time zone unless given; tests pass one so the
    result does not depend on the machine they run on.
    """
    if value.tzinfo is not None:
        return value.astimezone(zone).replace(tzinfo=None)
    return value


LocalDatetime = Annotated[datetime, AfterValidator(to_local_time)]


class User(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    email: str = Field(unique=True, index=True)  # stored in lower case
    password_hash: str  # never the password itself, see app/auth.py
    # Stored as plain text ("en", "he"): a database enum column would store the
    # member *name* ("ENGLISH"), which an added column's default cannot match.
    # The API still accepts only Language values (see UserSettings).
    language: str = Field(default=Language.ENGLISH.value)


class AuthToken(SQLModel, table=True):
    """A logged-in session. Only a hash of the token is stored, like a password."""

    token_hash: str = Field(primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    expires_at: NaiveDatetime  # local time, like due_at


class Credentials(SQLModel):
    """Body for sign-up and log-in."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class UserPublic(SQLModel):
    id: int
    email: str
    language: Language


class UserSettings(SQLModel):
    """Body for PATCH /auth/me: what a user may change about their own account."""

    model_config = ConfigDict(extra="forbid")

    language: Language


class TokenPublic(SQLModel):
    access_token: str
    token_type: str = "bearer"


class CourseBase(SQLModel):
    name: str = Field(min_length=1, max_length=100)


class Course(CourseBase, table=True):
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)


class CourseCreate(CourseBase):
    """Body for creating or renaming a course."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CoursePublic(CourseBase):
    id: int


class TaskBase(SQLModel):
    title: str = Field(min_length=1, max_length=200)
    course_id: int = Field(foreign_key="course.id", index=True)
    type: TaskType
    due_at: NaiveDatetime = Field(index=True)  # local time, see to_local_time
    estimated_hours: float | None = Field(default=None, gt=0, le=1000)
    status: TaskStatus | None = None
    link: str | None = Field(default=None, min_length=1, max_length=2000)
    location: str | None = Field(default=None, min_length=1, max_length=200)
    notes: str | None = Field(default=None, max_length=2000)
    # The user's own name for a type that is not in the list, such as "Lab report".
    custom_type: str | None = Field(default=None, min_length=1, max_length=40)


class Task(TaskBase, table=True):
    id: int | None = Field(default=None, primary_key=True)
    course: Course = Relationship()
    # Names the task's event in a calendar file. Not made from the id: SQLite gives the
    # id of a deleted last task to the next one, and a calendar would mix the two up.
    # The empty default lets the version before this column keep working on a new database.
    calendar_id: str = Field(
        default_factory=lambda: uuid4().hex, sa_column_kwargs={"server_default": ""}
    )


class TaskCreate(TaskBase):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    due_at: LocalDatetime

    @model_validator(mode="after")
    def check_fields_match_type(self):
        if self.type != TaskType.OTHER and self.custom_type is not None:
            raise ValueError("only the type 'other' can have: custom_type")
        if self.type == TaskType.EXAM:
            sent = [name for name in NON_EXAM_FIELDS if getattr(self, name) is not None]
            if sent:
                raise ValueError(f"an exam cannot have: {', '.join(sent)}")
        else:
            sent = [
                name for name in EXAM_ONLY_FIELDS if getattr(self, name) is not None
            ]
            if sent:
                raise ValueError(f"only an exam can have: {', '.join(sent)}")
            if self.status == TaskStatus.PAST:
                raise ValueError("only an exam can be past")
            if self.status is None:
                self.status = TaskStatus.TODO
        return self


class TaskUpdate(SQLModel):
    """PATCH body: every field is optional; only the fields that were sent change.

    Sending null clears an optional field. Whether the fields fit the task's
    type is checked after merging with the stored task (see app/main.py),
    since the type may come from the stored task.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str | None = Field(default=None, min_length=1, max_length=200)
    course_id: int | None = None
    type: TaskType | None = None
    due_at: LocalDatetime | None = None
    estimated_hours: float | None = Field(default=None, gt=0, le=1000)
    status: TaskStatus | None = None
    link: str | None = Field(default=None, min_length=1, max_length=2000)
    location: str | None = Field(default=None, min_length=1, max_length=200)
    notes: str | None = Field(default=None, max_length=2000)
    custom_type: str | None = Field(default=None, min_length=1, max_length=40)


def exam_status(due_at: datetime, now: datetime) -> TaskStatus:
    """An exam is past once its date and time have passed.

    Past, not done: the date passing does not mean the exam was taken.
    """
    return TaskStatus.PAST if due_at <= now else TaskStatus.TODO


class TaskPublic(TaskBase):
    id: int
    course: CoursePublic  # the course's name too, so a client needs no second request
    studied_minutes: int = 0  # stopped study sessions, see app/study.py

    @model_validator(mode="after")
    def set_exam_status(self):
        if self.type == TaskType.EXAM:
            self.status = exam_status(self.due_at, datetime.now())
        return self


class CourseTasks(SQLModel):
    """One course and its tasks, for the by-course view."""

    course: CoursePublic
    tasks: list[TaskPublic]


class StudySession(SQLModel, table=True):
    """Study time on one task: running while `minutes` is empty."""

    # The database itself allows one running timer per user, so two tabs that
    # start at the same moment cannot both succeed.
    __table_args__ = (
        Index(
            "one_running_timer",
            "user_id",
            unique=True,
            sqlite_where=text("minutes IS NULL"),
            postgresql_where=text("minutes IS NULL"),
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    task_id: int = Field(foreign_key="task.id", index=True)
    started_at: NaiveDatetime  # local time, like due_at
    minutes: int | None = None


class TaskView(SQLModel, table=True):
    """How a user last looked at their tasks, see app/remembering.py. Plain text and
    not enums, like User.language, so an unknown value can still be read."""

    user_id: int = Field(foreign_key="user.id", primary_key=True)
    view: str
    course_ids: list = Field(sa_column=Column(JSON, nullable=False))
    types: list = Field(sa_column=Column(JSON, nullable=False))


# ---- Study plan (EX3); request and response models are in app/planning.py ----


class StudyConstraints(SQLModel, table=True):
    """A user's limits for the study plan: free hours per weekday, blocked dates."""

    user_id: int = Field(foreign_key="user.id", primary_key=True)
    sunday: float = 0
    monday: float = 0
    tuesday: float = 0
    wednesday: float = 0
    thursday: float = 0
    friday: float = 0
    saturday: float = 0
    # ISO dates ("2026-12-24") with no study time at all.
    blocked_dates: list[str] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )
    note: str = ""  # a preference for the model; it cannot change the limits


class StudyPlan(SQLModel, table=True):
    """A user's latest plan: exactly what was sent to the AI service, and its
    checked answer. Keeping the request shows later whether the plan is outdated."""

    user_id: int = Field(foreign_key="user.id", primary_key=True)
    created_at: NaiveDatetime
    request: dict = Field(sa_column=Column(JSON, nullable=False))
    answer: dict = Field(sa_column=Column(JSON, nullable=False))
