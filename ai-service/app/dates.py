"""Dates as people write them, resolved by code.

The model says what the text says ("Sunday next week", "10.1"); it is never asked
to work out which date that is, because models get this wrong. resolve() computes
the date from the day the text was written, and reports what it had to assume.
"""

import re
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas import WEEKDAYS, ReviewFlag

Weekday = Literal[
    "sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"
]

# A date without a year is the first one from this many days before the text on:
# a lecture in January may mention an exercise from December.
LOOK_BACK_DAYS = 60

# Whether a text states a date or an hour, in any of the common ways. Used only to
# notice that an answer left one out, never to read it: which date belongs to which
# task is for the model to say and for the user to confirm.
MONTHS = (
    r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|june?|july?|aug(?:ust)?"
    r"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
    r"|may(?!\s+(?!at\b|by\b|before\b)[a-z])"  # not "exercise 4 may take long"
    r"|ב?(?:ינואר|פברואר|מרץ|אפריל|מאי|יוני|יולי|אוגוסט|ספטמבר|אוקטובר|נובמבר|דצמבר)"
)
STATED_DATE = re.compile(
    r"(?<!\d)(?<!\d[.:/-])(?:0?[1-9]|[12]\d|3[01])([./-])(?:0?[1-9]|1[0-2])"
    r"(?:\1(?:\d{4}|\d{2}))?(?![\d:/-]|\.\d)"
    r"|\b\d{4}-\d{2}-\d{2}\b"
    rf"|\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:{MONTHS})\b"
    rf"|\b(?:{MONTHS})\s+\d{{1,2}}(?:st|nd|rd|th)?\b"
    r"|\b(?:sun|mon|tues|wednes|thurs|fri|satur)day\b|\btomorrow\b"
    r"|יום (?:ראשון|שני|שלישי|רביעי|חמישי|שישי|שבת|[א-ו]['׳])|\bמחר(?:תיים)?\b",
    re.IGNORECASE,
)
STATED_TIME = re.compile(
    r"\b(?:[01]?\d|2[0-3]):[0-5]\d\b|\b\d{1,2}\s?[ap]\.?m\b"
    # Hours in words, as people say them: "eight in the evening", "שמונה בערב".
    r"|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
    r"(?: o'clock| in the (?:morning|afternoon|evening)| at night)\b"
    r"|(?:אחת|שתיים|שתים|שלוש|ארבע|חמש|שש|שבע|שמונה|תשע|עשר|עשרה)(?: וחצי| ורבע)?"
    r" (?:בבוקר|בצהריים|אחר הצהריים|אחרי הצהריים|בערב|בלילה)\b"
    r"|\bat (?:noon|midnight)\b|\bבשעה\b|\bב?(?:חצות|צהריים)\b",
    re.IGNORECASE,
)


class DateRef(BaseModel):
    """A date exactly as the text gives it. Do not calculate anything."""

    kind: Literal["calendar", "weekday", "in_days"] = Field(
        description="calendar: a day and month such as 10.1. weekday: a day name "
        "such as 'on Sunday'. in_days: a distance such as tomorrow (1) or in two "
        "weeks (14)."
    )
    day: int | None = Field(default=None, ge=1, le=31, description="For calendar")
    month: int | None = Field(default=None, ge=1, le=12, description="For calendar")
    year: int | None = Field(
        default=None, ge=2000, le=2100, description="Only if the text states it"
    )
    weekday: Weekday | None = Field(default=None, description="For weekday")
    next_week: bool = Field(
        default=False, description="For weekday: the text says next week"
    )
    days: int | None = Field(default=None, ge=0, le=365, description="For in_days")

    @model_validator(mode="after")
    def check_kind(self):
        needed = {
            "calendar": ("day", "month"),
            "weekday": ("weekday",),
            "in_days": ("days",),
        }
        missing = [name for name in needed[self.kind] if getattr(self, name) is None]
        if missing:
            raise ValueError(f"a {self.kind} date needs: {', '.join(missing)}")
        return self


def resolve(ref: DateRef, written_on: date) -> tuple[date, list[ReviewFlag]]:
    """The date, and what the user should check. ValueError if there is no such day."""
    if ref.kind == "in_days":
        return written_on + timedelta(days=ref.days), [ReviewFlag.RELATIVE_DATE]
    if ref.kind == "weekday":
        target = WEEKDAYS.index(ref.weekday)
        if ref.next_week:  # weeks start on Sunday
            since_sunday = (written_on.weekday() + 1) % 7
            next_sunday = written_on + timedelta(days=7 - since_sunday)
            found = next_sunday + timedelta(days=(target + 1) % 7)
        else:  # the first such day after the text was written, never the same day
            ahead = (target - written_on.weekday() - 1) % 7 + 1
            found = written_on + timedelta(days=ahead)
        return found, [ReviewFlag.RELATIVE_DATE]
    if ref.year is not None:
        return date(ref.year, ref.month, ref.day), []
    earliest = written_on - timedelta(days=LOOK_BACK_DAYS)
    # Up to 8 years for 29 February.
    for year in range(earliest.year, earliest.year + 9):
        try:
            found = date(year, ref.month, ref.day)
        except ValueError:
            continue
        if found >= earliest:
            return found, [ReviewFlag.ASSUMED_YEAR]
    raise ValueError(f"there is no day {ref.day}.{ref.month}")
