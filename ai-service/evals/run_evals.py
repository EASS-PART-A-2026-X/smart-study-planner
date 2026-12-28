"""Score the model on evals/cases.yaml, through the routes that the backend calls.

    uv run python -m evals.run_evals                     # the offline baseline
    uv run --env-file ../.env python -m evals.run_evals  # the model in .env

--all adds the held-out cases; use it to check a final change, not to tune a prompt.
--repeat 3 asks each question three times: a model does not always answer the same.
--pause 20 waits between cases: a free key allows few tokens a minute, and a refused
request would count as a wrong answer.
--save writes the report to evals/results/, named by the date and the model.
"""

import argparse
import asyncio
import logging
import re
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel
from pydantic_ai.models import Model
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_evals import Dataset, increment_eval_metric
from pydantic_evals.reporting import EvaluationReport

from app import main
from app.agent import MODEL, plan_agent
from app.changes import change_agent
from app.provider import connected
from app.reader import reader_agent
from app.schemas import ChangeRequest, ExtractRequest, PlanRequest
from evals import baseline
from evals.evaluators import EVALUATORS

FOLDER = Path(__file__).parent
ROUTES = {
    "extract": (reader_agent, main.extract, ExtractRequest),
    "suggest-change": (change_agent, main.suggest_change, ChangeRequest),
    "plan": (plan_agent, main.plan, PlanRequest),
}

USES = {"extract": "Import", "suggest-change": "Change", "plan": "Plan"}


class Inputs(BaseModel):
    endpoint: Literal["extract", "suggest-change", "plan"]
    body: dict[str, Any]


class Counted(WrapperModel):
    """Counts every request, also those whose answer was rejected."""

    async def request(self, *args, **kwargs):
        increment_eval_metric("requests", 1)
        response = await super().request(*args, **kwargs)
        increment_eval_metric("tokens", response.usage.total_tokens)
        return response


def load_dataset(held_out: bool = True) -> Dataset[Inputs, dict, dict]:
    dataset = Dataset[Inputs, dict, dict].from_file(FOLDER / "cases.yaml")
    if not held_out:
        dataset.cases = [c for c in dataset.cases if not c.metadata.get("held_out")]
    for evaluator in EVALUATORS:
        dataset.add_evaluator(evaluator)
    return dataset


def run(
    model: Model | str = MODEL,
    held_out: bool = True,
    repeat: int = 1,
    pause: float = 0,
) -> EvaluationReport:
    """Every case's answer and scores. "test" means the offline baseline."""

    started = False

    async def answer(inputs: Inputs) -> dict:
        nonlocal started
        if started:
            await asyncio.sleep(pause)
        started = True
        agent, route, request = ROUTES[inputs.endpoint]
        asked = baseline.MODELS[inputs.endpoint] if model == "test" else model
        async with connected(asked) as connection:
            with agent.override(model=Counted(connection)):
                result = await route(request.model_validate(inputs.body))
        return result.model_dump(mode="json")

    return load_dataset(held_out).evaluate_sync(
        answer,
        name="baseline" if model == "test" else str(model),
        progress=False,
        max_concurrency=1,  # a free model allows few requests a minute
        repeat=repeat,
    )


def scores(case) -> dict[str, float]:
    return {name: result.value for name, result in case.scores.items()}


def percent(values: list[float]) -> str:
    return f"{100 * sum(values) / len(values):.0f}%" if values else "–"


def summary(report: EvaluationReport, model: str, day: date) -> str:
    """The results as Markdown: all cases, each use of the model, then every case."""
    checks = [type(e).__name__ for e in EVALUATORS]
    titles = [re.sub(r"(?<!^)(?=[A-Z])", " ", c).capitalize() for c in checks]

    def line(name: str, cases: list) -> list[str]:
        perfect = [c for c in cases if all(v == 1 for v in scores(c).values())]
        by_check = defaultdict(list)
        for case in cases:
            for check, value in scores(case).items():
                by_check[check].append(value)
        used = [
            sum(c.metrics.get(metric, 0) for c in cases) / len(cases)
            for metric in ("requests", "tokens")
        ]
        # Without a model the counts would mean nothing.
        cost = "–" if model == "test" else f"{used[0]:.1f} / {used[1]:.0f}"
        marks = [percent(by_check[c]) for c in checks]
        return [name, f"{len(perfect)} of {len(cases)}", *marks, cost]

    head = ["Use", "Fully right", *titles, "Requests / tokens per case"]
    rows = [head, ["---"] * len(head), line("All", report.cases)]
    for endpoint, use in USES.items():
        if cases := [c for c in report.cases if c.inputs.endpoint == endpoint]:
            rows.append(line(use, cases))
    rows += [[], ["Case", "Kind", *titles], ["---"] * (len(titles) + 2)]
    for case in report.cases:
        kind = case.metadata["slice"]
        if case.metadata.get("held_out"):
            kind += ", held out"
        got = scores(case)
        marks = [percent([got[c]]) if c in got else "" for c in checks]
        rows.append([case.name, kind, *marks])
    asked = "no model, the offline baseline" if model == "test" else f"`{model}`"
    table = "\n".join(f"| {' | '.join(row)} |" if row else "" for row in rows)
    return f"{day.isoformat()}, answered by: {asked}\n\n{table}\n"


def parse() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Score the model on evals/cases.yaml")
    parser.add_argument("--all", action="store_true", help="add the held-out cases")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--pause", type=float, default=0, metavar="SECONDS")
    parser.add_argument("--save", action="store_true")
    return parser.parse_args()


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    options = parse()
    report = run(held_out=options.all, repeat=options.repeat, pause=options.pause)
    text = summary(report, MODEL, date.today())
    print(text)
    for case in report.cases:  # what to read first: the answers that were not right
        if any(value < 1 for value in scores(case).values()):
            print(
                f"{case.name}\n  wanted {case.expected_output}\n  got    {case.output}"
            )
    for failure in report.failures:
        print(f"CRASHED {failure.name}: {failure.error_message}")
    if options.save:
        name = "baseline" if MODEL == "test" else re.sub(r"[^\w.-]+", "-", MODEL)
        path = FOLDER / "results" / f"{date.today()}-{name}.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"Saved {path}")
    raise SystemExit(1 if report.failures else 0)
