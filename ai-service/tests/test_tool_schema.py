"""The schema that a provider is given: every field and its description is in it.

Groq shows a "$ref" to the model as a bare name, and drops the description of a field
that is an "anyOf" with null. The model then guessed the field names, so real answers
were rejected although every offline test passed.
"""

import json

import pytest
from pydantic_ai.models.function import FunctionModel

from app.agent import PlanDeps, plan_agent, user_prompt
from app.changes import ChangeDeps, ProposedChanges, change_agent
from app.planner import make_plan
from app.reader import ExtractDeps, Extraction, reader_agent
from app.schemas import ChangeRequest, ExtractRequest, ProposedWeek
from app.tool_schema import ReadableSchema
from tests.factories import request, task

EXTRACT = ExtractRequest(text="x", written_on="2027-01-03")
CHANGE = ChangeRequest(text="x", today="2027-01-03", constraints={"weekly_hours": {}})
PLAN = request(tasks=[task(1, "2026-11-04", 3)])
AGENTS = {
    "extract": (reader_agent, ExtractDeps(EXTRACT), Extraction),
    "suggest-change": (change_agent, ChangeDeps(CHANGE), ProposedChanges),
    "plan": (plan_agent, PlanDeps(PLAN, make_plan(PLAN)), ProposedWeek),
}


class Seen(Exception):
    pass


def sent_schema(name: str) -> dict:
    """The schema of the answer, as the agent hands it to the provider."""
    agent, deps, _ = AGENTS[name]
    seen = []

    def model(messages, info):
        seen.append(info.output_tools[0].parameters_json_schema)
        raise Seen

    with pytest.raises(Seen), agent.override(model=FunctionModel(model)):
        agent.run_sync(user_prompt(PLAN), deps=deps)
    return seen[0]


def nodes(schema):
    """Every dict in a schema."""
    if isinstance(schema, dict):
        yield schema
        for value in schema.values():
            yield from nodes(value)
    elif isinstance(schema, list):
        for value in schema:
            yield from nodes(value)


@pytest.mark.parametrize("name", AGENTS)
def test_the_provider_gets_every_nested_field(name):
    sent = sent_schema(name)

    assert "$ref" not in json.dumps(sent)
    wanted = {
        field
        for node in nodes(AGENTS[name][2].model_json_schema())
        for field in node.get("properties", {})
    }
    assert {f for node in nodes(sent) for f in node.get("properties", {})} == wanted


@pytest.mark.parametrize("name", AGENTS)
def test_only_an_object_is_a_choice_with_null(name):
    # Anything else keeps its description as a list of types.
    for node in nodes(sent_schema(name)):
        if "anyOf" in node:
            value, null = node["anyOf"]
            assert null == {"type": "null"}
            assert value["properties"] and value["description"]
            assert "description" not in node  # it would be lost here


def test_a_field_that_may_be_empty_keeps_its_rules():
    item = sent_schema("extract")["properties"]["items"]["items"]["properties"]

    assert item["time"]["type"] == ["string", "null"]
    assert item["time"]["description"].startswith("HH:MM")
    assert item["time"]["pattern"]
    [day, _] = item["date"]["anyOf"]
    assert day["description"].startswith("When it is due")
    assert day["properties"]["weekday"]["enum"][-1] is None
    assert day["properties"]["weekday"]["enum"][0] == "sunday"
    assert day["required"] == ["kind"]


def test_the_original_schema_is_left_alone():
    schema = Extraction.model_json_schema()
    before = json.dumps(schema)

    ReadableSchema(schema).walk()

    assert json.dumps(schema) == before
