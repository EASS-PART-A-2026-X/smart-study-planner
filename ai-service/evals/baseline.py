"""A deliberately naive stand-in for a model: the score a real one has to beat.

It looks for a few words and numeric dates and understands nothing. It answers
through the real agents, so its answers pass the same checks as a model's.
"""

import json
import re

from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

from app.reader import TASK_WORDS
from app.schemas import WEEKDAYS

TYPES = {  # the first match wins; anything else is homework
    "exam": r"מבחן|בחינה|exam|midterm",
    "online_quiz": r"בוחן|quiz",
    "project": r"פרויקט|project",
    "submission": r"דוח|עבודה|report",
}
HEBREW_DAYS = dict(
    zip(("שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת", "ראשון"), WEEKDAYS)
)


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n", text) if s.strip()]


def calendar_date(text: str) -> dict | None:
    found = re.search(r"\b(\d{1,2})\.(\d{1,2})\b", text)
    if not found or not (1 <= int(found[1]) <= 31 and 1 <= int(found[2]) <= 12):
        return None
    return {"kind": "calendar", "day": int(found[1]), "month": int(found[2])}


def extract(prompt: str) -> dict:
    """Every sentence with a word such as "homework" is an item."""
    items = []
    for sentence in sentences(prompt.partition("\n\nThe text:\n")[2]):
        if not (word := TASK_WORDS.search(sentence)):
            continue
        item = {
            "quote": sentence[:500],
            "title": sentence[word.start() :][:40],
            "type": next(
                (
                    t
                    for t, words in TYPES.items()
                    if re.search(words, sentence, re.IGNORECASE)
                ),
                "homework",
            ),
            "date": calendar_date(sentence),
        }
        if len(sentence) >= 4:
            items.append(item)
    return {"items": items[:50]}


def suggest_change(prompt: str) -> dict:
    """A numeric date or the first day name is blocked."""
    text = prompt.partition("\n\nThe text:\n")[2]
    first = calendar_date(text)
    for name, day in (HEBREW_DAYS | {d: d for d in WEEKDAYS}).items():
        if first is None and name in text.lower():
            first = {"kind": "weekday", "weekday": day}
    changes = [{"quote": text[:500], "kind": "block", "first": first}] if first else []
    return {"changes": changes, "not_covered": False}


def reply(name: str, arguments: dict) -> ModelResponse:
    return ModelResponse(parts=[ToolCallPart(name, json.dumps(arguments))])


def reads(answer) -> FunctionModel:
    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        prompt = next(p for p in messages[0].parts if isinstance(p, UserPromptPart))
        return reply(info.output_tools[0].name, answer(str(prompt.content)))

    return FunctionModel(model)


def keep_the_plan(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
    """The week that code suggested, whatever the note says."""
    for part in messages[-1].parts:
        if isinstance(part, ToolReturnPart):
            days = [
                {"date": day["date"], "blocks": day["suggested"]}
                for day in part.content["days"]
            ]
            return reply(info.output_tools[0].name, {"days": days})
    return reply("week_overview", {})


MODELS = {
    "extract": reads(extract),
    "suggest-change": reads(suggest_change),
    "plan": FunctionModel(keep_the_plan),
}
