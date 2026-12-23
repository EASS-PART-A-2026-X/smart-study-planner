"""The demo account, made by the real script against the real routes."""

import json
from datetime import date, datetime, timedelta

import httpx
import pytest

from app.ai_client import AIClient, get_ai_client
from app.main import app
from scripts.demo_data import TASKS, create
from tests.test_plan import answer_for


@pytest.fixture
def ai():
    """ai(status) sets how the AI service answers: 200 with a plan, or an error."""

    def install(status: int = 200) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if status != 200:
                return httpx.Response(status)
            sent = json.loads(request.content)
            answer = answer_for(sent)
            # The hour studied today is not free any more.
            answer["days"][0]["free_hours"] -= sent["studied_today_hours"]
            return httpx.Response(200, json=answer)

        client = AIClient("http://ai-service", transport=httpx.MockTransport(handler))
        app.dependency_overrides[get_ai_client] = lambda: client

    install()
    return install


def titles(api) -> list[str]:
    return sorted(task["title"] for task in api.get("/tasks").json())


def test_the_demo_has_a_full_week_to_show(anon, ai):
    assert "a weekly plan" in create(anon)
    assert len(anon.get("/courses").json()) == 4
    assert len(anon.get("/tasks").json()) == len(TASKS)
    assert anon.get("/constraints").json()["saved"]
    plan = anon.get("/plan").json()
    assert not plan["outdated"]
    assert plan["days"][0]["date"] == date.today().isoformat()
    assert anon.get("/study/today").json()["minutes"] == 60


def test_the_demo_shows_every_state_worth_showing(anon, ai):
    create(anon)
    tasks = anon.get("/tasks").json()
    assert {"todo", "in_progress", "done"} <= {t["status"] for t in tasks}
    assert len({t["type"] for t in tasks}) == 5
    assert any(t["estimated_hours"] is None for t in tasks)
    now = datetime.now()
    late = [t for t in tasks if datetime.fromisoformat(t["due_at"]) < now]
    assert [t["status"] for t in late] == ["done"]  # nothing starts overdue


def test_running_it_again_changes_nothing(anon, make_client, ai):
    create(anon)
    before = anon.get("/tasks").json()
    assert "nothing to do" in create(make_client())
    assert anon.get("/tasks").json() == before


def test_starting_over_brings_fresh_dates(anon, make_client, ai):
    create(anon)
    course = anon.get("/courses").json()[0]["id"]
    old = f"{date.today() - timedelta(days=20)}T10:00"
    extra = {"title": "Left over", "course_id": course, "type": "homework"}
    anon.post("/tasks", json=extra | {"due_at": old}).raise_for_status()
    assert "is ready" in create(make_client(), start_over=True)
    assert titles(anon) == sorted(task[1] for task in TASKS)
    assert not anon.get("/plan").json()["outdated"]


def test_starting_over_touches_no_other_account(client, make_client, ai):
    course = client.post("/courses", json={"name": "Automata"}).json()["id"]
    mine = {"title": "Mine", "course_id": course, "type": "homework"}
    client.post("/tasks", json=mine | {"due_at": "2027-01-05T10:00"}).raise_for_status()
    demo = make_client()
    create(demo)
    create(make_client(), start_over=True)
    assert titles(client) == ["Mine"]


@pytest.mark.parametrize("status", [500, 503])
def test_without_the_ai_service_there_is_everything_but_a_plan(
    anon, ai, monkeypatch, status
):
    monkeypatch.setattr(AIClient._post.retry, "sleep", lambda seconds: None)
    ai(status)
    assert "no plan" in create(anon)
    assert len(anon.get("/tasks").json()) == len(TASKS)
    assert anon.get("/plan").status_code == 404
