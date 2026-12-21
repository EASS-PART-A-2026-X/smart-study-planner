"""The study timer, and how study time reaches the plan."""

import json
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import select

from app.main import app
from app.models import StudyPlan, StudySession
from app.study import get_now
from tests.test_plan import (  # noqa: F401 (fixtures)
    LIMITS,
    add_course,
    add_task,
    fake_ai,
    good,
    no_backoff,
    ready,
    today,
)

START = datetime(2026, 11, 1, 10, 0)  # test_plan's fixed Sunday


@pytest.fixture(autouse=True)
def clock():
    """clock(minutes) moves the time to that many minutes after START."""

    def move(minutes: float) -> None:
        app.dependency_overrides[get_now] = lambda: START + timedelta(minutes=minutes)

    move(0)
    return move


@pytest.fixture
def task(client) -> int:
    return add_task(client, add_course(client))["id"]


def study(client, clock, task_id: int, start: int, minutes: int) -> dict:
    """Run the timer on a task for some minutes, `start` minutes after START."""
    clock(start)
    begun = client.post("/study/start", json={"task_id": task_id})
    assert begun.status_code == 201, begun.text
    clock(start + minutes)
    done = client.post("/study/stop")
    assert done.status_code == 200, done.text
    return done.json()


def test_the_timer_saves_whole_minutes_on_the_task(client, clock, task):
    begun = client.post("/study/start", json={"task_id": task}).json()
    assert begun == {
        "id": begun["id"],
        "task_id": task,
        "title": "Sheet 3",
        "course": "Algorithms",
        "started_at": "2026-11-01T10:00:00",
        "minutes": None,
    }
    clock(5)
    now = client.get("/study/today").json()
    assert now == {"running": begun, "minutes": 0, "tasks": []}

    clock(45.9)
    assert client.post("/study/stop").json() == begun | {"minutes": 45}

    assert client.get(f"/tasks/{task}").json()["studied_minutes"] == 45
    [group] = client.get("/tasks/by-course").json()
    assert group["tasks"][0]["studied_minutes"] == 45
    assert client.get("/study/today").json() == {
        "running": None,
        "minutes": 45,
        "tasks": [
            {"task_id": task, "title": "Sheet 3", "course": "Algorithms", "minutes": 45}
        ],
    }


def test_sessions_add_up_and_today_counts_only_today(client, clock, task):
    other = add_task(client, client.get("/courses").json()[0]["id"], title="B")["id"]
    study(client, clock, task, 0, 60)
    study(client, clock, task, 13 * 60 + 50, 30)  # 23:50 to 00:20: Sunday's
    study(client, clock, task, 24 * 60, 20)  # Monday
    study(client, clock, other, 25 * 60, 50)

    tasks = {t["id"]: t["studied_minutes"] for t in client.get("/tasks").json()}
    assert tasks == {task: 110, other: 50}
    monday = client.get("/study/today").json()
    assert monday["minutes"] == 70
    assert [(t["task_id"], t["minutes"]) for t in monday["tasks"]] == [
        (other, 50),
        (task, 20),
    ]
    history = client.get(f"/tasks/{task}/sessions").json()
    assert [s["minutes"] for s in history] == [20, 30, 60]  # the latest first


def test_only_one_timer_runs(client, clock, task, session):
    client.post("/study/start", json={"task_id": task})

    second = client.post("/study/start", json={"task_id": task})

    assert second.status_code == 409
    assert "already running" in second.json()["detail"]
    assert len(client.get(f"/tasks/{task}/sessions").json()) == 1
    # The database refuses it too, whatever the route checks.
    row = session.exec(select(StudySession)).one()
    session.add(StudySession(user_id=row.user_id, task_id=task, started_at=START))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_two_users_can_study_at_once(client, make_client, task):
    other = make_client("other@example.com")
    theirs = add_task(other, add_course(other))["id"]

    assert client.post("/study/start", json={"task_id": task}).status_code == 201
    assert other.post("/study/start", json={"task_id": theirs}).status_code == 201


def test_stopping_without_a_timer_is_409(client):
    assert client.post("/study/stop").status_code == 409


def test_a_forgotten_timer_asks_how_long(client, clock, task):
    client.post("/study/start", json={"task_id": task})
    clock(14 * 60)

    forgotten = client.post("/study/stop")

    assert forgotten.status_code == 409
    assert "more than 12 hours" in forgotten.json()["detail"]
    assert client.get("/study/today").json()["running"] is not None  # still there
    fixed = client.post("/study/stop", json={"minutes": 90})
    assert fixed.json()["minutes"] == 90


def test_a_length_can_be_shortened_but_not_invented(client, clock, task):
    client.post("/study/start", json={"task_id": task})
    clock(30)

    assert client.post("/study/stop", json={"minutes": 31}).status_code == 409
    assert client.post("/study/stop", json={"minutes": -1}).status_code == 422
    assert client.post("/study/stop", json={"minutes": 20}).json()["minutes"] == 20


def test_a_clock_that_goes_back_saves_no_negative_time(client, clock, task):
    client.post("/study/start", json={"task_id": task})
    clock(-60)  # the autumn change to winter time

    assert client.post("/study/stop").json()["minutes"] == 0


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param({"status": "done"}, id="done"),
        pytest.param({"type": "exam", "due_at": "2026-01-01T09:00"}, id="past-exam"),
    ],
)
def test_a_finished_task_has_no_timer(client, fields):
    finished = add_task(client, add_course(client), **fields)["id"]

    assert client.post("/study/start", json={"task_id": finished}).status_code == 409


def test_study_time_can_be_added_without_the_timer(client, clock, task):
    running = client.post("/study/start", json={"task_id": task}).json()
    clock(90)
    added = client.post("/study/sessions", json={"task_id": task, "minutes": 75})
    assert added.status_code == 201
    assert added.json() == {
        "id": added.json()["id"],
        "task_id": task,
        "title": "Sheet 3",
        "course": "Algorithms",
        "started_at": "2026-11-01T11:30:00",
        "minutes": 75,
    }
    now = client.get("/study/today").json()
    assert (now["running"], now["minutes"]) == (running, 75)  # the timer goes on
    assert client.get(f"/tasks/{task}").json()["studied_minutes"] == 75


def test_study_time_can_be_added_to_a_finished_task(client, task):
    client.patch(f"/tasks/{task}", json={"status": "done"})
    body = {"task_id": task, "minutes": 30}
    assert client.post("/study/sessions", json=body).status_code == 201


@pytest.mark.parametrize("minutes", [0, -5, 721, None, 1.5])
def test_added_study_time_must_be_a_real_length(client, task, minutes):
    body = {"task_id": task, "minutes": minutes}
    assert client.post("/study/sessions", json=body).status_code == 422
    assert client.get("/study/today").json()["minutes"] == 0


def test_a_session_can_be_deleted_running_or_not(client, clock, task):
    saved = study(client, clock, task, 0, 30)
    running = client.post("/study/start", json={"task_id": task}).json()

    for row in (saved, running):
        assert client.delete(f"/study/sessions/{row['id']}").status_code == 204

    assert client.get("/study/today").json()["running"] is None
    assert client.get(f"/tasks/{task}").json()["studied_minutes"] == 0


def test_deleting_a_task_deletes_its_sessions_only(client, clock, task, session):
    other = add_task(client, client.get("/courses").json()[0]["id"], title="B")["id"]
    study(client, clock, task, 0, 30)
    study(client, clock, other, 60, 15)

    assert client.delete(f"/tasks/{task}").status_code == 204

    assert client.get("/study/today").json()["minutes"] == 15
    assert [row.task_id for row in session.exec(select(StudySession))] == [other]


def test_study_time_is_private(client, clock, task, make_client, anon):
    saved = study(client, clock, task, 0, 30)
    other = make_client("other@example.com")

    assert other.post("/study/start", json={"task_id": task}).status_code == 404
    assert other.get(f"/tasks/{task}/sessions").status_code == 404
    body = {"task_id": task, "minutes": 5}
    assert other.post("/study/sessions", json=body).status_code == 404
    assert anon.post("/study/sessions", json=body).status_code == 401
    assert other.delete(f"/study/sessions/{saved['id']}").status_code == 404
    assert other.get("/study/today").json()["minutes"] == 0
    assert anon.get("/study/today").status_code == 401
    assert anon.post("/study/start", json={"task_id": task}).status_code == 401


# ---- The plan ----


def test_a_plan_is_sent_the_study_time(ready, clock, fake_ai):  # noqa: F811
    task_id = ready.get("/tasks").json()[0]["id"]
    study(ready, clock, task_id, -24 * 60, 30)  # Saturday
    study(ready, clock, task_id, 0, 60)

    def answer(request):
        body = json.loads(good(request).content)
        body["days"][0] |= {"free_hours": 1}  # 2 h minus the hour studied today
        return type(good(request))(200, json=body)

    calls = fake_ai(answer)
    response = ready.post("/plan")

    assert response.status_code == 200, response.text
    sent = json.loads(calls[0].content)
    assert sent["tasks"][0]["estimated_hours"] == 3
    assert sent["tasks"][0]["studied_hours"] == 1.5
    assert sent["studied_today_hours"] == 1


def test_an_answer_that_ignores_todays_study_time_is_refused(ready, clock, fake_ai):  # noqa: F811
    study(ready, clock, ready.get("/tasks").json()[0]["id"], 0, 10)
    fake_ai(good)  # says all 2 hours of today are still free

    assert ready.post("/plan").status_code == 502


def test_studying_does_not_make_the_plan_outdated(ready, clock, fake_ai, session):  # noqa: F811
    fake_ai(good)
    ready.post("/plan")
    study(ready, clock, ready.get("/tasks").json()[0]["id"], 0, 60)
    assert ready.get("/plan").json()["outdated"] is False

    # A plan saved before the timer existed has no study fields at all.
    row = session.exec(select(StudyPlan)).one()
    old = json.loads(json.dumps(row.request))
    del old["studied_today_hours"], old["tasks"][0]["studied_hours"]
    row.request = old
    session.add(row)
    session.commit()
    assert ready.get("/plan").json()["outdated"] is False
    assert date.fromisoformat(old["start_date"]) == START.date()
