"""POST /constraints/suggest: a proposal, never a change."""

import json

import httpx
import pytest

from tests.test_plan import (  # noqa: F401 (fixtures)
    HOURS,
    LIMITS,
    fake_ai,
    no_backoff,
    refuse,
    today,
)

TEXT = "I'm sick on Wednesday, and from now on I have 4 hours on Mondays"
SICK = {
    "quote": "sick on Wednesday",
    "kind": "block",
    "dates": ["2026-11-04"],
    "weekday": None,
    "hours": None,
    "flags": ["relative_date"],
}
FREE = SICK | {"kind": "unblock", "dates": ["2026-11-03"]}
MONDAYS = {
    "quote": "4 hours on Mondays",
    "kind": "weekly_hours",
    "dates": [],
    "weekday": "monday",
    "hours": 4,
    "flags": [],
}


def proposes(*changes, **fields):
    answer = {"changes": list(changes), "not_covered": False, "failure_reason": None}
    return lambda request: httpx.Response(200, json=answer | fields)


@pytest.fixture
def user(client):
    assert client.put("/constraints", json=LIMITS).status_code == 200
    return client


def suggest(client, text=TEXT):
    return client.post("/constraints/suggest", json={"text": text})


def test_a_proposal_changes_nothing_until_it_is_saved(user, fake_ai):  # noqa: F811
    before = user.get("/constraints").json()
    calls = fake_ai(proposes(SICK, MONDAYS))

    response = suggest(user)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["changes"] == [SICK, MONDAYS]
    assert body["not_covered"] is False
    assert body["proposed"] == {
        "weekly_hours": before["weekly_hours"] | {"monday": 4},
        "blocked_dates": ["2026-11-03", "2026-11-04"],
        "note": "Keep Thursday light",  # not touched
    }
    assert user.get("/constraints").json() == before
    [sent] = calls
    assert sent.url.path == "/suggest-change"
    assert json.loads(sent.content) == {
        "text": TEXT,
        "today": "2026-11-01",
        "constraints": {
            "weekly_hours": HOURS | {"friday": 0, "saturday": 0},
            "blocked_dates": ["2026-11-03"],
        },
    }
    # The proposal is exactly what PUT /constraints takes.
    saved = user.put("/constraints", json=body["proposed"])
    assert saved.json() == body["proposed"] | {"saved": True}


def test_a_blocked_day_can_be_free_again(user, fake_ai):  # noqa: F811
    fake_ai(proposes(FREE))

    assert suggest(user).json()["proposed"]["blocked_dates"] == []


@pytest.mark.parametrize(
    "change",
    [
        SICK | {"dates": ["2026-11-03"]},  # blocked already
        FREE | {"dates": ["2026-11-05"]},  # was not blocked
        MONDAYS | {"hours": 2},  # the same hours
    ],
    ids=["block", "unblock", "hours"],
)
def test_a_change_without_effect_is_left_out(user, fake_ai, change):  # noqa: F811
    fake_ai(proposes(change, not_covered=True))

    body = suggest(user).json()

    assert body["changes"] == []
    assert body["not_covered"] is True


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(SICK | {"quote": "on holiday"}, id="invented-quote"),
        pytest.param(SICK | {"dates": []}, id="no-dates"),
        pytest.param(SICK | {"dates": ["2026-10-31"]}, id="in-the-past"),
        pytest.param(MONDAYS | {"weekday": "funday"}, id="unknown-weekday"),
        pytest.param(MONDAYS | {"hours": None}, id="no-hours"),
        pytest.param(MONDAYS | {"hours": 17}, id="over-16-hours"),
        pytest.param(MONDAYS | {"hours": 2.2}, id="not-half-hours"),
        pytest.param(SICK | {"kind": "party"}, id="unknown-kind"),
    ],
)
def test_a_bad_answer_is_502(user, fake_ai, change):  # noqa: F811
    fake_ai(proposes(change))

    response = suggest(user)

    assert response.status_code == 502
    assert response.json() == {"detail": "AI service returned invalid output"}


def test_failures_are_errors_not_empty_proposals(user, fake_ai):  # noqa: F811
    before = user.get("/constraints").json()
    for handler, status, detail in [
        (refuse, 503, "AI service unavailable"),
        (proposes(failure_reason="timeout"), 503, "AI service unavailable"),
        (proposes(failure_reason="not_configured"), 503, "AI is not set up"),
        (proposes(failure_reason="limit_reached"), 503, "AI usage limit reached"),
        (
            proposes(failure_reason="invalid_output"),
            502,
            "AI service returned invalid output",
        ),
    ]:
        fake_ai(handler)
        response = suggest(user)
        assert (response.status_code, response.json()) == (status, {"detail": detail})
    assert user.get("/constraints").json() == before


def test_it_needs_a_login_saved_hours_and_a_text(client, anon, fake_ai):  # noqa: F811
    calls = fake_ai(proposes(SICK))

    assert suggest(anon).status_code == 401
    assert suggest(client).status_code == 409
    assert suggest(client, " ").status_code == 422
    assert suggest(client, "x" * 501).status_code == 422
    assert calls == []
