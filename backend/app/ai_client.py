"""Backend -> AI service client: explicit timeouts, typed errors, bounded retries.

Routes see one method per AI task and three errors; they never see httpx.
"""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

import httpx
from fastapi import Depends, HTTPException, status
from pydantic import BaseModel, ValidationError
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from app.ai_contract import (
    ChangeRequest,
    ChangeResponse,
    ExtractRequest,
    ExtractResponse,
    FallbackReason,
    PlanRequest,
    PlanResponse,
    answer_problems,
    change_problems,
    extract_problems,
)

# 127.0.0.1 rather than localhost: on Windows, localhost tries IPv6 first and
# adds about 2 seconds to every request.
AI_SERVICE_URL = os.getenv("AI_SERVICE_URL", "http://127.0.0.1:8001")

# A timeout per phase. Connect fast; let the model think. The AI service stops
# its model after 25 s (AI_TIMEOUT_SECONDS) and answers with its baseline plan,
# so a 30 s read leaves it time to answer.
TIMEOUT = httpx.Timeout(connect=2.0, read=30.0, write=5.0, pool=2.0)

# Retries live in this layer only: the agent already retries the model inside
# the AI service. Only "busy" (503) and "timed out" (504) are worth another try.
# Repeating a request is safe: the AI service stores nothing, and the backend
# saves only the answer it finally accepts. Each attempt may cost model work.
TRANSIENT_STATUS = {503, 504}


class AIServiceUnavailable(Exception):
    """The AI service is unreachable, too slow, or failing with a 5xx."""


class AIServiceBadOutput(Exception):
    """The AI service answered, but not with something the backend can accept."""


class AINotConfigured(Exception):
    """The AI service works, but has no model to ask. Trying again cannot help."""


class AILimitReached(Exception):
    """The model's provider refuses until its usage limit resets. Nobody knows here
    when that is, so nothing is promised."""


def _is_transient(exc: BaseException) -> bool:
    if isinstance(exc, (httpx.TimeoutException, httpx.ConnectError)):
        return True
    return (
        isinstance(exc, httpx.HTTPStatusError)
        and exc.response.status_code in TRANSIENT_STATUS
    )


class AIClient:
    def __init__(
        self,
        base_url: str = AI_SERVICE_URL,
        transport: httpx.BaseTransport | None = None,  # tests pass MockTransport
    ) -> None:
        self._http = httpx.Client(
            base_url=base_url, timeout=TIMEOUT, transport=transport
        )

    def close(self) -> None:
        self._http.close()

    @retry(
        retry=retry_if_exception(_is_transient),
        stop=stop_after_attempt(3),  # bounded: 1 try + 2 retries
        wait=wait_exponential(multiplier=0.5, max=4),
        reraise=True,  # give up with the real httpx error, not RetryError
    )
    def _post(self, path: str, body: dict) -> httpx.Response:
        response = self._http.post(path, json=body)
        response.raise_for_status()
        return response

    def _ask[Answer: BaseModel](
        self, path: str, request: BaseModel, answer_type: type[Answer]
    ) -> Answer:
        try:
            response = self._post(path, request.model_dump(mode="json"))
        except httpx.HTTPStatusError as exc:  # it answered, with an error status
            code = exc.response.status_code
            if code < 500:  # 4xx: it rejected our request, so the contract broke
                raise AIServiceBadOutput(f"AI service returned {code}") from exc
            raise AIServiceUnavailable(f"AI service returned {code}") from exc
        except httpx.HTTPError as exc:  # timeouts, refused connections, DNS
            raise AIServiceUnavailable(f"AI service unreachable: {exc!r}") from exc
        try:
            return answer_type.model_validate_json(response.content)
        except ValidationError as exc:
            raise AIServiceBadOutput("AI service answer broke the contract") from exc

    def make_plan(self, request: PlanRequest) -> PlanResponse:
        answer = self._ask("/plan", request, PlanResponse)
        if problems := answer_problems(request, answer):
            raise AIServiceBadOutput("; ".join(problems))
        return answer

    def extract(self, request: ExtractRequest) -> ExtractResponse:
        answer = self._ask("/extract", request, ExtractResponse)
        if problems := extract_problems(request, answer):
            raise AIServiceBadOutput("; ".join(problems))
        check_model_answered(answer.failure_reason)
        return answer

    def suggest_change(self, request: ChangeRequest) -> ChangeResponse:
        answer = self._ask("/suggest-change", request, ChangeResponse)
        if problems := change_problems(request, answer):
            raise AIServiceBadOutput("; ".join(problems))
        check_model_answered(answer.failure_reason)
        return answer


@contextmanager
def ai_errors() -> Iterator[None]:
    """The failures as the HTTP answers every AI route gives."""
    try:
        yield
    except AIServiceUnavailable as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, detail="AI service unavailable"
        ) from exc
    except AINotConfigured as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, detail="AI is not set up"
        ) from exc
    except AILimitReached as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, detail="AI usage limit reached"
        ) from exc
    except AIServiceBadOutput as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, detail="AI service returned invalid output"
        ) from exc


def check_model_answered(reason: FallbackReason | None) -> None:
    """The service answered, but its model did not. An empty answer would look as
    if there were nothing to find, so it is reported as a failure."""
    if reason == FallbackReason.INVALID_OUTPUT:
        raise AIServiceBadOutput("the model gave no valid answer")
    if reason == FallbackReason.NOT_CONFIGURED:
        raise AINotConfigured
    if reason == FallbackReason.LIMIT_REACHED:
        raise AILimitReached
    if reason is not None:
        raise AIServiceUnavailable(f"the model did not answer: {reason.value}")


def get_ai_client() -> Iterator[AIClient]:
    client = AIClient()
    try:
        yield client
    finally:
        client.close()


AIClientDep = Annotated[AIClient, Depends(get_ai_client)]
