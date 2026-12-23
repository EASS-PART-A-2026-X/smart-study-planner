"""The calendar export: choosing by type, and downloading what the backend made."""

from datetime import datetime, timedelta

import httpx
import pytest

from tests.test_app import (
    AUTOMATA,
    TOKEN,
    backend,  # noqa: F401 (a fixture)
    logged_in,
    task,
)

EXAM = task(1, "Final", type="exam")
QUIZ = task(2, "Quiz", type="online_quiz")
HOMEWORK = task(3, "Exercise 3")
ICS = (
    b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nSUMMARY:Final\r\n"
    b"DESCRIPTION:not a new one: BEGIN:VEVENT\r\nEND:VEVENT\r\n"
    b"BEGIN:VEVENT\r\nSUMMARY:Quiz\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
)


def makes(backend, answer=None):  # noqa: F811
    return backend.get("/calendar.ics").mock(
        side_effect=[answer] * 5 if answer else None,
        return_value=httpx.Response(200, content=ICS),
    )


def opened(backend, *tasks, view=None):  # noqa: F811
    at = logged_in(
        backend, [AUTOMATA], tasks, [{"course": AUTOMATA, "tasks": list(tasks)}]
    )
    if view:
        at.button_group(key="view").set_value(view).run()
    at.button(key="cal-open").click().run()
    assert not at.exception
    return at


def ticks(at) -> dict[str, bool]:
    return {box.label: box.value for box in at.checkbox}


def download(at):
    [button] = at.get("download_button")
    return button.proto


def asked(route) -> list[str]:
    return route.calls.last.request.url.params.get_list("types")


@pytest.mark.parametrize("view", [None, "course"])
def test_what_is_ahead_can_be_downloaded(backend, view):  # noqa: F811
    made = makes(backend)
    at = opened(backend, EXAM, QUIZ, HOMEWORK, view=view)

    assert ticks(at) == {"Exams": True, "Online quizzes": True, "Homework": False}
    assert asked(made) == ["exam", "online_quiz"]
    assert made.calls.last.request.headers["Authorization"] == f"Bearer {TOKEN}"
    # The number of events in the file itself, not a guess.
    assert download(at).label == "Download 2 events"
    assert not download(at).disabled
    assert "one-time copy" in " ".join(m.value for m in at.markdown)


def test_homework_is_added_when_ticked(backend):  # noqa: F811
    made = makes(backend)
    at = opened(backend, EXAM, HOMEWORK)

    at.checkbox(key="cal-homework").check().run()

    assert asked(made) == ["exam", "homework"]


def test_homework_alone_starts_ticked(backend):  # noqa: F811
    makes(backend)
    assert ticks(opened(backend, HOMEWORK)) == {"Homework": True}


def test_with_nothing_ticked_nothing_is_asked_for(backend):  # noqa: F811
    """No types would mean the backend's default types."""
    made = makes(backend)
    at = opened(backend, EXAM)
    before = made.call_count

    at.checkbox(key="cal-exam").uncheck().run()

    assert made.call_count == before
    assert (download(at).label, download(at).disabled) == ("Nothing is ticked", True)


@pytest.mark.parametrize(
    "tasks",
    [
        pytest.param([], id="no-tasks"),
        pytest.param([task(1, "Done", status="done")], id="done"),
        pytest.param([task(1, "Past", type="exam", status="past", days=-1)], id="past"),
        pytest.param([task(1, "Overdue", days=-1)], id="overdue"),
    ],
)
def test_with_nothing_ahead_it_is_not_offered(backend, tasks):  # noqa: F811
    at = logged_in(backend, [AUTOMATA], tasks)

    assert "cal-open" not in [b.key for b in at.button]


def test_a_time_that_passed_today_is_not_ahead(backend):  # noqa: F811
    from calendar_view import upcoming

    now = datetime.now()
    minute = timedelta(minutes=1)
    due = [now - minute, now + minute]
    tasks = [EXAM | {"due_at": moment.isoformat()} for moment in due]

    assert upcoming(tasks[:1]) == []
    assert upcoming(tasks[1:]) == ["exam"]


@pytest.mark.parametrize(
    ("answer", "words"),
    [
        pytest.param(
            httpx.Response(404, json={"detail": "There is nothing upcoming"}),
            "There is nothing upcoming to export.",
            id="nothing-left",
        ),
        pytest.param(httpx.ConnectError("no"), "Cannot reach the backend", id="down"),
    ],
)
def test_a_failure_leaves_nothing_to_download(backend, answer, words):  # noqa: F811
    makes(backend, answer)
    at = opened(backend, EXAM)

    assert words in at.error[0].value
    assert download(at).disabled


def test_an_ended_session_goes_to_the_landing_screen(backend):  # noqa: F811
    makes(backend, httpx.Response(401, json={"detail": "Not logged in"}))
    at = opened(backend, EXAM)

    assert "token" not in at.session_state


def test_the_window_in_hebrew(backend):  # noqa: F811
    makes(backend)
    at = logged_in(backend, [AUTOMATA], [EXAM, HOMEWORK])
    at.session_state["lang"] = "he"
    at.button(key="cal-open").click().run()

    assert ticks(at) == {"מבחנים": True, "עבודות בית": False}
    assert download(at).label == "הורדת 2 אירועים"
    assert "עותק חד-פעמי" in " ".join(m.value for m in at.markdown)
