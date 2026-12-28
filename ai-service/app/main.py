"""Smart Study Planner AI service: builds a study plan, and reads tasks out of
text. It stores nothing."""

import asyncio
import logging
import os
import re
from typing import Any

from fastapi import FastAPI
from pydantic_ai import (
    Agent,
    AgentRunResult,
    ModelAPIError,
    ModelHTTPError,
    ModelQuotaExceededError,
    ModelRateLimitError,
    RunUsage,
    UnexpectedModelBehavior,
    UsageLimitExceeded,
    UsageLimits,
    UserError,
)

from app.agent import LIMITS, PlanDeps, plan_agent, user_prompt
from app.changes import (
    CHANGE_LIMITS,
    ChangeDeps,
    change_agent,
    change_prompt,
    suggested_change,
)
from app.planner import make_plan
from app.provider import connected
from app.reader import (
    EXTRACT_LIMITS,
    ExtractDeps,
    found_item,
    parts_to_read,
    reader_agent,
    reader_prompt,
)
from app.schemas import (
    ChangeRequest,
    ChangeResponse,
    ExtractRequest,
    ExtractResponse,
    FallbackReason,
    PlanRequest,
    PlanResponse,
)

logger = logging.getLogger("ai-service")

# A wall-clock cap on the model; a local model may need more than the default.
MODEL_TIMEOUT_SECONDS = float(os.getenv("AI_TIMEOUT_SECONDS", "25"))

# The provider refused the key, or does not have the model.
SETUP_ERRORS = {401, 403, 404}

# Groq answers 400 with this code when the model wrote something that is not an
# answer: the request was fine, so asking again can help.
UNREADABLE = "output_parse_failed"

app = FastAPI(title="Smart Study Planner AI service")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


def error_code(exc: ModelHTTPError) -> str | None:
    """The provider's short code. Never log the rest: it may quote the user's text."""
    body = exc.body if isinstance(exc.body, dict) else {}
    error = body.get("error", body)  # OpenAI's SDK gives what is inside "error"
    code = error.get("code") if isinstance(error, dict) else None
    return code if isinstance(code, str) and re.fullmatch(r"\w{1,40}", code) else None


async def run_agent(
    agent: Agent, prompt: str, deps: object, limits: UsageLimits
) -> AgentRunResult:
    """One run, or two if the model's answer could not be read. Both share the limits."""
    asked = {"deps": deps, "usage_limits": limits, "usage": RunUsage()}
    async with connected(agent.model) as model:
        try:
            return await agent.run(prompt, model=model, **asked)
        except ModelHTTPError as exc:
            if error_code(exc) != UNREADABLE:
                raise
        return await agent.run(prompt, model=model, **asked)


def limit_reached(exc: ModelAPIError) -> bool:
    """The account may not ask now: too many requests or tokens, or no credit left."""
    return isinstance(exc, ModelRateLimitError | ModelQuotaExceededError) or (
        isinstance(exc, ModelHTTPError) and exc.status_code == 429
    )


async def ask(
    name: str, agent: Agent, prompt: str, deps: object, limits: UsageLimits
) -> tuple[Any, FallbackReason | None]:
    """The model's checked answer, or None and the reason there is none."""

    def failed(reason: FallbackReason) -> tuple[None, FallbackReason]:
        # Logs hold the reason only, never the user's text.
        logger.warning("%s fallback: reason=%s", name, reason.value)
        return None, reason

    try:
        async with asyncio.timeout(MODEL_TIMEOUT_SECONDS):
            result = await run_agent(agent, prompt, deps, limits)
    except UsageLimitExceeded:
        return failed(FallbackReason.BUDGET_EXCEEDED)
    except UnexpectedModelBehavior:  # still invalid after the agent's retries
        return failed(FallbackReason.INVALID_OUTPUT)
    except UserError, ImportError:  # no key, an unknown model, a missing package
        return failed(FallbackReason.NOT_CONFIGURED)
    except ModelAPIError as exc:  # no answer, or an error from the provider
        if isinstance(exc, ModelHTTPError):
            code = error_code(exc)
            logger.warning(
                "%s provider: status=%s code=%s retry_after=%s",
                name,
                exc.status_code,
                code,
                exc.retry_after,  # seconds, or None
            )
            if code == UNREADABLE:
                return failed(FallbackReason.INVALID_OUTPUT)
        if limit_reached(exc):
            return failed(FallbackReason.LIMIT_REACHED)
        if isinstance(exc, ModelHTTPError) and exc.status_code in SETUP_ERRORS:
            return failed(FallbackReason.NOT_CONFIGURED)
        return failed(FallbackReason.PROVIDER_ERROR)
    except TimeoutError:
        return failed(FallbackReason.TIMEOUT)

    usage = result.usage
    logger.info(
        "%s from model: requests=%d total_tokens=%d",
        name,
        usage.requests,
        usage.total_tokens,
    )
    return result.output, None


@app.post("/plan")
async def plan(body: PlanRequest) -> PlanResponse:
    """The model's week if it keeps every rule, otherwise the baseline plan."""
    baseline = make_plan(body)
    if not any(day.blocks for day in baseline.days):
        return baseline  # nothing to arrange, so nothing to pay for
    week, reason = await ask(
        "plan", plan_agent, user_prompt(body), PlanDeps(body, baseline), LIMITS
    )
    if week is None:
        return baseline.model_copy(update={"fallback_reason": reason})
    return make_plan(body, week)


@app.post("/extract")
async def extract(body: ExtractRequest) -> ExtractResponse:
    """Tasks and exams the text announces, as suggestions for the user to check."""
    text, partly_read = parts_to_read(body.text)
    if not text:  # a long text that never mentions a task or a date
        return ExtractResponse(items=[], partly_read=True)
    found, reason = await ask(
        "extract",
        reader_agent,
        reader_prompt(body, text),
        ExtractDeps(body),
        EXTRACT_LIMITS,
    )
    if found is None:
        return ExtractResponse(items=[], failure_reason=reason, partly_read=partly_read)
    return ExtractResponse(
        items=[found_item(body, item) for item in found.items],
        partly_read=partly_read,
    )


@app.post("/suggest-change")
async def suggest_change(body: ChangeRequest) -> ChangeResponse:
    """The change of free study time that the text asks for. It is not applied."""
    proposed, reason = await ask(
        "suggest-change",
        change_agent,
        change_prompt(body),
        ChangeDeps(body),
        CHANGE_LIMITS,
    )
    if proposed is None:
        return ChangeResponse(changes=[], failure_reason=reason)
    return ChangeResponse(
        changes=[suggested_change(body, change) for change in proposed.changes],
        not_covered=proposed.not_covered,
    )
