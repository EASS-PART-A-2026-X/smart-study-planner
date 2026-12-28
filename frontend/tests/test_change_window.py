"""Changing the free study time in words: the exact changes, corrected, then saved."""

import json
from datetime import timedelta

import httpx
import pytest
from streamlit.testing.v1 import AppTest

import api
from tests.test_plan_page import (
    PLAN,
    SAVED,
    TODAY,
    TOKEN,
    UNSAVED,
    WEEKLY,
    backend,  # noqa: F401 (a fixture)
    my_plan,
    text,
)
from texts import day_label

TEXT = "I'm away for two days, and from now on I have 4 hours on Mondays"
DAYS = [(TODAY + timedelta(days=n)).isoformat() for n in range(10)]
AWAY = {
    "quote": "I'm away for two days",
    "kind": "block",
    "dates": DAYS[1:3],
    "weekday": None,
    "hours": None,
    "flags": ["relative_date"],
}
MONDAYS = {
    "quote": "4 hours on Mondays",
    "kind": "weekly_hours",
    "dates": [],
    "weekday": "monday",
    "hours": 4,
    "flags": [],
}
LIMITS = {key: SAVED[key] for key in ("weekly_hours", "blocked_dates", "note")}


def suggests(backend, *changes, not_covered=False):  # noqa: F811
    answer = {"changes": list(changes), "not_covered": not_covered, "proposed": LIMITS}
    return backend.post("/constraints/suggest").mock(
        return_value=httpx.Response(200, json=answer)
    )


def saves(backend):  # noqa: F811
    return backend.put("/constraints").mock(
        return_value=httpx.Response(200, json=SAVED)
    )


def read(backend, words=TEXT, **page) -> AppTest:  # noqa: F811
    """The window after the user's text was read."""
    at = my_plan(backend, **page)
    at.button(key="change-open").click().run()
    at.text_area(key="change-text").input(words)
    at.button(key="change-find").click().run()
    assert not at.exception
    return at


def ticks(at: AppTest) -> list[str]:
    return [box.label.strip("*") for box in at.checkbox]


def captions(at: AppTest) -> str:
    return "\n".join(c.value for c in at.caption)


def sent(route) -> dict:
    return json.loads(route.calls.last.request.content)


def test_it_is_offered_once_there_is_free_time_to_change(backend):  # noqa: F811
    at = my_plan(backend, constraints=UNSAVED, plan=None)
    assert "change-open" not in [b.key for b in at.button]

    at = my_plan(backend)
    assert at.button(key="change-open").proto.type == "tertiary"


def test_the_exact_changes_are_shown_and_nothing_is_saved(backend):  # noqa: F811
    asked, saved = suggests(backend, AWAY, MONDAYS), saves(backend)
    build = backend.post("/plan")

    at = read(backend)

    first, last = (day_label(TODAY + timedelta(days=n)) for n in (1, 2))
    assert ticks(at) == [
        f"No study from {first} to {last}",
        "Every Monday: 4 hours instead of 2 hours",
    ]
    assert "I'm away for two days" in captions(at).replace("\\", "")
    assert "worth checking" in text(at)
    assert "stays as it is until you update it" in captions(at)
    assert at.button(key="change-save").label == "Save 2 changes"
    assert sent(asked) == {"text": TEXT}
    timeout = asked.calls.last.request.extensions["timeout"]
    assert timeout["read"] == api.PLAN_TIMEOUT.read
    assert not saved.called
    assert not build.called


def test_confirming_saves_the_free_time_and_leaves_the_plan(backend):  # noqa: F811
    suggests(backend, AWAY, MONDAYS)
    saved, build = saves(backend), backend.post("/plan")
    limits = SAVED | {"note": "Keep Thursday light", "blocked_dates": [DAYS[5]]}
    at = read(backend, constraints=limits)

    at.button(key="change-save").click().run()

    assert not at.exception
    assert sent(saved) == {
        "weekly_hours": WEEKLY | {"monday": 4},
        "blocked_dates": [DAYS[1], DAYS[2], DAYS[5]],
        "note": "Keep Thursday light",
    }
    assert saved.calls.last.request.headers["Authorization"] == f"Bearer {TOKEN}"
    assert "Your study plan has not changed yet." in at.success[0].value
    assert not build.called
    assert not at.checkbox  # the window is closed


def test_without_a_plan_nothing_is_said_about_one(backend):  # noqa: F811
    suggests(backend, MONDAYS)
    saves(backend)
    at = read(backend, plan=None)
    assert "study plan stays" not in captions(at)

    at.button(key="change-save").click().run()

    assert at.success[0].value == "Saved your free study time."


def test_an_unticked_change_is_left_out(backend):  # noqa: F811
    suggests(backend, AWAY, MONDAYS)
    saved = saves(backend)
    at = read(backend)

    at.checkbox[0].uncheck().run()
    assert at.button(key="change-save").label == "Save the change"
    at.button(key="change-save").click().run()

    assert sent(saved) == LIMITS | {"weekly_hours": WEEKLY | {"monday": 4}}


def test_with_nothing_ticked_there_is_nothing_to_save(backend):  # noqa: F811
    suggests(backend, MONDAYS)
    at = read(backend)

    at.checkbox[0].uncheck().run()

    save = at.button(key="change-save")
    assert (save.label, save.disabled) == ("Nothing is ticked", True)


def test_hours_can_be_corrected(backend):  # noqa: F811
    suggests(backend, MONDAYS | {"flags": ["check_hours"]})
    saved = saves(backend)
    at = read(backend)
    assert "Check the number of hours." in text(at)

    at.selectbox(key="change-1-0-weekday").select("tuesday").run()
    at.number_input(key="change-1-0-hours").set_value(1.5).run()

    assert ticks(at) == ["Every Tuesday: 1.5 hours instead of 0 hours"]
    assert "Check the number of hours." not in text(at)  # the user just did
    at.button(key="change-save").click().run()
    assert sent(saved)["weekly_hours"] == WEEKLY | {"tuesday": 1.5}


def test_dates_can_be_corrected(backend):  # noqa: F811
    suggests(backend, AWAY)
    saved = saves(backend)
    at = read(backend)

    at.date_input(key="change-1-0-change_last").set_value(
        TODAY + timedelta(days=4)
    ).run()
    assert day_label(TODAY + timedelta(days=4)) in ticks(at)[0]
    at.button(key="change-save").click().run()

    assert sent(saved)["blocked_dates"] == DAYS[1:5]


def test_impossible_dates_cannot_be_saved(backend):  # noqa: F811
    suggests(backend, AWAY)
    at = read(backend)

    at.date_input(key="change-1-0-change_first").set_value(
        TODAY + timedelta(days=5)
    ).run()

    assert "on or after the first" in at.warning[0].value
    assert at.button(key="change-save").disabled
    at.checkbox[0].uncheck().run()  # leaving it out is fine too
    assert at.button(key="change-save").label == "Nothing is ticked"


def test_a_correction_that_changes_nothing_is_not_saved(backend):  # noqa: F811
    suggests(backend, MONDAYS)
    at = read(backend)

    at.number_input(key="change-1-0-hours").set_value(2.0).run()

    save = at.button(key="change-save")
    assert (save.label, save.disabled) == ("Your free time is already like this", True)


def test_a_blocked_day_can_be_free_again(backend):  # noqa: F811
    suggests(backend, AWAY | {"kind": "unblock", "dates": [DAYS[1]]})
    saved = saves(backend)
    at = read(backend, constraints=SAVED | {"blocked_dates": DAYS[1:3]})

    assert ticks(at) == [
        f"Free to study again on {day_label(TODAY + timedelta(days=1))}"
    ]
    at.button(key="change-save").click().run()
    assert sent(saved)["blocked_dates"] == [DAYS[2]]


def test_dates_that_are_not_in_a_row_are_all_listed(backend):  # noqa: F811
    suggests(backend, AWAY | {"dates": [DAYS[1], DAYS[4]]})
    saved = saves(backend)
    at = read(backend)

    first, last = (day_label(TODAY + timedelta(days=n)) for n in (1, 4))
    assert ticks(at) == [f"No study on {first}, {last}"]  # not "from ... to ..."
    at.button(key="change-save").click().run()
    assert sent(saved)["blocked_dates"] == [DAYS[1], DAYS[4]]


def test_a_partly_understood_text_says_so(backend):  # noqa: F811
    suggests(backend, MONDAYS, not_covered=True)
    at = read(backend)

    assert "Only part of your text is below." in at.warning[0].value
    assert ticks(at)


@pytest.mark.parametrize(
    ("not_covered", "words"),
    [(True, "This cannot be done from a text."), (False, "No change was found.")],
)
def test_a_text_without_a_change_is_explained(
    backend,  # noqa: F811
    not_covered,
    words,
):
    suggests(backend, not_covered=not_covered)
    at = read(backend, words="Only one hour this Monday")

    assert at.info[0].value.startswith(words)
    assert at.text_area(key="change-text").value == "Only one hour this Monday"
    assert "change-save" not in [b.key for b in at.button]


@pytest.mark.parametrize(
    ("answer", "words", "technical"),
    [
        pytest.param(
            httpx.Response(503, json={"detail": "AI service unavailable"}),
            "Reading texts isn't working right now. The problem is not in your text,",
            "The AI service did not answer (503).",
            id="ai-down-503",
        ),
        pytest.param(
            httpx.Response(502, json={"detail": "AI service returned invalid output"}),
            "Couldn't understand this text reliably. Nothing was changed.",
            "The AI service's answer failed the backend's checks (502).",
            id="bad-answer-502",
        ),
        pytest.param(
            httpx.ReadTimeout("slow"),
            "Reading texts isn't working right now. The problem is not in your text,",
            "The server did not answer in time.",
            id="too-slow",
        ),
    ],
)
def test_a_failure_keeps_the_text(backend, answer, words, technical):  # noqa: F811
    backend.post("/constraints/suggest").mock(side_effect=[answer])
    saved = saves(backend)

    at = read(backend)

    assert at.error[0].value.startswith(words)
    assert technical in captions(at)
    assert at.text_area(key="change-text").value == TEXT
    assert not saved.called


def test_a_used_up_limit_promises_no_time_and_keeps_the_text(backend):  # noqa: F811
    backend.post("/constraints/suggest").mock(
        return_value=httpx.Response(503, json={"detail": "AI usage limit reached"})
    )
    saved = saves(backend)

    at = read(backend)

    assert not saved.called
    assert at.info[0].value.startswith("The AI usage limit has been reached for now.")
    assert "minute" not in at.info[0].value  # nobody knows when it ends
    assert not at.error
    assert "Technical details" not in [e.label for e in at.expander]
    assert at.text_area(key="change-text").value == TEXT


def test_without_a_model_the_text_is_kept_and_not_blamed(backend):  # noqa: F811
    backend.post("/constraints/suggest").mock(
        return_value=httpx.Response(503, json={"detail": "AI is not set up"})
    )
    saved = saves(backend)

    at = read(backend)

    assert at.info[0].value.startswith("This feature isn't available here yet.")
    assert not at.error
    assert "Technical details" not in [e.label for e in at.expander]
    assert at.text_area(key="change-text").value == TEXT
    assert not saved.called


def test_an_empty_text_is_not_sent(backend):  # noqa: F811
    asked = suggests(backend)
    at = read(backend, words="  ")

    assert at.warning[0].value == "Write what changed first."
    assert not asked.called


def test_rewording_goes_back_to_the_text(backend):  # noqa: F811
    suggests(backend, MONDAYS)
    at = read(backend)
    at.number_input(key="change-1-0-hours").set_value(7.0).run()

    at.button(key="change-reword").click().run()
    assert at.text_area(key="change-text").value == TEXT
    at.button(key="change-find").click().run()

    # A new answer starts clean, without the correction of the last one.
    assert ticks(at) == ["Every Monday: 4 hours instead of 2 hours"]


def test_free_time_changed_elsewhere_is_never_overwritten(backend):  # noqa: F811
    suggests(backend, MONDAYS)
    saved = saves(backend)
    at = read(backend)
    other = SAVED | {"weekly_hours": WEEKLY | {"monday": 3, "friday": 5}}
    backend.get("/constraints").mock(return_value=httpx.Response(200, json=other))

    at.button(key="change-save").click().run()

    assert not saved.called
    assert "changed elsewhere" in at.warning[0].value
    assert ticks(at) == ["Every Monday: 4 hours instead of 3 hours"]
    at.button(key="change-save").click().run()
    assert sent(saved)["weekly_hours"] == other["weekly_hours"] | {"monday": 4}


def test_a_failed_save_keeps_the_window(backend):  # noqa: F811
    suggests(backend, MONDAYS)
    backend.put("/constraints").mock(side_effect=httpx.ConnectError("refused"))
    at = read(backend)

    at.button(key="change-save").click().run()

    assert "Cannot reach the server" in at.error[0].value
    assert ticks(at)


def test_an_ended_session_goes_to_the_landing_screen(backend):  # noqa: F811
    backend.post("/constraints/suggest").mock(
        return_value=httpx.Response(401, json={"detail": "Not logged in"})
    )
    at = read(backend)

    assert "token" not in at.session_state
    assert "go-login" in [b.key for b in at.button]


def test_opening_again_starts_from_the_text(backend):  # noqa: F811
    """Tomorrow, "tomorrow" is another day: an old proposal must not come back."""
    suggests(backend, AWAY)
    at = read(backend)
    del at.session_state["dialog"]  # what closing the window does
    at.run()

    at.button(key="change-open").click().run()

    assert not at.checkbox
    assert at.text_area(key="change-text").value == TEXT


def test_the_window_in_hebrew(backend):  # noqa: F811
    suggests(backend, AWAY, MONDAYS | {"hours": 0.5}, not_covered=True)
    saves(backend)
    at = my_plan(backend, plan=PLAN)
    at.session_state["lang"] = "he"
    at.button(key="change-open").click().run()
    at.text_area(key="change-text").input("אין לי זמן יומיים")
    at.button(key="change-find").click().run()

    assert ticks(at)[0].startswith("בלי לימודים מיום ")
    assert ticks(at)[1] == "בכל יום שני: חצי שעה במקום שעתיים"
    assert "רק חלק מהטקסט" in at.warning[0].value
    assert at.button(key="change-save").label == "שמירת 2 שינויים"
    at.button(key="change-save").click().run()
    assert at.success[0].value.startswith("הזמן הפנוי נשמר.")
