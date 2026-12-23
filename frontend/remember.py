"""Staying logged in after a page refresh: the login token in an HttpOnly cookie.

Streamlit forgets everything when the page is loaded again, and a script cannot set
an HttpOnly cookie. So the page hands the browser a ticket, good for one use within a
minute, and the browser trades it at SESSION_PATH for the cookie. The token itself is
never in the page, in a URL, or readable by JavaScript.
"""

import secrets
import time
from typing import Literal, NamedTuple
from urllib.parse import urlsplit

import streamlit as st
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

COOKIE = "planner_session"
SESSION_PATH = "/session"
LIFETIME = 14 * 24 * 60 * 60  # seconds; as long as the backend accepts the token
TICKET_LIFETIME = 60  # seconds


class Ticket(NamedTuple):
    action: Literal["save", "forget"]
    token: str
    expires: float


_tickets: dict[str, Ticket] = {}


def _issue(action: Literal["save", "forget"], token: str) -> str:
    now = time.monotonic()
    for key, ticket in list(_tickets.items()):
        if ticket.expires <= now:
            _tickets.pop(key, None)
    key = secrets.token_urlsafe(32)
    _tickets[key] = Ticket(action, token, now + TICKET_LIFETIME)
    return key


def _same_origin(request: Request) -> bool:
    """Only this site's own pages: another one could log its visitors in as someone else."""
    origin = urlsplit(request.headers.get("origin", ""))
    return origin.netloc == request.headers.get("host")


async def _trade(request: Request) -> Response:
    if not _same_origin(request):
        return Response(status_code=403)
    key = request.headers.get("x-ticket", "")
    ticket = _tickets.pop(key, None)
    if ticket is None or ticket.expires <= time.monotonic():
        return Response(status_code=403)
    response = Response(status_code=204, headers={"Cache-Control": "no-store"})
    # Behind a hosting proxy the request itself arrives over plain HTTP.
    scheme = request.headers.get("x-forwarded-proto", request.url.scheme)
    options = {
        "httponly": True,
        "samesite": "strict",
        "secure": scheme.split(",")[0].strip() == "https",
    }
    if ticket.action == "save":
        response.set_cookie(COOKIE, ticket.token, max_age=LIFETIME, **options)
    elif request.cookies.get(COOKIE) == ticket.token:
        # Not when another tab has logged in since: that login is not ours to end.
        response.delete_cookie(COOKIE, **options)
    return response


routes = [Route(SESSION_PATH, _trade, methods=["POST"])]


def saved_token() -> str | None:
    """The cookie as it was when this page was loaded; later changes do not show here."""
    return st.context.cookies.get(COOKIE)


def save(token: str) -> None:
    st.session_state["ticket"] = _issue("save", token)


def forget(token: str) -> None:
    st.session_state["ticket"] = _issue("forget", token)


def deliver() -> None:
    """Give the browser the waiting ticket, if there is one.

    Always takes one place on the page, so nothing under it moves (see streamlit_app).
    """
    with st.container(key="session-ticket"):
        if ticket := st.session_state.pop("ticket", None):
            st.html(
                f"<script>fetch('{SESSION_PATH}', {{method: 'POST', keepalive: true,"
                f" headers: {{'X-Ticket': '{ticket}'}}}})</script>",
                unsafe_allow_javascript=True,
            )
