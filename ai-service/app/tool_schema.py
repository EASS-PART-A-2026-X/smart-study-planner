"""The answer's schema, written so that a model really sees it.

A provider turns the JSON schema of a tool into text for the model, and may lose
parts on the way. Groq does, for gpt-oss: a nested model that is a "$ref" arrives
as a bare name, and a field that may be null ("anyOf" with null) loses its
description. The model then guesses the field names. Measured on 2026-12-28 with
the same tool: 193 prompt tokens before, and the model said that ExtractedItem was
not defined; 700 after, with every field.

Only the wording of the schema changes here. What is accepted does not: Pydantic
checks every answer against the original types.
"""

from dataclasses import replace

from pydantic_ai import InlineDefsJsonSchemaTransformer, RunContext, ToolDefinition
from pydantic_ai.capabilities import PrepareOutputTools

NULL = {"type": "null"}


class ReadableSchema(InlineDefsJsonSchemaTransformer):
    """Nested models in place of references, and one plain form for "or null"."""

    def transform(self, schema: dict) -> dict:
        schema = super().transform(schema)
        choices = schema.get("anyOf", [])
        if len(choices) != 2 or NULL not in choices:
            return schema
        value = next(choice for choice in choices if choice != NULL)
        about = {k: v for k, v in schema.items() if k != "anyOf"}
        if "properties" in value:
            # An object stays a choice, so what the field is for goes inside it.
            texts = [about.pop("description", ""), value.get("description", "")]
            value = value | {"description": ". ".join(t for t in texts if t)}
            return about | {"anyOf": [value, NULL]}
        merged = value | about | {"type": [value["type"], "null"]}
        if "enum" in merged:
            merged["enum"] = [*merged["enum"], None]
        return merged


async def written_out(
    ctx: RunContext, tools: list[ToolDefinition]
) -> list[ToolDefinition]:
    return [
        replace(
            tool,
            parameters_json_schema=ReadableSchema(tool.parameters_json_schema).walk(),
        )
        for tool in tools
    ]


READABLE_OUTPUT = PrepareOutputTools(written_out)
