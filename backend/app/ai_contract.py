"""The backend's own copy of the AI service's contract.

The services share no code, so the backend states what it sends and what it is
willing to accept. tests/test_contract.py checks this copy against the schema the
AI service publishes. Class names match the AI service's, so the schemas can be
compared by name.
"""

import math
import unicodedata
from datetime import date, timedelta
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, NaiveDatetime

from app.models import TaskType

DayHours = Annotated[float, Field(ge=0, le=16, multiple_of=0.5)]

DETAIL_DAYS = 7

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


# ---- What the backend sends ----


class WeeklyHours(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sunday: DayHours = 0
    monday: DayHours = 0
    tuesday: DayHours = 0
    wednesday: DayHours = 0
    thursday: DayHours = 0
    friday: DayHours = 0
    saturday: DayHours = 0

    def on(self, day: date) -> float:
        return getattr(self, WEEKDAYS[day.weekday()])


class Constraints(BaseModel):
    weekly_hours: WeeklyHours
    blocked_dates: list[date] = Field(default_factory=list, max_length=366)


class PlanTask(BaseModel):
    id: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=200)
    course: str = Field(min_length=1, max_length=100)
    type: TaskType
    due_at: NaiveDatetime
    estimated_hours: float | None = Field(default=None, gt=0, le=1000)
    studied_hours: float = Field(default=0, ge=0)


class PlanRequest(BaseModel):
    start_date: date
    constraints: Constraints
    tasks: list[PlanTask] = Field(max_length=500)
    note: str = Field(default="", max_length=500)
    studied_today_hours: float = Field(default=0, ge=0)

    def free_on(self, day: date) -> float:
        """The user's free hours that day; today, only what is left after the
        time already studied, in whole half hours."""
        if day in self.constraints.blocked_dates:
            return 0
        free = self.constraints.weekly_hours.on(day)
        if day == self.start_date:
            left = max(0, free - self.studied_today_hours)
            free = math.floor(round(left * 2, 9)) / 2
        return free


# ---- What the backend accepts back ----


class Block(BaseModel):
    task_id: int
    hours: float


class DayPlan(BaseModel):
    date: date
    free_hours: float
    planned_hours: float
    blocks: list[Block]


class FallbackReason(StrEnum):
    BUDGET_EXCEEDED = "budget_exceeded"
    INVALID_OUTPUT = "invalid_output"
    LIMIT_REACHED = "limit_reached"
    NOT_CONFIGURED = "not_configured"
    PROVIDER_ERROR = "provider_error"
    TIMEOUT = "timeout"


class Assessment(StrEnum):
    ON_TRACK = "on_track"
    SHORTFALL = "shortfall"
    NO_ESTIMATE = "no_estimate"
    OVERDUE = "overdue"
    LATER = "later"


class TaskAssessment(BaseModel):
    task_id: int
    assessment: Assessment
    needed_hours: float | None
    free_hours_before_due: float | None
    slack_hours: float | None
    planned_hours: float
    planned_hours_this_week: float
    missing_hours: float


class PlanResponse(BaseModel):
    start_date: date
    horizon_end: date
    source: Literal["baseline", "model"]
    fallback_reason: FallbackReason | None = None
    all_fit: bool
    days: list[DayPlan]
    tasks: list[TaskAssessment]


def answer_problems(sent: PlanRequest, answer: PlanResponse) -> list[str]:
    """What is wrong with a well-formed answer, checked against what was sent.

    The AI service enforces these rules itself; the backend checks again before
    saving, because only the backend writes data.
    """
    problems = []
    tasks = {task.id: task for task in sent.tasks}

    if answer.start_date != sent.start_date:
        problems.append("the plan starts on another day")
    dates = [day.date for day in answer.days]
    expected = [sent.start_date + timedelta(days=i) for i in range(DETAIL_DAYS)]
    if dates != expected:
        problems.append("the days are not the seven days from the start date")
    for day in answer.days:
        free = sent.free_on(day.date)
        planned = sum(block.hours for block in day.blocks)
        if day.free_hours != free:
            problems.append(f"{day.date}: free hours differ from the user's")
        if planned != day.planned_hours or planned > free:
            problems.append(f"{day.date}: more hours planned than are free")
        for block in day.blocks:
            task = tasks.get(block.task_id)
            if task is None:
                problems.append(f"{day.date}: a block for a task that was not sent")
            elif day.date >= task.due_at.date():
                problems.append(f"{day.date}: task {task.id} is planned too late")
            if block.hours <= 0:
                problems.append(f"{day.date}: a block without hours")
    assessed = [item.task_id for item in answer.tasks]
    if sorted(assessed) != sorted(tasks):
        problems.append("not every task sent is assessed exactly once")
    return problems


# ---- POST /extract: tasks and exams from text ----


class KnownCourse(BaseModel):
    id: int = Field(ge=1)
    name: str = Field(min_length=1, max_length=100)


class KnownTask(BaseModel):
    id: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=200)
    course: str = Field(min_length=1, max_length=100)
    type: TaskType
    due_at: NaiveDatetime


class ExtractRequest(BaseModel):
    text: str = Field(min_length=1, max_length=200_000)
    written_on: date
    courses: list[KnownCourse] = Field(max_length=200)
    tasks: list[KnownTask] = Field(max_length=200)


class ReviewFlag(StrEnum):
    RELATIVE_DATE = "relative_date"
    ASSUMED_YEAR = "assumed_year"
    CHECK_DATE = "check_date"
    CHECK_TIME = "check_time"
    CHECK_HOURS = "check_hours"


class FoundItem(BaseModel):
    quote: str
    title: str
    type: TaskType
    course_id: int | None
    task_id: int | None
    date: Annotated[date | None, Field()]
    time: str | None
    location: str | None
    flags: list[ReviewFlag]


class ExtractResponse(BaseModel):
    items: list[FoundItem]
    failure_reason: FallbackReason | None = None
    partly_read: bool = False


SAME = str.maketrans(
    {"“": '"', "”": '"', "״": '"', "’": "'", "‘": "'", "׳": "'"}
    | dict.fromkeys("–—־", "-")
)


def plain(text: str) -> str:
    """Text for comparing: one kind of quote, dash and space, no vowel points or
    direction marks, no upper case. The AI service compares the same way."""
    text = unicodedata.normalize("NFKC", text).translate(SAME)
    kept = (c for c in text if unicodedata.category(c) not in ("Mn", "Cf"))
    return " ".join("".join(kept).split()).casefold()


def extract_problems(sent: ExtractRequest, answer: ExtractResponse) -> list[str]:
    """What is wrong with a well-formed answer: anything the text or the user's
    data does not support."""
    text = plain(sent.text)
    courses = {None, *(course.id for course in sent.courses)}
    tasks = {None, *(task.id for task in sent.tasks)}
    problems = []
    for item in answer.items:
        if not plain(item.quote) or plain(item.quote) not in text:
            problems.append("a quote that is not in the text")
        if item.course_id not in courses or item.task_id not in tasks:
            problems.append("a course or task that was not sent")
        if item.location and plain(item.location) not in text:
            problems.append("a location that is not in the text")
    return problems


# ---- POST /suggest-change: the free study time in the user's own words ----


class ChangeRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    today: date
    constraints: Constraints


class SuggestedChange(BaseModel):
    quote: str
    kind: Literal["block", "unblock", "weekly_hours"]
    dates: list[date]
    weekday: str | None
    hours: float | None
    flags: list[ReviewFlag]


class ChangeResponse(BaseModel):
    changes: list[SuggestedChange]
    not_covered: bool
    failure_reason: FallbackReason | None = None


def change_problems(sent: ChangeRequest, answer: ChangeResponse) -> list[str]:
    """What is wrong with a well-formed answer. Whether the hours themselves are
    allowed is checked when they are applied, by the same model as the form."""
    text = plain(sent.text)
    problems = []
    for change in answer.changes:
        if not plain(change.quote) or plain(change.quote) not in text:
            problems.append("a quote that is not in the text")
        if change.kind == "weekly_hours":
            if change.weekday not in WEEKDAYS or change.hours is None:
                problems.append("a change of hours without a weekday or hours")
        elif not change.dates or min(change.dates) < sent.today:
            problems.append("a change without dates, or in the past")
    return problems
