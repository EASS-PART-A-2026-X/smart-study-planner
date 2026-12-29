"""The AI service's contract: what the backend sends to POST /plan and gets back.

The service stores nothing. The backend owns the data and sends everything the
plan needs in each request.
"""

from datetime import date
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    NaiveDatetime,
    field_validator,
)

# Free hours in one day, in steps of half an hour (the plan's smallest block).
DayHours = Annotated[float, Field(ge=0, le=16, multiple_of=0.5)]

DETAIL_DAYS = 7  # the plan shows the first week day by day

# In date.weekday() order: Monday is 0, Sunday is 6.
WEEKDAYS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class TaskType(StrEnum):
    """The backend's task types (its own copy: the services share no code)."""

    EXAM = "exam"
    SUBMISSION = "submission"
    ONLINE_QUIZ = "online_quiz"
    HOMEWORK = "homework"
    PROJECT = "project"
    OTHER = "other"  # chosen by a user, never by the model: see FoundType


class WeeklyHours(Request):
    """How many hours the user can study on each day of the week."""

    sunday: DayHours = 0
    monday: DayHours = 0
    tuesday: DayHours = 0
    wednesday: DayHours = 0
    thursday: DayHours = 0
    friday: DayHours = 0
    saturday: DayHours = 0

    def on(self, day: date) -> float:
        return getattr(self, WEEKDAYS[day.weekday()])


class Constraints(Request):
    """Hard limits from the user. The plan never goes beyond them."""

    weekly_hours: WeeklyHours
    blocked_dates: list[date] = Field(default_factory=list, max_length=366)


class PlanTask(Request):
    """One unfinished task. An exam's estimated hours are preparation time."""

    id: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=200)
    course: str = Field(min_length=1, max_length=100)
    type: TaskType
    # The user's local time, like the backend stores it. Only the date is used:
    # the due day is never planned, even for a task due at 23:59.
    due_at: NaiveDatetime
    estimated_hours: float | None = Field(default=None, gt=0, le=1000)
    # Already studied: only the rest of the estimate is planned.
    studied_hours: float = Field(default=0, ge=0)


class PlanRequest(Request):
    start_date: date  # the plan's first day
    constraints: Constraints
    tasks: list[PlanTask] = Field(max_length=500)
    # Guides the model's arrangement of the week. It cannot change the constraints.
    note: str = Field(default="", max_length=500)
    # Studied on the first day before this plan, on any task: it uses up that
    # day's free hours, so the same hours are not planned twice.
    studied_today_hours: float = Field(default=0, ge=0)

    @field_validator("tasks")
    @classmethod
    def ids_are_unique(cls, tasks: list[PlanTask]) -> list[PlanTask]:
        ids = [task.id for task in tasks]
        if len(ids) != len(set(ids)):
            raise ValueError("task ids must be unique")
        return tasks


class Block(BaseModel):
    """Hours allocated to one task on one day; not a study session.

    A block has no start time, and no minimum length or break rules are checked,
    so it may be as short as half an hour.
    """

    task_id: int
    hours: float


class ProposedBlock(BaseModel):
    """Hours for one task on one day."""

    task_id: int = Field(description="A task_id from week_overview")
    hours: float = Field(gt=0, le=16, multiple_of=0.5, description="In half hours")


class ProposedDay(BaseModel):
    """One day of the week and the hours planned on it."""

    date: Annotated[date, Field(description="A date from week_overview")]
    blocks: list[ProposedBlock]


class ProposedWeek(BaseModel):
    """How to arrange the week's study hours."""

    # The docstrings above are sent to the model. There is no free-text field on
    # purpose, so the model cannot invent chapters or topics.
    days: list[ProposedDay] = Field(max_length=DETAIL_DAYS)


class DayPlan(BaseModel):
    date: date
    free_hours: float
    planned_hours: float  # never more than free_hours
    blocks: list[Block]


class FallbackReason(StrEnum):
    """Why there is no usable answer from a model. NOT_CONFIGURED: no model ran."""

    BUDGET_EXCEEDED = "budget_exceeded"
    INVALID_OUTPUT = "invalid_output"  # still breaking the rules after the retries
    LIMIT_REACHED = "limit_reached"  # the provider refuses until its limit resets
    NOT_CONFIGURED = "not_configured"  # no model or key: trying again cannot help
    PROVIDER_ERROR = "provider_error"
    TIMEOUT = "timeout"


class Assessment(StrEnum):
    ON_TRACK = "on_track"  # every needed hour is planned before the due date
    SHORTFALL = "shortfall"  # not enough free hours: see missing_hours
    NO_ESTIMATE = "no_estimate"  # without an estimate there is nothing to plan
    OVERDUE = "overdue"  # the due date is before the plan's first day
    LATER = "later"  # due after the horizon; planned in a later week


class TaskAssessment(BaseModel):
    task_id: int
    assessment: Assessment
    # The estimate minus the hours studied, rounded up to half hours (0 when it is
    # used up); None when there is no estimate.
    needed_hours: float | None
    # Free hours from the start up to the day before the due date, ignoring the
    # other tasks; slack is free_hours_before_due minus needed_hours.
    free_hours_before_due: float | None
    slack_hours: float | None
    planned_hours: float  # in the whole horizon
    planned_hours_this_week: float  # in the detailed days
    missing_hours: float  # needed hours that could not be planned in time


class PlanResponse(BaseModel):
    start_date: date
    horizon_end: date  # the last day the plan looked at
    source: Literal["baseline", "model"]
    fallback_reason: FallbackReason | None = None
    # True only if every task sent is on_track. A task the plan could not check
    # (no estimate, overdue, later) makes it False: see `tasks` for the reason.
    all_fit: bool
    days: list[DayPlan]  # the detailed days, from start_date
    tasks: list[TaskAssessment]  # by priority: least slack first


# ---- POST /extract: tasks and exams from text ----

MAX_ITEMS = 50


class KnownCourse(Request):
    id: int = Field(ge=1)
    name: str = Field(min_length=1, max_length=100)


class KnownTask(Request):
    """A task the user already has: the text may move its date."""

    id: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=200)
    course: str = Field(min_length=1, max_length=100)
    type: TaskType
    due_at: NaiveDatetime


class ExtractRequest(Request):
    # Up to about three hours of a lecture transcript.
    text: str = Field(min_length=1, max_length=200_000)
    # The day the text was written or the lecture took place: "next Sunday" is
    # counted from it.
    written_on: date
    courses: list[KnownCourse] = Field(default_factory=list, max_length=200)
    tasks: list[KnownTask] = Field(default_factory=list, max_length=200)


class ReviewFlag(StrEnum):
    """What the user should check in an item, because code had to assume it."""

    RELATIVE_DATE = "relative_date"  # computed from "on Sunday" or "in two weeks"
    ASSUMED_YEAR = "assumed_year"  # the text gives a day and month only
    CHECK_DATE = "check_date"  # the day's number is not in the quote
    CHECK_TIME = "check_time"  # the hour's number is not in the quote
    CHECK_HOURS = "check_hours"  # the number of hours is not in the quote


class FoundItem(BaseModel):
    """A suggestion. Whatever the text does not say is None."""

    quote: str  # copied from the text
    title: str
    type: TaskType
    course_id: int | None
    task_id: int | None  # set: move this existing task's date
    date: Annotated[date | None, Field()]
    time: str | None  # "HH:MM"
    location: str | None  # exams only
    flags: list[ReviewFlag]


class ExtractResponse(BaseModel):
    items: list[FoundItem]
    # Why there is no answer. There is no fallback here: without the model,
    # nothing can be read, and an empty list would look like "no tasks".
    failure_reason: FallbackReason | None = None
    # True when the text was long and only the parts that mention tasks or dates
    # were read.
    partly_read: bool = False


# ---- POST /suggest-change: the free study time in the user's own words ----


class ChangeRequest(Request):
    text: str = Field(min_length=1, max_length=500)
    today: date
    constraints: Constraints  # as they are now


class SuggestedChange(BaseModel):
    """block and unblock have dates; weekly_hours has a weekday and hours."""

    quote: str  # copied from the text
    kind: Literal["block", "unblock", "weekly_hours"]
    dates: list[date] = Field(default_factory=list)
    weekday: str | None = None
    hours: float | None = None
    flags: list[ReviewFlag] = Field(default_factory=list)


class ChangeResponse(BaseModel):
    changes: list[SuggestedChange]
    not_covered: bool = False  # the text asks for something this cannot do
    failure_reason: FallbackReason | None = None
