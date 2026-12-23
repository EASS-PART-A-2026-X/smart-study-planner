"""The login cookie: who gets it, what protects it, and what a page load does with it."""

# ruff: noqa: F811 (tests take the imported fixture `backend` by its name)

import asyncio
from types import SimpleNamespace

import httpx
import pytest
from starlette.applications import Starlette

import remember
from tests.test_app import (  # noqa: F401 (backend is a fixture)
    APP,
    ME,
    TOKEN,
    AppTest,
    backend,
    logged_in,
)

SITE = "http://planner.test"


@pytest.fixture(autouse=True)
def no_old_tickets():
    remember._tickets.clear()


class InProcess(httpx.BaseTransport):
    """Calls the route without a server."""

    app = httpx.ASGITransport(Starlette(routes=remember.routes))

    def handle_request(self, request):
        async def call():
            answer = await self.app.handle_async_request(request)
            body = await answer.aread()
            return httpx.Response(
                answer.status_code, headers=answer.headers, content=body
            )

        return asyncio.run(call())


@pytest.fixture
def browser():
    with httpx.Client(transport=InProcess(), base_url=SITE) as client:
        yield client


def trade(browser, ticket, **headers):
    sent = {"Origin": str(browser.base_url).rstrip("/"), "X-Ticket": ticket}
    changed = {k.replace("_", "-"): v for k, v in headers.items()}
    return browser.post(remember.SESSION_PATH, headers=sent | changed)


# ---- The route ----


def test_a_ticket_becomes_a_cookie_that_scripts_cannot_read(browser):
    answer = trade(browser, remember._issue("save", TOKEN))
    assert answer.status_code == 204
    assert browser.cookies[remember.COOKIE] == TOKEN
    cookie = answer.headers["set-cookie"].lower()
    parts = {part.strip() for part in cookie.split(";")}
    assert {"httponly", "samesite=strict", "path=/", "max-age=1209600"} <= parts
    assert "secure" not in parts  # plain http, as on this computer
    assert TOKEN not in answer.text


@pytest.mark.parametrize("proto", ["https", "https,http"])
def test_over_https_the_cookie_is_secure(browser, proto):
    ticket = remember._issue("save", TOKEN)
    answer = trade(browser, ticket, X_Forwarded_Proto=proto)
    assert "; secure" in answer.headers["set-cookie"].lower()


def test_a_ticket_works_once(browser):
    ticket = remember._issue("save", TOKEN)
    assert trade(browser, ticket).status_code == 204
    again = trade(browser, ticket)
    assert again.status_code == 403
    assert "set-cookie" not in again.headers


@pytest.mark.parametrize("ticket", ["", "made-up", TOKEN])
def test_an_unknown_ticket_is_refused(browser, ticket):
    remember._issue("save", TOKEN)
    answer = trade(browser, ticket)
    assert answer.status_code == 403
    assert "set-cookie" not in answer.headers


def test_a_ticket_expires_and_is_then_dropped(browser, monkeypatch):
    now = 1000.0
    monkeypatch.setattr(remember, "time", SimpleNamespace(monotonic=lambda: now))
    late, unused = (remember._issue("save", TOKEN) for _ in range(2))
    now += remember.TICKET_LIFETIME
    assert trade(browser, late).status_code == 403
    fresh = remember._issue("save", TOKEN)
    assert unused not in remember._tickets
    assert trade(browser, fresh).status_code == 204


@pytest.mark.parametrize(
    "origin",
    ["https://evil.test", "http://planner.test.evil.test", "http://planner.test:81"]
    + ["null", ""],
)
def test_another_site_cannot_log_its_visitors_in(browser, origin):
    ticket = remember._issue("save", TOKEN)
    answer = trade(browser, ticket, Origin=origin)
    assert answer.status_code == 403
    assert "set-cookie" not in answer.headers


def test_a_link_cannot_use_a_ticket(browser):
    assert browser.get(remember.SESSION_PATH).status_code == 405


def test_logging_out_removes_the_cookie(browser):
    trade(browser, remember._issue("save", TOKEN))
    assert trade(browser, remember._issue("forget", TOKEN)).status_code == 204
    assert remember.COOKIE not in browser.cookies


def test_logging_out_leaves_a_newer_login_from_another_tab(browser):
    trade(browser, remember._issue("save", "newer"))
    answer = trade(browser, remember._issue("forget", TOKEN))
    assert "set-cookie" not in answer.headers
    assert browser.cookies[remember.COOKIE] == "newer"


# ---- The page ----


def tickets() -> list[tuple[str, str]]:
    return [(t.action, t.token) for t in remember._tickets.values()]


def scripts(at) -> list[str]:
    return [h.proto.body for h in at.get("html") if "<script>" in h.proto.body]


def reloaded(backend, monkeypatch, me: httpx.Response | Exception) -> AppTest:
    """A new page load in a browser that has the cookie."""
    monkeypatch.setattr(remember, "saved_token", lambda: TOKEN)
    asked = backend.get("/auth/me")
    if isinstance(me, Exception):
        asked.mock(side_effect=me)
    else:
        asked.mock(return_value=me)
    for path in ("/courses", "/tasks"):
        backend.get(path).mock(return_value=httpx.Response(200, json=[]))
    return AppTest.from_file(APP, default_timeout=30).run()


@pytest.mark.parametrize(
    "language, log_out", [("en", "Log out"), ("he", "התנתקות")], ids=["en", "he"]
)
def test_a_refresh_continues_the_login(backend, monkeypatch, language, log_out):
    me = httpx.Response(200, json=ME | {"language": language})
    at = reloaded(backend, monkeypatch, me)
    assert not at.exception
    assert at.button(key="log-out").label == log_out
    assert at.session_state["email"] == ME["email"]
    sent = [c.request.headers["Authorization"] for c in backend.calls]
    assert sent and set(sent) == {f"Bearer {TOKEN}"}
    at.run()
    assert backend.get("/auth/me").call_count == 1  # asked once per page load


def test_an_expired_login_returns_to_the_landing_screen(backend, monkeypatch):
    refused = httpx.Response(401, json={"detail": "Not logged in"})
    at = reloaded(backend, monkeypatch, refused)
    assert [b.label for b in at.button] == ["Log in", "Sign up"]
    assert any("session has ended" in h.proto.body for h in at.get("html"))
    assert tickets() == [("forget", TOKEN)]
    at.run()
    assert backend.get("/auth/me").call_count == 1


def test_a_backend_that_is_down_does_not_cost_the_login(backend, monkeypatch):
    at = reloaded(backend, monkeypatch, httpx.ConnectError("down"))
    assert not at.exception
    assert at.button(key="go-login")
    assert any("notice" in h.proto.body for h in at.get("html"))
    assert tickets() == []
    backend.get("/auth/me").mock(return_value=httpx.Response(200, json=ME))
    at.run()
    assert at.button(key="log-out")


def test_logging_in_hands_over_a_ticket_and_never_the_token(backend):
    login = httpx.Response(200, json={"access_token": TOKEN})
    backend.post("/auth/login").mock(return_value=login)
    backend.get("/auth/me").mock(return_value=httpx.Response(200, json=ME))
    for path in ("/courses", "/tasks"):
        backend.get(path).mock(return_value=httpx.Response(200, json=[]))
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert scripts(at) == []
    at.button(key="go-login").click().run()
    at.text_input(key="auth-email").input(ME["email"])
    at.text_input(key="auth-password").input("a long password")
    at.button(key="auth-submit").click().run()
    assert tickets() == [("save", TOKEN)]
    (script,) = scripts(at)
    assert next(iter(remember._tickets)) in script
    assert TOKEN not in script
    at.run()
    assert scripts(at) == []  # used once, not on every run


def test_logging_out_is_not_undone_by_the_cookie_of_this_page(backend, monkeypatch):
    monkeypatch.setattr(remember, "saved_token", lambda: TOKEN)
    backend.get("/auth/me").mock(return_value=httpx.Response(200, json=ME))
    revoked = backend.post("/auth/logout").mock(return_value=httpx.Response(204))
    at = logged_in(backend, [])
    at.button(key="log-out").click().run()
    assert at.button(key="go-login")
    assert revoked.call_count == 1
    assert tickets() == [("forget", TOKEN)]
    at.run()
    assert at.button(key="go-login")
