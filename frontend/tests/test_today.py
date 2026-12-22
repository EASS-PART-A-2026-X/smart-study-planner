"""The Today card, the optional timer, and study time added by hand."""

import re
from datetime import date, datetime, timedelta

import httpx
import pytest

from tests.test_app import (  # noqa: F401 (backend is a fixture)
    AUTOMATA,
    STATISTICS,
    backend,
    logged_in,
    sent_json,
    task,
)
from texts import study_time

EXERCISE = task(7, "Exercise 3", estimated_hours=4)
QUIZ = task(8, "Quiz 2", STATISTICS, estimated_hours=2)
SHAPE = {"title": "Exercise 3", "course": "Automata"}


def session(task_id=7, minutes=None, started=None, session_id=5) -> dict:
    started = started or datetime.now().replace(microsecond=0)
    return SHAPE | {
        "id": session_id,
        "task_id": task_id,
        "started_at": started.isoformat(),
        "minutes": minutes,
    }


def plan(*blocks, day=None, outdated=False) -> dict:
    """A plan whose only day (today) has (task id, hours) blocks."""
    items = [SHAPE | {"task_id": tid, "hours": h} for tid, h in blocks]
    day = day or date.today()
    return {"outdated": outdated, "days": [{"date": day.isoformat(), "blocks": items}]}


def studied(backend, running=None, **minutes) -> None:  # noqa: F811
    tasks = [
        SHAPE | {"task_id": int(tid[1:]), "minutes": m} for tid, m in minutes.items()
    ]
    backend.get("/study/today").mock(
        return_value=httpx.Response(
            200,
            json={
                "running": running,
                "minutes": sum(minutes.values()),
                "tasks": tasks,
            },
        )
    )


def with_plan(backend, body) -> None:  # noqa: F811
    backend.get("/plan").mock(return_value=httpx.Response(200, json=body))


def page(at) -> str:
    return "\n".join(e.proto.body for e in at.get("html"))


def rows(at) -> list[str]:
    return re.findall(r'class="today-title">([^<]*)<', page(at))


def keys(at) -> list[str]:
    return [b.key for b in at.button]


def test_today_shows_the_plans_blocks_and_the_time_studied(backend):  # noqa: F811
    with_plan(backend, plan((7, 2), (8, 1)))
    studied(backend, t7=80)
    at = logged_in(backend, [AUTOMATA, STATISTICS], [EXERCISE, QUIZ])

    assert not at.exception
    assert rows(at) == ["Exercise 3", "Quiz 2"]
    assert "studied 1 hour 20 minutes  ·  in today&#x27;s plan: 3 hours" in page(at)
    assert "2 hours in the plan" in page(at)
    assert {"timer-start-7", "timer-start-8"} <= set(keys(at))


def test_a_deleted_task_is_left_out_and_a_finished_one_has_no_timer(
    backend,  # noqa: F811
):
    with_plan(backend, plan((7, 2), (99, 1)))
    at = logged_in(backend, [AUTOMATA], [EXERCISE | {"status": "done"}])

    assert rows(at) == ["Exercise 3"]
    assert "plan: 2 hours" in page(at)
    assert "timer-start-7" not in keys(at)


def test_a_title_is_escaped(backend):  # noqa: F811
    with_plan(backend, plan((7, 2)))
    at = logged_in(backend, [AUTOMATA], [EXERCISE | {"title": "<b>x</b>"}])
    assert "&lt;b&gt;x&lt;/b&gt;" in page(at)


@pytest.mark.parametrize(
    ("body", "note", "button"),
    [
        (None, "Once you have a weekly plan", "Go to the weekly plan"),
        (plan((7, 2), outdated=True), "Something changed", "Update the plan"),
        (plan(day=date.today() - timedelta(days=9)), "Something", "Update the plan"),
        (plan(), "No study time is planned for today", None),
        (plan((7, 2)), None, None),
    ],
    ids=["no-plan", "outdated", "over", "free-day", "planned"],
)
def test_what_the_card_says_about_the_plan(
    backend,  # noqa: F811
    body,
    note,
    button,
):
    if body:
        with_plan(backend, body)
    at = logged_in(backend, [AUTOMATA], [EXERCISE])
    captions = " ".join(c.value for c in at.caption)
    assert (note in captions) if note else ("plan" not in captions)
    assert [b.label for b in at.button if b.key == "go-plan"] == (
        [button] if button else []
    )


def test_the_card_leads_to_the_plan_page(backend):  # noqa: F811
    limits = {"weekly_hours": {}, "blocked_dates": [], "note": "", "saved": True}
    backend.get("/constraints").mock(return_value=httpx.Response(200, json=limits))
    at = logged_in(backend, [AUTOMATA], [EXERCISE])
    at.button(key="go-plan").click().run()
    assert at.button(key="build-plan").label == "Create study plan"


def test_starting_the_timer(backend):  # noqa: F811
    with_plan(backend, plan((7, 2)))
    start = backend.post("/study/start").mock(
        return_value=httpx.Response(201, json=session())
    )
    at = logged_in(backend, [AUTOMATA], [EXERCISE])
    at.button(key="timer-start-7").click().run()
    assert sent_json(start) == {"task_id": 7}


def test_a_running_timer_shows_first_and_no_other_can_start(backend):  # noqa: F811
    with_plan(backend, plan((8, 1)))
    began = datetime.now().replace(microsecond=0) - timedelta(minutes=10)
    studied(backend, running=session(started=began))  # not in today's plan
    at = logged_in(backend, [AUTOMATA, STATISTICS], [EXERCISE, QUIZ])

    assert rows(at) == ["Exercise 3", "Quiz 2"]
    delay = int(re.search(r"animation-delay: -(\d+)s", page(at))[1])
    assert 600 <= delay <= 660
    assert not [key for key in keys(at) if "start" in key]
    assert "today-log-8" in keys(at)  # adding time by hand still works


@pytest.mark.parametrize(
    ("minutes", "message", "deleted"),
    [
        (24, "Added 24 minutes to Exercise 3.", False),
        (0, "That was less than a minute, so nothing was added.", True),
    ],
)
def test_stopping_the_timer(
    backend,  # noqa: F811
    minutes,
    message,
    deleted,
):
    studied(backend, running=session())
    stop = backend.post("/study/stop").mock(
        return_value=httpx.Response(200, json=session(minutes=minutes))
    )
    delete = backend.delete("/study/sessions/5").mock(return_value=httpx.Response(204))
    at = logged_in(backend, [AUTOMATA], [EXERCISE])
    at.button(key="timer-stop").click().run()
    assert sent_json(stop) == {}
    assert at.success[0].value == message
    assert delete.called == deleted


def forgotten(backend):  # noqa: F811
    studied(backend, running=session())
    detail = "This timer ran for more than 12 hours. Enter how many minutes..."
    stop = backend.post("/study/stop").mock(
        return_value=httpx.Response(409, json={"detail": detail})
    )
    at = logged_in(backend, [AUTOMATA], [EXERCISE])
    return stop, at.button(key="timer-stop").click().run()


def test_a_forgotten_timer_asks_how_long(backend):  # noqa: F811
    stop, at = forgotten(backend)
    assert not at.error
    stop.mock(return_value=httpx.Response(200, json=session(minutes=135)))
    at.number_input(key="stop-hours").set_value(2)
    at.number_input(key="stop-minutes").set_value(15)
    at.button(key="stop-submit").click().run()
    assert sent_json(stop) == {"minutes": 135}
    assert at.success[0].value == "Added 2 hours 15 minutes to Exercise 3."


def test_a_forgotten_timer_can_be_discarded(backend):  # noqa: F811
    delete = backend.delete("/study/sessions/5").mock(return_value=httpx.Response(204))
    _, at = forgotten(backend)
    at.button(key="timer-discard").click().run()
    assert delete.called
    assert at.success[0].value == "The timer was discarded."


def test_study_time_is_added_without_a_timer(backend):  # noqa: F811
    with_plan(backend, plan((7, 2)))
    studied(backend, t7=30)
    add = backend.post("/study/sessions").mock(
        return_value=httpx.Response(201, json=session(minutes=95))
    )
    at = logged_in(backend, [AUTOMATA], [EXERCISE])
    at.button(key="today-log-7").click().run()
    # Starts from what is left of today's plan: 2 hours minus 30 minutes.
    assert at.number_input(key="log-hours").value == 1
    assert at.number_input(key="log-minutes").value == 30
    at.number_input(key="log-minutes").set_value(35)
    at.button(key="log-submit").click().run()
    assert sent_json(add) == {"task_id": 7, "minutes": 95}
    assert at.success[0].value == "Added 1 hour 35 minutes to Exercise 3."


def test_no_length_is_not_sent(backend):  # noqa: F811
    add = backend.post("/study/sessions")
    at = logged_in(backend, [AUTOMATA], [EXERCISE])
    at.button(key="log-7").click().run()
    at.number_input(key="log-hours").set_value(0)
    at.button(key="log-submit").click().run()
    assert at.warning[0].value == "Enter how long."
    assert not add.called


def test_a_wrong_entry_can_be_deleted(backend):  # noqa: F811
    backend.get("/tasks/7/sessions").mock(
        return_value=httpx.Response(
            200, json=[session(session_id=6), session(minutes=45)]
        )
    )
    delete = backend.delete("/study/sessions/5").mock(return_value=httpx.Response(204))
    at = logged_in(backend, [AUTOMATA], [EXERCISE | {"studied_minutes": 45}])
    at.button(key="log-7").click().run()
    assert "delete-session-6" not in keys(at)  # the running timer is not an entry
    at.button(key="delete-session-5").click().run()
    assert delete.called
    assert at.button(key="log-submit")  # the dialog is still open


# ---- The list ----


def test_done_is_one_click_and_can_be_taken_back(backend):  # noqa: F811
    done = EXERCISE | {"status": "done"}
    patch = backend.patch("/tasks/7").mock(return_value=httpx.Response(200, json=done))
    at = logged_in(backend, [AUTOMATA], [done])
    assert "undo-7" not in keys(at)  # folded away
    assert at.button(key="finished-all").label == "Completed or past (1)"
    assert "Nothing open right now." in [c.value for c in at.caption]
    at.button(key="finished-all").click().run()
    at.button(key="undo-7").click().run()
    assert sent_json(patch) == {"status": "todo"}
    assert at.success[0].value == "Exercise 3 is open again."


def test_an_exam_cannot_be_marked_done(backend):  # noqa: F811
    at = logged_in(backend, [AUTOMATA], [task(7, "Midterm", type="exam")])
    assert "done-7" not in keys(at)


def test_a_row_says_how_much_was_studied(backend):  # noqa: F811
    tasks = [EXERCISE | {"studied_minutes": 90}, task(9, "X", studied_minutes=5), QUIZ]
    at = logged_in(backend, [AUTOMATA, STATISTICS], tasks)
    labels = [e.label for e in at.expander]
    assert "studied 1.5 hours of 4 hours" in labels[0]
    assert "studied 5 minutes]" in labels[1]
    assert "studied" not in labels[2]


@pytest.mark.parametrize(
    ("minutes", "english", "hebrew"),
    [
        (0, "0 minutes", "0 דקות"),
        (1, "1 minute", "דקה"),
        (30, "30 minutes", "30 דקות"),
        (60, "1 hour", "שעה"),
        (61, "1 hour 1 minute", "שעה ודקה"),
        (90, "1.5 hours", "שעה וחצי"),
        (145, "2 hours 25 minutes", "שעתיים ו-25 דקות"),
    ],
)
def test_study_time_in_words(monkeypatch, minutes, english, hebrew):
    import streamlit as st

    monkeypatch.setattr(st, "session_state", {"lang": "en"})
    assert study_time(minutes) == english
    monkeypatch.setattr(st, "session_state", {"lang": "he"})
    assert study_time(minutes) == hebrew
