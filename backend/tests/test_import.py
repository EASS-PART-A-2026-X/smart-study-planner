"""Import: previews save nothing, and a confirmed list is saved whole or not at all."""

import json
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

import httpx
import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.pdf_text import UnreadablePdf, pdf_text
from tests.test_plan import (  # noqa: F401 (fixtures)
    add_course,
    add_task,
    fake_ai,
    no_backoff,
    refuse,
    today,
)

TEXT = "Exercise 4 in Algorithms is due on 8.11 at 23:59. The project moves to 20.11."
WRITTEN = "2026-11-01"
ITEM = {
    "quote": "Exercise 4 in Algorithms is due on 8.11 at 23:59",
    "title": "Exercise 4",
    "type": "homework",
    "course_id": None,
    "task_id": None,
    "date": "2026-11-08",
    "time": "23:59",
    "location": None,
    "flags": ["assumed_year"],
}


def finds(*items, **fields):
    """An AI service that found these items."""
    answer = {"items": list(items), "failure_reason": None, "partly_read": False}
    return lambda request: httpx.Response(200, json=answer | fields)


def preview(client, text=TEXT):
    return client.post("/import/text", json={"text": text, "written_on": WRITTEN})


def only(response) -> dict:
    assert response.status_code == 200, response.text
    [found] = response.json()["suggestions"]
    return found


# ---- Preview ----


def test_a_preview_suggests_and_saves_nothing(client, fake_ai):  # noqa: F811
    course = add_course(client)
    task = add_task(client, course, title="Project", type="project")
    add_task(client, course, title="Old", status="done")
    calls = fake_ai(finds(ITEM | {"course_id": course}))

    found = only(preview(client))

    assert found == {
        "quote": ITEM["quote"],
        "title": "Exercise 4",
        "type": "homework",
        "course_id": course,
        "date": "2026-11-08",
        "time": "23:59",
        "location": None,
        "task": None,
        "review": ["assumed_year"],
        "exists_in": [],
    }
    assert len(client.get("/tasks").json()) == 2
    [sent] = calls
    assert sent.url.path == "/extract"
    assert json.loads(sent.content) == {
        "text": TEXT,
        "written_on": WRITTEN,
        "courses": [{"id": course, "name": "Algorithms"}],
        "tasks": [  # unfinished only
            {
                "id": task["id"],
                "title": "Project",
                "course": "Algorithms",
                "type": "project",
                "due_at": "2026-11-05T23:59:00",
            }
        ],
    }


def test_a_moved_date_points_at_the_existing_task(client, fake_ai):  # noqa: F811
    task = add_task(client, add_course(client), title="Project", type="project")
    moved = ITEM | {
        "quote": "The project moves to 20.11",
        "task_id": task["id"],
        "date": "2026-11-20",
        "time": None,
        "flags": [],
    }
    fake_ai(finds(moved))

    found = only(preview(client))

    assert found["task"] == task
    assert found["course_id"] == task["course_id"]
    assert found["review"] == ["no_time"]


@pytest.mark.parametrize(
    ("changes", "review"),
    [
        ({"course_id": None}, ["no_course"]),
        ({"date": None}, ["no_date"]),
        ({"time": None}, ["no_time"]),
        ({"date": "2026-10-31"}, ["in_the_past"]),
        ({"date": "2026-11-01"}, []),  # today is not the past
        ({"title": "  SHEET 3 "}, ["may_exist"]),
        ({"date": "2026-11-05"}, ["may_exist"]),  # same course, type and day
        ({"date": "2026-11-05", "type": "submission"}, []),
        ({"task_id": 1, "date": "2026-11-05", "time": None}, ["no_time", "unchanged"]),
        ({"task_id": 1, "date": "2026-11-05", "time": "12:00"}, []),
    ],
)
def test_what_needs_attention_is_marked(client, fake_ai, changes, review):  # noqa: F811
    course = add_course(client)
    add_task(client, course)  # "Sheet 3", homework, 5.11 at 23:59
    fake_ai(finds(ITEM | {"course_id": course, "flags": []} | changes))

    assert only(preview(client))["review"] == review


def test_an_item_without_a_course_says_where_it_already_exists(client, fake_ai):  # noqa: F811
    course = add_course(client)
    add_task(client, course, status="done")  # "Sheet 3", homework, 5.11
    add_course(client, "Physics")
    fake_ai(finds(ITEM | {"title": "sheet 3", "flags": []}))

    found = only(preview(client))

    assert found["review"] == ["no_course"]
    assert found["exists_in"] == [course]  # not in Physics


@pytest.mark.parametrize(
    "item",
    [
        pytest.param(ITEM | {"quote": "Exercise 9 is due"}, id="invented-quote"),
        pytest.param(ITEM | {"quote": " "}, id="empty-quote"),
        pytest.param(ITEM | {"course_id": 99}, id="unknown-course"),
        pytest.param(ITEM | {"task_id": 99}, id="unknown-task"),
        pytest.param(ITEM | {"location": "Room 9"}, id="invented-location"),
        pytest.param(ITEM | {"type": "party"}, id="broken-contract"),
    ],
)
def test_an_answer_the_text_does_not_support_is_502(client, fake_ai, item):  # noqa: F811
    fake_ai(finds(item))

    assert preview(client).status_code == 502


@pytest.mark.parametrize(
    ("reason", "status"),
    [
        ("invalid_output", 502),
        ("provider_error", 503),
        ("timeout", 503),
        ("budget_exceeded", 503),
    ],
)
def test_a_model_that_failed_is_an_error_not_an_empty_list(
    client,
    fake_ai,  # noqa: F811
    reason,
    status,
):
    calls = fake_ai(finds(failure_reason=reason))

    assert preview(client).status_code == status
    assert len(calls) == 1  # the AI service already retried the model


def test_an_ai_service_that_is_down_is_503(client, fake_ai):  # noqa: F811
    calls = fake_ai(refuse)

    response = preview(client)

    assert response.status_code == 503
    assert response.json() == {"detail": "AI service unavailable"}
    assert len(calls) == 3


def test_no_model_has_its_own_answer_and_is_not_tried_again(client, fake_ai):  # noqa: F811
    calls = fake_ai(finds(failure_reason="not_configured"))

    response = preview(client)

    assert response.status_code == 503
    assert response.json() == {"detail": "AI is not set up"}  # and nothing more
    assert len(calls) == 1
    assert client.get("/tasks").json() == []


def test_a_used_up_limit_has_its_own_answer_and_changes_nothing(client, fake_ai):  # noqa: F811
    client.post("/courses", json={"name": "Algorithms"})
    calls = fake_ai(finds(failure_reason="limit_reached"))

    response = preview(client)

    assert response.status_code == 503
    assert response.json() == {"detail": "AI usage limit reached"}
    assert len(calls) == 1  # asking again would only use up more
    assert client.get("/tasks").json() == []


def test_a_long_text_says_it_was_partly_read(client, fake_ai):  # noqa: F811
    fake_ai(finds(partly_read=True))

    assert preview(client).json() == {"suggestions": [], "partly_read": True}


def test_import_needs_a_login_and_a_text(client, anon):
    assert preview(anon).status_code == 401
    assert anon.post("/import/confirm", json={"create": []}).status_code == 401
    assert preview(client, "   ").status_code == 422


# ---- PDF ----


def make_pdf(text: str = "", pages: int = 1, password: str = "") -> bytes:
    """A small PDF with one line of text on its first page."""
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(300, 300)
    if text:
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 20 200 Td ({text}) Tj ET".encode())
        page = writer.pages[0]
        page[NameObject("/Contents")] = writer._add_object(stream)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
    if password:
        writer.encrypt(password, algorithm="RC4-128")
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def test_a_pdf_is_read_like_text(client, fake_ai):  # noqa: F811
    calls = fake_ai(finds(ITEM))

    response = client.post(
        "/import/pdf",
        files={"file": ("syllabus.pdf", make_pdf(TEXT), "application/pdf")},
        data={"written_on": WRITTEN},
    )

    assert only(response)["title"] == "Exercise 4"
    sent = json.loads(calls[0].content)
    assert (sent["text"], sent["written_on"]) == (TEXT, WRITTEN)


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        (b"hello", "not a PDF"),
        (b"%PDF-1.7 broken", "damaged"),
        (make_pdf(), "scanned"),
        (make_pdf("secret", password="x"), "password"),
        (make_pdf("long", pages=61), "more than 60 pages"),
        (b"%PDF-" + b"x" * (5 * 1024 * 1024), "larger than 5 MB"),
    ],
    ids=["text", "damaged", "no-text", "locked", "pages", "size"],
)
def test_an_unreadable_pdf_says_why(client, fake_ai, content, reason):  # noqa: F811
    calls = fake_ai(finds())
    with pytest.raises(UnreadablePdf, match=reason):
        pdf_text(content)

    response = client.post(
        "/import/pdf", files={"file": content}, data={"written_on": WRITTEN}
    )

    assert response.status_code == 422
    [error] = response.json()["detail"]
    assert error["loc"] == ["body", "file"]
    assert reason in error["msg"]
    assert calls == []


def test_hebrew_with_numbers_keeps_its_reading_order():
    # Printed from Chrome; a library that mixes the order would move the dates.
    content = (Path(__file__).parent / "files/hebrew_syllabus.pdf").read_bytes()

    lines = pdf_text(content).splitlines()

    assert lines[1].startswith("תרגיל 3 להגשה עד 10.1.2027 בשעה")
    assert lines[2].startswith("המבחן יתקיים ביום ראשון, 14.2 בשעה")
    assert "בניין 2 חדר 104" in lines[2]
    assert "פרויקט סופי 20.1" in lines


def test_files_read_at_the_same_time_do_not_disturb_each_other():
    files = [make_pdf(f"Exercise {n}") for n in range(20)]

    with ThreadPoolExecutor(8) as threads:
        texts = list(threads.map(pdf_text, files))

    assert [text.strip() for text in texts] == [f"Exercise {n}" for n in range(20)]


# ---- Confirm ----


def new(course: int, **fields) -> dict:
    return {
        "title": "Exercise 4",
        "course_id": course,
        "type": "homework",
        "due_at": "2026-11-08T23:59:00",
    } | fields


def test_confirmed_items_are_saved_together(client):
    course = add_course(client)
    task = add_task(client, course, status="in_progress", notes="Mine")
    body = {
        "create": [new(course), new(course, title="Quiz", type="online_quiz")],
        "move": [{"task_id": task["id"], "due_at": "2026-11-20T12:00:00"}],
    }

    response = client.post("/import/confirm", json=body)

    assert response.status_code == 201, response.text
    created, quiz, moved = response.json()
    assert (created["title"], quiz["title"]) == ("Exercise 4", "Quiz")
    assert moved == task | {"due_at": "2026-11-20T12:00:00"}  # only the date moved
    assert len(client.get("/tasks").json()) == 3


def test_one_bad_item_saves_nothing(client, make_client):
    course = add_course(client)
    task = add_task(client, course)
    other = make_client("other@example.com")
    theirs = add_task(other, add_course(other))
    move = {"task_id": task["id"], "due_at": "2026-11-20T12:00:00"}
    before = client.get("/tasks").json()

    for body, status in [
        ({"create": [new(course), new(theirs["course_id"])]}, 422),
        (
            {"create": [new(course)], "move": [move, move | {"task_id": theirs["id"]}]},
            404,
        ),
        ({"create": [new(course)], "move": [move, move]}, 422),
        ({"create": [new(course), new(course, title="")]}, 422),
        ({}, 422),
    ]:
        assert client.post("/import/confirm", json=body).status_code == status
        assert client.get("/tasks").json() == before
    assert other.get("/tasks").json() == [theirs]


def confirm(client, *items):
    return client.post("/import/confirm", json={"create": list(items)})


@pytest.mark.parametrize(
    ("changes", "refused"),
    [
        ({"title": " exercise  4 ", "due_at": "2026-12-30T10:00:00"}, True),
        ({"title": "Sheet four"}, True),  # the same type on the same day
        ({"title": "Sheet four", "due_at": "2026-11-09T23:59:00"}, False),
        ({"title": "Sheet four", "type": "project"}, False),
    ],
)
def test_a_likely_duplicate_is_saved_only_on_purpose(client, changes, refused):
    course = add_course(client)
    assert confirm(client, new(course)).status_code == 201
    before = client.get("/tasks").json()
    items = [new(course, title="Other", type="submission"), new(course, **changes)]

    response = confirm(client, *items)

    if not refused:
        assert response.status_code == 201
        return
    assert response.status_code == 409
    assert response.json()["detail"]["repeated"] == [1]
    assert client.get("/tasks").json() == before  # the first item is not saved either

    items[1]["duplicate_ok"] = True
    assert confirm(client, *items).status_code == 201
    assert len(client.get("/tasks").json()) == 3


def test_the_same_title_in_another_course_or_account_is_no_duplicate(
    client, make_client
):
    course = add_course(client)
    other = make_client("other@example.com")
    assert confirm(other, new(add_course(other))).status_code == 201
    assert confirm(client, new(course)).status_code == 201
    assert confirm(client, new(add_course(client, "Physics"))).status_code == 201


def test_a_completed_task_is_not_added_again(client):
    course = add_course(client)
    add_task(client, course, status="done")  # "Sheet 3"
    assert confirm(client, new(course, title="Sheet 3")).status_code == 409


def test_one_list_does_not_hold_the_same_item_twice(client):
    course = add_course(client)
    twice = confirm(client, new(course), new(course, title="EXERCISE 4"))
    assert twice.status_code == 409
    assert twice.json()["detail"]["repeated"] == [1]
    # Two sheets due on the same day are two tasks.
    assert confirm(client, new(course), new(course, title="Sheet 5")).status_code == 201
