"""Anonymous events: a closed list of fields, only with a key, never in the way."""

import threading
import time
from uuid import UUID

import httpx
import pytest

from app import analytics
from tests.conftest import told

PRIVATE = "Zebra"  # in every text a user can type here


def add_course(client) -> int:
    return client.post("/courses", json={"name": f"{PRIVATE} course"}).json()["id"]


def task(course: int, **fields) -> dict:
    return {
        "course_id": course,
        "title": f"{PRIVATE} title",
        "type": "homework",
        "due_at": "2099-05-04T12:00:00",
        "notes": f"{PRIVATE} notes",
        **fields,
    }


def add_task(client) -> dict:
    response = client.post("/tasks", json=task(add_course(client)))
    assert response.status_code == 201
    return response.json()


def test_each_action_says_only_its_own_fields(make_client, events):
    client = make_client("zebra@example.com")
    saved = add_task(client)
    body = {
        "create": [task(saved["course_id"], title=f"{PRIVATE} new", type="exam")],
        "move": [{"task_id": saved["id"], "due_at": "2099-06-07T10:00:00"}],
    }
    assert client.post("/import/confirm", json=body).status_code == 201
    client.post("/study/start", json={"task_id": saved["id"]})
    assert client.post("/study/stop").status_code == 200

    assert told(events) == [
        ("signed_up", {}),
        ("task_added", {"type": "homework"}),
        ("import_confirmed", {"added": 1, "moved": 1}),
        ("timer_stopped", {}),
    ]


def test_no_event_can_be_tied_to_a_person(make_client, events):
    add_task(make_client("zebra@example.com"))
    for event in events:
        assert set(event) == {"api_key", "event", "distinct_id", "properties"}
        assert UUID(event["distinct_id"]).version == 4
        assert event["properties"]["$process_person_profile"] is False
        assert event["properties"]["$geoip_disable"] is True
    assert len({event["distinct_id"] for event in events}) == len(events) == 2
    assert "zebra" not in str(events).lower()
    assert "2099" not in str(events)


def test_a_type_the_user_named_is_not_sent(client, events):
    body = task(add_course(client), type="other", custom_type=PRIVATE)
    assert client.post("/tasks", json=body).status_code == 201
    assert told(events) == [("task_added", {"type": "other"})]


def test_a_refused_action_is_not_counted(client, events):
    course = add_course(client)
    assert client.post("/tasks", json=task(course, title="")).status_code == 422
    assert client.post("/study/stop").status_code == 409
    twice = {"create": [task(course), task(course)]}
    assert client.post("/import/confirm", json=twice).status_code == 409
    again = {"email": "student@example.com", "password": "correct horse battery"}
    assert client.post("/auth/signup", json=again).status_code == 409
    assert events == []


@pytest.mark.parametrize("key", [None, "", "  "])
def test_without_a_key_nothing_is_sent(client, events, monkeypatch, key):
    if key is None:
        monkeypatch.delenv("POSTHOG_KEY")
    else:
        monkeypatch.setenv("POSTHOG_KEY", key)
    add_task(client)
    assert events == []


def refuse(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("refused", request=request)


@pytest.mark.parametrize(
    ("answer", "said"),
    [(refuse, "ConnectError"), (lambda request: httpx.Response(500), "500")],
)
def test_a_failing_posthog_breaks_nothing(
    client, events, monkeypatch, caplog, answer, said
):
    monkeypatch.setattr(analytics, "transport", httpx.MockTransport(answer))
    course = add_course(client)
    for n in range(10):  # more than may be sent at once: every place is given back
        body = task(course, title=f"{PRIVATE} {n}")
        assert client.post("/tasks", json=body).status_code == 201
    warnings = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert len(warnings) == 10
    assert all(said in line for line in warnings)
    assert "phc_test" not in caplog.text
    assert PRIVATE not in caplog.text


@pytest.mark.parametrize("host", ["not an address", "http://localhost:port"])
def test_a_wrong_address_breaks_nothing(client, events, monkeypatch, host):
    monkeypatch.setenv("POSTHOG_HOST", host)
    monkeypatch.setattr(analytics, "transport", None)
    add_task(client)


def test_a_slow_posthog_holds_nobody_and_drops_the_rest(client, monkeypatch, caplog):
    """Real threads: PostHog does not answer until the end of the test."""
    answer, asked = threading.Event(), []

    def wait(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        answer.wait(10)
        return httpx.Response(200)

    monkeypatch.setenv("POSTHOG_KEY", "phc_test")
    monkeypatch.setattr(analytics, "transport", httpx.MockTransport(wait))
    before = set(threading.enumerate())
    course = add_course(client)
    start = time.monotonic()
    try:
        for n in range(9):
            body = task(course, title=f"{PRIVATE} {n}")
            assert client.post("/tasks", json=body).status_code == 201
        assert time.monotonic() - start < 5
        assert caplog.text.count("event dropped") == 1
    finally:
        answer.set()
        for thread in set(threading.enumerate()) - before:
            thread.join(5)
    assert len(asked) == 8
