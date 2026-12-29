"""Search and filters: what matches, and what the page shows in both views."""

import httpx
import pytest

from finding import Wanted, simple
from tests.test_app import (
    AUTOMATA,
    ME,
    STATISTICS,
    backend,  # noqa: F401 (a fixture)
    logged_in,
    sent_json,
    task,
)

EMPTY = {"id": 3, "name": "Logic"}
COURSES = [AUTOMATA, STATISTICS, EMPTY]
TASKS = [
    task(1, "Quiz 2: Résumé", STATISTICS, type="online_quiz", days=1),
    task(2, "תרגיל ב׳", days=2),
    task(3, "Final exam", type="exam", days=9),
    task(4, "Exam practice", STATISTICS, days=9, status="done"),
]


def opened(backend, view=None):  # noqa: F811
    groups = [
        {"course": course, "tasks": [t for t in TASKS if t["course"] == course]}
        for course in COURSES
    ]
    at = logged_in(backend, COURSES, TASKS, groups)
    if view:
        at.button_group(key="view").set_value(view).run()
    return at


def search(at, text):
    at.text_input(key="find-text").input(text).run()
    assert not at.exception
    return at


def pills(at, name):
    """Its key gets a new number each time the page itself changes the filters."""
    [group] = [g for g in at.button_group if (g.key or "").startswith(f"find-{name}-")]
    return group


def choose(at, **chosen):
    for name, values in chosen.items():
        pills(at, name).set_value(values).run()
    assert not at.exception
    return at


def shown(at) -> list[int]:
    """The ids of the tasks on the page, in their order."""
    names = {t["title"].replace(":", "\\:").replace("'", "\\'"): t["id"] for t in TASKS}
    return [
        number
        for row in at.expander
        for name, number in names.items()
        if name in row.label
    ]


def said(at) -> str:
    return " ".join(m.value for m in at.markdown)


@pytest.mark.parametrize(
    ("text", "ids"),
    [
        ("exam", [3, 4]),  # any case; a completed task is found too
        ("resume", [1]),
        ("QUIZ 2:", [1]),
        ("תרגיל ב'", [2]),  # another apostrophe than the one that was typed
        ("statistics", [1, 4]),  # by course name
        ("practice statistics", [4]),  # words from both, in any order
        ("  ", [1, 2, 3]),
        ("exam quiz", []),
        (".*", []),  # not a pattern
    ],
)
def test_search_by_title_and_course(backend, text, ids):  # noqa: F811
    at = search(opened(backend), text)
    assert shown(at) == ids
    if not ids:
        assert "No task or exam matches." in said(at)


def test_vowel_points_do_not_matter():
    assert simple("מִבְחָן") == simple("מבחן")


def test_filters_work_together_with_the_search(backend):  # noqa: F811
    at = choose(opened(backend), courses=[2])
    assert shown(at) == [1]
    assert at.button(key="finished-all").label == "Completed or past (1)"
    assert "Showing 2 of 4" in said(at)
    choose(at, types=["homework", "exam"])
    assert shown(at) == []
    assert shown(search(at, "exam")) == [4]
    # Two courses are "either", a course and a type are "both".
    search(at, "")
    assert shown(choose(at, courses=[1, 2], types=["exam", "online_quiz"])) == [1, 3]


@pytest.mark.parametrize("view", [None, "course"])
def test_one_click_shows_everything_again(backend, view):  # noqa: F811
    at = opened(backend, view)
    everything = shown(at)
    choose(search(at, "zzz"), courses=[1], types=["exam"])
    assert shown(at) == []
    at.button(key="find-clear").click().run()
    assert shown(at) == everything
    assert at.text_input(key="find-text").value == ""
    assert pills(at, "courses").value == []
    assert "find-clear" not in [b.key for b in at.button]


def headings(at) -> list[str]:
    return [m.value[5:] for m in at.markdown if m.value.startswith("#### ")]


def test_by_course_shows_only_the_courses_that_match(backend):  # noqa: F811
    at = opened(backend, "course")
    assert headings(at) == ["Automata", "Statistics", "Logic"]
    search(at, "final")
    assert (headings(at), shown(at)) == (["Automata"], [3])
    assert "2 open tasks" in [c.value for c in at.caption]  # of the whole course
    assert "new-course" not in [b.key for b in at.button]
    assert headings(search(at, "logic")) == ["Logic"]  # a course with no tasks
    assert headings(choose(at, types=["exam"])) == []


def test_the_view_and_the_language_can_change_while_filtering(backend):  # noqa: F811
    backend.patch("/auth/me").mock(return_value=httpx.Response(200, json=ME))
    at = choose(search(opened(backend), "exam"), courses=[1])
    at.button_group(key="view").set_value("course").run()
    assert shown(at) == [3]
    at.button_group(key="lang-picker").set_value("he").run()
    assert not at.exception
    assert shown(at) == [3]
    assert "מוצגות 1 מתוך 4" in said(at)


def test_a_course_deleted_elsewhere_leaves_the_filter(backend):  # noqa: F811
    at = choose(opened(backend), courses=[3])
    assert shown(at) == []
    backend.get("/courses").mock(return_value=httpx.Response(200, json=COURSES[:2]))
    at.run()
    assert not at.exception
    assert shown(at) == [1, 2, 3]


def test_the_filters_stay_while_visiting_the_plan(backend):  # noqa: F811
    limits = {"weekly_hours": {}, "blocked_dates": [], "note": "", "saved": False}
    backend.get("/constraints").mock(return_value=httpx.Response(200, json=limits))
    at = choose(opened(backend), types=["exam"])
    at.button_group(key="page").set_value("plan").run()
    at.button_group(key="page").set_value("tasks").run()
    assert not at.exception
    assert shown(at) == [3]


def saved(backend, answer=None, **view):  # noqa: F811
    """What the account remembers from the last visit."""
    view = {"view": "urgency", "course_ids": [], "types": []} | view
    return backend.get("/task-view").mock(
        side_effect=[answer] if answer else None,
        return_value=httpx.Response(200, json=view),
    )


def test_the_last_view_and_filters_come_back(backend):  # noqa: F811
    read = saved(backend, view="course", course_ids=[1], types=["exam", "party"])
    at = opened(backend)
    assert not at.exception
    assert at.button_group(key="view").value == "course"
    assert (headings(at), shown(at)) == (["Automata"], [3])
    assert "Showing 1 of 4" in said(at)
    at.run()
    assert read.call_count == 1  # once per login


def test_every_choice_is_saved_but_not_the_search(backend):  # noqa: F811
    kept = backend.put("/task-view").mock(return_value=httpx.Response(200, json={}))
    at = search(opened(backend), "private words")
    assert not kept.called
    choose(at, courses=[2], types=["exam"])
    at.button_group(key="view").set_value("course").run()
    view = {"view": "course", "course_ids": [2], "types": ["exam"]}
    assert sent_json(kept) == view
    assert b"private" not in b"".join(call.request.content for call in kept.calls)
    at.button(key="find-clear").click().run()
    assert sent_json(kept) == view | {"course_ids": [], "types": []}


def test_the_selected_view_cannot_be_cleared(backend):  # noqa: F811
    kept = backend.put("/task-view").mock(return_value=httpx.Response(200, json={}))
    at = opened(backend, "course")
    at.button_group(key="view").set_value(None).run()
    assert at.button_group(key="view").value == "course"
    assert "new-course" in [b.key for b in at.button]
    assert kept.call_count == 1


def test_a_failed_save_does_not_stop_the_page(backend):  # noqa: F811
    backend.put("/task-view").mock(side_effect=httpx.ConnectError("down"))
    at = choose(opened(backend), types=["exam"])
    assert not at.error
    assert shown(at) == [3]


def test_a_failed_read_is_tried_again_and_overwrites_nothing(backend):  # noqa: F811
    kept = backend.put("/task-view").mock(return_value=httpx.Response(200, json={}))
    saved(backend, httpx.Response(500))
    at = opened(backend)
    assert at.error and "view" not in [g.key for g in at.button_group]
    saved(backend, types=["exam"])
    at.run()
    assert shown(at) == [3]
    assert not kept.called


def test_logging_out_leaves_nothing_for_the_next_user(backend):  # noqa: F811
    saved(backend, view="course", types=["exam"])
    backend.post("/auth/logout").mock(return_value=httpx.Response(204))
    at = opened(backend)
    at.button(key="log-out").click().run()
    assert "filters" not in at.session_state
    assert "last-view" not in at.session_state


def test_there_is_nothing_to_search_before_the_first_task(backend):  # noqa: F811
    at = logged_in(backend, COURSES)
    assert "find-text" not in [field.key for field in at.text_input]


def test_nothing_wanted_fits_everything():
    assert all(Wanted().fits(t) for t in TASKS)


def test_a_search_finds_the_users_own_name_for_a_type():
    own = task(5, "Acids", type="other", custom_type="Lab report")
    assert Wanted(words=("lab", "acids")).fits(own)
    assert Wanted(kinds=frozenset({"other"})).fits(own)
    assert not Wanted(words=("project",)).fits(own)
