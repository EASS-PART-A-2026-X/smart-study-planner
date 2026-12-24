"""The saved view and filters: kept per user, and safe when they are out of date."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlmodel import Session

from app import db
from app.main import app
from app.models import TaskView
from tests.conftest import log_in

DEFAULT = {"view": "urgency", "course_ids": [], "types": []}


def course(client, name="Automata") -> int:
    return client.post("/courses", json={"name": name}).json()["id"]


def save(client, **fields) -> dict:
    response = client.put("/task-view", json=DEFAULT | fields)
    assert response.status_code == 200, response.text
    return response.json()


def test_it_is_kept_and_replaced(client):
    assert client.get("/task-view").json() == DEFAULT
    chosen = {
        "view": "course",
        "course_ids": [course(client)],
        "types": ["exam", "project"],
    }
    assert save(client, **chosen) == chosen
    assert client.get("/task-view").json() == chosen
    save(client, view="course")
    assert client.get("/task-view").json() == DEFAULT | {"view": "course"}


def test_it_survives_a_restart_and_a_new_login(tmp_path, monkeypatch):
    engine = db.make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setattr(db, "engine", engine)
    with TestClient(app) as client:
        log_in(client, "student@example.com")
        chosen = save(client, view="course", course_ids=[course(client)])
        client.post("/auth/logout")
    with TestClient(app) as client:
        body = {"email": "student@example.com", "password": "correct horse battery"}
        token = client.post("/auth/login", json=body).json()["access_token"]
        client.headers["Authorization"] = f"Bearer {token}"
        assert client.get("/task-view").json() == chosen


def test_users_do_not_see_or_change_each_other(client, make_client, anon):
    mine = course(client)
    save(client, view="course", course_ids=[mine], types=["exam"])
    other = make_client("other@example.com")

    assert other.get("/task-view").json() == DEFAULT
    # Someone else's course is left out exactly like one that does not exist.
    assert save(other, course_ids=[mine, 999]) == DEFAULT
    assert client.get("/task-view").json()["course_ids"] == [mine]
    assert anon.get("/task-view").status_code == 401
    assert anon.put("/task-view", json=DEFAULT).status_code == 401


def test_a_deleted_course_leaves_and_its_id_does_not_come_back(client):
    first, last = course(client), course(client, "Logic")
    save(client, course_ids=[first, last])
    assert client.delete(f"/courses/{last}").status_code == 204
    assert client.get("/task-view").json()["course_ids"] == [first]

    assert course(client, "Statistics") == last  # SQLite gives the id again
    assert client.get("/task-view").json()["course_ids"] == [first]


@pytest.mark.parametrize(
    ("view", "courses", "types", "expected"),
    [
        ("calendar", "[]", '["exam", "party"]', {"types": ["exam"]}),
        ("course", '[999, "1", null, true]', "{}", {"view": "course"}),
        ("", "null", '"exam"', {}),
    ],
)
def test_values_from_another_version_are_dropped(
    client, session: Session, view, courses, types, expected
):
    course(client)  # id 1, which "1" and true must not match
    user = client.get("/auth/me").json()["id"]
    session.connection().execute(
        text("INSERT INTO taskview VALUES (:user, :view, :courses, :types)"),
        {"user": user, "view": view, "courses": courses, "types": types},
    )
    session.expire_all()
    assert client.get("/task-view").json() == DEFAULT | expected
    # And they do not stand in the way of a new choice, or of deleting a course.
    assert client.delete("/courses/1").status_code == 204
    assert save(client, view="course")["view"] == "course"


@pytest.mark.parametrize(
    "wrong",
    [{"view": "calendar"}, {"types": ["party"]}, {"course_ids": ["x"]}, {"text": "q"}],
)
def test_a_wrong_request_is_refused(client, wrong):
    assert client.put("/task-view", json=DEFAULT | wrong).status_code == 422
    assert client.get("/task-view").json() == DEFAULT


def test_the_table_has_the_expected_columns():
    # The raw INSERT above depends on their order.
    assert list(TaskView.__table__.columns.keys()) == [
        "user_id",
        "view",
        "course_ids",
        "types",
    ]
