"""POST /suggest-change with a scripted model."""

import logging

import pytest
from pydantic_ai import ModelHTTPError
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.models.test import TestModel

from app.changes import change_agent
from tests.test_agent import always, reply_with

TODAY = "2026-12-23"  # a Wednesday
TEXT = "אני חולה מחר ובמילואים מיום שני עד יום ראשון. מעכשיו יש לי 3 שעות בימי שלישי."
SICK = {
    "quote": "אני חולה מחר",
    "kind": "block",
    "first": {"kind": "in_days", "days": 1},
}
AWAY = {
    "quote": "מיום שני עד יום ראשון",
    "kind": "block",
    "first": {"kind": "weekday", "weekday": "monday"},
    "last": {"kind": "weekday", "weekday": "sunday"},
}
HOURS = {
    "quote": "מעכשיו יש לי 3 שעות בימי שלישי",
    "kind": "weekly_hours",
    "weekday": "tuesday",
    "hours": 3,
}


def calendar(day: int, month: int, **fields) -> dict:
    return {"kind": "calendar", "day": day, "month": month} | fields


def suggest(client, model, text: str = TEXT) -> dict:
    body = {
        "text": text,
        "today": TODAY,
        "constraints": {"weekly_hours": {"sunday": 2}, "blocked_dates": []},
    }
    with change_agent.override(model=model):
        response = client.post("/suggest-change", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def answer(*changes, not_covered: bool = False) -> dict:
    return {"changes": list(changes), "not_covered": not_covered}


def test_changes_come_back_with_computed_dates(client):
    result = suggest(client, always(answer(SICK, AWAY, HOURS)))

    assert result["failure_reason"] is None
    sick, away, hours = result["changes"]
    assert sick == {
        "quote": "אני חולה מחר",
        "kind": "block",
        "dates": ["2026-12-24"],
        "weekday": None,
        "hours": None,
        "flags": ["relative_date"],
    }
    # Monday 28.12 to the Sunday after it, not to the Sunday before.
    assert (away["dates"][0], away["dates"][-1]) == ("2026-12-28", "2027-01-03")
    assert len(away["dates"]) == 7
    assert away["flags"] == ["relative_date"]
    assert (hours["weekday"], hours["hours"], hours["flags"]) == ("tuesday", 3, [])


def test_a_calendar_range_crosses_the_year(client):
    trip = SICK | {"first": calendar(30, 12), "last": calendar(2, 1)}

    [change] = suggest(client, always(answer(trip)))["changes"]

    assert change["dates"] == ["2026-12-30", "2026-12-31", "2027-01-01", "2027-01-02"]
    assert change["flags"] == ["assumed_year"]


def test_hours_said_in_words_are_marked(client):
    text = "I can study two hours on Tuesdays, and 1.5 hours on Fridays"
    two = HOURS | {"quote": "two hours on Tuesdays", "hours": 2}
    friday = HOURS | {"quote": "1.5 hours on Fridays", "weekday": "friday"}

    first, second = suggest(client, always(answer(two, friday | {"hours": 1.5})), text)[
        "changes"
    ]

    assert first["flags"] == ["check_hours"]
    assert second["flags"] == []


def test_what_it_cannot_do_is_reported(client):
    result = suggest(client, always(answer(not_covered=True)))

    assert (result["changes"], result["not_covered"]) == ([], True)


@pytest.mark.parametrize(
    ("bad", "problem"),
    [
        (SICK | {"quote": "אני בחופשה"}, "the quote is not in the text"),
        (SICK | {"first": calendar(20, 12)}, "has already passed"),
        (
            SICK | {"first": calendar(30, 12), "last": calendar(28, 12)},
            "the last day is before the first",
        ),
        (
            SICK | {"first": calendar(1, 1), "last": calendar(1, 3)},
            "a range can be up to 56 days",
        ),
        (SICK | {"first": calendar(31, 2)}, "there is no day 31.2"),
        (SICK | {"first": None}, "block needs: first"),
        (HOURS | {"weekday": None}, "weekly_hours needs: weekday, hours"),
        (HOURS | {"hours": 2.2}, "multiple of 0.5"),
    ],
)
def test_a_bad_change_goes_back_to_the_model(client, bad, problem):
    seen = []

    def model(messages, info):
        seen.append(str(messages[-1]))
        return reply_with(answer(bad if len(seen) == 1 else SICK), info)

    result = suggest(client, FunctionModel(model))

    assert len(seen) == 2
    assert problem in seen[1]
    assert result["changes"][0]["dates"] == ["2026-12-24"]


def test_failures_are_reported_and_change_nothing(client):
    def fail(messages, info):
        raise ModelHTTPError(503, "some-model")

    for model, reason in [
        (FunctionModel(fail), "provider_error"),
        (TestModel(), "invalid_output"),  # the default model
        (always(answer(SICK | {"quote": "invented"})), "invalid_output"),
    ]:
        result = suggest(client, model)
        assert (result["changes"], result["failure_reason"]) == ([], reason)


def test_logs_hold_no_user_text(client, caplog):
    caplog.set_level(logging.DEBUG, logger="ai-service")

    suggest(client, always(answer(SICK)))

    assert "suggest-change from model" in caplog.text
    assert "חולה" not in caplog.text
