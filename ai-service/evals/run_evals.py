"""Score the model on evals/cases.yaml, through the routes that the backend calls.

    uv run python -m evals.run_evals                     # the offline baseline
    uv run --env-file ../.env python -m evals.run_evals  # the model in .env

--all adds the held-out cases; use it to check a final change, not to tune a prompt.
--repeat 3 asks each question three times: a model does not always answer the same.
--save writes the report to evals/results/, named by the date and the model.
"""

import argparse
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
    model: Model | str = MODEL, held_out: bool = True, repeat: int = 1
) -> EvaluationReport:
    """Every case's answer and scores. "test" means the offline baseline."""

    async def answer(inputs: Inputs) -> dict:
        agent, route, request = ROUTES[inputs.endpoint]
        asked = baseline.MODELS[inputs.endpoint] if model == "test" else model
        with agent.override(model=Counted(asked)):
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
    """The results as Markdown: one line for the README, then every case."""
    cases = report.cases
    perfect = [c for c in cases if all(v == 1 for v in scores(c).values())]
    by_check = defaultdict(list)
    for case in cases:
        for name, value in scores(case).items():
            by_check[name].append(value)
    checks = [type(e).__name__ for e in EVALUATORS]
    titles = [re.sub(r"(?<!^)(?=[A-Z])", " ", c).capitalize() for c in checks]

    def per_case(metric: str) -> float:
        return sum(c.metrics.get(metric, 0) for c in cases) / len(cases)

    head = ["Date", "`AI_MODEL`", "Fully right", *titles, "Requests / tokens per case"]
    line = [
        day.isoformat(),
        "none (baseline)" if model == "test" else f"`{model}`",
        f"{len(perfect)} of {len(cases)}",
        *(percent(by_check[c]) for c in checks),
        f"{per_case('requests'):.1f} / {per_case('tokens'):.0f}",
    ]
    if model == "test":
        line[-1] = "–"  # no model, so its counts would mean nothing
    rows = [head, ["---"] * len(head), line]
    rows += [[], ["Case", "Kind", *titles], ["---"] * (len(titles) + 2)]
    for case in cases:
        kind = case.metadata["slice"]
        if case.metadata.get("held_out"):
            kind += ", held out"
        got = scores(case)
        marks = [percent([got[c]]) if c in got else "" for c in checks]
        rows.append([case.name, kind, *marks])
    return "\n".join(f"| {' | '.join(row)} |" if row else "" for row in rows) + "\n"


def parse() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Score the model on evals/cases.yaml")
    parser.add_argument("--all", action="store_true", help="add the held-out cases")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--save", action="store_true")
    return parser.parse_args()


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    options = parse()
    report = run(held_out=options.all, repeat=options.repeat)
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
