"""The calendar file, read back with a real iCalendar parser."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from icalendar import Calendar

from app.calendar_export import make_calendar
from app.models import CoursePublic, TaskPublic

SOON = (datetime.now() + timedelta(days=5)).replace(second=0, microsecond=0)
JERUSALEM = ZoneInfo("Asia/Jerusalem")
NAMES = {7: "seven"}  # the calendar_id of make_task


def events(content: bytes) -> list:
    return list(Calendar.from_ical(content).walk("VEVENT"))


def titles(response) -> list[str]:
    assert response.status_code == 200, response.text
    return [str(event["summary"]) for event in events(response.content)]


def add(client, title, **fields) -> int:
    courses = client.get("/courses").json()
    course = (
        courses[0]["id"]
        if courses
        else client.post("/courses", json={"name": "Automata"}).json()["id"]
    )
    body = {
        "title": title,
        "course_id": course,
        "type": "submission",
        "due_at": SOON.isoformat(),
    } | fields
    response = client.post("/tasks", json=body)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def make_task(**fields) -> TaskPublic:
    return TaskPublic(
        **{
            "id": 7,
            "title": "Final exam",
            "course_id": 1,
            "course": CoursePublic(id=1, name="Automata"),
            "type": "exam",
            "due_at": datetime(2027, 1, 20, 9, 0),
        }
        | fields
    )


def test_the_file_downloads_as_a_calendar(client):
    add(client, "Report", link="https://example.com/r", notes="Two pages")

    response = client.get("/calendar.ics")

    assert response.headers["content-type"].startswith("text/calendar")
    assert 'filename="study-planner.ics"' in response.headers["content-disposition"]
    [event] = events(response.content)
    assert event["uid"].endswith("@smart-study-planner")
    assert event["summary"] == "Report (Automata)"
    assert event["description"] == "https://example.com/r\nTwo pages"
    # The hour before it is due: with no length, a calendar draws only a thin line.
    assert event.decoded("dtstart") == (SOON - timedelta(hours=1)).astimezone(UTC)
    assert event.decoded("dtend") == SOON.astimezone(UTC)


@pytest.mark.parametrize(
    "kind", ["submission", "online_quiz", "homework", "project", "other"]
)
def test_work_takes_the_hour_that_ends_when_it_is_due(kind):
    late = datetime(2027, 1, 5, 23, 59)
    own = {"custom_type": "Lab report"} if kind == "other" else {}
    task = make_task(type=kind, due_at=late, **own)

    [event] = events(make_calendar([task], NAMES, late, JERUSALEM))

    # In the calendar it stays on the day it is due.
    assert event.decoded("dtstart") == datetime(2027, 1, 5, 20, 59, tzinfo=UTC)
    assert event.decoded("dtend") == datetime(2027, 1, 5, 21, 59, tzinfo=UTC)
    assert "description" not in event


@pytest.mark.parametrize(
    ("language", "note"),
    [("en", "real length is not known"), ("he", "האורך האמיתי של המבחן לא ידוע")],
)
def test_an_exam_takes_the_hour_from_its_start_and_says_so(client, language, note):
    assert client.patch("/auth/me", json={"language": language}).status_code == 200
    add(client, "Final", type="exam", notes="Bring a calculator")

    [event] = events(client.get("/calendar.ics").content)

    assert event.decoded("dtstart") == SOON.astimezone(UTC)
    assert event.decoded("dtend") == (SOON + timedelta(hours=1)).astimezone(UTC)
    first, second = str(event["description"]).split("\n")
    assert first == "Bring a calculator"
    assert note in second


def uids(client) -> dict[str, str]:
    content = client.get("/calendar.ics").content
    return {str(event["summary"]): str(event["uid"]) for event in events(content)}


def test_an_event_keeps_its_name_when_the_task_changes(client):
    task = add(client, "Report")
    before = uids(client)["Report (Automata)"]
    changes = {"title": "Essay", "due_at": (SOON + timedelta(days=1)).isoformat()}
    changed = client.patch(f"/tasks/{task}", json=changes)
    assert changed.status_code == 200, changed.text
    assert uids(client) == {"Essay (Automata)": before}
    assert "calendar_id" not in changed.json()


def test_a_new_task_never_takes_over_a_deleted_ones_event(client):
    first = add(client, "First")
    old = uids(client)["First (Automata)"]
    client.delete(f"/tasks/{first}")
    assert add(client, "Second") == first  # SQLite gives the id again
    assert uids(client)["Second (Automata)"] != old


def test_homework_is_left_out_unless_asked_for(client):
    for kind in ("homework", "project", "online_quiz", "submission", "exam"):
        add(client, kind, type=kind)

    default = titles(client.get("/calendar.ics"))
    chosen = client.get("/calendar.ics", params={"types": ["homework", "exam"]})

    assert default == [
        f"{kind} (Automata)"
        for kind in ("project", "online_quiz", "submission", "exam")
    ]
    assert titles(chosen) == ["homework (Automata)", "exam (Automata)"]
    assert client.get("/calendar.ics", params={"types": "party"}).status_code == 422


def test_only_upcoming_unfinished_work_is_exported(client):
    past = (datetime.now() - timedelta(days=1)).isoformat()
    add(client, "Done", status="done")
    add(client, "Overdue", due_at=past)
    add(client, "Past exam", type="exam", due_at=past)

    empty = client.get("/calendar.ics")
    assert empty.status_code == 404
    assert empty.json() == {"detail": "There is nothing upcoming to export."}

    add(client, "Later", due_at=(SOON + timedelta(days=1)).isoformat())
    add(client, "Sooner")
    assert titles(client.get("/calendar.ics")) == [
        "Sooner (Automata)",
        "Later (Automata)",
    ]


def test_exact_tasks_can_be_chosen(client):
    first = add(client, "First", type="homework")
    add(client, "Second")

    chosen = client.get("/calendar.ics", params={"task_ids": [first, first]})

    assert titles(chosen) == ["First (Automata)"]


def test_another_users_tasks_are_404(client, make_client, anon):
    task = add(client, "Mine")
    other = make_client("other@example.com")
    theirs = add(other, "Theirs")

    assert other.get("/calendar.ics", params={"task_ids": task}).status_code == 404
    # Not silently dropped when mixed with their own.
    mixed = other.get("/calendar.ics", params={"task_ids": [task, theirs]})
    assert mixed.status_code == 404
    assert mixed.json() == {"detail": "Task not found"}
    assert titles(other.get("/calendar.ics")) == ["Theirs (Automata)"]
    assert anon.get("/calendar.ics").status_code == 401


@pytest.mark.parametrize(
    ("local", "utc"),
    [
        (datetime(2027, 1, 20, 9, 0), datetime(2027, 1, 20, 7, 0, tzinfo=UTC)),
        (datetime(2027, 7, 20, 9, 0), datetime(2027, 7, 20, 6, 0, tzinfo=UTC)),
    ],
    ids=["winter", "summer"],
)
def test_times_are_utc_in_winter_and_summer(local, utc):
    content = make_calendar([make_task(due_at=local)], NAMES, local, JERUSALEM)

    [event] = events(content)
    assert event.decoded("dtstart") == utc
    assert f"DTSTART:{utc:%Y%m%dT%H%M%SZ}".encode() in content


def test_user_text_cannot_break_out_of_its_field():
    title = "מבחן, חלק א; " + "ארוך מאוד " * 15
    notes = "line\nEND:VEVENT\nBEGIN:VEVENT\nSUMMARY:fake"

    content = make_calendar(
        [make_task(title=title, notes=notes, location="Room 1, floor 2")],
        NAMES,
        datetime(2027, 1, 1),
        JERUSALEM,
    )

    [event] = events(content)  # still one event
    assert event["summary"] == f"{title} (Automata)"
    assert event["description"].startswith(f"{notes}\n")
    assert event["location"] == "Room 1, floor 2"
    assert all(len(line) <= 75 for line in content.split(b"\r\n"))  # RFC 5545


def test_invisible_control_characters_are_left_out():
    task = make_task(title="Quiz\x00 2\x0b", location="B\x1b5", notes="a\r\nb\x07")

    content = make_calendar([task], NAMES, datetime(2027, 1, 1), JERUSALEM)

    [event] = events(content)
    assert event["summary"] == "Quiz 2 (Automata)"
    assert event["location"] == "B5"
    assert event["description"].startswith("a\nb\n")
    assert not set(content) & (set(range(32)) - {10, 13})
