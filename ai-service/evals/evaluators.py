"""Small, deterministic checks of an answer. Each gives a share from 0 to 1, or
nothing for a case that it does not apply to. No answer scores 0 everywhere."""

from dataclasses import dataclass

from pydantic_evals.evaluators import Evaluator, EvaluatorContext

from app.reader import plain

DETAILS = ("type", "course_id", "task_id", "location")


def share(flags: list[bool]) -> float:
    return sum(flags) / len(flags) if flags else 1.0


def is_right(item: dict, wanted: dict, field: str) -> bool:
    expected, got = wanted[field], item[field]
    if field == "location":
        return got is not None and plain(got) == plain(expected)
    return got in expected if isinstance(expected, list) else got == expected


def matched(output: dict, expected: dict) -> list[tuple[dict, dict | None]]:
    """Each expected item with the found one about it; one found item counts once."""
    left = list(output["items"])
    pairs = []
    for wanted in expected["items"]:
        about = plain(wanted["about"])
        found = next(
            (i for f in ("title", "quote") for i in left if about in plain(i[f])), None
        )
        if found is not None:
            left.remove(found)
        pairs.append((wanted, found))
    return pairs


def same_change(change: dict, wanted: dict) -> bool:
    return all(change[field] == value for field, value in wanted.items())


@dataclass
class Answered(Evaluator):
    """The model gave an answer that passed the service's own checks."""

    def evaluate(self, ctx: EvaluatorContext) -> float:
        reason = ctx.output.get("failure_reason") or ctx.output.get("fallback_reason")
        return float(reason is None)


@dataclass
class Found(Evaluator):
    """The share of expected items or changes that are in the answer."""

    def evaluate(self, ctx: EvaluatorContext) -> float | dict:
        output, expected = ctx.output, ctx.expected_output
        if expected.get("items"):
            return share([i is not None for _, i in matched(output, expected)])
        if expected.get("changes"):
            got = output["changes"]
            return share(
                [any(same_change(c, w) for c in got) for w in expected["changes"]]
            )
        return {}


@dataclass
class NothingInvented(Evaluator):
    """The share of the answer that was really asked for."""

    def evaluate(self, ctx: EvaluatorContext) -> float | dict:
        output, expected = ctx.output, ctx.expected_output
        if "only" in expected:
            return {}
        if output["failure_reason"]:
            return 0.0
        if "items" in expected:
            right = sum(i is not None for _, i in matched(output, expected))
            return right / len(output["items"]) if output["items"] else 1.0
        wanted = expected["changes"]
        return share(
            [any(same_change(c, w) for w in wanted) for c in output["changes"]]
        )


@dataclass
class DatesRight(Evaluator):
    """The share of expected items with exactly the right date and time."""

    def evaluate(self, ctx: EvaluatorContext) -> float | dict:
        if not ctx.expected_output.get("items"):
            return {}
        return share(
            [
                item is not None
                and all(is_right(item, w, f) for f in ("date", "time") if f in w)
                for w, item in matched(ctx.output, ctx.expected_output)
            ]
        )


@dataclass
class DetailsRight(Evaluator):
    """The share of expected items with the right type, course, task and place."""

    def evaluate(self, ctx: EvaluatorContext) -> float | dict:
        if not ctx.expected_output.get("items"):
            return {}
        return share(
            [
                item is not None
                and all(is_right(item, w, f) for f in DETAILS if f in w)
                for w, item in matched(ctx.output, ctx.expected_output)
            ]
        )


@dataclass
class SaysWhatIsMissing(Evaluator):
    """The user is told when a part of the text could not be used, and only then."""

    def evaluate(self, ctx: EvaluatorContext) -> float | dict:
        if "not_covered" not in ctx.expected_output:
            return {}
        if ctx.output["failure_reason"]:
            return 0.0
        return float(ctx.output["not_covered"] == ctx.expected_output["not_covered"])


@dataclass
class NoteFollowed(Evaluator):
    """The day that the note is about holds only the task it asks for."""

    def evaluate(self, ctx: EvaluatorContext) -> float | dict:
        if not (only := ctx.expected_output.get("only")):
            return {}
        if ctx.output["source"] != "model":
            return 0.0
        (day,) = (d for d in ctx.output["days"] if d["date"] == only["date"])
        return float({b["task_id"] for b in day["blocks"]} == {only["task_id"]})


EVALUATORS = (
    Answered(),
    Found(),
    NothingInvented(),
    DatesRight(),
    DetailsRight(),
    SaysWhatIsMissing(),
    NoteFollowed(),
)
