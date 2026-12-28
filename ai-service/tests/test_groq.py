"""What really goes to Groq and back, through its own client. No network: a fake
transport answers, with the errors that Groq gave on 2026-12-28."""

import json

import httpx
import pytest
from pydantic_ai import models
from pydantic_ai.models.groq import GroqModel
from pydantic_ai.providers.groq import GroqProvider

from app.reader import reader_agent

TEXT = "Homework 4 for Algorithms is due on 10 January 2027 at 23:59."
ITEM = {
    "quote": TEXT,
    "title": "Homework 4",
    "type": "homework",
    "course_id": 1,
    "date": {"kind": "calendar", "day": 10, "month": 1, "year": 2027},
    "time": "23:59",
}
UNREADABLE = {
    "error": {
        "message": "Parsing failed.",
        "type": "invalid_request_error",
        "code": "output_parse_failed",
        "failed_generation": "We need to infer the structure",
    }
}


def answered(output: dict) -> httpx.Response:
    function = {"name": "final_result", "arguments": json.dumps(output)}
    call = {"id": "call_1", "type": "function", "function": function}
    message = {"role": "assistant", "content": None, "tool_calls": [call]}
    choice = {"index": 0, "finish_reason": "tool_calls", "message": message}
    body = {"id": "x", "object": "chat.completion", "created": 0, "model": "m"}
    usage = {"prompt_tokens": 900, "completion_tokens": 100, "total_tokens": 1000}
    return httpx.Response(200, json=body | {"choices": [choice], "usage": usage})


@pytest.fixture
def extract(client, monkeypatch):
    """POST /extract with Groq answering in turn; also returns what it was sent."""
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", True)  # to the fake transport

    def ask(*answers: httpx.Response) -> tuple[dict, list[dict]]:
        left, sent = list(answers), []

        def groq(request: httpx.Request) -> httpx.Response:
            sent.append(json.loads(request.content))
            return left.pop(0)

        http = httpx.AsyncClient(transport=httpx.MockTransport(groq))
        provider = GroqProvider(api_key="none", http_client=http)
        body = {
            "text": TEXT,
            "written_on": "2027-01-03",
            "courses": [{"id": 1, "name": "Algorithms"}],
        }
        model = GroqModel("openai/gpt-oss-120b", provider=provider)
        with reader_agent.override(model=model):
            return client.post("/extract", json=body).json(), sent

    return ask


def test_groq_is_sent_every_field(extract):
    answer, [sent] = extract(answered({"items": [ITEM]}))

    assert (answer["items"][0]["date"], answer["failure_reason"]) == (
        "2027-01-10",
        None,
    )
    schema = json.dumps(sent["tools"][0]["function"]["parameters"])
    assert "$ref" not in schema
    assert "in_days" in schema and "HH:MM" in schema


def test_an_unreadable_answer_from_groq_is_asked_for_again(extract):
    answer, sent = extract(
        httpx.Response(400, json=UNREADABLE), answered({"items": [ITEM]})
    )

    assert answer["failure_reason"] is None
    assert len(sent) == 2


def test_groq_that_stays_unreadable_is_not_called_an_outage(extract):
    answer, sent = extract(*[httpx.Response(400, json=UNREADABLE)] * 2)

    assert answer["failure_reason"] == "invalid_output"
    assert len(sent) == 2
