import json
from collections.abc import Callable, Iterator

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app import analytics
from app.db import get_session
from app.main import app

PASSWORD = "correct horse battery"


@pytest.fixture(autouse=True)
def no_analytics(monkeypatch: pytest.MonkeyPatch) -> None:
    """A key on the developer's computer must not make the tests send events."""
    monkeypatch.delenv("POSTHOG_KEY", raising=False)
    monkeypatch.delenv("POSTHOG_HOST", raising=False)


class Now:
    """In place of Thread: runs the work at once, so a test can read the result."""

    def __init__(self, target, args, daemon):
        self.start = lambda: target(*args)


@pytest.fixture
def events(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """The bodies PostHog would get, with a key set."""
    sent = []

    def posthog(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://eu.i.posthog.com/i/v0/e/"
        sent.append(json.loads(request.content))
        return httpx.Response(200)

    monkeypatch.setenv("POSTHOG_KEY", "phc_test")
    monkeypatch.setattr(analytics, "transport", httpx.MockTransport(posthog))
    monkeypatch.setattr(analytics, "Thread", Now)
    return sent


def told(events: list[dict]) -> list[tuple[str, dict]]:
    """Each event's name and what it says, without the two privacy switches."""
    return [
        (
            event["event"],
            {k: v for k, v in event["properties"].items() if not k.startswith("$")},
        )
        for event in events
    ]


@pytest.fixture
def session() -> Iterator[Session]:
    # One in-memory database per test. StaticPool keeps a single connection,
    # otherwise every connection would see its own empty database.
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def log_in(client: TestClient, email: str) -> TestClient:
    """Sign up, log in, and send the token with every later request of this client."""
    assert (
        client.post(
            "/auth/signup", json={"email": email, "password": PASSWORD}
        ).status_code
        == 201
    )
    token = client.post(
        "/auth/login", json={"email": email, "password": PASSWORD}
    ).json()["access_token"]
    client.headers["Authorization"] = f"Bearer {token}"
    return client


@pytest.fixture
def make_client(session: Session) -> Iterator[Callable[..., TestClient]]:
    """make_client() is a stranger; make_client("a@b.com") is a logged-in user."""
    app.dependency_overrides[get_session] = lambda: session

    def make(email: str | None = None) -> TestClient:
        client = TestClient(
            app
        )  # without `with`, the lifespan (and the real file) is never used
        return log_in(client, email) if email else client

    yield make
    app.dependency_overrides.clear()


@pytest.fixture
def client(make_client) -> TestClient:
    """A logged-in student; most tests need nothing more."""
    return make_client("student@example.com")


@pytest.fixture
def anon(make_client) -> TestClient:
    """A visitor who has not logged in."""
    return make_client()
