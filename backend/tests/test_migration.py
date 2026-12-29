"""An older database, made before users had a language, keeps working and keeps its data."""

import sqlite3
from contextlib import closing

from fastapi.testclient import TestClient

from app import db
from app.auth import hash_password
from app.main import app
from tests.conftest import PASSWORD, log_in


def test_old_database_gains_the_language_column(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    # The user table exactly as it was before the language column existed.
    # closing(): sqlite3's own `with` commits but does not close the connection.
    with closing(sqlite3.connect(path)) as old, old:
        old.execute(
            'CREATE TABLE "user" (id INTEGER PRIMARY KEY, email VARCHAR NOT NULL UNIQUE,'
            " password_hash VARCHAR NOT NULL)"
        )
        old.execute(
            'INSERT INTO "user" (email, password_hash) VALUES (?, ?)',
            ("kept@example.com", hash_password(PASSWORD)),
        )
    monkeypatch.setattr(db, "engine", db.make_engine(f"sqlite:///{path}"))

    with TestClient(app) as client:  # the lifespan runs create_db_and_tables
        # The user from before the change can still log in and read their language.
        old_user = {"email": "kept@example.com", "password": PASSWORD}
        response = client.post("/auth/login", json=old_user)
        assert response.status_code == 200, response.text
        headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
        assert client.get("/auth/me", headers=headers).json()["language"] == "en"
        changed = client.patch("/auth/me", json={"language": "he"}, headers=headers)
        assert changed.json()["language"] == "he"

    with closing(sqlite3.connect(path)) as conn:
        columns = [row[1] for row in conn.execute('PRAGMA table_info("user")')]
        kept = conn.execute(
            "SELECT language FROM \"user\" WHERE email = 'kept@example.com'"
        ).fetchone()
    assert columns.count("language") == 1
    assert kept == ("he",)  # the existing user is kept, and the change was saved


def test_starting_twice_does_not_add_the_column_again(tmp_path, monkeypatch):
    monkeypatch.setattr(
        db, "engine", db.make_engine(f"sqlite:///{tmp_path / 'new.db'}")
    )
    db.create_db_and_tables()
    db.create_db_and_tables()  # a restart must not fail with "duplicate column"
    db.engine.dispose()


def test_older_tasks_keep_the_event_names_they_were_exported_with(
    tmp_path, monkeypatch
):
    path = tmp_path / "old.db"
    monkeypatch.setattr(db, "engine", db.make_engine(f"sqlite:///{path}"))
    with TestClient(app) as client:
        log_in(client, "kept@example.com")
        course = client.post("/courses", json={"name": "Automata"}).json()["id"]
        body = {"course_id": course, "type": "exam", "due_at": "2099-01-20T09:00:00"}
        for title in ("Old", "Older"):
            client.post("/tasks", json=body | {"title": title})
        token = client.headers["Authorization"]
    # Back to the table as it was before the column.
    with closing(sqlite3.connect(path)) as old, old:
        old.execute("ALTER TABLE task DROP COLUMN calendar_id")
        old.execute("ALTER TABLE task DROP COLUMN custom_type")

    def names() -> list[str]:
        with TestClient(app) as client:
            client.headers["Authorization"] = token
            if len(client.get("/tasks").json()) == 2:
                own = {"title": "New", "type": "other", "custom_type": "Lab report"}
                assert client.post("/tasks", json=body | own).status_code == 201
            lines = client.get("/calendar.ics").text.splitlines()
        return [line for line in lines if line.startswith("UID:")]

    first = names()
    assert first[:2] == [f"UID:task-{n}@smart-study-planner" for n in (1, 2)]
    assert len(first[2]) > 40  # a new task gets a random one
    assert names() == first  # and a restart changes nothing
