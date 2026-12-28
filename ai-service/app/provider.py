"""The connection to the model's provider.

A provider's SDK repeats a refused request by itself. That helps when a connection
drops or the provider fails for a moment, but not when the usage limit is reached: it
waits as long as the provider says, inside our own time limit, or spends two more
requests on the same answer. So a 429 is final here, and the user is told at once.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import httpx2
from pydantic_ai import UserError
from pydantic_ai.models import Model, infer_model
from pydantic_ai.providers import Provider, infer_provider_class

# Only connecting has its own limit: MODEL_TIMEOUT_SECONDS in app/main.py ends the rest.
CONNECT_SECONDS = 5


async def no_retry_at_the_limit(response: httpx.Response | httpx2.Response) -> None:
    """Both SDKs installed here, Groq's and OpenAI's, obey this header."""
    if response.status_code == 429:
        response.headers["x-should-retry"] = "false"


@asynccontextmanager
async def connected(model: Model | str | None) -> AsyncIterator[Model | None]:
    """The model for one request to this service. A name such as "groq:<model>" is
    opened with the rule above; a model that is already built is used as it is."""
    if not isinstance(model, str) or model == "test":
        yield None if model is None else infer_model(model)
        return
    # Groq's SDK takes a client of httpx, and OpenAI's one of httpx2.
    library = httpx if model.startswith("groq:") else httpx2
    async with library.AsyncClient(
        timeout=library.Timeout(None, connect=CONNECT_SECONDS),
        event_hooks={"response": [no_retry_at_the_limit]},
    ) as http:

        def provider(name: str) -> Provider:
            try:
                return infer_provider_class(name)(http_client=http)
            except ValueError as exc:
                raise UserError(f"Unknown provider: {name}") from exc

        yield infer_model(model, provider_factory=provider)
