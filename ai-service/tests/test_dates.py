from datetime import date

import pytest
from pydantic import ValidationError

from app.dates import DateRef, resolve
from app.schemas import ReviewFlag

WEDNESDAY = date(2026, 12, 23)


def found(written_on: date = WEDNESDAY, **ref) -> tuple[str, list[str]]:
    day, flags = resolve(DateRef(**ref), written_on)
    return day.isoformat(), [flag.value for flag in flags]


@pytest.mark.parametrize(
    ("written_on", "weekday", "next_week", "expected"),
    [
        (WEDNESDAY, "sunday", False, "2026-12-27"),
        (WEDNESDAY, "thursday", False, "2026-12-24"),
        (WEDNESDAY, "tuesday", False, "2026-12-29"),
        (WEDNESDAY, "wednesday", False, "2026-12-30"),  # never the same day
        (WEDNESDAY, "sunday", True, "2026-12-27"),
        (WEDNESDAY, "thursday", True, "2026-12-31"),
        (WEDNESDAY, "saturday", True, "2027-01-02"),
        # Said on Sunday: the week that starts today is this week.
        (date(2026, 12, 27), "sunday", False, "2027-01-03"),
        (date(2026, 12, 27), "sunday", True, "2027-01-03"),
        (date(2026, 12, 27), "monday", True, "2027-01-04"),
        # Said on Saturday: next week starts tomorrow.
        (date(2026, 12, 26), "sunday", True, "2026-12-27"),
        (date(2026, 12, 26), "saturday", True, "2027-01-02"),
    ],
)
def test_weekdays_are_counted_from_the_day_of_the_text(
    written_on, weekday, next_week, expected
):
    assert found(written_on, kind="weekday", weekday=weekday, next_week=next_week) == (
        expected,
        ["relative_date"],
    )


@pytest.mark.parametrize(
    ("written_on", "day", "month", "expected"),
    [
        (WEDNESDAY, 30, 12, "2026-12-30"),
        (WEDNESDAY, 10, 1, "2027-01-10"),  # the coming January
        (WEDNESDAY, 1, 12, "2026-12-01"),  # three weeks ago, not next December
        (date(2027, 1, 5), 20, 12, "2026-12-20"),  # last month, in another year
        (date(2027, 1, 5), 29, 2, "2028-02-29"),  # the next leap year
    ],
)
def test_a_date_without_a_year_is_the_nearest_sensible_one(
    written_on, day, month, expected
):
    assert found(written_on, kind="calendar", day=day, month=month) == (
        expected,
        ["assumed_year"],
    )


def test_a_full_date_and_a_distance():
    assert found(kind="calendar", day=3, month=2, year=2027) == ("2027-02-03", [])
    assert found(kind="in_days", days=14) == ("2027-01-06", ["relative_date"])


@pytest.mark.parametrize(
    "ref", [{"day": 31, "month": 2}, {"day": 30, "month": 2, "year": 2027}]
)
def test_a_day_that_does_not_exist_is_an_error(ref):
    with pytest.raises(ValueError):
        resolve(DateRef(kind="calendar", **ref), WEDNESDAY)


@pytest.mark.parametrize(
    "ref", [{"kind": "calendar", "day": 3}, {"kind": "weekday"}, {"kind": "in_days"}]
)
def test_an_incomplete_date_is_rejected(ref):
    with pytest.raises(ValidationError):
        DateRef(**ref)


def test_flags_are_the_contracts():
    assert {flag.value for flag in ReviewFlag} == {
        "relative_date",
        "assumed_year",
        "check_date",
        "check_time",
        "check_hours",
    }
