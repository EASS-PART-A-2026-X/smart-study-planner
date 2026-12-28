"""A provider that refuses, breaks or recovers, over real HTTP and through its own SDK.

Nothing leaves this computer: a small server here is the provider, and the keys are
made up. What is counted is the requests that the provider would really get.
"""

import json
import logging
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from pydantic_ai import models

from app.agent import plan_agent
from app.changes import change_agent
from app.planner import make_plan
from app.reader import reader_agent
from tests.factories import body, request, task

# As Groq words it, with the account in the message. None of it may reach the logs.
LIMIT = {
    "error": {
        "message": "Rate limit reached in organization `org_private` on requests per day",
        "type": "requests",
        "code": "rate_limit_exceeded",
    }
}
TASKS = [task(1, "2026-11-04", 3, title="Secret sheet")]
WEEKLY = {"weekly_hours": {"monday": 2}, "blocked_dates": []}
ROUTES = {
    "/plan": (plan_agent, body(tasks=TASKS)),
    "/extract": (
        reader_agent,
        {"text": "Secret homework is due on 10.1", "written_on": "2027-01-03"},
    ),
    "/suggest-change": (
        change_agent,
        {"text": "Secret trip tomorrow", "today": "2027-01-03", "constraints": WEEKLY},
    ),
}
ANSWERS = {
    "/extract": {
        "items": [
            {
                "quote": "Secret homework is due on 10.1",
                "title": "Homework",
                "type": "homework",
                "date": {"kind": "calendar", "day": 10, "month": 1},
            }
        ]
    },
    "/suggest-change": {
        "changes": [
            {
                "quote": "trip tomorrow",
                "kind": "block",
                "first": {"kind": "in_days", "days": 1},
            }
        ],
        "not_covered": False,
    },
    "/plan": {
        "days": [
            {"date": str(day.date), "blocks": [b.model_dump() for b in day.blocks]}
            for day in make_plan(request(tasks=TASKS)).days
        ]
    },
}


def completion(output: dict) -> dict:
    function = {"name": "final_result", "arguments": json.dumps(output)}
    call = {"id": "call_1", "type": "function", "function": function}
    message = {"role": "assistant", "content": None, "tool_calls": [call]}
    return {
        "id": "x",
        "object": "chat.completion",
        "created": 0,
        "model": "m",
        "choices": [{"index": 0, "finish_reason": "tool_calls", "message": message}],
        "usage": {"prompt_tokens": 90, "completion_tokens": 10, "total_tokens": 100},
    }


@pytest.fixture
def provider(monkeypatch):
    """The answers to give in turn, as (status, headers, body), and what was asked."""
    answers, asked = [], []

    class Provider(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            asked.append(self.path)
            status, headers, answer = answers.pop(0)
            sent = json.dumps(answer).encode()
            self.send_response(status)
            for name, value in {"Content-Length": len(sent), **headers}.items():
                self.send_header(name, str(value))
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(sent)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", True)  # to this server only
    monkeypatch.setenv("GROQ_API_KEY", "made-up")
    monkeypatch.setenv("GROQ_BASE_URL", address)
    monkeypatch.setenv("OLLAMA_BASE_URL", f"{address}/v1")
    yield answers, asked
    server.shutdown()
    server.server_close()


def ask(client, monkeypatch, route: str, model: str) -> tuple[dict, str | None]:
    agent, sent = ROUTES[route]
    monkeypatch.setattr(agent, "model", model)  # as AI_MODEL sets it
    response = client.post(route, json=sent)
    assert response.status_code == 200, response.text
    answer = response.json()
    return answer, answer.get("failure_reason") or answer.get("fallback_reason")


# Groq's own client, and the OpenAI client that every compatible provider uses.
PROVIDERS = ["groq:openai/gpt-oss-120b", "ollama:some-model"]


@pytest.mark.parametrize("retry_after", ["20", "864", None])
@pytest.mark.parametrize("model", PROVIDERS)
@pytest.mark.parametrize("route", ROUTES)
def test_a_used_up_limit_is_said_at_once_and_asked_once(
    client, provider, monkeypatch, caplog, route, model, retry_after
):
    answers, asked = provider
    headers = {"Retry-After": retry_after} if retry_after else {}
    answers += [(429, headers, LIMIT)] * 3
    caplog.set_level(logging.DEBUG, logger="ai-service")
    start = time.monotonic()

    answer, reason = ask(client, monkeypatch, route, model)

    assert reason == "limit_reached"
    assert len(asked) == 1
    assert time.monotonic() - start < 15  # it did not wait 20 seconds
    assert not answer.get("items") and not answer.get("changes")
    logged = " ".join(r.getMessage() for r in caplog.records if r.name == "ai-service")
    assert "status=429 code=rate_limit_exceeded" in logged
    assert "reason=limit_reached" in logged
    for private in ("org_private", "Secret", "made-up"):
        assert private not in logged


@pytest.mark.parametrize("route", ROUTES)
def test_it_works_again_once_the_limit_is_gone(client, provider, monkeypatch, route):
    answers, asked = provider
    answers += [(429, {}, LIMIT), (200, {}, completion(ANSWERS[route]))]

    _, before = ask(client, monkeypatch, route, PROVIDERS[0])
    answer, after = ask(client, monkeypatch, route, PROVIDERS[0])

    assert (before, after) == ("limit_reached", None)
    assert len(asked) == 2
    assert answer.get("items") or answer.get("changes") or answer["source"] == "model"


def test_a_limit_in_the_middle_of_a_plan_gives_the_baseline(
    client, provider, monkeypatch
):
    answers, asked = provider
    call = completion({})
    function = {"name": "week_overview", "arguments": "{}"}
    call["choices"][0]["message"]["tool_calls"][0]["function"] = function
    answers += [(200, {}, call), (429, {"Retry-After": "864"}, LIMIT)]

    plan, reason = ask(client, monkeypatch, "/plan", PROVIDERS[0])

    assert reason == "limit_reached"
    assert len(asked) == 2
    baseline = make_plan(request(tasks=TASKS)).model_dump(mode="json")
    assert plan == baseline | {"fallback_reason": "limit_reached"}


@pytest.mark.parametrize("model", PROVIDERS)
def test_a_failure_of_a_moment_is_still_tried_again(
    client, provider, monkeypatch, model
):
    answers, asked = provider
    answers += [
        (500, {"Retry-After-Ms": "10"}, {"error": {"message": "oops"}}),
        (200, {}, completion(ANSWERS["/extract"])),
    ]

    answer, reason = ask(client, monkeypatch, "/extract", model)

    assert reason is None
    assert answer["items"][0]["date"] == "2027-01-10"
    assert len(asked) == 2


@pytest.mark.parametrize("model", ["groq:some-model", "nobody:some-model"])
def test_a_missing_key_or_unknown_provider_is_a_setup_problem(
    client, monkeypatch, model
):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    _, reason = ask(client, monkeypatch, "/extract", model)

    assert reason == "not_configured"
