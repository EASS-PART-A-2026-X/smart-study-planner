"""The import window: a text or a PDF in, checked and edited suggestions out."""

from datetime import date, time, timedelta

import httpx
import pytest

import api
from tests.test_app import (  # noqa: F401 (backend is a fixture)
    AUTOMATA,
    STATISTICS,
    TOKEN,
    backend,
    logged_in,
    sent_json,
    task,
)

DAY = date.today() + timedelta(days=20)


def item(**fields) -> dict:
    return {
        "quote": "hand in sheet 5 by then, at 18:00",
        "title": "Sheet 5",
        "type": "homework",
        "course_id": 1,
        "date": DAY.isoformat(),
        "time": "18:00",
        "location": None,
        "task": None,
        "review": [],
        "exists_in": [],
    } | fields


def opened(backend):  # noqa: F811
    at = logged_in(backend, [AUTOMATA, STATISTICS], [task(7, "Exercise 3")])
    return at.button(key="import-open").click().run()


def previewed(backend, *items, partly_read=False):  # noqa: F811
    """The window after reading a text in which `items` were found."""
    route = backend.post("/import/text").mock(
        return_value=httpx.Response(
            200, json={"suggestions": list(items), "partly_read": partly_read}
        )
    )
    at = opened(backend)
    at.text_area(key="import-text").input("the announcement")
    at.date_input(key="import-date").set_value(date(2026, 12, 20))
    at.button(key="import-find").click().run()
    assert not at.exception
    return at, route


def confirming(backend, count=1):  # noqa: F811
    saved = [task(n, "x") for n in range(count)]
    return backend.post("/import/confirm").mock(
        return_value=httpx.Response(201, json=saved)
    )


def tags(at) -> str:
    return "".join(
        e.proto.body for e in at.get("html") if 'class="tag"' in e.proto.body
    )


def test_the_text_is_sent_with_its_day_and_a_long_wait(backend):  # noqa: F811
    _, route = previewed(backend, item())
    assert sent_json(route) == {"text": "the announcement", "written_on": "2026-12-20"}
    request = route.calls.last.request
    assert request.headers["Authorization"] == f"Bearer {TOKEN}"
    assert request.extensions["timeout"]["read"] == api.PLAN_TIMEOUT.read


def test_an_empty_text_is_not_sent(backend):  # noqa: F811
    route = backend.post("/import/text")
    at = opened(backend)
    at.button(key="import-find").click().run()
    assert at.warning[0].value == "Paste a text first."
    assert not route.called


def test_items_are_shown_with_their_sentence_and_saved_once_confirmed(
    backend,  # noqa: F811
):
    confirm = confirming(backend)
    at, _ = previewed(backend, item())
    assert "hand in sheet 5" in " ".join(c.value for c in at.caption)
    assert "Automata" in tags(at) and "18:00" in tags(at)
    assert "warn" not in tags(at)
    assert not confirm.called

    at.button(key="import-save").click().run()

    assert sent_json(confirm) == {
        "create": [
            {
                "title": "Sheet 5",
                "type": "homework",
                "course_id": 1,
                "due_at": f"{DAY}T18:00:00",
            }
        ],
        "move": [],
    }
    assert at.success[0].value == "Saved 1 item."
    assert "import" not in at.session_state


def test_a_deadline_without_a_time_gets_the_end_of_the_day_and_says_so(
    backend,  # noqa: F811
):
    confirm = confirming(backend)
    at, _ = previewed(backend, item(time=None, review=["no_time"]))
    assert "no time in the text" in tags(at)
    at.button(key="import-save").click().run()
    assert sent_json(confirm)["create"][0]["due_at"] == f"{DAY}T23:59:00"


def test_an_exams_time_is_never_assumed(backend):  # noqa: F811
    confirm = confirming(backend)
    exam = item(
        title="Midterm", type="exam", time=None, location="204", review=["no_time"]
    )
    at, _ = previewed(backend, exam)
    at.button(key="import-save").click().run()
    assert "Midterm" in at.warning[0].value
    assert not confirm.called

    at.time_input(key="import-1-0-time").set_value(time(9, 0)).run()
    assert "warn" not in tags(at)
    at.button(key="import-save").click().run()
    sent = sent_json(confirm)["create"][0]
    assert (sent["due_at"], sent["location"]) == (f"{DAY}T09:00:00", "204")


def test_a_missing_course_and_date_are_asked_for(backend):  # noqa: F811
    confirm = confirming(backend)
    at, _ = previewed(
        backend, item(course_id=None, date=None, review=["no_course", "no_date"])
    )
    assert "no course" in tags(at) and "no date" in tags(at)
    at.button(key="import-save").click().run()
    assert not confirm.called
    at.selectbox(key="import-1-0-course").set_value(2)
    at.date_input(key="import-1-0-date").set_value(DAY).run()
    at.button(key="import-save").click().run()
    sent = sent_json(confirm)["create"][0]
    assert (sent["course_id"], sent["due_at"]) == (2, f"{DAY}T18:00:00")


def test_a_date_and_time_that_were_not_read_are_pointed_out(backend):  # noqa: F811
    review = ["check_date", "check_time", "no_date", "no_time"]
    at, _ = previewed(backend, item(date=None, time=None, review=review))
    assert "the text mentions a date" in tags(at)
    assert "the text mentions a time" in tags(at)
    at.date_input(key="import-1-0-date").set_value(DAY)
    at.time_input(key="import-1-0-time").set_value(time(18, 0)).run()
    assert "warn" not in tags(at)  # the user filled them in


def test_an_exams_unread_time_is_missing_and_pointed_out(backend):  # noqa: F811
    exam = item(type="exam", time=None, review=["check_time", "no_time"])
    at, _ = previewed(backend, exam)
    assert "no time" in tags(at) and "the text mentions a time" in tags(at)


def test_edits_are_what_is_saved(backend):  # noqa: F811
    confirm = confirming(backend)
    at, _ = previewed(backend, item(review=["relative_date", "check_time"]))
    assert "calculated date" in tags(at) and "check the time" in tags(at)
    at.text_input(key="import-1-0-title").input("Sheet five")
    at.date_input(key="import-1-0-date").set_value(DAY + timedelta(days=1))
    at.time_input(key="import-1-0-time").set_value(time(12, 0)).run()
    assert "warn" not in tags(at)  # the user's own values need no check
    at.button(key="import-save").click().run()
    sent = sent_json(confirm)["create"][0]
    assert sent["title"] == "Sheet five"
    assert sent["due_at"] == f"{DAY + timedelta(days=1)}T12:00:00"


def test_an_exam_changed_to_homework_sends_no_location(backend):  # noqa: F811
    confirm = confirming(backend)
    at, _ = previewed(backend, item(type="exam", location="204"))
    at.selectbox(key="import-1-0-type").set_value("homework").run()
    at.button(key="import-save").click().run()
    assert "location" not in sent_json(confirm)["create"][0]


def test_an_item_can_get_a_type_the_user_names(backend):  # noqa: F811
    confirm = confirming(backend)
    at, _ = previewed(backend, item())
    at.selectbox(key="import-1-0-type").set_value("other").run()
    at.text_input(key="import-1-0-custom-type").input("<b>Lab").run()
    assert "&lt;b&gt;Lab" in tags(at)
    at.button(key="import-save").click().run()
    sent = sent_json(confirm)["create"][0]
    assert (sent["type"], sent["custom_type"]) == ("other", "<b>Lab")


def test_a_moved_deadline_changes_only_the_date(backend):  # noqa: F811
    confirm = confirming(backend)
    moved = item(task=task(7, "Exercise 3"), time=None, review=["no_time"])
    at, _ = previewed(backend, moved)
    assert "new date" in tags(at) and "warn" not in tags(at)
    at.button(key="import-save").click().run()
    assert sent_json(confirm) == {
        "create": [],
        "move": [{"task_id": 7, "due_at": f"{DAY}T23:59:00"}],  # its own time
    }


def ticked(at, n=0) -> bool:
    [box] = [
        box
        for box in at.checkbox
        if box.key in (f"import-1-{n}-on", f"import-1-{n}-anyway")
    ]
    return box.value


UNCHANGED = task(7, "Exercise 3", days=20)  # due on DAY at 23:59


@pytest.mark.parametrize(
    "fields",
    [
        {"review": ["may_exist"], "exists_in": [1]},
        {"review": ["unchanged"], "task": UNCHANGED, "time": "23:59"},
        {
            "review": ["in_the_past"],
            "date": (date.today() - timedelta(days=3)).isoformat(),
        },
    ],
    ids=["may_exist", "unchanged", "in_the_past"],
)
def test_doubtful_items_start_unticked(backend, fields):  # noqa: F811
    confirm = confirming(backend)
    doubtful = item(title="Old", **fields)
    at, _ = previewed(backend, item(), doubtful)
    assert tags(at).count("warn") == 1
    assert at.button(key="import-save").label == "Save 1 item"
    at.button(key="import-save").click().run()
    assert [t["title"] for t in sent_json(confirm)["create"]] == ["Sheet 5"]


def test_choosing_the_course_reveals_a_duplicate(backend):  # noqa: F811
    confirm = confirming(backend)
    at, _ = previewed(
        backend, item(course_id=None, review=["no_course"], exists_in=[2])
    )
    assert ticked(at)
    course = "import-1-0-course"
    at.selectbox(key=course).set_value(2).run()
    assert "may already be in your list" in tags(at) and not ticked(at)
    assert at.button(key="import-save").disabled
    at.selectbox(key=course).set_value(1).run()
    assert "may already be" not in tags(at) and ticked(at)

    # Ticked by the user although the tag is there: that is the approval.
    at.selectbox(key=course).set_value(2).run()
    at.checkbox(key="import-1-0-anyway").check().run()
    assert ticked(at)
    at.button(key="import-save").click().run()
    [sent] = sent_json(confirm)["create"]
    assert sent["course_id"] == 2 and sent["duplicate_ok"] is True


def test_an_item_edited_into_something_else_is_no_duplicate(backend):  # noqa: F811
    confirm = confirming(backend)
    at, _ = previewed(backend, item(review=["may_exist"], exists_in=[1]))
    at.text_input(key="import-1-0-title").input("Sheet 6").run()
    assert ticked(at) and "warn" not in tags(at)
    at.button(key="import-save").click().run()
    assert "duplicate_ok" not in sent_json(confirm)["create"][0]  # checked on saving


def test_a_duplicate_found_on_saving_is_shown_and_saved_only_on_purpose(
    backend,  # noqa: F811
):
    detail = {"message": "Some items may already be saved.", "repeated": [1]}
    confirm = backend.post("/import/confirm").mock(
        side_effect=[
            httpx.Response(409, json={"detail": detail}),
            httpx.Response(201, json=[task(1, "x"), task(2, "y")]),
        ]
    )
    # The first is not ticked, so the backend's second place is the third item.
    at, _ = previewed(backend, item(), item(title="Quiz"), item(title="Lab 2"))
    at.checkbox(key="import-1-0-on").uncheck().run()
    at.button(key="import-save").click().run()

    assert "Nothing was saved yet" in at.warning[0].value
    assert "Lab 2" in at.warning[0].value and "Quiz" not in at.warning[0].value
    assert [ticked(at, n) for n in range(3)] == [False, True, False]
    assert "may already be in your list" in tags(at)

    at.checkbox(key="import-1-2-anyway").check().run()
    assert not at.warning
    at.button(key="import-save").click().run()
    sent = sent_json(confirm)["create"]
    assert [(i["title"], i.get("duplicate_ok")) for i in sent] == [
        ("Quiz", None),
        ("Lab 2", True),
    ]
    assert at.success[0].value == "Saved 2 items."


def test_a_moved_task_put_back_on_its_own_day_changes_nothing(backend):  # noqa: F811
    moved = item(task=task(7, "Exercise 3"), time=None, review=["no_time"])
    at, _ = previewed(backend, moved)
    own_day = date.today() + timedelta(days=3)
    at.date_input(key="import-1-0-date").set_value(own_day).run()
    assert "nothing new" in tags(at) and not ticked(at)


def test_another_text_keeps_the_day_it_was_written(backend):  # noqa: F811
    at, route = previewed(backend, item())
    at.button(key="import-again").click().run()
    assert at.date_input(key="import-date").value == date(2026, 12, 20)
    at.button(key="import-find").click().run()
    assert sent_json(route)["written_on"] == "2026-12-20"


def test_a_text_without_its_day_is_not_sent(backend):  # noqa: F811
    route = backend.post("/import/text")
    at = opened(backend)
    at.text_area(key="import-text").input("x")
    at.date_input(key="import-date").set_value(None)
    at.button(key="import-find").click().run()
    assert at.warning[0].value == "Choose the day the text was written."
    assert not route.called


def test_nothing_ticked_cannot_be_saved(backend):  # noqa: F811
    at, _ = previewed(backend, item())
    at.checkbox(key="import-1-0-on").uncheck().run()
    assert at.button(key="import-save").label == "Nothing is ticked"
    assert at.button(key="import-save").disabled


def test_the_words_of_a_text_are_not_html_or_markdown(backend):  # noqa: F811
    at, _ = previewed(
        backend, item(title="**x**", type="exam", location="<b>1</b>", quote="[a](b)")
    )
    assert "&lt;b&gt;1" in tags(at)
    assert at.checkbox(key="import-1-0-on").label == r"**\*\*x\*\***"
    assert r"\[a\]\(b\)" in " ".join(c.value for c in at.caption)


def test_an_empty_or_partial_reading_says_so(backend):  # noqa: F811
    at, _ = previewed(backend, partly_read=True)
    assert "No tasks, exams or due dates were found" in at.info[0].value
    assert "only the parts about tasks" in " ".join(c.value for c in at.caption)
    at.button(key="import-again").click().run()
    assert at.text_area(key="import-text").value == "the announcement"


@pytest.mark.parametrize(
    ("answer", "message", "technical"),
    [
        (
            httpx.Response(503, json={"detail": "AI service unavailable"}),
            "The problem is not in your text, and nothing was saved. Try again",
            "(503)",
        ),
        (
            httpx.Response(502, json={"detail": "AI service returned invalid output"}),
            "Couldn't find reliable details in this text. Nothing was saved.",
            "(502)",
        ),
        (
            httpx.ReadTimeout("slow"),
            "Reading texts isn't working right now.",
            "in time",
        ),
    ],
    ids=["503", "502", "timeout"],
)
def test_a_failed_reading_keeps_the_text(
    backend,  # noqa: F811
    answer,
    message,
    technical,
):
    route = backend.post("/import/text")
    if isinstance(answer, Exception):
        route.mock(side_effect=answer)
    else:
        route.mock(return_value=answer)
    at = opened(backend)
    at.text_area(key="import-text").input("the announcement")
    at.button(key="import-find").click().run()
    assert message in at.error[0].value
    details = next(e for e in at.expander if e.label == "Technical details")
    assert technical in details.caption[0].value
    assert at.text_area(key="import-text").value == "the announcement"


def test_a_used_up_limit_promises_no_time_and_keeps_the_text(backend):  # noqa: F811
    backend.post("/import/text").mock(
        return_value=httpx.Response(503, json={"detail": "AI usage limit reached"})
    )
    at = opened(backend)
    at.text_area(key="import-text").input("the announcement")
    at.button(key="import-find").click().run()

    assert at.info[0].value.startswith("The AI usage limit has been reached for now.")
    assert "minute" not in at.info[0].value  # nobody knows when it ends
    assert not at.error
    assert "Technical details" not in [e.label for e in at.expander]
    assert at.text_area(key="import-text").value == "the announcement"


def test_without_a_model_the_text_is_kept_and_not_blamed(backend):  # noqa: F811
    backend.post("/import/text").mock(
        return_value=httpx.Response(503, json={"detail": "AI is not set up"})
    )
    at = opened(backend)
    at.text_area(key="import-text").input("the announcement")
    at.button(key="import-find").click().run()
    assert at.info[0].value.startswith("This feature isn't available here yet.")
    assert "Try again" not in at.info[0].value  # it would not help
    assert not at.error
    assert "Technical details" not in [e.label for e in at.expander]
    assert at.text_area(key="import-text").value == "the announcement"


def test_a_refused_save_keeps_the_items(backend):  # noqa: F811
    detail = [{"loc": ["body", "course_id"], "msg": "there is no course with this id"}]
    backend.post("/import/confirm").mock(
        return_value=httpx.Response(422, json={"detail": detail})
    )
    at, _ = previewed(backend, item())
    at.button(key="import-save").click().run()
    assert "there is no course with this id" in at.error[0].value
    assert at.button(key="import-save")


def test_a_pdf_is_sent_as_a_file_with_its_day(backend):  # noqa: F811
    route = backend.post("/import/pdf").mock(
        return_value=httpx.Response(200, json={"suggestions": [], "partly_read": False})
    )
    api.Backend(TOKEN).import_pdf(b"%PDF-1.7 x", date(2026, 12, 20))
    sent = route.calls.last.request
    assert sent.headers["Content-Type"].startswith("multipart/form-data")
    assert b'name="file"; filename="import.pdf"' in sent.content
    assert b"%PDF-1.7 x" in sent.content and b"2026-12-20" in sent.content


def test_a_pdf_can_be_read_only_after_it_arrived(backend):  # noqa: F811
    at = opened(backend)
    assert not at.button(key="import-find").disabled
    at.button_group(key="import-kind").set_value("pdf").run()
    assert at.button(key="import-find").disabled


def test_there_is_nothing_to_import_into_before_the_first_course(
    backend,  # noqa: F811
):
    at = logged_in(backend, [])
    assert "import-open" not in [b.key for b in at.button]
